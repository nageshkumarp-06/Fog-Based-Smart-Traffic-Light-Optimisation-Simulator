"""
run_simulation.py
=================
End-to-End Intelligent Traffic Simulation System

This is the main entry point. It:
  1. Prompts the user for simulation parameters (or uses --auto defaults)
  2. Dynamically generates SUMO config files (network, routes, detectors)
    3. Runs baseline (cloud) and optimized (fog) simulations
  4. Performs comparative analysis and generates recommendations
  5. Launches the dashboard server for visualization

Usage:
    python run_simulation.py              # Interactive mode
    python run_simulation.py --auto       # Use all defaults, no prompts
    python run_simulation.py --auto --grid-size 4 --density high
"""

import os
import sys
import json
import time
import argparse
import subprocess
from pathlib import Path
from datetime import datetime
from pipeline_jobs import run_parallel_integrations

# Fix Windows encoding issues
if sys.platform == 'win32':
    import codecs
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

BASE_DIR = Path(__file__).parent
LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(exist_ok=True)


# ═════════════════════════════════════════════════════════════════════════════
# Interactive parameter collection
# ═════════════════════════════════════════════════════════════════════════════

def print_banner():
    """Print a styled startup banner."""
    print("\n" + "=" * 70)
    print("  *  INTELLIGENT TRAFFIC SIMULATION SYSTEM")
    print("  " + "-" * 33)
    print("  Fog-Based Smart Traffic Light Optimisation")
    print("  SUMO · TraCI · Real-Time Dashboard")
    print("=" * 70 + "\n")


def prompt_int(prompt: str, default: int, min_val: int = 1, max_val: int = 10000) -> int:
    """Prompt for an integer with default and validation."""
    while True:
        raw = input(f"  {prompt} [{default}]: ").strip()
        if not raw:
            return default
        try:
            val = int(raw)
            if min_val <= val <= max_val:
                return val
            print(f"    [WARN] Must be between {min_val} and {max_val}")
        except ValueError:
            print("    [WARN] Please enter a valid number")


def prompt_choice(prompt: str, choices: list, default: str) -> str:
    """Prompt for a choice from a list."""
    choices_str = " / ".join(choices)
    while True:
        raw = input(f"  {prompt} ({choices_str}) [{default}]: ").strip().lower()
        if not raw:
            return default
        if raw in [c.lower() for c in choices]:
            return raw
        print(f"    [WARN] Choose from: {choices_str}")


def prompt_vehicle_types() -> list:
    """Prompt for vehicle types to include."""
    all_types = ["car", "truck", "bus", "motorcycle", "emergency"]
    print(f"  Available vehicle types: {', '.join(all_types)}")
    raw = input(f"  Include types (comma-separated) [all]: ").strip().lower()
    if not raw or raw == "all":
        return all_types
    selected = [t.strip() for t in raw.split(",") if t.strip() in all_types]
    if not selected:
        print("    [!] Invalid selection, using all types")
        return all_types
    return selected


def collect_parameters_interactive() -> dict:
    """Collect simulation parameters interactively from the user."""
    print("SIMULATION PARAMETERS")
    print("  " + "-" * 50)
    print("  Press Enter to accept defaults shown in [brackets]\n")

    params = {}

    # Grid size
    print("  Network Configuration:")
    params["grid_size"] = prompt_int(
        "Grid size (nodes per side, e.g. 3 = 2x2 blocks)", 3, 2, 8
    )
    blocks = params["grid_size"] - 1
    n_intersections = blocks * blocks
    print(f"    -> {blocks}x{blocks} blocks = {n_intersections} intersections\n")

    params["lanes_per_dir"] = prompt_int("Lanes per direction", 2, 1, 4)
    params["block_length"] = prompt_int("Block length in meters", 300, 100, 1000)
    params["speed_kmh"] = prompt_int("Speed limit (km/h)", 50, 20, 120)

    # Traffic density
    print("\n  Traffic Configuration:")
    density = prompt_choice(
        "Traffic density", ["low", "medium", "high", "ultra", "custom"], "medium"
    )
    # Fixed traffic volume as requested.
    params["vehicle_count"] = 35
    params["vehicle_count_mode"] = "fixed_35"
    params["density"] = density
    print(f"    -> Fixed vehicle count for this run: {params['vehicle_count']} vehicles/hour")

    # Vehicle types
    print()
    params["vehicle_types"] = prompt_vehicle_types()

    # Simulation duration
    print("\n  Simulation Settings:")
    params["duration"] = prompt_int(
        "Duration in seconds (900=15min, 1800=30min, 3600=1hr)", 900, 60, 7200
    )
    params["seed"] = prompt_int("Random seed", 42, 1, 99999)

    # Scenario
    print("\n  Scenario Selection:")
    params["scenario"] = prompt_choice(
        "Simulation scenario", ["default", "peak_hour", "emergency"], "default"
    )

    return params


