#!/usr/bin/env bash
set -euo pipefail

if [[ ! -x /opt/sumo/bin/sumo ]]; then
  echo "[sumo] ERROR: /opt/sumo/bin/sumo not found"
  exit 1
fi

if [[ ! -d /opt/sumo/tools ]]; then
  echo "[sumo] ERROR: /opt/sumo/tools not found"
  exit 1
fi

echo "[sumo] validation passed"
/opt/sumo/bin/sumo --version | head -n 1 || true
