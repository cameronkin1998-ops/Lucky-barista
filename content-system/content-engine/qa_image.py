#!/usr/bin/env python3
"""Automatic image checks: the measurable half of the image review gate.

The other half is the visual review (a fresh reviewer looks at every image against
the rubric in RUNBOOK.md: AI glitches, hands, fake text or logos, wrong objects).
An image must pass BOTH to be used.

Usage:
  python3 qa_image.py photo  IMG [IMG...] [--library DIR]   # raw AI photos
  python3 qa_image.py pin    PIN.png [PIN.png...]           # rendered pins (needs .layout.json beside)

Prints one JSON result per image and exits 1 if any image fails.

Photo checks: resolution, aspect ratio, sharpness, exposure, flat/blank image,
near-duplicate of anything already used (perceptual hash against --library).
Pin checks: exact 1000x1500, text inside safe margins, no text box overlaps,
text contrast against what is behind it, smallest font size.
"""
import json, os, sys, glob
import numpy as np
from PIL import Image, ImageFilter

MIN_SHORT_SIDE = 1000
MIN_SHARPNESS = 60.0       # variance of Laplacian on a 1000px-wide grayscale copy
MIN_MEAN, MAX_MEAN = 35, 225
MAX_CLIPPED = 0.10         # share of pixels pure black or pure white
MIN_STD = 18               # flat / blank image
DUP_HAMMING = 8            # dHash 64-bit distance at or below this = duplicate
PIN_SIZE = (1000, 1500)
SAFE = 20                  # px margin from pin edges
MIN_CONTRAST = 3.0         # WCAG large-text minimum
MIN_FONT_PX = 17


def gray_small(im, width=1000):
    g = im.convert('L')
    if g.width > width:
        g = g.resize((width, round(g.height * width / g.width)))
    return np.asarray(g, dtype=np.int16)


def laplacian_var(a):
    lap = (-4 * a[1:-1, 1:-1] + a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:])
    return float(lap.var())


def dhash(im, size=8):
    g = np.asarray(im.convert('L').resize((size + 1, size)), dtype=np.int16)
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return int(''.join('1' if b else '0' for b in bits), 2)


def hamming(a, b):
    return bin(a ^ b).count('1')


def library_hashes(lib):
    hashes = {}
    if not lib or not os.path.isdir(lib):
        return hashes
    for p in glob.glob(os.path.join(lib, '**', '*.*'), recursive=True):
        if p.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')) and '/pins/' not in p:
            try:
                hashes[p] = dhash(Image.open(p))
            except Exception:
                pass
    return hashes


def check_photo(path, lib_hashes):
    fails, info = [], {}
    im = Image.open(path).convert('RGB')
    w, h = im.size; info['size'] = [w, h]
    if min(w, h) < MIN_SHORT_SIDE:
        fails.append(f'too small: short side {min(w, h)} < {MIN_SHORT_SIDE}')
    a = gray_small(im)
    info['sharpness'] = round(laplacian_var(a), 1)
    if info['sharpness'] < MIN_SHARPNESS:
        fails.append(f"blurry: sharpness {info['sharpness']} < {MIN_SHARPNESS}")
    info['mean'] = round(float(a.mean()), 1); info['std'] = round(float(a.std()), 1)
    if not MIN_MEAN <= info['mean'] <= MAX_MEAN:
        fails.append(f"bad exposure: mean brightness {info['mean']}")
    if info['std'] < MIN_STD:
        fails.append(f"flat or blank image: contrast {info['std']}")
    clipped = float(((a <= 2) | (a >= 253)).mean()); info['clipped'] = round(clipped, 3)
    if clipped > MAX_CLIPPED:
        fails.append(f'blown highlights or crushed shadows: {clipped:.0%} of pixels clipped')
    hsh = dhash(im); info['dhash'] = f'{hsh:016x}'
    for other, oh in lib_hashes.items():
        if os.path.realpath(other) != os.path.realpath(path) and hamming(hsh, oh) <= DUP_HAMMING:
            fails.append(f'near-duplicate of {other}'); break
    return {'file': path, 'kind': 'photo', 'pass': not fails, 'fails': fails, 'info': info}