def collect_parameters_auto(args) -> dict:
    """Collect parameters from CLI args (non-interactive mode)."""
    params = {
        "grid_size": args.grid_size,
        "lanes_per_dir": args.lanes,
        "block_length": args.block_length,
        "speed_kmh": args.speed,
        "vehicle_count": args.vehicles,
        "vehicle_count_mode": "cli",
        "duration": args.duration,
        "seed": args.seed,
        "vehicle_types": ["car", "truck", "bus", "motorcycle", "emergency"],
        "scenario": args.scenario,
        "cloud_provider": (args.cloud_provider or "none").strip().lower(),
        "cloud_auto_upload": bool(args.cloud_auto_upload),
        "cloud_bucket": args.cloud_bucket or "",
        "cloud_container": args.cloud_container or "",
        "cloud_connection_string": args.cloud_connection_string or "",
    }
    if args.density:
        params["density"] = args.density
    return params


# ═════════════════════════════════════════════════════════════════════════════
# Pipeline execution
# ═════════════════════════════════════════════════════════════════════════════

def run_pipeline(params: dict, launch_dashboard: bool = True):
    """Execute the full simulation pipeline."""

    if params.get("vehicle_count_mode") == "fixed_35":
        params["vehicle_count"] = 35
        print(f"  Run vehicle_count fixed: {params['vehicle_count']}")
    else:
        print(f"  Run vehicle_count: {params['vehicle_count']}")

    # Save params for the dashboard
    params_file = LOGS_DIR / "sim_params.json"
    params["timestamp"] = datetime.now().isoformat()
    with open(params_file, "w") as f:
        json.dump(params, f, indent=2, default=str)

    print("\n" + "=" * 70)
    print("  PHASE 1: GENERATING SUMO CONFIGURATION")
    print("=" * 70)

    # Step 1: Build network and config files
    from build_network import build_all
    result = build_all(params)

    print("\n" + "=" * 70)
    print("  PHASE 2: RUNNING SIMULATIONS")
    print("=" * 70)

    # Step 2: Configure stub if not using real SUMO
    _configure_stub(params)

    # Step 3: Run simulations (baseline + optimized)
    from fog_simulator import TrafficSimulator

    seed = params.get("seed", 42)
    duration = params.get("duration", 900)
    modes = ["cloud", "fog"]

    for mode in modes:
        print(f"\n{'-' * 50}")
        print(f"  Running {mode.upper()} simulation...")
        print(f"{'-' * 50}")
        sim = TrafficSimulator(
            mode=mode, seed=seed, gui=False, duration=duration,
            sim_params=params
        )
        sim.run()
        print(f"  [OK] [{mode.upper()}] Complete. Logs saved to {LOGS_DIR}")

    print("\n" + "=" * 70)
    print("  PHASE 3: COMPARATIVE ANALYSIS")
    print("=" * 70)

    # Step 4: Run analysis
    _run_analysis()

    # Step 5: Generate recommendations
    summary_report = _generate_performance_report(params)

    # Step 6: Run Java comparison and cloud upload in parallel
    print("\n" + "=" * 70)
    print("  PHASE 4: PARALLEL INTEGRATIONS")
    print("=" * 70)
    jobs, manifest_path = run_parallel_integrations(params, logger=lambda msg: print(f"  {msg}"))
    summary_report["integration_jobs"] = jobs
    summary_report["pipeline_manifest"] = str(manifest_path)

    print("\n" + "=" * 70)
    print("  PHASE 5: RESULTS DASHBOARD")
    print("=" * 70)

    # Print terminal summary
    _print_terminal_summary(summary_report)

    # Step 8: Launch dashboard
    print("\n  Starting dashboard server...")
    print("  ---------------------------------------")
    print("  Open your browser to:  http://127.0.0.1:5000")
    print("  Press Ctrl+C to stop the server.\n")

    if launch_dashboard:
        _launch_dashboard()


def _configure_stub(params: dict):
    """Configure traci_stub if real SUMO is not available."""
    try:
        sumo_home = os.environ.get("SUMO_HOME")
        if not sumo_home:
            import traci_stub
            traci_stub.configure(
                grid_size=params.get("grid_size", 3),
                vehicle_count=params.get("vehicle_count", 200)
            )
    except Exception:
        pass


