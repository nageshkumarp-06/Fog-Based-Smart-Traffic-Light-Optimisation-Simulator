"""
serve_dashboard.py
==================
Lightweight Flask server to serve the dashboard + real simulation data.

Run:
    python serve_dashboard.py
Then open:
    http://127.0.0.1:5000

This avoids browser CORS restrictions that block file:// access to report.json.
"""

import os
import json
import sys
import csv
import threading
import subprocess
import queue
import io
import webbrowser
from pathlib import Path
from flask import Flask, send_from_directory, jsonify, render_template_string, request, Response
from pipeline_jobs import run_parallel_integrations

BASE_DIR = Path(__file__).parent
DASHBOARD_DIR = BASE_DIR / "dashboard"
REPORT_PATH   = BASE_DIR / "analysis" / "output" / "report.json"
CHARTS_DIR    = BASE_DIR / "analysis" / "output"
LOGS_DIR      = BASE_DIR / "logs"

app = Flask(__name__, static_folder=str(DASHBOARD_DIR))

# ── Simulation state ──────────────────────────────────────────────────────────
_sim_state = {
    "running": False,
    "phase": "idle",      # idle | building | simulating | analysing | done | error
    "progress": 0,        # 0-100
    "log": [],            # list of log strings
    "error": None,
}
_sim_lock = threading.Lock()
_sim_log_queue: queue.Queue = queue.Queue()
_sim_stop_event = threading.Event()


def _clear_log_queue():
    while True:
        try:
            _sim_log_queue.get_nowait()
        except queue.Empty:
            break


def _reset_runtime_state(clear_logs: bool = False):
    with _sim_lock:
        _sim_state.update({"running": False, "phase": "idle", "progress": 0, "error": None})
        if clear_logs:
            _sim_state["log"] = []
    if clear_logs:
        _clear_log_queue()


import re

# Telemetry regex: matches optional prefix + "[MODE] t= Xs | waiting= X.X | speed=X.X m/s | throughput= X"
RE_TELEMETRY = re.compile(
    r"(?:SIM\s*>\s*)?\[(CLOUD|FOG)\].*?t=\s*(\d+)s.*?waiting=\s*([\d.]+).*?speed=\s*([\d.]+)\s*m/s.*?throughput=\s*(\d+).*?active=\s*(\d+)",
    re.IGNORECASE,
)

def _sim_log(msg: str):
    try:
        clean_msg = msg.encode('utf-8', 'ignore').decode('utf-8').strip()
    except Exception:
        clean_msg = str(msg).strip()
    
    if not clean_msg: return
    
    # Check for telemetry
    tel_match = RE_TELEMETRY.search(clean_msg)
    telemetry_obj = None
    if tel_match:
        mode, t, waiting, speed, throughput, active_vehicles = tel_match.groups()
        telemetry_obj = {
            "type": "telemetry",
            "mode": mode.lower(),
            "t": int(t),
            "waiting": float(waiting),
            "speed": float(speed),
            "throughput": int(throughput),
            "active_vehicles": int(active_vehicles),
        }

    with _sim_lock:
        # Avoid duplicate consecutive messages
        if _sim_state["log"] and _sim_state["log"][-1] == clean_msg:
            return
        _sim_state["log"].append(clean_msg)
        if len(_sim_state["log"]) > 500:
            _sim_state["log"] = _sim_state["log"][-400:]
    
    # If we have telemetry, send the object; otherwise send the string
    if telemetry_obj:
        _sim_log_queue.put(telemetry_obj)
    else:
        _sim_log_queue.put(clean_msg)


class StreamToLogger:
    def __init__(self, prefix=""):
        self.prefix = prefix
    def write(self, buf):
        for line in buf.rstrip().splitlines():
            _sim_log(f"{self.prefix}{line.rstrip()}")
    def flush(self):
        pass


def _run_streamed_subprocess(cmd, cwd=None, prefix=""):
    """Run a subprocess and stream its output to the dashboard log."""
    try:
        process = subprocess.Popen(
            cmd, cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1, universal_newlines=True,
            encoding='utf-8'
        )
        for line in process.stdout:
            if line:
                _sim_log(f"{prefix}{line.rstrip()}")
        process.wait()
        return process.returncode
    except Exception as e:
        _sim_log(f"[ERROR] Subprocess error ({cmd[0]}): {e}")
        return 1


