#!/usr/bin/env python3
"""Read the energy of a story, sentence by sentence, and turn it into a shot plan (the story preset).

  python3 tools/beats.py edits/CLIP_cut.mp4 [BEATS.txt]
      -> edits/CLIP_shots.txt: every sentence with its measured energy (loudness, speed, pitch movement),
         its story beat, a target shot length, and shot slots with their times, ready to fill with b-roll.

BEATS.txt (optional, written by Claude from the script, one line per sentence number from the output):
    3 turn          # the story turns here: hold on his face, a beat of stillness
    7 low           # the low point: longest holds, slow push-in on his face
    9 punch         # a punchline: flash cuts (0.2-0.4s) on the key word
    12 payoff       # the payoff: back to faster cuts, then the callback
Beats: hook, setup, rise, turn, low, punch, payoff, callback. Unlabelled sentences use the measured energy.

What the measurements mean (from the storytelling reference, 2026-12-10):
- Faster talking gets LONGER shots (her cut rate dropped as speech sped up, r = -0.48): fast speech already
  carries energy, so the picture stays put and lets it land; slower, deliberate lines get more cuts.
- Reflective or emotional lines (quieter, flatter pitch) hold 1.8-3s.
- Punchlines and name drops get flash cuts (0.2-0.5s).
- Picture cuts don't wait for word starts: they land on the footage's moments and the voice runs straight over
  them (59% of her cuts were mid-word).
"""
import json, os, re, subprocess, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autocut as ac

FF = ac.BIN + '/ffmpeg'
# measured from two storytelling references: shots 1.3-1.4s typical, 0.6-2.1s range, 0.2-0.5s flashes
SHOT = {'hook': 0.8, 'setup': 1.4, 'rise': 1.1, 'turn': 2.0, 'low': 2.5, 'punch': 0.35, 'payoff': 1.0,
        'callback': 1.3}
FACE = {'turn', 'low'}          # beats that want his face, not b-roll


def audio(path):
    raw = subprocess.run([FF, '-v', 'error', '-i', path, '-map', '0:' + ac.audio_stream(path), '-vn', '-ac', '1',
                          '-ar', '16000', '-f', 's16le', '-'], capture_output=True).stdout
    return np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32)


def pitch_track(seg, sr=16000, hop=0.02):
    """Rough voice pitch every 20ms by autocorrelation (80-400 Hz); 0 where unvoiced."""
    n, out = int(0.04 * sr), []
    for i in range(0, len(seg) - n, int(hop * sr)):
        f = seg[i:i + n] - seg[i:i + n].mean()
        if np.sqrt(np.mean(f ** 2)) < 300:
            out.append(0); continue
        ac_ = np.correlate(f, f, 'full')[n - 1:]
        lo, hi = int(sr / 400), int(sr / 80)
        k = lo + int(np.argmax(ac_[lo:hi]))
        out.append(sr / k if ac_[k] > 0.3 * ac_[0] else 0)
    return np.array(out)


def sentences(ws, most=15):
    """Sentences by punctuation; a run with none is split at its biggest pause once it passes ~10 words."""
    out, cur = [], []
    for i, w in enumerate(ws):
        cur.append(w)
        nxt = ws[i + 1] if i + 1 < len(ws) else None
        gap = (nxt['a'] - w['b']) if nxt else 9
        if re.search(r'[.?!]$', w['w']) or (len(cur) >= 10 and (gap > 0.12 or re.search(r',$', w['w'])))\
                or len(cur) >= most or (nxt and nxt['w'][:1].isupper() and len(cur) >= 6 and nxt['w'] != 'I'):
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


def main(video, beats_path=None):
    base = re.sub(r'(_broll|_final)?\.mp4$', '', video)
    name = os.path.basename(base)[:-4] if base.endswith('_cut') else os.path.basename(base)
    ws = json.load(open(base + '.words.json'))
    a = audio(video)
    labels = {}
    if beats_path:
        for line in open(beats_path):
            p = line.split('#')[0].split()
            if len(p) >= 2:
                labels[int(p[0])] = p[1]
    rows = []
    for i, s in enumerate(sentences(ws), 1):
        t0, t1 = s[0]['a'], s[-1]['b']
        seg = a[int(t0 * 16000):int(t1 * 16000)]
        loud = 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-6) if len(seg) else 0
        rate = len(s) / max(0.3, t1 - t0) * 60
        pt = pitch_track(seg)
        voiced = pt[pt > 0]
        move = float(np.std(12 * np.log2(voiced / np.median(voiced)))) if len(voiced) > 5 else 0.0   # semitones
        rows.append(dict(n=i, a=t0, b=t1, loud=loud, rate=rate, move=move, text=' '.join(w['w'] for w in s)))
    L = np.array([r['loud'] for r in rows]); R = np.array([r['rate'] for r in rows]); M = np.array([r['move'] for r in rows])
    z = lambda x: (x - x.mean()) / (x.std() + 1e-6)
    energy = 0.45 * z(L) + 0.35 * z(M) + 0.2 * z(R)          # how alive the line sounds
    out = [f'# Beats for {name}: energy is loudness + pitch movement + speed, relative to the rest of this video', '']
    for r, e in zip(rows, energy):
        beat = labels.get(r['n'])
        if not beat:
            beat = 'hook' if r['n'] == 1 else ('low' if e < -1.0 else 'rise' if e > 0.8 else 'setup')
        shot = SHOT[beat]
        if beat in ('setup', 'rise') and r['rate'] > np.median(R) * 1.15:
            shot *= 1.35                                         # fast talk: let the shot hold
        slots, t = [], r['a']
        if beat in FACE:                                         # his face for the first 2.5-4s, then back to b-roll
            hold = min(r['b'] - r['a'], 4.0 if beat == 'low' else 2.5)
            slots = [(r['a'], hold, 'FACE (hold, no b-roll' + (', slow push-in' if beat == 'low' else '') + ')')]
            t = r['a'] + hold
            while t < r['b'] - 0.15:
                ln = min(1.6, r['b'] - t)
                slots.append((t, ln, 'b-roll')); t += ln
        elif beat == 'punch':                                    # normal shots, then 3 flash cuts on the last words
            flash_from = max(r['a'], r['b'] - 3 * SHOT['punch'])
            while t < flash_from - 0.15:
                ln = min(1.0, flash_from - t)
                slots.append((t, ln, 'b-roll')); t += ln
            while t < r['b'] - 0.1:
                ln = min(SHOT['punch'], r['b'] - t)
                slots.append((t, ln, 'b-roll FLASH')); t += ln
        else:
            while t < r['b'] - 0.15:
                ln = min(shot, r['b'] - t)
                slots.append((t, ln, 'b-roll'))
                t += ln
        out.append(f"{r['n']:>2}  {r['a']:6.2f}-{r['b']:6.2f}  energy {e:+.1f} (loud {r['loud']:.0f}dB, {r['rate']:.0f} wpm, "
                   f"pitch moves {r['move']:.1f} st)  -> {beat}, shots ~{shot:.1f}s")
        out.append(f"      \"{r['text'][:110]}\"")
        for s0, ln, what in slots:
            out.append(f'      {s0:6.2f}  {ln:4.1f}  {what}')
        out.append('')
    path = os.path.join(ac.OUT, name + '_shots.txt')
    open(path, 'w').write('\n'.join(out) + '\n')
    print('\n'.join(out))
    print('Saved', path)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else None)
