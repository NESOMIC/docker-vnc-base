#!/usr/bin/env bash
# Builds the KasmVNC web client (stage "novnc_build" of src/Dockerfile) with `docker run` instead of
# `docker build`, for build hosts where `npm i` hangs under BuildKit. Output: <dir>/noVNC/dist,
# the layout the stage has, so it can replace it:
#
#   ./build-novnc-client.sh /some/empty/dir
#   cd src && docker build --build-context novnc_build=/some/empty/dir -t vnc-base .
set -euo pipefail
OUT="$(realpath "${1:?usage: $0 <output dir>}")"
WWW="$(realpath "$(dirname "$0")/src/common/install/kasm_vnc/www")"
mkdir -p "$OUT/noVNC"
docker run --rm -v "$WWW":/in:ro -v "$OUT/noVNC":/out node:20-bookworm sh -ec '
  git clone -q https://github.com/kasmtech/noVNC.git /noVNC
  cd /noVNC
  git checkout -q 402c0c59d62424ff110bad8f14682deec7d4c780   # keep equal to NOVNC_COMMIT in src/Dockerfile
  python3 /in/nesomic_patch.py /noVNC
  npm i --fetch-timeout=60000 --fetch-retries=5 --no-audit --no-fund   # the commit has no package-lock.json
  npm run build
  cp -r dist /out/
  chmod -R a+rX /out'
ls "$OUT/noVNC"
