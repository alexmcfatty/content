# Style: aidendjohnston (`preset aiden` in the finish plan)

Studied 2026-12-10 from three of his talking-to-camera reels (96s, 53s, 60s; screen recordings in `raw/research/`),
frame by frame at 60fps, with word timings and audio measured. Copy the editing style, never his branding, logos,
fonts he owns, memes or other people's clips.

## The first 3 seconds (the part that matters most)
1. **Hook box from frame 1, no animation.** A white box with near-square corners (about 6px) at the very top, black
   text in a regular/medium weight (not bold), sentence case, often all lowercase ("literally the easiest side
   hustle"), 1-2 lines. It holds 3-6 seconds and leaves on a cut.
2. **First word at 0.00s, and it's a punch:** a bold claim about himself ("I'm crazy. I'm not normal."), a famous
   name ("Everyone knows Roy Lee…") or a money question ("Do you want to make an extra $3,000 a month?").
3. **The picture changes within 0.4s, then every 0.7-1s.** A jump zoom (wide → medium → close in the first 1.5s),
   a card on the first name or claim, or a split screen.
4. Captions from frame 1 (below).

## Measured rules for the rest (what his editing software is almost certainly doing)
- **Everything is snapped to the transcript.** 80-90% of pop-ups and cuts land within 120ms of a word start,
  typically 30-60ms *before* it. That's code placing events from word timestamps, not hand editing.
- **Hard cuts only.** Cards, panels, badges and the hook box appear in one frame and vanish in one frame. No fades,
  slides, pops or zooms on overlays. No transitions.
- **No sound effects.** No whooshes or pops on cuts or cards (audio measured at every event). Just his voice.
- **No pauses.** ~230 words a minute, nothing over 0.3s of silence, every breath cut.
- **Jump zooms between 2-3 framings of one take** (wide, medium, close), hard, at phrase starts, every 1.6-2.9s.
  Overlays tend to leave exactly on a jump cut.
- **Captions:** ALL CAPS, heavy white with a dark outline, 1-3 words, cut at phrase breaks; a long word gets its
  own caption ("DISADVANTAGES"); a chunk never ends on a little word ("the", "to"). Fixed spot about two-thirds
  down, over his chest. Quick ~2-frame cross-fade between chunks.
- **What pops up, and when:**
  - Rounded photo/logo/screenshot **cards** the instant he names a person, company, app or claim, often two side by
    side (person + logo), held ~1-1.5s. New one every ~1.2-1.8s in the busiest parts.
  - **Data panels**: a full-width white block over the top ~third: a huge bold number ("$700,000"), a small grey
    unit ("a year"), a solid black badge added as a second step when he says it ("top 1%"), and a tiny grey source
    line ("IRS, tax year 2023"). Held 2-5s.
  - **Dot grids**: "A room of 100" (little people, one red), then "A room of 10,000" (a sea of grey dots, one red).
  - **Comparison cards**: two people side by side with labels and black badges ("Jeff Bezos" vs "Median American",
    "24 hours").
  - **Split screen**: other footage across the top half while he keeps talking in the bottom half.
  - **Full-screen cutaways**: old footage, DMs, tweets, headlines, for 1-2s.
  - **Stacking number notes** when he does maths ("$100 x 30 days = $3,000", then "x 5 a day = $15,000").
- The panels cite real sources. Every number he shows is a real, checkable number.

## How we do it (with his b-roll, which the original doesn't have)
In `edits/NAME_FINISH.txt`:

    preset  aiden                                      # caps phrase captions, hard cuts, snapping, jump zooms
    hookbox 0    3.4  Why running and benching don't mix
    split   1.0  3.0  broll/clip.mp4 8                 # footage across the top half
    card    3.4  5.5  broll/clip.mp4 right 20          # receipt card (left/right/center, [from] for video stills)
    panel   10.7 15.5 100kg x 10 | on the bench | + a sub-3 marathon@13.6 | source line
    dots    8.0  10.6 100 | A room of 100              # only when the number is real
    note    12.4 15.5 Bench 100kg x 10                 # stacking number notes

The preset turns on jump zooms automatically (every 1.4-3.0s, three framings) and snaps every overlay to ~40ms
before the nearest word. Cut with `wordcut` so no pause survives; first word at 0.0.

Material for receipts, in order: his b-roll library (real clips and photos) → screenshots he provides (Strava,
results, messages with names hidden) → logos of things he names → data panels for numbers. Never invent a number,
a source or a "room of 100" statistic: rule 15 applies.

Never the same clip twice in a video (rule G0a): every card, split and cutaway uses a different clip unless it's
absolutely necessary and a different moment.

Not copied: memes, emoji animations, other people's clips.
