#!/usr/bin/env python3
"""Free first pass over a camera-roll dump in broll/drop/, before Claude looks at anything.
Runs only on this Mac and sends nothing anywhere. Nothing is deleted: rejects are moved to
broll/rejects/<reason>/ so he can skim them and bin them himself.

  python3 tools/triage.py run [--dry]
      -> duplicates, near-duplicates (bursts, retakes: keeps the sharpest), screenshots and screen
         recordings, blurry, dark, tiny images, documents/receipts, accidental videos under 1s.
         --dry reports what it would do without moving anything.
  python3 tools/triage.py grids
      -> keepers in broll/drop/ as numbered contact grids (30 per image) in edits/frames/library/,
         with edits/frames/library/grids.json mapping each number to its file, for Claude to tag in batches
  python3 tools/triage.py restore REASON|FILE
      -> move rejects back into broll/drop/ (a whole reason, e.g. blurry, or one file)

Thresholds are deliberately cautious: when unsure, a file is kept, not rejected.
"""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROLL = os.path.join(ROOT, 'broll')
DROP = os.path.join(BROLL, 'drop')
REJECTS = os.path.join(BROLL, 'rejects')
GRIDS = os.path.join(ROOT, 'edits', 'frames', 'library')
REPORT = os.path.join(ROOT, 'edits', 'triage_report.txt')
BIN = '/opt/homebrew/bin'
PHOTO = ('.jpg', '.jpeg', '.png', '.heic', '.webp', '.gif', '.tif', '.tiff')
VIDEO = ('.mov', '.mp4', '.m4v')
# Phone screen sizes (portrait and landscape): a PNG at one of these with no camera info is a screenshot.
SCREENS = {(640, 1136), (750, 1334), (828, 1792), (1080, 1920), (1125, 2436), (1170, 2532), (1179, 2556),
           (1242, 2208), (1242, 2688), (1284, 2778), (1290, 2796), (1206, 2622), (1320, 2868)}
SCREENS |= {(h, w) for w, h in SCREENS}

KEEP = os.path.join(DROP, '.keep.json')     # files he restored: triage leaves them alone from then on
BLURRY, DARK, TINY, SIMILAR_BITS, SIMILAR_MINUTES = 35.0, 22.0, 700, 6, 10


def quick_hash(path):
    """Size + first and last MB: identical files match, without reading whole 4K videos."""
    size = os.path.getsize(path)
    h = hashlib.sha1(str(size).encode())
    with open(path, 'rb') as f:
        h.update(f.read(1 << 20))
        if size > 2 << 20:
            f.seek(-(1 << 20), 2)
            h.update(f.read())
    return h.hexdigest()


def taken(path):
    try:
        out = subprocess.run(['mdls', '-raw', '-name', 'kMDItemContentCreationDate', path],
                             capture_output=True, text=True).stdout.strip()
        if out and out != '(null)':
            return datetime.strptime(out, '%Y-%m-%d %H:%M:%S %z').astimezone()
    except Exception:
        pass
    return datetime.fromtimestamp(os.path.getmtime(path)).astimezone()


def video_info(path):
    r = subprocess.run([BIN + '/ffprobe', '-v', 'error', '-show_entries',
                        'stream=width,height,codec_type:format=duration:format_tags', '-of', 'json', path],
                       capture_output=True, text=True)
    try:
        d = json.loads(r.stdout)
    except Exception:
        return 0, 0, 0.0, {}
    v = next((s for s in d.get('streams', []) if s.get('codec_type') == 'video'), {})
    fmt = d.get('format', {})
    return v.get('width', 0), v.get('height', 0), float(fmt.get('duration', 0) or 0), \
        {k.lower(): v for k, v in fmt.get('tags', {}).items()}


