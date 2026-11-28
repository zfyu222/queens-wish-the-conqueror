"""Build the independent experience enhancement archive."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from stage_text import PROJECT, read_json, sha

VERSION = "1.0"
TOOLS = "体验优化工具"
GUIDE = "体验优化说明.txt"
SUMS = "体验优化_SHA256SUMS.txt"
ARCHIVE = f"女王之愿：征服者_体验优化{VERSION}.zip"


def package(adapter, main, destination):
    build = read_json(adapter / "adapter_build.json")
    baseline = read_json(main / "PATCH_MANIFEST.json")
    binary = adapter / "SDL2.dll"
    main_adapter, = [row for row in baseline["files"] if row["path"] == binary.name]
    registry, = [row for row in baseline["files"] if row["path"] == "QueenWishChinese/resources.bin"]
    if (not build.get("enhancement") or build["status"] != "build_verified"
            or sha(binary) != build["adapter_sha256"]
            or build["original_sdl_sha256"] != main_adapter["source_sha256"]
            or build["adapter_sha256"] == main_adapter["sha256"]):
        raise ValueError("Enhancement build and compatible main release do not match")

    files = {f"{TOOLS}/adapter.bin": binary.read_bytes()}
    manifest = {
        "version": VERSION,
        "requires_chinese_patch": baseline["version"],
        "exe_sha256": baseline["exe_sha256"],
        "main_adapter_sha256": main_adapter["sha256"],
        "registry_sha256": registry["sha256"],
        "original_sdl_sha256": build["original_sdl_sha256"],
        "adapter_sha256": build["adapter_sha256"],
    }
    files[f"{TOOLS}/manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    for source, name in (("enhancement.ps1", "patch.ps1"), ("enhancement_settings.ps1", "settings.ps1")):
        files[f"{TOOLS}/{name}"] = (PROJECT / "Repack" / source).read_text(encoding="utf-8-sig").encode("utf-8-sig")
    files["体验设置.cmd"] = (
        "@echo off\r\nchcp 65001 >nul\r\n"
        f'powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0{TOOLS}\\patch.ps1"\r\n'
        'set "patch_status=%errorlevel%"\r\n'
        'if not "%patch_status%"=="0" pause\r\n'
        'exit /b %patch_status%\r\n'
    ).encode("utf-8")
    files[GUIDE] = f"""《女王之愿：征服者》体验优化补丁 {VERSION}

适用版本
Windows 64 位 Steam Build 20375255，需先安装简体中文汉化 {baseline['version']}。

体验设置
退出游戏，解压到 Queen's Wish.exe 所在目录。双击「体验设置.cmd」，调整选项并点「应用」，然后从 Steam 启动游戏。
探索移动速度可调至 50%～300%，100% 为原速。
汉化文字可调至 100%～300%，固定界面会按可用空间缩小字号。
在游戏判定为可见、可使用的物体上显示金色图标。
移动时镜头跟随探索队伍或当前行动的角色，停下后可以自由拖动镜头。

恢复默认及升级
在同一个面板点「恢复默认」即可回到主汉化的字号和原版移动速度，并关闭两个体验开关。
升级或卸载主汉化前，先在体验设置中恢复默认。
升级体验优化时解压新版，再打开「体验设置.cmd」应用选项。
""".encode("utf-8-sig")
    files[SUMS] = "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())).encode("utf-8")
    with TemporaryDirectory(dir=destination.parent) as temp:
        temporary = Path(temp) / destination.name
        with ZipFile(temporary, "x", compression=ZIP_DEFLATED) as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        with ZipFile(temporary) as archive:
            if archive.testzip() or set(archive.namelist()) != files.keys():
                raise ValueError("Incomplete enhancement archive")
            for name, data in files.items():
                if archive.read(name) != data:
                    raise ValueError(f"Enhancement entry differs: {name}")
        temporary.rename(destination)
    return {"archive": destination.name, "sha256": sha(destination), "contents": len(files), **manifest}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", required=True, type=Path)
    parser.add_argument("--main", default=PROJECT / "Dispatch/Files", type=Path)
    parser.add_argument("--out", default=PROJECT / "Dispatch" / ARCHIVE, type=Path)
    args = parser.parse_args()
    print(json.dumps(package(args.adapter.resolve(), args.main.resolve(), args.out.resolve()), ensure_ascii=False))
