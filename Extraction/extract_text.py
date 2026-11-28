import argparse
import csv
import hashlib
import json
import struct
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from inspect_scripts import ASSETS, GAME, ROOT, script_strings

sys.path.insert(0, str(ROOT.parents[1] / "Tools/localization"))
from workflow_resource_occurrences import column, export_occurrences, sha, text_sha

EXTRACTION = ROOT / "Extraction"
SOURCE = ROOT / f"{ROOT.name}_text.csv"
SCENARIO = ASSETS / "QWScenData.dat"
EXECUTABLE = GAME / "Queen's Wish.exe"
SCENARIO_SHA = "de784c096af11611b18d30e20bf2869627daf3dafdd896e16c5e6ad8f24a68e7"
DISPLAY_FIELDS = {
    "NUMBER", "question", "it_name", "tr_name", "ob_name", "cr_name", "ab_name",
    "fl_name", *(f"text{i}" for i in range(1, 9)),
}
DISPLAY_CALLS = {
    "give_char_text_bubble", "set_name", "run_text_on_char", "begin_shop_mode",
    "print_named_str", "print_str", "print_str_color", "dlog_set_text", "run_text_on_obj",
}
INTERNAL_FIELDS = {"assign:cr_default_script", "assign:ob_default_script"}


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def player_script_rows():
    for row in script_strings():
        context = row["context"]
        if context in INTERNAL_FIELDS or row["source"].strip() in {"", "__", "."}:
            continue
        kind, _, field = context.partition(":")
        if not ((kind == "assign" and field in DISPLAY_FIELDS)
                or (kind == "call" and field in DISPLAY_CALLS)):
            raise ValueError(f"Unclassified script string: {row}")
        if field == "NUMBER" and not Path(row["file"]).stem.startswith("text"):
            raise ValueError(f"Numeric text outside a text library: {row}")
        yield row


def scenario_rows():
    raw = SCENARIO.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SCENARIO_SHA:
        raise ValueError("Unsupported scenario file")
    file = SCENARIO.relative_to(GAME).as_posix()

    def slot(offset, capacity):
        data, end, _ = raw[offset:offset + capacity].partition(b"\0")
        if not end or any(byte < 32 for byte in data):
            raise ValueError(f"Invalid scenario string at {offset:#x}")
        return data.decode("cp1252")

    def field(offset, capacity, context, scene, layer=None):
        source = slot(offset, capacity)
        if source.strip():
            yield dict(source=source, context=context, scene=scene, layer=layer,
                       offset=offset, encoding="cp1252", length=len(source.encode("cp1252")),
                       capacity=capacity, file=file, kind="scenario")

    for index in range(100):
        base = 0x40 + index * 0x5290
        scene = slot(base + 0x26, 20)
        if scene == "NullZoneSc":
            continue
        yield from field(base + 0x8, 30, "outdoor_name", scene)
        for sign in range(8):
            yield from field(base + 0x32B8 + sign * 0x100, 0x100, "outdoor_sign", scene)

    for index in range(130):
        base = 0x204080 + index * 0x1C284
        scene = slot(base + 0x1C, 20)
        if scene == "NullZoneSc":
            continue
        yield from field(base + 2, 26, "town_name", scene)
        for layer, start in enumerate((0x30, 0x8D6C)):
            for offset, count, capacity, context in (
                (0x6528, 15, 0x100, "town_sign"),
                (0x7478, 10, 0x200, "town_long_sign"),
                (0x88F8, 16, 40, "town_map_label"),
            ):
                for index in range(count):
                    yield from field(base + start + offset + index * capacity, capacity,
                                     context, scene, layer)


