# Mobile (iOS / Android_ASTC) 3.6.0.227 build

These tools convert the Windows `2D-WindowsNoEditor` and `Model-WindowsNoEditor`
packages from `tools/build_36227.py` into mobile **ASTC 4x4** packages.
The approach follows [auiphc's PR #8](https://github.com/ahalpha/Snowbreak-AnitAmend/pull/8)
(UE4-DDS-Tools → TGA → astcenc → ASTC DDS → inject into uasset), extended to the
3.6.0.227 rollback build and to Android's `Android_ASTC` format.

## Files

| File | Purpose |
| --- | --- |
| `ensure_deps.py` | Download + SHA-256-verify UE4-DDS-Tools v0.6.1 and astc-encoder 5.4.0 into `.mobile-deps/` |
| `build_mobile_36227.py` | Unpack 2D/Model, find DXT/BC uassets, convert in parallel, inject, pack and verify |
| `build_astc_mip_dds.py` | Build a full-mipmapped ASTC DDS (adapted from PR #8) |
| `inject_astc.py` | Change the pixel format to `PF_ASTC_4x4` and inject the DDS (adapted from PR #8) |

## Usage

```powershell
# after tools/build_36227.py produced .dist-36227/~ix
..venvScriptspython.exe toolsmobileensure_deps.py
..venvScriptspython.exe toolsmobileuild_mobile_36227.py --windows-dist .dist-36227/~ix --jobs 12
```

Options: `--out` (default `.dist-36227-mobile`), `--deps` (default `.mobile-deps`),
`--work`, `--block-size` (default `4x4`), `--quality` (default `medium`),
`--jobs`, `--threads`, `--force`, `--limit` (testing), `--max-part-mib` (default 1900).

GitHub release assets are limited to 2 GiB. When a mobile module pak is larger
than `--max-part-mib`, it is balanced and packed into `...-MobileASTC-part1_101_P.pak`,
`...-part2...` parts; all parts go into the same mobile mods folder. In this build
the 2D module is ~3.2 GiB, so it becomes two ~1.6 GiB parts; Model is a single pak.

The Windows distribution can also be a flat directory of the seven
`*_101_P.pak` files. The script creates:

```text
.dist-36227-mobile/
  ~ix/
    Patch_Xpand_AntiAmend_2D-MobileASTC-part1_101_P.pak   # both parts required
    Patch_Xpand_AntiAmend_2D-MobileASTC-part2_101_P.pak
    Patch_Xpand_AntiAmend_Model-MobileASTC_101_P.pak
    Patch_Xpand_AntiAmend_Basic-Universal_101_P.pak     # shared
    Patch_Xpand_AntiAmend_House-Universal_101_P.pak     # shared
    Patch_Xpand_AntiAmend_Login-Universal_101_P.pak     # shared
    Patch_Xpand_AntiAmend_Plot-Universal_101_P.pak      # shared
    Patch_Xpand_AntiAmend_Scene-Universal_101_P.pak     # shared
  mobile_build_report.json
  mobile_build_progress.json
  SHA256SUMS-mobile.txt
```

`mobile_build_report.json` records the texture counts, verification result,
pak entry counts and timing. The default `--work` directory is
`.dist-36227-mobile/work` (unpacked Windows files + converted ASTC files); it can
be removed after the build or kept for inspection.

## What gets converted

The 3.6.0.227 Windows packages contain 2,421 DXT/BC texture uassets:
2,271 in 2D (DXT1/DXT5) and 150 in Model (BC7/DXT1/DXT5). Every one is converted
to `PF_ASTC_4x4` with a full mip chain. All non-texture files are copied byte for
byte. A post-build scan asserts that no `PF_DXT*` / `PF_BC*` texture remains and
that ASTC is present.

Basic, House, Login, Plot and Scene have no DXT/BC textures in this build and are
shared unchanged as the Universal packages.

## iOS and Android

- **iOS** uses ASTC 4x4; this is the pipeline validated in auiphc's PR #8.
- **Android** is cooked as `Android_ASTC`; official Android packages are
  `*-Android_ASTC.pak` and use `PF_ASTC_*` textures, so the same mobile
  packages apply. Modern Android GPUs support ASTC 4x4. This repository's build
  validates the texture format but is not device-tested here.
- Use the three `-MobileASTC` packages **instead of** the two `-WindowsNoEditor`
  packages; keep the five Universal packages shared. The 2D parts must both be installed. Mobile mods go into the
  mobile client's `Paks/mods` location (not the Windows `~ix` folder).

## Requirements

- Windows x64 (the dependency bundle contains Windows Python and astcenc)
- Python 3.10+ with `repak==0.2.3.post1` (from `requirements.txt`)
- ~6 GB free scratch space for unpacked Windows + converted textures
- 24-core machine used ~10–15 minutes with `--jobs 16`; single-core runs are slower

## Attribution

The ASTC conversion concept and the initial `build_astc_mip_dds.py` /
`inject_astc.py` helpers are from auiphc's
[Snowbreak-AnitAmend PR #8](https://github.com/ahalpha/Snowbreak-AnitAmend/pull/8)
(`ios-support` branch). This directory adapts them for the 3.6.0.227 rollback
packages, adds parallel conversion/resume, verification and the shared
iOS/Android_ASTC package set.
