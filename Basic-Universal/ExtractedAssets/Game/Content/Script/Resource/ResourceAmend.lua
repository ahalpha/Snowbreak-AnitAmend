-- ========================================================
-- @File    : ResourceAmend.lua
-- @Brief   : 资源修正
-- ========================================================

---@class ResourceAmend 资源修正
ResourceAmend = ResourceAmend or { tbAmend2D = {}, tbAmendSpine = {}, tbAmendSequence = {}, tbAmend3D = {}, tbAmendAudio = {}, tbCGSpine = {}}

ResourceAmend.GID = 117
ResourceAmend.SID_BLACK = 17

local sProjectDir = UE4.UBlueprintPathsLibrary.ProjectDir()

if IsMobile() then
    sProjectDir = IsAndroid() and (UE4.UBlueprintPathsLibrary.ProjectPersistentDownloadDir() .. '/') or UE4.UBlueprintPathsLibrary.ProjectDir()
else
    sProjectDir = UE4.UBlueprintPathsLibrary.GetPath(UE4.UBlueprintPathsLibrary.GetPath(UE4.UBlueprintPathsLibrary.RootDir())) .. '/'
end

---方便测试
if WithEditor then
    sProjectDir = UE4.UBlueprintPathsLibrary.ProjectDir()
end

ResourceAmend.bNegated = false
ResourceAmend.bOpenAmend = false
ResourceAmend.bServerShield = false

---读取文件
---@param sFilePath string 文件路径
function ResourceAmend.ReadTxt(sFilePath)
    function splitFun(str,reps)
        local resultStrList = {}
        string.gsub(str,'[^'..reps..']+',function (w)
            table.insert(resultStrList,w)
        end)
        return resultStrList
    end
    local tbData = {}
    if UE4.UBlueprintPathsLibrary.FileExists(sFilePath) then
        local pFile = UE4.File()
        local bSuc = pFile:Open(sFilePath, 'r')
        if bSuc then
            local sRead = UE4.File.Read(pFile, 'a')
            print('ResourceAmend.ReadTxt :', sRead)
            if sRead and #sRead > 0 then
                local tbLine = splitFun(sRead, '\n') or {}
                for _, line in ipairs(tbLine or {}) do
                    local tb = splitFun(line, '=')
                    local sKeyName = tb[1] or ''
                    sKeyName = string.gsub(sKeyName, '%s+', '')
                    local sValue = tb[2] or ''
                    tbData[sKeyName] = string.gsub(sValue, '%s+', '') 
                end
            end
        else
            print('ResourceAmend.ReadTxt : open fail', sFilePath)
        end
        pFile:Close()
    else
        print('ResourceAmend.ReadTxt : file not exists', sFilePath)
    end
    return tbData
end

---读取本地设置
function ResourceAmend.ReadLocalFlag()
    local sFilePath = sProjectDir .. 'localization.txt'
    local pFile = UE4.File()

    ---不存在文件，需要创建文件
    if UE4.UBlueprintPathsLibrary.FileExists(sFilePath) then
        --local tbData = ResourceAmend.ReadTxt(sFilePath) or {}
        local nFlag = UE4.UUMGLibrary.GetLocalizationFlag()
        ResourceAmend.bNegated = (nFlag == 1)
        print('ResourceAmend.ReadLocalFlag :', nFlag)
    else
        local bSuc = pFile:Open(sFilePath, 'a+')
        if bSuc then
            local nDefaultFlag = UE4.UGameLibrary.GetGameIni_Int('Distribution', 'DefaultLocalization', 0)
            pFile:Write(string.format('localization = %d', nDefaultFlag))
            ResourceAmend.bNegated = nDefaultFlag == 1
        else
            ResourceAmend.bNegated = false
        end
        pFile:Flush()
        print('ResourceAmend.ReadLocalFlag Creat------------->', ResourceAmend.bNegated)
    end
    pFile:Close()
end