def luminance(rgb):
    c = np.asarray(rgb, dtype=float) / 255.0
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]


def check_pin(path):
    fails, info = [], {}
    im = Image.open(path).convert('RGB')
    if im.size != PIN_SIZE:
        fails.append(f'pin size {im.size} != {PIN_SIZE}')
    lay_path = path[:-4] + '.layout.json'
    canva_path = path[:-4] + '.canva.json'
    if not os.path.exists(lay_path) and os.path.exists(canva_path):
        # Canva-made pin: text was laid out by Canva, so there are no boxes to measure.
        # Check the image itself here; the visual reviewer must read every word against
        # expected_text in the .canva.json (spelling, numbers, nothing extra, no logos/prices).
        spec = json.load(open(canva_path))
        g = np.asarray(im.convert('L'), dtype=float)
        lap = np.abs(g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]).var()
        if lap < 60:
            fails.append(f'soft/blurry export (sharpness {lap:.0f} < 60)')
        if g.std() < 18:
            fails.append('nearly blank image')
        if not spec.get('expected_text'):
            fails.append('.canva.json has no expected_text for the reviewer to check')
        info.update(source='canva', design_id=spec.get('design_id'), sharpness=round(float(lap)), needs_text_review=True)
        return {'file': path, 'kind': 'pin', 'pass': not fails, 'fails': fails, 'info': info}
    if not os.path.exists(lay_path):
        return {'file': path, 'kind': 'pin', 'pass': False, 'fails': ['missing layout.json (render with make_pins.py)'], 'info': {}}
    boxes = json.load(open(lay_path))['boxes']
    arr = np.asarray(im)
    # Contrast: compare the text color with the pixels around the glyphs (box minus the glyph color).
    worst = 99.0
    for b in boxes:
        x0, y0, x1, y1 = b['box']
        if x0 < SAFE or y0 < 0 or x1 > PIN_SIZE[0] - SAFE or y1 > PIN_SIZE[1]:
            fails.append(f'text outside safe margin: "{b["text"]}" {b["box"]}')
        if b['size'] < MIN_FONT_PX:
            fails.append(f'font too small ({b["size"]}px): "{b["text"]}"')
        region = arr[max(y0, 0):min(y1, PIN_SIZE[1]), max(x0, 0):min(x1, PIN_SIZE[0])].reshape(-1, 3)
        if len(region) == 0:
            continue
        tc = np.asarray(b['color'], dtype=float)
        dist = np.abs(region.astype(float) - tc).sum(axis=1)
        bg = region[dist > 120]
        if len(bg) < 20:
            continue
        lt = luminance(tc[None, :])[0]; lb = float(np.median(luminance(bg)))
        ratio = (max(lt, lb) + 0.05) / (min(lt, lb) + 0.05)
        worst = min(worst, ratio)
        if ratio < MIN_CONTRAST:
            fails.append(f'low contrast {ratio:.1f}:1 for "{b["text"]}"')
    # Overlaps between text boxes (2px tolerance).
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, c = boxes[i]['box'], boxes[j]['box']
            if a[0] < c[2] - 2 and c[0] < a[2] - 2 and a[1] < c[3] - 2 and c[1] < a[3] - 2:
                fails.append(f'text overlap: "{boxes[i]["text"]}" / "{boxes[j]["text"]}"')
    info['text_boxes'] = len(boxes); info['worst_contrast'] = round(worst, 2)
    return {'file': path, 'kind': 'pin', 'pass': not fails, 'fails': fails, 'info': info}


def main():
    args = sys.argv[1:]
    if len(args) < 2 or args[0] not in ('photo', 'pin'):
        print(__doc__); sys.exit(2)
    mode = args[0]; lib = None
    if '--library' in args:
        i = args.index('--library'); lib = args[i + 1]; args = args[:i] + args[i + 2:]
    hashes = library_hashes(lib) if mode == 'photo' else {}
    results = [check_photo(p, hashes) if mode == 'photo' else check_pin(p) for p in args[1:]]
    for r in results:
        print(json.dumps(r))
    sys.exit(0 if all(r['pass'] for r in results) else 1)


if __name__ == '__main__':
    main()
