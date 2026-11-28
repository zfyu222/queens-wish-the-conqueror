"""Repair smaller title variants from the visually approved 800px master."""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

from prepare_image_regions import digest, read_json, write_json
from staged_patch import check_cleanup


def source_name(entry):
    return Path(entry['sources'][0]['path']).stem


def derive(master, qa, candidate, output):
    master_manifest = read_json(master / 'IMAGE_PATCH_MANIFEST.json')
    master_id = next(e['image_id'] for e in master_manifest['entries'] if source_name(e) == 'G163')
    approved, review = check_cleanup(master, qa, [master_id])
    source = approved['files'][0]
    master_original = Image.open(source['source']).convert('RGBA')
    master_clean = Image.open(master / source['path']).convert('RGBA')
    manifest_path = candidate / 'IMAGE_PATCH_MANIFEST.json'
    manifest = read_json(manifest_path)
    entries = [e for e in manifest['entries'] if source_name(e) in {'G162', 'G165'}]
    expected = {e['image_id'] for e in entries}
    if len(expected) != 2:
        raise ValueError('Expected both small title variants')
    output.mkdir(parents=True, exist_ok=False)
    results = []
    (output / 'images').mkdir()
    (output / 'erase_masks').mkdir()
    for file in manifest['files']:
        key = file['image_id']
        if key not in expected:
            continue
        original = Image.open(file['source']).convert('RGBA')
        if digest(Path(file['source']).read_bytes()) != file['source_sha256']:
            raise ValueError('Small title original changed')
        scaled_original = master_original.resize(original.size, Image.Resampling.LANCZOS)
        first, second = (np.array(im, dtype='int16') for im in (scaled_original, original))
        opaque = (first[:, :, 3] > 240) & (second[:, :, 3] > 240)
        if not opaque.any() or np.abs(first[:, :, :3] - second[:, :, :3]).max(axis=2)[opaque].mean() > 9:
            raise ValueError('Title illustration does not register with its master')
        scaled_clean = master_clean.resize(original.size, Image.Resampling.LANCZOS)
        mask = Image.open(candidate / file['mask']).convert('L')
        if digest((candidate / file['mask']).read_bytes()) != file['mask_sha256']:
            raise ValueError('Small title mask changed')
        target = Image.composite(scaled_clean, original, mask)
        target.save(output / file['path'])
        mask.save(output / file['mask'])
        results.append(dict(file, sha256=digest((output / file['path']).read_bytes()),
                            mask_sha256=digest((output / file['mask']).read_bytes())))
    write_json(output / 'IMAGE_PATCH_MANIFEST.json', dict(manifest, entries=entries, files=results,
               derivative_master={'image_id': master_id, 'sha256': source['sha256'],
                                  'cleanup_snapshot': review['snapshot_hash']},
               note='Small title cleanup derived inside the old lettering masks from the visually approved large title.'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ('master', 'qa', 'candidate', 'out'):
        parser.add_argument('--' + argument, type=Path, required=True)
    args = parser.parse_args()
    derive(args.master, args.qa, args.candidate, args.out)