---检查道具获取时间是否在和谐时间内
function ResourceAmend.CheckTime(tbGDPL)
    if ResourceAmend.bServerShield then return true end
    ResourceAmend.tbCacheTime = ResourceAmend.tbCacheTime or {}
    if not tbGDPL then return true end
    local g, d, p, l = table.unpack(tbGDPL)
    local pTemplate = UE4.UItem.FindTemplate(g, d, p, l)
    if not pTemplate then return true end
    local sTime = pTemplate.ATime
    if not sTime or sTime == '' then return true end
    local nATime = ParseTime(string.sub(sTime, 2, -2))
    if nATime <= 0 then return true end

    local sGDPL = string.format('%s-%s-%s-%s', g, d, p, l)
    local nGetTime = -1
    if ResourceAmend.tbCacheTime[sGDPL] then
        nGetTime = ResourceAmend.tbCacheTime[sGDPL]
    else
        local tbItem = me:GetItemsByGDPL(g, d, p, l)
        if tbItem:Length() > 0 then
            local pItem = tbItem:Get(1)
            nGetTime = pItem:UserData()
            ResourceAmend.tbCacheTime[sGDPL] = nGetTime
        else
            return true
        end
    end

    if nGetTime <= 0 then return false end
    return nGetTime > nATime
end


function ResourceAmend.IsNegated()
    return ResourceAmend.bNegated
end

---是否资源修正
function ResourceAmend.IsFix()
    if ResourceAmend.bNegated then
        return false
    end
    return ResourceAmend.bOpenAmend
end

---是否修正3D资源路径（模型、材质）
---@param sPath string 资源路径
function ResourceAmend.IsFix3DPath(sPath)
    if not sPath then return false end
    if not ResourceAmend.IsFix() then return false end
    local tbCfg = ResourceAmend.tbAmend3D[sPath]
    if not tbCfg then return true end
    return ResourceAmend.CheckTime(tbCfg.tbGDPL)
end

---是否修正GDPL对应的功能
function ResourceAmend.IsFixGDPL(g, d, p, l)
    if g and d and p and l and tonumber(g) > 0 then 
		return ResourceAmend.IsFix() and ResourceAmend.CheckTime({g, d, p, l})
	else 
		return ResourceAmend.IsFix() and true or false
	end
end

---修正图片id
function ResourceAmend.AmendImageId(nId)
    if not nId then return end
    ResourceAmend.InjectExtraResource()
    ResourceAmend.EnsureRikiFixed()
    if ResourceAmend.UnbanResourceId(nId) then
        return nId
    end
    if not ResourceAmend.IsFix() then return nId end
    local tbCfg = ResourceAmend.tbAmend2D[nId]
    if tbCfg and ResourceAmend.CheckTime(tbCfg.tbGDPL) then
        return tbCfg.n18ban_path
    end
    return nId
end

---修正Spine资源
function ResourceAmend.AmendSpinePath(sPath)
    if not sPath then return end
    if not ResourceAmend.IsFix() then return sPath end
    local tbCfg = ResourceAmend.tbAmendSpine[sPath]
    if tbCfg and ResourceAmend.CheckTime(tbCfg.tbGDPL) then
        return tbCfg.s18ban_path
    end
    return sPath
end

---修正CGSpine资源
function ResourceAmend.AmendCGSpinePath(sPath)
    if not sPath then return end
    if not ResourceAmend.IsFix() then return sPath end
    local tbCfg = ResourceAmend.tbCGSpine[sPath]
    if tbCfg then
        return tbCfg.s18ban_path
    end
    return sPath
end

---修正Sequence资源
function ResourceAmend.AmendSequencePath(sPath)
    if not sPath then return end
    if not ResourceAmend.IsFix() then return sPath end
    local tbCfg = ResourceAmend.tbAmendSequence[sPath]
    if tbCfg and ResourceAmend.CheckTime(tbCfg.tbGDPL) then
        return tbCfg.s18ban_path
    end
    return sPath