def _has_stats_data() -> bool:
    """Return True if at least one mode has interval stats rows."""
    for mode in ("cloud", "fog"):
        stats_path = LOGS_DIR / f"{mode}_stats.csv"
        if not stats_path.exists():
            continue
        try:
            with open(stats_path, newline="") as f:
                rows = list(csv.DictReader(f))
            if rows:
                return True
        except Exception:
            continue
    return False


def _run_simulation_thread(params: dict):
    """Background thread that runs the full simulation pipeline."""
    # Force UTF-8 for this process and any spawned children
    os.environ["PYTHONIOENCODING"] = "utf-8"
    try:
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(encoding='utf-8')
        if hasattr(sys.stderr, 'reconfigure'):
            sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

    _sim_stop_event.clear()
    with _sim_lock:
        _sim_state.update({"running": True, "phase": "building", "progress": 5,
                           "log": [], "error": None})
    try:
        stopped_early = False
        finalize_comparison = False
        _sim_log(
            "[PARAMS] "
            f"grid={params.get('grid_size')}x{params.get('grid_size')}, "
            f"vehicles_total={params.get('target_total_vehicles', params.get('vehicle_count'))}, "
            f"duration={params.get('duration')}s, gui={params.get('gui')}, "
            f"cloud_distance_km={params.get('cloud_distance_km', 'n/a')}, "
            f"fog_distance_km={params.get('fog_distance_km', 'n/a')}, "
            f"types={','.join(params.get('vehicle_types', []))}"
        )
        _sim_log("[BUILD] Building SUMO network configuration...")
        with _sim_lock:
            _sim_state["phase"] = "building"
            _sim_state["progress"] = 10

        # Step 1: Build network
        sys.path.insert(0, str(BASE_DIR))
        from build_network import build_all
        build_all(params)
        _sim_log("[OK] Network configuration built.")

        if _sim_stop_event.is_set():
            finalize_comparison = True
            _sim_stop_event.clear()
            _sim_log("[STOP] Stop requested during build. Running accelerated Cloud+Fog finalize pass...")

        with _sim_lock:
            _sim_state["phase"] = "simulating"
            _sim_state["progress"] = 20

        # Step 2: Configure stub
        try:
            sumo_home = os.environ.get("SUMO_HOME")
            if not sumo_home:
                import traci_stub
                traci_stub.configure(
                    grid_size=params.get("grid_size", 3),
                    vehicle_count=params.get("vehicle_count", 35)
                )
        except Exception:
            pass

        # Step 3: Run simulations
        from fog_simulator import TrafficSimulator

        # Capture internal simulator prints
        old_stdout = sys.stdout
        sys.stdout = StreamToLogger("SIM > ")

        try:
            modes = ["cloud", "fog"]
            gui_enabled = bool(params.get("gui", False))
            if gui_enabled:
                # Open SUMO GUI as soon as the run starts for better UX.
                modes = ["fog", "cloud"]
            for i, mode in enumerate(modes):
                if stopped_early:
                    break
                _sim_log(f"[RUN] Starting {mode.upper()} simulation mode...")
                with _sim_lock:
                    _sim_state["progress"] = 20 + i * 22
                run_duration = int(params.get("duration", 900))
                if finalize_comparison:
                    run_duration = max(90, min(run_duration, 180))
                    _sim_log(f"[STOP] Accelerated finalize active for {mode.upper()} ({run_duration}s, headless).")

                use_gui = gui_enabled and mode == "fog" and not finalize_comparison
                if use_gui:
                    _sim_log(f"[GUI] Opening SUMO GUI for {mode.upper()} mode...")
                sim = TrafficSimulator(
                    mode=mode,
                    seed=params.get("seed", 42),
                    gui=use_gui,
                    duration=run_duration,
                    sim_params=params,
                    should_stop=lambda: _sim_stop_event.is_set() and not finalize_comparison,
                )
                run_result = sim.run() or {}
                _sim_log(f"[OK] {mode.upper()} mode completed.")
                if use_gui and bool(run_result.get("closed_by_user", False)):
                    _sim_log("[GUI] SUMO window closed by user. Continuing remaining mode for full comparison...")
                if _sim_stop_event.is_set():
                    finalize_comparison = True
                    _sim_stop_event.clear()
                    _sim_log("[STOP] Stop requested. Completing remaining mode(s) for Cloud+Fog comparison output...")
        finally:
            sys.stdout = old_stdout

        with _sim_lock:
            _sim_state["phase"] = "analysing"
            _sim_state["progress"] = 88

        if _has_stats_data():
            # Step 4: Run analysis
            _sim_log("[ANALYSIS] Running comparative analytics...")
            analysis_script = BASE_DIR / "analysis" / "analyse.py"
            if analysis_script.exists():
                _run_streamed_subprocess([sys.executable, str(analysis_script)], prefix="ANALYSIS > ")

            # Step 5: Generate performance report
            _sim_log("[REPORT] Finalizing performance reports...")
            _generate_perf_report(params)
        else:
            _sim_log("[WARN] No stats data available yet; analysis/report skipped.")

        # Step 6: Run Java comparison and cloud upload in parallel only on full completion
        if not stopped_early and not finalize_comparison:
            _sim_log("[PIPELINE] Running Java comparison and cloud sync jobs...")
            jobs, manifest_path = run_parallel_integrations(params, logger=_sim_log)
            _sim_log(f"[OK] Integration jobs complete: {', '.join(sorted(jobs.keys()))}")
            _sim_log(f"[OK] Pipeline manifest saved -> {manifest_path}")
        else:
            _sim_log("[STOP] Integration jobs skipped to publish KPI results faster.")

        with _sim_lock:
            _sim_state.update({"running": False, "phase": "done", "progress": 100})
        if stopped_early:
            _sim_log("[OK] Partial analysis generated. Dashboard updated.")
        elif finalize_comparison:
            _sim_log("[OK] All simulations complete. Cloud+Fog comparison updated after stop.")
        else:
            _sim_log("[OK] All simulations complete. Dashboard updated.")

    except Exception as e:
        import traceback
        err = traceback.format_exc()
        _sim_log(f"[ERROR] {e}")
        with _sim_lock:
            _sim_state.update({"running": False, "phase": "error",
                               "progress": 0, "error": str(e)})
    finally:
        _sim_stop_event.clear()


