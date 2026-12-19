#!/usr/bin/env python3
"""Build 3.6.0.227-compatible AntiAmend overlay PAKs.

The 2026-12-16 game update (3.6.0.227) replaced roughly 9,800 existing UI,
spine, character and plot assets in place, added new December sprite sheets,
and changed amend_CGSpine.txt / amend_Spine.txt keys.  The upstream modules
alone therefore only cover a fraction of the current game.

This tool rebuilds seven overlay modules into ~ix (the highest-priority PAK
folder) from:
  * the upstream RawAssets in this repository (2D, Model, Basic, House, Login,
    Plot, Scene; Riki-Universal is intentionally no longer packed),
  * the previous-stock versions of every path replaced by Patch_UFS_12 /
    Patch_NonUFS_12 (extracted from the local game's older official PAKs),
  * the December-only sprite frames, re-linked to their December texture
    sheets under AAExtras so they do not fight the old modded sheets.

It is read-only with respect to the game directory; output goes to --out.

Requirements: Python 3.10+, cryptography, repak==0.2.3.
Usage:
  python tools/build_36227.py --paks "D:/.../Game/Content/Paks" --out .dist-36227
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

import repak

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paklib import (  # noqa: E402
    DEFAULT_PAK_KEY, SnowbreakPak, redirect_texture_reference,
)

MODULES = (
    "2D-WindowsNoEditor", "Model-WindowsNoEditor", "Basic-Universal",
    "Login-Universal", "House-Universal", "Plot-Universal", "Scene-Universal",
)
PATCH_UFS_12 = "Patch_UFS-WindowsNoEditor_12_P.pak"
PATCH_NONUFS_12 = "Patch_NonUFS-WindowsNoEditor_12_P.pak"
PATCH_RANK = 100 * (12 + 1) + 3  # Snowbreak ReadOrder for *_12_P.pak

# Paths from Patch_NonUFS_12 that must remain the official December version.
# These are in-place updates that belong to the new update (two videos, dorm
# scripts, gacha, and the new amend tables); the dynamic Basic Lua handles the
# changed amend_CGSpine keys itself.
KEEP_OFFICIAL = {
    "Game/Content/Movies/_mp4/Windows/ar_girl018a_03.mp4",
    "Game/Content/Movies/_mp4/Windows/ar_girl021_03.mp4",
    "Game/Content/Script/House/House.lua",
    "Game/Content/Script/UMG/House/Mode/umg_dorm_modemain.lua",
    "Game/Content/Settings/gacha/gacha.txt",
    "Game/Content/Settings/resource/resource_amend/amend_CGSpine.txt",
    "Game/Content/Settings/resource/resource_amend/amend_Spine.txt",
}

TEXTURE_REF = re.compile(rb"/Game/[A-Za-z0-9_/.+-]+/Textures/[A-Za-z0-9_+-]+")
PAK_VERSION = repak.Version.V11
PAK_SUFFIX = "_101_P"


def classify(path: str) -> str | None:
    """Return overlay module for a path, or None to leave the official file."""
    if path in KEEP_OFFICIAL:
        return None
    if "/LevelTask/" in path or "/Mod/NewContent/" in path:
        return None
    if not path.startswith("Game/Content/"):
        return None
    asset = path[len("Game/Content/"):]
    if asset.startswith(("UI/", "Spine/", "Plot/CgPlot/", "Cinematics/")):
        return "2D-WindowsNoEditor"
    if asset.startswith(("Characters/", "Blueprints/View/DataAsset/", "Blueprints/House/Furniture/",
                         "Effects/", "Props/")):
        return "Model-WindowsNoEditor"
    raise ValueError(f"Unclassified updated asset: {path}")


def provider_rank(name: str) -> int | None:
    match = re.fullmatch(r"Patch_(?:UFS|NonUFS)-WindowsNoEditor_(\d+)_P\.pak", name)
    if match:
        return 100 * (int(match.group(1)) + 1) + 3
    if re.fullmatch(r"(?:PAK|APP|App)_[A-Za-z0-9_]+-WindowsNoEditor\.pak", name):
        return 3
    return None


def find_providers(paks: Path, base_key: bytes, targets: set[str]):
    """Pick the newest pre-update official PAK for each path changed by P12."""
    providers: dict[str, tuple[int, str]] = {}
    scanned = 0
    for pak in sorted(paks.glob("*.pak")):
        rank = provider_rank(pak.name)
        if rank is None or rank >= PATCH_RANK:
            continue
        try:
            with SnowbreakPak(pak, base_key) as reader:
                hits = [path for path in reader.files if path in targets and path.startswith("Game/Content/")]
        except Exception as exc:
            print(f"  skip {pak.name}: {exc}")
            continue
        scanned += 1
        for path in hits:
            current = providers.get(path)
            if current is None or rank > current[0]:
                providers[path] = (rank, pak.name)
            elif rank == current[0] and current[1] != pak.name:
                raise ValueError(f"Ambiguous providers for {path}: {current[1]} / {pak.name}")
    print(f"Scanned {scanned} official PAKs; {len(providers)}/{len(targets)} update paths have a previous provider")
    return providers


def plan_atlases(december: Path, previous: set[str]) -> dict[str, tuple[str, str]]:
    """Pair new December Frames with private copies of their December textures."""
    plan: dict[str, tuple[str, str]] = {}
    textures: set[str] = set()
    for header in sorted((december / "Game/Content/UI").rglob("Frames/*.uasset")):
        rel = header.relative_to(december).as_posix()
        if rel.casefold() in previous:
            continue
        refs = TEXTURE_REF.findall(header.read_bytes())
        if len(refs) != 1:
            raise ValueError(f"Expected exactly one texture import in {rel}, got {len(refs)}")
        ref = refs[0].decode("ascii")
        if ".." in ref or "//" in ref or not ref.startswith("/Game/UI/"):
            raise ValueError(f"Unexpected texture import in {rel}: {ref}")
        textures.add(ref)
        plan[rel] = (rel, ref)
        export = rel.removesuffix(".uasset") + ".uexp"
        plan[export] = (export, ref)
    for ref in sorted(textures):
        for ext in (".uasset", ".uexp"):
            source = "Game/Content/" + ref.removeprefix("/Game/") + ext
            if source.casefold() not in previous:
                raise ValueError(f"Missing December texture source: {source}")
            plan[source] = (source.replace("/Textures/", "/AAExtras/"), ref)
    return plan


def copy_upstream(repo: Path, staging: Path, owners: set[str]) -> None:
    for module in MODULES:
        root = repo / module / "RawAssets"
        if not root.is_dir():
            raise FileNotFoundError(f"Missing upstream RawAssets: {root}")
        count = 0
        for file in sorted(root.rglob("*")):
            if not file.is_file():
                continue
            rel = file.relative_to(root).as_posix()
            data = file.read_bytes()
            if file.suffix == ".txt":
                data = data.replace(b"\r\n", b"\n")
            key = rel.casefold()
            if key in owners:
                raise ValueError(f"Duplicate upstream path: {rel}")
            owners.add(key)
            dest = staging / module / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            count += 1
        print(f"  upstream {module}: {count} files")
    riki = repo / "Riki-Universal" / "RawAssets"
    if riki.is_dir():
        print("  note: Riki-Universal is deprecated and is not packed (dynamic Basic handles Riki)")


def build(args) -> None:
    repo = Path(__file__).resolve().parents[1]
    paks = Path(args.paks).resolve()
    out = Path(args.out).resolve()
    base_key = bytes.fromhex(args.key.strip().removeprefix("0x"))
    if len(base_key) != 32:
        raise SystemExit("PAK key must be 32 bytes (64 hex characters)")

    if not (paks / PATCH_UFS_12).is_file() or not (paks / PATCH_NONUFS_12).is_file():
        raise SystemExit(f"{PATCH_UFS_12} / {PATCH_NONUFS_12} not found under {paks}; this tool targets 3.6.0.227")

    t0 = time.time()
    with SnowbreakPak(paks / PATCH_UFS_12, base_key) as ufs, SnowbreakPak(paks / PATCH_NONUFS_12, base_key) as nonufs:
        ufs_paths = set(ufs.files)
        targets = ufs_paths | set(nonufs.files)
    print(f"Update targets: {len(targets)} paths (UFS {len(ufs_paths)}, NonUFS {len(nonufs.files)})")

    providers = find_providers(paks, base_key, targets)
    previous = {path.casefold() for path in providers}

    staging = out / "_staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    owners: set[str] = set()
    copy_upstream(repo, staging, owners)

    # Extract December-only frames/textures to a temporary directory for atlas planning.
    december_dir = staging / "_december"
    december_paths: list[str] = []
    with SnowbreakPak(paks / PATCH_UFS_12, base_key) as ufs:
        for path in sorted(ufs_paths):
            if not (path.startswith("Game/Content/UI/") and path.endswith((".uasset", ".uexp"))):
                continue
            if "/Textures/" in path or ("/Frames/" in path and path not in providers):
                dest = december_dir / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(ufs.read(path))
                december_paths.append(path)
    print(f"December-only frames/textures: {len(december_paths)}")
    atlas_plan = plan_atlases(december_dir, previous)

    # Overlay previous-stock assets, keeping upstream module edits and official P12 media.
    by_pak: dict[str, list[str]] = defaultdict(list)
    for path, (_, pak_name) in providers.items():
        by_pak[pak_name].append(path)
    overlay_count = 0
    skipped = 0
    for pak_name, paths in sorted(by_pak.items()):
        with SnowbreakPak(paks / pak_name, base_key) as reader:
            for path in sorted(paths):
                module = classify(path)
                if module is None or path.casefold() in owners:
                    skipped += 1
                    continue
                data = reader.read(path)
                owners.add(path.casefold())
                dest = staging / module / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                overlay_count += 1
    print(f"Rollback overlay: {overlay_count} files ({skipped} kept official or already covered by upstream)")

    # Add December atlas frames with redirected texture references.
    atlas_added = 0
    for source, (dest, ref) in sorted(atlas_plan.items()):
        module = "2D-WindowsNoEditor"
        key = dest.casefold()
        if key in owners:
            raise ValueError(f"Atlas destination conflict: {dest}")
        data = (december_dir / source).read_bytes()
        if source.endswith(".uasset"):
            data = redirect_texture_reference(data, ref)
        owners.add(key)
        target = staging / module / dest
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        atlas_added += 1
    print(f"Atlas redirects: {atlas_added} files")

    paks_out = out / "~ix"
    if paks_out.exists():
        shutil.rmtree(paks_out)
    paks_out.mkdir(parents=True)
    for module in MODULES:
        source = staging / module
        pak = paks_out / f"Patch_Xpand_AntiAmend_{module}{PAK_SUFFIX}.pak"
        builder = repak.PakBuilder().compression([repak.Compression.ZLIB])
        with builder.writer(str(pak), version=PAK_VERSION, mount_point="../../../") as writer:
            for file in sorted(source.rglob("*")):
                if file.is_file():
                    writer.write_file(file.relative_to(source).as_posix(), file.read_bytes(), compress=True)
        with repak.PakBuilder().reader(str(pak)) as reader:
            entries = len(reader.entries())
            if reader.version != PAK_VERSION or reader.mount_point != "../../../":
                raise ValueError(f"Unexpected PAK metadata in {pak.name}")
        print(f"  packed {pak.name}: {entries} entries, {pak.stat().st_size / 1048576:.1f} MiB")
    shutil.rmtree(staging)
    print(f"Done in {time.time() - t0:.1f}s -> {paks_out}")
    print("Install: close the game, back up and remove old Mods/Riki paks, copy the *_101_P.pak files")
    print("         above into <Game>/Content/Paks/~ix, then start the game normally (localization = 1).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--paks", required=True, type=Path, help="Game/Content/Paks directory of a 3.6.0.227 install")
    parser.add_argument("--out", type=Path, default=Path(".dist-36227"), help="Output directory (default: .dist-36227)")
    parser.add_argument("--key", default=DEFAULT_PAK_KEY, help="Base PAK AES key (hex); defaults to the public Snowbreak key")
    args = parser.parse_args()
    build(args)


if __name__ == "__main__":
    main()
