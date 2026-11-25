import csv
import curses
import glob
import math
import re
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Deque, Dict, List, Optional

import serial
from serial.tools import list_ports

from fireball_analysis import generate_session_plots

BAUD_RATE = 115200
BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "test_logs"

# Safety & alarm thresholds
CURRENT_ALARM_A = 4.5
TEMP_ALARM_C = 450.0


def find_serial_port() -> Optional[str]:
    """Auto-detect Raspberry Pi Pico 2 (usbmodem) or USB serial adapter on macOS/Linux/Windows."""
    for pattern in ("/dev/cu.usbmodem*", "/dev/cu.usbserial*", "/dev/ttyACM*", "/dev/ttyUSB*"):
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[0]

    ports = list(list_ports.comports())
    if ports:
        return ports[0].device
    return None


def sanitize_filename(raw_name: str) -> str:
    """Turn user input into a safe .csv filename."""
    cleaned = raw_name.strip()
    if not cleaned:
        cleaned = f"fireball_test_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    if cleaned.lower().endswith(".csv"):
        cleaned = cleaned[:-4]
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", cleaned).strip("_")
    if not cleaned:
        cleaned = f"fireball_test_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    return f"{cleaned}.csv"


def _parse_float(value: str, default: float = math.nan) -> float:
    try:
        return float(value.strip())
    except (ValueError, AttributeError):
        return default


def _parse_int(value: str, default: int = 0) -> int:
    try:
        return int(float(value.strip()))
    except (ValueError, AttributeError):
        return default


