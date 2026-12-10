#!/usr/bin/env python3
"""Finish, check and learn: the second half of the editing pipeline (run through autocut.py).

  python3 tools/autocut.py finish edits/CLIP_cut[_broll].mp4 [FINISH.txt]
      -> edits/CLIP_final.mp4 + edits/CLIP_cover.jpg + edits/CLIP_final.json (placement and timings)
  python3 tools/autocut.py check edits/CLIP_final.mp4
      -> PASS/FAIL against the measurable editing rules (exit code 1 on any FAIL)
  python3 tools/autocut.py learn edits/CLIP_final.mp4 ~/Downloads/HIS_CAPCUT_EXPORT.mp4
      -> edits/CLIP_learn.txt: what he changed (words cut, pauses, screen changes, loudness) + frames to look at

Finish plan (edits/CLIP_FINISH.txt), one line each, times in seconds on the cut's timeline:
    text    0    2.5  STRONG OR FAST. PICK ONE?   # bold on-screen text (hook, numbers)
    nocaps  0    2.5                                          # hide captions (under the hook text)
    pushin  21.0 26.0 [0.08]                                  # the one slow push-in (the low point)
    style   hud|clean|bold|mono|mix                           # graphics look (default: picked per video, so posts differ)
    cutaround [1.5] [2.8]                                     # framing on him changes every 1.5-2.8s on word starts
                                                              # (wide / medium / tight, slight left-right shifts)
    reframe 6.2  9.0  [1.15]                                  # one static tighter crop on his face, then back
    box     8.0  11.0 broll/gen/watch.png [from]              # PiP box in the top third (stills drift slowly)
    bar     12   16   0.62 5:30/km -> 5:00/km                 # progress bar filling to 62%, label above
    tick    17   19   [x y]                                   # tick / cross / arrow pop-in, placed off his face
  The aiden preset (styles/aidendjohnston.md):
    preset  aiden                                             # ALL CAPS heavy captions, 3 words, one line
    hookbox 0    3.5  Why running and benching DON'T mix          # white box, black text, pinned at the top
    card    1.0  3.2  broll/clip.mp4 left 8                   # rounded receipt card (left/right/center, [from])
    note    10.8 15.5 Bench 100kg x 10                        # white number notes that stack line by line
  Full-screen cards (the frame behind blurs and darkens; parts split with |):
    stat    7.6  10   100KG | bench x 10                      # huge number that counts up, label under it
    vs      2.4  5    Light and quick | Big and heavy         # two panels slide in, VS badge
    ring    10   12.6 0.5 marathon goal                       # circular gauge filling to 50%
    list    12.8 15.4 Bench 100 x 10 | Sub-3 marathon | Both  # checklist, items tick in one by one
    cover   0.4                                               # cover frame time (default 0.5)

Captions and the hook text each get ONE fixed spot for the whole video, chosen from face tracking
so they are clear of his face in at least 95% of the video. No music: that's added in the app.
"""
import difflib, json, os, re, statistics, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autocut as ac

W, H = 1080, 1920
SAFE_L, SAFE_R = 90, 930          # off the right edge (the app's buttons sit there)
SAFE_X = (SAFE_L + SAFE_R) // 2
TWO_THIRDS = 1280                 # text stays in the top two-thirds (rule 8)
CAP_PREF, HOOK_PREF = 1230, 380   # preferred centre lines, moved only to keep his face clear
CLEAR = 0.95                      # captions and hook must be off his face this much of the time
BOX_Y, BOX_W, BOX_H = 130, 620, 440
CAP_SIZE, TEXT_SIZE = 70, 100
GREEN, RED, YELLOW = (46, 204, 113, 255), (231, 76, 60, 255), (255, 210, 63, 255)
FONT = '/System/Library/Fonts/HelveticaNeue.ttc'
FFMPEG, FFPROBE = ac.BIN + '/ffmpeg', ac.BIN + '/ffprobe'
GFX = ('bar', 'tick', 'cross', 'arrow')
TAKEOVER = ('stat', 'vs', 'ring', 'list')   # big full-screen cards over a blurred, darkened frame
ICON_SCALE, BAR_SCALE = 1.4, 1.06


# ---------- text ----------
def _font(size):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(FONT, size, index=1)          # Helvetica Neue Bold
    except OSError:
        return ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial Bold.ttf', size)


def wrap(text, size):
    f, lines, cur = _font(size), [], ''
    for w in text.split():
        t = (cur + ' ' + w).strip()
        if cur and f.getlength(t) > SAFE_R - SAFE_L:
            lines.append(cur); cur = w
        else:
            cur = t
    return lines + ([cur] if cur else [])


def block_h(text, size):
    return int(size * 1.18) * max(1, len(wrap(text, size)))


def _heavy(size):
    from PIL import ImageFont
    try:
        f = ImageFont.truetype('/System/Library/Fonts/SFNS.ttf', size)
        f.set_variation_by_name('Heavy')
        return f
    except Exception:
        return _font(size)


