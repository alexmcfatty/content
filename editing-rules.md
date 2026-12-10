# Editing rules

Claude follows these when cutting a video. Every edit sent back adds a rule.
The script rules (voice, banned words, hard rules) are in `rules.txt`; these are about the edit.

**Default look (2026-12-10): the aiden style** (`styles/aidendjohnston.md`, `preset aiden`, on by default in `finish`).
Where a rule below was changed to match it, the date says so. `preset none` in a plan brings back the older look
for one video (rules 6-7 old versions, G3a-G3c cards).

## Pace
1. The first word is spoken within 0.1s of the video starting (2026-12-10; `check` fails it otherwise). No intro, no "hey guys", no breath before it.
2. The hook's question is answered within ~5 seconds. Never stack two open loops before closing one.
3. No pauses (2026-12-10, aiden style): nothing over ~0.3s of silence, every "um"/"uh" and breath gone, ~220+ words a minute after the 1.1x. Cut with `wordcut` (keeps each word whole, joins only tiny gaps) rather than tightening `cut` past 0.2s: at 0.12s with `cut`, real words started dropping. After cutting, listen-check the transcript of the cut for clipped words. Keep a pause only when it's the point (e.g. after "For 42.").
4. The screen changes at least every 3 seconds, every video (2026-12-10; `check` fails any longer hold). A change is: b-roll, a PiP box, on-screen text, a graphic (bar, tick, cross, arrow), a reframe, or the push-in. Fast sections change every 1–2s. A jump cut alone doesn't count. The one exception is a moment that is the point (the real reaction, a lift or run in one take): hold it and say so.
5a. Every video plays at 1.1x (2026-12-10): `finish` speeds up the finished edit as its last step, voice pitch kept. Write plans on the normal-speed timeline; `speed 1.0` in a plan turns it off for one video.
5. No length target (2026-12-10). The video is as long as the story needs and not a second longer.

## Look
6. Captions (2026-12-10, aiden style): ALL CAPS, heavy white with a thick dark outline, 1-3 words on one line, split at phrase breaks; a long word gets its own caption; a chunk never ends on a little word ("the", "to"). Still no bouncing, no word-by-word pop, no emojis, no colour-per-word.
7. Jump zooms (2026-12-10, aiden style): hard cuts between three framings of the same shot (wide, medium, close) every 1.4-3.0s on a word start, and overlays leave on one of those cuts. Tight shots move up so his face never drops onto the captions. No animated zooms at all except, rarely, one push-in on the low point.
7a. Hard cuts only (2026-12-10, aiden style): every card, panel, badge, split and the hook box appears in one frame and leaves in one frame. No fades, slides or pops, no transitions, no sound effects.
7b. Snap to the words (2026-12-10, aiden style): every overlay and cut lands about 40ms before the word it belongs to (`finish` does this from the word timings).
8. Text stays in the top two-thirds and off the right edge (the app buttons cover the bottom and right). Captions and the hook each sit in one fixed spot for the whole video, never moving, chosen so they're off his face at least 95% of the time (`finish` places them from face tracking).
9. On-screen numbers for anything that matters: weights, times, paces, dates.
10. Old horizontal clips: crop to 9:16 or blurred background fill, never black bars.

## The on-screen hook (the most important part of the video)
H1. Every video has the hook box on the very first frame (0.0s) (2026-12-10, aiden style): a white box with near-square corners pinned at the very top, plain black text, regular weight, sentence case or all lowercase, held 3-6s and leaving on a cut. Captions keep running under it.
H2. Readable in under a second: 7 words max, ideally 3–5. Plain, his voice (no emojis, no hype words). One key word in capitals is fine ("Why running and benching DON'T mix").
H2a. The first spoken word at 0.00s is a punch (2026-12-10): a bold claim about himself, a name people know, or a direct question with a number in it. The picture changes within 0.4s (a jump zoom or a card), then every 0.7-1s for the first 3 seconds.
H3. It creates a gap the viewer needs closed: a contradiction ("STRONGEST IN THE GYM. SLOWEST ON THE TRACK."), a specific number, a stake, or a question he's actually going to answer. Never a summary or a topic label ("MY TRAINING UPDATE").
H4. It adds to the spoken first line, it doesn't repeat it word for word. Spoken line and text together should make one sharp idea.
H5. Specific beats general: real numbers, real names of things (the event, the weight, the pace). Every number true (rule 15).
H6. The first frame itself has to look like something is happening: his face close and mid-sentence, or the most striking shot in the video. Never a static or empty frame. Pick it with `frames --hook`.
H7. No bait he doesn't pay off. The answer lands by ~5s (rule 2).
H8. Write 3 hook text options for each video with a pick and the reason; he chooses or Claude uses the pick.

## Graphics and AI visuals
G0. B-roll only when it shows what he's saying in that moment (2026-12-10, his words: "I'd rather you show me talking than force a b-roll clip"). Picked by `tools/autobroll.py` from the words spoken during each shot, matched to the library by meaning; if nothing actually fits, it stays on his face. Never a loosely related or random filler shot.
G0a. Never use a clip twice (2026-12-10, both styles: aiden and tahlia). In one video, every b-roll shot, card, split and box uses a different clip. A clip comes back only when it's absolutely necessary: nothing else in the library shows that line AND it's a different moment of the clip (e.g. the unrack, then the rack). Clips from his last 3 videos are used only when nothing fresher fits (`autobroll.py` tracks this in `broll/usage.json`). Every reuse is flagged on the review sheet.
G1. A graphic lands exactly when the thing is said (within 0.2s of the word) and shows the same thing, never a different point.
G2. Progress bars for anything with a start and a target (pace, weight, days to race). Real numbers only.
G3. Tick for a yes/done/pass, cross for a no/fail/myth, arrow to point at him or something in frame. One graphic on screen at a time.
G2a. Receipts and data (2026-12-10, aiden style): a rounded `card` the instant he names a person, place, app, result or thing, held ~1-1.5s, from his own library first; a `panel` (huge number, small grey unit, black badge added when said, source line) for any number that matters; `dots` ("a room of 100", one red) only for a real statistic; `split` (footage across the top half) for doing-something moments; `note` boxes that stack for step-by-step maths. Busiest parts: something new every 1.2-1.8s.
G3a. (Older look, `preset none`.) Big full-screen cards for the moments that matter most (2026-12-10; toned down same day: "slightly overkill"), about one every 12–15 seconds, never more than one in any 10 seconds, and never two kinds in a row: `stat` (the one number that makes the point, counting up), `vs` (any either/or or contrast), `ring` (progress toward a goal as a %), `list` (2–4 things: requirements, steps, reasons). Each holds 2–3s, long enough to read.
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
