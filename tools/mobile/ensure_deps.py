#!/usr/bin/env python3
"""Download and extract the mobile ASTC build dependencies into a workspace directory.

Dependencies (same versions as auiphc's PR #8 iOS pipeline):
  * UE4-DDS-Tools v0.6.1 (Batch) - uasset texture export / DDS injection
  * astc-encoder 5.4.0 (Windows x64) - ASTC texture compression

Usage:
    python tools/mobile/ensure_deps.py [--deps .mobile-deps] [--force]
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = "https://github.com"

DEPS = {
    "UE4-DDS-Tools-v0.6.1-Batch.zip": {
        "url": f"{BASE}/matyalatte/UE4-DDS-Tools/releases/download/v0.6.1/UE4-DDS-Tools-v0.6.1-Batch.zip",
        "sha256": "b33dc9ba2697eca16a6ccab4bea82648a43027e4a5b671cd4bfbb6f74c12043e",
        "size": 3528942,
        "target": "UE4-DDS-Tools-v0.6.1-Batch",
    },
    "astcenc-5.4.0-windows-x64.zip": {
        "url": f"{BASE}/ARM-software/astc-encoder/releases/download/5.4.0/astcenc-5.4.0-windows-x64.zip",
        "sha256": "1f0cbc67550caf158c3c0ac7689e8defefcd50e63f4b17d9b321c5728142e30d",
        "size": 1634988,
        "target": "astcenc-5.4.0-windows-x64",
    },
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path, expected_sha: str, expected_size: int) -> None:
    print(f"[deps] downloading {dest.name} ...", flush=True)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    tmp = dest.with_suffix(dest.suffix + ".part")
    with opener.open(urllib.request.Request(url, headers={"User-Agent": "dsh-agent"}), timeout=600) as r, tmp.open("wb") as f:
        total = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            total += len(chunk)
    if tmp.stat().st_size != expected_size:
        raise RuntimeError(f"{dest.name}: downloaded {tmp.stat().st_size} bytes, expected {expected_size}")
    got = sha256(tmp)
    if got != expected_sha:
        raise RuntimeError(f"{dest.name}: sha256 mismatch {got}")
    tmp.replace(dest)
    print(f"[deps] {dest.name} OK ({expected_size} bytes)", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--deps", type=Path, default=ROOT / ".mobile-deps", help="Dependency directory (default: .mobile-deps)")
    ap.add_argument("--force", action="store_true", help="Re-download archives even if present")
    args = ap.parse_args()
    deps = args.deps.resolve()
    deps.mkdir(parents=True, exist_ok=True)

    for name, info in DEPS.items():
        target = deps / info["target"]
        marker = target / ".ok"
        if marker.exists() and not args.force:
            print(f"[deps] {info['target']} already present", flush=True)
            continue
        zip_path = deps / name
        if args.force or not zip_path.exists() or sha256(zip_path) != info["sha256"]:
            download(info["url"], zip_path, info["sha256"], info["size"])
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)
        print(f"[deps] extracting {name} -> {target}", flush=True)
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(target)
        marker.write_text("ok\n", encoding="utf-8")

    print("[deps] ready:", deps, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
