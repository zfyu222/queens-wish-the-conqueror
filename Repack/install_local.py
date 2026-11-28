"""Install a verified local trial and preserve the original resources."""

import argparse
import datetime
import json
import os
import shutil
import subprocess
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile

from stage_text import PROJECT, read_json, sha

EXE = "Queen's Wish.exe"


def checked_path(root, name):
    relative = PurePosixPath(name)
    candidate = root.joinpath(*relative.parts)
    if (not relative.parts or relative.is_absolute() or ".." in relative.parts
            or "\\" in name or ":" in name or candidate.resolve() != candidate
            or not candidate.is_relative_to(root)):
        raise ValueError(f"Unexpected local install path: {name}")
    return candidate


def current_hash(path):
    return sha(path) if path.exists() else None


def copy_checked(source, target, digest):
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, prefix=".qw-install-", delete=False) as handle:
        partial = Path(handle.name)
    try:
        shutil.copy2(source, partial)
        if sha(partial) != digest:
            raise ValueError(f"Copy hash mismatch: {target}")
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


def verify_stopped(game):
    environment = {**os.environ, "QW_LOCAL_TEST_EXE": str(game / EXE)}
    query = (
        "@(Get-Process -Name 'Queen''s Wish' -ErrorAction SilentlyContinue | "
        "Where-Object { -not $_.Path -or $_.Path -eq $env:QW_LOCAL_TEST_EXE }).Count"
    )
    result = subprocess.check_output(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query],
                                     text=True, env=environment)
    if result.strip() != "0":
        raise RuntimeError("Close the game before updating its files")


def installation_plan(trial, game):
    manifest = read_json(trial / "TEST_MANIFEST.json")
    if (manifest["status"] != "assembled_for_user_testing" or manifest["images"] < 1
            or manifest["adapter"]["status"] != "build_verified"
            or sha(game / EXE) != manifest["exe_sha256"]):
        raise ValueError("Expected an assembled trial for the installed Steam version")
    files = manifest["files"]
    names = [row["path"].casefold() for row in files]
    if len(names) != len(set(names)) or EXE.casefold() in names or "sdl2_original.dll" in names:
        raise ValueError("Unexpected or repeated payload path")
    source_sdl = manifest["adapter"]["original_sdl_sha256"]
    original_sdl = checked_path(game, "SDL2_original.dll")
    adapter = next(item for item in files if item["path"] == "SDL2.dll")
    if (source_sdl != adapter["original_sha256"]
            or manifest["adapter"]["adapter_sha256"] != adapter["payload_sha256"]):
        raise ValueError("Adapter manifest does not match the installation")
    for row in files:
        name = row["path"]
        original, replacement = row["original_sha256"], row["payload_sha256"]
        target = checked_path(game, name)
        if (current_hash(target) not in {original, replacement}
                or sha(checked_path(trial, name)) != replacement):
            raise ValueError(f"Original or replacement hash mismatch: {name}")
    if current_hash(original_sdl) not in {None, source_sdl}:
        raise ValueError("The renamed SDL library already exists with different bytes")
    if not original_sdl.exists() and sha(game / "SDL2.dll") != source_sdl:
        raise ValueError("Original SDL library unavailable for this installation")
    return files, source_sdl


