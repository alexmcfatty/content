# Editing rules

Claude follows these when cutting a video. Every edit sent back adds a rule.
The script rules (voice, banned words, hard rules) are in `rules.txt`; these are about the edit.

## Pace
1. The first word is spoken within 0.1s of the video starting (2026-12-10; `check` fails it otherwise). No intro, no "hey guys", no breath before it.
2. The hook's question is answered within ~5 seconds. Never stack two open loops before closing one.
3. Cut every pause longer than ~0.2s (tighter than before, approved 2026-12-09 after comparing 0.35s and 0.2s cuts) and every "um"/"uh". Keep a pause only when it's the point (e.g. after "For 42."). Never go tighter than 0.2s with a 0.06s pad: at 0.12s real words started dropping.
4. The screen changes at least every 3 seconds, every video (2026-12-10; `check` fails any longer hold). A change is: b-roll, a PiP box, on-screen text, a graphic (bar, tick, cross, arrow), a reframe, or the push-in. Fast sections change every 1–2s. A jump cut alone doesn't count. The one exception is a moment that is the point (the real reaction, a lift or run in one take): hold it and say so.
5. No length target (2026-12-10). The video is as long as the story needs and not a second longer.

## Look
6. Captions: clean, plain, centred, one short line (about 4 words). No bouncing, no word-by-word pop, no emojis, no colour-per-word.
7. Cut around on him (2026-12-10): every talking-head video uses `cutaround`, so the framing changes every 1.3–2.4s on a word start, cycling wide / medium / tight with slight left-right shifts. Tight shots move up so his face never drops onto the captions. Still only one animated zoom (the push-in), saved for the low point.
8. Text stays in the top two-thirds and off the right edge (the app buttons cover the bottom and right). Captions and the hook each sit in one fixed spot for the whole video, never moving, chosen so they're off his face at least 95% of the time (`finish` places them from face tracking).
9. On-screen numbers for anything that matters: weights, times, paces, dates.
10. Old horizontal clips: crop to 9:16 or blurred background fill, never black bars.

## The on-screen hook (the most important part of the video)
H1. Every video has on-screen hook text on the very first frame (0.0s), held 2–3s, with captions hidden under it.
H2. Readable in under a second: 7 words max, ideally 3–5. Big, plain, his style (no emojis, no hype words).
H3. It creates a gap the viewer needs closed: a contradiction ("STRONGEST IN THE GYM. SLOWEST ON THE TRACK."), a specific number, a stake, or a question he's actually going to answer. Never a summary or a topic label ("MY TRAINING UPDATE").
H4. It adds to the spoken first line, it doesn't repeat it word for word. Spoken line and text together should make one sharp idea.
H5. Specific beats general: real numbers, real names of things (the event, the weight, the pace). Every number true (rule 15).
H6. The first frame itself has to look like something is happening: his face close and mid-sentence, or the most striking shot in the video. Never a static or empty frame. Pick it with `frames --hook`.
H7. No bait he doesn't pay off. The answer lands by ~5s (rule 2).
H8. Write 3 hook text options for each video with a pick and the reason; he chooses or Claude uses the pick.

## Graphics and AI visuals
G1. A graphic lands exactly when the thing is said (within 0.2s of the word) and shows the same thing, never a different point.
G2. Progress bars for anything with a start and a target (pace, weight, days to race). Real numbers only.
G3. Tick for a yes/done/pass, cross for a no/fail/myth, arrow to point at him or something in frame. One graphic on screen at a time.
G3a. Big full-screen cards for the moments that matter most (2026-12-10; toned down same day: "slightly overkill"), about one every 12–15 seconds, never more than one in any 10 seconds, and never two kinds in a row: `stat` (the one number that makes the point, counting up), `vs` (any either/or or contrast), `ring` (progress toward a goal as a %), `list` (2–4 things: requirements, steps, reasons). Each holds 2–3s, long enough to read.
G3b. Vary the graphics. Never the same graphic type twice in a row, and use at least 3 different types in any video over 20s. Between cards, use small graphics (tick, cross, arrow, bar) and the cut-around.
G3c. Chop and change the look (2026-12-10). Four styles: `hud` (dark glass, cyan glow), `clean` (white cards, orange), `bold` (yellow blocks, black), `mono` (black, white, minimal). Each video gets one style, rotating so back-to-back posts look different; pick one on purpose when it fits the video's mood (bold for gym and lifting, clean for calm or personal, hud for numbers and training data, mono for serious). Inside a video the entry animation and the card backgrounds rotate on their own. `style mix` (a new look every graphic) only for a fast, high-energy video.
G4. AI-generated visuals are illustrations only: a scene, a metaphor, a concept (e.g. a lone runner at dawn for "the road to the marathon"). Never fake evidence: no fake screenshots, results, times, receipts, documents, people he knows, or anything a viewer would take as real (rules 13–15). Real proof stays real footage or screenshots.
G5. AI visuals match one look across a video: photographic, natural light, no text inside the image, no logos.

## Sound
11. Music low under talking, and cut dead for a lift or a big moment. Real sound (bar clank, breathing) beats sound effects.
12. Use the phone's stereo track, not the spatial audio track (sounds echoey outside Photos).

## Honesty
13. Lifts and runs are one unbroken shot. Never trim a rep to make it look better, and post misses the same as makes.
13a. Clipping a moment out of lift footage (2026-12-10): when the lift is the proof (showing he made the lift), use the whole rep unbroken, unrack to rack. A short moment on its own (just the rack, the celebration, the setup) is fine as b-roll only when he's mentioning it in passing, and never cut so it looks like a full or different lift.
14. No reaction faces, fake laughs or added "shocked" moments. The real reaction or nothing.
15. Every number on screen is real. If unsure, leave it off.

## Talking-head opinion videos (from @richiesjournal, studied 2026-11-27)
For sit-down opinion videos (e.g. "Passion for men"), where it's mostly his face talking:
16. Keep his face full-screen the whole time. Illustrate with a picture-in-picture box in the top third instead of cutting away. The face carries trust; the box carries the point.
17. Swap the box every 2–4 seconds, matched to the line being said. It can be literal (a screenshot of his watch, the 180 lift, an old photo) or a plain illustrative image (e.g. a tangled maze for "confused"). One box at a time, never stacked over his face.
18. Show receipts in the first 5 seconds when he claims something: the screenshot, the clip or the note, on screen as he says it. Shown, never bragged about (no follower or view counts in his own videos).
19. Talking-head shots: a plain background, natural hand movement, and the phone at eye level. No B-roll needed to keep it moving when the boxes are changing.
20. The PiP boxes are done by `autocut.py finish` (`box` lines in the finish plan), so these videos skip the b-roll step.

## Music
21. No music in the exported file. The trending sound is added in the TikTok/Instagram app, kept low under his voice (rule 11 still applies there).
