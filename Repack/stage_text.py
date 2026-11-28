"""Stage reviewed translations for the Queen's Wish display adapter."""

import argparse
import json
import re
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT.parents[1] / "Tools/localization"))
from workflow_resource_occurrences import ResourceResolver, sha

MARKER = re.compile(rb"~[0-9A-Z]{3}~")
DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
FORMAT = re.compile(r"%(?:%|[-+#0-9.*hlL]*[diuoxXfFeEgGaAcsp])")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def resource_marker(ordinal):
    if not 0 < ordinal < 36**3:
        raise ValueError(f"Resource marker ordinal out of range: {ordinal}")
    return ("~" + DIGITS[ordinal // 1296] + DIGITS[ordinal // 36 % 36]
            + DIGITS[ordinal % 36] + "~").encode("ascii")


def resource_span(row, original, source, translation):
    offset, length = row["offset"], row["length"]
    replacement = resource_marker(row["ordinal"])
    if row["kind"] == "scenario":
        if len(replacement) >= row["capacity"] or original[offset + length] != 0:
            raise ValueError(f"Invalid scenario slot: {row['resource']}")
        length = max(length, len(replacement)) + 1
        replacement = replacement.ljust(length, b"\0")
    elif Path(row["file"]).name in {"textdocs.txt", "textdocs2.txt"}:
        prefix = "$" if source.startswith("$") else "  " if source.startswith("  ") else ""
        replacement = prefix.encode("ascii") + replacement
        if not translation.startswith(prefix):
            raise ValueError(f"Help heading control changed: {row['resource']}")
        translation = translation.removeprefix(prefix)
    return length, replacement, translation


def pack_resources(output, originals, records):
    grouped = defaultdict(list)
    registry = []
    counts = Counter()
    for row, source, translation in records:
        if source == translation:
            counts["preserved"] += 1
            continue
        if not translation or "\0" in translation or MARKER.search(translation.encode("utf-8")):
            raise ValueError(f"Invalid translated text: {row['resource']}")
        if row["kind"] == "native":
            if row["encoding"] != "cp1252" or FORMAT.findall(source) != FORMAT.findall(translation):
                raise ValueError(f"Native encoding or format mismatch: {row['resource']}")
            registry.append((int(row["rva"], 16), source.encode("cp1252"), translation))
        else:
            grouped[row["file"]].append((row, source, translation))
        counts[row["kind"]] += 1

    for name, replacements in grouped.items():
        original = originals[name]
        if MARKER.search(original):
            raise ValueError(f"Marker collides with original game bytes: {name}")
        result = bytearray()
        end = 0
        for row, source, translation in sorted(replacements, key=lambda item: item[0]["offset"]):
            offset = row["offset"]
            if offset < end:
                raise ValueError(f"Overlapping resource spans: {row['resource']}")
            size, replacement, display = resource_span(row, original, source, translation)
            result.extend(original[end:offset] + replacement)
            end = offset + size
            registry.append((0, resource_marker(row["ordinal"]), display))
        result.extend(original[end:])
        if replacements[0][0]["kind"] == "scenario" and len(result) != len(original):
            raise ValueError("Scenario file size changed")
        destination = output / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(result)

    registry_path = output / "QueenWishChinese" / "resources.bin"
    registry_path.parent.mkdir(parents=True)
    with registry_path.open("wb") as stream:
        stream.write(b"QWLOC01\0" + struct.pack("<I", len(registry)))
        for rva, original, translation in registry:
            encoded = translation.encode("utf-8")
            if not 0 < len(encoded) <= 16384 or not 0 < len(original) <= 16384:
                raise ValueError("Registry entry exceeds adapter capacity")
            stream.write(struct.pack("<III", rva, len(original), len(encoded)))
            stream.write(original + encoded)
    return dict(counts)


def stage(output):
    source_file = PROJECT / f"{PROJECT.name}_text.csv"
    translated_file = PROJECT / f"{PROJECT.name}_text_translated.csv"
    mapping_path = source_file.with_suffix(".mapping.json")
    validation = read_json(PROJECT / "TranslateFiles/reports/final_validation.json")
    if (validation.get("status") != "passed" or validation.get("semantic_review") != "full"
            or validation.get("source_sha256") != sha(source_file)
            or validation.get("translation_sha256") != sha(translated_file)):
        raise ValueError("Expected the current program-exported translation with full review")
    extraction = read_json(PROJECT / "Extraction/report.json")
    if extraction["mapping_sha256"] != sha(mapping_path):
        raise ValueError("Extraction mapping has changed")
    mapping = read_json(mapping_path)["records"]
    resolver = ResourceResolver(source_file, translated_file, mapping_path=mapping_path)
    if len(mapping) != validation["records"]:
        raise ValueError("Translation record count differs from the resource mapping")
    game = (PROJECT / "Game").resolve()
    output = output.resolve()
    if output.exists() or output.is_relative_to(game):
        raise ValueError("Expected a new staging folder outside the installed game")

    originals = {}
    for name, identity in read_json(PROJECT / "Extraction/source_manifest.json").items():
        path = (game / name).resolve()
        if (not path.is_relative_to(game) or path.stat().st_size != identity["size"]
                or sha(path) != identity["sha256"]):
            raise ValueError(f"Original game resource differs: {name}")
        originals[name] = path.read_bytes()
    records = []
    for row in mapping:
        offset = row["offset"]
        raw = originals[row["file"]][offset:offset + row["length"]]
        source = raw.decode(row["encoding"])
        records.append((row, source, resolver.resolve(row["resource"], source)))
    resolver.finish()

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".qw-text-", dir=output.parent) as temporary:
        payload = Path(temporary) / "text"
        payload.mkdir()
        counts = pack_resources(payload, originals, records)
        payload.rename(output)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    print(json.dumps(stage(parser.parse_args().out)))
