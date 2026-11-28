"""Bind reviewed translations to texture regions before measuring the Chinese layout."""

import argparse
import sys
from collections import defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT.parents[1] / "Tools/image_text"))
from core import digest, read_json, validate_box, write_json
from translation_bridge import validate


def prepare(output):
    stem = f"{PROJECT.name}_images_text"
    work = PROJECT / "ImageText/work"
    source = PROJECT / f"{stem}.csv"
    translated = PROJECT / f"{stem}_translated.csv"
    validation = PROJECT / "TranslateFiles/image-text/TranslateFiles/reports/final_validation.json"
    original, target, report = validate(source, translated, validation)
    mapping_path = source.with_suffix(".mapping.json")
    mapping = read_json(mapping_path)
    if mapping["csv_sha256"] != report["source_sha256"] or mapping["records"] != len(original):
        raise ValueError("Image mapping does not match the reviewed source")
    images = {row["image_id"]: row for row in read_json(work / "manifest.json")["images"]}
    entries, preserved = [], []
    coverage = defaultdict(int)
    for region in mapping["regions"]:
        row = region["csv_row"]
        image = images[region["image_id"]]
        if (type(row) is not int or not 1 <= row <= len(original)
                or image["sources"] != region["sources"]
                or region["confirmation"]["status"] not in ("agent_visual_confirmed", "human_confirmed")):
            raise ValueError("Unconfirmed image region or changed source provenance")
        validate_box(region["box"], image["width"], image["height"])
        coverage[row] += 1
        destination = preserved if original[row - 1] == target[row - 1] else entries
        destination.append({**region, "text": target[row - 1]})
    if len(coverage) != len(original):
        raise ValueError("Missing source region for a reviewed image row")
    output = output.resolve()
    if output.exists() or output.is_relative_to(work.resolve()) or output.is_relative_to((PROJECT / "Game").resolve()):
        raise ValueError("Expected a new output directory outside the game and extracted evidence")
    output.mkdir(parents=True)
    write_json(output / "IMAGE_PATCH_MANIFEST.json", dict(
        schema=1, status="ready_for_cleanup", installed=False, look="matched", mode="texture",
        source_sha256=report["source_sha256"], translation_sha256=report["translation_sha256"],
        mapping_sha256=digest(mapping_path.read_bytes()), entries=entries, preserved_regions=preserved,
        note="Input for staged cleanup. Chinese layout is measured on the visually reviewed clean images."))
    return len(entries), len(preserved)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    changes, unchanged = prepare(args.out)
    print(f"{changes} translated regions; {unchanged} regions preserve original pixels")