def thumb(path, tmp, video=False, at=0.0):
    """A small grey + colour thumbnail as numpy arrays (sips handles HEIC; ffmpeg grabs video frames)."""
    import cv2
    out = os.path.join(tmp, hashlib.md5(path.encode()).hexdigest() + '.jpg')
    if video:
        subprocess.run([BIN + '/ffmpeg', '-v', 'error', '-y', '-ss', f'{at:.2f}', '-i', path, '-frames:v', '1',
                        '-vf', 'scale=512:-2', out], capture_output=True)
    else:
        subprocess.run(['sips', '-Z', '512', '-s', 'format', 'jpeg', path, '--out', out], capture_output=True)
    img = cv2.imread(out)
    return img


def measure(path, tmp):
    import cv2, numpy as np
    ext = os.path.splitext(path)[1].lower()
    info = {'path': path, 'video': ext in VIDEO, 'hash': quick_hash(path), 'date': taken(path)}
    name = os.path.basename(path).lower()
    if info['video']:
        w, h, dur, tags = video_info(path)
        info.update(w=w, h=h, dur=dur)
        camera = any('model' in k or 'make' in k for k in tags)
        ratio = min(w, h) / max(1, max(w, h))
        # Screen recordings are the phone screen's shape (about 19.5:9). Camera video is 16:9 (ratio 0.56),
        # so videos saved from CapCut, WhatsApp etc. without camera info are NOT caught by this.
        info['camera'] = camera
        info['screen'] = 'rpreplay' in name or 'screenrecording' in name.replace(' ', '') or \
            (not camera and 0.44 <= ratio <= 0.48)
        img = thumb(path, tmp, True, max(0.0, dur / 2))
    else:
        img = thumb(path, tmp)
        try:
            from PIL import Image
            with Image.open(path) as im:
                w, h = im.size
                exif = im.getexif()
                camera = bool(exif.get(271) or exif.get(272))      # Make / Model
        except Exception:                                           # HEIC etc.: macOS's own reader for size
            r = subprocess.run(['sips', '-g', 'pixelWidth', '-g', 'pixelHeight', path], capture_output=True, text=True).stdout
            m = re.findall(r'pixel(?:Width|Height): (\d+)', r)
            w, h = (int(m[0]), int(m[1])) if len(m) == 2 else (0, 0)
            camera = ext == '.heic'                                 # HEIC only comes from a camera
        info.update(w=w, h=h, dur=0.0)
        info['screen'] = 'screenshot' in name or 'screen shot' in name or \
            (ext == '.png' and not camera and (w, h) in SCREENS)
    if img is None:
        info.update(sharp=0.0, bright=0.0, doc=0.0, dhash=None)
        return info
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    info['sharp'] = float(cv2.Laplacian(g, cv2.CV_64F).var())
    info['bright'] = float(g.mean())
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    white = (hsv[..., 2] > 200) & (hsv[..., 1] < 30)
    edges = cv2.Canny(g, 80, 160).mean() / 255
    info['doc'] = float(white.mean()) if edges > 0.04 else 0.0      # mostly white paper with lots of text edges
    small = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA)
    info['dhash'] = int(''.join('1' if b else '0' for b in (small[:, 1:] > small[:, :-1]).flatten()), 2)
    return info


SIGS = os.path.join(ROOT, 'edits', 'video_sigs.json')


def video_sig(path, dur, n=6):
    """Six tiny greyscale fingerprints spread through a video: the same footage matches even when
    re-encoded, watermarked, given an end card or trimmed."""
    import numpy as np
    cache = json.load(open(SIGS)) if os.path.exists(SIGS) else {}
    k = f'{os.path.abspath(path)}|{os.path.getsize(path)}'
    if k in cache:
        return cache[k]
    out = []
    for i in range(n):
        r = subprocess.run([BIN + '/ffmpeg', '-v', 'error', '-ss', f'{dur * (i + 0.5) / n:.2f}', '-i', path,
                            '-frames:v', '1', '-vf', 'scale=9:8,format=gray', '-f', 'rawvideo', '-'], capture_output=True).stdout
        if len(r) == 72:
            a = np.frombuffer(r, np.uint8).reshape(8, 9)
            out.append(int(''.join('1' if b else '0' for b in (a[:, 1:] > a[:, :-1]).flatten()), 2))
    cache[k] = out
    os.makedirs(os.path.dirname(SIGS), exist_ok=True)
    json.dump(cache, open(SIGS, 'w'))
    return out


