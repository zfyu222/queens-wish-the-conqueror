"""Prepare locally bounded masks for the game's title, map, and tutorial atlas."""

import argparse
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from prepare_image_regions import PROJECT, digest, read_json, write_json


TUTORIAL_CAPTIONS = {
    'G550': {57}, 'G551': {58}, 'G552': {59, 63, 64}, 'G553': {65, 66},
    'G556': {69}, 'G557': {70}, 'G558': {71, 72, 73}, 'G559': {86, 87, 88, 89},
    'G560': {95, 96, 97, 98}, 'G561': {101, 102, 103, 104},
    'G562': {120, 121, 122, 123}, 'G563': {131},
}

BOX_UPDATES = {
    'G158': {11: [98, 223, 277, 275]},
    'G160': {21: [226, 107, 260, 126], 22: [271, 114, 312, 126], 23: [4, 178, 60, 193]},
    'G200': {18: [163, 146, 222, 168], 36: [586, 827, 924, 879], 38: [748, 627, 755, 637], 39: [700, 675, 709, 686],
             40: [802, 677, 811, 687], 41: [748, 727, 757, 737]},
    'G203': {45: [8, 174, 271, 205], 46: [17, 204, 262, 232], 47: [0, 233, 279, 261]},
    'G500': {51: [2, 59, 24, 66], 52: [52, 59, 74, 66], 53: [108, 57, 120, 65],
             54: [52, 76, 74, 83], 55: [70, 103, 92, 110]},
    'G501': {56: [1, 204, 97, 230]},
    'G552': {48: [348, 7, 408, 22], 60: [84, 46, 160, 64], 63: [12, 112, 137, 139]},
    'G558': {74: [333, 1, 404, 9], 85: [287, 147, 408, 155]},
    'G559': {90: [350, 2, 412, 10]},
    'G560': {99: [332, 47, 396, 56]},
    'G561': {105: [325, 80, 391, 87], 119: [324, 194, 428, 209]},
    'G562': {124: [327, 77, 372, 84]},
}


def mask_dilate(mask, pixels):
    return cv2.dilate(mask.astype('uint8'), np.ones((3, 3), dtype='uint8'), iterations=pixels) > 0


def caption_mask(pixels, box):
    left, top, right, bottom = box
    alpha = pixels[:, :, 3]
    count, labels, stats, _ = cv2.connectedComponentsWithStats((alpha > 1).astype('uint8'))
    selected = np.zeros(count, dtype=bool)
    for index, (x, y, w, h, area) in enumerate(stats[1:], 1):
        center_x, center_y = x + w / 2, y + h / 2
        if (left <= center_x < right and top <= center_y < bottom and area < 2500
                and x >= left - 3 and x + w <= right + 3 and y >= top - 2 and y + h <= bottom + 2):
            selected[index] = True
    return selected[labels]


