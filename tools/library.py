#!/usr/bin/env python3
"""The b-roll library: drop photos and videos in, Claude looks at them, describes, names and files them,
then finds the right one for whatever he's talking about.

Getting photos in: in the Photos app select them > File > Export > Export Unmodified Original, into
broll/drop/ (or AirDrop / save from the phone into that folder). Videos and photos both work.

  python3 tools/library.py scan
      -> every new or untagged file in broll/ (and broll/drop/), with its date, length and a preview
         image in edits/frames/library/ for Claude to look at
  python3 tools/library.py tag FILE "what it shows, in a sentence" --tags gym,bench,pr \
                           [--people dog,partner] [--moments "0:04-0:07 lockout"] [--name bench-pr-lockout]
      -> saves it in broll/INDEX.json. Moments: "0-2.5 unrack; 2.5-8 the rep; 8-9.5 racks it" (seconds or m:ss),
         read off the timestamped contact sheet. Files in broll/drop/ are renamed (--name + date) and moved into broll/;
         HEIC photos become JPEG.
  python3 tools/library.py search WORDS... [--videos | --photos] [--from 2019-01-01] [--to 2020-12-31]
      -> best matches by meaning (description, tags, people, moments, name), most relevant first, and for videos
         the matching moment as a ready b-roll plan line (so only that bit is used, e.g. just the rack)
  python3 tools/library.py tagmany edits/tags.json
      -> tag a whole batch at once (after `tools/triage.py grids`): see tagmany() for the format;
         {"n": 7, "private": "why"} sets a file aside in broll/rejects/private/ instead
  python3 tools/library.py list
      -> the whole library, newest first
"""
import json, os, re, shutil, subprocess, sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROLL = os.path.join(ROOT, 'broll')
DROP = os.path.join(BROLL, 'drop')
INDEX = os.path.join(BROLL, 'INDEX.json')
PREVIEWS = os.path.join(ROOT, 'edits', 'frames', 'library')
BIN = '/opt/homebrew/bin'
PHOTO = ('.jpg', '.jpeg', '.png', '.heic', '.webp')
VIDEO = ('.mov', '.mp4', '.m4v')

# Everyday words -> words a description or tag might use instead.
SYNONYMS = {
    'gym': ['gym', 'weights', 'barbell', 'dumbbell', 'bench', 'squat', 'deadlift', 'rack'],
    'lift': ['lift', 'bench', 'squat', 'deadlift', 'barbell', 'press', 'rep'],
    'bench': ['bench', 'press', 'barbell'],
    'run': ['run', 'running', 'jog', 'pace', 'track', 'road', 'marathon', 'race'],
    'swim': ['swim', 'swimming', 'pool', 'lap', 'squad'],
    'dog': ['dog', 'puppy', 'pet'],
    'food': ['food', 'meal', 'eat', 'eating', 'lunch', 'dinner', 'breakfast', 'snack'],
    'junk': ['junk', 'lollies', 'chocolate', 'chips', 'ice cream', 'soft drink', 'dessert', 'candy'],
    'kid': ['kid', 'child', 'young', 'childhood', 'school'],
    'work': ['work', 'job', 'site', 'tools', 'hi-vis'],
    'injury': ['injury', 'ankle', 'ligament', 'physio', 'brace', 'crutch', 'bruise', 'rehab'],
    'race': ['race', 'hyrox', 'ironman', 'marathon', 'finish', 'medal', 'start line'],
    'tired': ['tired', 'exhausted', 'early', '5am', 'alarm', 'dark', 'night'],
    'family': ['family', 'parents', 'mum', 'dad', 'sister'],
}


def load():
    return json.load(open(INDEX)) if os.path.exists(INDEX) else {}


def save(idx):
    json.dump(idx, open(INDEX, 'w'), indent=1, sort_keys=True)


def media_files():
    for folder, dirs, files in os.walk(BROLL):
        dirs[:] = [d for d in dirs if os.path.join(folder, d) != os.path.join(BROLL, 'rejects')]
        for f in sorted(files):
            if f.lower().endswith(PHOTO + VIDEO) and not f.startswith('.'):
                yield os.path.join(folder, f)