def same_footage(a, da, b, db):
    """Every fingerprint of the shorter clip is close to one in the longer clip, and lengths are comparable."""
    if not a or not b or min(da, db) / max(da, db, 0.1) < 0.4:
        return False
    short, long_ = (a, b) if da <= db else (b, a)
    return sum(min(bin(x ^ y).count('1') for y in long_) for x in short) / len(short) <= 5


def library_hashes():
    hs = {}
    for folder, dirs, files in os.walk(BROLL):
        dirs[:] = [d for d in dirs if os.path.join(folder, d) not in (DROP, REJECTS)]
        for f in files:
            if f.lower().endswith(PHOTO + VIDEO):
                p = os.path.join(folder, f)
                hs[quick_hash(p)] = os.path.relpath(p, BROLL)
    return hs


def run(dry=False):
    kept_by_him = set(json.load(open(KEEP))) if os.path.exists(KEEP) else set()
    files = [os.path.join(d, f) for d, _, fs in os.walk(DROP) for f in fs
             if f.lower().endswith(PHOTO + VIDEO) and not f.startswith('.') and f not in kept_by_him]
    if not files:
        sys.exit('Nothing new to triage in broll/drop/.')
    print(f'Measuring {len(files)} files (on this Mac only)...')
    tmp = tempfile.mkdtemp(prefix='triage_')
    with ThreadPoolExecutor(8) as ex:
        items = list(ex.map(lambda p: measure(p, tmp), files))
    known = library_hashes()
    reject, why = {}, {}

    def out(it, reason, note=''):
        if it['path'] not in reject:
            reject[it['path']] = reason
            why[it['path']] = note

    # 1. Exact duplicates: of something already in the library, or of each other (keep the first by name).
    seen = {}
    for it in sorted(items, key=lambda i: os.path.basename(i['path'])):
        if it['hash'] in known:
            out(it, 'duplicate', f"already in library as broll/{known[it['hash']]}")
        elif it['hash'] in seen:
            out(it, 'duplicate', f"same file as {os.path.basename(seen[it['hash']])}")
        else:
            seen[it['hash']] = it['path']

    # 1b. Live Photo motion clips: IMG_0746.MOV next to IMG_0746.JPG/HEIC is the 1.5-3s motion of a still,
    #     not a video he filmed. The still stays; the motion clip goes aside (restorable).
    stills = {os.path.splitext(os.path.basename(i['path']))[0].lower() for i in items if not i['video']}
    for it in items:
        stem = os.path.splitext(os.path.basename(it['path']))[0].lower()
        if it['video'] and stem in stills and it['dur'] <= 4.0 and it['path'] not in reject:
            out(it, 'live-photo-motion', f"motion part of the Live Photo {stem.upper()} ({it['dur']:.1f}s)")

    # 2. Junk.
    for it in items:
        if it['path'] in reject:
            continue
        if it['screen']:
            out(it, 'screenshot', 'screen recording' if it['video'] else 'screenshot')
        elif it['video'] and it['dur'] < 1.0:
            out(it, 'accidental-video', f"{it['dur']:.1f}s long")
        elif not it['video'] and max(it['w'], it['h']) < TINY:
            out(it, 'tiny', f"{it['w']}x{it['h']}")
        elif it['bright'] < DARK:
            out(it, 'dark', f"brightness {it['bright']:.0f}/255")
        elif it['sharp'] < BLURRY:
            out(it, 'blurry', f"sharpness {it['sharp']:.0f}")
        elif not it['video'] and it['doc'] > 0.55:
            out(it, 'document', f"{it['doc']:.0%} white page with text")

    # 2b. Videos that are the same footage (saved twice, re-downloaded from Instagram with a watermark or end
    #     card, or trimmed), across any dates and against videos already in the library. Keep the camera original.
    vids = [i for i in items if i['video'] and i['path'] not in reject and i['dur'] >= 1]
    with ThreadPoolExecutor(8) as ex:
        sigs = dict(zip([v['path'] for v in vids], ex.map(lambda v: video_sig(v['path'], v['dur']), vids)))
    lib_vids = []
    for folder, dirs, fs in os.walk(BROLL):
        dirs[:] = [d for d in dirs if os.path.join(folder, d) not in (DROP, REJECTS)]
        for f in fs:
            if f.lower().endswith(VIDEO):
                p = os.path.join(folder, f)
                d = video_info(p)[2]
                lib_vids.append((p, d, video_sig(p, d)))
    for v in vids:
        hit = next((lp for lp, ld, ls in lib_vids if same_footage(sigs[v['path']], v['dur'], ls, ld)), None)
        if hit:
            out(v, 'duplicate', f'same footage as broll/{os.path.relpath(hit, BROLL)} (already in library)')
    vids = [v for v in vids if v['path'] not in reject]
    seen_v = set()
    for i, a in enumerate(vids):
        if a['path'] in seen_v:
            continue
        group = [a] + [b for b in vids[i + 1:] if b['path'] not in seen_v and
                       same_footage(sigs[a['path']], a['dur'], sigs[b['path']], b['dur'])]
        if len(group) > 1:
            seen_v.update(x['path'] for x in group)
            best = max(group, key=lambda x: (x.get('camera', False), x['dur'], x['w'] * x['h']))
            for x in group:
                if x is not best:
                    kind = 'duplicate' if abs(x['dur'] - best['dur']) < 0.4 else 'similar'
                    out(x, kind, f"same footage as {os.path.basename(best['path'])} "
                                 f"({x['dur']:.1f}s vs {best['dur']:.1f}s, kept the {'camera original' if best.get('camera') else 'longest'})")

    # 3. Near-duplicates: bursts and retakes within a few minutes that look the same. Keep the sharpest.
    left = sorted((i for i in items if i['path'] not in reject and i['dhash'] is not None), key=lambda i: i['date'])
    groups, used = [], set()
    for i, a in enumerate(left):
        if a['path'] in used:
            continue
        g = [a]
        for b in left[i + 1:]:
            if (b['date'] - a['date']).total_seconds() > SIMILAR_MINUTES * 60:
                break
            if b['path'] not in used and b['video'] == a['video'] and \
                    bin(a['dhash'] ^ b['dhash']).count('1') <= SIMILAR_BITS:
                g.append(b)
        if len(g) > 1:
            used.update(x['path'] for x in g)
            groups.append(g)
    for g in groups:
        best = max(g, key=lambda x: (x['sharp'], x['w'] * x['h'], x['dur']))
        for x in g:
            if x is not best:
                out(x, 'similar', f"near-copy of {os.path.basename(best['path'])} (kept the sharpest)")

    # Move (or just report), and write the report.
    counts = {}
    lines = [f'Triage of broll/drop/ on {datetime.now():%Y-%m-%d %H:%M}' + (' (dry run, nothing moved)' if dry else ''),
             f'{len(items)} files: {len(items) - len(reject)} kept, {len(reject)} set aside', '']
    for path, reason in sorted(reject.items(), key=lambda kv: (kv[1], kv[0])):
        counts[reason] = counts.get(reason, 0) + 1
        lines.append(f'{reason:<17} {os.path.basename(path):<36} {why[path]}')
        if not dry:
            dest_dir = os.path.join(REJECTS, reason)
            os.makedirs(dest_dir, exist_ok=True)
            dest = os.path.join(dest_dir, os.path.basename(path))
            n = 2
            while os.path.exists(dest):
                b, e = os.path.splitext(os.path.basename(path))
                dest = os.path.join(dest_dir, f'{b}-{n}{e}'); n += 1
            shutil.move(path, dest)
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    open(REPORT, 'w').write('\n'.join(lines) + '\n')
    print(f'{len(items)} files: {len(items) - len(reject)} kept in broll/drop/, {len(reject)} '
          + ('would be ' if dry else '') + 'set aside in broll/rejects/')
    for r, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f'  {r:<17} {n}')
    print(f'Full list: {os.path.relpath(REPORT, ROOT)}')
    shutil.rmtree(tmp, ignore_errors=True)


