"""Build and verify a local Windows release candidate, before the release gate."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from install_local import EXE, checked_path
from stage_text import PROJECT, read_json, sha

WORKSPACE = PROJECT.parents[1]
SHARED = WORKSPACE / ".agents/skills/game-release-patch/scripts"
XDELTA_SHA = "732980d52f9220dc81817ccdd0c295eadce8a0048a24c2a771a73f791ac824e9"
XDELTA_URL = "https://github.com/jmacd/xdelta/releases/tag/v3.2.2"
PAYLOAD = "汉化文件"
HELPER = "汉化工具"


def write_json(path, value, encoding="utf-8"):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding=encoding)


def replace_once(script, old, new):
    if script.count(old) != 1:
        raise ValueError(f"Shared installer changed at: {old}")
    return script.replace(old, new)


def make_installer():
    script = (SHARED / "player_installer.ps1").read_text(encoding="utf-8-sig")
    fragment = (PROJECT / "Repack/release_materialize.ps1").read_text(encoding="utf-8")
    script = replace_once(script, "        $newPaths=@{}", """        $deltaStage=Within $stateDir ('delta-'+[Guid]::NewGuid().ToString('N'))
        $null=New-Item -ItemType Directory -Path $deltaStage
""" + fragment + "\n        $newPaths=@{}")
    process_check = "Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($config.exe)) -ErrorAction SilentlyContinue"
    script = replace_once(script, process_check + ").Count", process_check
                          + " | Where-Object { !$_.Path -or $_.Path -eq (Within $root $config.exe) }).Count")
    target_manifest = "    $manifest=Get-Content"
    script = replace_once(script, target_manifest,
                          """    if((Digest (Within $root 'PATCH_MANIFEST.json')) -ne $config.manifest_sha256) {
        throw '补丁清单不完整，请重新解压。'
    }
