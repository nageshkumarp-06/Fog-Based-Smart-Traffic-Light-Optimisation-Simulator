"""
cloud/upload_logs.py
=====================
Upload simulation logs to cloud storage (AWS S3 / Azure Blob / GCP GCS).

Usage:
    # AWS S3
    python upload_logs.py --provider aws --bucket my-traffic-sim-logs

    # Azure Blob Storage
    python upload_logs.py --provider azure --container my-container --connection-string "..."

    # Google Cloud Storage
    python upload_logs.py --provider gcp --bucket my-gcp-bucket

Requirements:
    pip install boto3 azure-storage-blob google-cloud-storage python-dotenv
"""

import os
import argparse
import logging
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()   # reads .env file if present

BASE_DIR  = Path(__file__).parent.parent
LOGS_DIR  = BASE_DIR / "logs"
ANALYSIS_DIR = BASE_DIR / "analysis" / "output"

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s")
log = logging.getLogger(__name__)

TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def collect_files() -> list[Path]:
    """Collect all log + analysis files for upload."""
    files = []
    for pattern in ("*.csv", "*.json", "*.xml", "*.log"):
        files += list(LOGS_DIR.glob(pattern))
    for pattern in ("*.png", "*.json"):
        files += list(ANALYSIS_DIR.glob(pattern))
    return files


def make_blob_key(local_path: Path, base_dir: Path) -> str:
    """Generate cloud object key with timestamp prefix."""
    rel = local_path.relative_to(base_dir)
    return f"fog-traffic-sim/{TIMESTAMP}/{rel.as_posix()}"


# ──────────────────────────────────────────────────────────────────────────────
# AWS S3
# ──────────────────────────────────────────────────────────────────────────────

def upload_aws(bucket: str):
    import boto3  # pip install boto3
    s3 = boto3.client(
        "s3",
        aws_access_key_id     = os.getenv("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key = os.getenv("AWS_SECRET_ACCESS_KEY"),
        region_name           = os.getenv("AWS_REGION", "us-east-1"),
    )
    files = collect_files()
    log.info(f"Uploading {len(files)} files to s3://{bucket}")
    for f in files:
        key = make_blob_key(f, BASE_DIR)
        s3.upload_file(str(f), bucket, key)
        log.info(f"  [OK] s3://{bucket}/{key}")
    log.info("AWS upload complete.")


# ──────────────────────────────────────────────────────────────────────────────
# Azure Blob Storage
# ──────────────────────────────────────────────────────────────────────────────

def upload_azure(container: str, connection_string: str):
    from azure.storage.blob import BlobServiceClient  # pip install azure-storage-blob
    client     = BlobServiceClient.from_connection_string(connection_string)
    container_ = client.get_container_client(container)

    # Create container if it doesn't exist
    try:
        container_.create_container()
    except Exception:
        pass

    files = collect_files()
    log.info(f"Uploading {len(files)} files to Azure container '{container}'")
    for f in files:
        blob_name = make_blob_key(f, BASE_DIR)
        blob_client = container_.get_blob_client(blob_name)
        with open(f, "rb") as data:
            blob_client.upload_blob(data, overwrite=True)
        log.info(f"  [OK] azure://{container}/{blob_name}")
    log.info("Azure upload complete.")


# ──────────────────────────────────────────────────────────────────────────────
# Google Cloud Storage
# ──────────────────────────────────────────────────────────────────────────────

def upload_gcp(bucket_name: str):
    from google.cloud import storage  # pip install google-cloud-storage
    client = storage.Client()         # uses GOOGLE_APPLICATION_CREDENTIALS env var
    bucket = client.bucket(bucket_name)

    files = collect_files()
    log.info(f"Uploading {len(files)} files to gs://{bucket_name}")
    for f in files:
        blob_key = make_blob_key(f, BASE_DIR)
        blob     = bucket.blob(blob_key)
        blob.upload_from_filename(str(f))
        log.info(f"  [OK] gs://{bucket_name}/{blob_key}")
    log.info("GCP upload complete.")


# ──────────────────────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Upload simulation logs to cloud storage")
    parser.add_argument("--provider", required=True, choices=["aws", "azure", "gcp"])
    parser.add_argument("--bucket",   help="S3 or GCS bucket name")
    parser.add_argument("--container",help="Azure container name")
    parser.add_argument("--connection-string", help="Azure connection string (or set AZURE_CONN_STR in .env)")
    args = parser.parse_args()

    if args.provider == "aws":
        upload_aws(args.bucket)
    elif args.provider == "azure":
        conn_str = args.connection_string or os.getenv("AZURE_CONN_STR")
        upload_azure(args.container, conn_str)
    elif args.provider == "gcp":
        upload_gcp(args.bucket)
