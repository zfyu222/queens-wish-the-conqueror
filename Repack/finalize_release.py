"""Verify the approved effective install and archive the staged release."""

import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from stage_text import PROJECT, read_json, sha

sys.path.insert(0, str(PROJECT.parents[1] / "Tools/localization"))
from translation_workflow import Workflow


def finalize(stage, optional, destination):
    config = read_json(PROJECT / "Dispatch/release_config.json")
    manifest = read_json(stage / "PATCH_MANIFEST.json")
    installer = read_json(stage / "汉化工具/config.json")
    if (config["version"] != manifest["version"] or config["game_version"] != manifest["game_version"]
            or installer["manifest_sha256"] != sha(stage / "PATCH_MANIFEST.json")):
        raise ValueError("Release configuration and staged installer do not match")
    sums = {}
    for line in (stage / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        path = Path(name)
        if name in sums or path.is_absolute() or ".." in path.parts or sha(stage / path) != digest:
            raise ValueError(f"Incorrect payload checksum: {name}")
        sums[name] = digest
    names = set(sums) | {"SHA256SUMS.txt"}
    if names != {file.relative_to(stage).as_posix() for file in stage.rglob("*") if file.is_file()}:
        raise ValueError("Release staging contains unlisted files")
    effective_payload = {(row["path"], row["sha256"]) for row in manifest["files"]}
    for path in (PROJECT, PROJECT / "TranslateFiles/image-text"):
        gate = Workflow(path).release_check()
        verified = {(row["game_path"], row["sha256"]) for row in gate["payload_files"]}
        if (gate["game_version"] != config["game_version"] or gate["platform"] != config["platform"]
                or verified != effective_payload or len(verified) != len(manifest["files"])):
            raise ValueError(f"Approved payload does not match release staging: {path.name}")
    with ZipFile(optional) as archive:
        if archive.testzip() or [name for name in archive.namelist() if name.endswith(".cmd")] != ["体验设置.cmd"]:
            raise ValueError("Independent enhancement archive failed verification")
    if destination.exists():
        raise FileExistsError(destination)
    with TemporaryDirectory(dir=destination.parent, prefix="qw-archive-") as temp:
        candidate = Path(temp) / destination.name
        with ZipFile(candidate, "x", compression=ZIP_DEFLATED, compresslevel=9) as archive:
            for name in sorted(names):
                archive.write(stage / name, name)
        with ZipFile(candidate) as archive:
            if archive.testzip() or set(archive.namelist()) != names:
                raise ValueError("Main archive did not match staging")
            for name in names:
                if archive.read(name) != (stage / name).read_bytes():
                    raise ValueError(f"Main archive member did not match staging: {name}")
        candidate.rename(destination)
    return len(names), sha(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("stage", "optional", "out"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    args = parser.parse_args()
    print(finalize(args.stage.resolve(), args.optional.resolve(), args.out.resolve()))