end

---修正视频资源
function ResourceAmend.AmendMoviePath(sPath)
    if not sPath then return end
    if not ResourceAmend.IsFix() then return sPath end
    local tbCfg = ResourceAmend.tbAmendSpine[sPath]
    if tbCfg and ResourceAmend.CheckTime(tbCfg.tbGDPL) then
        return tbCfg.s18ban_path
    end
    return sPath
end

---修正音效
function ResourceAmend.AmendAudioId(nId)
    if not nId then return end
    if not ResourceAmend.IsFix() then return nId end
    local tbCfg = ResourceAmend.tbAmendAudio[nId]
    if tbCfg and ResourceAmend.CheckTime(tbCfg.tbGDPL) then
        return tbCfg.n18ban_path or nId
    end
    return nId
end

function ResourceAmend.FixSpineWidget(pWidget)
    if not pWidget then return end
    if not pWidget.Atlas or not pWidget.SkeletonData then return end

    local sOldAtlasPathName = UE4.UKismetSystemLibrary.GetPathName(pWidget.Atlas)
    local sFixAtlasPathName = ResourceAmend.AmendSpinePath(sOldAtlasPathName)
    if sOldAtlasPathName == sFixAtlasPathName then return end

    local pFixAtlas = UE4.UGameAssetManager.GameLoadAssetFormPath(sFixAtlasPathName)
    if not pFixAtlas then
        print('ResourceAmend.FixSpineWidget Atlas Error', sFixAtlasPathName) 
        return 
    end
    pWidget.Atlas = pFixAtlas

    local sOldSkeletonDataPathName = UE4.UKismetSystemLibrary.GetPathName(pWidget.SkeletonData)
    local sFixSkeletonDataPathName = ResourceAmend.AmendSpinePath(sOldSkeletonDataPathName)
    if sOldSkeletonDataPathName == sFixSkeletonDataPathName then return end

    local pFixSkeletonData = UE4.UGameAssetManager.GameLoadAssetFormPath(sFixSkeletonDataPathName)
    if not pFixSkeletonData then
        print('ResourceAmend.FixSpineWidget SkeletonData Error', sFixSkeletonDataPathName)  
        return 
    end
    pWidget.SkeletonData = pFixSkeletonData
end


---加载修正信息
function ResourceAmend.LoadAmend2DCfg()
    local tbFile = LoadCsv("resource/resource_amend/amend_2D.txt", 1)
    for _, tbLine in pairs(tbFile) do
        local nOriginal_Path = tonumber(tbLine.Original_Path)
        local n18ban_path = tonumber(tbLine['18ban_path'])
        local tbGDPL = Eval(tbLine.GDPL)

        if nOriginal_Path then
            ResourceAmend.tbAmend2D[nOriginal_Path] = {n18ban_path = n18ban_path, tbGDPL = tbGDPL}
        end
    end
    print('Load ../resource/resource_amend/amend_2D.txt')
end

---加载修正信息
function ResourceAmend.LoadAmendSpineCfg()
    local tbFile = LoadCsv("resource/resource_amend/amend_Spine.txt", 1)
    for _, tbLine in pairs(tbFile) do
        local sOriginal_Path = tbLine.Original_Path
        local s18ban_path = tbLine['18ban_path']
        local tbGDPL = Eval(tbLine.GDPL)

        if sOriginal_Path then
            ResourceAmend.tbAmendSpine[sOriginal_Path] = {s18ban_path = s18ban_path, tbGDPL = tbGDPL}
        end
    end
    print('Load ../resource/resource_amend/amend_Spine.txt')
end

-- 
function ResourceAmend.LoadAmendCGSpine()
    local tbFile = LoadCsv("resource/resource_amend/amend_CGSpine.txt", 1)
    for _, tbLine in pairs(tbFile) do
        local sOriginal_Path = tbLine.Original_Path
        local s18ban_path = tbLine['18ban_path']
        if sOriginal_Path then
            ResourceAmend.tbCGSpine[sOriginal_Path] = {s18ban_path = s18ban_path}
        end
    end
    print('Load ../resource/resource_amend/amend_CGSpine.txt')
