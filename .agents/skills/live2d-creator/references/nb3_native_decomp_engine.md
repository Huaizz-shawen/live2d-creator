# Nano Banana 3 (`gemini-nano-banana-3`) Native RGBA Decomposition Engine & Per-Outfit Independent Assembly (Skill v4.0)

Production-verified on **`dudu v2.2`** (`135 params / 45 physics`, `60 FPS / 0 errors`, `real_ties={}`, `IoU=0.965–0.998`, `MAE=2.4–8.3`) — **100% pure native RGBA decomposition** with **zero remote RTX 5090 `See-through`** and **zero brittle color-threshold torso/prop splitters**.

---

## 1. Prerequisites & 1K Reliability Law

- **CLI**: `~/.local/bin/gemini-api` (`gemini-api >= 0.7.0`) configured with a valid AI Studio API key (`gemini-api configure --api-key "<KEY>"` → stored in `~/.config/gemini-api/config.yaml`, never committed to git).
- **Mandatory `--image-size 1K` Law**:
  - For 3–6 layer multi-image decomposition calls, **ALWAYS** pass `--image-size 1K` (`832×1248` for `2:3` full portraits, `1024×1024` for `1:1` head/prop crops).
  - **Why**: `2K` multi-layer responses frequently hit HTTP/2 `unexpected EOF` after ~125s, whereas `1K` finishes reliably in `80–110s` and maps ~1:1 onto our `1280×1280` Live2D canvas (`853×1280` for `2:3`, `IoU=1.0000` with `reference.png`).
- **Standard Command Template**:
  ```bash
  ~/.local/bin/gemini-api image generate \
    -m gemini-nano-banana-3 \
    -i <INPUT_IMAGE_PNG> \
    --background transparent \
    --thinking-level high \
    --output-mime-type image/png \
    --image-size 1K \
    -p "<LAYER_DECOMPOSITION_PROMPT>" \
    -o <OUTPUT_DIR>
  ```
- **Alpha Hygiene**: Always strip ultra-low alpha haze (`alpha < 16 -> 0`) on load (`load_nb3_clean`) before computing bounding boxes or compositing.

---

## 2. The 6-Call Modular NB3 Decomposition Recipe (Full Tier 3 Model)

Split the character semantically into **6 focused calls** (3–6 layers each) instead of forcing 25+ layers into one call — this keeps every call fast, sub-pixel aligned, and artifact-free:

