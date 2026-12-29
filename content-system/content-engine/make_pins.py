#!/usr/bin/env python3
"""Render Lucky Barista pins (1000x1500, 2:3) from a JSON spec.

All words on a pin are drawn here in code, never by the image model, so spelling
is exact. Every text box is fitted: the font shrinks until the line fits its box,
and if it would have to go below the template's minimum size the pin FAILS
(exit code 2) instead of rendering cramped or clipped text. That failure goes back
to the writer, who shortens the copy.

Usage:
  python3 make_pins.py pins.json OUT_DIR

pins.json:
  {"pins": [ {"id": "p1", "template": "recipe_card", "photo": "path.png", ...}, ... ]}

Templates and their fields (see README for examples):
  recipe_card   top, script, sub, card_title, rows[[amount, item]x2-4], steps, badge[lines]
  numbered_list top, script, items[[title, line]x3-4]
  equation      top, script, cols[[num, unit, label]x3-4], note
  problem_fix   hook[1-2 lines], script, tips[[title, line]x3]
  photo_title   label, title          (photo-led; coffee-bar style pins)
  comparison    top, script, left, right, rows[[left_text, right_text]x2-4], verdict
  product_feature photo, details[1-2 close-up photos], label (product name), title, points[[bold, rest]x3]
                (real store product photos only; links to the product page)

Also writes <id>.layout.json next to each pin: every text box drawn, its font size,
and the area behind it, which qa_image.py uses for its contrast and margin checks.
"""
import json, os, sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, 'fonts')
W, H = 1000, 1500
CREAM = (247, 240, 229); BROWN = (59, 36, 24); CARAMEL = (166, 100, 44)
WHITE = (255, 255, 255); GOLD = (232, 176, 112)
FOOTER_TEXT = 'LUCKYBARISTA.COM  ·  READ THE FULL GUIDE'
FOOTERS = {'guide': FOOTER_TEXT, 'recipe': 'LUCKYBARISTA.COM  ·  FULL RECIPE + TOOLS',
           'product': 'SHOP AT LUCKYBARISTA.COM  ·  SEE EVERY FEATURE'}


class FitError(Exception):
    pass


def _font(kind, size, weight=None):
    if kind == 'anton':
        return ImageFont.truetype(os.path.join(FONTS, 'Anton.ttf'), size)
    f = ImageFont.truetype(os.path.join(FONTS, 'DancingScript.ttf' if kind == 'script' else 'Montserrat.ttf'), size)
    f.set_variation_by_name(weight or ('Bold' if kind == 'script' else 'Bold'))
    return f