def apply_files(game, trial, backup, files, sdl_digest):
    changes = [row for row in files if sha(checked_path(trial, row["path"])) !=
               current_hash(checked_path(game, row["path"]))]
    changes.sort(key=lambda row: row["path"] == "SDL2.dll")
    original_sdl = checked_path(game, "SDL2_original.dll")
    add_sdl = not original_sdl.exists()
    if not changes and not add_sdl:
        return dict(status="already_installed", files=len(files))
    backup.mkdir(parents=True, exist_ok=False)

    for row in changes:
        if row["original_sha256"]:
            copy_checked(checked_path(game, row["path"]), checked_path(backup, row["path"]),
                         row["original_sha256"])
    written = []
    sdl_added = False
    try:
        if add_sdl:
            copy_checked(game / "SDL2.dll", original_sdl, sdl_digest)
            sdl_added = True
        for row in changes:
            name = row["path"]
            target = checked_path(game, name)
            if current_hash(target) != row["original_sha256"]:
                raise ValueError(f"Game file changed during installation: {name}")
            copy_checked(checked_path(trial, name), target, row["payload_sha256"])
            written.append(row)
        for row in files:
            if sha(checked_path(game, row["path"])) != row["payload_sha256"]:
                raise ValueError(f"Installed loadout differs: {row['path']}")
        if sha(original_sdl) != sdl_digest:
            raise ValueError("Forwarded original SDL library differs")
    except Exception:
        for row in reversed(written):
            name = row["path"]
            target = checked_path(game, name)
            if current_hash(target) != row["payload_sha256"]:
                raise RuntimeError(f"Concurrent file change prevented rollback: {name}. Backup: {backup}")
            if row["original_sha256"]:
                copy_checked(checked_path(backup, name), target, row["original_sha256"])
            else:
                target.unlink()
        if sdl_added and current_hash(original_sdl) == sdl_digest:
            original_sdl.unlink()
        raise

    report = dict(status="installed", game_root=str(game), sdl_original_sha256=sdl_digest,
                  files=files, changed=len(changes), backup=str(backup))
    (backup / "INSTALLATION.json").write_text(json.dumps(report, indent=2) + "\n",
                                              encoding="utf-8")
    return report


def install(trial, preflight, adapter_update=None, previous_adapter=None):
    game = (PROJECT / "Game").resolve(strict=True)
    trial = trial.resolve(strict=True)
    if trial.is_relative_to(game):
        raise ValueError("Trial files must be kept outside the installed game")
    verify_stopped(game)
    if adapter_update is None:
        if previous_adapter is not None:
            raise ValueError("A previous adapter requires an adapter update")
        files, sdl_digest = installation_plan(trial, game)
    else:
        adapter_update = adapter_update.resolve(strict=True)
        if adapter_update.is_relative_to(game):
            raise ValueError("Adapter build must be kept outside the installed game")
        reference = read_json(trial / "TEST_MANIFEST.json")
        build = read_json(adapter_update / "adapter_build.json")
        sdl_digest = reference["adapter"]["original_sdl_sha256"]
        if (reference["status"] != "assembled_for_user_testing"
                or sha(checked_path(game, EXE)) != reference["exe_sha256"]
                or sha(checked_path(game, "SDL2_original.dll")) != sdl_digest
                or build["status"] != "build_verified"
                or build["export_count"] != reference["adapter"]["export_count"]
                or build["original_sdl_sha256"] != sdl_digest):
            raise ValueError("Adapter update does not match the installed game and reference")
        original = reference["adapter"]["adapter_sha256"]
        if previous_adapter is not None:
            previous = read_json(previous_adapter / "adapter_build.json")
            original = previous["adapter_sha256"]
            if (previous["status"] != "build_verified"
                    or previous["original_sdl_sha256"] != sdl_digest
                    or previous["export_count"] != build["export_count"]
                    or sha(previous_adapter / "SDL2.dll") != original):
                raise ValueError("Previous adapter does not match the verified build")
        replacement = build["adapter_sha256"]
        if (current_hash(checked_path(game, "SDL2.dll")) not in {original, replacement}
                or sha(checked_path(adapter_update, "SDL2.dll")) != replacement):
            raise ValueError("Installed or replacement adapter hash mismatch")
        files = [dict(path="SDL2.dll", original_sha256=original, payload_sha256=replacement)]
        trial = adapter_update
    if preflight:
        return dict(status="preflight_passed", files=len(files))
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = PROJECT / "Repack/output/backups" / stamp
    return apply_files(game, trial, backup, files, sdl_digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial", required=True, type=Path)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--adapter-update", type=Path)
    parser.add_argument("--previous-adapter", type=Path)
    args = parser.parse_args()
    result = install(args.trial, args.preflight, args.adapter_update, args.previous_adapter)
    print(json.dumps({**result, "files": len(result["files"])} if isinstance(result["files"], list) else result))