def _generate_perf_report(params: dict):
    """Generate and save the performance_report.json."""
    report = {"timestamp": __import__("datetime").datetime.now().isoformat(),
              "sim_params": params, "metrics": {}, "improvements": {}, "recommendations": []}
    for mode in ["cloud", "fog"]:
        meta_path = LOGS_DIR / f"{mode}_meta.json"
        if meta_path.exists():
            with open(meta_path) as f:
                report["metrics"][mode] = json.load(f)
        stats_path = LOGS_DIR / f"{mode}_stats.csv"
        if stats_path.exists():
            with open(stats_path, newline="") as f:
                rows = list(csv.DictReader(f))
            if rows:
                avg_w = sum(float(r.get("avg_waiting", 0)) for r in rows) / len(rows)
                avg_s = sum(float(r.get("avg_speed", 0)) for r in rows) / len(rows)
                tot_t = sum(float(r.get("throughput", 0)) for r in rows)
                report["metrics"].setdefault(mode, {}).update({
                    "avg_waiting_vehicles": round(avg_w, 2),
                    "avg_speed_ms": round(avg_s, 2),
                    "total_throughput": round(tot_t, 2),
                })

    def pct(base, opt, lower=True):
        if base == 0: return 0.0
        return round((base - opt) / base * 100 if lower else (opt - base) / base * 100, 1)

    c = report["metrics"].get("cloud", {})
    f = report["metrics"].get("fog", {})
    cl, fl = (float(x.get("avg_latency_ms", 400)) for x in [c, f])
    cw, fw = (float(x.get("avg_waiting_vehicles", 10)) for x in [c, f])

    report["improvements"] = {
        "fog_vs_cloud":    {"latency_reduction_pct": pct(cl, fl), "waiting_reduction_pct": pct(cw, fw)},
    }
    report["efficiency_score"] = round(min(pct(cl, fl) / 100, 1.0) * 70 + min(pct(cw, fw) / 50, 1.0) * 30, 1)

    perf_path = LOGS_DIR / "performance_report.json"
    with open(perf_path, "w") as f2:
        json.dump(report, f2, indent=2, default=str)

    out_dir = BASE_DIR / "analysis" / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    combined = out_dir / "report.json"
    existing = {}
    if combined.exists():
        try:
            with open(combined) as f2:
                existing = json.load(f2)
        except Exception:
            pass
    existing.update({"sim_params": params, "improvements": report["improvements"],
                     "efficiency_score": report["efficiency_score"],
                     "performance_metrics": report["metrics"]})
    with open(combined, "w") as f2:
        json.dump(existing, f2, indent=2, default=str)


