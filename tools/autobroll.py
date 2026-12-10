#!/usr/bin/env python3
"""Pick the b-roll for every shot from what he is SAYING during that shot.

  python3 tools/autobroll.py edits/CLIP_cut.mp4 [--min 1.2] [--allow-ask]
      -> edits/CLIP_PLAN.txt (the b-roll plan) + edits/CLIP_broll_why.txt (every shot: the words, the clip, why)

How it decides:
- The shot slots and their lengths come from `tools/beats.py` (edits/CLIP_shots.txt): pacing follows the energy.
- For each slot it takes the words spoken during it (plus a little run-up), drops filler words, and scores every
  clip in the library on those words: description, tags, people, the clip's name, and each tagged MOMENT of a
  video (so "racked it" picks the rack, not the whole lift). Words in the slot count fully; the rest of the
  sentence counts a little, so a shot stays on topic.
- It uses the best match that isn't one of the last few shots used. A video starts at its matching moment.
- If nothing scores at least --min (default 1.2), the slot stays on his FACE. No random filler shots.
- Employer logos, workmates and people who may not be him are always skipped. Spotters in gym clips are fine (his OK,
  2026-12-10); other "ask before using" clips are skipped unless --allow-ask.
"""
import json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autocut as ac
import library as lib

STOP = set('''a an the and or but so to of in on at for with from by as is was were be been being am are it its it's this that
these those i i'm i'd i'll i've me my mine you your he she they them we us our just like really very then than there here
what when where who how why which would could should can will did do does doing done had has have having into out up
down over about after before because if while not no yes too also still even ever every all some any more most much
one two get got go going went come came make made know think thought said say says want wanted thing things way lot
probably honestly actually literally kind sort pretty quite well yeah okay ok gonna wanna start day days week weeks around
own look looking time first next few last little new seconds minutes years year ages exactly whole part three
let flat away proud off lose loved realized realize three thirty 30 60 hours hour'''.split())

# How he talks -> what the footage is tagged with
MORE = {
    'alarm': ['sunrise', 'dawn', 'early', 'car', 'dark'], '5am': ['sunrise', 'dawn', 'early', 'car', 'dark'],
    'morning': ['sunrise', 'dawn', 'coffee', 'early'], 'work': ['hi-vis', 'job', 'commute'],
    'job': ['hi-vis', 'work', 'commute'], 'dragging': ['tired', 'exhausted', 'car', 'commute'],
    'monday': ['car', 'commute', 'sunrise'],
    'fittest': ['flex', 'physique', 'training', 'shirtless'], 'fit': ['physique', 'training', 'gym'],
    'excited': ['excited', 'smiling', 'beach', 'sunrise'], 'torture': ['tired', 'exhausted'],
    'hours': ['work', 'commute', 'tired'],
    'spiral': ['night', 'deadpan', 'tired'], 'slow': ['sunrise', 'calm', 'ocean', 'golden'],
    'run': ['running', 'run', 'track', '5k'], 'running': ['running', 'run', 'track', '5k'],
    'goal': ['bench', 'gym', 'training', 'focus'], 'lock': ['laptop', 'working', 'desk', 'focus'],
    'breakfast': ['brunch', 'food', 'coffee', 'cafe', 'meal'], 'gym': ['gym', 'bench', 'training', 'session'],
    'session': ['deadlift', 'squat', 'gym', 'training'], 'training': ['gym', 'training', 'running', 'bike'],
    'bench': ['bench', 'bench press', 'barbell'],
    'press': ['bench', 'bench press'], }


# His own story words (injuries, lifts, races, the business) live in broll/words.local.json, which is git-ignored:
# {"words": {"knee": ["physio", "brace"]}, "payoff": ["lifted", "won"]}
_LOCAL = os.path.join(ac.ROOT, 'broll', 'words.local.json')
if os.path.exists(_LOCAL):
    _l = json.load(open(_LOCAL))
    MORE.update(_l.get('words', {}))
PAYOFF = set(['lifted', 'pr', 'proud'] + (json.load(open(_LOCAL)).get('payoff', []) if os.path.exists(_LOCAL) else []))


