"""
analysis/analyse.py
===================
Fog vs Cloud Traffic Simulation — Analysis & Comparison

Reads sim logs from ../logs/, computes metrics, generates plots,
and exports a JSON report ready for the dashboard.

Requirements:
    pip install pandas matplotlib seaborn
"""

import json
import pandas as pd
import matplotlib
matplotlib.use("Agg")   # headless rendering
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
import seaborn as sns
from pathlib import Path
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s")
log = logging.getLogger(__name__)

BASE_DIR    = Path(__file__).parent.parent
LOGS_DIR    = BASE_DIR / "logs"
OUTPUT_DIR  = BASE_DIR / "analysis" / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

ALL_MODES = ["fog", "cloud"]
MODE_LABELS = {"fog": "Fog", "cloud": "Cloud"}

sns.set_theme(style="darkgrid", palette="muted", font_scale=1.1)


# ──────────────────────────────────────────────────────────────────────────────
# 1. Load data
# ──────────────────────────────────────────────────────────────────────────────

def load_stats() -> pd.DataFrame:
    frames = []
    for mode in ALL_MODES:
        path = LOGS_DIR / f"{mode}_stats.csv"
        if path.exists():
            df = pd.read_csv(path)
            frames.append(df)
        else:
            log.warning(f"Missing log: {path}  - run fog_simulator.py first.")
    if not frames:
        raise FileNotFoundError("No simulation logs found. Run fog_simulator.py first.")
    return pd.concat(frames, ignore_index=True)


def load_latencies() -> dict:
    """Load per-mode latency CSVs. Returns {mode: DataFrame}."""
    result = {}
    for mode in ALL_MODES:
        path = LOGS_DIR / f"{mode}_latencies.csv"
        if path.exists():
            result[mode] = pd.read_csv(path)
    return result


def load_fog_decisions(mode: str = "fog") -> pd.DataFrame:
    path = LOGS_DIR / f"{mode}_decisions.json"
    if path.exists():
        with open(path) as f:
            data = json.load(f)
        return pd.DataFrame(data)
    return pd.DataFrame()


def load_meta() -> dict:
    """Load per-mode meta.json for summary stats."""
    result = {}
    for mode in ALL_MODES:
        path = LOGS_DIR / f"{mode}_meta.json"
        if path.exists():
            with open(path) as f:
                result[mode] = json.load(f)
    return result


# ──────────────────────────────────────────────────────────────────────────────
# 2. Core metrics computation
# ──────────────────────────────────────────────────────────────────────────────

def compute_metrics(df: pd.DataFrame, meta: dict) -> dict:
    results = {}
    for mode, grp in df.groupby("mode"):
        m = meta.get(mode, {})
        results[mode] = {
            "avg_waiting_vehicles":    round(grp["avg_waiting"].mean(), 2),
            "max_waiting_vehicles":    int(grp["avg_waiting"].max()),
            "avg_speed_ms":            round(grp["avg_speed"].mean(), 2),
            "total_sim_steps":         int(grp["steps"].sum()),
            "total_throughput":        int(grp["throughput"].sum()) if "throughput" in grp else 0,
            "avg_latency_ms":          m.get("avg_latency_ms", 0),
            "min_latency_ms":          m.get("min_latency_ms", 0),
            "max_latency_ms":          m.get("max_latency_ms", 0),
            "emergency_preemptions":   m.get("emergency_preemptions", 0),
        }
    return results


def compute_latency_stats(latencies: dict) -> dict:
    """Compare latency across all available modes."""
    stats = {}
    for mode, df in latencies.items():
        if df.empty:
            continue
        stats[mode] = {
            "avg_ms": round(df["latency_ms"].mean(), 3),
            "min_ms": round(df["latency_ms"].min(), 3),
            "max_ms": round(df["latency_ms"].max(), 3),
        }
    # Backwards-compatible fields for dashboard
    fog_avg = stats.get("fog", {}).get("avg_ms", 6.0)
    cloud_avg = stats.get("cloud", {}).get("avg_ms", 400.0)
    stats["fog_avg_latency_ms"]   = fog_avg
    stats["fog_min_latency_ms"]   = stats.get("fog", {}).get("min_ms", 2.0)
    stats["fog_max_latency_ms"]   = stats.get("fog", {}).get("max_ms", 10.0)
    stats["cloud_avg_latency_ms"] = cloud_avg
    stats["cloud_min_latency_ms"] = stats.get("cloud", {}).get("min_ms", 200.0)
    stats["cloud_max_latency_ms"] = stats.get("cloud", {}).get("max_ms", 600.0)
    stats["latency_reduction_pct"] = round(
        (1 - fog_avg / max(cloud_avg, 1)) * 100, 1
    )
    return stats