def _run_ifogsim_background():
    """Run the iFogSim Java simulation in the background."""
    ifog_dir = BASE_DIR / "ifogsim_scenario"
    try:
        # Compile
        out_dir = ifog_dir / "out"
        out_dir.mkdir(exist_ok=True)
        _run_streamed_subprocess(
            ["javac", "-d", "out", "src/org/fog/traffic/FogTrafficScenario.java"],
            cwd=ifog_dir, prefix="JAVAC > "
        )
        
        # Run
        exit_code = _run_streamed_subprocess(
            ["java", "-cp", "out", "org.fog.traffic.FogTrafficScenario"],
            cwd=ifog_dir, prefix="JAVA > "
        )
        
        if exit_code == 0:
            _sim_log("[OK] iFogSim Java analysis complete.")
        else:
            _sim_log("[WARN] iFogSim Java analysis failed or produced warnings.")
    except Exception as e:
        _sim_log(f"[WARN] iFogSim error: {e}")


def _run_cloud_upload_background(params: dict):
    """Run the cloud upload script in the background."""
    upload_script = BASE_DIR / "cloud" / "upload_logs.py"
    if not upload_script.exists():
        return
    
    provider = params.get("cloud_provider")
    bucket = params.get("cloud_bucket")
    container = params.get("cloud_container")
    
    cmd = [sys.executable, str(upload_script), "--provider", provider]
    if provider in ("aws", "gcp") and bucket: cmd += ["--bucket", bucket]
    elif provider == "azure" and container: cmd += ["--container", container]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, cwd=str(BASE_DIR))
        if result.returncode == 0:
            _sim_log("[OK] Cloud upload successful.")
        else:
            _sim_log(f"[WARN] Cloud upload warning: {result.stderr[:200]}")
    except Exception as e:
        _sim_log(f"[WARN] Cloud upload error: {e}")


def _safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def _read_stats_rows(mode: str):
    path = LOGS_DIR / f"{mode}_stats.csv"
    if not path.exists():
        return []
    rows = []
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(
                {
                    "sim_time": _safe_float(row.get("sim_time")),
                    "avg_waiting": _safe_float(row.get("avg_waiting")),
                    "avg_speed": _safe_float(row.get("avg_speed")),
                    "throughput": _safe_float(row.get("throughput")),
                    "n_vehicles": _safe_float(row.get("n_vehicles")),
                }
            )
    return rows


def _read_meta(mode: str):
    meta_path = LOGS_DIR / f"{mode}_meta.json"
    if not meta_path.exists():
        return {}
    try:
        with open(meta_path) as f:
            return json.load(f)
    except Exception:
        return {}