### Call 1 — Head Macro (5 layers on 1:1 `head_crop_1to1.png`)
Crop a tight `1:1` square around the head + neck + ears/hair crown from the full `2:3` portrait (record exact crop box `(x0, y0, x1, y1)` for sub-pixel inverse registration via `cv2.warpAffine`!).
- **Layers returned (5 transparent PNGs)**:
  1. `L1`: Cat ears / headwear accessories (isolated, full silhouette)
  2. `L2`: Front bangs & cheek side-locks (complete, no face/eyes underneath)
  3. `L3`: Bare clean face contour + nose dot (no eyes, brows, mouth, or front hair — NB3 cleanly inpaints skin behind bangs/eyes!)
  4. `L4`: Bare neck & upper collarbone cylinder (no head/chin/clothes — *see Invariant #4 below for outer-shoulder trim!*)
  5. `L5`: Upper back hair behind head/neck

### Call 2 — Eyes & Mouth Micro (6 layers on the SAME 1:1 `head_crop_1to1.png`)
- **Layers returned (6 transparent PNGs)**:
  1. `L1`: Left + right eyebrows
  2. `L2`: Left + right **hollow** eyelashes & eyeliner (strictly transparent inside eye aperture!)
  3. `L3`: Left + right eye whites (sclera)
  4. `L4`: Left + right irises & pupils (complete circular/oval irises cleanly behind lashes)
  5. `L5`: Left + right specular eye highlights (for independent 2D jelly highlight physics!)
  6. `L6`: Isolated open mouth ONLY (upper teeth, pink tongue, dark oral cavity, crisp lip outline — **zero surrounding facial skin halo**, 100% tint-safe for `gloom`/`shy`/`angry`!)
- Split symmetric left/right pairs cleanly at `cx = 640.0`, and split `L6` mouth into `l10_mouth` (cavity filled cleanly behind teeth/tongue), `l12_tooth-t`, and `l11_tongue`.
- **Sub-pixel inverse mapping formula (`place_head_1to1_to_1280`)**:
  - For a `2:3` portrait of size `(W_src, H_src)` aligned onto `1280×1280` with `s_full = 1280.0 / H_src` and horizontal offset `ox = (1280 - round(W_src * s_full)) // 2`, a `1:1` crop `(x0, y0, x1, y1)` maps onto canvas box `(ox + x0 * s_full, y0 * s_full, (x1 - x0) * s_full, (y1 - y0) * s_full)` via `cv2.warpAffine` (`INTER_AREA` if downscaling, `INTER_CUBIC` if upscaling).

### Call 3 — Primary Outfit A Body (6 layers on 2:3 full portrait)
- **Layers returned (6 transparent PNGs)**:
  1. `L1`: Full uninterrupted back hair (complete behind neck, shoulders, and torso — zero "slime" smudge!)
  2. `L2`: Outfit A bodice / upper garment (armless)
  3. `L3`: Outfit A front skirt
  4. `L4`: Outfit A back skirt tails + Outfit A thighs (with outfit-specific garters/stockings)
  5. `L5`: Character's **Right Arm** (viewer-LEFT): complete rounded shoulder cap + upper sleeve + forearm + glove/hand
  6. `L6`: Character's **Left Arm** (viewer-RIGHT): complete rounded shoulder cap + upper sleeve + forearm + glove/hand

### Call 4 — Alternate Outfit B Macro (5 layers on 2:3 pixel-aligned Outfit B portrait)
- **Layers returned (5 transparent PNGs)**:
  1. `L1`: Full uninterrupted back hair (use as canonical 5-strand back hair if cleaner than Outfit A!)
  2. `L2`: Head (discard — shared with Call 1 & 2)
  3. `L3`: Armless Outfit B body (cardigan/jacket + scarf + skirt + **clean Outfit B bare thighs**!)
  4. `L4`: Character's **Right Arm** (viewer-LEFT): 100% intact full-width winter sleeve + ribbed cuff + full 5-finger bare hand
  5. `L5`: Character's **Left Arm** (viewer-RIGHT): 100% intact full-width winter sleeve + ribbed cuff + full 5-finger bare hand

### Call 5 — Alternate Outfit B Torso / Skirt / Collar-Back Split (3 layers on Call 4's `L3`)
Feed Call 4's armless `L3` directly into NB3 so NB3 cleanly inpaints the full skirt underneath overhanging cardigans/jackets:
- **Layers returned (3 transparent PNGs)**:
  1. `L1`: Front cardigan/jacket + scarf + front shirt collar flaps (neck opening transparent!)
  2. `L2`: **100% intact skirt** continuing cleanly behind cardigan hem (zero missing top pleats during cloth sway!)
  3. `L3`: Shaded inner back-collar rim (strictly behind `l06_neck`!)

### Call 6 — Handheld Props (3 layers per prop on 1:1 hand+prop image)
Run one 3-layer NB3 call per handheld prop (e.g., Star Idol Mic, Strawberry Boba Cup):
- **Layers returned (3 transparent PNGs)**:
  1. `L1`: Back hand (wrist + rear palm strictly behind the prop)
  2. `L2`: **100% intact prop** (NB3 cleanly inpaints the shaft/cup behind the gripping fingers — zero color-threshold splitting!)
  3. `L3`: Front gripping fingers + thumb ONLY (strictly in front of the prop)
- Register all 3 layers identically onto the arm wrist via `measure_wrist_pca_band` + `place_part_unclipped` so the 4-layer occlusion stack (`hand_back < sleeve_cuff < prop < hand_front`) aligns to `0.0px` across all arm angles and BOTH outfits!

---

## 3. Five Non-Negotiable Assembly Invariants (Verified `v4.0 → v4.2`)

Even with 100% lossless NB3 layers, **how decomposed pieces are assembled into the Live2D rig** determines whether joints crack, fingers clip, or cross-outfit artifacts bleed. Enforce all 5 invariants:

### Invariant 1 — Per-Outfit Independent Component Assembly (NEVER Force-Share Incompatible Parts!)
- **Rule**: Different outfits have different skirt hem shapes, thigh accessories (garters, stockings, back-skirt tails), sleeve widths, cuff styles, and hand coverings (gloves vs bare hands). **NEVER** reuse Outfit A's `l02/l03_legwear` for Outfit B when skirt heights or thigh accessories differ!
- **Implementation**:
  - **Outfit A Legs (`l02_legwear-r`, `l03_legwear-l`)**: Cleanly separate thighs + Outfit A garter from `l01_bottomwear_back` (explicitly exclude back-skirt tail hues such as mint/ribbon pixels from `garter_zone` and taper the garter bounding edge along the thigh contour so ZERO tail slivers attach to `l03_legwear-l`).
  - **Outfit B Dedicated Legs (`ob_legwear-r`, `ob_legwear-l`)**: Extract directly from Call 4 `L3` strictly below `ob_bottomwear`'s skirt hem (`yy >= sk_bot[x] - 1`, top 2 connected thigh components). Fit each thigh's outer & inner boundary slopes over the top 60px and **extend each thigh `+42px` smoothly upward behind the skirt hem** so skirt cloth physics never reveal a gap!
  - **Shared Deformer + Independent Visibility**: Import `m_ob_leg_r` and `m_ob_leg_l` into the exact same parent deformer as Outfit A (`parent_map["l02_legwear-r"]` = `DeformPair_Legwear`), assign unique `draw_order` values strictly behind BOTH skirts (`l02=40, l03=42, m_ob_leg_r=44, m_ob_leg_l=46 < l04=52, m_ob_bot=54`), and toggle ALL per-outfit meshes cleanly on `ParamOutfit`:
    - Outfit A (`1.0 -> 0.0`): `bot_back_mesh, leg_r_mesh, leg_l_mesh, bot_mesh, collar_back_mesh, top_mesh, arm_*/hand_*`
    - Outfit B (`0.0 -> 1.0`): `m_ob_leg_r, m_ob_leg_l, m_ob_collar, m_ob_top, m_ob_bot, m_ob_arm_*/m_ob_hand_*`

### Invariant 2 — Shared Elbow Bisector Law (`v_mid = normalize(vu + vf)`) — 0.0px Rest-Pose Elbow Seam
- **Trap**: At rest, upper-arm axis `vu` (e.g. `15°`) and forearm axis `vf` (e.g. `25°`) differ by ~`10°`. Partitioning `arm_upper` by `su <= 0` and `arm_fore` by `sf_el >= 0` leaves a `10°` empty wedge on the inner elbow (~`2px` hairline crack visible in both outfits!).
- **Fix**: Compute ONE shared bisector axis `v_mid = (vu + vf) / ||vu + vf||` and projection `s_mid = (p - el) · v_mid`:
  - `arm_upper`: **100% opaque** for `s_mid <= +2.0`, concentric lower semicircle `dist_el <= R_EL` below (`R_EL` matched to the sleeve/arm's measured half-width at `el`).
  - `arm_fore`: **100% opaque & unclipped** for `s_mid >= -2.0` (`4px` solid overlap across the bisector → `max(up_a, fo_a) == 1.000` on every pixel at rest!), concentric cap + soft alpha feather strictly for `s_mid < -2.0`.
  - On thick long sleeves (Outfit B), dissolve any dark inner seam stroke at the elbow V-crook into warm cloth-crease beige and omit extra floating circular elbow discs.

### Invariant 3 — Tilted Cuff-Line Lossless 5-Finger Hand Split (`s_cuff(pf)`)
- **Trap**: On bare hands emerging from knit/fabric sleeves, filtering hand pixels by `is_skin` + largest connected component **drops shaded outer fingers** because dark anime finger outlines disconnect back/curled fingers from the main palm component!
- **Fix**: Because NB3's arm layer (`L4`/`L5`) is ALREADY isolated (only sleeve + hand!):
  1. Use `is_skin` (largest palm component) **ONLY** to sample the top boundary of the wrist across perpendicular bins `pf` and linearly fit the straight tilted cuff bottom rim `s_cuff(pf) = slope * pf + intercept`.
  2. Protect flared outer cuff corners (`cuff_corner = fg & (sf_wr < s_cuff + 5.5) & (~is_skin) & (|pf - pf_center| > pf_halfw + 2.5)`) strictly on the sleeve.
  3. Keep **100% of ALL foreground pixels below the cuff line** (`hand_core = fg & (sf_wr >= s_cuff - 2.0) & (~cuff_corner)`) on `ob_hand_rest` — preserving **all 5 fingers, dark outlines, and shaded back fingers losslessly**!
  4. Paint a `32px` solid skin wrist tuck extending UP behind the intact ribbed cuff (`s_cuff - 32.0` to `s_cuff + 10.0`) so wrist rotation never opens a gap.

### Invariant 4 — Duplicate-Shoulder Prevention & Healthy Neck Proportions (`l06_neck`)
- **Trap**: NB3's isolated bare neck (`Call 1 L4`) often paints complete bare outer shoulder caps; when combined with Outfit A/B's own arm shoulders, turning the head ±30° reveals a "ghost/duplicate shoulder" peeking out behind the straps! Also, exposing an uncalibrated neck under open collars can make the neck look too long/thin.
- **Fix**:
  1. Trim `l06_neck` strictly inside the strap/collar inner corridor (`|x - cx| <= 88px` before widening, re-clipped to `<= 94px` after widening, strictly inside straps/collar edges) so zero bare shoulder wings exist on `l06_neck`.
  2. Widen `l06_neck` horizontally by `+15–18%` around `cx` (`map_x = cx + (xx - cx) / 1.18`) for fuller, balanced anime proportions.
  3. Apply a gentle **center-only neckline lift** (`+9px` for choker/high-collar Outfit A, `+16px` for open-collar Outfit B, strictly inside `|x - cx| <= 110px` tapering to `0px` at `>= 158px`) while keeping outer shoulder straps/scarf drapes low to seal shoulder joints cleanly on ±30° turns.

### Invariant 5 — Bilateral Shoulder-Lock Symmetry Guard
- When running live pixel template matching (`measure_shoulder_shifts`) across `ParamBodyAngleX/Y/Z` & `ParamBreath`, if one side's `bx_pos` or `bx_neg` drops out (`|dx| < 5.0px`) due to asymmetric clothing (e.g., diagonal sash/scarf), automatically mirror the valid opposite side (`(-dx_opp, dy_opp)`) so BOTH arms stay `0.00px` shoulder-locked during ±30° turns!

---

## 4. Mandatory v4.0 Visual Verification Gate (Cross-Outfit Lower-Body & Hands Zoom)

Before deploying any v4.0 multi-outfit model, generate and inspect via `read_file`:
1. **Pre-rig & Post-rig Cross-Outfit Lower-Body + Hands + Thighs 6-Panel Zoom Sheet**:
   - Outfit A lower body + hands vs Outfit B lower body + hands side-by-side
   - 3× zoom of Outfit B Right Hand & Left Hand (verify **all 5 fingers + outlines intact** and **0.0px wrist gap**)
   - 3× zoom of Outfit A Thighs (verify **0 back-skirt tail slivers**) & Outfit B Dedicated Thighs (verify **0 missing outer contours, 0 Outfit A garter bleed**)
2. **Rest + 112° Bent-Arm + ±72° T-Pose + ±30° Yaw Shoulder-Turn Stress Sheet** (verify **0.0px inner-elbow wedge crack**, **0 duplicate shoulders**, and **balanced neck width/length** across BOTH outfits).
3. **Chrome CDP Live WebGL QA** (`step4_5_cdp_qa.mjs`): **>= 55 FPS**, **0 JS errors**, `real_ties={}`, and bumped `?v=` cache-buster in `docs/index.html`.
