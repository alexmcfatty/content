#!/usr/bin/env python3
"""A review sheet for a b-roll plan: every shot's words next to the frame that will actually be on screen.

  python3 tools/brollsheet.py edits/CLIP_cut.mp4
      -> edits/CLIP_broll_review.jpg (numbered tiles: time, the words said, the clip's frame at its start point)

Claude looks at this before rendering and swaps anything that doesn't show what's being said; he can check it on
his phone too. Small enough to send (well under 30 MB).
"""
import json, os, re, subprocess, sys, tempfile, textwrap

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autocut as ac


def main(video):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    base = re.sub(r'(_broll|_final)?\.mp4$', '', video)
    name = os.path.basename(base)[:-4] if base.endswith('_cut') else os.path.basename(base)
    ws = json.load(open(base + '.words.json'))
    plan = [l.split() for l in open(os.path.join(ac.OUT, name + '_PLAN.txt')) if re.match(r'^[\d.]', l)]
    tmp = tempfile.mkdtemp()
    tw, th, cols = 260, 462, 5
    try:
        f = ImageFont.truetype('/System/Library/Fonts/SFNS.ttf', 22)
        fb = ImageFont.truetype('/System/Library/Fonts/SFNSMono.ttf', 24)
    except OSError:
        f = fb = ImageFont.load_default()
    tiles = []
    for i, p in enumerate(plan, 1):
        t, ln, clip, frm = float(p[0]), float(p[1]), p[2], float(p[3]) if len(p) > 3 else 0.0
        src = os.path.join(ac.ROOT, clip)
        out = os.path.join(tmp, f'{i}.jpg')
        if src.lower().endswith(ac.IMAGE_EXT):
            im = ImageOps.exif_transpose(Image.open(src)).convert('RGB')
        else:
            subprocess.run([ac.BIN + '/ffmpeg', '-v', 'error', '-y', '-ss', str(frm + ln / 2), '-i', src,
                            '-frames:v', '1', out])
            im = Image.open(out).convert('RGB')
        im = ImageOps.fit(im, (tw, th - 130))
        tile = Image.new('RGB', (tw, th), (20, 20, 20))
        tile.paste(im, (0, 0))
        d = ImageDraw.Draw(tile)
        said = ' '.join(w['w'] for w in ws if t - 0.25 <= w['a'] < t + ln)
        d.text((8, th - 126), f'#{i}  {t:.1f}s', font=fb, fill=(255, 220, 0))
        for k, line in enumerate(textwrap.wrap(f'"{said}"', 24)[:4]):
            d.text((8, th - 96 + k * 24), line, font=f, fill='white')
        tiles.append(tile)
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new('RGB', (tw * cols, th * rows), (10, 10, 10))
    for i, tile in enumerate(tiles):
        sheet.paste(tile, ((i % cols) * tw, (i // cols) * th))
    path = os.path.join(ac.OUT, name + '_broll_review.jpg')
    sheet.save(path, quality=80)
    print(path, f'({len(tiles)} shots)')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(os.path.abspath(sys.argv[1]))