def _build_live_payload():
    modes = ["cloud", "fog"]
    mode_rows = {mode: _read_stats_rows(mode) for mode in modes}
    if not any(mode_rows.values()):
        return None

    simulation_metrics = {}
    queue_series = {}

    for mode in modes:
        rows = mode_rows[mode]
        if not rows:
            simulation_metrics[mode] = {
                "avg_waiting_vehicles": 0.0,
                "max_waiting_vehicles": 0.0,
                "avg_speed_ms": 0.0,
                "total_throughput": 0.0,
                "n_vehicles": 0.0,
            }
            queue_series[mode] = []
            continue

        avg_waiting = sum(r["avg_waiting"] for r in rows) / len(rows)
        max_waiting = max(r["avg_waiting"] for r in rows)
        avg_speed = sum(r["avg_speed"] for r in rows) / len(rows)
        total_throughput = sum(r["throughput"] for r in rows)
        n_vehicles = rows[-1]["n_vehicles"]

        simulation_metrics[mode] = {
            "avg_waiting_vehicles": round(avg_waiting, 2),
            "max_waiting_vehicles": round(max_waiting, 2),
            "avg_speed_ms": round(avg_speed, 2),
            "total_throughput": round(total_throughput, 2),
            "n_vehicles": round(n_vehicles, 2),
        }
        queue_series[mode] = [round(r["avg_waiting"], 2) for r in rows]

    meta_cloud = _read_meta("cloud")
    meta_fog = _read_meta("fog")

    cloud_lat = _safe_float(meta_cloud.get("avg_latency_ms"))
    fog_lat = _safe_float(meta_fog.get("avg_latency_ms"))
    reduction = 0.0
    if cloud_lat > 0:
        reduction = max(0.0, (1.0 - (fog_lat / cloud_lat)) * 100.0)

    base_rows = mode_rows["cloud"] or mode_rows["fog"] or []
    queue_labels = [int(r["sim_time"]) for r in base_rows]

    radar_labels = ["Avg Queue", "Peak Queue", "Active Vehicles", "Throughput"]
    radar_datasets = {
        "cloud": [
            simulation_metrics["cloud"]["avg_waiting_vehicles"],
            simulation_metrics["cloud"]["max_waiting_vehicles"],
            simulation_metrics["cloud"]["n_vehicles"],
            simulation_metrics["cloud"]["total_throughput"],
        ],
        "fog": [
            simulation_metrics["fog"]["avg_waiting_vehicles"],
            simulation_metrics["fog"]["max_waiting_vehicles"],
            simulation_metrics["fog"]["n_vehicles"],
            simulation_metrics["fog"]["total_throughput"],
        ],
    }

    # Load performance report for improvements and recommendations
    perf_path = LOGS_DIR / "performance_report.json"
    perf_data = {}
    if perf_path.exists():
        try:
            with open(perf_path) as f:
                perf_data = json.load(f)
        except Exception:
            pass

    # Load sim params
    params_path = LOGS_DIR / "sim_params.json"
    sim_params = {}
    if params_path.exists():
        try:
            with open(params_path) as f:
                sim_params = json.load(f)
        except Exception:
            pass

    return {
        "source": "live",
        "simulation_metrics": simulation_metrics,
        "latency_stats": {
            "fog_avg_latency_ms": round(fog_lat, 3),
            "cloud_avg_latency_ms": round(cloud_lat, 3),
            "latency_reduction_pct": round(reduction, 1),
        },
        "queue_labels": queue_labels,
        "queue_series": queue_series,
        "radar_labels": radar_labels,
        "radar_datasets": radar_datasets,
        "sim_params": sim_params,
        "improvements": perf_data.get("improvements", {}),
        "recommendations": perf_data.get("recommendations", []),
        "efficiency_score": perf_data.get("efficiency_score", 0),
    }

