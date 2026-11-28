"""Register the game's map crops to the complete map without flattening the artwork."""

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

PROJECT = Path(__file__).resolve().parents[1]
GAME = PROJECT / "Game"
ART = GAME / "Queen's Wish Files/Queen's Wish Graphics Core"
MASTER = ART / "G200.jpg"
OUTPUT = PROJECT / "Extraction/map_variants.json"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def grayscale(path):
    with Image.open(path) as image:
        return np.asarray(image.convert("L"))


def register():
    master = grayscale(MASTER)
    enlarged = cv2.resize(master, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    feature = cv2.SIFT_create(nfeatures=3000)
    matcher = cv2.BFMatcher(cv2.NORM_L2)
    master_locations, master_descriptors = feature.detectAndCompute(enlarged, None)
    paths = sorted(ART.glob("G13[6-9][0-9][0-9].jpg"))
    result = []
    for file in paths:
        image = grayscale(file)
        scale = min(1, 1400 / max(image.shape))
        sample = cv2.resize(image, None, fx=scale, fy=scale) if scale < 1 else image
        locations, descriptors = feature.detectAndCompute(sample, None)
        if descriptors is None:
            raise ValueError(f"Map variant has no matchable art: {file}")
        pairs = matcher.knnMatch(descriptors, master_descriptors, k=2)
        good = [a for a, b in pairs if a.distance < 0.74 * b.distance]
        if len(good) < 12:
            raise ValueError(f"Map variant does not have enough matching features: {file}")
        source_xy = np.float32([master_locations[m.trainIdx].pt for m in good]) / 2
        target_xy = np.float32([locations[m.queryIdx].pt for m in good]) / scale
        matrix, mask = cv2.estimateAffinePartial2D(
            source_xy, target_xy, method=cv2.RANSAC, ransacReprojThreshold=2.4,
        )
        if matrix is None or mask is None or mask.sum() < 12 or abs(matrix[0, 1]) > 0.01:
            raise ValueError(f"Map variant failed affine registration: {file}")
        # Confirm that the registered art matches across the common area, including
        # around the text. Feature matches alone can align repetitive sea textures.
        height, width = image.shape
        warped = cv2.warpAffine(master, matrix, (width, height), flags=cv2.INTER_LINEAR)
        coverage = cv2.warpAffine(np.ones_like(master), matrix, (width, height), flags=cv2.INTER_NEAREST)
        present = coverage == 1
        common = float(present.mean())
        error = float(np.abs(image[present].astype(np.float32) - warped[present]).mean())
        if common < 0.80 or error > 20:
            raise ValueError(f"Map registration mismatch {file}: {common:.3f}, {error:.3f}")
        result.append(dict(path=file.relative_to(GAME).as_posix(), sha256=sha(file),
                           size=[width, height], transform=matrix.round(8).tolist(),
                           matched_points=int(mask.sum()), common_coverage=round(common, 5),
                           mean_art_delta=round(error, 4)))
    evidence = dict(master=MASTER.relative_to(GAME).as_posix(), master_sha256=sha(MASTER),
                    method="SIFT registration and common-area pixel verification", variants=result)
    OUTPUT.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"Registered {len(result)} map resources to {MASTER.name}")


if __name__ == "__main__":
    register()
