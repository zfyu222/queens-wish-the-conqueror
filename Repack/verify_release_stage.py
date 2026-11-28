"""Replay the Windows installer in an isolated copy of the supported game files."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from install_local import EXE, checked_path, current_hash
from stage_text import PROJECT, read_json, sha


def replay(stage, originals, old_adapter):
    manifest = read_json(stage / "PATCH_MANIFEST.json")
    rows = manifest["files"]
    sums = {}
    for line in (stage / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        if name in sums or sha(checked_path(stage, name)) != digest:
            raise ValueError(f"Release checksum mismatch: {name}")
        sums[name] = digest
    actual_names = {item.relative_to(stage).as_posix() for item in stage.rglob("*") if item.is_file()}
    if actual_names != sums.keys() | {"SHA256SUMS.txt"}:
        raise ValueError("Unlisted candidate files")
    executable = PROJECT / "Game" / EXE
    if sha(executable) != manifest["exe_sha256"]:
        raise ValueError("Original executable mismatch")
    with TemporaryDirectory(prefix="qw-release-replay-", dir=PROJECT / "Repack/output") as temp:
        sandbox = Path(temp) / "隔离测试"
        shutil.copytree(stage, sandbox)
        shutil.copyfile(executable, sandbox / EXE)
        (sandbox / "untouched.txt").write_bytes(b"save-and-settings-sentinel")
        for row in rows:
            name = row["path"]
            original = row.get("source_sha256")
            if original:
                source = checked_path(originals, name)
                if sha(source) != original:
                    raise ValueError(f"Original is unavailable: {name}")
                target = checked_path(sandbox, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)

        def run(action, expect_success=True):
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                 str(sandbox / "汉化工具/patch.ps1"), "-Action", action, "-NoLaunch"],
                cwd=sandbox, capture_output=True, timeout=240,
            )
            if (result.returncode == 0) != expect_success:
                raise RuntimeError(f"{action} returned {result.returncode}: "
                                   + (result.stdout + result.stderr).decode(errors="replace"))

        def check(installed, adapter_hash=None):
            for row in rows:
                expected = row["sha256"] if installed else row.get("source_sha256")
                if installed and adapter_hash and row["path"] == "SDL2.dll":
                    expected = adapter_hash
                if current_hash(checked_path(sandbox, row["path"])) != expected:
                    raise ValueError(f"Unexpected file after installer run: {row['path']}")
            if (sha(sandbox / EXE) != manifest["exe_sha256"] or
                    (sandbox / "untouched.txt").read_bytes() != b"save-and-settings-sentinel"):
                raise ValueError("Unexpected game file modification")

        delta = next(row for row in rows if row["kind"] == "delta")
        delta_path = checked_path(sandbox, delta["archive_path"])
        with delta_path.open("ab") as buffer:
            buffer.write(b"damaged")
        run("install", expect_success=False)
        check(False)
        shutil.copyfile(stage / delta["archive_path"], delta_path)

        # Replay an earlier local adapter with the same resource deltas, then
        # upgrade it through the same player installer.
        sdl = next(row for row in rows if row["path"] == "SDL2.dll")
        current_manifest = sandbox / "PATCH_MANIFEST.json"
        config_path = sandbox / "汉化工具/config.json"
        old_sha = sha(old_adapter)
        if old_sha == sdl["sha256"]:
            raise ValueError("Upgrade replay needs a previous adapter")
        config = read_json(config_path)
        install_path = checked_path(sandbox, sdl["archive_path"])
        shutil.copyfile(old_adapter, install_path)
        sdl.update(sha256=old_sha, archive_sha256=old_sha, size=install_path.stat().st_size)
        current_manifest.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        config["manifest_sha256"] = sha(current_manifest)
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8-sig")
        run("install")
        check(True, old_sha)
        for name in ("PATCH_MANIFEST.json", "汉化工具/config.json", sdl["archive_path"]):
            shutil.copyfile(stage / name, sandbox / name)
        manifest = read_json(current_manifest)
        rows = manifest["files"]
        run("install")
        check(True)
        run("install")
        check(True)
        run("uninstall")
        check(False)
        run("uninstall")
        check(False)
        run("install")
        check(True)
        state_dir = sandbox / ".zfy-localization"
        if list(state_dir.glob("delta-*")):
            raise ValueError("Temporary reconstruction files were left behind")
    return {
        "status": "installer_replay_passed",
        "target_files": len(rows),
        "checksummed_archive_members": len(sums),
        "cases": ["damaged_payload_rejected", "clean_install", "tested_adapter_upgrade",
                  "repeat_install", "uninstall", "repeat_uninstall", "reinstall"],
        "manifest_sha256": sha(stage / "PATCH_MANIFEST.json"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("stage", "originals", "old-adapter"):
        parser.add_argument(f"--{arg}", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(replay(args.stage.resolve(), args.originals.resolve(), args.old_adapter.resolve())))