def grids(per=40, cols=8):
    from PIL import Image, ImageDraw, ImageFont
    files = sorted(os.path.join(d, f) for d, _, fs in os.walk(DROP) for f in fs
                   if f.lower().endswith(PHOTO + VIDEO) and not f.startswith('.'))
    if not files:
        sys.exit('broll/drop/ is empty.')
    os.makedirs(GRIDS, exist_ok=True)
    for old in os.listdir(GRIDS):
        if old.startswith('grid_'):
            os.remove(os.path.join(GRIDS, old))
    tmp = tempfile.mkdtemp(prefix='grids_')
    try:
        font = ImageFont.truetype('/System/Library/Fonts/SFNSMono.ttf', 30)
    except OSError:
        font = ImageFont.load_default()
    key, tw, th = {}, 300, 400
    for gi in range(0, len(files), per):
        batch = files[gi:gi + per]
        rows = (len(batch) + cols - 1) // cols
        sheet = Image.new('RGB', (tw * cols, th * rows), (25, 25, 25))
        d = ImageDraw.Draw(sheet)
        for k, path in enumerate(batch):
            n = gi + k + 1
            video = path.lower().endswith(VIDEO)
            dur = video_info(path)[2] if video else 0
            out = os.path.join(tmp, f'{n}.jpg')
            if video:
                subprocess.run([BIN + '/ffmpeg', '-v', 'error', '-y', '-ss', f'{dur / 2:.2f}', '-i', path,
                                '-frames:v', '1', '-vf', f'scale={tw}:{th}:force_original_aspect_ratio=decrease', out])
            else:
                subprocess.run(['sips', '-Z', str(th), '-s', 'format', 'jpeg', path, '--out', out], capture_output=True)
            x, y = (k % cols) * tw, (k // cols) * th
            try:
                from PIL import ImageOps
                im = ImageOps.exif_transpose(Image.open(out)).convert('RGB')   # honour the phone's rotate flag
                im.thumbnail((tw - 6, th - 6))
                sheet.paste(im, (x + (tw - im.width) // 2, y + (th - im.height) // 2))
            except Exception:
                pass
            label = f'{n}' + (f' ▶{dur:.0f}s' if video else '')
            d.rectangle((x, y, x + 20 + 18 * len(label), y + 40), fill=(0, 0, 0))
            d.text((x + 8, y + 4), label, font=font, fill=(255, 220, 0))
            key[n] = os.path.relpath(path, ROOT)
        out = os.path.join(GRIDS, f'grid_{gi // per + 1:03}.jpg')
        sheet.save(out, quality=82)
        print(os.path.relpath(out, ROOT), f'(#{gi + 1}-{gi + len(batch)})')
    json.dump(key, open(os.path.join(GRIDS, 'grids.json'), 'w'), indent=1)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f'{len(files)} keepers in {(len(files) + per - 1) // per} grids. Numbers -> files: '
          f'{os.path.relpath(os.path.join(GRIDS, "grids.json"), ROOT)}')


def restore(what):
    moved = 0
    if os.path.isdir(os.path.join(REJECTS, what)):
        paths = [os.path.join(REJECTS, what, f) for f in os.listdir(os.path.join(REJECTS, what))]
    else:
        paths = [os.path.join(d, f) for d, _, fs in os.walk(REJECTS) for f in fs if f == os.path.basename(what)]
    for p in paths:
        os.makedirs(DROP, exist_ok=True)
        shutil.move(p, os.path.join(DROP, os.path.basename(p)))
        moved += 1
    keep = set(json.load(open(KEEP))) if os.path.exists(KEEP) else set()
    json.dump(sorted(keep | {os.path.basename(p) for p in paths}), open(KEEP, 'w'))
    print(f'Moved {moved} back into broll/drop/' if moved else f'Nothing in broll/rejects/ matches "{what}"')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['run']:
        run('--dry' in a)
    elif a[:1] == ['grids']:
        grids()
    elif a[:1] == ['restore'] and len(a) == 2:
        restore(a[1])
    else:
        sys.exit(__doc__)
