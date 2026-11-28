$ErrorActionPreference='Stop'
try {
    $root=Split-Path -Parent $PSScriptRoot
    $manifest=Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot 'manifest.json') | ConvertFrom-Json
    $exe=Join-Path $root "Queen's Wish.exe"
    function Digest($Path) {
        if ([IO.File]::Exists($Path)) {
            $stream=[IO.File]::OpenRead($Path)
            $hash=[Security.Cryptography.SHA256]::Create()
            try { return ([BitConverter]::ToString($hash.ComputeHash($stream))).Replace('-','').ToLowerInvariant() }
            finally { $hash.Dispose(); $stream.Dispose() }
        }
    }
    if ((Digest $exe) -ne $manifest.exe_sha256) { throw '请将体验优化补丁解压到受支持的游戏目录。' }
    $settingsDir=Join-Path $root 'QueenWishChinese'
    $ini=Join-Path $settingsDir 'enhancement.ini'
    $target=Join-Path $root 'SDL2.dll'
    if ((Digest (Join-Path $root 'SDL2_original.dll')) -ne $manifest.original_sdl_sha256 -or
        (Digest (Join-Path $settingsDir 'resources.bin')) -ne $manifest.registry_sha256) {
        throw '请先安装匹配版本的简体中文汉化补丁。'
    }
    $stateDir=Join-Path $settingsDir 'Enhancement'
    $backup=Join-Path $stateDir 'main-sdl.dll'
    $stateFile=Join-Path $stateDir 'state.json'
    $null=New-Item -ItemType Directory -Force -Path $stateDir
    $lock=[IO.File]::Open((Join-Path $stateDir 'operation.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    function PutChecked($Source,$Destination,$Expected) {
        $temporary=Join-Path (Split-Path -Parent $Destination) ([IO.Path]::GetRandomFileName())
        try {
            [IO.File]::Copy($Source,$temporary)
            if ((Digest $temporary) -ne $Expected) { throw '文件写入校验失败。' }
            if ([IO.File]::Exists($Destination)) { [IO.File]::Replace($temporary,$Destination,[NullString]::Value) }
            else { [IO.File]::Move($temporary,$Destination) }
        } finally { [IO.File]::Delete($temporary) }
    }
    function SaveState($Data) {
        $temporary=Join-Path $stateDir 'state.tmp'
        try {
            $Data | ConvertTo-Json -Compress | Set-Content -Encoding UTF8 -LiteralPath $temporary
            PutChecked $temporary $stateFile (Digest $temporary)
        } finally { [IO.File]::Delete($temporary) }
    }
    function ApplySettings([int]$Movement,[int]$FontSize,[bool]$Markers,[bool]$Camera) {
        $enabled=$Movement -ne 100 -or $FontSize -ne 100 -or $Markers -or $Camera
        $current=Digest $target
        $main=$manifest.main_adapter_sha256
        $desired=$main
        if ($enabled) { $desired=$manifest.adapter_sha256 }
        $state=$null
        if ([IO.File]::Exists($stateFile)) {
            $state=Get-Content -Raw -Encoding UTF8 -LiteralPath $stateFile | ConvertFrom-Json
        }
        if ($current -ne $main -and
            (!$state -or $state.main -ne $main -or $current -notin @($state.installed,$state.previous) -or
             (Digest $backup) -ne $main)) {
            throw '游戏中的汉化组件与本体验补丁版本不匹配。'
        }
        if ($current -ne $desired -and
            @(Get-Process -Name "Queen's Wish" -ErrorAction SilentlyContinue |
              Where-Object { !$_.Path -or $_.Path -eq $exe }).Count) {
            throw '请先退出游戏，再应用或恢复默认。'
        }
        $addon=Join-Path $PSScriptRoot 'adapter.bin'
        if ($enabled -and (Digest $addon) -ne $desired) {
            throw '体验优化文件不完整，请重新解压。'
        }
        if ($enabled -and $current -eq $main) { PutChecked $target $backup $main }
        $data=@(
            '[Movement]', ('Percent='+$Movement),
            '[Font]', ('Percent='+$FontSize),
            '[World]', ('InteractionIcons='+[int]$Markers), ('FollowCharacter='+[int]$Camera)
        )
        $temporary=Join-Path $stateDir 'settings.tmp'
        try {
            [IO.File]::WriteAllLines($temporary,[string[]]$data,[Text.Encoding]::Unicode)
            PutChecked $temporary $ini (Digest $temporary)
        } finally { [IO.File]::Delete($temporary) }
        if ($enabled -and $current -ne $desired) {
            SaveState @{main=$main;installed=$desired;previous=$current}
            PutChecked $addon $target $desired
        } elseif (!$enabled -and $current -ne $main) {
            PutChecked $backup $target $main
        }
        if ($enabled) { return '设置已应用，下次启动游戏时生效。' }
        return '已恢复默认，下次启动游戏时生效。'
    }
    $wasEnabled=(Digest $target) -ne $manifest.main_adapter_sha256
    & (Join-Path $PSScriptRoot 'settings.ps1') -Ini $ini -PreviouslyEnabled $wasEnabled -Apply ${function:ApplySettings}
} catch {
    Write-Host $_.Exception.Message
    exit 1
} finally {
    if ($lock) { $lock.Dispose() }
}