def text_png(text, path, size, cy, caps=False):
    """White bold text with a black edge, centred in the safe area, on a transparent 1080x1920.
    caps=True: ALL CAPS in a heavier font with a thicker outline (the aiden preset's captions)."""
    from PIL import Image, ImageDraw
    if caps:
        text = text.upper()
        while size > 50 and _heavy(size).getlength(text) > SAFE_R - SAFE_L:
            size -= 4
    lines, lh = ([text] if caps else wrap(text, size)), int(size * 1.18)
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d, f = ImageDraw.Draw(img), (_heavy(size) if caps else _font(size))
    top = cy - lh * len(lines) // 2
    for i, l in enumerate(lines):
        d.text((SAFE_X, top + i * lh), l, font=f, fill='white', anchor='ma',
               stroke_width=max(4, size // 10) if caps else max(3, size // 16), stroke_fill='black')
    img.save(path)


def story_captions(ws, min_show=0.26):
    """One word at a time, but a word never flashes: a short little word joins the next one ('to be', 'I was'),
    and every caption stays up at least `min_show` seconds (before the 1.1x)."""
    words = [w for w in ws if not re.fullmatch(r'\[.*\]|\(.*\)|\*.*\*', w['w'])]
    out, i = [], 0
    while i < len(words):
        a, text, j = words[i]['a'], words[i]['w'], i
        bare = re.sub(r'\W', '', text).lower()
        if j + 1 < len(words) and (bare in LITTLE or len(bare) <= 2) and words[j + 1]['a'] - a < min_show + 0.1:
            j += 1
            text += ' ' + words[j]['w']
        nxt = words[j + 1]['a'] if j + 1 < len(words) else words[j]['b'] + 0.3
        out.append((round(a, 3), round(max(nxt, a + min_show), 3), re.sub(r'[,.;:]+$', '', text)))
        i = j + 1
    for k in range(len(out) - 1):                                   # no overlaps after stretching short ones
        if out[k][1] > out[k + 1][0]:
            out[k] = (out[k][0], out[k + 1][0], out[k][2])
    merged = []
    for a, b, text in out:                                          # anything still too brief joins the next word
        if merged and merged[-1][1] - merged[-1][0] < 0.15 and len(merged[-1][2].split()) < 3:
            pa, pb, pt = merged.pop()
            a, text = pa, pt + ' ' + text
        merged.append((a, b, text))
    return merged


KEY_WORDS = {'worst', 'best', 'hate', 'hated', 'hating', 'love', 'loved', 'never', 'always', 'everything', 'nothing',
             'torture', 'snapped', 'panicking', 'proud', 'scared', 'quit', 'alone', 'first', 'last', 'huge', 'absolutely'}


def emphasis(video, ws, extra=()):
    """Which words to make big: numbers, his strong words, and words he hits noticeably harder than the words
    around them (loudness). Never two within 1.5s."""
    import numpy as np
    raw = subprocess.run([FFMPEG, '-v', 'error', '-i', video, '-vn', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'],
                         capture_output=True).stdout
    au = np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32)
    lv = []
    for w in ws:
        seg = au[int(w['a'] * 16000):int(max(w['b'], w['a'] + 0.05) * 16000)]
        lv.append(20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-6) if len(seg) else 0)
    picks, last = [], -9
    for i, w in enumerate(ws):
        bare = re.sub(r'[^\w]', '', w['w']).lower()
        if not bare or bare in LITTLE:
            continue
        near = [lv[j] for j in range(len(ws)) if j != i and abs(ws[j]['a'] - w['a']) < 2.5]
        z = (lv[i] - np.mean(near)) / (np.std(near) + 1e-6) if len(near) > 3 else 0
        strong = bare.isdigit() or bare in KEY_WORDS or bare in extra or (z > 1.4 and len(bare) > 3)
        if strong and w['a'] - last > 1.5:
            picks.append(w['a']); last = w['a']
    return picks


def story_text_png(text, path, size, cy, angle=0, quote=False, cx=SAFE_X, heavy=False):
    """Her caption look: lowercase as spoken, white semibold with a soft shadow, no heavy outline."""
    from PIL import Image, ImageDraw, ImageFilter
    f = _sfw(size, 'Heavy' if heavy else 'Semibold')
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    lines = wrap(text, size) if quote else [text]
    lh = int(size * 1.2)
    top = cy - lh * len(lines) // 2
    sh = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    ds, d = ImageDraw.Draw(sh), ImageDraw.Draw(img)
    for i, l in enumerate(lines):
        ds.text((cx + 2, top + i * lh + 3), l, font=f, fill=(0, 0, 0, 170), anchor='ma')
        d.text((cx, top + i * lh), l, font=f, fill='white', anchor='ma', stroke_width=1, stroke_fill=(0, 0, 0, 120))
    img = Image.alpha_composite(sh.filter(ImageFilter.GaussianBlur(4)), img)
    if angle:
        img = img.rotate(angle, center=(cx, cy), resample=Image.BICUBIC)
    img.save(path)


def build_png(parts, path, size=78, cy=H // 2):
    """Stacked lines that build up as they're said; a line wrapped in *stars* is the big emphasis line."""
    from PIL import Image, ImageDraw, ImageFilter
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    sh = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d, ds = ImageDraw.Draw(img), ImageDraw.Draw(sh)
    rows = [(p_.strip('*'), int(size * 1.5) if p_.startswith('*') else size) for p_ in parts]
    y = cy - sum(int(sz * 1.12) for _, sz in rows) // 2
    for text, sz in rows:
        f = _sfw(sz, 'Bold')
        ds.text((W // 2 + 2, y + 3), text, font=f, fill=(0, 0, 0, 170), anchor='ma')
        d.text((W // 2, y), text, font=f, fill='white', anchor='ma')
        y += int(sz * 1.12)
    Image.alpha_composite(sh.filter(ImageFilter.GaussianBlur(4)), img).save(path)


def label_png(text, path, fx, fy):
    """A tilted name label up and to the left of a face, with a short arrow pointing at it ('LULU', 'Lu x2')."""
    from PIL import Image, ImageDraw
    f = _sfw(66, 'Heavy')
    tw = f.getlength(text)
    lx, ly = max(80 + tw / 2, min(W - 200 - tw / 2, fx - 170)), max(170, fy - 330)
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    lab = Image.new('RGBA', (int(tw + 60), 110), (0, 0, 0, 0))
    ImageDraw.Draw(lab).text((30, 15), text, font=f, fill='white', stroke_width=3, stroke_fill=(0, 0, 0, 200))
    lab = lab.rotate(-22, expand=True, resample=Image.BICUBIC)
    img.alpha_composite(lab, (int(lx - lab.width / 2), int(ly - lab.height / 2)))
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = lx + tw * 0.25, ly + 55, fx - 40, fy - 150
    d.line([(x0, y0), (x1, y1)], fill='white', width=7)
    import math
    ang = math.atan2(y1 - y0, x1 - x0)
    for side in (2.6, -2.6):
        d.line([(x1, y1), (x1 - 34 * math.cos(ang + side * 0.25 - math.copysign(0, side)), y1 - 34 * math.sin(ang + side * 0.25))],
               fill='white', width=7)
    img.save(path)


def stamp_png(text, path):
    """A time/place stamp top-left: small white text on a dark translucent pill ('Feb 2025 · day one')."""
    from PIL import Image, ImageDraw
    f = _sfw(40, 'Semibold')
    tw = f.getlength(text)
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((70, 150, 70 + tw + 48, 220), 35, fill=(0, 0, 0, 150))
    d.text((94, 162), text, font=f, fill='white')
    img.save(path)


def label_box_png(text, path, top, size=50, max_w=780, cx=SAFE_X, weight='Semibold', radius=16):
    """A white rounded box with black text (his hook box and the stacking number notes). Returns its height."""
    from PIL import Image, ImageDraw, ImageFont
    try:
        f = ImageFont.truetype('/System/Library/Fonts/SFNS.ttf', size)
        f.set_variation_by_name(weight)
    except Exception:
        f = _font(size)
    words, lines, cur = text.split(), [], ''
    for w_ in words:
        t = (cur + ' ' + w_).strip()
        if cur and f.getlength(t) > max_w - 60:
            lines.append(cur); cur = w_
        else:
            cur = t
    lines += [cur] if cur else []
    lh = int(size * 1.25)
    bw = int(max(f.getlength(l) for l in lines) + 56)
    bh = lh * len(lines) + 30
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x0 = int(cx - bw / 2)
    d.rounded_rectangle((x0 + 3, top + 5, x0 + bw + 3, top + bh + 5), radius, fill=(0, 0, 0, 70))   # soft shadow
    d.rounded_rectangle((x0, top, x0 + bw, top + bh), radius, fill=(255, 255, 255, 255))
    for i, l in enumerate(lines):
        d.text((cx, top + 15 + i * lh), l, font=f, fill=(15, 15, 15), anchor='ma')
    img.save(path)
    return bh


PANEL_TOP, PANEL_H = 120, 600
DEFAULT_PRESET = 'aiden'   # his default look since 2026-12-10; `preset none` in a plan for the older look
SPEED = 1.1          # every video plays 1.1x (his rule, 2026-12-10); voice sped up without changing pitch


def _sfw(size, weight):
    from PIL import ImageFont
    try:
        f = ImageFont.truetype('/System/Library/Fonts/SFNS.ttf', size)
        f.set_variation_by_name(weight)
        return f
    except Exception:
        return _font(size)


def data_panel_png(path, big, small='', badge='', source=''):
    """His data panel: full-width white block over the top of the frame, a huge number, a small grey unit,
    an optional black badge ('top 1%') and a tiny grey source line."""
    from PIL import Image, ImageDraw
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((0, PANEL_TOP, W, PANEL_TOP + PANEL_H), fill='white')
    fb = _sfw(150, 'Bold')
    while fb.getlength(big) > W - 120 and fb.size > 70:
        fb = _sfw(fb.size - 10, 'Bold')
    y = PANEL_TOP + 70
    d.text((W // 2, y), big, font=fb, fill=(10, 10, 10), anchor='ma')
    y += int(fb.size * 1.08)
    if small:
        d.text((W // 2, y), small, font=_sfw(44, 'Regular'), fill=(110, 110, 110), anchor='ma')
        y += 70
    if badge:
        fbd = _sfw(64, 'Bold')
        bw = fbd.getlength(badge) + 50
        d.rectangle((W // 2 - bw / 2, y + 10, W // 2 + bw / 2, y + 100), fill=(10, 10, 10))
        d.text((W // 2, y + 18), badge, font=fbd, fill='white', anchor='ma')
    if source:
        d.text((W // 2, PANEL_TOP + PANEL_H - 50), source, font=_sfw(26, 'Regular'), fill=(150, 150, 150), anchor='ma')
    img.save(path)


def dots_panel_png(path, n, title=''):
    """'A room of 100': a white panel of n little people (or dots, when n is big) with one red one."""
    import math
    from PIL import Image, ImageDraw
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((0, PANEL_TOP, W, PANEL_TOP + PANEL_H), fill='white')
    if title:
        d.text((W // 2, PANEL_TOP + 24), title, font=_sfw(40, 'Semibold'), fill=(20, 20, 20), anchor='ma')
    cols = int(math.ceil(math.sqrt(n)))
    rows = int(math.ceil(n / cols))
    gx0, gy0, gw, gh = 140, PANEL_TOP + 90, W - 280, PANEL_H - 120
    cw, ch = gw / cols, gh / rows
    red = (rows // 2) * cols + cols // 3                            # one red, a bit left of centre
    for i in range(n):
        x, y = gx0 + (i % cols + 0.5) * cw, gy0 + (i // cols + 0.5) * ch
        col = (220, 40, 40) if i == red else (40, 40, 40)
        if cols <= 20:                                              # little people
            r = min(cw, ch) * 0.18
            d.ellipse((x - r, y - ch * 0.38, x + r, y - ch * 0.38 + 2 * r), fill=col)
            d.rounded_rectangle((x - r * 1.5, y - ch * 0.05, x + r * 1.5, y + ch * 0.36), int(r), fill=col)
        else:                                                       # a sea of dots
            r = max(1.2, min(cw, ch) * 0.32)
            if i == red:
                r = max(4, r * 3)
            d.ellipse((x - r, y - r, x + r, y + r), fill=col if i == red else (175, 175, 175))
    img.save(path)


def card_png(src, path, max_w, max_h):
    """An image as a rounded card with a white edge and a soft shadow (his receipt / logo / photo cards)."""
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    im = ImageOps.exif_transpose(Image.open(src)).convert('RGB')
    if im.height > im.width * 1.25:                                  # tall phone shots -> a chunky 4:5 card
        ch = int(im.width * 1.25)
        top = int((im.height - ch) * 0.3)
        im = im.crop((0, top, im.width, top + ch))
    im.thumbnail((max_w - 16, max_h - 16))
    w_, h_ = im.size
    pad = 26
    out = Image.new('RGBA', (w_ + 16 + pad * 2, h_ + 16 + pad * 2), (0, 0, 0, 0))
    sh = Image.new('RGBA', out.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((pad, pad + 8, pad + w_ + 16, pad + h_ + 24), 26, fill=(0, 0, 0, 110))
    out = Image.alpha_composite(out, sh.filter(ImageFilter.GaussianBlur(12)))
    ImageDraw.Draw(out).rounded_rectangle((pad, pad, pad + w_ + 16, pad + h_ + 16), 26, fill='white')
    mask = Image.new('L', (w_, h_), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w_ - 1, h_ - 1), 20, fill=255)
    out.paste(im, (pad + 8, pad + 8), mask)
    out.save(path)
    return out.size


LITTLE = {'the', 'a', 'an', 'to', 'of', 'and', 'in', 'on', 'for', 'with', 'my', 'your', 'at', 'is', 'i', 'that', 'but', 'or'}


def caption_groups(ws, per=4, gap=0.6, phrase=False):
    """Short caption lines (~4 words), breaking at sentence ends and pauses.
    phrase=True (aiden): 1-3 words, break at any punctuation, a long word stands alone, and a chunk never
    ends on a little word like 'the' or 'to' (it moves to the next chunk)."""
    groups, cur = [], []
    for w in ws:
        if re.fullmatch(r'\[.*\]|\(.*\)|\*.*\*', w['w']):
            continue
        bare = re.sub(r'\W', '', w['w'])
        if phrase and len(bare) >= 9 and cur:                       # long word: on its own
            groups.append(cur); cur = []
        if cur and (len(cur) >= per or w['a'] - cur[-1]['b'] > gap):
            if phrase and len(cur) > 1 and re.sub(r'\W', '', cur[-1]['w']).lower() in LITTLE:
                groups.append(cur[:-1]); cur = cur[-1:]
            else:
                groups.append(cur); cur = []
        cur.append(w)
        if re.search(r'[.?!]$', w['w']) or (phrase and (re.search(r'[,;:]$', w['w']) or len(bare) >= 9)):
            groups.append(cur); cur = []
    if cur:
        groups.append(cur)
    out = []
    for i, g in enumerate(groups):
        nxt = groups[i + 1][0]['a'] if i + 1 < len(groups) else None
        b = nxt if nxt is not None and nxt - g[-1]['b'] < gap else g[-1]['b'] + 0.15
        text = re.sub(r'[,.;:]+$', '', ' '.join(x['w'] for x in g)).strip()
        out.append((round(g[0]['a'], 3), round(b, 3), text))
    return out


# ---------- face tracking ----------
def face_track(video, fps=2):
    """His face box (1080x1920 coords, padded for hair and chin) twice a second, cached next to the video."""
    cache = video[:-4] + '.faces.json'
    if os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(video):
        return json.load(open(cache))
    import cv2, numpy as np
    w, h, _ = ac.probe(video)
    sw, sh = 270, 480
    vf = (f'fps={fps},scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh}' if h >= w else
          f'fps={fps},scale={sw}:-2,pad={sw}:{sh}:(ow-iw)/2:(oh-ih)/2')
    raw = subprocess.run([FFMPEG, '-v', 'error', '-i', video, '-vf', vf, '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
                         capture_output=True).stdout
    frames = np.frombuffer(raw[:len(raw) // (sw * sh) * sw * sh], np.uint8).reshape(-1, sh, sw)
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
    k, track = W / sw, []
    for i, fr in enumerate(frames):
        faces = cascade.detectMultiScale(fr, 1.1, 5, minSize=(30, 30))
        if len(faces) == 0:
            track.append([round(i / fps, 2)]); continue
        x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
        track.append([round(i / fps, 2), round((x - .15 * fw) * k), round((y - .35 * fh) * k),
                      round((x + 1.15 * fw) * k), round((y + 1.15 * fh) * k)])
    json.dump(track, open(cache, 'w'))
    return track


def clear_share(track, y, band):
    top, bot = y - band / 2, y + band / 2
    hits = sum(1 for s in track if len(s) > 1 and s[2] < bot and s[4] > top)
    return 1 - hits / max(1, len(track))


def place(track, pref, band, lo, hi=None):
    """One fixed centre line, as close to `pref` as possible, clear of his face >= 95% of the time."""
    hi = min(hi or TWO_THIRDS, TWO_THIRDS) - band // 2
    lo = max(lo, band // 2 + 40)
    best = None
    for y in sorted(range(lo, hi + 1, 10), key=lambda y: abs(y - min(pref, hi))):
        c = clear_share(track, y, band)
        if c >= CLEAR:
            return y, c
        if best is None or c > best[1]:
            best = (y, c)
    return best


def face_centre(track, s, e):
    pts = [((f[1] + f[3]) / 2, (f[2] + f[4]) / 2) for f in track if len(f) > 1 and s <= f[0] <= e]
    if not pts:
        return W / 2, H * 0.42
    return statistics.median(p[0] for p in pts), statistics.median(p[1] for p in pts)


# ---------- graphics ----------
# Four looks. Each video gets one (rotating by video, or set with `style` in the plan) so posts don't all look
# the same; `style mix` changes look per graphic. Entry motion and card backgrounds also rotate inside a video.
THEMES = {
    'hud':   dict(panel=(12, 14, 22, 175), border=(255, 255, 255, 46), text=(255, 255, 255, 255), sub=(255, 255, 255, 170),
                  accent=(61, 245, 255), accent2=(79, 124, 255), track=(255, 255, 255, 30), tickmark=(255, 255, 255, 60),
                  cap=(255, 255, 255, 255), on_accent=(255, 255, 255, 255), yes=(61, 255, 162), no=(255, 77, 109),
                  glow=1.0, sheen=1.0, brackets=True, radius=1.0),
    'clean': dict(panel=(250, 250, 248, 238), border=(0, 0, 0, 18), text=(18, 18, 18, 255), sub=(18, 18, 18, 140),
                  accent=(255, 92, 53), accent2=(255, 146, 72), track=(0, 0, 0, 20), tickmark=(0, 0, 0, 45),
                  cap=(255, 255, 255, 255), on_accent=(255, 255, 255, 255), yes=(22, 163, 74), no=(220, 38, 38),
                  glow=0.0, sheen=0.0, brackets=False, radius=1.0),
    'bold':  dict(panel=(255, 214, 10, 248), border=(0, 0, 0, 0), text=(12, 12, 12, 255), sub=(12, 12, 12, 170),
                  accent=(12, 12, 12), accent2=(60, 60, 60), track=(0, 0, 0, 38), tickmark=(0, 0, 0, 70),
                  cap=(255, 214, 10, 255), on_accent=(255, 214, 10, 255), yes=(12, 12, 12), no=(12, 12, 12),
                  glow=0.0, sheen=0.0, brackets=False, radius=0.3),
    'mono':  dict(panel=(0, 0, 0, 205), border=(255, 255, 255, 34), text=(255, 255, 255, 255), sub=(255, 255, 255, 150),
                  accent=(255, 255, 255), accent2=(170, 170, 170), track=(255, 255, 255, 34), tickmark=(255, 255, 255, 60),
                  cap=(255, 255, 255, 255), on_accent=(0, 0, 0, 255), yes=(255, 255, 255), no=(255, 255, 255),
                  glow=0.35, sheen=0.4, brackets=False, radius=0.6),
}
T = THEMES['hud']
MOTION = 'up'                                             # 'up' (fade + rise), 'pop' (scale in), 'side' (slide in)
MOTIONS = ('up', 'pop', 'side')
BACKDROPS = ('blur', 'dim', 'bw')                         # what happens to the frame behind a full-screen card
# Modern HUD look: frosted dark glass, thin light borders, electric gradients with glow, SF Pro / SF Mono,
# drawn at 2x and scaled down for clean edges. Every frame is rendered, so there's always subtle motion.
SS = 2                                                    # supersampling
SF, SF_MONO = '/System/Library/Fonts/SFNS.ttf', '/System/Library/Fonts/SFNSMono.ttf'


def _sf(size, weight='Bold', mono=False):
    from PIL import ImageFont
    try:
        f = ImageFont.truetype(SF_MONO if mono else SF, int(size * SS))
        f.set_variation_by_name(weight)
        return f
    except Exception:
        return _font(int(size * SS))


def ease(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def pop(x):
    """Overshoot then settle (0 -> ~1.1 -> 1) over x in 0..1."""
    x = min(1.0, max(0.0, x))
    return 1 + 2.7 * (x - 1) ** 3 + 1.7 * (x - 1) ** 2


def _glow(layer, radius, strength=1.0):
    """A soft halo of the layer's own colours, put under it."""
    from PIL import Image, ImageFilter, ImageChops
    strength *= T['glow']
    if strength <= 0:
        return layer
    halo = layer.filter(ImageFilter.GaussianBlur(radius * SS))
    if strength != 1.0:
        a = halo.getchannel('A').point(lambda v: min(255, int(v * strength)))
        halo.putalpha(a)
    return Image.alpha_composite(halo, layer)


def _glass(size, box, radius):
    """Panel in the current look, with a drop shadow, a thin border and (HUD) a faint top sheen."""
    from PIL import Image, ImageDraw, ImageFilter
    radius = int(radius * T['radius'])
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    sh = Image.new('RGBA', size, (0, 0, 0, 0))
    x0, y0, x1, y1 = box
    ImageDraw.Draw(sh).rounded_rectangle((x0, y0 + 10 * SS, x1, y1 + 10 * SS), radius, fill=(0, 0, 0, 120))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(14 * SS)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(box, radius, fill=T['panel'], outline=T['border'], width=int(1.5 * SS))
    # soft top sheen: white fading to nothing by the middle, clipped to the panel
    h = int(y1 - y0)
    fade = Image.new('L', (1, h)); fade.putdata([int(22 * T['sheen'] * max(0, 1 - y / (h * 0.55))) for y in range(h)])
    clip = Image.new('L', size, 0)
    ImageDraw.Draw(clip).rounded_rectangle((x0 + 2 * SS, y0 + 2 * SS, x1 - 2 * SS, y1 - 2 * SS), radius, fill=255)
    alpha = Image.new('L', size, 0); alpha.paste(fade.resize((int(x1 - x0), h)), (int(x0), int(y0)))
    from PIL import ImageChops
    sheen = Image.new('RGBA', size, (255, 255, 255, 0)); sheen.putalpha(ImageChops.multiply(alpha, clip))
    return Image.alpha_composite(img, sheen)


def _hgradient(w, h, c0, c1):
    from PIL import Image
    g = Image.new('RGBA', (w, h))
    px = [tuple(int(c0[i] + (c1[i] - c0[i]) * x / max(1, w - 1)) for i in range(3)) + (255,) for x in range(w)]
    row = Image.new('RGBA', (w, 1)); row.putdata(px)
    return row.resize((w, h))


def _spaced(d, xy, text, font, fill, spacing, anchor='l'):
    """Letter-spaced small caps labels (the HUD look)."""
    x, y = xy
    total = sum(font.getlength(c) for c in text) + spacing * (len(text) - 1)
    if anchor == 'c':
        x -= total / 2
    if anchor == 'r':
        x -= total
    for c in text:
        d.text((x, y), c, font=font, fill=fill)
        x += font.getlength(c) + spacing


def _finish_frame(img, enter, lift=26, scale=1.0):
    """Entry motion (MOTION: fade + rise, scale pop, or slide from the left), then scale down from 2x."""
    from PIL import Image
    if enter < 1:
        a = img.getchannel('A').point(lambda v: int(v * enter))
        img.putalpha(a)
        moved = Image.new('RGBA', img.size, (0, 0, 0, 0))
        if MOTION == 'pop':
            k = 0.86 + 0.14 * enter
            small = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
            moved.paste(small, ((img.width - small.width) // 2, (img.height - small.height) // 2))
        elif MOTION == 'side':
            moved.paste(img, (-int((1 - enter) * 90 * SS), 0))
        else:
            moved.paste(img, (0, int((1 - enter) * lift * SS)))
        img = moved
    return img.resize((int(img.width * scale / SS), int(img.height * scale / SS)), Image.LANCZOS)


def _bar_frame(t, frac, label):
    from PIL import Image, ImageDraw
    two = '->' in label
    W2, H2 = 880 * SS, (290 if two else 236) * SS
    pad = 36 * SS
    img = _glass((W2, H2), (pad // 2, pad // 2, W2 - pad // 2, H2 - pad // 2), 30 * SS)
    d = ImageDraw.Draw(img)
    x0, x1 = 66 * SS, W2 - 66 * SS
    p = frac * ease((t - 0.2) / 1.1)
    small, big, mono = _sf(19, 'Semibold'), _sf(46, 'Bold'), _sf(30, 'Semibold', mono=True)
    if two:
        a, b = [s.strip() for s in label.split('->', 1)]
        _spaced(d, (x0, 50 * SS), 'NOW', small, T['sub'], 3 * SS)
        _spaced(d, (x1, 50 * SS), 'TARGET', small, T['accent'] + (200,), 3 * SS, 'r')
        d.text((x0, 76 * SS), a, font=big, fill=T['text'])
        d.text((x1, 76 * SS), b, font=big, fill=T['accent'] + (255,), anchor='ra')
    else:
        d.text((x0, 56 * SS), label, font=big, fill=T['text'])
        d.text((x1, 60 * SS), f'{round(p * 100)}%', font=_sf(40, 'Bold', mono=True), fill=T['accent'] + (255,), anchor='ra')
    # track with faint segment ticks
    ty0, ty1 = (166 if two else 140) * SS, (190 if two else 164) * SS
    d.rounded_rectangle((x0, ty0, x1, ty1), 12 * SS, fill=T['track'])
    for i in range(1, 10):
        x = x0 + (x1 - x0) * i / 10
        d.line((x, ty1 + 12 * SS, x, ty1 + (20 if i == 5 else 16) * SS), fill=T['tickmark'], width=SS)
    fw = int((x1 - x0) * p)
    if fw > 24 * SS:
        fill = Image.new('RGBA', (W2, H2), (0, 0, 0, 0))
        grad = _hgradient(fw, ty1 - ty0, T['accent2'], T['accent'])
        mask = Image.new('L', (fw, ty1 - ty0), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, fw - 1, ty1 - ty0 - 1), 12 * SS, fill=255)
        # a light sweep travelling along the fill every 1.6s
        sx = int(((t % 1.6) / 1.6) * (fw + 160 * SS)) - 80 * SS
        sweep = Image.new('RGBA', (fw, ty1 - ty0), (0, 0, 0, 0))
        ImageDraw.Draw(sweep).polygon([(sx, 0), (sx + 46 * SS, 0), (sx + 26 * SS, ty1 - ty0), (sx - 20 * SS, ty1 - ty0)],
                                      fill=(255, 255, 255, 90))
        grad = Image.alpha_composite(grad, sweep)
        fill.paste(grad, (x0, ty0), mask)
        pulse = 1.1 + 0.25 * __import__('math').sin(t * 4)
        fill = _glow(fill, 12, pulse * 1.3)
        img = Image.alpha_composite(img, fill)
        cap = Image.new('RGBA', (W2, H2), (0, 0, 0, 0))
        cx, cy = x0 + fw - 12 * SS, (ty0 + ty1) // 2
        ImageDraw.Draw(cap).ellipse((cx - 13 * SS, cy - 13 * SS, cx + 13 * SS, cy + 13 * SS), fill=T['cap'])
        img = Image.alpha_composite(img, _glow(cap, 10, 1.6))
    d = ImageDraw.Draw(img)
    if two:
        d.text((x1, 220 * SS), f'{round(p * 100)}%', font=mono, fill=T['sub'], anchor='ra')
    return _finish_frame(img, ease(t / 0.35), scale=BAR_SCALE)


def _icon_frame(kind, t):
    import math
    from PIL import Image, ImageDraw
    S2 = 260 * SS
    c = S2 / 2
    col = T['yes'] if kind == 'tick' else T['no'] if kind == 'cross' else T['accent']
    s = pop(t / 0.4)
    img = Image.new('RGBA', (S2, S2), (0, 0, 0, 0))
    r = 92 * SS * s
    if kind in ('tick', 'cross') and r < 8 * SS:              # first frames of the pop: nothing visible yet
        return _finish_frame(img, 1, scale=ICON_SCALE)
    if kind in ('tick', 'cross'):
        panel = _glass((S2, S2), (int(c - r), int(c - r), int(c + r), int(c + r)), int(r))
        img = Image.alpha_composite(img, panel)
        ring = Image.new('RGBA', (S2, S2), (0, 0, 0, 0))
        rd = ImageDraw.Draw(ring)
        sweep = 360 * ease((t - 0.1) / 0.5)
        rr = r - 7 * SS
        ImageDraw.Draw(img).ellipse((c - rr, c - rr, c + rr, c + rr), outline=T['track'], width=int(6 * SS))
        rd.arc((c - rr, c - rr, c + rr, c + rr), -90, -90 + sweep, fill=col + (255,), width=int(6 * SS))
        q = ease((t - 0.35) / 0.35)
        lw = int(15 * SS * s)
        if kind == 'tick':
            pts = [(c - .42 * r, c + .02 * r), (c - .1 * r, c + .34 * r), (c + .46 * r, c - .32 * r)]
            l1 = math.dist(pts[0], pts[1]); l2 = math.dist(pts[1], pts[2]); L = (l1 + l2) * q
            if L > 0:
                if L <= l1:
                    e = (pts[0][0] + (pts[1][0] - pts[0][0]) * L / l1, pts[0][1] + (pts[1][1] - pts[0][1]) * L / l1)
                    rd.line([pts[0], e], fill=col + (255,), width=lw, joint='curve')
                else:
                    k = (L - l1) / l2
                    e = (pts[1][0] + (pts[2][0] - pts[1][0]) * k, pts[1][1] + (pts[2][1] - pts[1][1]) * k)
                    rd.line([pts[0], pts[1], e], fill=col + (255,), width=lw, joint='curve')
        else:
            o = .34 * r
            for i, (a, b) in enumerate((((c - o, c - o), (c + o, c + o)), ((c + o, c - o), (c - o, c + o)))):
                k = ease((q - i * 0.4) / 0.6)
                if k > 0:
                    rd.line([a, (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)], fill=col + (255,), width=lw)
        pulse = 1.2 + 0.3 * math.sin(t * 4)
        img = Image.alpha_composite(img, _glow(ring, 8, pulse))
    else:   # arrow: two stacked chevrons cascading downward, bobbing, with glow
        layer = Image.new('RGBA', (S2, S2), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        bob = 9 * SS * math.sin(t * 5)
        for i in range(2):
            y = c - 36 * SS + i * 50 * SS + bob
            a = int(255 * (0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * 5 - i * 1.2))))
            w = 62 * SS * s
            ld.line([(c - w, y - 24 * SS), (c, y + 26 * SS), (c + w, y - 24 * SS)],
                    fill=col + (a,), width=int(16 * SS), joint='curve')
        img = Image.alpha_composite(img, _glow(layer, 10, 1.5))
    return _finish_frame(img, ease(t / 0.25), lift=14, scale=ICON_SCALE)


def _grad_text(text, font, c0, c1):
    """Text filled with a top-to-bottom gradient (RGBA image the size of the text)."""
    from PIL import Image, ImageDraw
    l, t, r, b = font.getbbox(text)
    w, h = max(1, r - l), max(1, b - t)
    mask = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mask).text((-l, -t), text, font=font, fill=255)
    g = Image.new('RGBA', (1, h))
    g.putdata([tuple(int(c0[i] + (c1[i] - c0[i]) * y / max(1, h - 1)) for i in range(3)) + (255,) for y in range(h)])
    g = g.resize((w, h))
    g.putalpha(mask)
    return g


def _brackets(img, box, col, L=40, w=4):
    """HUD corner brackets just outside a panel."""
    from PIL import ImageDraw
    if not T['brackets']:
        return
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    L, w, o = L * SS, int(w * SS), 10 * SS
    for (x, y, sx, sy) in ((x0 - o, y0 - o, 1, 1), (x1 + o, y0 - o, -1, 1), (x0 - o, y1 + o, 1, -1), (x1 + o, y1 + o, -1, -1)):
        d.line([(x, y + sy * L), (x, y), (x + sx * L, y)], fill=col, width=w, joint='curve')


def _fit(text, weight, size, max_w):
    f = _sf(size, weight)
    while f.getlength(text) > max_w and size > 30:
        size -= 6
        f = _sf(size, weight)
    return f


def _count(value, k):
    """'100KG' counts up 0 -> 100 as k goes 0 -> 1. Times like 3:15 don't count (they appear whole)."""
    m = re.match(r'^(\D*)(\d+(?:\.\d+)?)(.*)$', value)
    if not m or ':' in value or k >= 1:
        return value
    num = m.group(2)
    dec = len(num.split('.')[1]) if '.' in num else 0
    return f'{m.group(1)}{float(num) * k:.{dec}f}{m.group(3)}'


def _stat_frame(t, value, label):
    from PIL import Image, ImageDraw
    W2, H2 = 960 * SS, 560 * SS
    box = (40 * SS, 40 * SS, W2 - 40 * SS, H2 - 40 * SS)
    img = _glass((W2, H2), box, 40 * SS)
    _brackets(img, box, T['accent'] + (int(200 * ease((t - 0.2) / 0.4)),))
    shown = _count(value, ease((t - 0.15) / 0.9))
    font = _fit(value, 'Black', 230, W2 - 160 * SS)
    txt = _grad_text(shown, font, T['text'][:3], T['accent'])
    layer = Image.new('RGBA', (W2, H2), (0, 0, 0, 0))
    layer.alpha_composite(txt, ((W2 - txt.width) // 2, int(H2 * 0.47 - txt.height / 2)))
    img = Image.alpha_composite(img, _glow(layer, 16, 0.9 + 0.2 * __import__('math').sin(t * 4)))
    d = ImageDraw.Draw(img)
    f = _sf(36, 'Bold')
    lab = label.upper()
    sp = 6 * SS
    lw = sum(f.getlength(c) for c in lab) + sp * (len(lab) - 1)
    _spaced(d, ((W2 - lw) / 2, H2 - 150 * SS), lab, f, T['sub'], sp)
    if t < 0.7:                                                   # scan line sweeping down once
        y = box[1] + (box[3] - box[1]) * ease(t / 0.7)
        scan = Image.new('RGBA', (W2, H2), (0, 0, 0, 0))
        ImageDraw.Draw(scan).line([(box[0] + 20 * SS, y), (box[2] - 20 * SS, y)], fill=T['accent'] + (170,), width=3 * SS)
        img = Image.alpha_composite(img, _glow(scan, 6, 1.4))
    return _finish_frame(img, ease(t / 0.3), lift=40)


def _wrap_sf(text, font, max_w):
    lines, cur = [], ''
    for w in text.split():
        t = (cur + ' ' + w).strip()
        if cur and font.getlength(t) > max_w:
            lines.append(cur); cur = w
        else:
            cur = t
    return lines + ([cur] if cur else [])


def _vs_frame(t, left, right):
    import math
    from PIL import Image, ImageDraw
    W2, H2 = 1000 * SS, 620 * SS
    img = Image.new('RGBA', (W2, H2), (0, 0, 0, 0))
    k = ease(t / 0.45)
    pw = 440 * SS
    for side, text, col in ((-1, left, T['text'][:3]), (1, right, T['accent'])):
        off = int((1 - k) * 260 * SS) * side
        x0 = (20 * SS if side < 0 else W2 - 20 * SS - pw) + off
        box = (x0, 60 * SS, x0 + pw, H2 - 60 * SS)
        panel = _glass((W2, H2), box, 36 * SS)
        d = ImageDraw.Draw(panel)
        f = _fit(max(text.split(), key=len), 'Heavy', 92, pw - 70 * SS)
        lines = _wrap_sf(text.upper(), f, pw - 80 * SS)
        lh = f.size * 1.08
        y = (H2 - lh * len(lines)) / 2
        for ln in lines:
            d.text((x0 + pw / 2, y), ln, font=f, fill=col + (255,), anchor='ma')
            y += lh
        img = Image.alpha_composite(img, panel)
    s = pop((t - 0.3) / 0.4)
    if s > 0.05:
        r = 78 * SS * s
        c = (W2 / 2, H2 / 2)
        badge = Image.new('RGBA', (W2, H2), (0, 0, 0, 0))
        bd = ImageDraw.Draw(badge)
        bd.ellipse((c[0] - r, c[1] - r, c[0] + r, c[1] + r), fill=T['accent2'] + (255,), outline=T['accent'] + (255,), width=int(5 * SS))
        bd.text(c, 'VS', font=_sf(62 * s, 'Black'), fill=T['on_accent'], anchor='mm')
        img = Image.alpha_composite(img, _glow(badge, 16, 1.2 + 0.3 * math.sin(t * 5)))
    return _finish_frame(img, ease(t / 0.2), lift=0)


def _ring_frame(t, frac, label):
    import math
    from PIL import Image, ImageDraw
    W2, H2 = 600 * SS, 680 * SS
    box = (30 * SS, 30 * SS, W2 - 30 * SS, H2 - 30 * SS)
    img = _glass((W2, H2), box, 48 * SS)
    _brackets(img, box, T['accent'] + (180,), L=34)
    c, r = (W2 / 2, 300 * SS), 190 * SS
    d = ImageDraw.Draw(img)
    d.ellipse((c[0] - r, c[1] - r, c[0] + r, c[1] + r), outline=T['track'], width=int(24 * SS))
    for i in range(60):                                           # fine outer tick marks
        a = math.radians(i * 6 - 90)
        r0, r1 = r + 26 * SS, r + (38 if i % 5 == 0 else 32) * SS
        d.line([(c[0] + r0 * math.cos(a), c[1] + r0 * math.sin(a)), (c[0] + r1 * math.cos(a), c[1] + r1 * math.sin(a))],
               fill=T['tickmark'] if i % 5 == 0 else T['track'], width=SS)
    p = frac * ease((t - 0.15) / 1.2)
    arc = Image.new('RGBA', (W2, H2), (0, 0, 0, 0))
    ad = ImageDraw.Draw(arc)
    if p > 0.005:
        ad.arc((c[0] - r, c[1] - r, c[0] + r, c[1] + r), -90, -90 + 360 * p, fill=T['accent'] + (255,), width=int(24 * SS))
        a = math.radians(-90 + 360 * p)
        ex, ey = c[0] + r * math.cos(a), c[1] + r * math.sin(a)
        ad.ellipse((ex - 16 * SS, ey - 16 * SS, ex + 16 * SS, ey + 16 * SS), fill=T['text'])
    img = Image.alpha_composite(img, _glow(arc, 14, 1.3 + 0.3 * math.sin(t * 4)))
    d = ImageDraw.Draw(img)
    d.text(c, f'{round(p * 100)}%', font=_sf(112, 'Bold', mono=True), fill=T['text'], anchor='mm')
    f = _sf(28, 'Semibold')
    lab = label.upper()
    sp = 5 * SS
    lw = sum(f.getlength(ch) for ch in lab) + sp * (len(lab) - 1)
    _spaced(d, ((W2 - lw) / 2, H2 - 120 * SS), lab, f, T['sub'], sp)
    return _finish_frame(img, ease(t / 0.3), lift=40, scale=1.3)


def _list_frame(t, items):
    import math
    from PIL import Image, ImageDraw
    row = 156 * SS
    W2, H2 = 980 * SS, int(120 * SS + row * len(items))
    box = (30 * SS, 30 * SS, W2 - 30 * SS, H2 - 30 * SS)
    img = _glass((W2, H2), box, 40 * SS)
    f = _fit(max(items, key=len), 'Bold', 70, W2 - 260 * SS)
    for i, item in enumerate(items):
        ti = t - (0.3 + i * 0.5)
        k = ease(ti / 0.35)
        if k <= 0:
            continue
        layer = Image.new('RGBA', (W2, H2), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        y = 80 * SS + i * row
        x = 90 * SS - int((1 - k) * 50 * SS)
        cr, cc = 40 * SS, (x + 40 * SS, y + 40 * SS)
        ld.ellipse((cc[0] - cr, cc[1] - cr, cc[0] + cr, cc[1] + cr), outline=T['track'], width=int(4 * SS))
        sw = 360 * ease((ti - 0.1) / 0.3)
        if sw > 0:
            ld.arc((cc[0] - cr, cc[1] - cr, cc[0] + cr, cc[1] + cr), -90, -90 + sw, fill=T['yes'] + (255,), width=int(5 * SS))
        q = ease((ti - 0.3) / 0.25)
        if q > 0:
            pts = [(cc[0] - 17 * SS, cc[1] + 1 * SS), (cc[0] - 4 * SS, cc[1] + 15 * SS), (cc[0] + 20 * SS, cc[1] - 13 * SS)]
            n = pts[:2] + [(pts[1][0] + (pts[2][0] - pts[1][0]) * q, pts[1][1] + (pts[2][1] - pts[1][1]) * q)]
            ld.line(n, fill=T['yes'] + (255,), width=int(8 * SS), joint='curve')
        ld.text((x + 115 * SS, cc[1]), item, font=f, fill=T['text'], anchor='lm')
        layer = _glow(layer, 6, 0.6)
        a = layer.getchannel('A').point(lambda v: int(v * k))
        layer.putalpha(a)
        img = Image.alpha_composite(img, layer)
    return _finish_frame(img, ease(t / 0.3), lift=40)


def render_gfx(kind, arg, folder, dur):
    """Render every frame of the graphic (so the glow, sweep and bob keep moving); exits fade in ffmpeg."""
    os.makedirs(folder, exist_ok=True)
    n = max(1, int(round(dur * 30)))
    for i in range(n):
        t = i / 30
        img = (_bar_frame(t, *arg) if kind == 'bar' else _stat_frame(t, *arg) if kind == 'stat' else
               _vs_frame(t, *arg) if kind == 'vs' else _ring_frame(t, *arg) if kind == 'ring' else
               _list_frame(t, arg) if kind == 'list' else _icon_frame(kind, t))
        img.save(os.path.join(folder, f'{i:03}.png'))
    return img.size


# ---------- plan ----------
def read_plan(path):
    plan = {'text': [], 'pushin': [], 'reframe': [], 'box': [], 'nocaps': [], 'gfx': [], 'cover': 0.5,
            'cutaround': None, 'style': None, 'preset': DEFAULT_PRESET, 'hookbox': [], 'note': [], 'card': [],
            'panel': [], 'dots': [], 'split': [], 'speed': SPEED, 'label': [], 'quote': [], 'stamp': [],
            'emph': set(), 'build': []}
    if not path:
        return plan
    for line in open(path):
        line = line.split('#')[0].strip()
        if not line:
            continue
        kind, *p = line.split()
        if kind == 'text':
            plan['text'].append((float(p[0]), float(p[1]), ' '.join(p[2:])))
        elif kind in ('pushin', 'reframe'):
            plan[kind].append((float(p[0]), float(p[1]),
                               float(p[2]) if len(p) > 2 else (0.08 if kind == 'pushin' else 1.15)))
        elif kind == 'box':
            f = p[2] if os.path.isabs(p[2]) else os.path.join(ac.ROOT, p[2])
            if not os.path.exists(f):
                sys.exit('Missing box file: ' + p[2])
            plan['box'].append((float(p[0]), float(p[1]), f, float(p[3]) if len(p) > 3 else 0.0))
        elif kind == 'preset':
            name_ = {'tahlia': 'story'}.get(p[0], p[0])        # styles answer to the creator's name too
            if name_ not in ('aiden', 'story', 'none'):
                sys.exit('Unknown preset: ' + p[0] + ' (presets: aiden, tahlia/story, none)')
            plan['preset'] = None if name_ == 'none' else name_
        elif kind in ('hookbox', 'note'):
            plan[kind].append((float(p[0]), float(p[1]), ' '.join(p[2:])))
        elif kind == 'panel':                     # panel S E $700,000 | a year | top 1%@40.7 | IRS, tax year 2023
            parts = [x.strip() for x in ' '.join(p[2:]).split('|')] + ['', '', '']
            badge, bt = (parts[2].rsplit('@', 1) + [None])[:2] if '@' in parts[2] else (parts[2], None)
            plan['panel'].append((float(p[0]), float(p[1]), parts[0], parts[1], badge, float(bt) if bt else None, parts[3]))
        elif kind == 'dots':                      # dots S E 100 | A room of 100
            parts = [x.strip() for x in ' '.join(p[2:]).split('|')] + ['']
            plan['dots'].append((float(p[0]), float(p[1]), int(parts[0]), parts[1]))
        elif kind == 'split':                     # split S E file [from]: footage fills the top half, him below
            f = p[2] if os.path.isabs(p[2]) else os.path.join(ac.ROOT, p[2])
            if not os.path.exists(f):
                sys.exit('Missing split file: ' + p[2])
            plan['split'].append((float(p[0]), float(p[1]), f, float(p[3]) if len(p) > 3 else 0.0))
        elif kind == 'card':
            f = p[2] if os.path.isabs(p[2]) else os.path.join(ac.ROOT, p[2])
            if not os.path.exists(f):
                sys.exit('Missing card file: ' + p[2])
            pos = next((x for x in p[3:] if x in ('left', 'right', 'center')), 'center')
            frm = next((float(x) for x in p[3:] if re.fullmatch(r'[\d.]+', x)), 0.0)
            plan['card'].append((float(p[0]), float(p[1]), f, pos, frm))
        elif kind == 'nocaps':
            plan['nocaps'].append((float(p[0]), float(p[1])))
        elif kind in ('label', 'quote', 'stamp'):  # story preset: name labels, quotes, time/place stamps
            plan[kind].append((float(p[0]), float(p[1]), ' '.join(p[2:])))
            if kind == 'quote':
                plan['nocaps'].append((float(p[0]), float(p[1])))
        elif kind == 'build':                     # build S E how the | *f*ck* | am I | already 22?
            plan['build'].append((float(p[0]), float(p[1]), [x.strip() for x in ' '.join(p[2:]).split('|')]))
            plan['nocaps'].append((float(p[0]), float(p[1])))
        elif kind == 'emph':                      # emph really,both : these words show in CAPS in the captions
            plan['emph'] |= {w.strip().lower() for w in ' '.join(p).split(',') if w.strip()}
        elif kind == 'speed':                     # whole video faster (default SPEED); 1.0 = normal
            plan['speed'] = float(p[0])
        elif kind == 'cover':
            plan['cover'] = float(p[0])
        elif kind == 'bar':
            plan['gfx'].append(('bar', float(p[0]), float(p[1]), (float(p[2]), ' '.join(p[3:])), None))
        elif kind == 'cutaround':
            plan['cutaround'] = (float(p[0]) if p else 1.5, float(p[1]) if len(p) > 1 else 2.8)
        elif kind == 'style':
            if p[0] not in tuple(THEMES) + ('mix',):
                sys.exit(f'Unknown style {p[0]}: use one of {", ".join(THEMES)} or mix')
            plan['style'] = p[0]
        elif kind in TAKEOVER:
            s0, e0, rest = float(p[0]), float(p[1]), ' '.join(p[2:])
            parts = [x.strip() for x in rest.split('|')]
            if kind == 'stat':
                arg = (parts[0], parts[1] if len(parts) > 1 else '')
            elif kind == 'vs':
                arg = (parts[0], parts[1] if len(parts) > 1 else '')
            elif kind == 'ring':
                arg = (float(parts[0].split()[0]), ' '.join(parts[0].split()[1:]) or (parts[1] if len(parts) > 1 else ''))
            else:
                arg = parts
            plan['gfx'].append((kind, s0, e0, arg, None))
        elif kind in GFX:
            xy = (float(p[2]), float(p[3])) if len(p) > 3 else None
            plan['gfx'].append((kind, float(p[0]), float(p[1]), None, xy))
        else:
            sys.exit('Unknown finish line: ' + line)
    if len(plan['pushin']) > 1:
        sys.exit('Rule 7: one push-in at most.')
    return plan


def names(video):
    base = re.sub(r'(_broll|_final)?\.mp4$', '', video)
    if base.endswith('_final'):
        base = base[:-6]
    if not base.endswith('_cut'):
        base += '_cut'
    name = os.path.basename(base)[:-4]
    return base, name


# ---------- cut-around framing ----------
CYCLE = [(1.0, 0), (1.22, -1), (1.1, 1), (1.34, 0), (1.0, 0), (1.18, 1), (1.28, -1), (1.12, 0)]
# aiden: hard jump cuts between three framings of the same shot (wide, medium, close), no sideways shifts
AIDEN_CYCLE = [(1.0, 0), (1.3, 0), (1.0, 0), (1.55, 0), (1.3, 0), (1.0, 0), (1.55, 0)]


def cut_points(ws, total, lo, hi):
    """Framing cuts on word starts: at a natural break once `lo` seconds have passed, or forced at `hi`."""
    pts, last = [], 0.0
    for i, w in enumerate(ws):
        t = w['a']
        if t < 0.3 or t > total - 0.6 or t - last < lo:
            continue
        prev = ws[i - 1] if i else None
        natural = prev is not None and (t - prev['b'] > 0.06 or re.search(r'[,.?!]$', prev['w']))
        if natural or t - last >= hi:
            pts.append(round(max(0.0, t - 0.03), 3)); last = t
    return pts


def lift(track, a, b, fy, z, limit=CAP_PREF - 70):
    """How far to move the frame up so the zoomed face still ends above the caption line."""
    bots = sorted(f[4] for f in track if len(f) > 1 and a <= f[0] <= b)
    if not bots:
        return 0
    fb = bots[int(len(bots) * 0.9)]
    return max(0, fy + (fb - fy) * z - limit)


def framing(plan, ws, track, total):
    """(start, end, zoom expr, zoom at t fn, face x, face y, x offset) for every zoomed stretch. Later entries win."""
    segs, pts = [], []
    if plan['cutaround']:
        pts = cut_points(ws, total, *plan['cutaround'])
        forced = sorted(set(round(t, 3) for t in plan.get('_forced', []) if 0.4 < t < total - 0.4))
        for t in forced:                                             # overlays leave on a cut (aiden)
            if all(abs(t - q) > 0.6 for q in pts):
                pts.append(t)
        pts.sort()
        cyc = AIDEN_CYCLE if plan.get('preset') == 'aiden' else CYCLE
        bounds = [0.0] + pts + [total]
        for i, (a, b) in enumerate(zip(bounds, bounds[1:])):
            z, xo = cyc[i % len(cyc)]
            if z != 1.0:
                fx, fy = face_centre(track, a, b)
                segs.append((a, b, str(z), (lambda t, z=z: z), fx, fy, xo * 55, lift(track, a, b, fy, z)))
    for s, e, z in plan['pushin']:
        fx, fy = face_centre(track, s, e)
        segs.append((s, e, f'(1+{z}*(t-{s})/({e}-{s}))', (lambda t, s=s, e=e, z=z: 1 + z * (t - s) / (e - s)), fx, fy, 0,
                     lift(track, s, e, fy, 1 + z)))
    for s, e, z in plan['reframe']:
        fx, fy = face_centre(track, s, e)
        segs.append((s, e, str(z), (lambda t, z=z: z), fx, fy, 0, lift(track, s, e, fy, z)))
    return segs, pts


def zoomed_track(track, segs):
    """Face boxes as they'll appear after the zooms (zoom is anchored on his face, plus the x offset)."""
    out = []
    for f in track:
        seg = next((g for g in reversed(segs) if g[0] <= f[0] <= g[1]), None)
        if len(f) == 1 or not seg:
            out.append(f); continue
        z, fx, fy, xo, yo = seg[3](f[0]), seg[4], seg[5], seg[6], seg[7]
        out.append([f[0], fx + (f[1] - fx) * z - xo, fy + (f[2] - fy) * z - yo,
                    fx + (f[3] - fx) * z - xo, fy + (f[4] - fy) * z - yo])
    return out


# ---------- finish ----------
def finish(video, plan_path=None):
    base, name = names(video)
    words_path = base + '.words.json'
    if not os.path.exists(words_path):
        sys.exit('No word timings at ' + words_path + ' (run cut first).')
    plan = read_plan(plan_path)
    total = ac.duration(video)
    tmp = tempfile.mkdtemp(prefix='finish_')
    raw_track = face_track(video)
    ws = [w for w in json.load(open(words_path)) if not re.fullmatch(r'\[.*\]|\(.*\)|\*.*\*', w['w'])]
    if plan['preset'] == 'aiden':
        starts = [w['a'] for w in ws]
        def snap(t):                     # his edits land ~40ms before the word they belong to
            near = min(starts, key=lambda a: abs(a - t)) if starts else t
            return round(max(0.0, near - 0.04), 3) if abs(near - t) < 0.35 else t
        for key in ('card', 'note', 'panel', 'dots', 'split'):
            plan[key] = [(snap(x[0]), snap(x[1])) + tuple(x[2:]) for x in plan[key]]
        plan['hookbox'] = [(x[0], snap(x[1])) + tuple(x[2:]) for x in plan['hookbox']]
        if not plan['cutaround']:
            plan['cutaround'] = (1.4, 3.0)                          # his jump cuts: every 1.6-2.9s
        plan['_forced'] = [x[1] for key in ('card', 'panel', 'dots', 'split', 'hookbox') for x in plan[key]]
    if plan['preset'] == 'story' and not plan['cutaround']:
        plan['cutaround'] = (1.5, 2.6)      # talking stretches keep moving (rule 4) without forcing b-roll (rule G0)
    segs, cuts = framing(plan, ws, raw_track, total)
    track = zoomed_track(raw_track, segs)

    # One fixed spot each for captions and on-screen text, clear of his face.
    aiden = plan['preset'] == 'aiden'
    story = plan['preset'] == 'story'
    cap_size = 72 if aiden else 76 if story else CAP_SIZE
    caps = (story_captions(ws) if story else
            [c for c in caption_groups(ws, per=3 if aiden else 4, phrase=aiden)
            if not any(a <= (c[0] + c[1]) / 2 <= b for a, b in plan['nocaps'])])
    loud_words = []
    if story:
        caps = [c for c in caps if not any(a <= (c[0] + c[1]) / 2 <= b for a, b in plan['nocaps'])]
        loud_words = emphasis(video, ws, plan['emph'])
    cap_band = int(cap_size * 1.18) if aiden else max([block_h(t, cap_size) for _, _, t in caps] or [int(cap_size * 1.18)])
    cap_y, cap_clear = place(track, CAP_PREF, cap_band, 600)
    txt_band = max([block_h(t, TEXT_SIZE) for _, _, t in plan['text']] or [int(TEXT_SIZE * 1.18)])
    shown = [f for f in track if any(a <= f[0] <= b for a, b, _ in plan['text'])] or track
    hook_y, hook_clear = place(shown, HOOK_PREF, txt_band, 150)   # judged only while the text is on screen
    tops = sorted(f[2] for f in track if len(f) > 1)
    face_top = tops[len(tops) // 20] if tops else H
    box_h = int(min(BOX_H, max(220, face_top - 30 - BOX_Y)))

    # Captions -> one image track (concat of PNGs with durations; blanks fill the gaps).
    blank = os.path.join(tmp, 'blank.png')
    text_png('', blank, 10, 0)
    lines, t = [], 0.0
    for i, (a, b, text) in enumerate(caps):
        a, b = max(a, t), min(b, total)
        if b <= a:
            continue
        if a > t:
            lines += [f"file '{blank}'", f'duration {a - t:.3f}']
        png = os.path.join(tmp, f'cap{i:03}.png')
        if story:                        # her captions: lowercase, light, placed wherever the shot is clear
            # his call (2026-12-10): one word at a time, dead centre of the screen
            big = any(a - 0.02 <= x < b - 0.01 for x in loud_words) or \
                any(re.sub(r'\W', '', w_).lower() in plan['emph'] for w_ in text.split())
            story_text_png(text.upper() if big else text, png, int(cap_size * 1.45) if big else cap_size, H // 2,
                           cx=W // 2, heavy=big)
        else:
            text_png(text, png, cap_size, cap_y, caps=aiden)
        lines += [f"file '{png}'", f'duration {b - a:.3f}']
        t = b
    lines += [f"file '{blank}'", f'duration {max(0.04, total - t):.3f}', f"file '{blank}'"]
    cap_list = os.path.join(tmp, 'caps.txt')
    open(cap_list, 'w').write('\n'.join(lines) + '\n')

    w, h, _ = ac.probe(video)
    cmd = [FFMPEG, '-v', 'error', '-y', '-i', video]
    chain = [ac.fill_9x16('0:v', 'base', w > h)]
    prev = 'base'

    # Cut-around framing, reframes and the push-in. Zoom is anchored on his face so it stays where it was.
    if segs:
        zx, cx, cy, xo, yo = '1', '0', '0', '0', '0'
        for a, b, zexpr, _, fx, fy, off, up in segs:
            cond = f'between(t,{a},{b})'
            zx, cx, cy, xo, yo = (f'if({cond},{zexpr},{zx})', f'if({cond},{fx:.0f},{cx})', f'if({cond},{fy:.0f},{cy})',
                                  f'if({cond},{off:.0f},{xo})', f'if({cond},{up:.0f},{yo})')
        chain.append(f"[{prev}]scale=w='2*trunc({W}*{zx}/2)':h='2*trunc({H}*{zx}/2)':eval=frame,"
                     f"crop={W}:{H}:x='max(0,min(iw-{W},({cx})*(iw/{W}-1)+({xo})))':"
                     f"y='max(0,min(ih-{H},({cy})*(ih/{H}-1)+({yo})))',setsar=1[zm]")
        prev = 'zm'

    k = 1
    for s, e, f, frm in plan['box']:                                # PiP boxes, top third, off his face
        dur = e - s
        bw, bh = BOX_W - 12, box_h - 12
        if f.lower().endswith(ac.IMAGE_EXT):
            cmd += ['-loop', '1', '-framerate', '30', '-t', str(dur), '-i', f]
            fit = (f"scale={int(bw * 1.08)}:{int(bh * 1.08)}:force_original_aspect_ratio=decrease,"
                   f"crop='trunc(iw/1.08/2)*2':'trunc(ih/1.08/2)*2':x='(iw-ow)*t/{dur}':y='(ih-oh)/2'")
        else:
            cmd += ['-ss', str(frm), '-t', str(dur), '-i', f]
            fit = f"scale={bw}:{bh}:force_original_aspect_ratio=decrease,scale='trunc(iw/2)*2':'trunc(ih/2)*2'"
        chain.append(f"[{k}:v]{fit},pad=iw+12:ih+12:6:6:white,fps=30,setpts=PTS-STARTPTS+{s}/TB[b{k}]")
        chain.append(f"[{prev}][b{k}]overlay=x={SAFE_X}-w/2:y={BOX_Y}:eof_action=pass:"
                     f"enable='between(t,{s},{e})'[o{k}]")
        prev, k = f'o{k}', k + 1

    global T, MOTION
    looks = list(THEMES)
    video_look = plan['style'] or looks[sum(map(ord, name)) % len(looks)]   # a different look per video
    used_looks, n_cards = set(), 0
    for i, (kind, s, e, arg, xy) in enumerate(plan['gfx']):        # graphics; big cards take over the frame
        look = looks[i % len(looks)] if video_look == 'mix' else video_look
        T, MOTION = THEMES[look], MOTIONS[i % len(MOTIONS)]
        used_looks.add(look)
        folder = os.path.join(tmp, f'gfx{i:02}')
        gw, gh = render_gfx(kind, arg, folder, e - s)
        if kind in TAKEOVER:
            on = f"enable='between(t,{s},{e})'"
            back = BACKDROPS[n_cards % len(BACKDROPS)]
            n_cards += 1
            fx = {'blur': f"boxblur=14:1:{on},eq=brightness=-0.12:{on}",
                  'dim': f"eq=brightness=-0.3:saturation=0.85:{on}",
                  'bw': f"boxblur=4:1:{on},eq=saturation=0:brightness=-0.15:{on}"}[back]
            chain.append(f"[{prev}]{fx}[td{k}]")
            prev = f'td{k}'
            x, y = xy if xy else (W / 2, min(840, cap_y - 60 - gh / 2))
        else:
            during = [f for f in track if s <= f[0] <= e] or track
            x, y = xy if xy else (SAFE_X, place(during, HOOK_PREF, gh, 150, cap_y - cap_band // 2 - 30)[0])
        cmd += ['-framerate', '30', '-i', os.path.join(folder, '%03d.png')]
        chain.append(f"[{k}:v]format=rgba,fade=t=out:st={max(0, e - s - 0.22):.2f}:d=0.22:alpha=1,"
                     f"setpts=PTS-STARTPTS+{s}/TB[g{k}]")
        chain.append(f"[{prev}][g{k}]overlay=x={x - gw / 2:.0f}:y={y - gh / 2:.0f}:eof_action=pass:"
                     f"enable='between(t,{s},{e})'[o{k}]")
        prev, k = f'o{k}', k + 1

    def overlay_png(png, s, e, fade=0.12):
        nonlocal prev, k
        if aiden or story:
            fade = 0                                                # overlays hard-cut in and out
        cmd.extend(['-loop', '1', '-framerate', '30', '-t', str(total), '-i', png])
        chain.append(f"[{k}:v]format=rgba" + (f",fade=t=in:st={s:.2f}:d={fade}:alpha=1" if fade else '') + f"[l{k}]")
        chain.append(f"[{prev}][l{k}]overlay=0:0:enable='between(t,{s},{e})'[o{k}]")
        prev, k = f'o{k}', k + 1

    HOOKBOX_TOP = 110
    hook_h = {}
    for i, (s, e, text) in enumerate(plan['hookbox']):              # white hook box pinned at the top
        png = os.path.join(tmp, f'hookbox{i:02}.png')
        hook_h[i] = (label_box_png(text, png, HOOKBOX_TOP, size=54, max_w=860, weight='Medium', radius=6) if aiden
                     else label_box_png(text, png, HOOKBOX_TOP, size=58, max_w=880))
        overlay_png(png, s, e)
    def under_hook(s, e):
        hs = [hook_h[i] for i, (a, b, _) in enumerate(plan['hookbox']) if a < e and s < b]
        return HOOKBOX_TOP + (max(hs) + 18 if hs else 0)
    for i, (s, e, text) in enumerate(plan['note']):                 # number notes that stack line by line
        slot = sum(1 for a, b, _ in plan['note'][:i] if a <= s < b)
        png = os.path.join(tmp, f'note{i:02}.png')
        label_box_png(text, png, under_hook(s, e) + slot * 96, size=50)
        overlay_png(png, s, e, fade=0.08)
    for i, (s, e, f, frm) in enumerate(plan['split']):              # footage across the top half, him below
        dur = e - s
        if f.lower().endswith(ac.IMAGE_EXT):
            cmd.extend(['-loop', '1', '-framerate', '30', '-t', str(dur), '-i', f])
        else:
            cmd.extend(['-ss', str(frm), '-t', str(dur), '-i', f])
        chain.append(f"[{k}:v]scale={W}:{H // 2}:force_original_aspect_ratio=increase,crop={W}:{H // 2},setsar=1,"
                     f"fps=30,setpts=PTS-STARTPTS+{s}/TB[sp{k}]")
        chain.append(f"[{prev}][sp{k}]overlay=0:0:eof_action=pass:enable='between(t,{s},{e})'[o{k}]")
        prev, k = f'o{k}', k + 1
    for i, (s, e, big, small, badge, bt, source) in enumerate(plan['panel']):   # data panels: number, unit, badge
        for j, (a, b, with_badge) in enumerate([(s, bt, False), (bt, e, True)] if (badge and bt) else
                                                 [(s, e, bool(badge))]):
            png = os.path.join(tmp, f'panel{i:02}_{j}.png')
            data_panel_png(png, big, small, badge if with_badge else '', source)
            overlay_png(png, a, b)
    for i, (s, e, n, title) in enumerate(plan['dots']):              # "a room of 100": one red dot among n
        png = os.path.join(tmp, f'dots{i:02}.png')
        dots_panel_png(png, n, title)
        overlay_png(png, s, e)
    for i, (s, e, f, pos, frm) in enumerate(plan['card']):          # rounded receipt / logo / photo cards
        small = pos in ('left', 'right')
        mw, mh = (430, 500) if small else (600, 600)
        cx = {'left': SAFE_X - 215, 'right': SAFE_X + 215, 'center': SAFE_X}[pos]
        top = max(under_hook(s, e), 140)
        src = f
        if not f.lower().endswith(ac.IMAGE_EXT):                    # a video card shows a still of that moment
            src = os.path.join(tmp, f'cardsrc{i:02}.jpg')
            ac.run([FFMPEG, '-v', 'error', '-y', '-ss', str(frm), '-i', f, '-frames:v', '1', src])
        cp = os.path.join(tmp, f'card{i:02}.png')
        cw, ch = card_png(src, cp, mw, mh)
        from PIL import Image
        full = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        full.paste(Image.open(cp), (int(cx - cw / 2), int(top)))
        full.save(cp)
        overlay_png(cp, s, e)

    for i, (s, e, parts) in enumerate(plan['build']):               # lines that stack up as they're said
        times, j = [], 0
        for part in parts:                                          # each line appears on its first spoken word
            first = re.sub(r'\W', '', part.split()[0].strip('*')).lower()
            hit = next((w_['a'] for w_ in ws if w_['a'] >= s - 0.05 and re.sub(r'\W', '', w_['w']).lower() == first
                        and (not times or w_['a'] > times[-1])), None)
            times.append(hit if hit is not None else (times[-1] + 0.4 if times else s))
        for j in range(len(parts)):
            png = os.path.join(tmp, f'build{i:02}_{j}.png')
            build_png(parts[:j + 1], png)
            overlay_png(png, max(s, times[j]), times[j + 1] if j + 1 < len(parts) else e)
    for i, (s, e, text) in enumerate(plan['label']):                # tilted name label pointing at the face
        fx, fy = face_centre(track, s, e)
        png = os.path.join(tmp, f'label{i:02}.png')
        label_png(text, png, fx, fy)
        overlay_png(png, s, e)
    for i, (s, e, text) in enumerate(plan['quote']):                # a quote on screen, centred
        png = os.path.join(tmp, f'quote{i:02}.png')
        story_text_png(f'“{text}”', png, 70, H // 2, quote=True, cx=W // 2)
        overlay_png(png, s, e)
    for i, (s, e, text) in enumerate(plan['stamp']):                # time / place stamp
        png = os.path.join(tmp, f'stamp{i:02}.png')
        stamp_png(text, png)
        overlay_png(png, s, e)

    for i, (s, e, text) in enumerate(plan['text']):                 # bold on-screen text at the hook spot
        png = os.path.join(tmp, f'text{i:02}.png')
        text_png(text, png, TEXT_SIZE, hook_y)
        cmd += ['-loop', '1', '-framerate', '30', '-t', str(total), '-i', png]
        chain.append(f"[{prev}][{k}:v]overlay=0:0:enable='between(t,{s},{e})'[o{k}]")
        prev, k = f'o{k}', k + 1

    cmd += ['-f', 'concat', '-safe', '0', '-i', cap_list]           # captions on top
    chain.append(f"[{k}:v]fps=30,format=rgba[caps]")
    sp = plan['speed']
    # Speed-up last, after every overlay and caption is placed, so all timings stay in sync.
    chain.append(f"[{prev}][caps]overlay=0:0:eof_action=pass,setpts=PTS/{sp},fps=30,format=yuv420p[vout]")
    # Voice: rumble out, light denoise, gentle compression, sped up (pitch kept), levelled to -14 LUFS for phones.
    chain.append('[0:a]highpass=f=80,afftdn=nf=-25,acompressor=threshold=-20dB:ratio=3:attack=5:release=120,'
                 f'atempo={sp},loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]')

    out = os.path.join(ac.OUT, name + '_final.mp4')
    cmd += ['-filter_complex', ';'.join(chain), '-map', '[vout]', '-map', '[aout]', '-t', f'{total / sp:.3f}',
            '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-r', '30',
            '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out]
    ac.run(cmd)
    cover = os.path.join(ac.OUT, name + '_cover.jpg')
    ac.run([FFMPEG, '-v', 'error', '-y', '-ss', str(plan['cover'] / sp), '-i', out, '-frames:v', '1', '-q:v', '2', cover])
    meta = {'source': video, 'plan': plan_path, 'total': round(total, 3), 'cuts': cuts, 'speed': sp,
            'style': video_look, 'looks_used': sorted(used_looks),
            'caption_y': cap_y, 'caption_clear': None if story else round(cap_clear, 3),   # story: placed per shot
            'hook_y': hook_y, 'hook_clear': round(hook_clear, 3) if plan['text'] else None, 'box_h': box_h,
            'faces_found': round(sum(1 for f in track if len(f) > 1) / max(1, len(track)), 3)}
    json.dump(meta, open(os.path.join(ac.OUT, name + '_final.json'), 'w'), indent=1)
    print(f"{len(caps)} caption lines at y={cap_y} ({cap_clear:.0%} clear of face), "
          f"text at y={hook_y} ({hook_clear:.0%} clear), {len(plan['text'])} text, {len(plan['box'])} boxes, "
          f"{len(plan['gfx'])} graphics, {len(cuts)} cut-around cuts, {len(plan['reframe'])} reframes, "
          f"{len(plan['pushin'])} push-in. Style: {video_look}. {total:.1f}s -> {total / sp:.1f}s at {sp}x")
    for label, c in (('Captions', cap_clear), ('Hook text', hook_clear)):
        if c < CLEAR:
            print(f'WARNING: {label} only {c:.0%} clear of his face: no spot in the top two-thirds was clearer.')
    print('Saved', out)
    print('Cover', cover)


# ---------- check ----------
def loudness(path):
    out = subprocess.run([FFMPEG, '-hide_banner', '-i', path, '-af', 'ebur128', '-f', 'null', '-'],
                         capture_output=True, text=True).stderr
    m = re.findall(r'I:\s+(-?[\d.]+) LUFS', out)
    return float(m[-1]) if m else None


def screen_events(name, total):
    """Every time the picture changes on purpose: b-roll, boxes, text, graphics, reframes, the push-in."""
    ev = [0.0, total]
    broll = os.path.join(ac.OUT, name + '_PLAN.txt')
    if os.path.exists(broll):
        for line in open(broll):
            p = line.split('#')[0].split()
            if len(p) >= 2 and re.fullmatch(r'[\d.]+', p[0]):
                ev += [float(p[0]), float(p[0]) + float(p[1])]
    fin = os.path.join(ac.OUT, name + '_FINISH.txt')
    plan = read_plan(fin) if os.path.exists(fin) else read_plan(None)
    for s, e, *_ in (plan['text'] + plan['box'] + plan['reframe'] + plan['card'] + plan['panel'] + plan['dots']
                     + plan['split'] + plan['note'] + plan['hookbox']):
        ev += [s, e]
    ev += [s for s, *_ in plan['pushin']]
    ev += [g[1] for g in plan['gfx']] + [g[2] for g in plan['gfx']]
    return sorted({round(min(max(t, 0), total), 2) for t in ev}), plan


def check(video, *_):
    base, name = names(video)
    meta_path = os.path.join(ac.OUT, name + '_final.json')
    meta = json.load(open(meta_path)) if os.path.exists(meta_path) else {}
    ws = [w for w in json.load(open(base + '.words.json')) if not re.fullmatch(r'\[.*\]|\(.*\)|\*.*\*', w['w'])]
    sp = meta.get('speed', 1.0)
    total = ac.duration(video) * sp            # back on the edit's own timeline (plans are written on it)
    res = []

    first = (ws[0]['a'] if ws else 99) / sp
    res.append((first <= 0.1, f'First word at {first:.2f}s (rule 1: within 0.1s)'
                + ('' if first <= 0.1 else f'. Re-cut with --keep starting at {max(0, first - 0.04):.2f}')))

    events, plan = screen_events(name, total)
    events = sorted(set(events) | {round(c, 2) for c in meta.get('cuts', [])})
    hook = [t[:2] + (t[2] if isinstance(t[2], str) else ' / '.join(t[2]),) for t in
            plan['text'] + plan['hookbox'] + plan['label'] + plan['stamp'] + plan['quote'] + plan['build'] if t[0] <= 0.05]
    res.append((bool(hook), 'On-screen hook on the first frame' + (f': "{hook[0][2]}"' if hook else ': MISSING')))

    pushes = [(s0, e0) for s0, e0, _ in plan['pushin']]          # a slow push-in is a deliberate hold (rule 4's exception)
    gaps = [(a, b) for a, b in zip(events, events[1:]) if (b - a) / sp > 3.0
            and not any(s0 - 0.3 <= a and b <= e0 + 0.3 for s0, e0 in pushes)]
    res.append((not gaps, f'Screen changes at least every 3s ({len(events) - 2} changes)'))
    for a, b in gaps:
        said = ' '.join(w['w'] for w in ws if a <= w['a'] < b)
        res.append((False, f'  {a:.1f}-{b:.1f}s ({b - a:.1f}s, no change). Said: "{said[:90]}"'))

    for key, label in (('caption_clear', 'Captions'), ('hook_clear', 'Hook text')):
        if key in meta and meta[key] is not None:
            res.append((meta[key] >= CLEAR, f'{label} clear of his face {meta[key]:.0%} of the time (need 95%)'))
    if meta.get('faces_found', 1) < 0.5:
        res.append((True, f"Note: face found in only {meta['faces_found']:.0%} of samples (b-roll or side-on), "
                          'so the clear-of-face numbers are less certain: check the frames'))

    lu = loudness(video)
    res.append((lu is not None and -16 <= lu <= -12, f'Loudness {lu} LUFS (aim -14)'))

    bad = sum(1 for ok, _ in res if not ok)
    for ok, msg in res:
        print(('PASS  ' if ok else 'FAIL  ') + msg)
    print(f'\n{"All checks passed" if not bad else str(bad) + " to fix"}. Not checkable here: pacing feel, '
          'whether each change matches the words, and the hook\'s strength. Look at the frames.')
    sys.exit(1 if bad else 0)


# ---------- learn ----------
def scene_changes(path, thresh=0.03):
    """Picture changes, sensitive enough for text, boxes and reframes (small icons can still slip past)."""
    out = subprocess.run([FFMPEG, '-hide_banner', '-i', path, '-vf', f"select='gt(scene,{thresh})',showinfo",
                          '-an', '-f', 'null', '-'], capture_output=True, text=True).stderr
    merged = []
    for t in (float(x) for x in re.findall(r'pts_time:([\d.]+)', out)):
        if t > 0.1 and (not merged or t - merged[-1] > 0.3):
            merged.append(t)
    return merged


def _norm(w):
    return re.sub(r'[^\w:]', '', w.lower())


def learn(mine, theirs, *_):
    """Compare Claude's final with his CapCut export and write down every difference worth a rule."""
    base, name = names(mine)
    wm, wt = ac.words(mine), ac.words(theirs)
    tm, tt = [_norm(w['w']) for w in wm], [_norm(w['w']) for w in wt]
    rep = [f'# What he changed: {os.path.basename(mine)} vs {os.path.basename(theirs)}', '']
    dm, dt = ac.duration(mine), ac.duration(theirs)
    rep.append(f'Length: Claude {dm:.1f}s, his {dt:.1f}s ({dt - dm:+.1f}s)')
    rep.append(f'Loudness: Claude {loudness(mine)} LUFS, his {loudness(theirs)} LUFS')
    rep.append(f'First word: Claude {wm[0]["a"]:.2f}s, his {wt[0]["a"]:.2f}s' if wm and wt else 'First word: n/a')

    rep += ['', '## Words']
    sm = difflib.SequenceMatcher(None, tm, tt, autojunk=False)
    pause_notes = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'delete':
            rep.append(f'- He cut  {wm[i1]["a"]:.1f}s: "{" ".join(w["w"] for w in wm[i1:i2])}"')
        elif op == 'insert':
            rep.append(f'+ He kept {wt[j1]["a"]:.1f}s: "{" ".join(w["w"] for w in wt[j1:j2])}" (Claude had cut it)')
        elif op == 'replace':
            rep.append(f'~ Changed {wm[i1]["a"]:.1f}s: "{" ".join(w["w"] for w in wm[i1:i2])}" -> '
                       f'"{" ".join(w["w"] for w in wt[j1:j2])}"')
        else:
            for k in range(1, i2 - i1):
                gm = wm[i1 + k]['a'] - wm[i1 + k - 1]['b']
                gt = wt[j1 + k]['a'] - wt[j1 + k - 1]['b']
                if abs(gt - gm) > 0.12:
                    pause_notes.append(f'  before "{wm[i1 + k]["w"]}" ({wm[i1 + k]["a"]:.1f}s): '
                                       f'pause {gm:.2f}s -> {gt:.2f}s')
    if len(rep) and rep[-1] == '## Words':
        rep.append('No word changes.')
    rep += ['', '## Pauses he changed (>0.12s)'] + (pause_notes or ['None.'])

    sc_m, sc_t = scene_changes(mine), scene_changes(theirs)
    def hold(sc, d):
        pts = [0] + sc + [d]
        return max(b - a for a, b in zip(pts, pts[1:]))
    rep += ['', '## Screen changes (picture cuts detected)',
            f'Claude: {len(sc_m)} changes, longest hold {hold(sc_m, dm):.1f}s',
            f'His:    {len(sc_t)} changes, longest hold {hold(sc_t, dt):.1f}s']
    folder = os.path.join(ac.OUT, 'frames', 'learn_' + name)
    os.makedirs(folder, exist_ok=True)
    for i, t in enumerate(sc_t[:24]):
        said = ' '.join(w['w'] for w in wt if t - 0.6 <= w['a'] <= t + 0.6)
        png = os.path.join(folder, f'{i:02}_{t:05.1f}s.jpg')
        subprocess.run([FFMPEG, '-v', 'error', '-y', '-ss', str(t + 0.15), '-i', theirs, '-frames:v', '1',
                        '-vf', 'scale=360:-2', png])
        rep.append(f'  his change at {t:.1f}s (saying "{said}") -> {png}')
    rep += ['', 'Next: look at the frames for text, graphics and effects he added, then add a rule to '
            'editing-rules.md for each real difference and tell him the rules.']
    path = os.path.join(ac.OUT, name + '_learn.txt')
    open(path, 'w').write('\n'.join(rep) + '\n')
    print('\n'.join(rep))
    print('\nSaved', path)
