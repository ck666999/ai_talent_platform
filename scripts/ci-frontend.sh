#!/usr/bin/env bash
# Gitee Go frontend build script.
# Image is CentOS 7.6 (glibc 2.17); official Node 18+ binaries need glibc >= 2.28,
# so use the unofficial-builds glibc-217 variant (also runs on newer glibc).
# Download MUST come from npmmirror (domestic): the foreign origin
# unofficial-builds.nodejs.org hung the runner for 45min on build #11.
set -e
cd frontend

NODE_TGZ="node-v20.18.1-linux-x64-glibc-217.tar.gz"
MIRROR_URL="https://registry.npmmirror.com/-/binary/node-unofficial-builds/v20.18.1/${NODE_TGZ}"

echo "STEP1 download start"
# hard timeouts so a network hang fails fast instead of burning the job
wget --timeout=60 --tries=2 --connect-timeout=15 -O "$NODE_TGZ" "$MIRROR_URL"
ls -la "$NODE_TGZ"
echo "STEP1 download done"

echo "STEP2 extract"
tar -xzf "$NODE_TGZ"
echo "STEP2 extract done"

export PATH="$PWD/node-v20.18.1-linux-x64/bin:$PATH"
echo "STEP3 node check: $(node -v) npm: $(npm -v)"

echo "STEP4 npm install start"
npm install --registry=https://registry.npmmirror.com
echo "STEP4 npm install done"

echo "STEP5 vite build start"
npm run build
echo "STEP5 vite build done"
