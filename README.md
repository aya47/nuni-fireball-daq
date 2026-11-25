# Fireball Test DAQ — macOS Setup & Operator Guide

Data acquisition and split-screen terminal logging software for the **NUNI Bread Toaster Fireball Test**[cite: 7].
*(The Raspberry Pi Pico 2 is already flashed with the firmware—teammates do not need Arduino IDE or microcontroller tools[cite: 7].)*

---

## 1. First-Time Mac Laptop Setup

### Prerequisites
* **macOS** with **Python 3.9+** and **Git** installed.
* **USB Data Cable** (micro-USB on the Raspberry Pi Pico 2 end to USB-C/USB-A on your Mac)[cite: 7].

### Installation Steps
Open **Terminal** on your Mac and run these commands one at a time:

1. Clone the repository:
   `mkdir -p ~/Projects && cd ~/Projects && git clone https://github.com/aya47/nuni-fireball-daq.git`
2. Open the host folder and create a virtual environment:
   `cd ~/Projects/nuni-fireball-daq/host && python3 -m venv .venv && source .venv/bin/activate`
3. Install dependencies:
   `pip install pyserial matplotlib`[cite: 7]

---

## 2. Operator Guide

### A. Launch the System
1. **Close Other Serial Apps:** Ensure Arduino IDE Serial Monitor (or any other serial tool) is completely closed so the USB port is free[cite: 7].
2. **Connect Hardware:** Plug the pre-flashed **Raspberry Pi Pico 2** into your Mac using the USB data cable[cite: 7].
3. **Maximize Terminal:** Open **Terminal** and widen the window (at least 60 columns wide) so both split-screen panels fit cleanly[cite: 7].
4. **Start the Logger:**
   `cd ~/Projects/nuni-fireball-daq/host && source .venv/bin/activate && python fireball_logger.py`[cite: 7]
   *(If auto-detection fails, pass the port manually: `python fireball_logger.py /dev/cu.usbmodemXXXX`[cite: 7].)*
5. **Verify `STANDBY` Mode:**
   * The **Left Panel** streams live readings every second: **Current (A)**, **Power (VA)**, **TC Temp (°C)**, **CJ Temp (°C)**, and **Fault** status[cite: 7].
   * **Pre-Test Safety Check:** Before turning on the heater DPST switch, confirm[cite: 7]:
     * `Current` reads **`~0.000 A`**[cite: 7]
     * `TC Temp` reads room temperature (**`~20–25 °C`**)[cite: 7]
     * `Fault` reads **`0`** (`1` = thermocouple open/out-of-range fault; `2` = ADE7953 current sensor I2C error; `3` = both)[cite: 7]

---

### B. Run a Test Session
* **Start Recording (`S`):**
  1. Type **`S`** and press **Return**[cite: 7].
  2. At the **`CSV Name >`** prompt, type a descriptive filename (e.g., `Stage1_Trial1`) and press **Return** (or leave blank for a default timestamped name)[cite: 7].
  3. Recording starts immediately upon pressing **Return** on the filename[cite: 7]. Data flushes row-by-row to `host/test_logs/<filename>.csv`[cite: 7]. *(Press **`Esc`** to cancel back to command mode if you hit `S` by mistake[cite: 7].)*
* **Log Live Events / Markers (`M`):**
  * Type **`M`** + **Return** to stamp an automatic sequential marker (`MARKER_1`, `MARKER_2`, etc.) onto the next CSV row[cite: 7].
  * Or type **`M <note>`** + **Return** (e.g., `M DPST_ON`, `M SMOKE_START`, `M TCO_TRIP`) to stamp a custom label[cite: 7].
* **End Test & Auto-Generate Plot (`E`):**
  1. After switching off heater power, type **`E`** and press **Return**[cite: 7].
  2. The logger closes and finalizes the `.csv` file, prints a session summary (duration, peak current, peak TC temperature) in the right-hand **Session Log**, automatically saves **`<filename>_temp_vs_time.png`** in `host/test_logs/`, and returns to **`STANDBY`**[cite: 7].

---

### C. Close the System Safely & Back Up Test Logs
1. **Stop Active Recording:** If `Mode` in the top-right panel shows `RECORDING`, type **`E`** + **Return** first so the final CSV data and temperature plot are saved[cite: 7].
2. **Quit the Software (`Q`):** When in `STANDBY`, type **`Q`** and press **Return** to close the serial port and exit cleanly to your Terminal prompt[cite: 7].
3. **Disconnect Hardware:** Confirm the **120 VAC DPST switch is OFF**, then unplug the USB cable from your Mac[cite: 7].
4. **Upload Test Logs to Google Drive:**
   * **Important:** Local files inside `host/test_logs/` (`.csv` logs and `_temp_vs_time.png` plots) are ignored by Git and **do not** get pushed to the GitHub repository.
   * At the end of each bulk test session, open `~/Projects/nuni-fireball-daq/host/test_logs/` in Finder (`open ~/Projects/nuni-fireball-daq/host/test_logs`) and upload all generated `.csv` and `.png` files to the team's shared **Google Drive** folder so data is backed up and accessible to everyone.

---

## 3. Safety Thresholds & Troubleshooting

* **Automated Alarms:** The logger triggers a terminal alert if **Current `>= 4.5 A`** (approaching the 5 A circuit fuse limit) or **TC Temp `>= 450 °C`** (approaching the 500 °C probe rating)[cite: 7].
* **`No serial port found`:** Unplug and re-plug the Pico 2 USB cable, confirm you are using a data-capable USB cable (not charge-only), and verify no other program has the serial port open[cite: 7].
* **Non-Zero `Fault` Code:** Do not energize the heater circuit until `Fault` reads `0`[cite: 7]. Inspect the MAX31856 thermocouple screw terminals (`Fault: 1`) or ADE7953 SDA/SCL/3V3 wiring (`Fault: 2`)[cite: 7].
