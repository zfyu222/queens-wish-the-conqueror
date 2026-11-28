        $materialized=@{}
        $decoder=Within $PSScriptRoot 'xdelta3.exe'
        if((Digest $decoder) -ne $config.decoder_sha256) { throw '补丁工具不完整，请重新解压。' }
        $slot=Within $deltaStage 'work'
        $null=New-Item -ItemType Directory -Path $slot
        foreach($file in $manifest.files) {
            $target=Within $root $file.path
            $current=Digest $target
            $saved=Within $stateDir ('original/'+$file.path)
            if($file.kind -eq 'forward') {
                if($current -and $current -ne $file.sha256) { throw 'SDL2_original.dll 与此版本不匹配。' }
                $originalSDL=Within $root 'SDL2.dll'
                if((Digest $originalSDL) -ne $file.sha256) {
                    $originalSDL=Within $stateDir 'original/SDL2.dll'
                }
                if((Digest $originalSDL) -ne $file.sha256) { throw '无法找到匹配的原版 SDL2.dll。' }
                $materialized[$file.path]=$originalSDL
                continue
            }
            $archive=Within $root $file.archive_path
            if((Digest $archive) -ne $file.archive_sha256) { throw '补丁文件不完整，请重新解压。' }
            if(!$file.source_sha256 -and $current -and $current -ne $file.sha256 -and !$state) {
                throw ('补丁目标已存在：'+$file.path)
            }
            if($file.source_sha256 -and $current -ne $file.source_sha256 -and
               (Digest $saved) -ne $file.source_sha256) {
                throw ('游戏资源版本不匹配：'+$file.path)
            }
            if($file.kind -eq 'copy' -or $current -eq $file.sha256) {
                if($file.kind -eq 'copy') { $materialized[$file.path]=$archive }
                continue
            }
            if($current -eq $file.source_sha256) { $source=$target }
            else { $source=$saved }
            $inputFile=Within $slot 'original.bin'
            $patchFile=Within $slot 'patch.bin'
            $result=Within $slot 'result.bin'
            [IO.File]::Copy($source,$inputFile)
            [IO.File]::Copy($archive,$patchFile)
            $oldOptions=$env:XDELTA
            Push-Location -LiteralPath $slot
            try {
                $env:XDELTA=$null
                & $decoder -d -s original.bin patch.bin result.bin
                if($LASTEXITCODE -ne 0) { throw ('游戏资源重建失败：'+$file.path) }
            } finally {
                Pop-Location
                $env:XDELTA=$oldOptions
            }
            if((Digest $result) -ne $file.sha256) { throw ('重建校验失败：'+$file.path) }
            $output=Within $deltaStage ($file.id+'.bin')
            [IO.File]::Move($result,$output)
            [IO.File]::Delete($inputFile)
            [IO.File]::Delete($patchFile)
            $materialized[$file.path]=$output
        }
