# Anvaya — Original Images Inventory & Reuse Plan

> Audited 2026-12-27 (IST) from `frontend/images/img-01.webp` … `img-12.webp`.
> Sizes/dimensions measured with Python/Pillow; usage counted with `grep -o`
> over `*.html/*.js/*.css/*.py/*.md/*.json` in `build-day2/`.
> Subjects verified visually (contact sheet) and cross-checked against
> in-code captions/alt text. **These are the original family illustrations —
> reuse them; do not replace, regenerate, or stock-substitute them.**

## Totals

- **12 images, 1,269,214 bytes = 1.21 MB total.** No image is a performance problem alone.
- All WebP, RGB, no alpha. Three aspect families:
  portrait `760×950` (01, 02, 03, 05), square `1000×1000` (04, 07, 09),
  wide `1000×476` (06, 10, 11, 12), tall `714×1000` (08).
- Average colour of every image sits in one warm family
  (`#635b3c`–`#bf9b5d`): honey, marigold, terracotta, leaf-green.
  That is why they blend behind frosted glass without colour correction.
- Preloaded today: `img-06`, `img-08` (head) + `img-07`, `img-09`,
  `img-03`, `img-11` (emotion layer). Everything else is `loading="lazy"`.

## Inventory

Usage = total references in repo / references in `frontend/index.html` /
references in `frontend/features-src/` (the inject sources; index is built
from them, so index ≈ features-src + base page). High counts partly reflect
that duplication — judge *visual* repetition by the index count.

| File | Size | Dimensions | Avg colour | Usage tot/idx/src | Subject (verified) | In-code caption |
|---|---|---|---|---|---|---|
| img-01.webp | 113.0 KB | 760×950 | `#725125` | 8 / 5 / 3 | Open doorway, marigold garland, slippers, mango tree, dawn | "The doorway, expecting you" |
| img-02.webp | 47.8 KB | 760×950 | `#b9985e` | 4 / 3 / 1 | Empty chair at sunlit table, tiffin carrier, steam | "The empty chair" |
| img-03.webp | 80.5 KB | 760×950 | `#bf9b5d` | 10 / 6 / 4 | Letters, diary, radio, landline phone, calendar | "Letters, radio, landline" |
| img-04.webp | 172.1 KB | 1000×1000 | `#83461d` | 9 / 7 / 2 | Family around diyas/cake under mango tree at dusk | "Diyas under the mango tree" |
| img-05.webp | 108.1 KB | 760×950 | `#635b3c` | 4 / 3 / 1 | Train window, fields, small lit house, leaving town | "Leaving, looking back" |
| img-06.webp | 73.4 KB | 1000×476 | `#8c5a2a` | 27 / 13 / 14 | Whole family eating together, Amma serving | "Everyone at the table" |
| img-07.webp | 146.4 KB | 1000×1000 | `#b27941` | 25 / 16 / 9 | Amma pouring filter coffee, kitchen, morning light | "Amma's filter coffee" |
| img-08.webp | 114.2 KB | 714×1000 | `#aa6933` | 17 / 13 / 4 | Joint family laughing in sunlit home, open door to mango tree | "Everyone home, together" |
| img-09.webp | 139.5 KB | 1000×1000 | `#a4733e` | 27 / 17 / 10 | Thatha reading newspaper beside Ammamma, radio, landline | "Thatha's chair" |
| img-10.webp | 85.3 KB | 1000×476 | `#866741` | 5 / 4 / 1 | Rain on veranda, children playing, elders with tea | "Rain on the veranda" |
| img-11.webp | 79.4 KB | 1000×476 | `#85663b` | 9 / 6 / 3 | Three generations under the mango tree outside home | "Under the mango tree" |
| img-12.webp | 79.8 KB | 1000×476 | `#825c35` | 5 / 4 / 1 | Homecoming: son with bag embraced at the door, family waiting | "The homecoming" |

### Reading the counts honestly

- **Over-reused visually:** img-09 (17× in index), img-07 (16×), img-06 (13×),
  img-08 (13×). They are person-cards, gallery, backdrops, world feed,
  emotion layers and defaults all at once. A returning user sees the same
  four faces everywhere — the fastest way to make a living home feel like a template.