""" + target_manifest)
    script = replace_once(script,
                          "            if((Digest (Within $root $file.archive_path)) -ne $file.sha256) "
                          "{ throw '补丁文件不完整，请重新解压。' }\n", "")
    script = replace_once(script,
                          "            CopyChecked (Within $root $file.archive_path) (Within $root $file.path) $file.sha256",
                          """            $target=Within $root $file.path
            if($materialized.ContainsKey($file.path)) {
                CopyChecked $materialized[$file.path] $target $file.sha256
            } elseif((Digest $target) -ne $file.sha256) {
                throw ('游戏文件在安装期间发生变化：'+$file.path)
            }""")
    return replace_once(script, "finally { if($lock) { $lock.Dispose() } }", """finally {
    try {
        if($deltaStage -and [IO.Directory]::Exists($deltaStage)) {
            $slot=Within $deltaStage 'work'
            if([IO.Directory]::Exists($slot)) {
                foreach($name in @('original.bin','patch.bin','result.bin')) {
                    [IO.File]::Delete((Within $slot $name))
                }
                [IO.Directory]::Delete($slot)
            }
            foreach($file in $manifest.files) {
                [IO.File]::Delete((Within $deltaStage ($file.id+'.bin')))
            }
            [IO.Directory]::Delete($deltaStage)
        }
    } finally { if($lock) { $lock.Dispose() } }
}""")


def write_guide(stage, config):
    spec = importlib.util.spec_from_file_location("release_packager", SHARED / "create_release_patch.py")
    shared = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shared)
    values = argparse.Namespace(**config, download_url=f"https://github.com/{config['repository']}/releases",
                                feedback_name=None, feedback_url=None)
    guide = shared.make_guide(values, config["version"], "")
    if config["version"] == "1.0":
        guide = guide.replace(f"- v1.0（{config['release_date']}）：首次发布\n", "- v1.0：首次发布\n")
    if config.get("enhancement"):
        guide = guide.replace("\n说明\n", "\n体验优化补丁（可选，推荐使用）\n" + config["enhancement"] + "\n\n说明\n")
    (stage / "补丁说明.txt").write_text(guide, encoding="utf-8-sig")


def build(stage, trial, adapter, originals, decoder, license_file, config):
    reference = read_json(trial / "TEST_MANIFEST.json")
    build_report = read_json(adapter / "adapter_build.json")
    if (reference["status"] != "assembled_for_user_testing"
            or build_report["status"] != "build_verified"
            or reference["adapter"]["export_count"] != build_report["export_count"]
            or reference["adapter"]["original_sdl_sha256"] != build_report["original_sdl_sha256"]
            or sha(decoder) != XDELTA_SHA):
        raise ValueError("The trial, adapter or xdelta3 executable failed provenance checks")
    adapter_row, = [row for row in reference["files"] if row["path"] == "SDL2.dll"]
    original_sdl = adapter_row["original_sha256"]
    if original_sdl != build_report["original_sdl_sha256"]:
        raise ValueError("The packaged SDL adapter needs a different original library")
    rows = [{"id": "forward", "path": "SDL2_original.dll", "kind": "forward", "sha256": original_sdl}]
    work_env = {name: value for name, value in os.environ.items() if name.upper() != "XDELTA"}
    (stage / PAYLOAD).mkdir()
    with TemporaryDirectory(prefix="qw-release-delta-") as work_path:
        work = Path(work_path)
        patch = work / "patch.bin"
        reconstructed = work / "reconstructed.bin"
        for index, row in enumerate(sorted(reference["files"], key=lambda item: item["path"] == "SDL2.dll")):
            name = row["path"]
            source_hash = row["original_sha256"]
            is_adapter = name == "SDL2.dll"
            installed = checked_path(adapter if is_adapter else trial, name)
            installed_hash = build_report["adapter_sha256"] if is_adapter else row["payload_sha256"]
            if sha(installed) != installed_hash:
                raise ValueError(f"Candidate hash mismatch: {name}")
            kind = "delta" if source_hash and not is_adapter else "copy"
            archive = f"{PAYLOAD}/{index:03d}.{'vcdiff' if kind == 'delta' else 'bin'}"
            dest = stage / archive
            original = checked_path(originals, name) if source_hash else None
            if original and sha(original) != source_hash:
                raise ValueError(f"Original hash mismatch: {name}")
            if kind == "delta":
                # The Windows xdelta binary uses narrow paths. Scratch inputs
                # and outputs have ASCII names relative to the process cwd.
                shutil.copyfile(original, work / "original.bin")
                shutil.copyfile(installed, work / "chinese.bin")
                for options in (["-e", "-A", "-s", "original.bin", "chinese.bin", "patch.bin"],
                                ["-d", "-s", "original.bin", "patch.bin", "reconstructed.bin"]):
                    subprocess.run([str(decoder), *options], cwd=work, env=work_env, check=True)
                if sha(reconstructed) != installed_hash:
                    raise ValueError(f"The delta does not reconstruct the tested bytes: {name}")
                shutil.move(patch, dest)
                reconstructed.unlink()
            else:
                shutil.copyfile(installed, dest)
            rows.append(dict(id=str(index), path=name, kind=kind, sha256=installed_hash,
                             source_sha256=source_hash, archive_path=archive, archive_sha256=sha(dest),
                             size=dest.stat().st_size))
    if len({row["path"].casefold() for row in rows}) != len(rows):
        raise ValueError("Duplicate installation paths")
    helper = stage / HELPER
    helper.mkdir()
    shutil.copyfile(decoder, helper / "xdelta3.exe")
    shutil.copyfile(license_file, helper / "xdelta-LICENSE.txt")
    (helper / "xdelta-NOTICE.txt").write_text(
        f"Xdelta 3.2.2. Copyright Joshua MacDonald. Apache License 2.0.\n{XDELTA_URL}\n",
        encoding="utf-8",
    )
    (helper / "patch.ps1").write_text(make_installer(), encoding="utf-8-sig")
    for label, action in (("安装汉化", "install"), ("卸载汉化", "uninstall")):
        (stage / f"{label}.cmd").write_text(
            '@echo off\nchcp 65001 >nul\n'
            f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0{HELPER}\\patch.ps1" -Action {action}\n'
            'if errorlevel 1 echo 操作失败，请查看上方提示。\npause\n',
            encoding="utf-8", newline="\r\n",
        )
    manifest = stage / "PATCH_MANIFEST.json"
    write_json(manifest, dict(version=config["version"], game_version=config["game_version"],
                              exe_sha256=reference["exe_sha256"], install_mode="vcdiff", files=rows))
    write_json(helper / "config.json", dict(
        exe=EXE, exe_sha256=reference["exe_sha256"], steam_app_id=1058130,
        decoder_sha256=XDELTA_SHA, manifest_sha256=sha(manifest),
        originals=[{"path": row["path"], "sha256": row["source_sha256"]} for row in rows
                   if row.get("source_sha256")], legacy=[],
    ), "utf-8-sig")
    write_guide(stage, config)
    (stage / "SHA256SUMS.txt").write_text(
        "".join(f"{sha(path)}  {path.relative_to(stage).as_posix()}\n"
                for path in sorted(stage.rglob("*")) if path.is_file()), encoding="utf-8",
    )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("trial", "adapter", "originals", "decoder", "license", "config", "out"):
        parser.add_argument(f"--{arg}", type=Path, required=True)
    args = parser.parse_args()
    stage = args.out.resolve()
    if stage.exists() or stage.is_relative_to((PROJECT / "Game").resolve()):
        raise ValueError("Build into a new location outside the game")
    with TemporaryDirectory(dir=stage.parent, prefix="qw-stage-") as work:
        candidate = Path(work) / "candidate"
        candidate.mkdir()
        rows = build(candidate, args.trial.resolve(), args.adapter.resolve(), args.originals.resolve(),
                     args.decoder.resolve(), args.license.resolve(), read_json(args.config))
        candidate.rename(stage)
    print(json.dumps(dict(status="staged", files=len(rows), deltas=sum(row["kind"] == "delta" for row in rows))))


if __name__ == "__main__":
    main()
