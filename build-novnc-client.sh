#!/usr/bin/env bash
# Builds the KasmVNC web client (stage "novnc_build" of src/Dockerfile) with `docker run` instead of
# `docker build`, for build hosts where `npm i` hangs under BuildKit. Output: <dir>/noVNC/{dist,index.html},
# the layout the stage has, so it can replace it:
#
#   ./build-novnc-client.sh /some/empty/dir
#   cd src && docker build --build-context novnc_build=/some/empty/dir -t vnc-base .
set -euo pipefail
OUT="$(realpath "${1:?usage: $0 <output dir>}")"
WWW="$(realpath "$(dirname "$0")/src/common/install/kasm_vnc/www")"
mkdir -p "$OUT/noVNC"
docker run --rm -v "$WWW":/in:ro -v "$OUT/noVNC":/out node:20-bullseye sh -ec '
  git clone -q --depth 1 --branch v1.3.0 https://github.com/kasmtech/noVNC.git /noVNC
  cd /noVNC
  cp /in/app/ui.js app/ui.js
  cp /in/package.json /in/vnc.html .
  mv package-lock.json /tmp/ 2>/dev/null || true
  npm i --fetch-timeout=60000 --fetch-retries=5 --no-audit --no-fund
  npm run build
  cp -r dist index.html /out/
  chmod -R a+rX /out'
ls "$OUT/noVNC"
