#!/usr/bin/env python3
"""Build mobile (iOS / Android_ASTC) 3.6.0.227 overlay packages.

Takes the seven Windows 3.6.0.227 packages produced by build_36227.py and
converts every DXT/BC texture in the 2D and Model modules to ASTC 4x4, using
the idea from auiphc's PR #8 (ue4-dds-tools + astc-encoder + ASTC DDS inject).

Only 2D and Model contain DXT/BC textures in the 3.6.0.227 build; the other
five modules (Basic, House, Login, Plot, Scene) are platform-independent and
are copied unchanged for mobile use.

iOS uses ASTC 4x4.  The Android client is cooked as Android_ASTC and also
uses PF_ASTC_* textures, so the same mobile packages are used for both iOS
and Android (no Android-specific package is needed).

Usage (from a repo checkout with the Windows .dist-36227/~ix packages):
    python tools/mobile/build_mobile_36227.py --windows-dist .dist-36227/~ix
    python tools/mobile/build_mobile_36227.py --windows-dist .dist-36227/~ix --jobs 12

Dependencies (UE4-DDS-Tools v0.6.1 + astcenc 5.4.0) are downloaded into
.mobile-deps by tools/mobile/ensure_deps.py if missing.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import repak

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PAK_VERSION = repak.Version.V11
MOUNT_POINT = "../../../"
PAK_SUFFIX = "_101_P"
MOBILE_SUFFIX = "-MobileASTC"
TEXTURE_RE = re.compile(rb"PF_(?:DXT[0-9]|BC[0-9])")
ASTC_RE = re.compile(rb"PF_ASTC_[0-9]+x[0-9]+")

CONVERT_MODULES = ["2D-WindowsNoEditor", "Model-WindowsNoEditor"]
UNIVERSAL_MODULES = [
    "Basic-Universal",
    "House-Universal",
    "Login-Universal",
    "Plot-Universal",
    "Scene-Universal",
]
COMPANIONS = [".uexp", ".ubulk", ".uptnl"]


def find_pak(dist: Path, module: str) -> Path:
    """Find the module pak in a flat dist dir or in its ~ix subdir."""
    roots = [dist, dist / "~ix"]
    hits: list[Path] = []
    for root in roots:
        if root.is_dir():
            hits.extend(root.glob(f"*{module}*_P.pak"))
    # prefer the _101_P suffix used by this release
    hits = sorted(set(hits), key=lambda p: (p.name.endswith(f"{PAK_SUFFIX}.pak"), p.stat().st_size), reverse=True)
    if not hits:
        raise FileNotFoundError(f"No pak for module {module!r} under {dist}")
    return hits[0]


def resolve_deps(deps: Path) -> dict[str, Path]:
    tool = deps / "UE4-DDS-Tools-v0.6.1-Batch"
    astc_dir = deps / "astcenc-5.4.0-windows-x64"
    py = tool / "python" / "python.exe"
    main_py = tool / "src" / "main.py"
    astc = astc_dir / "bin" / "astcenc-avx2.exe"
    for p in (py, main_py, astc):
        if not p.exists():
            raise FileNotFoundError(
                f"Missing dependency {p}. Run tools/mobile/ensure_deps.py --deps {deps} first."
            )
    return {"tool": tool, "python": py, "main": main_py, "astc": astc, "tool_src": tool / "src"}


def unpack_windows(dist: Path, work: Path) -> dict[str, Path]:
    import repak as _repak

    windows_root = work / "windows"
    paths: dict[str, Path] = {}
    for module in CONVERT_MODULES:
        pak = find_pak(dist, module)
        dest = windows_root / module
        with repak.PakBuilder().reader(str(pak)) as reader:
            expected = len(reader.entries())
            if dest.is_dir() and sum(1 for x in dest.rglob("*") if x.is_file()) == expected:
                print(f"[unpack] {module}: reusing {expected} files in {dest}", flush=True)
                paths[module] = dest
                continue
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        t = time.time()
        with repak.PakBuilder().reader(str(pak)) as reader:
            reader.unpack(str(dest))
        got = sum(1 for x in dest.rglob("*") if x.is_file())
        if got != expected:
            raise RuntimeError(f"{module}: unpacked {got} files, pak has {expected} entries")
        print(f"[unpack] {module}: {got} files in {time.time() - t:.1f}s", flush=True)
        paths[module] = dest
    return paths


def texture_list(windows_module_dir: Path) -> list[str]:
    out: list[str] = []
    for ua in sorted(windows_module_dir.rglob("*.uasset")):
        if TEXTURE_RE.search(ua.read_bytes()):
            out.append(ua.relative_to(windows_module_dir).as_posix())
    return out


def has_valid_astc(path: Path) -> bool:
    try:
        data = path.read_bytes()
    except OSError:
        return False
    return bool(ASTC_RE.search(data)) and not TEXTURE_RE.search(data)


def _run(cmd: list[str], env: dict[str, str], timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
    )


def convert_one(
    rel: str,
    *,
    src_mod: Path,
    out_mod: Path,
    tmp_root: Path,
    ctx: dict,
    block: str,
    quality: str,
    threads: int,
    force: bool,
) -> dict:
    """Convert one texture uasset to ASTC; returns a result record."""
    t0 = time.time()
    src_ua = src_mod / rel
    out_ua = out_mod / rel
    stem = rel[:-len(".uasset")]
    if not force and has_valid_astc(out_ua) and all((out_mod / (stem + e)).exists() for e in COMPANIONS if (src_mod / (stem + e)).exists()):
        return {"rel": rel, "status": "skipped", "sec": 0.0}
    task_tmp = tmp_root / hashlib.md5(rel.encode("utf-8")).hexdigest()[:16]
    if task_tmp.exists():
        shutil.rmtree(task_tmp)
    task_tmp.mkdir(parents=True)
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["TMP"] = str(task_tmp)
    env["TEMP"] = str(task_tmp)
    env["UE4_DDS_TOOL_SRC"] = str(ctx["tool_src"])
    try:
        # 1. Export the texture to TGA(s) with UE4-DDS-Tools.
        p = _run(
            [str(ctx["python"]), "-E", str(ctx["main"]), str(src_ua),
             "--mode=export", "--export_as=tga", f"--save_folder={task_tmp}",
             "--skip_non_texture", "--version=4.26"],
            env,
        )
        tgas = sorted(task_tmp.glob("*.tga"))
        if p.returncode != 0 or not tgas:
            tail = (p.stdout or "").strip().splitlines()[-8:]
            raise RuntimeError(f"export failed (rc={p.returncode}, tgas={len(tgas)}): {' | '.join(tail)}")
        tga = tgas[0]
        # 2. Build a full-mip ASTC 4x4 DDS.
        dds = task_tmp / (src_ua.stem + ".dds")
        p = _run(
            [str(ctx["python"]), str(HERE / "build_astc_mip_dds.py"), str(tga), str(dds),
             "--astcenc", str(ctx["astc"]), "--tool-src", str(ctx["tool_src"]),
             "--block-size", block, "--quality", quality, "--threads", str(threads)],
            env,
        )
        if p.returncode != 0 or not dds.exists():
            tail = (p.stdout or "").strip().splitlines()[-8:]
            raise RuntimeError(f"astc build failed (rc={p.returncode}): {' | '.join(tail)}")
        # 3. Copy uasset + companions, then inject the ASTC DDS.
        out_ua.parent.mkdir(parents=True, exist_ok=True)
        for suffix in [".uasset"] + COMPANIONS:
            s = src_mod / (stem + suffix)
            if s.exists():
                shutil.copy2(s, out_mod / (stem + suffix))
        p = _run([str(ctx["python"]), str(HERE / "inject_astc.py"), str(out_ua), str(dds)], env)
        if p.returncode != 0:
            tail = (p.stdout or "").strip().splitlines()[-8:]
            raise RuntimeError(f"inject failed (rc={p.returncode}): {' | '.join(tail)}")
        if not has_valid_astc(out_ua):
            raise RuntimeError("post-inject check failed: ASTC marker missing or DXT/BC marker remains")
        return {"rel": rel, "status": "ok", "sec": round(time.time() - t0, 2), "tgas": len(tgas)}
    except Exception as exc:  # keep the build going; caller reports failures
        for suffix in [".uasset"] + COMPANIONS:
            q = out_mod / (stem + suffix)
            try:
                if q.exists():
                    q.unlink()
            except OSError:
                pass
        return {"rel": rel, "status": "failed", "sec": round(time.time() - t0, 2), "error": str(exc)[:1500]}
    finally:
        shutil.rmtree(task_tmp, ignore_errors=True)


def _pak_name(label: str, part: int | None = None) -> str:
    if part is None:
        return f"Patch_Xpand_AntiAmend_{label}{MOBILE_SUFFIX}{PAK_SUFFIX}.pak"
    return f"Patch_Xpand_AntiAmend_{label}{MOBILE_SUFFIX}-part{part}{PAK_SUFFIX}.pak"


def _write_pak(entries: list[Path], src: Path, conv: Path, pak: Path) -> tuple[int, int]:
    """Write one repak V11 zlib pak and verify its entry count/metadata."""
    used_conv = 0
    builder = repak.PakBuilder().compression([repak.Compression.ZLIB])
    with builder.writer(str(pak), version=PAK_VERSION, mount_point=MOUNT_POINT) as writer:
        for f in entries:
            rel = f.relative_to(src).as_posix()
            cf = conv / rel
            if cf.is_file():
                data = cf.read_bytes()
                used_conv += 1
            else:
                data = f.read_bytes()
            writer.write_file(rel, data, compress=True)
    with repak.PakBuilder().reader(str(pak)) as reader:
        n = len(reader.entries())
        if reader.version != PAK_VERSION or reader.mount_point != MOUNT_POINT:
            raise ValueError(f"unexpected pak metadata in {pak.name}")
        if n != len(entries):
            raise ValueError(f"{pak.name}: {n} entries != {len(entries)} source files")
    return n, used_conv


def _group_entries(entries: list[Path], src: Path, conv: Path) -> list[dict]:
    """Group companions (uasset + uexp/ubulk/uptnl) so they land in the same split part."""
    groups: dict[str, dict] = {}
    for f in entries:
        rel = f.relative_to(src).as_posix()
        suffix = Path(rel).suffix.lower()
        key = rel[: -len(suffix)] if suffix in {".uasset", ".uexp", ".ubulk", ".uptnl"} else rel
        g = groups.setdefault(key, {"files": [], "size": 0})
        g["files"].append(f)
        cf = conv / rel
        g["size"] += cf.stat().st_size if cf.is_file() else f.stat().st_size
    return [{"key": k, **v} for k, v in groups.items()]


def _split_bins(groups: list[dict], n: int) -> list[dict]:
    """Greedy largest-first balance into n groups (by final file size)."""
    bins = [{"groups": [], "size": 0} for _ in range(n)]
    for g in sorted(groups, key=lambda x: x["size"], reverse=True):
        b = min(bins, key=lambda x: x["size"])
        b["groups"].append(g)
        b["size"] += g["size"]
    return bins


def pack_mobile(window_dirs: dict[str, Path], astc_root: Path, out_dir: Path, max_part_mib: int = 1900) -> dict:
    """Pack the mobile modules; split any module over max_part_mib into portable parts.

    GitHub release assets are capped at 2 GiB.  The 3.6.0.227 2D ASTC package is
    ~3.2 GiB, so it is stored as ...-MobileASTC-part1_101_P.pak and
    ...-MobileASTC-part2_101_P.pak (both go into the same mobile mods folder).
    """
    stats = {}
    max_bytes = max_part_mib * 1048576
    for module in CONVERT_MODULES:
        src = window_dirs[module]
        conv = astc_root / module
        label = module.split("-")[0]
        entries = [f for f in sorted(src.rglob("*")) if f.is_file()]
        for old in out_dir.glob(f"Patch_Xpand_AntiAmend_{label}{MOBILE_SUFFIX}*{PAK_SUFFIX}.pak"):
            old.unlink()

        whole = out_dir / _pak_name(label)
        n, used = _write_pak(entries, src, conv, whole)
        if whole.stat().st_size <= max_bytes:
            parts = [{"pak": whole.name, "entries": n, "converted_files_used": used, "bytes": whole.stat().st_size}]
            print(f"[pack] {whole.name}: {n} entries, {whole.stat().st_size / 1048576:.1f} MiB, {used} converted files", flush=True)
        else:
            full_size = whole.stat().st_size
            whole.unlink()
            print(f"[pack] {label}: full pak is {full_size / 1073741824:.2f} GiB (> {max_part_mib} MiB limit) -> splitting into parts", flush=True)
            groups = _group_entries(entries, src, conv)
            nparts = 2
            while True:
                bins = _split_bins(groups, nparts)
                parts = []
                for i, b in enumerate(bins, 1):
                    pk = out_dir / _pak_name(label, i)
                    ents = [f for g in b["groups"] for f in g["files"]]
                    pn, pu = _write_pak(ents, src, conv, pk)
                    parts.append({"pak": pk.name, "entries": pn, "converted_files_used": pu, "bytes": pk.stat().st_size})
                if all(x["bytes"] <= max_bytes for x in parts):
                    break
                print(f"[pack] {label}: {nparts} parts exceeded {max_part_mib} MiB; retrying with more parts", flush=True)
                for x in parts:
                    (out_dir / x["pak"]).unlink(missing_ok=True)
                nparts += 1
            for x in parts:
                print(f"[pack] {x['pak']}: {x['entries']} entries, {x['bytes'] / 1048576:.1f} MiB, {x['converted_files_used']} converted files", flush=True)
        stats[module] = {
            "paks": parts,
            "parts": len(parts),
            "entries": sum(x["entries"] for x in parts),
            "bytes": sum(x["bytes"] for x in parts),
        }
    return stats


def verify_mobile(out_dir: Path, expected_textures: int) -> dict:
    """Scan the rebuilt mobile paks: no DXT/BC may remain; ASTC must be present."""
    report = {}
    total_astc_uassets = 0
    total_dxt = 0
    for module in ["2D", "Model"]:
        paks = sorted(out_dir.glob(f"Patch_Xpand_AntiAmend_{module}{MOBILE_SUFFIX}*{PAK_SUFFIX}.pak"))
        if not paks:
            raise FileNotFoundError(f"No mobile paks for {module} in {out_dir}")
        dxt: list[str] = []
        astc: list[str] = []
        total_entries = 0
        for pak in paks:
            with repak.PakBuilder().reader(str(pak)) as reader:
                es = reader.entries()
                total_entries += len(es)
                for e in es:
                    if e.endswith(".uasset"):
                        d = reader.get(e)
                        if TEXTURE_RE.search(d):
                            dxt.append(e)
                        if ASTC_RE.search(d):
                            astc.append(e)
        report[module] = {"paks": [p.name for p in paks], "entries": total_entries, "astc_uassets": len(astc), "dxt_uassets": len(dxt)}
        total_astc_uassets += len(astc)
        total_dxt += len(dxt)
        if dxt:
            print(f"[verify] WARNING: {module}: {len(dxt)} uassets still contain DXT/BC: {dxt[:3]}", flush=True)
    report["astc_uassets_total"] = total_astc_uassets
    report["dxt_uassets_remaining"] = total_dxt
    report["expected_texture_uassets"] = expected_textures
    if total_dxt:
        raise RuntimeError(f"{total_dxt} converted textures still contain DXT/BC")
    print(f"[verify] ASTC texture uassets: {total_astc_uassets}; remaining DXT/BC: {total_dxt}; expected: {expected_textures}", flush=True)
    return report


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--windows-dist", type=Path, default=ROOT / ".dist-36227" / "~ix",
                    help="Directory containing the Windows 3.6.0.227 packages (flat or its ~ix subdir)")
    ap.add_argument("--out", type=Path, default=ROOT / ".dist-36227-mobile", help="Output directory (mobile set)")
    ap.add_argument("--deps", type=Path, default=ROOT / ".mobile-deps", help="Dependency directory")
    ap.add_argument("--work", type=Path, default=None, help="Work directory (default: <out>/work)")
    ap.add_argument("--jobs", type=int, default=12, help="Parallel conversion jobs (default: 12)")
    ap.add_argument("--threads", type=int, default=1, help="astcenc threads per job (default: 1)")
    ap.add_argument("--block-size", default="4x4")
    ap.add_argument("--quality", default="medium")
    ap.add_argument("--limit", type=int, default=0, help="Convert only the first N textures (testing)")
    ap.add_argument("--force", action="store_true", help="Reconvert textures that already look converted")
    ap.add_argument("--pack", action="store_true", help="With --limit: also pack/verify partial output (testing)")
    ap.add_argument("--skip-unpack", action="store_true")
    ap.add_argument("--max-part-mib", type=int, default=1900, help="Split a mobile pak when it exceeds this size (GitHub cap is 2048 MiB)")
    args = ap.parse_args()
    if args.limit and not args.pack:
        args_pack = False
    else:
        args_pack = True

    t_start = time.time()
    dist = args.windows_dist.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    out_dir = out / "~ix"
    out_dir.mkdir(parents=True, exist_ok=True)
    work = (args.work or (out / "work")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    window_dirs = unpack_windows(dist, work) if not args.skip_unpack else {
        m: (work / "windows" / m) for m in CONVERT_MODULES
    }
    ctx = resolve_deps(args.deps.resolve())
    astc_root = work / "astc"
    tmp_root = work / "tmp"

    all_textures: dict[str, list[str]] = {}
    for module in CONVERT_MODULES:
        tl = texture_list(window_dirs[module])
        all_textures[module] = tl
        print(f"[scan] {module}: {len(tl)} DXT/BC texture uassets", flush=True)
        (astc_root / module).mkdir(parents=True, exist_ok=True)

    total_tex = sum(len(v) for v in all_textures.values())
    print(f"[build] {total_tex} textures -> ASTC {args.block_size} ({args.quality}); jobs={args.jobs}, threads/job={args.threads}", flush=True)

    results: list[dict] = []
    counts = {"ok": 0, "skipped": 0, "failed": 0}
    completed = 0
    progress_file = out / "mobile_build_progress.json"

    def record(res: dict, module: str) -> None:
        nonlocal completed
        res["module"] = module
        results.append(res)
        counts[res["status"]] = counts.get(res["status"], 0) + 1
        completed += 1
        if res["status"] == "failed":
            print(f"[FAIL] {module} {res['rel']}: {res.get('error', '')[:500]}", flush=True)
        if completed % 25 == 0 or completed == total_tex:
            print(f"[progress] {completed}/{total_tex} ok={counts['ok']} skipped={counts['skipped']} failed={counts['failed']} ({time.time() - t_start:.0f}s)", flush=True)
        if completed % 50 == 0 or completed == total_tex:
            try:
                progress_file.write_text(json.dumps({
                    "total": total_tex, "completed": completed, "counts": counts,
                    "last": res, "updated": time.strftime("%Y-%m-%d %H:%M:%S"),
                }, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError:
                pass

    # Largest first for better load balance.
    jobs_list: list[tuple[str, str, int]] = []
    for module in CONVERT_MODULES:
        for rel in all_textures[module]:
            size = 0
            stem = rel[:-len(".uasset")]
            for suffix in [".uasset"] + COMPANIONS:
                q = window_dirs[module] / (stem + suffix)
                if q.exists():
                    size += q.stat().st_size
            jobs_list.append((module, rel, size))
    jobs_list.sort(key=lambda x: x[2], reverse=True)
    if args.limit:
        jobs_list = jobs_list[: args.limit]

    tmp_root.mkdir(parents=True, exist_ok=True)
    with cf.ThreadPoolExecutor(max_workers=args.jobs) as ex:
        futs = {}
        for module, rel, _size in jobs_list:
            fut = ex.submit(
                convert_one, rel,
                src_mod=window_dirs[module], out_mod=astc_root / module,
                tmp_root=tmp_root, ctx=ctx, block=args.block_size,
                quality=args.quality, threads=args.threads, force=args.force,
            )
            futs[fut] = module
        for fut in cf.as_completed(futs):
            module = futs[fut]
            try:
                res = fut.result()
            except Exception as exc:
                res = {"rel": "?", "status": "failed", "sec": 0.0, "error": repr(exc)}
            record(res, module)

    ok_count = counts.get("ok", 0)
    skipped_count = counts.get("skipped", 0)
    failed = [r for r in results if r["status"] == "failed"]
    print(f"[summary] ok={ok_count} skipped={skipped_count} failed={len(failed)} in {time.time() - t_start:.0f}s", flush=True)

    if failed:
        (out / "mobile_build_failures.json").write_text(json.dumps(failed, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[summary] failures saved to {out / 'mobile_build_failures.json'}", flush=True)

    if args.limit and not args.pack:
        print("[test] --limit without --pack: stopping before pack/verify", flush=True)
        return 0 if not failed else 1

    # Copy the 5 platform-independent modules (same bytes as the Windows release) and create mobile paks.
    copied = []
    for module in UNIVERSAL_MODULES:
        pak = find_pak(dist, module)
        dst = out_dir / pak.name
        if pak.resolve() != dst.resolve():
            shutil.copy2(pak, dst)
        copied.append(dst.name)
        print(f"[copy] {pak.name} (universal, shared by Windows/mobile)", flush=True)

    pack_stats = pack_mobile(window_dirs, astc_root, out_dir, args.max_part_mib)
    verify = verify_mobile(out_dir, total_tex)

    mobile_paks = [out_dir / f"Patch_Xpand_AntiAmend_{m}{MOBILE_SUFFIX}{PAK_SUFFIX}.pak" for m in ["2D", "Model"]]
    checksum_lines = []
    for pak in sorted(out_dir.glob("*.pak")):
        checksum_lines.append(f"{sha256_file(pak)}  {pak.name}")
    (out / "SHA256SUMS-mobile.txt").write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")

    report = {
        "date": time.strftime("%Y-%m-%d %H:%M:%S"),
        "windows_dist": str(dist),
        "block_size": args.block_size,
        "quality": args.quality,
        "expected_textures": total_tex,
        "convert_counts": counts,
        "failures": failed,
        "universal_paks": copied,
        "mobile_paks": pack_stats,
        "verify": verify,
        "elapsed_sec": round(time.time() - t_start, 1),
    }
    (out / "mobile_build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[done] mobile packages in {out_dir}; report: {out / 'mobile_build_report.json'}", flush=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