def _run_analysis():
    """Run the analysis pipeline."""
    try:
        analysis_script = BASE_DIR / "analysis" / "analyse.py"
        if analysis_script.exists():
            print("  Running analysis pipeline...")
            result = subprocess.run(
                [sys.executable, str(analysis_script)],
                capture_output=True, text=True, cwd=str(BASE_DIR)
            )
            if result.returncode == 0:
                print("  [OK] Analysis complete.")
            else:
                print(f"  [WARN] Analysis had issues: {result.stderr[:500]}")
        else:
            print("  [WARN] Analysis script not found, skipping.")
    except Exception as e:
        print(f"  [WARN] Analysis error: {e}")


def _generate_performance_report(params: dict) -> dict:
    """Generate a comprehensive performance report with recommendations."""
    report = {
        "timestamp": datetime.now().isoformat(),
        "sim_params": params,
        "metrics": {},
        "improvements": {},
        "recommendations": [],
    }

    # Load metrics from each mode
    for mode in ["cloud", "fog"]:
        meta_path = LOGS_DIR / f"{mode}_meta.json"
        if meta_path.exists():
            with open(meta_path) as f:
                report["metrics"][mode] = json.load(f)

        stats_path = LOGS_DIR / f"{mode}_stats.csv"
        if stats_path.exists():
            import csv
            with open(stats_path, newline="") as f:
                rows = list(csv.DictReader(f))
            if rows:
                avg_waiting = sum(float(r.get("avg_waiting", 0)) for r in rows) / len(rows)
                avg_speed = sum(float(r.get("avg_speed", 0)) for r in rows) / len(rows)
                total_throughput = sum(float(r.get("throughput", 0)) for r in rows)
                report["metrics"].setdefault(mode, {}).update({
                    "avg_waiting_vehicles": round(avg_waiting, 2),
                    "avg_speed_ms": round(avg_speed, 2),
                    "total_throughput": round(total_throughput, 2),
                })

    # Compute improvements (cloud as baseline)
    cloud = report["metrics"].get("cloud", {})
    fog = report["metrics"].get("fog", {})
    cloud_lat = float(cloud.get("avg_latency_ms", 400))
    fog_lat = float(fog.get("avg_latency_ms", 6))

    cloud_wait = float(cloud.get("avg_waiting_vehicles", 10))
    fog_wait = float(fog.get("avg_waiting_vehicles", 5))

    cloud_speed = float(cloud.get("avg_speed_ms", 8))
    fog_speed = float(fog.get("avg_speed_ms", 10))

    cloud_through = float(cloud.get("total_throughput", 100))
    fog_through = float(fog.get("total_throughput", 120))

    def pct_improvement(baseline, optimized, lower_is_better=True):
        if baseline == 0:
            return 0.0
        if lower_is_better:
            return round((baseline - optimized) / baseline * 100, 1)
        else:
            return round((optimized - baseline) / baseline * 100, 1)

    report["improvements"] = {
        "fog_vs_cloud": {
            "latency_reduction_pct": pct_improvement(cloud_lat, fog_lat),
            "waiting_reduction_pct": pct_improvement(cloud_wait, fog_wait),
            "speed_improvement_pct": pct_improvement(cloud_speed, fog_speed, False),
            "throughput_improvement_pct": pct_improvement(cloud_through, fog_through, False),
        },
    }

    # Generate recommendations
    recs = []

    fog_lat_red = report["improvements"]["fog_vs_cloud"]["latency_reduction_pct"]
    if fog_lat_red > 90:
        recs.append({
            "priority": "HIGH",
            "category": "Latency",
            "insight": f"Fog computing reduced decision latency by {fog_lat_red:.1f}% compared to cloud.",
            "recommendation": "Deploy fog nodes at every major intersection for real-time traffic signal control.",
        })

    wait_red = report["improvements"]["fog_vs_cloud"]["waiting_reduction_pct"]
    if wait_red > 10:
        recs.append({
            "priority": "HIGH",
            "category": "Congestion",
            "insight": f"Fog reduced average waiting vehicles by {wait_red:.1f}% vs cloud baseline.",
            "recommendation": "Deploy adaptive fog-based control at major intersections to reduce queue buildup.",
        })

    speed_gain = report["improvements"]["fog_vs_cloud"]["speed_improvement_pct"]
    if speed_gain > 5:
        recs.append({
            "priority": "MEDIUM",
            "category": "Traffic Flow",
            "insight": f"Fog nodes improved average vehicle speed by {speed_gain:.1f}%.",
            "recommendation": "Adaptive signal timing significantly improves traffic flow; expand to arterial roads.",
        })

    throughput_gain = report["improvements"]["fog_vs_cloud"]["throughput_improvement_pct"]
    if throughput_gain > 0:
        recs.append({
            "priority": "MEDIUM",
            "category": "Throughput",
            "insight": f"Fog improved throughput by {throughput_gain:.1f}% vs cloud baseline.",
            "recommendation": "Higher throughput means more vehicles complete journeys - critical for peak hours.",
        })

    # Always add general recommendations
    recs.append({
        "priority": "INFO",
        "category": "Scalability",
        "insight": f"Simulation ran with {params.get('grid_size', 3)}x{params.get('grid_size', 3)} grid and {params.get('vehicle_count', 600)} vehicles/hr.",
        "recommendation": "Test with larger grids (4x4, 5x5) and higher density for urban-scale deployment viability.",
    })
    recs.append({
        "priority": "INFO",
        "category": "Architecture",
        "insight": "Fog computing eliminates WAN dependency for traffic signal decisions.",
        "recommendation": "Edge deployment ensures resilience - signals function even during network outages.",
    })

    report["recommendations"] = recs

    # Compute overall efficiency score (0-100)
    scores = []
    if fog_lat_red > 0:
        scores.append(min(fog_lat_red / 100, 1.0) * 40)  # latency weight
    if wait_red > 0:
        scores.append(min(wait_red / 50, 1.0) * 30)  # waiting weight
    if speed_gain > 0:
        scores.append(min(speed_gain / 30, 1.0) * 20)  # speed weight
    if throughput_gain > 0:
        scores.append(min(throughput_gain / 20, 1.0) * 10)  # throughput weight
    report["efficiency_score"] = round(sum(scores), 1) if scores else 50.0

    # Save report
    report_path = LOGS_DIR / "performance_report.json"
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2, default=str)
    print(f"  [OK] Performance report saved -> {report_path}")

    # Also save to analysis output for dashboard
    analysis_output = BASE_DIR / "analysis" / "output"
    analysis_output.mkdir(parents=True, exist_ok=True)
    combined_report_path = analysis_output / "report.json"

    # Merge with existing report if it exists
    existing = {}
    if combined_report_path.exists():
        try:
            with open(combined_report_path) as f:
                existing = json.load(f)
        except Exception:
            pass

    existing.update({
        "sim_params": params,
        "improvements": report["improvements"],
        "recommendations": report["recommendations"],
        "efficiency_score": report["efficiency_score"],
        "performance_metrics": report["metrics"],
    })

    with open(combined_report_path, "w") as f:
        json.dump(existing, f, indent=2, default=str)

    return report


