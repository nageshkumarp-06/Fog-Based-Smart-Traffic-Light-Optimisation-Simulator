"""
Deploy helper for the dashboard service.

This script provides a consistent entry point for local checks and optional
cloud uploads after simulation runs.

Usage:
    python deploy_dashboard.py
    python deploy_dashboard.py --upload --provider aws --bucket my-bucket
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent


def run_server() -> int:
    """Start the dashboard server in the foreground."""
    server_file = BASE_DIR / "serve_dashboard.py"
    if not server_file.exists():
        print("[ERROR] serve_dashboard.py not found")
        return 1

    print("[INFO] Starting dashboard server...")
    print("[INFO] Open http://127.0.0.1:5000 after startup")
    return subprocess.call([sys.executable, str(server_file)], cwd=str(BASE_DIR))


def run_upload(provider: str, bucket: str | None, container: str | None, connection_string: str | None) -> int:
    """Upload logs to selected cloud provider using cloud/upload_logs.py."""
    upload_file = BASE_DIR / "cloud" / "upload_logs.py"
    if not upload_file.exists():
        print("[ERROR] cloud/upload_logs.py not found")
        return 1

    cmd = [sys.executable, str(upload_file), "--provider", provider]
    if provider in {"aws", "gcp"}:
        if not bucket:
            print(f"[ERROR] --bucket is required for provider '{provider}'")
            return 1
        cmd += ["--bucket", bucket]
    elif provider == "azure":
        if not container:
            print("[ERROR] --container is required for provider 'azure'")
            return 1
        cmd += ["--container", container]
        if connection_string:
            cmd += ["--connection-string", connection_string]

    print(f"[INFO] Uploading logs via provider: {provider}")
    return subprocess.call(cmd, cwd=str(BASE_DIR))


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy helper for fog traffic dashboard")
    parser.add_argument("--upload", action="store_true", help="Upload logs after deployment")
    parser.add_argument("--provider", choices=["aws", "azure", "gcp"], default="aws")
    parser.add_argument("--bucket", help="S3/GCS bucket name")
    parser.add_argument("--container", help="Azure blob container")
    parser.add_argument("--connection-string", help="Azure connection string")
    args = parser.parse_args()

    server_rc = run_server()
    if server_rc != 0:
        return server_rc

    if args.upload:
        return run_upload(args.provider, args.bucket, args.container, args.connection_string)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
