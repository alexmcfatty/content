# Style: b-roll storytelling, "tahlia" (`preset story` or `preset tahlia` in the finish plan)

Studied 2026-12-10 from two storytelling reels by one creator (tahlia.kennedy: 66s and 53s, screen recordings in
`raw/research/`), measured shot by shot with word timings. Copy the editing style, not her content or people.
Use it for storytimes and life montages.

## What defines it (measured)
- **The story is told over b-roll.** His voice carries the whole video; the screen is almost all footage of the
  thing he's describing (40-50 different shots a minute). His face to camera only for the turns and low points.
- **Shots are 1.3-1.4s typically**, 0.6-2.1s range, with 0.2-0.5s flash cuts on punchlines and name drops.
- **The voice runs over the cuts** (J/L-cuts): about half the picture cuts land in the middle of a word. Cuts
  follow the footage (an action, a look, a step), not the syllables. Most sentences start on a new shot.
- **Faster talking gets longer shots** (her cut rate fell as she sped up, r = -0.48); slow, deliberate lines get
  more cuts. Reflective lines hold longer (1.6-2.2s through the middle of a story).
- **~245 words a minute**, no pauses (a tight voiceover).
- **First frame:** the subject in motion toward the camera, golden light or mid-action, with the opening line on
  screen ("I turned / 22 this week", "this is / LULU"). The first line introduces who or what the story is about.
- **Captions (his version, 2026-12-10): one word at a time, dead centre of the screen**, as spoken, white semibold
  with a soft shadow. Emphasis words bigger. (The reference moves 1-2 word captions around the frame; he prefers
  them fixed in the centre.)
- **Build-ups for the big line:** the words stack on screen as they're said ("how the" / "f*ck" / "am I" /
  "already 22?"), with the key word big.
- **Name labels:** a tilted name with an arrow pointing at the person ("LULU", "Lu x2").
- **Stamps and quotes:** a time stamp when the story jumps ("398 days ago"), a quote on screen for the line that
  sums it up ("comparison is the thief of joy").
- **The ending calls back to the opening** ("Lux2"), so the video loops.

## How we do it
1. Cut with `wordcut` (no pauses), as always.
2. `python3 tools/beats.py edits/NAME_cut.mp4 edits/NAME_BEATS.txt` reads each sentence's energy (loudness, pitch
   movement, speed) and writes `edits/NAME_shots.txt`: a beat and a shot plan per sentence. Label the beats first in
   `NAME_BEATS.txt` from the script (hook, setup, rise, turn, low, punch, payoff, callback); unlabelled sentences use
   the measured energy. Turns and low points hold his face 2.5-4s (low points with a slow push-in), punchlines get
   three flash cuts on the last words.
3. Fill every b-roll slot from the library (`tools/library.py search`, by meaning, using clip moments), one clip per
   slot, never the same shot twice in a row. Write it as the b-roll plan and run `autocut.py broll`.
4. Finish plan:

       preset  story
       emph    worst,100                                   # these words show bigger in the captions
       build   0.0 4.5 This year's been | the best year | *and the worst*     # stacking hook, *big* line
       label   12.0 14.0 MATE                              # tilted name label + arrow at the face on screen
       stamp   34.7 37.5 September · the setback    # time / place stamp when the story jumps
       quote   66.4 71.0 the best month of my life         # the line that sums it up, captions hidden under it
       pushin  45.0 49.0 0.06                              # the low point: hold his face, slow push-in

5. End on a callback to the opening line or shot (the one place a repeat is the point).

Never the same clip twice otherwise (rule G0a): a clip comes back only when nothing else fits and it's a
different moment, and `autobroll.py` flags it.

Hard cuts only, no sound effects; 1.1x like every video. Honesty rules still apply: a lift shown as proof stays
one unbroken rep (13a), and every number and date on screen is real.
