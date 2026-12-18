import time
import can

UDS_REQ_ID = 0x7E0
UDS_RESP_ID = 0x7E8

bus = can.interface.Bus(channel='239.0.0.1', interface='udp_multicast')

def send_uds_and_decode(label, req_bytes):
    # Flush old buffered frames from the bus before sending request
    while bus.recv(timeout=0.0) is not None:
        pass

    msg = can.Message(
        arbitration_id=UDS_REQ_ID,
        data=bytes(req_bytes),
        is_extended_id=False,
    )
    bus.send(msg)
    print(
        f'\nRequest  (Tester -> ECU, ID 0x7E0):  {bytes(req_bytes).hex(" ").upper()}'
    )

    deadline = time.time() + 2.0
    while time.time() < deadline:
        resp = bus.recv(timeout=0.1)
        if resp and resp.arbitration_id == UDS_RESP_ID:
            raw = list(resp.data)
            print(
                f'Response (ECU -> Tester, ID 0x7E8):  {resp.data.hex(" ").upper()}'
            )
            decode_canoe_tree(raw)
            return
    print(
        'TIMEOUT: No response from Engine_ECU (0x7E8). Make sure engine_ecu.py is running!'
    )

def decode_canoe_tree(raw):
    pci_len = raw[0] & 0x0F
    payload = raw[1 : 1 + pci_len]
    sid = payload[0]

    if sid == 0x50:
        session_name = (
            'ExtendedDiagnosticSession (0x03)'
            if payload[1] == 0x03
            else 'DefaultSession (0x01)'
        )
        print(
            f'▼ DiagnosticSessionControl_Response (0x50)\n   └── ActiveSession: {session_name}'
        )

    elif sid == 0x62:
        did = (payload[1] << 8) | payload[2]
        if did == 0xF187:
            part_num = bytes(payload[3:7]).decode('ascii', errors='ignore')
            print(
                f'▼ ReadDataByIdentifier_Response (0x62)\n   └── DID 0xF187 (ECU_PartNumber): "{part_num}"'
            )
        elif did == 0x0002:
            rpm = ((payload[4] << 8) | payload[3]) * 0.25
            temp = payload[5] - 40
            volt = round(payload[6] * 0.1, 1)
            print(
                f'▼ FreezeFrameSnapshot_Response (DID 0x0002)\n'
                f'   ├── EngineSpeed:    {rpm:.1f} rpm\n'
                f'   ├── CoolantTemp:    {temp} degC\n'
                f'   └── BatteryVoltage: {volt} V'
            )

    elif sid == 0x59 and payload[1] == 0x02:
        if pci_len >= 7 and payload[3:6] == [0x01, 0x15, 0x00]:
            status = payload[6]
            print(
                f'▼ ReportDTCByStatusMask (0x59 02)\n'
                f'   ├── DTCStatusAvailabilityMask: 0x{payload[2]:02X}\n'
                f'   └── ▼ DTCAndStatusRecord: P0115 (0x011500)\n'
                f'          ├── Symbolic Name:  ECT_Sensor_Circuit_High\n'
                f'          └── StatusOfDTC:    0x{status:02X} (testFailed={status & 1}, confirmedDTC={(status >> 3) & 1})'
            )
        else:
            print(
                '▼ ReportDTCByStatusMask (0x59 02)\n   └── No Confirmed DTCs Stored (Memory Clean)'
            )

    elif sid == 0x54:
        print(
            '▼ ClearDiagnosticInformation_Response (0x54)\n   └── Positive Response: All DTCs & Freeze Frames Erased!'
        )

    elif sid == 0x7F:
        print(
            f'▼ NegativeResponse (0x7F)\n   ├── RejectedSID: 0x{payload[1]:02X}\n   └── NRC: 0x{payload[2]:02X} (ConditionNotCorrect / RequestOutOfRange)'
        )

print('=================================================================')
print('  VECTOR CANoe DIAGNOSTIC CONSOLE EMULATOR (ISO 14229 UDS)       ')
print('=================================================================')

try:
    while True:
        print('\nSelect UDS Service to Transmit:')
        print('  [1] 0x10 03       -> Enter Extended Diagnostic Session')
        print('  [2] 0x22 F1 87    -> Read ECU Part Number (DID 0xF187)')
        print('  [3] 0x19 02 08    -> Read Confirmed DTCs (P0115)')
        print('  [4] 0x22 00 02    -> Read Freeze Frame Snapshot')
        print('  [5] 0x14 FF FF FF -> Clear Diagnostic Memory (Reset Fault)')
        print('  [q] Quit')

        choice = input('\nTester Command > ').strip().lower()
        if choice == '1':
            send_uds_and_decode(
                'Session Control',
                [0x02, 0x10, 0x03, 0x00, 0x00, 0x00, 0x00, 0x00],
            )
        elif choice == '2':
            send_uds_and_decode(
                'Read Part Number',
                [0x03, 0x22, 0xF1, 0x87, 0x00, 0x00, 0x00, 0x00],
            )
        elif choice == '3':
            send_uds_and_decode(
                'Read DTCs', [0x03, 0x19, 0x02, 0x08, 0x00, 0x00, 0x00, 0x00]
            )
        elif choice == '4':
            send_uds_and_decode(
                'Read Freeze Frame',
                [0x03, 0x22, 0x00, 0x02, 0x00, 0x00, 0x00, 0x00],
            )
        elif choice == '5':
            send_uds_and_decode(
                'Clear DTCs', [0x04, 0x14, 0xFF, 0xFF, 0xFF, 0x00, 0x00, 0x00]
            )
        elif choice == 'q':
            break

except KeyboardInterrupt:
    pass
finally:
    bus.shutdown()