# Demo HTML page if dashboard files don't exist
DEMO_HTML = """
<!DOCTYPE html>
<html>
<head>
    <title>Fog Traffic Simulator - Live on AWS</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: Arial, sans-serif; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); min-height: 100vh; display: flex; align-items: center; justify-content: center; }
        .container { background: white; border-radius: 10px; box-shadow: 0 20px 60px rgba(0,0,0,0.3); padding: 40px; max-width: 600px; text-align: center; }
        h1 { color: #333; margin-bottom: 20px; }
        .status { background: #e8f5e9; border-left: 4px solid #4caf50; padding: 15px; margin: 20px 0; text-align: left; }
        .status.success { color: #2e7d32; }
        a { color: #667eea; text-decoration: none; font-weight: bold; }
        a:hover { text-decoration: underline; }
        .info { background: #f5f5f5; padding: 20px; border-radius: 5px; margin: 20px 0; }
        .dashboard-link { display: inline-block; background: #667eea; color: white; padding: 12px 30px; border-radius: 5px; margin: 10px 5px; text-decoration: none; }
        .dashboard-link:hover { background: #764ba2; }
        .spinner { border: 3px solid #f3f3f3; border-top: 3px solid #667eea; border-radius: 50%; width: 40px; height: 40px; animation: spin 1s linear infinite; margin: 20px auto; }
        @keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }
    </style>
</head>
<body>
    <div class="container">
        <h1>🚦 Fog Traffic Simulator</h1>
        <h2>Live on AWS Elastic Beanstalk</h2>
        
        <div class="status success">
            ✓ Application is running successfully!
        </div>
        
        <div class="info">
            <p><strong>Status:</strong> Server is operational</p>
            <p><strong>Region:</strong> us-east-1</p>
            <p><strong>Environment:</strong> fog-traffic-sim</p>
            <p><strong>Instance:</strong> t3.micro</p>
        </div>
        
        <h3>Next Steps:</h3>
        <p style="margin: 15px 0;">Run simulations and generate analytics data:</p>
        <code style="background: #f0f0f0; padding: 10px; border-radius: 3px; display: block;">
            python fog_simulator.py --mode all --seed 42 --duration 900<br>
            python analysis/analyse.py
        </code>
        
        <p style="margin: 20px 0;">Then view the dashboard with real data.</p>
        
        <div class="info">
            <p><strong>API Endpoints:</strong></p>
            <p><a href="/report.json">/report.json</a> - Simulation report</p>
            <p><a href="/charts">/charts</a> - Analysis charts</p>
        </div>
        
        <p><strong>📊 Dashboard:</strong> <a href="/">Refresh this page</a> after running simulations</p>
    </div>
</body>
</html>
"""

@app.route("/")
def index():
    try:
        return send_from_directory(DASHBOARD_DIR, "index.html")
    except:
        return DEMO_HTML

@app.route("/health")
def health():
    """Health check endpoint for AWS load balancer"""
    return jsonify({"status": "healthy"}), 200

@app.route("/report.json")
def report():
    report_payload = {}
    if REPORT_PATH.exists():
        try:
            with open(REPORT_PATH) as f:
                report_payload = json.load(f)
        except:
            report_payload = {}

    live_payload = _build_live_payload()
    if report_payload and live_payload:
        merged = dict(report_payload)
        merged.update(live_payload)
        return jsonify(merged)
    if report_payload:
        return jsonify(report_payload)
    if live_payload:
        return jsonify(live_payload)
    return jsonify({"error": "No simulation data yet. Run a simulation from dashboard."}), 404


@app.route("/live.json")
def live_report():
    live_payload = _build_live_payload()
    if live_payload:
        return jsonify(live_payload)
    return jsonify({"error": "No live simulation logs found"}), 404

@app.route("/params.json")
def params():
    """Return the simulation parameters."""
    params_path = LOGS_DIR / "sim_params.json"
    if params_path.exists():
        try:
            with open(params_path) as f:
                return jsonify(json.load(f))
        except:
            pass
    return jsonify({"error": "No simulation parameters found"}), 404

@app.route("/performance.json")
def performance():
    """Return the performance report with improvements and recommendations."""
    perf_path = LOGS_DIR / "performance_report.json"
    if perf_path.exists():
        try:
            with open(perf_path) as f:
                return jsonify(json.load(f))
        except:
            pass
    return jsonify({"error": "No performance report found"}), 404

@app.route("/ifogsim.json")
def ifogsim_data():
    """Return iFogSim comparison results from CSV."""
    path = BASE_DIR / "ifogsim_scenario" / "results" / "ifogsim_results.csv"
    if not path.exists():
        return jsonify({"error": "iFogSim results not found. Run simulation first."}), 404
    
    try:
        import pandas as pd
        df = pd.read_csv(path)
        # Summarize by mode for the dashboard
        summary = df.groupby("mode").agg({
            "total_latency_ms": ["mean", "min", "max"],
            "energy_j": "sum",
            "queue_length": "mean"
        }).to_dict()
        
        # Flatten dictionary for easier JS consumption
        flat = {
            "fog_avg_lat": round(summary[("total_latency_ms", "mean")]["fog"], 2),
            "cloud_avg_lat": round(summary[("total_latency_ms", "mean")]["cloud"], 2),
            "fog_energy": round(summary[("energy_j", "sum")]["fog"], 2),
            "cloud_energy": round(summary[("energy_j", "sum")]["cloud"], 2),
            "reduction_pct": round((1 - summary[("total_latency_ms", "mean")]["fog"] / summary[("total_latency_ms", "mean")]["cloud"]) * 100, 1)
        }
        return jsonify(flat)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/ifogsim_summary.txt")