class Canvas:
    def __init__(self, bg=CREAM):
        self.img = Image.new('RGBA', (W, H), bg + (255,))
        self.boxes = []

    @property
    def d(self):
        return ImageDraw.Draw(self.img)

    def photo(self, path, box, fy=0.5, fx=0.5):
        x0, y0, x1, y1 = box; w, h = x1 - x0, y1 - y0
        im = Image.open(path).convert('RGB'); r = max(w / im.width, h / im.height)
        im = im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)
        cx = int((im.width - w) * fx); cy = int((im.height - h) * fy)
        self.img.paste(im.crop((cx, cy, cx + w, cy + h)), (x0, y0))

    def rect(self, box, fill):
        self.d.rectangle(box, fill=fill)

    def panel(self, box, r=28, fill=(247, 240, 229, 238)):
        sh = Image.new('RGBA', self.img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((box[0] + 6, box[1] + 10, box[2] + 6, box[3] + 10), r, fill=(0, 0, 0, 70))
        self.img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))
        ov = Image.new('RGBA', self.img.size, (0, 0, 0, 0))
        ImageDraw.Draw(ov).rounded_rectangle(box, r, fill=fill)
        self.img.alpha_composite(ov)

    def gradient_top(self, height, alpha=215):
        ov = Image.new('RGBA', (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
        for yy in range(height):
            od.line((0, yy, W, yy), fill=(30, 18, 12, int(alpha * (1 - yy / height) ** 0.8)))
        self.img.alpha_composite(ov)

    def text(self, y, s, kind, size, fill, x0=0, x1=W, weight=None, min_size=None, align='center', pad=40):
        """Draw one line fitted into [x0+pad, x1-pad]. Returns bottom y."""
        min_size = min_size or int(size * 0.6)
        avail = (x1 - x0) - 2 * pad
        sz = size
        while True:
            f = _font(kind, sz, weight)
            b = self.d.textbbox((0, 0), s, font=f)
            if b[2] - b[0] <= avail:
                break
            sz -= 2
            if sz < min_size:
                raise FitError(f'"{s}" does not fit {avail}px at min size {min_size}')
        tw = b[2] - b[0]
        x = (x0 + x1 - tw) / 2 - b[0] if align == 'center' else x0 + pad - b[0]
        self.d.text((x, y - b[1]), s, font=f, fill=fill)
        box = [int(x + b[0]), int(y), int(x + b[2]), int(y + b[3] - b[1])]
        self.boxes.append({'text': s, 'box': box, 'size': sz, 'color': list(fill[:3])})
        return y + (b[3] - b[1])

    def badge(self, cx, cy, rad, lines):
        self.d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=CARAMEL, outline=WHITE, width=5)
        y = cy - len(lines) * 32 / 2
        for l in lines:
            self.text(y, l, 'mont', 26, WHITE, cx - rad, cx + rad, 'ExtraBold', pad=12); y += 32

    def num_dot(self, cx, cy, r, n):
        self.d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=CARAMEL)
        self.text(cy - r * 0.62, str(n), 'anton', int(r * 1.25), WHITE, cx - r, cx + r, pad=2)

    def header(self, h, top, script, sub=None):
        self.rect((0, 0, W, h), CREAM)
        y = self.text(38, top.upper(), 'anton', 118, BROWN, min_size=70)
        y = self.text(y + 4, script, 'script', 92, CARAMEL, min_size=56)
        if sub:
            self.text(y + 22, sub.upper(), 'mont', 26, BROWN, weight='SemiBold', min_size=18)

    def footer(self, text=FOOTER_TEXT):
        text = FOOTERS.get(text, text)
        y = H - 62; self.rect((0, y, W, H), BROWN)
        self.text(y + 18, text, 'mont', 24, CREAM, weight='SemiBold', min_size=16)


def t_recipe_card(p):
    c = Canvas(); c.photo(p['photo'], (0, 360, W, H - 62), p.get('fy', 0.55), p.get('fx', 0.35))
    c.header(360, p['top'], p['script'], p.get('sub'))
    rows = p['rows']; ph = 150 + 104 * len(rows) + 80
    x0, y0 = (560, 560) if p.get('card_side', 'right') == 'right' else (40, 560)
    c.panel((x0, y0, x0 + 400, y0 + ph))
    c.text(y0 + 35, p['card_title'].upper(), 'mont', 25, BROWN, x0, x0 + 400, 'ExtraBold', min_size=18, pad=24)
    c.d.line((x0 + 50, y0 + 80, x0 + 350, y0 + 80), fill=CARAMEL, width=3)
    y = y0 + 105
    for a, b in rows:
        c.text(y, a, 'anton', 44, CARAMEL, x0, x0 + 400, pad=24); y += 56
        c.text(y, b, 'mont', 26, BROWN, x0, x0 + 400, 'Medium', min_size=18, pad=24); y += 48
    for line in _wrap(c, p['steps'], 'mont', 23, 'SemiBold', 340)[:2]:
        c.text(y + 4, line, 'mont', 23, BROWN, x0, x0 + 400, 'SemiBold', min_size=18, pad=24); y += 32
    if p.get('badge'):
        c.badge(150 if x0 > 300 else 850, 500, 95, p['badge'])
    c.footer(p.get('footer', 'recipe' if p['template'] in ('recipe_card', 'equation') else 'guide')); return c


