# Automotive CAN & UDS (ISO 14229) ECU Simulator & Diagnostic Data Collector

A Software-in-the-Loop (SIL) automotive communication and diagnostics pipeline built in Python. This project models **AUTOSAR Classic (COM, DEM, DCM, NvM)** and **Vector CANoe / DaVinci** workflows over a virtual CAN bus—bridging system-level `.dbc` signal modeling with ISO 14229 diagnostic services and time-series fault logging.

---

## System Architecture

```text
+-----------------------------------+   CAN ID 0x100 (Cyclic 500ms)   +-----------------------------------+

|      src/engine_ecu.py            | ==============================> |    src/dashboard_receiver.py      |
|  • Powertrain Sensor Simulation   |      Virtual CAN Bus (UDP)      |  • DBC Signal Decoder (cantools)  |
|  • AUTOSAR DEM Debouncer (P0115)  |                                 |  • Real-Time RPM / Temp / MIL UI  |
|  • NVRAM Freeze Frame Storage     |   CAN ID 0x100 (Passive Listen) +-----------------------------------+
|  • UDS Server (0x7E0 -> 0x7E8)    | ==============================> |      src/data_collector.py        |
+-----------------------------------+                                 |  • SQLite Time-Series Logger      |
                 ▲                                                    |  • Automated Root-Cause Report    |
                 │  UDS Req (0x7E0) / Resp (0x7E8)                    +-----------------------------------+
                 ▼
+-----------------------------------+

|        src/uds_tester.py          |
|  • Vector CANoe Console Emulator  |
|  • ISO 14229 Services:            |
|    0x10, 0x22, 0x19, 0x14         |
+-----------------------------------+
```

---

## Key Engineering Features

1. **AUTOSAR-Aligned CAN Matrix (`dbc/powertrain.dbc`)**
   * Defines `EngineStatus` (`0x100`, DLC `8`) transmitted by `Engine_ECU` to `Instrument_Cluster` and `Diagnostic_Tester`.
   * Applies AUTOSAR data-modeling principles: **CompuMethods** (linear scale/offset, e.g., `CoolantTemp` factor `1`, offset `-40`), **Data Constraints** (`[-40|215]`, `[0|16383.75]`), **Units** (`rpm`, `degC`, `V`), and Little-Endian (`@1+`) bit packing.
2. **Fault Debouncing & Non-Volatile Event Memory (`AUTOSAR DEM` & `NvM`)**
   * Implements a counter-based pre-debouncer (`DEBOUNCE_THRESHOLD = 3`) to filter transient sensor spikes (`PENDING` → `CONFIRMED`).
   * Stores confirmed Diagnostic Trouble Code **`P0115`** (*Engine Coolant Temperature Circuit Malfunction*, 3-byte hex `0x011500`), ISO 14229 status byte (`0x09`), and a **Freeze Frame** snapshot (`RPM`, `Temp`, `Voltage`) in `ecu_nvram.json`.
3. **Interactive UDS Diagnostic Console (`ISO 14229` / `AUTOSAR DCM`)**
   * Emulates a **Vector CANoe Diagnostic Console** transmitting physical requests on `0x7E0` and decoding `0x7E8` responses:
     * **`0x10 03`** — *DiagnosticSessionControl* (Switch to Extended Diagnostic Session)
     * **`0x22 F1 87` / `0x22 00 02`** — *ReadDataByIdentifier* (Read ECU Part Number & Freeze Frame Snapshot)
     * **`0x19 02 08`** — *ReadDTCInformation* (Report confirmed DTCs by status mask)
     * **`0x14 FF FF FF`** — *ClearDiagnosticInformation* (Erase NVRAM fault memory and reset MIL)
4. **Onboard SDV Data Collector (`SQLite`)**
   * Passively records cyclic CAN telemetry into `vehicle_telemetry.db`, captures rising-edge DTC triggers, and outputs a summary diagnostic report upon exit.

---

## Repository Structure

```text
automotive-can-uds-diagnostics/
├── dbc/
│   └── powertrain.dbc           # CAN communication database (CompuMethods, DataConstr, Units)
├── src/
│   ├── engine_ecu.py            # Simulated Powertrain ECU, DEM debouncer, NVRAM, & UDS Server
│   ├── dashboard_receiver.py    # Instrument Cluster CAN frame decoder & MIL display
│   ├── uds_tester.py            # Interactive ISO 14229 UDS diagnostic tester (CANoe style)
│   └── data_collector.py        # SQLite time-series logger & automated root-cause reporter
├── .gitignore
└── README.md
```

---

## Quick Start

### 1. Environment Setup
```bash
git clone https://github.com
cd automotive-can-uds-diagnostics
python -m venv .venv
.venv\Scripts\activate
pip install python-can cantools udsoncan msgpack
```

### 2. Run the 4-Node SIL Simulation (4 Terminals)
```bash
# Terminal 1: Instrument Cluster (CAN Receiver)
python src/dashboard_receiver.py

# Terminal 2: Engine ECU + UDS Diagnostic Server
python src/engine_ecu.py

# Terminal 3: SDV Telemetry & DTC Data Collector (Press Ctrl+C to print report)
python src/data_collector.py

# Terminal 4: Vector CANoe Diagnostic Console Emulator
python src/uds_tester.py
```

---

## Example UDS Diagnostic Trace (`0x19 02 08`)

```text
Request  (Tester -> ECU, ID 0x7E0):  03 19 02 08 00 00 00 00
Response (ECU -> Tester, ID 0x7E8):  07 59 02 09 01 15 00 09

▼ ReportDTCByStatusMask (0x59 02)
   ├── DTCStatusAvailabilityMask: 0x09
   └── ▼ DTCAndStatusRecord: P0115 (0x011500)
          ├── Symbolic Name:  ECT_Sensor_Circuit_High
          └── StatusOfDTC:    0x09 (testFailed=1, confirmedDTC=1)
```