def keywords(text):
    out = []
    text = re.sub(r'\b(\d+)\s+(am|pm|k|kg|km)\b', r'\1\2', text.lower())        # "5 am" -> "5am"
    for w in re.findall(r"[a-z0-9']+", text):
        w = w.strip("'")
        if w and w not in STOP and len(w) > 1:
            out.append(w)
    return out


def entry_text(rel, e):
    moms = lib.moments_of(e)
    blob = ' '.join([e['desc'].lower(), ' '.join(e['tags']), ' '.join(e.get('people', [])),
                     os.path.splitext(rel)[0].replace('-', ' ')])
    blob = blob.replace('yard work', 'yardwork').replace('work boots', 'workboots')   # not his job ('work')
    return blob, moms


def term_hit(term, blob, stems):
    """Whole words only ('car' must not match 'carrying'); multi-word terms match as a phrase."""
    if ' ' in term:
        return re.search(r'\b' + re.escape(term) + r'\b', blob) is not None
    return re.search(r'\b' + re.escape(term) + r'\b', blob) is not None or lib._stem(term) in stems


RARITY = {}      # how specific a match is: a term found in few clips counts more than one found in many


def rarity(term, pool):
    if term not in RARITY:
        import math
        n = sum(1 for rel, e in pool.items() if term_hit(term, *_blob_stems(rel, e)))
        RARITY[term] = 0.0 if n == 0 else min(1.6, 0.4 + math.log(len(pool) / n) / 2.5)
    return RARITY[term]


_BS = {}


def _blob_stems(rel, e):
    if rel not in _BS:
        blob, _ = entry_text(rel, e)
        _BS[rel] = (blob, {lib._stem(x) for x in re.findall(r'[a-z0-9:]+', blob)})
    return _BS[rel]


def score(rel, e, slot_kw, ctx_kw, pool):
    blob, stems = _blob_stems(rel, e)
    moms = lib.moments_of(e)
    sc, why, slot_hit = 0.0, [], False
    for kw, weight in [(k, 1.0) for k in slot_kw] + [(k, 0.3) for k in ctx_kw]:
        terms = [kw] + MORE.get(kw, [])
        for j, t in enumerate(terms):
            if term_hit(t, blob, stems):
                sc += weight * (1.0 if j == 0 else 0.7) * rarity(t, pool)
                if weight == 1.0 and rarity(t, pool) >= 0.75:   # a specific thing he said, not a common word
                    slot_hit = True
                    why.append(kw if j == 0 else f'{kw}~{t}')
                break
    if not slot_hit:
        return 0.0, [], None                                     # must match something said in THIS shot
    best_m, best_ms = None, 0
    payoff = any(k in slot_kw for k in PAYOFF)
    for m in sorted(moms, key=lambda m: -(payoff and any(x in m['what'].lower() for x in ('the rep', 'rack', 'fired up')))):                                               # the moment of a video that matches best
        mt = m['what'].lower(); ms_ = {lib._stem(x) for x in re.findall(r'[a-z0-9:]+', mt)}
        hits = sum(1 for kw in slot_kw + ctx_kw if any(term_hit(t, mt, ms_) for t in [kw] + MORE.get(kw, [])))
        if payoff and any(x in mt for x in ('the rep', 'rack', 'fired up')):
            hits += 10                                           # the payoff line shows the lift itself, not the setup
        if hits > best_ms:
            best_m, best_ms = m, hits
    if best_m:
        sc += 0.3 * best_ms
    return sc, why, best_m