def t_numbered_list(p):
    c = Canvas(); items = p['items']; n = len(items)
    c.photo(p['photo'], (0, 272, W, H - 62), p.get('fy', 0.5), p.get('fx', 0.5))
    c.header(272, p['top'], p['script'])
    step = 100
    top = H - 62 - 40 - step * n - 10
    c.panel((50, top, W - 50, H - 62 - 30), 30, (247, 240, 229, 240))
    y = top + 24
    for i, (a, b) in enumerate(items, 1):
        c.num_dot(115, y + 28, 28, i)
        c.text(y, a, 'mont', 31, BROWN, 150, W - 60, 'ExtraBold', min_size=22, align='left', pad=10)
        c.text(y + 42, b, 'mont', 23, BROWN, 150, W - 60, 'Medium', min_size=17, align='left', pad=10)
        y += step
    c.footer(p.get('footer', 'recipe' if p['template'] in ('recipe_card', 'equation') else 'guide')); return c


def t_equation(p):
    c = Canvas(); c.photo(p['photo'], (0, 300, W, 1180), p.get('fy', 0.35), p.get('fx', 0.55))
    c.rect((0, 0, W, 300), CREAM)
    y = c.text(40, p['top'].upper(), 'anton', 100, BROWN, min_size=64)
    c.text(y + 6, p['script'], 'script', 92, CARAMEL, min_size=56)
    y0 = 1180; c.rect((0, y0, W, H), CREAM)
    cols = p['cols']; cw = W / len(cols)
    for i, (num, unit, label) in enumerate(cols):
        x0 = int(i * cw); x1 = int(x0 + cw); cx = x0 + cw / 2
        c.d.ellipse((cx - 62, y0 + 28, cx + 62, y0 + 152), fill=WHITE, outline=CARAMEL, width=4)
        c.text(y0 + 50, num, 'anton', 56, BROWN, x0, x1, pad=8)
        c.text(y0 + 122, unit.upper(), 'mont', 20, CARAMEL, x0, x1, 'ExtraBold', pad=8)
        c.text(y0 + 172, label, 'mont', 25, BROWN, x0, x1, 'SemiBold', min_size=17, pad=8)
        if i < len(cols) - 1:
            c.text(y0 + 72, '=' if i == len(cols) - 2 and p.get('last_is_result') else '+', 'mont', 44, CARAMEL, x1 - 25, x1 + 25, pad=0)
    if p.get('note'):
        c.text(y0 + 222, p['note'], 'mont', 23, BROWN, weight='Medium', min_size=17)
    c.footer(p.get('footer', 'recipe' if p['template'] in ('recipe_card', 'equation') else 'guide')); return c


def t_problem_fix(p):
    c = Canvas(BROWN); c.photo(p['photo'], (0, 0, W, H), p.get('fy', 0.4), p.get('fx', 0.5))
    c.gradient_top(700, 240)
    y = 50
    for line in p['hook'][:2]:
        y = c.text(y, line.upper(), 'anton', 110, CREAM, min_size=70) + 8
    c.text(y + 8, p['script'], 'script', 78, GOLD, min_size=50)
    tips = p['tips'][:3]
    c.panel((60, 960, 940, 1390), 30, (247, 240, 229, 240))
    y = 995
    for i, (a, b) in enumerate(tips, 1):
        c.num_dot(125, y + 30, 30, i)
        c.text(y + 2, a, 'mont', 32, BROWN, 170, 930, 'ExtraBold', min_size=22, align='left', pad=10)
        c.text(y + 44, b, 'mont', 23, BROWN, 170, 930, 'Medium', min_size=17, align='left', pad=10)
        y += 130
    c.footer(p.get('footer', 'recipe' if p['template'] in ('recipe_card', 'equation') else 'guide')); return c


def t_photo_title(p):
    c = Canvas(); c.photo(p['photo'], (0, 0, W, H - 62), p.get('fy', 0.5), p.get('fx', 0.5))
    c.panel((70, H - 62 - 300, W - 70, H - 62 - 50), 30, (247, 240, 229, 238))
    y = c.text(H - 62 - 270, p['label'].upper(), 'mont', 24, CARAMEL, 70, W - 70, 'ExtraBold', min_size=18)
    c.text(y + 18, p['title'], 'script', 84, BROWN, 70, W - 70, min_size=52)
    c.footer(p.get('footer', 'recipe' if p['template'] in ('recipe_card', 'equation') else 'guide')); return c