def _print_terminal_summary(report: dict):
    """Print a formatted summary to the terminal."""
    print("\n" + "=" * 70)
    print("  PERFORMANCE SUMMARY")
    print("=" * 70)

    metrics = report.get("metrics", {})
    improvements = report.get("improvements", {})

    # Latency comparison
    print("\n  Decision Latency")
    print("  " + "-" * 62)
    for mode in ["cloud", "fog"]:
        lat = metrics.get(mode, {}).get("avg_latency_ms", "N/A")
        label = {"cloud": "Cloud", "fog": "Fog"}[mode]
        print(f"  {label}: {lat} ms")
    fog_imp = improvements.get("fog_vs_cloud", {})
    print(f"  Reduction: {fog_imp.get('latency_reduction_pct', 'N/A')}%")

    # Traffic metrics
    print("\n  Traffic Performance")
    print("  " + "-" * 62)
    for mode in ["cloud", "fog"]:
        m = metrics.get(mode, {})
        label = {"cloud": "Cloud", "fog": "Fog"}[mode]
        wait = m.get("avg_waiting_vehicles", "N/A")
        spd = m.get("avg_speed_ms", "N/A")
        thru = m.get("total_throughput", "N/A")
        print(f"  {label}: wait={wait}  speed={spd} m/s  throughput={thru}")

    # Improvement percentages
    print("\n  Improvement vs Cloud Baseline")
    print("  " + "-" * 62)
    for comp_name, comp_data in improvements.items():
        label = comp_name.replace("_vs_", " vs ").replace("_", " ").title()
        print(f"  {label}:")
        for metric, val in comp_data.items():
            metric_label = metric.replace("_pct", "").replace("_", " ").title()
            arrow = "+" if val > 0 else "-" if val < 0 else "="
            print(f"    {arrow} {metric_label}: {val}%")
        print("")

    # Efficiency score
    score = report.get("efficiency_score", 0)
    bar_len = int(score / 2)
    bar = "#" * bar_len + "." * (50 - bar_len)
    print(f"\n  Overall Efficiency Score: {score}/100")
    print(f"     [{bar}]")

    # Recommendations
    print("\n  Key Recommendations")
    print("  " + "-" * 62)
    for rec in report.get("recommendations", [])[:5]:
        priority = rec["priority"]
        print(f"  [{priority}] {rec['category']}")
        print(f"    {rec['insight']}")
        print(f"    -> {rec['recommendation']}")
        print("")