class FireballLoggerTUI:
    def __init__(self, port: str, baud: int = BAUD_RATE) -> None:
        self.port = port
        self.baud = baud
        LOG_DIR.mkdir(parents=True, exist_ok=True)

        self.lock = threading.Lock()
        self.running = True
        self.recording = False

        self.csv_file = None
        self.csv_writer: Optional[csv.writer] = None
        self.current_csv_path: Optional[Path] = None
        self.session_start_time: Optional[float] = None
        self.session_start_ms: Optional[int] = None

        # Pending note queued immediately when user hits M + Enter (or M <text> + Enter)
        self.pending_note: str = ""
        self.note_counter: int = 0

        # Live & session stats
        self.latest_row: Dict[str, object] = {
            "timestamp_ms": 0,
            "raw_irmsa": 0,
            "current_a": 0.0,
            "est_power_va": 0.0,
            "tc_temp_c": 0.0,
            "cj_temp_c": 0.0,
            "fault_flags": 0,
            "elapsed_s": 0.0,
            "note": "",
        }
        self.peak_current_a: float = 0.0
        self.peak_temp_c: float = 0.0
        self.sample_count: int = 0

        # Scrolling buffers for left stream and right command/session log
        self.stream_lines: Deque[str] = deque(maxlen=300)
        self.event_logs: Deque[str] = deque(maxlen=200)

        # Right-panel input state
        self.input_mode: str = "CMD"  # "CMD" or "FILENAME"
        self.input_buffer: str = ""

    def log_event(self, msg: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        with self.lock:
            for line in msg.splitlines():
                self.event_logs.append(f"[{stamp}] {line}")

    def _alarm_status(self, current_a: float, tc_temp_c: float, fault_flags: int) -> str:
        alerts: List[str] = []
        if not math.isnan(current_a) and current_a >= CURRENT_ALARM_A:
            alerts.append(f"HIGH CURRENT >= {CURRENT_ALARM_A:.1f}A")
        if not math.isnan(tc_temp_c) and tc_temp_c >= TEMP_ALARM_C:
            alerts.append(f"HIGH TEMP >= {TEMP_ALARM_C:.0f}C")
        if fault_flags != 0:
            alerts.append(f"FAULT={fault_flags}")
        return " | ".join(alerts) if alerts else "No threshold alarms"

    def start_recording(self, raw_filename: str) -> None:
        filename = sanitize_filename(raw_filename)
        target_path = LOG_DIR / filename

        if target_path.exists():
            stem = target_path.stem
            stamp = datetime.now().strftime("%H%M%S")
            target_path = LOG_DIR / f"{stem}_{stamp}.csv"

        fh = open(target_path, "w", newline="", encoding="utf-8")
        writer = csv.writer(fh)
        writer.writerow([
            "Timestamp_ms",
            "Test_Elapsed_s",
            "Raw_IRMSA",
            "Current_A",
            "Est_Power_VA",
            "TC_Temp_C",
            "CJ_Temp_C",
            "Fault_Flags",
            "Notes",
        ])
        fh.flush()

        with self.lock:
            self.csv_file = fh
            self.csv_writer = writer
            self.current_csv_path = target_path
            self.session_start_time = time.monotonic()
            self.session_start_ms = None
            self.peak_current_a = 0.0
            self.peak_temp_c = 0.0
            self.sample_count = 0
            self.pending_note = ""
            self.recording = True

        self.log_event(f"RECORDING STARTED -> {target_path.name}")

    def queue_note_immediately(self, inline_text: str = "") -> None:
        with self.lock:
            self.note_counter += 1
            note_val = inline_text.strip() if inline_text.strip() else f"MARKER_{self.note_counter}"
            if self.pending_note:
                self.pending_note = f"{self.pending_note}; {note_val}"
            else:
                self.pending_note = note_val
            queued_preview = self.pending_note
            is_rec = self.recording

        hint = "next CSV row" if is_rec else "queued for start"
        self.log_event(f"NOTE SAVED: '{queued_preview}' ({hint})")

    def stop_recording(self) -> None:
        with self.lock:
            if not self.recording:
                self.log_event("Already in STANDBY mode.")
                return

            self.recording = False
            fh = self.csv_file
            saved_path = self.current_csv_path
            duration_s = (
                time.monotonic() - self.session_start_time
                if self.session_start_time is not None
                else 0.0
            )
            peak_curr = self.peak_current_a
            peak_temp = self.peak_temp_c
            total_samples = self.sample_count

            self.csv_file = None
            self.csv_writer = None
            self.current_csv_path = None
            self.session_start_time = None
            self.session_start_ms = None
            self.pending_note = ""

        if fh is not None:
            try:
                fh.flush()
                fh.close()
            except OSError:
                pass

        self.log_event("--- SESSION SUMMARY ---")
        if saved_path is not None:
            self.log_event(f"CSV: {saved_path.name}")
        self.log_event(f"Duration: {duration_s:.1f}s ({total_samples} samples)")
        self.log_event(f"Peak Current: {peak_curr:.3f} A | Peak TC: {peak_temp:.2f} C")

        if saved_path is not None and saved_path.exists():
            plots = generate_session_plots(saved_path, plots=("temp_vs_time",))
            for p in plots:
                self.log_event(f"PLOT SAVED: {p.name}")

        self.log_event("Returned to STANDBY.")

    def handle_serial_line(self, raw_line: str) -> None:
        line = raw_line.strip()
        if not line:
            return

        if line.startswith("#") or line.startswith("Timestamp_ms"):
            self.log_event(f"DEV: {line}")
            return

        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 7:
            return

        ts_ms = _parse_int(parts[0], 0)
        raw_irmsa = _parse_int(parts[1], 0)
        current_a = _parse_float(parts[2], 0.0)
        est_power_va = _parse_float(parts[3], 0.0)
        tc_temp_c = _parse_float(parts[4], 0.0)
        cj_temp_c = _parse_float(parts[5], 0.0)
        fault_flags = _parse_int(parts[6], 0)

        with self.lock:
            stamped_note = self.pending_note
            self.pending_note = ""

            elapsed_s = 0.0
            if self.recording:
                if self.session_start_ms is None:
                    self.session_start_ms = ts_ms
                elapsed_s = max(0.0, (ts_ms - self.session_start_ms) / 1000.0)

                if not math.isnan(current_a) and current_a > self.peak_current_a:
                    self.peak_current_a = current_a
                if not math.isnan(tc_temp_c) and tc_temp_c > self.peak_temp_c:
                    self.peak_temp_c = tc_temp_c
                self.sample_count += 1

                if self.csv_writer is not None and self.csv_file is not None:
                    self.csv_writer.writerow([
                        ts_ms,
                        f"{elapsed_s:.3f}",
                        raw_irmsa,
                        f"{current_a:.3f}",
                        f"{est_power_va:.1f}",
                        f"{tc_temp_c:.2f}",
                        f"{cj_temp_c:.2f}",
                        fault_flags,
                        stamped_note,
                    ])
                    self.csv_file.flush()

            mode_tag = "REC " if self.recording else "STBY"
            note_tag = f" [{stamped_note}]" if stamped_note else ""
            stream_row = (
                f"{mode_tag} | {current_a:6.3f}A | {est_power_va:6.1f}VA | "
                f"TC: {tc_temp_c:6.2f}C | F:{fault_flags}{note_tag}"
            )
            self.stream_lines.append(stream_row)

            self.latest_row = {
                "timestamp_ms": ts_ms,
                "raw_irmsa": raw_irmsa,
                "current_a": current_a,
                "est_power_va": est_power_va,
                "tc_temp_c": tc_temp_c,
                "cj_temp_c": cj_temp_c,
                "fault_flags": fault_flags,
                "elapsed_s": elapsed_s,
                "note": stamped_note,
            }

    def _serial_reader_loop(self, ser: serial.Serial) -> None:
        while self.running:
            try:
                raw = ser.readline()
                if not raw:
                    continue
                decoded = raw.decode("utf-8", errors="ignore")
                self.handle_serial_line(decoded)
            except serial.SerialException as exc:
                if self.running:
                    self.log_event(f"SERIAL ERROR: {exc}")
                break
            except Exception as exc:
                if self.running:
                    self.log_event(f"READER WARNING: {exc}")

    def _process_submitted_input(self, raw_text: str) -> None:
        if self.input_mode == "FILENAME":
            self.input_mode = "CMD"
            self.start_recording(raw_text)
            return

        cmd = raw_text.strip()
        cmd_upper = cmd.upper()

        if cmd_upper == "S":
            if self.recording:
                self.log_event("Already recording. Press E + Enter to stop first.")
            else:
                self.input_mode = "FILENAME"
                self.log_event("Enter CSV filename and press Enter...")

        elif cmd_upper == "M" or cmd_upper.startswith("M "):
            inline_note = cmd[1:].strip() if len(cmd) > 1 else ""
            self.queue_note_immediately(inline_note)

        elif cmd_upper == "E":
            self.stop_recording()

        elif cmd_upper == "Q":
            if self.recording:
                self.stop_recording()
            self.running = False

        elif cmd != "":
            self.log_event(f"Unknown command '{cmd}'. Use S, M, E, or Q.")

    @staticmethod
    def _safe_addstr(win, y: int, x: int, text: str, attr: int = 0) -> None:
        max_y, max_x = win.getmaxyx()
        if y < 0 or y >= max_y or x < 0 or x >= max_x:
            return
        clipped = text[: max(0, max_x - x - 1)]
        if not clipped:
            return
        try:
            win.addstr(y, x, clipped, attr)
        except curses.error:
            pass

    def _draw_ui(self, stdscr) -> None:
        stdscr.erase()
        max_y, max_x = stdscr.getmaxyx()
        if max_y < 14 or max_x < 60:
            self._safe_addstr(stdscr, 0, 0, "Enlarge terminal window (min 60x14)...")
            stdscr.refresh()
            return

        split_x = max(44, int(max_x * 0.56))
        if split_x >= max_x - 24:
            split_x = max_x // 2

        with self.lock:
            row = dict(self.latest_row)
            recording = self.recording
            peak_curr = self.peak_current_a
            peak_temp = self.peak_temp_c
            pending = self.pending_note
            csv_name = self.current_csv_path.name if self.current_csv_path else "None"
            stream_snapshot = list(self.stream_lines)
            logs_snapshot = list(self.event_logs)
            in_mode = self.input_mode
            in_buf = self.input_buffer

        curr = float(row["current_a"])
        pwr = float(row["est_power_va"])
        tc = float(row["tc_temp_c"])
        cj = float(row["cj_temp_c"])
        flt = int(row["fault_flags"])
        elapsed = float(row["elapsed_s"])
        alarm = self._alarm_status(curr, tc, flt)

        # --- LEFT PANEL: LIVE SENSOR STREAM ---
        left_w = split_x - 1
        self._safe_addstr(stdscr, 0, 0, f"+-- LIVE SENSOR STREAM {'-' * max(0, left_w - 23)}+")
        self._safe_addstr(
            stdscr, 1, 0,
            f"| Current : {curr:7.3f} A  (Peak: {peak_curr:6.3f} A)"
        )
        self._safe_addstr(stdscr, 1, left_w - 1, "|")

        self._safe_addstr(stdscr, 2, 0, f"| Power   : {pwr:7.1f} VA")
        self._safe_addstr(stdscr, 2, left_w - 1, "|")

        self._safe_addstr(
            stdscr, 3, 0,
            f"| TC Temp : {tc:7.2f} C  (Peak: {peak_temp:6.2f} C)"
        )
        self._safe_addstr(stdscr, 3, left_w - 1, "|")

        self._safe_addstr(
            stdscr, 4, 0,
            f"| CJ Temp : {cj:7.2f} C  | Fault: {flt}"
        )
        self._safe_addstr(stdscr, 4, left_w - 1, "|")

        self._safe_addstr(stdscr, 5, 0, f"| Status  : {alarm}")
        self._safe_addstr(stdscr, 5, left_w - 1, "|")

        self._safe_addstr(stdscr, 6, 0, f"+{'-' * max(0, left_w - 2)}+")

        stream_rows_avail = max_y - 7
        visible_stream = stream_snapshot[-stream_rows_avail:] if stream_rows_avail > 0 else []
        for idx, s_line in enumerate(visible_stream):
            self._safe_addstr(stdscr, 7 + idx, 1, s_line[: max(0, left_w - 2)])

        # Vertical divider
        for y in range(max_y):
            self._safe_addstr(stdscr, y, split_x, "│")

        # --- RIGHT PANEL: COMMANDS & SESSION LOG ---
        right_x = split_x + 2
        right_w = max_x - right_x - 1
        mode_str = f"RECORDING ({elapsed:.1f}s)" if recording else "STANDBY"

        self._safe_addstr(stdscr, 0, right_x, f"=== COMMAND & SESSION LOG ===")
        self._safe_addstr(stdscr, 1, right_x, f"Mode : {mode_str}")
        self._safe_addstr(stdscr, 2, right_x, f"File : {csv_name}")
        self._safe_addstr(stdscr, 3, right_x, f"Note : {pending if pending else '-'}")
        self._safe_addstr(stdscr, 4, right_x, "-" * max(0, right_w))
        self._safe_addstr(stdscr, 5, right_x, "[S] Start   [M] Save Note")
        self._safe_addstr(stdscr, 6, right_x, "[E] End+Plot [Q] Quit")
        self._safe_addstr(stdscr, 7, right_x, "-" * max(0, right_w))

        # Dedicated input box at rows 8-9
        prompt_label = "CSV Name > " if in_mode == "FILENAME" else "Command  > "
        self._safe_addstr(stdscr, 8, right_x, f"{prompt_label}{in_buf}")
        self._safe_addstr(stdscr, 9, right_x, "-" * max(0, right_w))

        # Session event log below input box
        log_rows_avail = max_y - 10
        visible_logs = logs_snapshot[-log_rows_avail:] if log_rows_avail > 0 else []
        for idx, l_line in enumerate(visible_logs):
            self._safe_addstr(stdscr, 10 + idx, right_x, l_line[: max(0, right_w)])

        # Place terminal cursor at end of right-panel input line
        cursor_x = min(max_x - 2, right_x + len(prompt_label) + len(in_buf))
        try:
            stdscr.move(8, cursor_x)
        except curses.error:
            pass

        stdscr.refresh()

    def _curses_main(self, stdscr) -> None:
        curses.curs_set(1)
        stdscr.nodelay(True)
        stdscr.timeout(100)

        self.log_event(f"Connected: {Path(self.port).name} @ {self.baud}")
        self.log_event("Tip: Type M + Enter for instant marker.")

        try:
            ser = serial.Serial(self.port, self.baud, timeout=0.5)
        except serial.SerialException as exc:
            self.log_event(f"Port error: {exc}")
            ser = None

        if ser is not None:
            reader_thread = threading.Thread(target=self._serial_reader_loop, args=(ser,), daemon=True)
            reader_thread.start()

        try:
            while self.running:
                self._draw_ui(stdscr)
                ch = stdscr.getch()
                if ch == -1:
                    continue

                if ch in (10, 13, curses.KEY_ENTER):
                    with self.lock:
                        submitted = self.input_buffer
                        self.input_buffer = ""
                    self._process_submitted_input(submitted)

                elif ch in (curses.KEY_BACKSPACE, 127, 8):
                    with self.lock:
                        self.input_buffer = self.input_buffer[:-1]

                elif ch == 27:  # ESC cancels filename entry back to CMD mode
                    with self.lock:
                        if self.input_mode == "FILENAME":
                            self.input_mode = "CMD"
                            self.input_buffer = ""
                            self.log_event("Cancelled start.")

                elif 32 <= ch <= 126:
                    with self.lock:
                        self.input_buffer += chr(ch)

        except KeyboardInterrupt:
            if self.recording:
                self.stop_recording()
            self.running = False
        finally:
            self.running = False
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass

    def run(self) -> None:
        curses.wrapper(self._curses_main)
        print("Serial connection closed. Goodbye.")


def main() -> None:
    port = sys.argv[1] if len(sys.argv) > 1 else find_serial_port()
    if not port:
        print("[ERROR] No serial port found. Connect the Pico 2 or pass port: python fireball_logger.py /dev/cu.usbmodemXXXX")
        raise SystemExit(1)

    app = FireballLoggerTUI(port=port, baud=BAUD_RATE)
    app.run()


if __name__ == "__main__":
    main()