end

---加载修正sequence信息
function ResourceAmend.LoadAmendSequenceCfg()
    local tbFile = LoadCsv("resource/resource_amend/amend_Sequence.txt", 1)
    for _, tbLine in pairs(tbFile) do
        local sOriginal_Path = tbLine.Original_Path
        local s18ban_path = tbLine['18ban_path']
        local tbGDPL = Eval(tbLine.GDPL)

        if sOriginal_Path then
            ResourceAmend.tbAmendSequence[sOriginal_Path] = {s18ban_path = s18ban_path, tbGDPL = tbGDPL}
        end
    end
    print('Load ../resource/resource_amend/amend_Sequence.txt')
end

---加载模型资源
function ResourceAmend.LoadAmend3DCfg()
    local tbFile = LoadCsv("resource/resource_amend/amend_3D.txt", 1)
    for _, tbLine in pairs(tbFile) do
        local sOriginal_Path = tbLine.Original_Path
        local s18ban_path = tbLine['18ban_path']
        local tbGDPL = Eval(tbLine.GDPL)

        if sOriginal_Path then
            ResourceAmend.tbAmend3D[sOriginal_Path] = {s18ban_path = s18ban_path, tbGDPL = tbGDPL}
        end
    end
    print('Load ../resource/resource_amend/amend_3D.txt')
end

---加载模型资源
function ResourceAmend.LoadAmendAudio()
    local tbFile = LoadCsv("resource/resource_amend/amend_Audio.txt", 1)
    for _, tbLine in pairs(tbFile) do
        local nOriginal_Path = tonumber(tbLine.Original_Path)
        local n18ban_path = tonumber(tbLine['18ban_path'])
        local tbGDPL = Eval(tbLine.GDPL)

        if nOriginal_Path then
            ResourceAmend.tbAmendAudio[nOriginal_Path] = {n18ban_path = n18ban_path, tbGDPL = tbGDPL}
        end
    end
    print('Load ../resource/resource_amend/amend_Audio.txt')
end

-- ========================================================
-- Runtime compatibility helpers for game 3.6.0.227 (2026-12-16)
-- The official resource/amend tables now reference "Iterative/" and
-- "*_a" variants, and amend_CGSpine.txt keys changed.  These helpers
-- remap only the affected entries at runtime, so the full resource
-- and Riki tables no longer need to be shipped in a mod pak.
-- Data-driven rules; no network access.
-- ========================================================

ResourceAmend.tbExtraResource = {
    [1803173] = "Picture/DLC36/pic_activity90_01.pic_activity90_01",
    [1803174] = "Picture/DLC36/pic_activity93_01.pic_activity93_01",
    [1803175] = "Picture/DLC36/pic_activity91_01.pic_activity91_01",
    [1803176] = "Picture/DLC36/pic_activity92_01.pic_activity92_01",
    [1803177] = "Picture/DLC36/pic_activity88_01.pic_activity88_01",
    [2601430] = "Icon/PlayerHead/130/Frames/icon_playerhead_128_130_png.icon_playerhead_128_130_png",
    [2601431] = "Icon/PlayerHead/200/icon_playerhead_128_200.icon_playerhead_128_200",
    [2601440] = "Icon/PlayerHead/130/Frames/icon_playerhead_094_130_png.icon_playerhead_094_130_png",
    [2601441] = "Icon/PlayerHead/200/icon_playerhead_094_200.icon_playerhead_094_200",
    [2900560] = "Icon/FriendBg/130/Frames/icon_friendbg015_130_png.icon_friendbg015_130_png",
    [2900561] = "Icon/FriendBg/200/icon_friendbg015_200.icon_friendbg015_200",
    [2900562] = "Picture/FriendBg/pic_friendbg015.pic_friendbg015",
    [3100120] = "Icon/Talkbubble/130/Frames/icon_talkbubble010_130_png.icon_talkbubble010_130_png",
    [3100121] = "Icon/Talkbubble/180/icon_talkbubble010_180.icon_talkbubble010_180",
    [3100122] = "Icon/Talkbubble/200/icon_talkbubble010_200.icon_talkbubble010_200",
    [3201250] = "Icon/TalkEmoji/130/Frames/icon_talkemoji187_130_png.icon_talkemoji187_130_png",
    [3201251] = "Icon/TalkEmoji/200/icon_talkemoji187_200.icon_talkemoji187_200",
}