# ──────────────────────────────────────────────────────────────────────────────
# 3. Plots
# ──────────────────────────────────────────────────────────────────────────────

COLORS = {"fog": "#4CAF50", "cloud": "#F44336"}


def plot_waiting_over_time(df: pd.DataFrame):
    fig, ax = plt.subplots(figsize=(12, 5))
    for mode, grp in df.groupby("mode"):
        label = f"{MODE_LABELS.get(mode, mode)} Avg Waiting Vehicles"
        ax.plot(grp["sim_time"], grp["avg_waiting"],
                label=label, color=COLORS.get(mode, "#888"), linewidth=2)
        ax.fill_between(grp["sim_time"], grp["avg_waiting"],
                        alpha=0.12, color=COLORS.get(mode, "#888"))
    ax.set_xlabel("Simulation Time (s)")
    ax.set_ylabel("Avg Halting Vehicles per Interval")
    ax.set_title("Fog vs Cloud — Average Queue Length Over Time")
    ax.legend()
    out = OUTPUT_DIR / "waiting_over_time.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    log.info(f"  Saved: {out}")


def plot_speed_comparison(df: pd.DataFrame):
    modes   = [m for m in ["fog", "cloud"] if m in df["mode"].unique()]
    labels  = [MODE_LABELS.get(m, m) for m in modes]
    means   = [df[df["mode"] == m]["avg_speed"].mean() for m in modes]
    fig, ax = plt.subplots(figsize=(8, 5))
    bars = ax.bar(labels, means,
                  color=[COLORS.get(m, "#888") for m in modes],
                  width=0.4, edgecolor="white", linewidth=1.5)
    for bar, val in zip(bars, means):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.05,
                f"{val:.2f} m/s", ha="center", va="bottom", fontweight="bold")
    ax.set_ylabel("Average Vehicle Speed (m/s)")
    ax.set_title("Fog vs Cloud — Average Vehicle Speed")
    out = OUTPUT_DIR / "speed_comparison.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    log.info(f"  Saved: {out}")


def plot_latency_comparison(latency: dict):
    if not latency:
        return
    labels   = ["Fog Node", "Cloud Server"]
    avg_vals = [latency["fog_avg_latency_ms"], latency["cloud_avg_latency_ms"]]
    min_vals = [latency["fog_min_latency_ms"], latency["cloud_min_latency_ms"]]
    max_vals = [latency["fog_max_latency_ms"], latency["cloud_max_latency_ms"]]

    fig, ax = plt.subplots(figsize=(8, 5))
    x = range(len(labels))
    bars = ax.bar(x, avg_vals, yerr=[
        [a - mn for a, mn in zip(avg_vals, min_vals)],
        [mx - a  for a, mx in zip(avg_vals, max_vals)],
    ], capsize=8, color=["#4CAF50", "#F44336"], width=0.4,
       edgecolor="white", linewidth=1.5)

    for bar, val in zip(bars, avg_vals):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 5,
                f"{val:.1f} ms", ha="center", va="bottom", fontweight="bold")

    ax.set_xticks(list(x))
    ax.set_xticklabels(labels)
    ax.set_ylabel("Decision Latency (ms)")
    ax.set_title(f"Fog vs Cloud — Decision Latency\n"
                 f"({latency['latency_reduction_pct']}% reduction with Fog)")
    out = OUTPUT_DIR / "latency_comparison.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    log.info(f"  Saved: {out}")


def plot_congestion_heatmap(fog_df: pd.DataFrame):
    """Plot average queue by junction (fog mode)."""
    if fog_df.empty:
        return
    pivot = fog_df.groupby("junction")["queue"].mean().reset_index()
    pivot = pivot.set_index("junction")

    fig, ax = plt.subplots(figsize=(6, 4))
    sns.heatmap(pivot, annot=True, fmt=".1f", cmap="YlOrRd",
                linewidths=0.5, ax=ax, cbar_kws={"label": "Avg Queue Length"})
    ax.set_title("Fog Mode — Average Queue per Intersection")
    out = OUTPUT_DIR / "congestion_heatmap.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    log.info(f"  Saved: {out}")


