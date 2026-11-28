"""Apply the reviewed complete-map edits to registered crops used by the game."""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from stage_text import PROJECT, read_json, sha


def derive_map_crops(game, payload, approved_master):
    registration = read_json(PROJECT / "Extraction/map_variants.json")
    master_path = game / registration["master"]
    if sha(master_path) != registration["master_sha256"]:
        raise ValueError("The complete reference map has changed")
    with Image.open(master_path) as graphic:
        original = np.asarray(graphic.convert("RGB"))
    with Image.open(approved_master) as graphic:
        revised = np.asarray(graphic.convert("RGB"))
    if original.shape != revised.shape:
        raise ValueError("Complete map size changed")
    edited = np.any(original != revised, axis=2).astype(np.uint8)
    if float(edited.mean()) > 0.15 or not edited.any():
        raise ValueError("Expected localized text edits over the original complete map")
    # Extend the approved edits by one master pixel to hide residual antialiasing
    # across JPEG resampling and fractional crop boundaries.
    mask = cv2.dilate(edited, np.ones((3, 3), np.uint8)).astype(np.float32)
    files = []
    for row in registration["variants"]:
        name = row["path"]
        source, destination = game / name, payload / name
        if source.resolve() != source or sha(source) != row["sha256"] or destination.exists():
            raise ValueError(f"Unexpected registered map source: {name}")
        transform = np.asarray(row["transform"], dtype=np.float64)
        size = tuple(row["size"])
        alpha = cv2.warpAffine(mask, transform, size, flags=cv2.INTER_LINEAR)
        if not np.any(alpha > 0.05):
            continue
        image = cv2.warpAffine(revised, transform, size, flags=cv2.INTER_CUBIC)
        with Image.open(source) as graphic:
            if graphic.size != size:
                raise ValueError(f"Registered crop dimensions changed: {name}")
            baseline = np.asarray(graphic.convert("RGB"))
        alpha = alpha[:, :, None]
        merged = np.round(baseline * (1 - alpha) + image * alpha).astype(np.uint8)
        destination.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(merged).save(destination, "JPEG", quality=97, subsampling=0)
        files.append(dict(path=name, sha256=sha(destination), original_sha256=row["sha256"]))
    if not files:
        raise ValueError("The approved map edits are absent from all registered crops")
    return files


def preview_crops(payload, files, destination):
    rows = sorted(files, key=lambda row: row["path"])
    columns, per_page = 6, 30
    width, height = 240, 164
    destination.mkdir(parents=True, exist_ok=True)
    for page, start in enumerate(range(0, len(rows), per_page), 1):
        batch = rows[start:start + per_page]
        canvas = Image.new("RGB", (width * columns, height * ((len(batch) + columns - 1) // columns)),
                           "#dddddd")
        labels = ImageDraw.Draw(canvas)
        for index, row in enumerate(batch):
            with Image.open(payload / row["path"]) as image:
                resized = ImageOps.contain(image, (width - 8, height - 22))
            x, y = index % columns * width, index // columns * height
            canvas.paste(resized, (x + (width - resized.width) // 2, y))
            labels.text((x + 4, y + height - 18), Path(row["path"]).name, fill="black")
        canvas.save(destination / f"map-crops-{page:02d}.png")
