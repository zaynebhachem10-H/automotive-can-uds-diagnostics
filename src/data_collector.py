from datetime import datetime
import sqlite3
import can
import cantools

DB_FILE = 'vehicle_telemetry.db'
dbc = cantools.database.load_file('dbc/powertrain.dbc')
bus = can.interface.Bus(channel='239.0.0.1', interface='udp_multicast')

# 1. Initialize SQLite Time-Series & DTC Database
conn = sqlite3.connect(DB_FILE)
cursor = conn.cursor()

cursor.execute("""
    CREATE TABLE IF NOT EXISTS telemetry_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        rpm REAL,
        coolant_temp INTEGER,
        battery_voltage REAL,
        overheat_fault INTEGER,
        mil_lamp INTEGER
    )
""")

cursor.execute("""
    CREATE TABLE IF NOT EXISTS dtc_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        dtc_code TEXT,
        status_byte TEXT,
        trigger_rpm REAL,
        trigger_temp INTEGER,
        root_cause_summary TEXT
    )
""")
conn.commit()

print(f'Onboard SDV Data Collector LIVE! Logging CAN & UDS events to {DB_FILE}...')
last_fault_state = 0

try:
    while True:
        msg = bus.recv(timeout=1.0)
        if msg is None:
            continue

        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        # Record cyclic Powertrain Telemetry (0x100)
        if msg.arbitration_id == 0x100:
            sig = dbc.decode_message(0x100, msg.data)
            cursor.execute(
                'INSERT INTO telemetry_log (timestamp, rpm, coolant_temp, battery_voltage, overheat_fault, mil_lamp) VALUES (?, ?, ?, ?, ?, ?)',
                (
                    now_str,
                    sig['EngineSpeed'],
                    int(sig['CoolantTemp']),
                    sig['BatteryVoltage'],
                    sig['OverheatFault'],
                    sig['CheckEngineLamp'],
                ),
            )
            conn.commit()

            # Detect rising edge of OverheatFault (0 -> 1) and generate Root-Cause Summary
            if sig['OverheatFault'] == 1 and last_fault_state == 0:
                summary = (
                    f"Confirmed P0115: CoolantTemp reached {int(sig['CoolantTemp'])}°C "
                    f"at {sig['EngineSpeed']:.0f} RPM (Batt: {sig['BatteryVoltage']:.1f}V)."
                )
                cursor.execute(
                    'INSERT INTO dtc_events (timestamp, dtc_code, status_byte, trigger_rpm, trigger_temp, root_cause_summary) VALUES (?, ?, ?, ?, ?, ?)',
                    (
                        now_str,
                        'P0115',
                        '0xAB',
                        sig['EngineSpeed'],
                        int(sig['CoolantTemp']),
                        summary,
                    ),
                )
                conn.commit()
                print(f'\n[DATA COLLECTOR] 🚨 Logged DTC Snapshot -> {summary}\n')

            last_fault_state = sig['OverheatFault']

except KeyboardInterrupt:
    print('\nGenerating Final Diagnostic Summary Report...')
    cursor.execute('SELECT COUNT(*) FROM telemetry_log')
    total_frames = cursor.fetchone()[0]
    cursor.execute('SELECT timestamp, dtc_code, root_cause_summary FROM dtc_events')
    events = cursor.fetchall()

    print('=================================================================')
    print(f'  SDV DIAGNOSTIC REPORT | Total CAN Frames Logged: {total_frames}')
    print('=================================================================')
    for ts, code, desc in events:
        print(f'  [{ts}] {code} -> {desc}')
    if not events:
        print('  No DTCs triggered during this drive cycle.')
    print('=================================================================')
finally:
    conn.close()
    bus.shutdown()