def ifogsim_summary():
    """Return the human-readable iFogSim summary text."""
    path = BASE_DIR / "ifogsim_scenario" / "results" / "ifogsim_summary.txt"
    if not path.exists():
        return "iFogSim summary not found.", 404
    try:
        with open(path) as f:
            return f.read(), 200, {'Content-Type': 'text/plain'}
    except:
        return "Error reading summary.", 500

@app.route("/charts/<path:filename>")
def charts(filename):
    try:
        return send_from_directory(CHARTS_DIR, filename)
    except:
        return jsonify({"error": "Chart not found"}), 404

@app.route("/static/<path:filename>")
def static_files(filename):
    """Serve static files from logs directory"""
    try:
        return send_from_directory(LOGS_DIR, filename)
    except:
        return jsonify({"error": "File not found"}), 404

@app.route("/run", methods=["POST"])
def run_simulation():
    """Start a simulation with parameters from the web UI."""
    with _sim_lock:
        if _sim_state["running"]:
            return jsonify({
                "error": "Simulation already running",
                "phase": _sim_state.get("phase", "simulating"),
                "progress": _sim_state.get("progress", 0),
                "hint": "Wait for 'All simulations complete' before starting a new run."
            }), 409

    data = request.get_json(silent=True) or {}

    # Parse and validate parameters
    try:
        vehicle_types_raw = data.get("vehicle_types", ["car","truck","bus","motorcycle","emergency"])
        if isinstance(vehicle_types_raw, str):
            vehicle_types_raw = [v.strip() for v in vehicle_types_raw.split(",") if v.strip()]

        def _float_param(key: str, default: float) -> float:
            raw = data.get(key, default)
            if raw in (None, ""):
                raw = default
            return float(raw)

        requested_duration = int(data.get("duration", 900))
        requested_vehicle_total = int(data.get("vehicles", data.get("vehicle_count", 300)))
        gui_enabled = bool(data.get("gui", True))
        if gui_enabled:
            # Keep GUI visible long enough for human observation.
            requested_duration = max(requested_duration, 300)

        requested_vehicle_total = max(20, min(requested_vehicle_total, 5000))
        # build_network expects vehicle_count as vehicles/hour.
        requested_vehicle_count = int(round(requested_vehicle_total * 3600 / max(requested_duration, 1)))
        requested_vehicle_count = max(120, min(requested_vehicle_count, 20000))

        if requested_vehicle_count < 80:
            inferred_density = "low"
        elif requested_vehicle_count < 220:
            inferred_density = "medium"
        else:
            inferred_density = "high"

        params = {
            "grid_size":      int(data.get("grid_size", 3)),
            "lanes_per_dir":  int(data.get("lanes_per_dir", 2)),
            "block_length":   int(data.get("block_length", 220)),
            "speed_kmh":      int(data.get("speed_kmh", 50)),
            "vehicle_count":  requested_vehicle_count,
            "target_total_vehicles": requested_vehicle_total,
            "vehicle_count_per_hour": requested_vehicle_count,
            "vehicle_count_mode": "user_input",
            "duration":       requested_duration,
            "seed":           int(data.get("seed", 42)),
            "density":        str(data.get("density", inferred_density)),
            "vehicle_types":  vehicle_types_raw,
            "gui":            gui_enabled,
            "gui_delay_ms":   int(data.get("gui_delay_ms", 120)),
            "keep_gui_open":  bool(data.get("keep_gui_open", True)),
            "show_scene_objects": bool(data.get("show_scene_objects", False)),
            "cloud_distance_km": _float_param("cloud_distance_km", 20.0),
            "fog_distance_km": _float_param("fog_distance_km", 0.5),
            "cloud_provider": str(data.get("cloud_provider", "none")).strip().lower(),
            "cloud_auto_upload": bool(data.get("cloud_auto_upload", False)),
            "cloud_bucket": str(data.get("cloud_bucket", "")).strip(),
            "cloud_container": str(data.get("cloud_container", "")).strip(),
            "cloud_connection_string": str(data.get("cloud_connection_string", "")).strip(),
        }
    except (ValueError, TypeError) as e:
        return jsonify({"error": f"Invalid parameter: {e}"}), 400

    # Launch in background thread
    t = threading.Thread(target=_run_simulation_thread, args=(params,), daemon=True)
    t.start()
    return jsonify({"status": "started", "params": params}), 202