-- Per-ID overrides for Riki CG rows whose paths cannot be derived
-- from the updated amend_CGSpine.txt alone.
ResourceAmend.tbRikiExcept = {
    [10084] = { nExt2 = 3501098 },
    [10087] = { nExt2 = 3501089 },
    [10095] = { sExt3 = "/Game/Plot/CgPlot/Chapter13_Plots/PoltAsset/Scene/PlotCG_069_02.PlotCG_069_02" },
    [10204] = { sExt3 = "/Game/Plot/CgPlot/Dlc36_Plots/PoltAsset/scene/PlotCG_0204_riki.PlotCG_0204_riki" },
    [10206] = { sExt3 = "/Game/Plot/CgPlot/Dlc36_Plots/PoltAsset/scene/PlotCG_0206_riki.PlotCG_0206_riki" },
    [10874] = { sExt3 = "/Game/Plot/CgPlot/Dlc33_plots/PoltAsset/Scene/PlotCG_0162.PlotCG_0162" },
    [10884] = { sExt3 = "/Game/Plot/CgPlot/Dlc33_plots/PoltAsset/Scene/PlotCG_0172.PlotCG_0172" },
    [10888] = { sExt3 = "/Game/Plot/CgPlot/Dlc34_plots/PoltAsset/Scene/PlotCG_0176.PlotCG_0176" },
    [11111] = { sExt3 = "/Game/Plot/CgPlot/Dlc11_Plots/PoltAsset/Scene/PlotCG_420_02.PlotCG_420_02" },
    [12102] = { nExt2 = 3501129, sExt3 = "/Game/Plot/CgPlot/Dlc12_Plots/PoltAsset/Scene/PlotCG_083.PlotCG_083" },
    [26101] = { sExt3 = "/Game/Plot/CgPlot/Dlc15_Plots/PoltAsset/Scene/PlotCG_429_riki.PlotCG_429_riki" },
}

ResourceAmend.tbDeBanScope = {
    "/Pose/Girl/", "/Pose/Fashion/",
    "/Icon/FashionHead/", "/Icon/FashionIcon/",
    "/Picture/Gacha/",
}
ResourceAmend.bDeBanAll = false
ResourceAmend.tbDeBanCache = {}
ResourceAmend.tbOriginalPath = {}
ResourceAmend.bExtraInjected = false
ResourceAmend.bRikiFixed = false
ResourceAmend.bRikiHooked = false

function ResourceAmend.Strip18BanSegment(sPart)
    sPart = string.gsub(sPart, "Iterative/", "")
    sPart = string.gsub(sPart, "([0-9a-zA-Z])_[aA](_png)$", "%1%2")
    sPart = string.gsub(sPart, "([0-9a-zA-Z])_[aA](_180)$", "%1%2")
    sPart = string.gsub(sPart, "([0-9a-zA-Z])_[aA](_200)$", "%1%2")
    sPart = string.gsub(sPart, "([0-9a-zA-Z])_[aA]$", "%1")
    return sPart
end