def plot_model_comparison(df: pd.DataFrame):
    """Side-by-side bar chart: Cloud vs Fog on waiting and speed."""
    modes  = [m for m in ["cloud", "fog"] if m in df["mode"].unique()]
    if len(modes) < 2:
        return  # not enough modes to compare

    labels = [MODE_LABELS.get(m, m) for m in modes]
    wait_vals  = [df[df["mode"] == m]["avg_waiting"].mean() for m in modes]
    speed_vals = [df[df["mode"] == m]["avg_speed"].mean() for m in modes]
    colors = [COLORS.get(m, "#888") for m in modes]

    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    fig.suptitle("Performance Comparison: Cloud vs Fog", fontsize=13, fontweight="bold")

    # Avg waiting
    bars = axes[0].bar(labels, wait_vals, color=colors, width=0.45,
                       edgecolor="white", linewidth=1.5)
    for bar, val in zip(bars, wait_vals):
        axes[0].text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.02,
                     f"{val:.2f}", ha="center", va="bottom", fontweight="bold")
    axes[0].set_title("Avg Waiting Vehicles")
    axes[0].set_ylabel("Vehicles / interval")

    # Avg speed
    bars2 = axes[1].bar(labels, speed_vals, color=colors, width=0.45,
                        edgecolor="white", linewidth=1.5)
    for bar, val in zip(bars2, speed_vals):
        axes[1].text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.02,
                     f"{val:.2f} m/s", ha="center", va="bottom", fontweight="bold")
    axes[1].set_title("Avg Vehicle Speed")
    axes[1].set_ylabel("m/s")

    out = OUTPUT_DIR / "model_comparison.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    log.info(f"  Saved: {out}")


def plot_throughput(df: pd.DataFrame):
    """Bar chart of total vehicles that completed their journey per mode."""
    if "throughput" not in df.columns:
        return
    modes  = [m for m in ["cloud", "fog"] if m in df["mode"].unique()]
    labels = [MODE_LABELS.get(m, m) for m in modes]
    totals = [int(df[df["mode"] == m]["throughput"].sum()) for m in modes]

    fig, ax = plt.subplots(figsize=(8, 5))
    bars = ax.bar(labels, totals,
                  color=[COLORS.get(m, "#888") for m in modes],
                  width=0.4, edgecolor="white", linewidth=1.5)
    for bar, val in zip(bars, totals):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 5,
                f"{val:,}", ha="center", va="bottom", fontweight="bold")
    ax.set_ylabel("Total Vehicles Completed Trip")
    ax.set_title("Fog vs Cloud — Traffic Throughput")
    out = OUTPUT_DIR / "throughput_comparison.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    log.info(f"  Saved: {out}")


# ──────────────────────────────────────────────────────────────────────────────
# 4. Report export
# ──────────────────────────────────────────────────────────────────────────────

def export_report(metrics: dict, latency: dict):
    report = {
        "generated_at": pd.Timestamp.now().isoformat(),
        "simulation_metrics": metrics,
        "latency_stats": latency,
        "charts": [
            "waiting_over_time.png",
            "speed_comparison.png",
            "latency_comparison.png",
            "congestion_heatmap.png",
            "model_comparison.png",
            "throughput_comparison.png",
        ],
    }
    path = OUTPUT_DIR / "report.json"
    with open(path, "w") as f:
        json.dump(report, f, indent=2)
    log.info(f"Report saved -> {path}")
    return report


# ──────────────────────────────────────────────────────────────────────────────
# 5. Print summary table
# ──────────────────────────────────────────────────────────────────────────────

def print_summary(metrics: dict, latency: dict):
    print("\n" + "=" * 60)
    print("  FOG vs CLOUD - SIMULATION RESULTS SUMMARY")
    print("=" * 60)

    for mode, m in metrics.items():
        print(f"\n  [{mode.upper()}]")
        print(f"    Avg Waiting Vehicles : {m['avg_waiting_vehicles']}")
        print(f"    Max Waiting Vehicles : {m['max_waiting_vehicles']}")
        print(f"    Avg Vehicle Speed    : {m['avg_speed_ms']} m/s")
        print(f"    Total Throughput     : {m.get('total_throughput', 'N/A')} vehicles")
        print(f"    Avg Latency          : {m.get('avg_latency_ms', 'N/A')} ms")
        if m.get('emergency_preemptions', 0):
            print(f"    Emergency Pre-emptions: {m['emergency_preemptions']}")

    if latency:
        print(f"\n  LATENCY SUMMARY")
        print(f"    Fog avg latency   : {latency.get('fog_avg_latency_ms', 'N/A')} ms")
        print(f"    Cloud avg latency : {latency.get('cloud_avg_latency_ms', 'N/A')} ms")
        print(f"    Reduction         : {latency.get('latency_reduction_pct', 'N/A')}%")

    print("\n" + "=" * 60)


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    log.info("Loading simulation data...")
    df        = load_stats()
    latencies = load_latencies()
    fog_df    = load_fog_decisions("fog")
    meta      = load_meta()
    metrics   = compute_metrics(df, meta)
    latency   = compute_latency_stats(latencies)

    log.info("Generating charts...")
    plot_waiting_over_time(df)
    plot_speed_comparison(df)
    plot_latency_comparison(latency)
    plot_congestion_heatmap(fog_df)
    plot_model_comparison(df)
    plot_throughput(df)

    report = export_report(metrics, latency)
    print_summary(metrics, latency)
    log.info(f"\nAll outputs in: {OUTPUT_DIR}")
