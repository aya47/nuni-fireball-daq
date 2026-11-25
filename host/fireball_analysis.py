from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple
import csv
import math
import matplotlib.pyplot as plt


def _to_float(val: Optional[str]) -> float:
    if val is None:
        return math.nan
    s = str(val).strip()
    if s == "" or s.lower() in {"nan", "none", "null"}:
        return math.nan
    try:
        return float(s)
    except ValueError:
        return math.nan


def load_test_csv(csv_path: Path) -> Tuple[List[float], Dict[str, List[float]], List[str]]:
    """
    Load a test log CSV and return:
      - elapsed_s: list of elapsed seconds from test start
      - series: dict mapping column names to float lists
      - notes: list of note strings (if a Notes column exists)
    """
    rows: List[Dict[str, str]] = []
    with open(csv_path, "r", newline="", encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if not row:
                continue
            cleaned = {(k.strip() if k else ""): v for k, v in row.items()}
            rows.append(cleaned)

    if not rows:
        return [], {}, []

    col_names = [c for c in rows[0].keys() if c]
    series: Dict[str, List[float]] = {col: [] for col in col_names if col != "Notes"}
    notes: List[str] = []

    raw_elapsed: List[float] = []
    raw_ts_ms: List[float] = []

    for idx, r in enumerate(rows):
        for col in series:
            series[col].append(_to_float(r.get(col)))
        notes.append((r.get("Notes") or "").strip())

        el = _to_float(r.get("Test_Elapsed_s"))
        ts = _to_float(r.get("Timestamp_ms"))
        if not math.isnan(el):
            raw_elapsed.append(el)
        elif not math.isnan(ts):
            raw_ts_ms.append(ts)
        else:
            raw_elapsed.append(float(idx))

    if len(raw_elapsed) == len(rows):
        t0 = raw_elapsed[0] if not math.isnan(raw_elapsed[0]) else 0.0
        elapsed_s = [t - t0 for t in raw_elapsed]
    elif len(raw_ts_ms) == len(rows):
        t0 = raw_ts_ms[0] if not math.isnan(raw_ts_ms[0]) else 0.0
        elapsed_s = [(t - t0) / 1000.0 for t in raw_ts_ms]
    else:
        elapsed_s = [float(i) for i in range(len(rows))]

    return elapsed_s, series, notes


def plot_temp_vs_time(
    csv_path: Path,
    elapsed_s: List[float],
    series: Dict[str, List[float]],
    notes: List[str],
) -> Optional[Path]:
    """Generate and save a Temperature vs. Time plot in the CSV's directory."""
    tc_vals = series.get("TC_Temp_C", [])
    if not elapsed_s or not tc_vals:
        return None

    cj_vals = series.get("CJ_Temp_C", [])

    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(elapsed_s, tc_vals, label="TC_Temp_C (Thermocouple)", linewidth=2)

    if cj_vals and any(not math.isnan(v) for v in cj_vals):
        ax.plot(
            elapsed_s,
            cj_vals,
            label="CJ_Temp_C (Cold Junction)",
            linewidth=1.3,
            linestyle="--",
            alpha=0.85,
        )

    # Mark any logged event notes if present
    marked_note = False
    for t, n in zip(elapsed_s, notes):
        if n:
            ax.axvline(t, color="gray", linestyle=":", linewidth=1, alpha=0.7)
            if not marked_note:
                ax.text(
                    t,
                    ax.get_ylim()[1] if ax.get_ylim()[1] != 0 else 0,
                    f" {n}",
                    rotation=90,
                    va="top",
                    ha="left",
                    fontsize=8,
                    color="dimgray",
                )
                marked_note = True

    ax.set_title(f"Temperature vs. Time — {csv_path.stem}")
    ax.set_xlabel("Elapsed Time (s)")
    ax.set_ylabel("Temperature (°C)")
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend(loc="best")
    fig.tight_layout()

    out_path = csv_path.with_name(f"{csv_path.stem}_temp_vs_time.png")
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


# Central registry for future analyses/plots (e.g., "current_vs_time", "power_vs_time")
PLOT_REGISTRY: Dict[str, Callable[[Path, List[float], Dict[str, List[float]], List[str]], Optional[Path]]] = {
    "temp_vs_time": plot_temp_vs_time,
}


def generate_session_plots(
    csv_file: str | Path,
    plots: Iterable[str] = ("temp_vs_time",),
) -> List[Path]:
    """Run selected plotters for a saved CSV file and return created image paths."""
    csv_path = Path(csv_file).expanduser().resolve()
    if not csv_path.exists():
        return []

    elapsed_s, series, notes = load_test_csv(csv_path)
    if not elapsed_s:
        return []

    created: List[Path] = []
    for plot_key in plots:
        fn = PLOT_REGISTRY.get(plot_key)
        if fn is None:
            continue
        out = fn(csv_path, elapsed_s, series, notes)
        if out is not None:
            created.append(out)
    return created


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python fireball_analysis.py <path/to/log.csv> [plot_key ...]")
        raise SystemExit(1)

    target_csv = Path(sys.argv[1])
    selected = sys.argv[2:] if len(sys.argv) > 2 else list(PLOT_REGISTRY.keys())
    paths = generate_session_plots(target_csv, plots=selected)
    for p in paths:
        print(f"Saved plot: {p}")