def taken(path):
    """When it was taken: Spotlight's creation date (kept by 'Export Unmodified Original'), else the file date."""
    try:
        out = subprocess.run(['mdls', '-raw', '-name', 'kMDItemContentCreationDate', path],
                             capture_output=True, text=True).stdout.strip()
        if out and out != '(null)':        # Spotlight gives UTC: convert to his local date
            return datetime.strptime(out, '%Y-%m-%d %H:%M:%S %z').astimezone().strftime('%Y-%m-%d')
    except Exception:
        pass
    return datetime.fromtimestamp(os.path.getmtime(path)).strftime('%Y-%m-%d')


def probe(path):
    r = subprocess.run([BIN + '/ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                        'stream=width,height:format=duration', '-of', 'json', path], capture_output=True, text=True)
    try:
        d = json.loads(r.stdout)
        s = d['streams'][0]
        return s.get('width', 0), s.get('height', 0), float(d.get('format', {}).get('duration', 0) or 0)
    except Exception:
        return 0, 0, 0.0


def as_jpeg(path, out):
    """HEIC and friends -> JPEG with macOS's own converter."""
    subprocess.run(['sips', '-s', 'format', 'jpeg', path, '--out', out], capture_output=True)
    return out


def preview(path):
    os.makedirs(PREVIEWS, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    out = os.path.join(PREVIEWS, stem + '.jpg')
    if path.lower().endswith(VIDEO):
        return contact_sheet(path, out)
    src = path
    if path.lower().endswith('.heic'):
        src = as_jpeg(path, os.path.join(PREVIEWS, stem + '_src.jpg'))
    subprocess.run([BIN + '/ffmpeg', '-v', 'error', '-y', '-i', src, '-vf', 'scale=-2:480', '-frames:v', '1', out])
    return out, []


def contact_sheet(path, out, cols=6, max_tiles=36):
    """A grid of stills with their timestamps (every 0.5s on short clips, spread out on long ones),
    so the exact second of the unrack, the rep, the rack, the finish line can be read off it."""
    import tempfile
    from PIL import Image, ImageDraw, ImageFont
    _, _, dur = probe(path)
    step = max(0.5, round(dur / max_tiles * 2) / 2)
    ts = [round(t * step, 2) for t in range(int(dur / step) + 1) if t * step < dur - 0.05]
    tmp = tempfile.mkdtemp()
    subprocess.run([BIN + '/ffmpeg', '-v', 'error', '-y', '-i', path, '-vf', f'fps=1/{step},scale=-2:300',
                    os.path.join(tmp, '%03d.jpg')])
    frames = sorted(os.listdir(tmp))[:len(ts)]
    if not frames:
        return out, []
    tiles = [Image.open(os.path.join(tmp, f)).convert('RGB') for f in frames]
    tw, th = tiles[0].size
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new('RGB', (tw * cols, th * rows), (20, 20, 20))
    try:
        font = ImageFont.truetype('/System/Library/Fonts/SFNSMono.ttf', 26)
    except OSError:
        font = ImageFont.load_default()
    for i, (im, t) in enumerate(zip(tiles, ts)):
        x, y = (i % cols) * tw, (i // cols) * th
        sheet.paste(im, (x, y))
        d = ImageDraw.Draw(sheet)
        d.rectangle((x, y, x + 96, y + 34), fill=(0, 0, 0))
        d.text((x + 6, y + 3), f'{t:.1f}s', font=font, fill=(255, 255, 0))
    sheet.save(out, quality=85)
    return out, ts


def scan():
    idx = load()
    todo = [p for p in media_files() if os.path.relpath(p, BROLL) not in idx or not idx[os.path.relpath(p, BROLL)].get('desc')]
    if not todo:
        print('Nothing new: every file in broll/ is tagged.'); return
    print(f'{len(todo)} to tag. Look at each preview, then run `tag` for it.\n')
    for p in todo:
        w, h, dur = probe(p)
        kind = f'video {dur:.1f}s' if p.lower().endswith(VIDEO) else 'photo'
        shape = 'vertical' if h >= w else 'horizontal'
        prev, ts = preview(p)
        stills = f'  (contact sheet: {len(ts)} stills, every {ts[1] - ts[0]:.1f}s)' if len(ts) > 1 else ''
        print(f'{os.path.relpath(p, ROOT)}\n   taken {taken(p)}, {kind}, {shape}\n   preview {os.path.relpath(prev, ROOT)}{stills}')


def tag(args):
    path = os.path.abspath(args[0])
    if not os.path.exists(path):
        sys.exit('No such file: ' + args[0])
    desc = args[1]
    opts, i = {}, 2
    while i < len(args):
        opts[args[i]] = args[i + 1]; i += 2
    date = taken(path)
    name = opts.get('--name')
    in_drop = os.path.dirname(path) == DROP
    if name or in_drop:
        slug = re.sub(r'[^a-z0-9-]+', '-', (name or os.path.splitext(os.path.basename(path))[0]).lower()).strip('-')
        ext = '.jpg' if path.lower().endswith(('.heic', '.jpeg')) else os.path.splitext(path)[1].lower()
        dest = os.path.join(BROLL, f'{slug}-{date}{ext}')
        n = 2
        while os.path.exists(dest) and os.path.abspath(dest) != path:
            dest = os.path.join(BROLL, f'{slug}-{date}-{n}{ext}'); n += 1
        if path.lower().endswith('.heic'):
            as_jpeg(path, dest)
            if in_drop:
                os.remove(path)
        elif in_drop:
            shutil.move(path, dest)
        else:
            os.rename(path, dest)
        old = os.path.relpath(path, BROLL)
        path = dest
    else:
        old = None
    idx = load()
    if old:
        idx.pop(old, None)
    upright(path)
    w, h, dur = probe(path)
    rel = os.path.relpath(path, BROLL)
    split = lambda k: [x.strip().lower() for x in opts.get(k, '').split(',') if x.strip()]
    idx[rel] = {'desc': desc, 'tags': split('--tags'), 'people': split('--people'),
                'moments': parse_moments(opts.get('--moments', '')),
                'date': date, 'kind': 'video' if path.lower().endswith(VIDEO) else 'photo',
                'seconds': round(dur, 1), 'shape': 'vertical' if h >= w else 'horizontal'}
    save(idx)
    print(f'Tagged broll/{rel}')


def tagmany(spec):
    """Tag a whole batch from a JSON list, e.g. after looking at a triage grid:
    [{"n": 3, "desc": "...", "tags": ["gym"], "people": [], "moments": "0-2 setup; 2-6 the rep", "name": "squat-pr"},
     {"n": 7, "private": "bank details"},   # -> broll/rejects/private/ for him to check, never tagged or used
     {"file": "broll/drop/IMG_1.MOV", ...}]"""
    keyf = os.path.join(ROOT, 'edits', 'frames', 'library', 'grids.json')
    key = json.load(open(keyf)) if os.path.exists(keyf) else {}
    done = private = 0
    for e in json.load(open(spec)):
        f = e.get('file') or key.get(str(e.get('n')))
        if not f:
            print('Skipped (no file for):', e); continue
        path = os.path.join(ROOT, f) if not os.path.isabs(f) else f
        if not os.path.exists(path):
            print('Skipped (missing):', f); continue
        if e.get('private') or e.get('skip'):
            dest = os.path.join(BROLL, 'rejects', 'private' if e.get('private') else 'not-content')
            os.makedirs(dest, exist_ok=True)
            shutil.move(path, os.path.join(dest, os.path.basename(path)))
            private += 1 if e.get('private') else 0; skipped = locals().get('skipped', 0) + (0 if e.get('private') else 1); continue
        args = [path, e['desc'], '--tags', ','.join(e.get('tags', []))]
        if e.get('people'):
            args += ['--people', ','.join(e['people'])]
        if e.get('moments'):
            args += ['--moments', e['moments']]
        if e.get('name'):
            args += ['--name', e['name']]
        tag(args); done += 1
    sk = locals().get('skipped', 0)
    print(f'{done} tagged' + (f', {private} private' if private else '') + (f', {sk} not content (broll/rejects/not-content/)' if sk else ''))


def upright(path):
    """Phones save portrait photos sideways with a 'rotate when shown' flag. Bake the rotation in, so every
    tool (ffmpeg included) sees the photo the right way up."""
    if not path.lower().endswith(('.jpg', '.jpeg', '.png')):
        return
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        if im.getexif().get(274, 1) == 1:
            return
        fixed = ImageOps.exif_transpose(im)
        fixed.save(path, quality=95, exif=fixed.getexif())


def _secs(x):
    x = x.strip()
    if ':' in x:
        m, sec = x.split(':', 1)
        return int(m) * 60 + float(sec)
    return float(x)


def parse_moments(text):
    """'0-2.5 unrack; 2.5-8 the rep, slow grind; 8-9.5 racks it' -> [{a, b, what}]"""
    out = []
    for part in filter(None, (p.strip() for p in (text or '').split(';'))):
        m = re.match(r'^([\d:.]+)\s*-\s*([\d:.]+)\s+(.+)$', part)
        one = re.match(r'^([\d:.]+)\s+(.+)$', part)
        if m:
            out.append({'a': _secs(m.group(1)), 'b': _secs(m.group(2)), 'what': m.group(3).strip()})
        elif one:                                    # a single second: "11 100kg at 14" -> 11-12
            out.append({'a': _secs(one.group(1)), 'b': _secs(one.group(1)) + 1, 'what': one.group(2).strip()})
        else:
            print(f'  (skipped moment "{part}": use "8-9.5 racks it")')
    return out


def moments_of(e):
    m = e.get('moments')
    return m if isinstance(m, list) else parse_moments(m) if m else []


def _stem(w):
    return re.sub(r'(ing|es|s)$', '', w) if len(w) > 4 else w


def search(args):
    opts, words, i = {}, [], 0
    while i < len(args):
        if args[i] in ('--from', '--to', '--limit'):
            opts[args[i]] = args[i + 1]; i += 2
        elif args[i] in ('--videos', '--photos'):
            opts[args[i]] = True; i += 1
        else:
            words.append(args[i].lower()); i += 1
    res = []
    for rel, e in load().items():
        if opts.get('--videos') and e['kind'] != 'video' or opts.get('--photos') and e['kind'] != 'photo':
            continue
        if '--from' in opts and e['date'] < opts['--from'] or '--to' in opts and e['date'] > opts['--to']:
            continue
        moms = moments_of(e)
        blob = ' '.join([e['desc'].lower(), ' '.join(e['tags']), ' '.join(e['people']),
                         ' '.join(m['what'].lower() for m in moms), os.path.splitext(rel)[0].replace('-', ' ')])
        stems = {_stem(x) for x in re.findall(r'[a-z0-9:]+', blob)}
        score = 0.0
        for w in words:
            for j, t in enumerate([w] + SYNONYMS.get(w, [])):
                if t in blob or all(_stem(x) in stems for x in t.split()):
                    score += 1.0 if j == 0 else 0.6
                    break
        if words and score == 0:
            continue
        # which moment of a video best matches the words (so only that bit gets used)
        best = None
        for m in moms:
            ms = {_stem(x) for x in re.findall(r'[a-z0-9:]+', m['what'].lower())}
            hits = 0.0
            for w in words:
                group = [w] + SYNONYMS.get(w, [])
                if any(_stem(t) in ms for t in group):
                    hits += 1.0                                  # the word itself ("racks" for rack)
                elif any(t in m['what'].lower() for t in group):
                    hits += 0.4                                  # only inside another word ("unrack")
            if hits and (best is None or hits > best[0]):
                best = (hits, m)
        res.append((score + (0.5 if best else 0), e['date'], rel, e, best[1] if best else None))
    res.sort(key=lambda r: (r[0], r[1]), reverse=True)
    lim = int(opts.get('--limit', 15))
    print(f'{len(res)} matches' + (f', top {lim}' if len(res) > lim else '') + ':')
    for score, _, rel, e, m in res[:lim]:
        kind = f"video {e['seconds']}s" if e['kind'] == 'video' else 'photo'
        print(f"broll/{rel}  ({e['date']}, {kind}, {e['shape']})\n   {e['desc']}  [{', '.join(e['tags'])}]")
        moms = moments_of(e)
        if moms:
            print('   moments: ' + '; '.join(f"{x['a']:g}-{x['b']:g} {x['what']}" for x in moms))
        if m:
            print(f"   USE: \"{m['what']}\" -> plan line:  <start> {m['b'] - m['a']:.1f}  broll/{rel}  {m['a']:g}")


def listing():
    idx = load()
    for rel, e in sorted(idx.items(), key=lambda kv: kv[1]['date'], reverse=True):
        print(f"{e['date']}  broll/{rel:<44} {e['desc'][:70]}")
    untagged = [p for p in media_files() if os.path.relpath(p, BROLL) not in idx]
    if untagged:
        print(f'\n{len(untagged)} not tagged yet: run scan.')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['scan']:
        scan()
    elif a[:1] == ['tag'] and len(a) >= 3:
        tag(a[1:])
    elif a[:1] == ['tagmany'] and len(a) == 2:
        tagmany(a[1])
    elif a[:1] == ['search']:
        search(a[1:])
    elif a[:1] == ['list']:
        listing()
    else:
        sys.exit(__doc__)
