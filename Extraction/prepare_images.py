import hashlib
import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "Game"
IMAGE_TEXT = ROOT / "ImageText"
OUTPUT = IMAGE_TEXT / "exported"


def main():
    records = {}
    for path in sorted((GAME / "Queen's Wish Files").rglob("*")):
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".bmp"}:
            continue
        relative = path.relative_to(GAME)
        destination = OUTPUT / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        data = path.read_bytes()
        if destination.exists():
            if destination.read_bytes() != data:
                raise ValueError(f"Export differs from installed source: {relative}")
        else:
            shutil.copyfile(path, destination)
        with Image.open(destination) as image:
            records[relative.as_posix()] = dict(
                asset=relative.as_posix(), sha256=hashlib.sha256(data).hexdigest(),
                size=list(image.size), format=image.format,
            )
    (IMAGE_TEXT / "provenance.json").write_text(
        json.dumps(records, indent=2) + "\n", encoding="utf-8",
    )
    large = [name for name, row in records.items() if min(row["size"]) >= 280]
    samples = sorted(large, key=lambda name: int(Path(name).stem[1:]))[:64]
    width, height = 240, 160
    canvas = Image.new("RGB", (width * 6, height * ((len(samples) + 5) // 6)), "#bcbcbc")
    draw = ImageDraw.Draw(canvas)
    for index, name in enumerate(samples):
        x = index % 6 * width
        y = index // 6 * height
        with Image.open(OUTPUT / name) as source:
            thumbnail = ImageOps.contain(source.convert("RGBA"), (width - 6, height - 22))
        canvas.paste(thumbnail, (x + (width - thumbnail.width) // 2, y), thumbnail)
        draw.text((x + 4, y + height - 18), Path(name).name, fill="black")
    canvas.save(IMAGE_TEXT / "calibration.png")
    print(f"Exported {len(records)} images. Calibration samples: {len(samples)}.")


if __name__ == "__main__":
    main()