function ResourceAmend.Strip18BanPath(sPath)
    local tbPart = {}
    for sPart in string.gmatch(sPath, "[^%.]+") do
        tbPart[#tbPart + 1] = ResourceAmend.Strip18BanSegment(sPart)
    end
    if #tbPart == 0 then return sPath end
    return table.concat(tbPart, ".")
end

function ResourceAmend.AssetExists(sPath)
    local sPkg = string.match(sPath, "^(.-)%.[^%.]*$") or sPath
    sPkg = string.gsub(sPkg, "^/Game/", "")
    local bOk, bRet = pcall(function()
        return UE4.UUMGLibrary.IsFileExist(sPkg .. ".uasset")
    end)
    if not bOk then
        if not ResourceAmend.bAssetCheckWarned then
            ResourceAmend.bAssetCheckWarned = true
            print('ResourceAmend.AssetExists : IsFileExist unavailable ->', sPkg)
        end
        return false
    end
    return bRet == true
end

function ResourceAmend.TryUnbanPath(sPath)
    if not sPath or not string.find(sPath, "Iterative/", 1, true) then return nil end
    local bInScope = ResourceAmend.bDeBanAll
    if not bInScope then
        for _, sScope in ipairs(ResourceAmend.tbDeBanScope) do
            if string.find(sPath, sScope, 1, true) then
                bInScope = true
                break
            end
        end
    end
    if not bInScope then return nil end
    local vCache = ResourceAmend.tbDeBanCache[sPath]
    if vCache ~= nil then
        if vCache == false then return nil end
        return vCache
    end
    local sNew = ResourceAmend.Strip18BanPath(sPath)
    if sNew == sPath or not ResourceAmend.AssetExists(sNew) then
        ResourceAmend.tbDeBanCache[sPath] = false
        return nil
    end
    ResourceAmend.tbDeBanCache[sPath] = sNew
    return sNew
end

function ResourceAmend.UnbanResourceId(nId)
    if not Resource.tbResource then return false end
    local sPath = Resource.tbResource[nId]
    if not sPath then return false end
    local sNew = ResourceAmend.TryUnbanPath(sPath)
    if not sNew then return false end
    ResourceAmend.tbOriginalPath[nId] = sPath
    Resource.tbResource[nId] = sNew
    return true
end

function ResourceAmend.InjectExtraResource()
    if ResourceAmend.bExtraInjected then return end
    if not Resource.tbResource or not next(Resource.tbResource) then return end
    ResourceAmend.bExtraInjected = true
    local nAdd = 0
    for nId, sPath in pairs(ResourceAmend.tbExtraResource or {}) do
        if not Resource.tbResource[nId] then
            Resource.tbResource[nId] = Resource.FixPath("/Game/UI/", sPath)
            nAdd = nAdd + 1
        end
    end
    print('ResourceAmend.InjectExtraResource ->', nAdd)
end

function ResourceAmend.IsBetterCg(sPath, nId, sBestPath, nBestId)
    if not sBestPath then return true end
    local bIterA = string.find(sPath, "Iterative/", 1, true) and 1 or 0
    local bIterB = string.find(sBestPath, "Iterative/", 1, true) and 1 or 0
    if bIterA ~= bIterB then return bIterA < bIterB end
    local bSufA = string.match(sPath, "RikiCG/pic_riki01_PlotCG_%d+_[0-9]+%.") and 1 or 0
    local bSufB = string.match(sBestPath, "RikiCG/pic_riki01_PlotCG_%d+_[0-9]+%.") and 1 or 0
    if bSufA ~= bSufB then return bSufA < bSufB end
    return nId < nBestId
end

function ResourceAmend.BuildRikiIndex()
    if ResourceAmend.tbRikiCG then return end
    ResourceAmend.tbRikiCG = {}
    ResourceAmend.tbCGOrig = {}
    for nId, sPath in pairs(Resource.tbResource or {}) do
        local sTok = string.match(tostring(sPath), "RikiCG/pic_riki01_PlotCG_(%d+)")
        if sTok then
            local nTok = tonumber(sTok)
            if nTok and (ResourceAmend.tbRikiCG[nTok] == nil
                or ResourceAmend.IsBetterCg(sPath, nId,
                    Resource.tbResource[ResourceAmend.tbRikiCG[nTok]],
                    ResourceAmend.tbRikiCG[nTok])) then
                ResourceAmend.tbRikiCG[nTok] = nId
            end
        end
    end
    for sOriginal, tbCfg in pairs(ResourceAmend.tbCGSpine or {}) do
        local sTok = string.match(tostring(tbCfg.s18ban_path or ""), "PlotCG_(%d+)")
        if sTok then
            local nTok = tonumber(sTok)
            if nTok then
                local sClean = ResourceAmend.Strip18BanPath(sOriginal)
                local sCand = (sClean ~= sOriginal and ResourceAmend.AssetExists(sClean)) and sClean or sOriginal
                local sBest = ResourceAmend.tbCGOrig[nTok]
                if sBest == nil then
                    ResourceAmend.tbCGOrig[nTok] = sCand
                else
                    local bSufA = string.match(sCand, "PlotCG_%d+_[0-9]+%.") and 1 or 0
                    local bSufB = string.match(sBest, "PlotCG_%d+_[0-9]+%.") and 1 or 0
                    if bSufA < bSufB or (bSufA == bSufB and sCand < sBest) then
                        ResourceAmend.tbCGOrig[nTok] = sCand
                    end
                end
            end
        end
    end
    local nCG, nOrig = 0, 0
    for _ in pairs(ResourceAmend.tbRikiCG) do nCG = nCG + 1 end
    for _ in pairs(ResourceAmend.tbCGOrig) do nOrig = nOrig + 1 end
    print('ResourceAmend.BuildRikiIndex ->', nCG, '/', nOrig)
end

function ResourceAmend.FixRikiConfig()
    if ResourceAmend.bRikiFixed then return end
    if not RikiLogic or not RikiLogic.tbCfg then return end
    if not Resource.tbResource or not next(Resource.tbResource) then return end
    ResourceAmend.bRikiFixed = true
    ResourceAmend.BuildRikiIndex()
    local nFix, nRow = 0, 0
    for nId, tbInfo in pairs(RikiLogic.tbCfg) do
        if type(tbInfo) == "table" then
            nRow = nRow + 1
            local sE2, sE3 = tbInfo.Extension2, tbInfo.Extension3
            local bFixed = false
            if sE2 and string.match(sE2, "^%d+$") then
                local nE2 = tonumber(sE2)
                local sPath = ResourceAmend.tbOriginalPath[nE2]
                    or (Resource.tbResource and Resource.tbResource[nE2])
                if sPath and string.find(sPath, "Iterative/", 1, true) then
                    local sTok = string.match(sPath, "PlotCG_(%d+)")
                        or string.match(sPath, "Plot_CG_(%d+)")
                    if sTok then
                        local nTok = tonumber(sTok)
                        if ResourceAmend.tbRikiCG[nTok] then
                            tbInfo.Extension2 = ResourceAmend.tbRikiCG[nTok]
                            bFixed = true
                        end
                        if (not sE3 or sE3 == "") and ResourceAmend.tbCGOrig[nTok] then
                            tbInfo.Extension3 = ResourceAmend.tbCGOrig[nTok]
                            bFixed = true
                        end
                    end
                end
            end
            local tbExc = ResourceAmend.tbRikiExcept[nId]
            if tbExc then
                if tbExc.nExt2 then
                    tbInfo.Extension2, bFixed = tbExc.nExt2, true
                end
                if tbExc.sExt3 then
                    tbInfo.Extension3, bFixed = tbExc.sExt3, true
                end
            end
            if bFixed then nFix = nFix + 1 end
        end
    end
    print('ResourceAmend.FixRikiConfig ->', nFix, '/', nRow)
end

function ResourceAmend.EnsureRikiFixed()
    if ResourceAmend.bRikiFixed then return end
    ResourceAmend.InjectExtraResource()
    if RikiLogic and RikiLogic.tbCfg and next(RikiLogic.tbCfg) then
        ResourceAmend.FixRikiConfig()
        return
    end
    if ResourceAmend.bRikiHooked then return end
    if not RikiLogic or not RikiLogic.LoadRikiCfg then return end
    ResourceAmend.bRikiHooked = true
    local pOldLoadRikiCfg = RikiLogic.LoadRikiCfg
    RikiLogic.LoadRikiCfg = function(self, ...)
        pOldLoadRikiCfg(self, ...)
        ResourceAmend.bRikiFixed = false
        ResourceAmend.FixRikiConfig()
    end
    print('ResourceAmend : RikiLogic.LoadRikiCfg hooked')
end


ResourceAmend.LoadAmend2DCfg()
ResourceAmend.LoadAmendSpineCfg()
ResourceAmend.LoadAmendSequenceCfg()
ResourceAmend.LoadAmend3DCfg()
ResourceAmend.LoadAmendAudio()
ResourceAmend.LoadAmendCGSpine()

ResourceAmend.InjectExtraResource()
ResourceAmend.EnsureRikiFixed()

ResourceAmend.ReadLocalFlag()

function ResourceAmend.UpdateAmendFlag()
    if not me then return end
    local nFlag = me:GetGlobalAttr('SKIN_AMEND_SWITCH')
    ResourceAmend.bOpenAmend = nFlag > 0
    print('ResourceAmend.UpdateAmendFlag ->', nFlag)
end

function ResourceAmend.IsShield()
    if not me then return true end
    local nSelfShieldFlag = 0
    -- local nSelfShieldFlag = me:GetAttribute(ResourceAmend.GID, ResourceAmend.SID_BLACK)

    if nSelfShieldFlag > 0 then
        return true
    end

    local nGlobalShieldTimeStart = me:GetGlobalAttr('LOCALIZATION_TIME_SWITCH')
    local nGlobalShieldTimeEnd = me:GetGlobalAttr('LOCALIZATION_TIME_OVER_SWITCH')

    ---未开启时间屏蔽
    if nGlobalShieldTimeStart == 0 and nGlobalShieldTimeEnd == 0 then
        return false
    end

    local nCreateTime = me:CreateTime()
    --没有配置结束时间
    if nGlobalShieldTimeEnd == 0 then
        ---屏蔽配置时间之后的玩家
        if nCreateTime > nGlobalShieldTimeStart then
            return true
        end
    else
        ---屏蔽在时间段的玩家
        if nCreateTime > nGlobalShieldTimeStart and nCreateTime < nGlobalShieldTimeEnd then
            return true
        end
    end
    return false
end

EventSystem.On(Event.OnGlobalAttrs, function()
    ResourceAmend.UpdateAmendFlag()
end)

EventSystem.On(Event.Logined, function(bReconnected, bNeedRename)
    if me then
        me:SetGlobalAttr("BUTTOCK_SWITCH", 0)
        me:SetGlobalAttr("BREASTS_SWITCH", 0)
        me:SetGlobalAttr("AGE_PROTECT_LEVEL", 0)
        me:SetGlobalAttr("SKIN_AMEND_SWITCH", 0)
        me:SetGlobalAttr("LOCALIZATION_TIME_SWITCH", 0)
        me:SetGlobalAttr("LOCALIZATION_TIME_OVER_SWITCH", 0)
    end

    if bReconnected then return end
    ResourceAmend.tbCacheTime = {}
    ResourceAmend.UpdateAmendFlag()
    
    ResourceAmend.bServerShield = ResourceAmend.IsShield()
    if ResourceAmend.bServerShield then
        ResourceAmend.bNegated = false
    else
        ResourceAmend.ReadLocalFlag()
    end
    print('ResourceAmend : Shield', ResourceAmend.bServerShield, ResourceAmend.bNegated)
end)