def native_rows():
    raw = EXECUTABLE.read_bytes()
    spec = json.loads((EXTRACTION / "native_display.json").read_text(encoding="utf-8"))
    analysis = spec["analysis"]
    if hashlib.sha256(raw).hexdigest() != analysis["sha256"]:
        raise ValueError("Executable differs from the analyzed Steam build")
    pe, = struct.unpack_from("<I", raw, 0x3C)
    section_count, = struct.unpack_from("<H", raw, pe + 6)
    optional_size, = struct.unpack_from("<H", raw, pe + 20)
    image_base, = struct.unpack_from("<Q", raw, pe + 24 + 24)
    if image_base != int(analysis["image_base"], 16):
        raise ValueError("Unexpected executable image base")
    sections = [
        struct.unpack_from("<III", raw, pe + 24 + optional_size + index * 40 + 12)
        for index in range(section_count)
    ]
    file = EXECUTABLE.relative_to(GAME).as_posix()
    for record in spec["records"]:
        rva = int(record["address"], 16) - image_base
        virtual, _, pointer = next((section for section in sections
                                    if section[0] <= rva < section[0] + section[1]))
        offset = pointer + rva - virtual
        source = record["source"]
        for encoding in ("cp1252", "utf-16-le", "mac_roman"):
            try:
                original = source.encode(encoding)
            except UnicodeEncodeError:
                continue
            terminated = original + "\0".encode(encoding)
            if raw[offset:offset + len(terminated)] == terminated:
                yield dict(record, file=file, rva=hex(rva), offset=offset,
                           length=len(original), encoding=encoding, capacity=len(terminated),
                           kind="native", evidence_id=analysis["evidence_id"])
                break
        else:
            raise ValueError(f"Native source bytes differ at {record['address']}: {source!r}")


def main():
    mapping = SOURCE.with_suffix(".mapping.json")
    rows = [*player_script_rows(), *scenario_rows(), *native_rows()]
    files = {row["file"]: (GAME / row["file"]).read_bytes() for row in rows}
    for row in rows:
        offset = row["offset"]
        row["resource"] = f"{row['file']}#offset={offset:#x}"
        if files[row["file"]][offset:offset + row["length"]] != row["source"].encode(row["encoding"]):
            raise ValueError(f"Original bytes differ at {row['resource']}")
    export_occurrences(rows, SOURCE, mapping)
    indexed = json.loads(mapping.read_text(encoding="utf-8"))
    context = {}
    for identity, row in zip(indexed["records"], rows, strict=True):
        identity.update({key: value for key, value in row.items()
                         if key not in {"source", "resource", "statement"}})
        context[str(identity["ordinal"])] = dict(
            group=row["kind"], resource=row["resource"], text_type=row["context"],
            scene=row.get("scene", Path(row["file"]).stem),
            note=row.get("statement", ""),
        )
    write_json(mapping, indexed)
    texts = column(SOURCE)
    if texts != [row["source"] for row in rows] or indexed["source_sha256"] != sha(SOURCE):
        raise ValueError("CSV round trip failed")
    if any(identity["source_sha256"] != text_sha(source)
           for identity, source in zip(indexed["records"], texts, strict=True)):
        raise ValueError("Occurrence hash mismatch")
    write_json(EXTRACTION / "source_context.json", context)
    write_json(EXTRACTION / "source_manifest.json", {
        file: dict(sha256=hashlib.sha256(raw).hexdigest(), size=len(raw))
        for file, raw in sorted(files.items())
    })
    report = dict(records=len(rows), by_kind=dict(Counter(row["kind"] for row in rows)),
                  files=len(files), source_sha256=sha(SOURCE), mapping_sha256=sha(mapping))
    write_json(EXTRACTION / "report.json", report)
    print(json.dumps(report))


def restore_source(game, output):
    """Regenerate the English source CSV from the published occurrence map."""
    if output.exists():
        raise FileExistsError(output)
    indexed = json.loads(SOURCE.with_suffix(".mapping.json").read_text(encoding="utf-8-sig"))
    manifest = json.loads((EXTRACTION / "source_manifest.json").read_text(encoding="utf-8"))
    files = {}
    for name, expected in manifest.items():
        path = (game / name).resolve()
        if not path.is_relative_to(game) or sha(path) != expected["sha256"]:
            raise ValueError(f"Original game file differs: {name}")
        files[name] = path.read_bytes()
    with TemporaryDirectory(dir=output.parent) as work:
        candidate = Path(work) / output.name
        with candidate.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            for row in indexed["records"]:
                offset = row["offset"]
                original = files[row["file"]][offset:offset + row["length"]]
                text = original.decode(row["encoding"])
                if text_sha(text) != row["source_sha256"]:
                    raise ValueError(f"Original text differs: {row['resource']}")
                writer.writerow([text])
        if sha(candidate) != indexed["source_sha256"]:
            raise ValueError("Restored source CSV differs from the known extraction")
        candidate.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--restore-source", type=Path)
    parser.add_argument("--originals", type=Path, default=GAME)
    args = parser.parse_args()
    if args.restore_source:
        restore_source(args.originals.resolve(), args.restore_source.resolve())
    else:
        main()