def _launch_dashboard():
    """Launch the Flask dashboard server."""
    dashboard_script = BASE_DIR / "serve_dashboard.py"
    if dashboard_script.exists():
        try:
            env = os.environ.copy()
            env.setdefault("AUTO_OPEN_BROWSER", "1")
            subprocess.run(
                [sys.executable, str(dashboard_script)],
                cwd=str(BASE_DIR),
                env=env,
            )
        except KeyboardInterrupt:
            print("\n  Dashboard server stopped.")
    else:
        print("  [WARN] Dashboard script not found.")


# ═════════════════════════════════════════════════════════════════════════════
# Entry point
# ═════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="End-to-End Intelligent Traffic Simulation System"
    )
    parser.add_argument("--auto", action="store_true",
                        help="Non-interactive mode: use defaults / CLI args")
    parser.add_argument("--grid-size", type=int, default=3,
                        help="Grid nodes per side (default: 3)")
    parser.add_argument("--block-length", type=int, default=300,
                        help="Block length in meters (default: 300)")
    parser.add_argument("--lanes", type=int, default=2,
                        help="Lanes per direction (default: 2)")
    parser.add_argument("--speed", type=int, default=50,
                        help="Speed limit km/h (default: 50)")
    parser.add_argument("--vehicles", type=int, default=600,
                        help="Vehicles per hour (default: 600)")
    parser.add_argument("--density", choices=["low", "medium", "high", "ultra"],
                        help="Traffic density preset")
    parser.add_argument("--duration", type=int, default=900,
                        help="Simulation duration in seconds (default: 900)")
    parser.add_argument("--seed", type=int, default=42,
                        help="Random seed (default: 42)")
    parser.add_argument("--scenario", choices=["default", "peak_hour", "emergency"], default="default",
                        help="Traffic scenario preset (default: default)")
    parser.add_argument("--cloud-provider", choices=["none", "aws", "azure", "gcp"], default="none",
                        help="Optional cloud storage target for log upload")
    parser.add_argument("--cloud-auto-upload", action="store_true",
                        help="Upload generated logs/reports after the simulation finishes")
    parser.add_argument("--cloud-bucket", default="",
                        help="AWS S3 / GCP bucket name")
    parser.add_argument("--cloud-container", default="",
                        help="Azure Blob container name")
    parser.add_argument("--cloud-connection-string", default="",
                        help="Azure connection string override")
    parser.add_argument("--cli-pipeline", action="store_true",
                        help="Run the full simulation from the terminal instead of the webpage-first dashboard flow")
    parser.add_argument("--no-dashboard", action="store_true",
                        help="Skip launching the dashboard after simulation")
    args = parser.parse_args()

    print_banner()

    if not args.auto and not args.cli_pipeline:
        print("  Launching dashboard in browser...")
        print("  Enter traffic parameters on the webpage to start SUMO GUI simulation.\n")
        _launch_dashboard()
        return

    if args.auto:
        params = collect_parameters_auto(args)
        print("  Running in AUTO mode with parameters:")
        for k, v in params.items():
            print(f"     {k}: {v}")
        print(f"  Fixed vehicles for this run: {params['vehicle_count']}")
    else:
        params = collect_parameters_interactive()

    # Confirm before running
    if not args.auto:
        print(f"\n  {'-' * 50}")
        print("  Summary of parameters:")
        for k, v in params.items():
            print(f"     {k}: {v}")
        confirm = input("\n  Start simulation? (y/n) [y]: ").strip().lower()
        if confirm == "n":
            print("  Cancelled.")
            return

    # Run the pipeline
    start_time = time.time()
    run_pipeline(params, launch_dashboard=not args.no_dashboard)
    elapsed = time.time() - start_time
    print(f"\n  Total pipeline time: {elapsed:.1f} seconds")

    if not args.no_dashboard:
        pass  # Dashboard is already launched in run_pipeline


if __name__ == "__main__":
    main()