@app.route("/stop", methods=["POST"])
def stop_simulation():
    """Request current simulation to stop current mode and finalize Cloud+Fog comparison output."""
    with _sim_lock:
        running = _sim_state["running"]

    if not running:
        _reset_runtime_state(clear_logs=False)
        return jsonify({"status": "idle", "message": "No active simulation to stop."}), 200

    _sim_stop_event.set()
    with _sim_lock:
        _sim_state["phase"] = "stopping"
        _sim_state["error"] = None

    _sim_log("[STOP] Stop requested by user. Finishing Cloud+Fog comparison with current available data...")
    return jsonify({"status": "stopping", "message": "Stop accepted. Finalizing Cloud+Fog comparison now."}), 202


@app.route("/status")
def sim_status():
    """Return current simulation state (phase, progress, last log lines)."""
    with _sim_lock:
        state_copy = {
            "running":  _sim_state["running"],
            "phase":    _sim_state["phase"],
            "progress": _sim_state["progress"],
            "error":    _sim_state["error"],
            "log_tail": _sim_state["log"][-30:],   # last 30 lines
        }
    return jsonify(state_copy)


@app.route("/logs")
def sim_logs():
    """Stream all simulation log lines as Server-Sent Events."""
    def generate():
        # Send everything already buffered
        with _sim_lock:
            for line in _sim_state["log"]:
                yield f"data: {json.dumps(line)}\n\n"
        # Then stream new lines
        while True:
            try:
                line = _sim_log_queue.get(timeout=30)
                yield f"data: {json.dumps(line)}\n\n"
            except queue.Empty:
                yield "data: {\"ping\":true}\n\n"
    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "Not found"}), 404

@app.errorhandler(500)
def server_error(e):
    return jsonify({"error": "Server error"}), 500

if __name__ == "__main__":
    try:
        port = int(os.environ.get("PORT", 5000))
        debug = os.environ.get("FLASK_ENV") != "production"
        host = os.environ.get("HOST", "0.0.0.0")
        auto_open_browser = os.environ.get("AUTO_OPEN_BROWSER", "1").lower() not in {"0", "false", "no", "off"}
        
        print(f"\n{'='*60}", flush=True)
        print("  Fog Traffic Dashboard Server", flush=True)
        print(f"{'='*60}", flush=True)
        print(f"  Host: {host}", flush=True)
        print(f"  Port: {port}", flush=True)
        print(f"  Debug: {debug}", flush=True)
        print(f"  Environment: {os.environ.get('FLASK_ENV', 'development')}", flush=True)
        print(f"  Report: {REPORT_PATH}", flush=True)
        
        rpt_exists = REPORT_PATH.exists()
        print(f"  Data: {'REAL' if rpt_exists else 'DEMO'}", flush=True)
        print(f"{'='*60}\n", flush=True)

        should_open_browser = auto_open_browser and (
            not debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true"
        )
        if should_open_browser:
            browser_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
            browser_url = f"http://{browser_host}:{port}"
            threading.Timer(1.0, lambda: webbrowser.open(browser_url)).start()

        # CRITICAL: Listen on 0.0.0.0 for AWS load balancer, not just 127.0.0.1
        app.run(host=host, port=port, debug=debug, threaded=True)
    except Exception as e:
        print(f"\n[ERROR] Failed to start server:", flush=True)
        print(f"  {str(e)}", flush=True)
        import traceback
        traceback.print_exc()
        sys.exit(1)
