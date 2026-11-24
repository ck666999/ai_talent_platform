#!/usr/bin/env bash
# Gitee Go 前端构建脚本（commands 只调 bash scripts/ci-frontend.sh，
# 复杂逻辑放脚本内规避平台对 commands 中 $ 变量/长命令的解析问题）
set -e
cd frontend
# CentOS 7.6 image has glibc 2.17; official Node 18+ binaries need >= 2.28,
# so use the unofficial-builds glibc-217 variant (also runs on newer glibc).
wget -q -O node20.tar.gz https://unofficial-builds.nodejs.org/download/release/v20.18.1/node-v20.18.1-linux-x64-glibc-217.tar.gz
tar -xzf node20.tar.gz
export PATH=$PWD/node-v20.18.1-linux-x64/bin:$PATH
echo "node: $(node -v), npm: $(npm -v)"
npm install --registry=https://registry.npmmirror.com
npm run build
