"""Validate approved images and restore the game's exact texture paths and formats."""

import argparse
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from map_variants import derive_map_crops, preview_crops
from stage_text import PROJECT, read_json, sha

ASSET = re.compile(r"Queen's Wish Files/(Queen's Wish Graphics(?: Core)?)/G(\d+)\.(jpg|png)")


def stage(verified, output):
    verified, output = verified.resolve(), output.resolve()
    game = (PROJECT / "Game").resolve()
    if output.exists() or output.is_relative_to(game) or output.is_relative_to(verified):
        raise ValueError("Expected a new output folder outside the game and reviewed images")
    manifest_file = verified / "IMAGE_PATCH_MANIFEST.json"
    manifest = read_json(manifest_file)
    if (manifest.get("status") != "ready_for_engine_adapter" or manifest.get("mode") != "texture"
            or manifest.get("stage") != "final"
            or manifest.get("visual_review", {}).get("status") != "static_pass"):
        raise ValueError("Expected reviewed and collected final textures")
    if manifest["translation_csv_sha256"] != sha(PROJECT / f"{PROJECT.name}_images_text_translated.csv"):
        raise ValueError("Texture manifest belongs to a different reviewed translation")
    mapping = read_json(PROJECT / f"{PROJECT.name}_images_text.mapping.json")
    if mapping["csv_sha256"] != sha(PROJECT / f"{PROJECT.name}_images_text.csv"):
        raise ValueError("Image mapping belongs to a different confirmed extraction")
    origins = {}
    for region in mapping["regions"]:
        if origins.setdefault(region["image_id"], region["sources"]) != region["sources"]:
            raise ValueError("Conflicting source paths for one image")
    approved = {}
    for entry in manifest["entries"]:
        image_id = entry["image_id"]
        if not entry["sources"] or entry["sources"] != origins.get(image_id):
            raise ValueError(f"Changed approved texture provenance: {image_id}")
        approved[image_id] = entry["sources"]

    plan = {}
    for entry in manifest["files"]:
        source = (verified / entry["path"]).resolve()
        if not source.is_relative_to(verified) or sha(source) != entry["sha256"]:
            raise ValueError(f"Texture outside the approved set or hash mismatch: {source}")
        references = approved.pop(entry["image_id"], None)
        if not references or entry.get("sources", references) != references:
            raise ValueError(f"Missing texture provenance: {entry['image_id']}")
        with Image.open(source) as rendered:
            if rendered.format != "PNG":
                raise ValueError("Expected an RGBA PNG from the image workflow")
            for ref in references:
                name = ref["path"]
                match = ASSET.fullmatch(name)
                if not match:
                    raise ValueError(f"Unsupported texture path: {name}")
                family, number, extension = match.groups()
                is_core = not 1000 <= int(number) <= 9999
                if family.endswith(" Core") != is_core or (extension == "png" and (game / name).with_suffix(".jpg").exists()):
                    raise ValueError(f"Game loader selects another path for {name}")
                original = game / name
                if original.resolve() != original or sha(original) != ref["file_sha256"]:
                    raise ValueError(f"Original texture path or bytes changed: {name}")
                size = (ref["width"], ref["height"])
                with Image.open(original) as image:
                    if image.size != size or rendered.size != size:
                        raise ValueError(f"Texture dimensions changed: {name}")
                if extension == "jpg" and rendered.convert("RGBA").getchannel("A").getextrema() != (255, 255):
                    raise ValueError(f"JPEG texture has introduced transparency: {name}")
                key = name.casefold()
                if key in plan:
                    raise ValueError(f"Multiple approved textures resolve to {name}")
                plan[key] = (source, name, size, ref["file_sha256"], extension)
    if approved or not plan:
        raise ValueError("Each reviewed texture needs a replacement file")

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".qw-images-", dir=output.parent) as temporary:
        payload = Path(temporary) / "textures"
        rows = []
        for source, name, size, original_hash, extension in plan.values():
            target = payload / name
            target.parent.mkdir(parents=True, exist_ok=True)
            expected_format = "PNG" if extension == "png" else "JPEG"
            if expected_format == "PNG":
                shutil.copyfile(source, target)
            else:
                with Image.open(source) as image:
                    image.convert("RGB").save(target, "JPEG", quality=97, subsampling=0)
            with Image.open(target) as image:
                if image.format != expected_format or image.size != size:
                    raise ValueError(f"Unexpected staged image format/size: {name}")
            rows.append(dict(path=name, sha256=sha(target), original_sha256=original_hash))
        registered_map = read_json(PROJECT / "Extraction/map_variants.json")
        master = plan[registered_map["master"].casefold()][0]
        derivative = derive_map_crops(game, payload, master)
        preview_crops(payload, derivative, payload / "previews")
        rows.extend(derivative)
        report = dict(status="staged", manifest_sha256=sha(manifest_file), files=rows,
                      registered_map_crops=len(derivative))
        (payload / "IMAGE_PAYLOAD.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        payload.rename(output)
    return len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verified", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    arguments = parser.parse_args()
    print(json.dumps({"staged_images": stage(arguments.verified, arguments.out)}))
