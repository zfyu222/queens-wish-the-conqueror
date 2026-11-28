"""Build the complete locally testable patch from approved text and images."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from build_adapter import build_adapter
from stage_images import stage as stage_images
from stage_text import PROJECT, read_json, sha, stage as stage_text

EXE = "Queen's Wish.exe"


def assemble(verified_images, output):
    game = (PROJECT / "Game").resolve()
    output = output.resolve()
    if output.exists() or output.is_relative_to(game):
        raise ValueError("Expected a new trial directory outside the installed game")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".qw-trial-", dir=output.parent) as temporary:
        work = Path(temporary)
        payload = work / "payload"
        text_counts = stage_text(payload)
        if not {"script", "scenario", "native"}.issubset(text_counts):
            raise ValueError("Expected translated script, scenario and native text")
        image_count = stage_images(verified_images, work / "images")
        texture_report = read_json(work / "images/IMAGE_PAYLOAD.json")
        adapter_report = build_adapter(work / "adapter")
        originals = {name: row["sha256"] for name, row in
                     read_json(PROJECT / "Extraction/source_manifest.json").items()}
        for image in texture_report["files"]:
            name = image["path"]
            target = payload / name
            if name in originals or target.exists() or sha(work / "images" / name) != image["sha256"]:
                raise ValueError(f"Overlapping or changed texture payload: {name}")
            originals[name] = image["original_sha256"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(work / "images" / name, target)
        originals["SDL2.dll"] = adapter_report["original_sdl_sha256"]
        shutil.copyfile(work / "adapter/SDL2.dll", payload / "SDL2.dll")
        files = []
        for path in sorted(payload.rglob("*")):
            if path.is_file():
                relative = path.relative_to(payload).as_posix()
                files.append(dict(path=relative, original_sha256=originals.get(relative),
                                  payload_sha256=sha(path)))
        report = dict(status="assembled_for_user_testing", exe_sha256=originals[EXE],
                      text=text_counts, images=image_count, adapter=adapter_report, files=files)
        (payload / "TEST_MANIFEST.json").write_text(json.dumps(report, indent=2) + "\n",
                                                   encoding="utf-8")
        shutil.copytree(work / "images/previews", payload / "previews")
        payload.rename(output)
    return dict(text=text_counts, images=image_count, files=len(files))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verified-images", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(assemble(args.verified_images, args.out)))
