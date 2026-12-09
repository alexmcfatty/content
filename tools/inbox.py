#!/usr/bin/env python3
"""Inbox for new clips: notices videos dropped in raw/, waits until they've finished copying, then runs the
free local steps (transcribe with Whisper, pull still frames) and records them in edits/inbox.json.
Claude does the editing decisions afterwards (see the /queue and /inbox skills).

Usage:
  python3 tools/inbox.py scan      # process anything new (safe to run any time, or from a watcher)
  python3 tools/inbox.py status    # what's in the inbox and where each clip is up to
  python3 tools/inbox.py order     # the new clips in the order they were recorded (earliest first)
  python3 tools/inbox.py join OUT NAME1 NAME2 ...  # join already-cut clips (edits/NAME_cut.mp4) in that order
                                   # -> edits/OUT_cut.mp4, with OUT_cut.srt and OUT_cut.words.json on the joined timeline
  python3 tools/inbox.py queued NAME # note that a dashboard task exists for the clip
  python3 tools/inbox.py done NAME # mark a clip finished so it is not offered again

States: new -> ready (transcribed, frames pulled) -> queued (a task exists on the dashboard) -> done.
Nothing here uploads anything or touches the internet. Clips, transcripts and frames stay on this Mac.
"""
import fcntl
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, 'raw')
EDITS = os.path.join(ROOT, 'edits')
SCRIPTS = os.path.join(RAW, 'scripts')  # inside raw/, which is git-ignored
STATE = os.path.join(EDITS, 'inbox.json')
LOCK = os.path.join(EDITS, '.inbox.lock')
VIDEO = ('.mov', '.mp4', '.m4v')


def load():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {'clips': {}}


def save(state):
    os.makedirs(EDITS, exist_ok=True)
    tmp = STATE + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(state, f, indent=1, sort_keys=True)
    os.replace(tmp, STATE)


def notify(msg):
    # A desktop notification on this Mac. Harmless if it fails.
    try:
        subprocess.run(['osascript', '-e', 'display notification %s with title "Content Bank"' % json.dumps(msg)],
                       check=False, timeout=10)
    except Exception:
        pass


def duration(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def recorded(path):
    """When the clip was recorded: the phone's own timestamp if it has one, else the file's date."""
    r = subprocess.run(['ffprobe', '-v', 'quiet', '-print_format', 'json', '-show_entries', 'format_tags', path],
                       capture_output=True, text=True)
    try:
        tags = json.loads(r.stdout).get('format', {}).get('tags', {})
    except ValueError:
        tags = {}
    for key in ('com.apple.quicktime.creationdate', 'creation_time'):
        v = tags.get(key)
        if v:
            from datetime import datetime
            v = v.split(';')[0].strip().replace('Z', '+00:00')
            for fmt in (None,):
                try:
                    return datetime.fromisoformat(v).timestamp()
                except ValueError:
                    pass
    return os.path.getmtime(path)


def find_script(stem):
    for ext in ('.txt', '.md'):
        p = os.path.join(SCRIPTS, stem + ext)
        if os.path.exists(p):
            return os.path.relpath(p, ROOT)
    return None


def stable(path):
    # A clip still copying (AirDrop, iCloud, a phone sync) grows. Only touch it once the size holds still.
    try:
        a = os.path.getsize(path)
        time.sleep(6)
        return a > 0 and a == os.path.getsize(path)
    except OSError:
        return False


def scan():
    os.makedirs(EDITS, exist_ok=True)
    lock = open(LOCK, 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print('Another scan is already running.')
        return
    state = load()
    clips = state['clips']
    new_ready = []
    if not os.path.isdir(RAW):
        print('No raw/ folder yet.')
        return
    for fn in sorted(os.listdir(RAW)):
        path = os.path.join(RAW, fn)
        stem, ext = os.path.splitext(fn)
        if not os.path.isfile(path) or ext.lower() not in VIDEO or fn.startswith('.'):
            continue
        c = clips.get(fn)
        if c is None:
            # Clips that were edited before the inbox existed are recorded as done, not re-offered.
            if os.path.exists(os.path.join(EDITS, stem + '_cut.mp4')):
                clips[fn] = {'status': 'done', 'note': 'edited before the inbox existed'}
                continue
            c = clips[fn] = {'status': 'new', 'seen': time.strftime('%Y-%m-%d %H:%M')}
        if c['status'] != 'new':
            continue
        if not stable(path):
            print('Still copying, will check again:', fn)
            continue
        print('Processing', fn)
        txt = os.path.join(EDITS, stem + '.txt')
        if not os.path.exists(txt):
            r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'autocut.py'), 'transcribe', path],
                               capture_output=True, text=True)
            if r.returncode != 0 or not os.path.exists(txt):
                c['status'] = 'error'
                c['note'] = (r.stderr or r.stdout or 'transcribe failed')[-300:]
                print('  transcribe failed:', c['note'])
                save(state)
                continue
        subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'autocut.py'), 'frames', path, '--every', '2'],
                       capture_output=True, text=True)
        c['status'] = 'ready'
        c['transcript'] = os.path.relpath(txt, ROOT)
        c['script'] = find_script(stem)
        c['ready'] = time.strftime('%Y-%m-%d %H:%M')
        new_ready.append(fn)
        save(state)
    save(state)
    if new_ready:
        msg = '%d clip%s ready to edit: %s' % (len(new_ready), '' if len(new_ready) == 1 else 's', ', '.join(new_ready[:3]))
        print(msg)
        notify(msg + '. Say /inbox in Claude to edit now.')
    else:
        print('Nothing new.')


