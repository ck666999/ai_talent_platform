"""
从 hf-mirror 直接下载 Qwen3 模型文件（2026-12-05）。

为什么不用 huggingface_hub.snapshot_download：
    本机 Python 3.13 + huggingface_hub 2.6.0 + httpx2 在下载解压阶段会抛
    TypeError: process() takes no keyword arguments。改用 requests 流式下载，
    绕开这个兼容问题，且不依赖 Xet 协议。

用法：D:/anaconda/python.exe scripts/download_qwen3_models.py
可重复执行：已存在且非空的文件会跳过（大文件按 >1MB 判断）。
"""
import os
import sys
from pathlib import Path

import requests

HF = "https://hf-mirror.com"
REPOS = ["Qwen/Qwen3-Embedding-0.6B", "Qwen/Qwen3-Reranker-0.6B"]
ROOT = Path(__file__).resolve().parent.parent / "models"


def list_files(repo: str):
    r = requests.get(f"{HF}/api/models/{repo}", timeout=60)
    r.raise_for_status()
    return [s["rfilename"] for s in r.json().get("siblings", [])]


def download(repo: str, name: str, dest: Path):
    url = f"{HF}/{repo}/resolve/main/{name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, stream=True, timeout=(20, 600)) as r:
        r.raise_for_status()
        total = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
                    total += len(chunk)
    tmp.replace(dest)
    return total


def main():
    for repo in REPOS:
        name = repo.split("/")[-1]
        target = ROOT / name
        target.mkdir(parents=True, exist_ok=True)
        files = list_files(repo)
        print(f"\n==== {repo} : {len(files)} 个文件 ====")
        for f in files:
            dest = target / f
            # 只信任明显完整的文件；之前失败留下的 .gitattributes/README 强制重下
            big = f.endswith((".safetensors", ".json"))
            if dest.exists() and dest.stat().st_size > (1024 * 1024 if big else 100):
                print(f"  skip  {f} ({dest.stat().st_size} B)")
                continue
            print(f"  get   {f} ...", flush=True)
            size = download(repo, f, dest)
            print(f"  ok    {f} ({size} B)", flush=True)
        cfg = target / "config.json"
        print(f"  config.json exists = {cfg.exists()}")
    print("\n==== 下载完成 ====")


if __name__ == "__main__":
    main()