def build(seed, selected, output):
    manifest = read_json(seed / 'IMAGE_PATCH_MANIFEST.json')
    selected = set(read_json(selected)['fail'])
    output.mkdir(parents=True, exist_ok=False)
    masks = output / 'masks'
    masks.mkdir()
    plan = {}
    work = PROJECT / 'ImageText/work/images'
    for image_id in sorted(selected):
        regions = [e for e in manifest['entries'] if e['image_id'] == image_id]
        name = Path(regions[0]['sources'][0]['path']).stem
        pixels = np.array(Image.open(work / f'{image_id}.png').convert('RGBA'), dtype='int16')
        red, green, blue, alpha = np.moveaxis(pixels, -1, 0)
        value = (red * 2 + green * 5 + blue) // 8
        styles = plan[image_id] = {'rows': {}}
        for region in regions:
            row = region['csv_row']
            if row in BOX_UPDATES.get(name, {}):
                region['original_box'] = region['box']
                region['box'] = BOX_UPDATES[name][row]
                region['box_review'] = 'Original pixels inspected to include the full lettering and preserve adjacent art.'
            left, top, right, bottom = box = [int((math.floor if j < 2 else math.ceil)(v)) for j, v in enumerate(region['box'])]
            style = {'clear_transparent_bg': False, 'inpaint': 'telea', 'erase_outline': False, 'erase_padding': 0}
            mask = None
            if row in TUTORIAL_CAPTIONS.get(name, set()):
                mask = caption_mask(pixels, box)
                # A few glyphs touch a translucent pointer at game resolution.
                # Include their separate text pixels without widening into that pointer.
                bounded = {('G552', 63): (113, 113, 135, 138),
                           ('G560', 97): (78, 53, 96, 74),
                           ('G561', 103): (182, 92, 213, 113),
                           ('G561', 104): (99, 134, 147, 158)}.get((name, row))
                if bounded:
                    a, b, c, d = bounded
                    text_ink = (alpha > 5) & (value < 106) & (red > blue + 10)
                    mask[b:d, a:c] |= text_ink[b:d, a:c]
                    mask = mask_dilate(mask, 1)
            elif name in {'G162', 'G163', 'G165'}:
                gold = (red > 95) & (red - blue > 32) & (red - green > 3)
                mask = mask_dilate(gold, 3)
                style.update(inpaint='lama', inpaint_margin=90)
            elif name == 'G200' or name == 'G160':
                letters = (red - blue > 13) & (red - green > 9) & (value < 160)
                if name == 'G200' and row in {38, 39, 40, 41}:
                    mask = letters
                    style.update(inpaint='flat', flat_rgba=[220, 199, 170])
                else:
                    # Mask the brown ink core and its antialiasing without using the paler map tint as ink.
                    mask = mask_dilate(letters, 1 if name == 'G160' else 2)
                    if name == 'G200' and row in {17, 30}:
                        style.update(inpaint='lama')
                    if name == 'G200' and row == 36:
                        # The banner's lower border rises just beneath the central word.
                        y, x = np.indices(mask.shape)
                        mask &= (y < 873) | (x < 630) | (x > 859)
                    if name == 'G200' and row == 30:
                        y, x = np.indices(mask.shape)
                        road = (np.abs(x - (425 + .33 * (y - 455))) < 4
                                ) & (red > 151) & (green > 114) & (red - green > 22) & (blue * 1.4 < red)
                        mask &= ~mask_dilate(road, 1)
                        style.update(inpaint='telea')
            elif name == 'G500':
                mask = (value < 105) if row != 55 else ((blue - green > 70) & (blue > 150))
                if row != 55:
                    style.update(inpaint='flat', flat_rgba=[204, 204, 204])
                else:
                    style.update(inpaint='flat', flat_rgba=[201, 203, 207])
            elif name == 'G501':
                mask = (red - green > 19) & (red - blue > 38)
                style.update(inpaint='flat', flat_rgba=[255, 255, 255])
            elif name in {'G128', 'G133', 'G552', 'G558', 'G559', 'G560', 'G561', 'G562'}:
                if name == 'G128' and row in {3, 4, 5, 6}:
                    continue
                letters = ((value < 155) & (blue < 152) & (alpha > 220))
                if name == 'G559' and row == 78:
                    letters = (red > 140) & (red - green > 80) & (red - blue > 75)
                mask = mask_dilate(letters, 1)
                if name in {'G552', 'G558', 'G559', 'G560', 'G561', 'G562'}:
                    colors = {74: [237, 219, 185], 90: [238, 219, 187], 99: [236, 217, 185],
                              105: [236, 216, 187], 124: [234, 215, 183]}
                    paper = colors.get(row)
                    if paper is None:
                        crop = pixels[top:bottom, left:right]
                        plain = crop[(crop[:, :, 3] == 255) & (crop[:, :, 1] > 190)]
                        if plain.size:
                            paper = np.median(plain[:, :3], axis=0).astype(int).tolist()
                    if paper:
                        style.update(inpaint='flat', flat_rgba=paper)
                # Never erase the screenshot callout along with a crossed label.
                y, x = np.indices(mask.shape)
                if name == 'G558' and row in {77, 78, 79}:
                    mask &= np.abs(y - (187.2 - .393 * x)) > 3
                if name == 'G559' and row in {78, 79}:
                    mask &= (row == 78) | (np.abs(y - (267.0 - .645 * x)) > 3)
                if name == 'G562' and row in {127, 128, 130}:
                    mask &= np.abs(y - (142.0 - .078 * x)) > 2
            if mask is None:
                continue
            eligible = np.zeros(mask.shape, dtype=bool)
            eligible[top:bottom, left:right] = mask[top:bottom, left:right]
            if not eligible.any():
                raise ValueError(f'No source ink selected: {name} row {row}')
            filename = masks / f'{name}-{row}-{left}-{top}.png'
            Image.fromarray(eligible.astype('uint8') * 255).save(filename)
            # Repeated row 130 has a separate region in each screenshot row.
            if str(row) in styles['rows']:
                previous = styles['rows'][str(row)]
                with Image.open(previous['erase_mask']) as image:
                    eligible |= np.array(image) > 0
                Image.fromarray(eligible.astype('uint8') * 255).save(filename)
            style.update(erase_mask=str(filename.resolve()), erase_mask_sha256=digest(filename.read_bytes()))
            styles['rows'][str(row)] = style
    write_json(output / 'IMAGE_PATCH_MANIFEST.json', manifest)
    write_json(output / 'cleanup_styles.json', plan)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--selected', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    build(args.seed, args.selected, args.out)