def order():
    state = load()
    rows = []
    for fn, c in state['clips'].items():
        if c['status'] in ('ready', 'queued'):
            path = os.path.join(RAW, fn)
            if os.path.exists(path):
                c['recorded'] = recorded(path)
                rows.append((c['recorded'], fn))
    save(state)
    rows.sort()
    for t, fn in rows:
        print('%s  %s' % (time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t)), fn))
    if not rows:
        print('No new clips.')


def srt_time(t):
    ms = int(round(t * 1000))
    return '%02d:%02d:%02d,%03d' % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def parse_srt_time(x):
    h, m, rest = x.split(':')
    sec, ms = rest.split(',')
    return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000.0


def join(out, names):
    parts = []
    for n in names:
        stem = os.path.splitext(n)[0]
        mp4 = os.path.join(EDITS, stem + '_cut.mp4')
        if not os.path.exists(mp4):
            print('Missing cut:', mp4)
            return
        parts.append(stem)
    listfile = os.path.join(EDITS, '.join_%s.txt' % out)
    with open(listfile, 'w') as f:
        for stem in parts:
            f.write("file '%s'\n" % os.path.join(EDITS, stem + '_cut.mp4').replace("'", "'\\''"))
    target = os.path.join(EDITS, out + '_cut.mp4')
    r = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', listfile,
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-c:a', 'aac', '-b:a', '192k', target],
                       capture_output=True, text=True)
    os.remove(listfile)
    if r.returncode != 0:
        print('ffmpeg failed:', r.stderr[-300:])
        return
    words, srt, offset, idx = [], [], 0.0, 1
    for stem in parts:
        base = os.path.join(EDITS, stem + '_cut')
        try:
            for w in json.load(open(base + '.words.json')):
                words.append({'w': w['w'], 'a': round(w['a'] + offset, 3), 'b': round(w['b'] + offset, 3)})
        except (OSError, ValueError):
            pass
        try:
            for block in open(base + '.srt').read().strip().split('\n\n'):
                lines = block.split('\n')
                if len(lines) >= 3 and '-->' in lines[1]:
                    a, b = [parse_srt_time(x.strip()) for x in lines[1].split('-->')]
                    srt.append('%d\n%s --> %s\n%s\n' % (idx, srt_time(a + offset), srt_time(b + offset), '\n'.join(lines[2:])))
                    idx += 1
        except OSError:
            pass
        offset += duration(base + '.mp4')
    json.dump(words, open(os.path.join(EDITS, out + '_cut.words.json'), 'w'))
    open(os.path.join(EDITS, out + '_cut.srt'), 'w').write('\n'.join(srt))
    print('Joined %d clips, %.1fs -> %s' % (len(parts), offset, os.path.relpath(target, ROOT)))


def status():
    clips = load()['clips']
    if not clips:
        print('Inbox is empty.')
    for fn, c in sorted(clips.items()):
        print('%-8s %-24s %s' % (c['status'], fn, ('script: ' + c['script']) if c.get('script') else ('no script' if c['status'] in ('ready', 'queued') else c.get('note', ''))))


def mark(name, status_):
    state = load()
    for fn in list(state['clips']):
        if fn == name or os.path.splitext(fn)[0] == name:
            state['clips'][fn]['status'] = status_
            save(state)
            print('Marked %s: %s' % (status_, fn))
            return
    print('No such clip:', name)


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'
    if cmd == 'scan':
        scan()
    elif cmd == 'status':
        status()
    elif cmd == 'order':
        order()
    elif cmd == 'join' and len(sys.argv) > 3:
        join(sys.argv[2], sys.argv[3:])
    elif cmd in ('done', 'queued') and len(sys.argv) > 2:
        mark(sys.argv[2], cmd)
    else:
        print(__doc__)
