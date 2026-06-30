"""
pipeline_jobs.py
================
Shared orchestration helpers for post-simulation integrations:
  - Java/iFogSim comparative run
  - Cloud log upload
  - Pipeline manifest generation
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Callable


BASE_DIR = Path(__file__).parent
LOGS_DIR = BASE_DIR / "logs"
IFOG_DIR = BASE_DIR / "ifogsim_scenario"


LoggerFn = Callable[[str], None] | None


def _emit(logger: LoggerFn, message: str) -> None:
    if logger is not None:
        logger(message)


def _tail_lines(text: str, limit: int = 12) -> list[str]:
    return [line.rstrip() for line in text.splitlines() if line.strip()][-limit:]


def _read_ifogsim_summary() -> dict:
    summary_path = IFOG_DIR / "results" / "ifogsim_summary.txt"
    if not summary_path.exists():
        return {}

    text = summary_path.read_text(encoding="utf-8", errors="ignore")
    extracted: dict[str, str] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        if "Fog   avg latency" in line:
            extracted["fog_avg_latency"] = line.split(":", 1)[1].strip()
        elif "Cloud avg latency" in line:
            extracted["cloud_avg_latency"] = line.split(":", 1)[1].strip()
        elif "Latency reduction" in line:
            extracted["latency_reduction"] = line.split(":", 1)[1].strip()
        elif "Energy saving" in line:
            extracted["energy_saving"] = line.split(":", 1)[1].strip()
    return extracted


def run_ifogsim_job(params: dict, logger: LoggerFn = None) -> dict:
    start = time.time()
    src_file = IFOG_DIR / "src" / "org" / "fog" / "traffic" / "FogTrafficScenario.java"
    out_dir = IFOG_DIR / "out"

    if not IFOG_DIR.exists() or not src_file.exists():
        msg = f"[WARN] Java scenario not found at {src_file}"
        _emit(logger, msg)
        return {
            "job": "ifogsim",
            "status": "skipped",
            "message": msg,
            "duration_s": round(time.time() - start, 2),
        }

    out_dir.mkdir(exist_ok=True)
    grid_size = params.get("grid_size", 3)
    duration = params.get("duration", 900)

    _emit(logger, "[IFOGSIM] Compiling Java scenario...")
    compile_res = subprocess.run(
        ["javac", "-d", "out", "src/org/fog/traffic/FogTrafficScenario.java"],
        cwd=str(IFOG_DIR),
        capture_output=True,
        text=True,
    )
    if compile_res.returncode != 0:
        msg = compile_res.stderr[:500] or "Java compilation failed."
        _emit(logger, f"[ERROR] Java compilation failed: {msg}")
        return {
            "job": "ifogsim",
            "status": "failed",
            "message": msg,
            "compile_tail": _tail_lines(compile_res.stderr),
            "duration_s": round(time.time() - start, 2),
        }

    _emit(logger, "[IFOGSIM] Running Java fog comparison...")
    run_res = subprocess.run(
        ["java", "-cp", "out", "org.fog.traffic.FogTrafficScenario",
         "--grid", str(grid_size), "--duration", str(duration)],
        cwd=str(IFOG_DIR),
        capture_output=True,
        text=True,
    )
    summary = _read_ifogsim_summary()
    result = {
        "job": "ifogsim",
        "status": "completed" if run_res.returncode == 0 else "failed",
        "duration_s": round(time.time() - start, 2),
        "summary_file": str(IFOG_DIR / "results" / "ifogsim_summary.txt"),
        "results_file": str(IFOG_DIR / "results" / "ifogsim_results.csv"),
        "stdout_tail": _tail_lines(run_res.stdout),
        "stderr_tail": _tail_lines(run_res.stderr),
        "summary": summary,
    }

    if run_res.returncode == 0:
        reduction = summary.get("latency_reduction")
        msg = "[OK] Java/iFogSim comparison complete."
        if reduction:
            msg += f" Latency reduction: {reduction}"
        _emit(logger, msg)
    else:
        _emit(logger, f"[WARN] Java/iFogSim comparison failed: {(run_res.stderr[:200] or run_res.stdout[:200]).strip()}")

    return result


def run_cloud_upload_job(params: dict, logger: LoggerFn = None) -> dict:
    start = time.time()
    provider = str(params.get("cloud_provider", "") or "").strip().lower()
    auto_upload = bool(params.get("cloud_auto_upload"))
    upload_script = BASE_DIR / "cloud" / "upload_logs.py"

    if not auto_upload or not provider or provider == "none":
        msg = "[SKIP] Cloud upload disabled."
        _emit(logger, msg)
        return {
            "job": "cloud_upload",
            "status": "skipped",
            "message": msg,
            "duration_s": round(time.time() - start, 2),
        }

    if not upload_script.exists():
        msg = f"[WARN] Cloud upload script not found at {upload_script}"
        _emit(logger, msg)
        return {
            "job": "cloud_upload",
            "status": "failed",
            "message": msg,
            "duration_s": round(time.time() - start, 2),
        }

    cmd = [sys.executable, str(upload_script), "--provider", provider]
    bucket = params.get("cloud_bucket")
    container = params.get("cloud_container")
    connection_string = params.get("cloud_connection_string")
    if provider in ("aws", "gcp") and bucket:
        cmd += ["--bucket", str(bucket)]
    elif provider == "azure" and container:
        cmd += ["--container", str(container)]
    if provider == "azure" and connection_string:
        cmd += ["--connection-string", str(connection_string)]

    _emit(logger, f"[UPLOAD] Uploading logs to {provider.upper()}...")
    result = subprocess.run(
        cmd,
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
    )

    payload = {
        "job": "cloud_upload",
        "status": "completed" if result.returncode == 0 else "failed",
        "provider": provider,
        "duration_s": round(time.time() - start, 2),
        "stdout_tail": _tail_lines(result.stdout),
        "stderr_tail": _tail_lines(result.stderr),
    }
    if result.returncode == 0:
        _emit(logger, f"[OK] Cloud upload complete ({provider.upper()}).")
    else:
        _emit(logger, f"[WARN] Cloud upload failed ({provider.upper()}): {(result.stderr[:200] or result.stdout[:200]).strip()}")
    return payload


def write_pipeline_manifest(params: dict, jobs: dict) -> Path:
    manifest_path = LOGS_DIR / "pipeline_manifest.json"
    manifest = {
        "timestamp": datetime.now().isoformat(),
        "sim_params": params,
        "jobs": jobs,
    }
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, default=str)
    return manifest_path


def run_parallel_integrations(params: dict, logger: LoggerFn = None) -> tuple[dict, Path]:
    jobs = {}
    submitted = {}

    with ThreadPoolExecutor(max_workers=2) as executor:
        submitted[executor.submit(run_ifogsim_job, params, logger)] = "ifogsim"
        provider = str(params.get("cloud_provider", "") or "").strip().lower()
        if bool(params.get("cloud_auto_upload")) and provider and provider != "none":
            submitted[executor.submit(run_cloud_upload_job, params, logger)] = "cloud_upload"
        else:
            jobs["cloud_upload"] = {
                "job": "cloud_upload",
                "status": "skipped",
                "message": "[SKIP] Cloud upload disabled.",
                "duration_s": 0.0,
            }

        for future in as_completed(submitted):
            job_name = submitted[future]
            try:
                jobs[job_name] = future.result()
            except Exception as exc:
                jobs[job_name] = {
                    "job": job_name,
                    "status": "failed",
                    "message": str(exc),
                }
                _emit(logger, f"[ERROR] {job_name} job failed: {exc}")

    manifest_path = write_pipeline_manifest(params, jobs)
    _emit(logger, f"[OK] Pipeline manifest saved -> {manifest_path}")
    return jobs, manifest_path
