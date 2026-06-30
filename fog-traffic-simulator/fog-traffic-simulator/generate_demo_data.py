"""
generate_demo_data.py
=====================
Generates realistic mock simulation logs for the Fog vs Cloud traffic simulator.

Use this if SUMO is not installed and you want to:
  - Run the analysis pipeline  (python analysis/analyse.py)
  - See charts and the report.json
  - Open the dashboard with real data

Run:
    python generate_demo_data.py
Then:
    python analysis/analyse.py
Then open dashboard/index.html
"""

import csv
import json
import random
import math
from pathlib import Path
from datetime import datetime

random.seed(42)

BASE_DIR = Path(__file__).parent
LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(exist_ok=True)

SIM_DURATION     = 3600   # seconds
STATS_INTERVAL   = 60     # every 60s
INTERSECTIONS    = ["J0", "J1", "J2", "J3"]

# ── Helpers ───────────────────────────────────────────────────────────────────

def gaussian_noise(base, sigma):
    return max(0.0, random.gauss(base, sigma))

def traffic_pattern(t, peak1=1800, peak2=3000, width=400):
    """Double-Gaussian rush hour demand curve."""
    return (
        math.exp(-((t - peak1) ** 2) / (2 * width ** 2)) +
        0.6 * math.exp(-((t - peak2) ** 2) / (2 * width ** 2))
    )

# ── Generate stats CSVs ───────────────────────────────────────────────────────

def gen_stats(mode: str):
    """
    Generate interval stats matching TrafficSimulator._save_logs() output:
    mode, sim_time, steps, total_waiting, avg_waiting, avg_speed_sum, avg_speed, wall_elapsed
    """
    rows = []
    wall = 0.0

    for t in range(STATS_INTERVAL, SIM_DURATION + 1, STATS_INTERVAL):
        demand  = traffic_pattern(t)

        if mode == "fog":
            # Fog: adaptive → lower queues, higher speed
            avg_waiting = gaussian_noise(3.5 + 8 * demand, 1.0)
            avg_speed   = gaussian_noise(11.0 - 2.5 * demand, 0.5)
        else:
            # Cloud: static TL + high latency → more queue, lower speed
            avg_waiting = gaussian_noise(7.5 + 16 * demand, 1.5)
            avg_speed   = gaussian_noise(8.0 - 3.5 * demand, 0.6)

        avg_waiting = max(0.0, avg_waiting)
        avg_speed   = max(0.5, avg_speed)

        wall += random.uniform(0.8, 1.4)
        rows.append({
            "mode":          mode,
            "sim_time":      t,
            "steps":         STATS_INTERVAL,
            "total_waiting": int(avg_waiting * STATS_INTERVAL),
            "avg_waiting":   round(avg_waiting, 2),
            "avg_speed_sum": round(avg_speed * STATS_INTERVAL, 2),
            "avg_speed":     round(avg_speed, 2),
            "wall_elapsed":  round(wall, 2),
        })

    path = LOGS_DIR / f"{mode}_stats.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"  ✅ {path.relative_to(BASE_DIR)}  ({len(rows)} intervals)")


# ── Generate fog decisions JSON ───────────────────────────────────────────────

def gen_fog_decisions():
    """
    Generate fog_decisions.json matching FogNode.apply_decision() output.
    """
    decisions = []
    for t in range(0, SIM_DURATION, 30):           # every 30 sim-seconds
        demand = traffic_pattern(t)
        for jid in INTERSECTIONS:
            q       = int(gaussian_noise(5 * demand, 2))
            latency = random.uniform(2.0, 10.0)
            duration = max(15, min(60, 15 + q * 2))
            decisions.append({
                "sim_step":   t,
                "junction":   jid,
                "queue":      q,
                "duration":   duration,
                "latency_ms": round(latency, 3),
            })

    path = LOGS_DIR / "fog_decisions.json"
    with open(path, "w") as f:
        json.dump(decisions, f, indent=2)
    print(f"  ✅ {path.relative_to(BASE_DIR)}  ({len(decisions)} decisions)")


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n🔧 Generating demo simulation data...")
    gen_stats("fog")
    gen_stats("cloud")
    gen_fog_decisions()
    print("\n🎉 Demo data ready in logs/")
    print("   Next: python analysis/analyse.py")
    print("   Then: open dashboard/index.html\n")