def t_comparison(p):
    c = Canvas(); c.photo(p['photo'], (0, 320, W, 1000), p.get('fy', 0.5), p.get('fx', 0.5))
    c.header(320, p['top'], p['script'])
    c.rect((0, 1000, W, H), CREAM)
    c.text(1030, p['left'].upper(), 'anton', 52, BROWN, 0, W // 2, min_size=34)
    c.text(1030, p['right'].upper(), 'anton', 52, BROWN, W // 2, W, min_size=34)
    c.d.line((W // 2, 1030, W // 2, 1330), fill=CARAMEL, width=3)
    y = 1112
    for a, b in p['rows'][:4]:
        c.text(y, a, 'mont', 24, BROWN, 0, W // 2, 'Medium', min_size=17)
        c.text(y, b, 'mont', 24, BROWN, W // 2, W, 'Medium', min_size=17); y += 54
    if p.get('verdict'):
        c.text(H - 62 - 60, p['verdict'], 'mont', 24, CARAMEL, weight='ExtraBold', min_size=17)
    c.footer(p.get('footer', 'recipe' if p['template'] in ('recipe_card', 'equation') else 'guide')); return c


def _wrap(c, s, kind, size, weight, width):
    f = _font(kind, size, weight); words = s.split(); lines = []; cur = ''
    for w in words:
        t = (cur + ' ' + w).strip()
        if c.d.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    if len(lines) > 2:
        raise FitError(f'steps text needs {len(lines)} lines, max 2: "{s}"')
    return lines


def t_product_feature(p):
    """Product feature pin: real product photo + 2 close-ups, name, headline, 3 features."""
    c = Canvas(); PH = 890
    det = p.get('details', [])[:2]
    if det:
        c.photo(p['photo'], (0, 0, 640, PH), p.get('fy', 0.5), p.get('fx', 0.5))
        for i, dp in enumerate(det):
            y0 = 0 if i == 0 else (PH - 8) // 2 + 8
            c.photo(dp, (646, y0, W, y0 + ((PH - 8) // 2 if len(det) == 2 else PH)), 0.5, 0.5)
        c.rect((640, 0, 646, PH), CREAM)
        if len(det) == 2:
            c.rect((646, (PH - 8) // 2, W, (PH - 8) // 2 + 8), CREAM)
    else:
        c.photo(p['photo'], (0, 0, W, PH), p.get('fy', 0.5), p.get('fx', 0.5))
    y = c.text(PH + 26, p['label'].upper(), 'mont', 26, CARAMEL, weight='ExtraBold', min_size=18)
    y = c.text(y + 14, p['title'].upper(), 'anton', 84, BROWN, min_size=54)
    y += 30
    pts = p['points'][:3]
    for a, b in pts:
        c.d.ellipse((70, y + 12, 96, y + 38), fill=CARAMEL)
        c.text(y, a, 'mont', 30, BROWN, 110, W - 50, 'ExtraBold', min_size=20, align='left', pad=10)
        c.text(y + 42, b, 'mont', 23, BROWN, 110, W - 50, 'Medium', min_size=17, align='left', pad=10)
        y += 108
    if y > H - 62 - 10:
        raise FitError('product features run into the footer')
    c.footer(p.get('footer', 'product')); return c


TEMPLATES = {k[2:]: v for k, v in globals().items() if k.startswith('t_')}


def main():
    spec = json.load(open(sys.argv[1])); out = sys.argv[2]; os.makedirs(out, exist_ok=True)
    failed = []
    for p in spec['pins']:
        try:
            c = TEMPLATES[p['template']](p)
        except FitError as e:
            failed.append({'id': p['id'], 'error': str(e)}); print(f"FAIL {p['id']}: {e}"); continue
        path = os.path.join(out, f"{p['id']}.png")
        c.img.convert('RGB').save(path)
        json.dump({'id': p['id'], 'template': p['template'], 'boxes': c.boxes},
                  open(os.path.join(out, f"{p['id']}.layout.json"), 'w'), indent=1)
        print(f"OK   {path}")
    if failed:
        json.dump(failed, open(os.path.join(out, 'render_failures.json'), 'w'), indent=1)
        sys.exit(2)


if __name__ == '__main__':
    main()