def main(video, args):
    base = re.sub(r'(_broll|_final)?\.mp4$', '', video)
    name = os.path.basename(base)[:-4] if base.endswith('_cut') else os.path.basename(base)
    shots_path = os.path.join(ac.OUT, name + '_shots.txt')
    if not os.path.exists(shots_path):
        sys.exit('Run tools/beats.py first (it writes ' + os.path.relpath(shots_path, ac.ROOT) + ').')
    minimum = float(args[args.index('--min') + 1]) if '--min' in args else 1.8   # his rule: talking beats a forced shot
    allow_ask = '--allow-ask' in args
    ws = json.load(open(base + '.words.json'))
    idx = lib.load()
    pool = {rel: e for rel, e in idx.items()
            if not any('logo' in p_ for p_ in e.get('people', []))          # employer logos never
            and not any(('possibly not him' in p_ or 'workmate' in p_) for p_ in e.get('people', []))
            and (allow_ask or all('spotter' in p_ or 'ask' not in p_ for p_ in e.get('people', [])))}   # spotters OK (2026-12-10)
    pool = {rel: e for rel, e in pool.items() if 'edited' not in e['tags'] and 'raw take' not in e['tags']}
    slots, sent_text = [], ''
    for line in open(shots_path):
        m = re.match(r'^\s*(\d+)\s+([\d.]+)-\s*([\d.]+)', line)
        if m:
            sent_a, sent_b = float(m.group(2)), float(m.group(3))
            sent_text = ' '.join(w['w'] for w in ws if sent_a <= w['a'] < sent_b)
            continue
        m = re.match(r'^\s+([\d.]+)\s+([\d.]+)\s+(b-roll|FACE)', line)
        if m:
            slots.append((float(m.group(1)), float(m.group(2)), m.group(3), sent_text, 'FLASH' in line))
    # His rule (2026-12-10): never use a clip twice unless it's absolutely necessary. In a video, a used clip is
    # only allowed again when nothing unused fits AND it's a different moment. Clips from his last 3 videos rank lower.
    usage_path = os.path.join(ac.ROOT, 'broll', 'usage.json')
    usage = json.load(open(usage_path)) if os.path.exists(usage_path) else {}
    recent_videos = [v for v in usage.get('_order', []) if v != name][-3:]
    used_lately = {c for v in recent_videos for c in usage.get(v, [])}
    plan, why, used = ['start  length  file  from'], [], {}             # clip -> moments already used
    face = 0
    for t, ln, kind, sent, flash in slots:
        said = ' '.join(w['w'] for w in ws if t - 0.25 <= w['a'] < t + ln)
        if kind == 'FACE':
            why.append(f'{t:6.2f} {ln:4.1f}  FACE (beat)          "{said}"'); face += 1; continue
        slot_kw = keywords(said)
        ctx_kw = [k for k in keywords(sent) if k not in slot_kw]
        fresh, reuse = [], []
        for rel, e in pool.items():
            sc, hit, mom = score(rel, e, slot_kw, ctx_kw, pool)
            if sc < minimum:
                continue
            if rel in used_lately:
                sc *= 0.6                                            # used in one of his last 3 videos
            if rel in used:
                start = mom['a'] if mom else 0.0
                if any(abs(start - u) < 1.0 for u in used[rel]):
                    continue                                         # never the same moment twice
                reuse.append((sc, rel, hit, mom))
            else:
                fresh.append((sc, rel, hit, mom))
        fresh.sort(key=lambda r: -r[0]); reuse.sort(key=lambda r: -r[0])
        pick = fresh[0] if fresh else (reuse[0] if reuse and reuse[0][0] >= minimum * 1.6 else None)
        if not pick:
            why.append(f'{t:6.2f} {ln:4.1f}  FACE (nothing fits)   "{said}"'); face += 1; continue
        sc, rel, hit, mom = pick
        e = idx[rel]
        frm = mom['a'] if mom else 0.0
        if e['kind'] == 'video' and frm + ln > e['seconds']:
            frm = max(0.0, e['seconds'] - ln - 0.05)
        again = rel in used
        used.setdefault(rel, []).append(frm)
        plan.append(f'{t:.2f}  {ln:.2f}  broll/{rel}  {frm}')
        why.append(f'{t:6.2f} {ln:4.1f}  {rel[:40]:<40} score {sc:.1f} on [{", ".join(hit) or "context"}]'
                   + (f' @ "{mom["what"]}"' if mom else '') + (' (REUSED: nothing else fits, different moment)' if again else '')
                   + f'  "{said}"')
    usage[name] = sorted(used)
    usage['_order'] = [v for v in usage.get('_order', []) if v != name] + [name]
    json.dump(usage, open(usage_path, 'w'), indent=1)
    open(os.path.join(ac.OUT, name + '_PLAN.txt'), 'w').write('\n'.join(plan) + '\n')
    open(os.path.join(ac.OUT, name + '_broll_why.txt'), 'w').write('\n'.join(why) + '\n')
    print('\n'.join(why))
    print(f'\n{len(plan) - 1} b-roll shots, {face} on his face. Saved edits/{name}_PLAN.txt and edits/{name}_broll_why.txt')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(os.path.abspath(sys.argv[1]), sys.argv[2:])
