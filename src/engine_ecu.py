import json
import os
import random
import time
import can
import cantools

# --- COM & DEM Configuration ---
db = cantools.database.load_file('dbc/powertrain.dbc')
engine_msg = db.get_message_by_name('EngineStatus')

NVRAM_FILE = 'ecu_nvram.json'
DEBOUNCE_THRESHOLD = 3
UDS_REQ_ID = 0x7E0  # Physical Diagnostic Request ID (Tester -> Engine_ECU)
UDS_RESP_ID = 0x7E8  # Physical Diagnostic Response ID (Engine_ECU -> Tester)

bus = can.interface.Bus(channel='239.0.0.1', interface='udp_multicast')

def load_nvram():
    if os.path.exists(NVRAM_FILE):
        with open(NVRAM_FILE, 'r') as f:
            return json.load(f)
    return {'dtcs': {}}

def save_nvram(nvram):
    with open(NVRAM_FILE, 'w') as f:
        json.dump(nvram, f, indent=4)

def store_dtc(nvram, dtc_code, status_byte, rpm, temp, voltage):
    nvram['dtcs'][dtc_code] = {
        'dtc_bytes': [0x01, 0x15, 0x00],
        'description': 'Engine Coolant Temperature Circuit High',
        'status_byte': status_byte,
        'freeze_frame': {
            'EngineSpeed_rpm': round(rpm, 1),
            'CoolantTemp_degC': int(temp),
            'BatteryVoltage_V': voltage,
        },
    }
    save_nvram(nvram)

def handle_uds_request(data, nvram, current_session):
    """Simulate AUTOSAR DCM + DEM processing ISO 14229 requests."""
    if len(data) < 2:
        return None, current_session, False

    pci_len = data[0] & 0x0F
    payload = list(data[1 : 1 + pci_len])
    sid = payload[0]

    # Service 0x10: DiagnosticSessionControl
    if sid == 0x10 and len(payload) >= 2:
        sub_fn = payload[1]
        if sub_fn in [0x01, 0x03]:  # Default (0x01) or Extended (0x03)
            resp = [0x06, 0x50, sub_fn, 0x00, 0x32, 0x01, 0xF4, 0x00]
            return resp, sub_fn, False
        return [0x03, 0x7F, sid, 0x12, 0x00, 0x00, 0x00, 0x00], current_session, False

    # Service 0x22: ReadDataByIdentifier (DID 0xF190 = VIN, 0xF187 = Part Number)
    elif sid == 0x22 and len(payload) >= 3:
        did = (payload[1] << 8) | payload[2]
        if did == 0xF187:  # ECU Spare Part Number: "ECU01"
            resp = [0x07, 0x62, 0xF1, 0x87, 0x45, 0x43, 0x55, 0x31]
            return resp, current_session, False
        elif did == 0x0002:  # Freeze Frame Snapshot Data
            if 'P0115' in nvram['dtcs']:
                ff = nvram['dtcs']['P0115']['freeze_frame']
                raw_rpm = int(ff['EngineSpeed_rpm'] / 0.25)
                raw_temp = int(ff['CoolantTemp_degC'] + 40)
                raw_volt = int(ff['BatteryVoltage_V'] / 0.1)
                resp = [
                    0x07, 0x62, 0x00, 0x02,
                    raw_rpm & 0xFF, (raw_rpm >> 8) & 0xFF,
                    raw_temp, raw_volt,
                ]
                return resp, current_session, False
            return [0x03, 0x7F, sid, 0x31, 0x00, 0x00, 0x00, 0x00], current_session, False
        return [0x03, 0x7F, sid, 0x31, 0x00, 0x00, 0x00, 0x00], current_session, False

    # Service 0x19: ReadDTCInformation (Sub-function 0x02 = reportDTCByStatusMask)
    elif sid == 0x19 and len(payload) >= 3:
        if 'P0115' in nvram['dtcs']:
            dtc_info = nvram['dtcs']['P0115']
            b1, b2, b3 = dtc_info['dtc_bytes']
            status = dtc_info['status_byte']
            resp = [0x07, 0x59, 0x02, 0x09, b1, b2, b3, status]
        else:
            resp = [0x03, 0x59, 0x02, 0x09, 0x00, 0x00, 0x00, 0x00]
        return resp, current_session, False

    # Service 0x14: ClearDiagnosticInformation
    elif sid == 0x14 and len(payload) >= 4:
        nvram['dtcs'].clear()
        save_nvram(nvram)
        resp = [0x01, 0x54, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]
        return resp, current_session, True  # Signal main loop to reset fault

    # NRC 0x11: ServiceNotSupported
    return [0x03, 0x7F, sid, 0x11, 0x00, 0x00, 0x00, 0x00], current_session, False

nvram_memory = load_nvram()
debounce_counter = 0
dtc_confirmed = 'P0115' in nvram_memory['dtcs']
session_mode = 0x01  # Default Session

print(f'Engine_ECU + UDS Server (0x7E0/0x7E8) LIVE! Stored DTCs: {list(nvram_memory["dtcs"].keys())}')

try:
    rpm = 950.0
    temp = 102.0
    last_tx = 0.0

    while True:
        now = time.time()
        # 1. Cyclic 0x100 Telemetry every 0.5s
        if now - last_tx >= 0.5:
            last_tx = now
            rpm = min(6500.0, max(800.0, rpm + random.uniform(-200, 300)))
            temp = min(120.0, temp + random.uniform(1.0, 2.0))
            voltage = round(random.uniform(13.8, 14.3), 1)

            if temp > 110.0:
                debounce_counter = min(DEBOUNCE_THRESHOLD, debounce_counter + 1)
            else:
                debounce_counter = max(0, debounce_counter - 1)

            if debounce_counter >= DEBOUNCE_THRESHOLD and not dtc_confirmed:
                dtc_confirmed = True
                store_dtc(nvram_memory, 'P0115', 0x09, rpm, temp, voltage)
                print('>>> [DEM] Fault CONFIRMED! Stored P0115 into ecu_nvram.json')

            fault_bit = 1 if dtc_confirmed else 0
            raw_data = engine_msg.encode({
                'EngineSpeed': rpm,
                'CoolantTemp': int(temp),
                'BatteryVoltage': voltage,
                'OverheatFault': fault_bit,
                'CheckEngineLamp': fault_bit,
            })
            bus.send(can.Message(arbitration_id=0x100, data=raw_data, is_extended_id=False))

        # 2. Non-blocking check for incoming UDS Diagnostic Requests on 0x7E0
        rx_msg = bus.recv(timeout=0.05)
        if rx_msg and rx_msg.arbitration_id == UDS_REQ_ID:
            resp_bytes, session_mode, cleared = handle_uds_request(rx_msg.data, nvram_memory, session_mode)
            if cleared:
                dtc_confirmed = False
                debounce_counter = 0
                temp = 85.0  # Simulate cooling system repaired!
                print('>>> [DCM/DEM] DTC Memory Cleared via UDS 0x14! Engine cooled to 85°C.')
            if resp_bytes:
                bus.send(can.Message(arbitration_id=UDS_RESP_ID, data=bytes(resp_bytes), is_extended_id=False))
                print(f'[UDS] RX(0x7E0): {rx_msg.data.hex(" ").upper()} -> TX(0x7E8): {bytes(resp_bytes).hex(" ").upper()}')

except KeyboardInterrupt:
    print('\nEngine_ECU stopped.')
finally:
    bus.shutdown()