- **Under-reused:** img-02, img-05 (3× each), img-10, img-12 (4× each).
  These are the most *emotional* images (empty chair, leaving, rain,
  homecoming) and they are exactly the ones a landing/door sequence needs.
- Largest files: img-04 (172 KB), img-07 (146 KB), img-09 (140 KB).
  If any recompression ever happens, start there — but 1.21 MB total
  does not justify quality loss before the hackathon deadline.

## Reuse plan — landing / door / main

Rule: **one hero image per surface, never the same image twice in one viewport,
never the same image as both backdrop and card in one section.** Vary with
`object-position` crops (already done well in code) before reaching for a repeat.

### Landing (first impression, before entry)

| Layer | Image | Why |
|---|---|---|
| Far backdrop (blurred, parallax) | img-06 wide meal | Warm, wide, reads at any crop; already preloaded |
| Arch card left | img-07 Amma coffee | The face of home; morning ritual |
| Arch card right | img-09 Thatha + Ammamma | The other generation; balances img-07 |
| Near frame small | img-03 letters/radio | Objects, not faces — adds depth without another portrait |
| Near frame small | img-11 mango tree | Outdoor wide; opens the composition up |

This is the existing emotion-layer set (06/07/09/03/11) — keep it, it is
already preloaded and tested (`test_emotion.py` pins this order).
Do **not** add img-08 here; save the full-family shot for inside.

### Door (entry cinematic + CSS fallback)

| Moment | Image | Why |
|---|---|---|
| Framed photo inside 3D door scene | img-06 | Already wired (`door3d.js` framedPhoto + CSS fallback bg) |
| Arch interior in CSS fallback | img-08 | Tall 714×1000 fits an arch; whole family = "who is waiting" |
| Threshold / "back to the door" / invite screens | img-01 doorway | Literally a doorway with slippers waiting — use where the 3D door cannot load, and on invitation/return screens |
| Homecoming success moment | img-12 | Create-home celebration / first entry: arrival, embrace, bag still on shoulder |

### Main app (Family Home and sections)

Rotate by meaning, not by availability:

| Section / moment | Image(s) | Notes |
|---|---|---|
| Home hero / moment card | img-08 | One neat gallery hero; then stop reusing it as backdrop below |
| People: Amma / Nanna / Thatha / Ammamma / Akka | img-07 / img-08 crop / img-09 crop / img-09 other crop / img-04 crop | Existing mapping; keep crops distinct (`50% 22%`, `70% 40%`, `38% 30%`, `63% 34%`, `36% 48%`) |
| Memories gallery | img-04, img-08, img-03 (samples) + user photos first when present | Samples labelled illustrated demo — keep that label |
| Traditions | img-04 diyas, img-11 mango tree | Festival + everyday ritual |
| Things I Never Said / private drafts | img-02 empty chair | Quiet, no faces, private feeling; currently wasted |
| Time Machine / leaving-and-returning | img-05 train, img-10 rain, img-02 chair | Already the 2016/2019/2023 anchors — extend, don't replace |
| Questions between generations | img-03 letters or img-09 | Objects prompt stories better than portraits |
| Rain / slow moments / Elder Mode backdrop | img-10 | Calm wide; Elder Mode keeps it still, no parallax |
| Explore / world feed defaults | rotate img-10, img-11, img-12, img-01 | Stop defaulting every feed card to 06/07/09 |
| Empty states | img-01 (nothing here yet, door waiting), img-02 (no reply yet) | An empty state with a waiting doorway beats a blank card |

### Hard rules

1. Never invent a family voice or present these illustrations as real photos
   of the user's family — captions already say "illustrated demo"; keep it.
2. User-uploaded photos always outrank these in gallery/people slots.
3. Alt text: meaningful alt where the image carries content (img-07/08/09
   hero cards already have it), `alt=""` where purely decorative backdrop.
4. Keep `width`/`height` attributes and lazy loading; preload only the
   landing set. Adding a 7th preload needs a measured reason.
5. Elder Mode / reduced-motion: same images, zero parallax/animation.
