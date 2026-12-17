# Snowbreak-AnitAmend

[![build](https://img.shields.io/badge/build-passing-brightgreen.svg)](https://github.com/ahalpha/Snowbreak-AnitAmend/releases/latest)

尘白禁区反和谐模组

> [!IMPORTANT]
> Please assess and assume any potential risk of account suspension yourself.
>
> 请自行评估并承担可能的封号风险。
> 
> To avoid unnecessary impact, it is not recommended to promote or advertise any mods on official public platforms.
>
> 为避免不必要的影响，不建议在正式的公开平台进行宣传或推广模组。
>
> This mod is fan-made unofficial content and is not directly affiliated with the game’s official developers/publisher.
>
> 此模组为玩家自制的非官方内容，与游戏官方无直接关联。

---

**简体中文** | [English](/.docs/README.md)

## 信息

### 游戏版本 3.6.0.227（2026-12-16 更新）

2026-12-16 更新原地替换了约 9,800 个 UI、Spine、角色和剧情资源，新增了 12 月专属立绘帧，并修改了 `amend_CGSpine.txt` / `amend_Spine.txt` 的键。单独的 Riki 表补丁因此不再使用：Basic 模块会在运行期完成 `Iterative/` + `*_a` 资源还原、图鉴 CG 修正以及新表适配。

3.6.0.227 的发布包还包含更新原地替换资源的旧版回滚（从旧官方包提取），并保留 12 月官方新增内容。构建方式见下文“为 3.6.0.227 重新构建”。

#### 安装（Windows，3.6.0.227）

1. 关闭游戏。备份并移除 `Game/Content/Paks/Mods`、`~mods`、`~ix` 中旧的 `Patch_Xpand_AntiAmend_*` 包。旧版 `Riki-Universal` 包请勿再使用（整表覆盖会与新版资源表冲突）。保留所有官方 `PAK_*`、`APP_Game_*`、`Patch_*` 包。
2. 将七个 `Patch_Xpand_AntiAmend_*_101_P.pak` 复制到 `Game/Content/Paks/~ix/`（不存在则新建）。`~ix` 最后挂载，优先级高于官方更新包。
3. 确认 `localization.txt` 中 `localization = 1`（启动器版位于 `game` 目录，Steam 版位于 `steamapps/common`），然后正常启动游戏。

以下问题并非模组导致：3.6.0.227 官方包中不存在 `/Game/Startup/UI/Picture/pic_login_dlc25_01` 和 `/Game/UI/Picture/Dungeons/gui_dungeonsrole02_other002_01`，未安装模组时也会请求失败并仅产生日志警告。

### 平台
依据文件命名：

- Universal - 全版本通用
- WindowsNoEditor - 仅期望在 Windows 环境中使用

### 修补类型

#### Basic - 基本修补
内置一个必要的 [`.lua`](https://github.com/ahalpha/Snowbreak-AnitAmend/blob/master/Basic-Universal/ExtractedAssets/Game/Content/Script/Resource/ResourceAmend.lua) 文件，用于修补一些变量以启用基本的资源映射与限制解除。

- [x] 包含较新的皮肤修补
- [x] 包含大多数的立绘修补
- [x] 解除互动等界面限制
- [x] 解除臀部、乳摇限制
- [x] 包含 3.6.0.227 运行期兼容层（`Iterative/` / `*_a` 还原、图鉴 CG 修正、缺失资源 ID）
- [x] 包含图鉴运行期修正（不再需要单独安装 Riki 包）

#### Model - 模型修补
在使用基础修补之上，该补丁在精简体积的同时，能几乎的让所有角色的 3D 模型复原。

- [x] 包含原皮、皮肤的模型修补
- [x] 包含宿舍、浴巾的模型修补
- [x] 包含角色技能、大招模型修补

#### 2D - 立绘修补
在使用基础修补之上，修补了剩余的静态图含教程图、插图等，与 Live2D 立绘。

- [x] 包含立绘、静态 CG 修补
- [x] 包含 Live2D 立绘修补
- [x] 包含教程图修补
- [x] 包含进入游戏时的静态图修补

#### Login - 登录界面修补
用于将静态登录界面改为动态。

- [x] 包含 3.6 登录界面修补

#### Plot - 剧情修补
用于修补剧情的相关内容。

- [x] 包含主线剧情修补
- [x] 包含角色剧情修补
- [x] 包含好感剧情修补
- [x] 支持多语言文本

#### Scene - 互动场景修补
用于修补互动场景的相关内容。

- [x] 包含但不限于 `某些不能转动视角的场景` 等修补

#### House - 宿舍修补
用于修补宿舍的相关内容。

- [x] 包含洗澡事件修补
- [x] 包含温泉中心的衣服修补
- [x] 包含薇蒂雅家具动画修补

#### Riki - 图鉴修补（已弃用，功能并入 Basic）
图鉴修补现由 Basic 模块在运行期完成，直接使用当前游戏的 `resource.txt`、`Riki.txt` 与 `amend_CGSpine.txt`。请勿再安装旧版 `Riki-Universal` 包：它的整表覆盖会屏蔽游戏更新新增的资源记录。

*目前这里仅有以上 7 种修补类型，Riki 不再作为单独包发布。*

## 为 3.6.0.227 重新构建

仓库中的 `RawAssets` 只包含模组自制资产；3.6.0.227 发布包还需要 `Patch_UFS_12` / `Patch_NonUFS_12` 原地替换资产的旧版回滚。`tools/build_36227.py` 可以从本地 3.6.0.227 安装目录重建全部七个覆盖包：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe tools\build_36227.py --paks "D:\Program Files (x86)\SeasunCBJQos\Game\cbjq\game\Game\Content\Paks" --out .dist-36227
```

脚本只读取本地官方包，将七个 `Patch_Xpand_AntiAmend_*_101_P.pak` 输出到 `.dist-36227/~ix`，可用于启动器版或 Steam 版。它会保留 12 月官方内容（`House.lua`、宿舍 UI、`gacha.txt`、两个视频和新的 `amend_*` 表），回滚约 9,800 个原地替换资产，并将 12 月新增立绘帧重定向到 `AAExtras` 下的独立纹理副本（共 104 个图集相关文件）。

## 自行构建

1. 安装任意版本的 [虚幻引擎](https://www.unrealengine.com/download)。  
   *你可以选择与游戏相同的 **4.26** 版本，也可以选择较新的 **5.5** 版本。*  
   *本项目构建过程只需要使用其中的 `UnrealPak.exe`。*
   
2. 克隆本项目。

``` bash
git clone https://github.com/ahalpha/Snowbreak-AnitAmend.git
```

3. 使用 `UnrealPak.exe` 打包资产为 `.pak` ，可参考以下示例脚本。

> [!NOTE]
> 手动 UnrealPak 脚本只打包仓库中的 `RawAssets`。若要生成 3.6.0.227 发布包，请使用上文的 `tools/build_36227.py`，以便包含原地更新回滚和 12 月立绘重定向。

<details>
<summary>查看示例脚本</summary>

#### [!] 使用前请将 `$UnrealPakPath` 修改为你自己安装的 `UnrealPak.exe` 路径。

#### [!] 运行该脚本后，所有构建产物会输出至 `.dist/` 目录中。

``` powershell
$UnrealPakPath = "C:\Program Files\Epic Games\UE_4.26\Engine\Binaries\Win64\UnrealPak.exe"

$ErrorActionPreference = "Stop"

$patchNames = @(
    "2D-WindowsNoEditor",
    "Basic-Universal",
    "House-Universal",
    "Login-Universal",
    "Model-WindowsNoEditor",
    "Plot-Universal",
    "Scene-Universal"
)

$rootDir = $PSScriptRoot
$distDir = Join-Path $rootDir ".dist"
$listDir = Join-Path $distDir "_paklists"

New-Item -ItemType Directory -Force -Path $distDir | Out-Null
New-Item -ItemType Directory -Force -Path $listDir | Out-Null

foreach ($patchName in $patchNames) {
    Write-Host "Packing patch: $patchName"

    $sourceGameDir = Join-Path $rootDir "$patchName/RawAssets/Game"

    $pakFile = Join-Path $distDir "Patch_Xpand_AntiAmend_${patchName}_100_P.pak"
    $responseFile = Join-Path $listDir "${patchName}.txt"

    $sourceRootFull = (Resolve-Path $sourceGameDir).Path

    $lines = New-Object System.Collections.Generic.List[string]

    Get-ChildItem -Path $sourceRootFull -Recurse -File | ForEach-Object {
        $fileFullPath = $_.FullName

        $relativePath = $fileFullPath.Substring($sourceRootFull.Length).TrimStart('\', '/')
        $relativePath = $relativePath -replace '\\', '/'

        $pakPath = "../../../Game/$relativePath"

        $src = $fileFullPath -replace '\\', '/'
        $line = "`"$src`" `"$pakPath`""

        $lines.Add($line)
    }

    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllLines($responseFile, $lines, $utf8NoBom)

    if (Test-Path $pakFile) {
        Remove-Item $pakFile -Force
    }

    & $UnrealPakPath $pakFile "-Create=$responseFile" -compress "-compressionformat=Oodle"

    if ($LASTEXITCODE -ne 0) {
        throw "UnrealPak failed: $patchName"
    }

    Write-Host "Done: $pakFile"
    Write-Host ""
}

Write-Host "All patches finished."
```

</details>
