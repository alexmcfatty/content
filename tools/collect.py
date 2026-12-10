#!/usr/bin/env python3
"""Collect what he dropped into the Content Inbox (iCloud Drive, also on his Desktop) and file it.

  python3 tools/collect.py
      -> "1 Edit these"       -> raw/            (clips to edit)
         "2 B-roll"           -> broll/drop/     (then /sort tags them)
         "3 Reference videos" -> raw/research/   (styles to study)
      Prints what moved. Files still downloading from iCloud, or still being written, are left for next time.

From his phone: Photos > select > Share > Save to Files > iCloud Drive > Content Inbox > the right folder.
"""
import os, shutil, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INBOX = os.path.expanduser('~/Library/Mobile Documents/com~apple~CloudDocs/Content Inbox')
ROUTES = {'1 Edit these': 'raw', '2 B-roll': 'broll/drop', '3 Reference videos': 'raw/research'}
MEDIA = ('.mov', '.mp4', '.m4v', '.jpg', '.jpeg', '.png', '.heic', '.webp')


def settled(path):
    """Fully synced and not still growing (iCloud placeholders are '.name.icloud' files and are skipped)."""
    s1 = os.path.getsize(path)
    time.sleep(0.4)
    return s1 > 0 and s1 == os.path.getsize(path)


def main():
    if not os.path.isdir(INBOX):
        sys.exit('No Content Inbox in iCloud Drive yet.')
    moved, waiting = {}, 0
    for sub, dest in ROUTES.items():
        src_dir = os.path.join(INBOX, sub)
        if not os.path.isdir(src_dir):
            continue
        for f in sorted(os.listdir(src_dir)):
            p = os.path.join(src_dir, f)
            if f.startswith('.'):
                waiting += f.endswith('.icloud')                     # still downloading from iCloud
                continue
            if not f.lower().endswith(MEDIA) or not os.path.isfile(p):
                continue
            if not settled(p):
                waiting += 1; continue
            out_dir = os.path.join(ROOT, dest)
            os.makedirs(out_dir, exist_ok=True)
            out = os.path.join(out_dir, f)
            n = 2
            while os.path.exists(out):
                b, e = os.path.splitext(f)
                out = os.path.join(out_dir, f'{b}-{n}{e}'); n += 1
            shutil.move(p, out)
            moved.setdefault(dest, []).append(os.path.basename(out))
    if not moved:
        print('Content Inbox is empty' + (f' ({waiting} still syncing from iCloud)' if waiting else '') + '.')
    for dest, files in moved.items():
        print(f'{len(files)} -> {dest}/: ' + ', '.join(files[:8]) + (' ...' if len(files) > 8 else ''))
    if waiting and moved:
        print(f'{waiting} more still syncing from iCloud: run again in a minute.')


if __name__ == '__main__':
    main()
