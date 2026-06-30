#!/usr/bin/env bash
set -euo pipefail

echo "[sumo] starting install"

if [[ -x /opt/sumo/bin/sumo && -d /opt/sumo/tools ]]; then
  echo "[sumo] already installed at /opt/sumo"
  exit 0
fi

if command -v dnf >/dev/null 2>&1; then
  dnf -y install sumo sumo-tools || true
fi

if command -v yum >/dev/null 2>&1; then
  yum -y install sumo sumo-tools || true
fi

if command -v sumo >/dev/null 2>&1; then
  SUMO_BIN_PATH="$(command -v sumo)"
  SUMO_PREFIX="$(dirname "$(dirname "$SUMO_BIN_PATH")")"
  if [[ -d "$SUMO_PREFIX/tools" ]]; then
    mkdir -p /opt
    ln -sfn "$SUMO_PREFIX" /opt/sumo
    echo "[sumo] using package install from $SUMO_PREFIX"
    exit 0
  fi
fi

echo "[sumo] package install unavailable, building from source"

if command -v dnf >/dev/null 2>&1; then
  dnf -y groupinstall "Development Tools" || true
  dnf -y install git cmake make gcc-c++ xerces-c-devel proj-devel fox16-devel || true
fi

if command -v yum >/dev/null 2>&1; then
  yum -y groupinstall "Development Tools" || true
  yum -y install git cmake make gcc-c++ xerces-c-devel proj-devel fox16-devel || true
fi

WORKDIR=/tmp/sumo-build
rm -rf "$WORKDIR"
mkdir -p "$WORKDIR"
cd "$WORKDIR"

SUMO_VERSION_TAG="v1_22_0"
git clone --depth 1 --branch "$SUMO_VERSION_TAG" https://github.com/eclipse-sumo/sumo.git src
cd src

cmake -S . -B build \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX=/opt/sumo \
  -DENABLE_GUI=OFF \
  -DENABLE_FOX=OFF \
  -DENABLE_OSG=OFF \
  -DENABLE_PYTHON_BINDINGS=OFF

cmake --build build -j2
cmake --install build

echo "[sumo] build+install finished"
