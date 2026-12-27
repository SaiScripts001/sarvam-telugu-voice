# Anvaya — Premium Realistic 3D (Family Door + immersive world)

## What was restored
`build-day2` was backed up to `backup-before-premium3d-20261226`, then the
Living World foundation (`backup-living-world-20261226`) was restored into
`build-day2`: Family Threads, avatar (eyes track; no breathing/tilting;
tutorial pointing), Unlock AI key memory, speak/hear/Companion voice,
Elder Mode, 10 languages, equal importance, no model names in UI, demo
son Sai, left sidebar shell + right panel + Explore, and the `/world/*`
security backend. Verified by the existing acceptance suites (below).

## Family Door — cinematic Three.js entry (`frontend/features-src/door3d.js/.css`)
- Three.js r160 is **lazy-loaded from CDN only when the door is shown**
  (jsDelivr, unpkg fallback). Nothing 3D loads for returning sessions.
- Realistic architectural doorway, all procedural (no external models):
  1024px canvas wood grain with plank seams/knots, six bevel-moulded
  raised panels, stiles/rails, slab thickness, brass knob/knocker
  ring/boss/escutcheon and three hinges on the pivot edge; stone/ivory
  arch (columns, capitals, half-torus) with stone-block texture; plaster
  side walls, skirting, threshold step; plank floor with perspective,
  patterned rug, hanging brass lamp, potted plants, framed family
  photos with real frame thickness/bevel/shadow on the walls.
- Lighting: warm directional key light with PCF-soft shadows, hemisphere
  ambient, interior point light, lamp point light, soft fog, ACES tone
  mapping. Volumetric-feel light shaft = two crossed additive planes
  with a gradient-faded texture; ~240 subtle dust motes drift inside it.
- Entry cinematic (Enter demo / Create invite-enter / Join / Return /
  Quick return / Skip): door swings on its hinge, camera dollies through
  the doorway with cubic easing and a gentle FOV widen (42→51), interior
  light spill, shaft, glow and dust brighten as it opens, warm fade
  reveals the existing Family Home shell, overlay is removed and the
  renderer/geometry/textures are disposed. Soundless. A timed safety
  reveal guarantees the door never traps; Skip is always visible, and a
  **Quick return** button appears when a session exists.
- Create-home success partially opens the door (celebrate) while the
  invitation view is shown.
- **Fallback (premium, still):** offline, CDN/WebGL failure, Elder Mode,
  `prefers-reduced-motion`, or low-power touch (save-data / ≤2GB /
  coarse pointer + ≤4 cores + small screen) → layered CSS doorway with
  family image inside the arch, floor perspective, framed photos, hinge
  rotation on entry (still/instant in Elder/reduced/low-power).
- Performance guards: pixel-ratio cap (≤2 desktop, ≤1.5 mobile), render
  paused while the door card scrolls or the tab is hidden, disposal
  after entry, pointer drift is restrained and transform-only.

## Immersive family-photo environment + cohesive depth
- Family Home background is layered depth planes: foreground arch,
  mid framed family photos (thickness, bevel, cast shadow, light sweep
  following the pointer), background warm room/light. Pointer drift is
  a few px, rAF-throttled, transform/opacity only; paused while
  scrolling/offscreen; still in Elder/reduced-motion; fewer layers on
  mobile. Background images are static nodes — no reload/flicker on
  language or mode change. Content stays on frosted readable surfaces.
- Landing, door and shell share one depth language: layered surfaces,
  edge highlights, realistic soft shadows, button thickness with press
  depth, nav active depth, spatial modal entrances, consistent
  `cubic-bezier(.22,.8,.3,1)` easing, subtle perspective on card hover
  (transform only; the avatar never tilts). No paper/flip/bounce/random
  particles/cheap scale. Heavy effects pause while scrolling
  (`body.is-scrolling`). Elder/reduced-motion: still and flat-clear.

## Security / honesty
- `/world/*` backend kept: personal vs shared separation, lock, profile
  switch (previous space locked), invitation revoke/expiry, private
  items never in Explore/search for others — covered by backend tests.
- Invitation QR is now **real and scannable** when the qrcode-generator
  CDN library loads (lazy, only on the invite view; canvas carries
  `data-qr="real"`). If it cannot load, an honestly labelled demo
  pattern is drawn (`data-qr="placeholder"`, title explains; code/link
  remain the way in). Demo verification stays labelled; no fake OTP.

## Tests (2026-12-26, headless Chromium + SwiftShader WebGL)
- `frontend/features-src/test_premium3d.py` — **26/26**: 3D door engaged,
  canvas, skip/enter/quick-return, real QR, shell + single nav + right
  panel, overlay removed + renderer disposed, CDN-blocked fallback,
  Elder still/no-canvas/full content, mobile bottom nav + overflow 0.
  (Sandbox browser cannot reach CDNs, so the exact CDN files were
  route-served locally for the 3D path; the blocked-CDN fallback path
  was tested for real.)
- `test_world.py` — **60/60**; `test_family.py` — **38/38**.
- Backend `pytest backend/tests` — **150 passed**.
- Screenshots: `workspace/anvaya/screenshots-premium3d/` (door, frames
  closed/opening/through, invite QR, home, landing, fallback, elder,
  mobile). Mid-swing frames were captured with the card hidden; under
  SwiftShader capture is slow, so on a real GPU the dolly is smoother.

## Demo limits (honest)
- Hosted page is demo/free-preview: local demo session unless the
  backend runs locally or the user pastes their own key in Unlock AI.
- 3D door needs internet for the Three.js CDN on first door show;
  otherwise the premium CSS fallback is used automatically.
- Real-key voice, mic and avatar feel remain unverified on Sai's
  Windows Chrome; identity/search store is demo, not production auth.
