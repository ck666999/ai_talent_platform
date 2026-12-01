#!/usr/bin/env bash
# Gitee Go frontend build script.
# Runner image is ubuntu:plugin-24 (glibc 2.39) - official Node 20 linux-x64
# binaries work directly. Downloads use npmmirror domestic CDN only.
# Every step echoes a STEP marker so the build log shows exactly where it stops.
set -e
cd frontend

NODE_DIR="node-v20.18.1-linux-x64"
TGZ="$NODE_DIR.tar.gz"
URL1="https://registry.npmmirror.com/-/binary/node/v20.18.1/$TGZ"
URL2="https://registry.npmmirror.com/-/binary/node-unofficial-builds/v20.18.1/${NODE_DIR}-glibc-217.tar.gz"

echo "STEP1 download start"
rm -f "$TGZ"
if command -v wget >/dev/null 2>&1; then
  echo "tool: wget"
  wget --connect-timeout=15 --timeout=60 --tries=2 -O "$TGZ" "$URL1" || \
  wget --connect-timeout=15 --timeout=60 --tries=2 -O "$TGZ" "$URL2"
else
  echo "tool: curl"
  curl -sSL --connect-timeout 15 --max-time 300 -o "$TGZ" "$URL1" || \
  curl -sSL --connect-timeout 15 --max-time 300 -o "$TGZ" "$URL2"
fi
ls -la "$TGZ"
echo "STEP1 download done"

echo "STEP2 extract start"
tar -xzf "$TGZ"
echo "STEP2 extract done"

export PATH="$PWD/$NODE_DIR/bin:$PATH"
echo "STEP3 node check: $(node -v) npm: $(npm -v)"

echo "STEP4 npm install start"
npm install --registry=https://registry.npmmirror.com
echo "STEP4 npm install done"

echo "STEP5 vite build start"
npm run build
echo "STEP5 vite build done"
