"""Build paint-only styles from the reviewed image asset groups."""

import argparse
from pathlib import Path

from prepare_cleanup_styles import TUTORIAL_CAPTIONS
from prepare_image_regions import PROJECT, read_json, write_json


SERIF = PROJECT.parents[1] / 'Tools/Fonts/NotoSC/NotoSerifSC-variable.ttf'
CAPTION = dict(angle=0, font=str(SERIF), font_weight=650, text_rgba=[67, 45, 16, 255],
               blend='normal', tracking=0.025, stroke_width=0, halo={'alpha': 0},
               max_font_size=23, align='left')
TINY = dict(angle=0, text_rgba=[35, 29, 23, 255], font_weight=700, blend='normal',
            tracking=0, stroke_width=0, halo={'alpha': 0}, max_font_size=10)


def style_for(name, rows):
    if name in {'G162', 'G163', 'G165'}:
        maximum = {'G162': (54, 27), 'G163': (90, 38), 'G165': (36, 19)}[name]
        base = dict(font=str(SERIF), font_weight=850, angle=0, align='center',
                    tracking=.28, text_rgba=[255, 215, 120, 255], stroke_width=1,
                    stroke_rgba=[132, 75, 18, 255], halo={'alpha': 0}, blend='normal',
                    shadow={'offset': [1, 2], 'rgba': [140, 82, 20, 210], 'blur': 0})
        return {**base, 'rows': {'24': {'max_font_size': maximum[0]}, '25': {'max_font_size': maximum[1]}}}
    if name in {'G158', 'G203'}:
        main = name == 'G158'
        return dict(font=str(SERIF), font_weight=750, angle=0, align='center',
                    text_rgba=([240, 237, 231, 255] if main else [70, 47, 15, 255]),
                    stroke_width=1 if main else 0, stroke_rgba=[23, 18, 16, 255],
                    max_font_size=36 if main else 23, blend='normal', halo={'alpha': 0})
    if name in {'G160', 'G200'}:
        base = dict(angle=0, font=str(SERIF), font_weight=700, text_rgba=[82, 48, 31, 255],
                    halo={'alpha': .17, 'radius': 1.2, 'rgba': [239, 223, 189, 190]},
                    stroke_width=0, align='center', tracking=.015,
                    max_font_size=14 if name == 'G160' else 21)
        if name == 'G200':
            sizes = {15: 29, 16: 30, 17: 27, 27: 31, 30: 30, 35: 21, 36: 39, 37: 18,
                     38: 8, 39: 8, 40: 8, 41: 8}
            base['rows'] = {str(row): {'max_font_size': size} for row, size in sizes.items()}
        return base
    if name == 'G500':
        return {**TINY, 'max_font_size': 7, 'rows': {'55': {'text_rgba': [34, 45, 170, 255]}}}
    if name == 'G501':
        return dict(angle=0, font=str(SERIF), font_weight=900, text_rgba=[226, 106, 39, 255],
                    max_font_size=23, stroke_width=1, stroke_rgba=[114, 37, 18, 255],
                    halo={'alpha': 0}, align='center', blend='normal')
    if name.startswith('G55') or name.startswith('G56') and name != 'G564':
        overrides = {}
        for entry in rows:
            row = entry['csv_row']
            if row in TUTORIAL_CAPTIONS.get(name, set()) or name in {'G554', 'G555'}:
                overrides[str(row)] = dict(CAPTION)
        if name == 'G559':
            overrides['78'] = {'text_rgba': [177, 25, 23, 255]}
        boxes = {'G558': {85: [290, 143, 428, 158]},
                 'G559': {94: [317, 131, 438, 152]},
                 'G560': {100: [289, 105, 439, 124]},
                 'G561': {119: [324, 193, 428, 210]}}.get(name, {})
        if name == 'G561':
            overrides['104']['max_font_size'] = 14
            sections = {107: (130, 137), 108: (137, 144), 109: (144, 151),
                        110: (156, 164), 111: (161, 169), 112: (166, 174),
                        113: (171, 179), 114: (176, 184), 115: (181, 189),
                        116: (186, 194), 117: (191, 199)}
            for row, (top, bottom) in sections.items():
                boxes[row] = [277, top, 313, bottom]
                overrides[str(row)] = {'max_font_size': 6, 'align': 'left', 'font_weight': 450}
        if name == 'G551' or name == 'G557':
            row = '58' if name == 'G551' else '70'
            overrides[row]['max_font_size'] = 29
        blocks = [{'rows': [row], 'box': box} for row, box in boxes.items()]
        return {**TINY, 'rows': overrides, 'blocks': blocks}
    if name == 'G128':
        return dict(angle=0, font=str(SERIF), font_weight=700, text_rgba=[53, 33, 10, 255],
                    max_font_size=17, stroke_width=0, halo={'alpha': 0}, blend='normal',
                    rows={str(row): {'max_font_size': 23} for row in (3, 4, 5, 6)})
    return dict(angle=0, font=str(SERIF), font_weight=650, text_rgba=[61, 37, 12, 255],
                stroke_width=0, halo={'alpha': 0}, blend='normal')


def write_styles(source, output, ids):
    groups = {}
    for row in read_json(source / 'IMAGE_PATCH_MANIFEST.json')['entries']:
        if not ids or row['image_id'] in ids:
            groups.setdefault(row['image_id'], []).append(row)
    result = {key: style_for(Path(rows[0]['sources'][0]['path']).stem, rows) for key, rows in groups.items()}
    write_json(output, result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--clean', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--ids', nargs='+')
    args = parser.parse_args()
    write_styles(args.clean, args.out, args.ids)
