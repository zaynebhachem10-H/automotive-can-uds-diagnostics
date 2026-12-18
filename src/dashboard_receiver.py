import can
import cantools

# --- BLOCK 1: Load the exact same DBC Dictionary ---
db = cantools.database.load_file('dbc/powertrain.dbc')

# --- BLOCK 2: Connect to the same Virtual CAN Bus ---
bus = can.interface.Bus(channel='239.0.0.1', interface='udp_multicast')

print('Instrument_Cluster listening on CAN bus (channel 239.0.0.1)...')

try:
    while True:
        # Wait up to 1.0s for an incoming CAN frame
        msg = bus.recv(timeout=1.0)
        if msg is None:
            continue

        # --- BLOCK 3 & 4: Filter by Arbitration ID (0x100) & Unpack Signals ---
        if msg.arbitration_id == 0x100:
            # cantools applies CompuMethods (Raw * Factor + Offset) automatically
            signals = db.decode_message(msg.arbitration_id, msg.data)

            status = (
                '🚨 OVERHEAT WARNING (MIL ON)'
                if signals['OverheatFault'] == 1
                else '✅ NORMAL'
            )

            print(
                f"[RX] RPM: {signals['EngineSpeed']:6.1f} rpm | "
                f"Temp: {signals['CoolantTemp']:3.0f} °C | "
                f"Batt: {signals['BatteryVoltage']:4.1f} V | {status}"
            )

except KeyboardInterrupt:
    print('\nInstrument_Cluster stopped cleanly.')
finally:
    bus.shutdown()
