---
name: live2d-creator
description: >-
  End-to-end commercial-grade (up to 40k-RMB VTuber showcase quality) 2D illustration to Live2D
  model pipeline (v4.0). Use whenever the user asks to create, rig, upgrade, refine, or export a
  Live2D model from a 2D anime character illustration (front portrait prep, Gemini Nano Banana 3
  native RGBA multi-layer decomposition or remote RTX 5090 See-through fallback, per-outfit
  independent component assembly for dedicated legs/sleeves/hands/collars, shared-bisector
  seamless elbows & tilted-cuff lossless 5-finger hands, multi-strand silky hair & twin-tails,
  2D jelly eyes & 5 FX eye modes, modifier-safe cheek puff, compact airplane ears, 4-layer
  handheld props & hands, pure canvas-pixel 1:1 shoulder-locked dual 3-segment arms, multi-joint
  cervical neck spine + 9-axis chin shadow, headless psd2live MCP rigging, BanG-Dream-benchmarked
  motions, VTube Studio / VBridger / CMO3 / WebGL / MP4 / ProRes 4444 alpha MOV export).
---

# Live2D Creator Pipeline (2D Illustration → v4.0 NB3 Native-Decomp & Ultimate Live2D)

This skill encodes our production-verified end-to-end pipeline for turning any 2D anime character
illustration into a ready-to-stream VTube Studio (Standard + VBridger ARKit), interactive browser
webcam stage, & Live2D animation package — now powered by the **v4.0 Gemini Nano Banana 3 Native
RGBA Decomposition Engine** + **Per-Outfit Independent Component Assembly**:

- **Decomposition Engine Selection (v4.0)**:
  - **Engine A — Default v4.0 (`gemini-nano-banana-3` Native RGBA Decomposition)**: Use whenever
    `~/.local/bin/gemini-api` is configured with an AI Studio API key (`~/.config/gemini-api/config.yaml`).
    Generates true transparent RGBA layers directly via 6 focused 3–6 layer `1K` calls (Head Macro 5L,
    Eyes/Mouth Micro 6L, Outfit A Body 6L, Outfit B Macro 5L, Outfit B Torso/Skirt/Collar 3L, Handheld
    Props 3L each) — **zero remote RTX 5090 GPU required, zero white-bg matting halos, zero brittle
    color-threshold torso/prop splitters, clean semantic occlusion completion** (verified on `dudu v2.2`,
    `IoU=0.965–0.998`, `60 FPS / 0 errors`). Read [nb3_native_decomp_engine.md](./references/nb3_native_decomp_engine.md) first!
  - **Engine B — Offline / GPU Fallback (Remote RTX 5090 `See-through`)**: Use `step2_seethrough_remote.sh`
    + `run_pipeline.py` when Gemini API is unavailable or for quick one-command Tier 1 baselines.

- **Tier 1 — Production Commercial Baseline (`v3.1 / v4.0`, fast turnaround)**: Symmetrical half-body
  front portrait → **NB3 Native RGBA Decomposition** (Calls 1–3, or `BiRefNet` + remote `See-through`
  fallback) → universal layout hygiene (exact sub-pixel head registration, 2-layer back-collar split,
  high-low back-skirt split behind legs, zero-halo tint-safe open mouth, 1:1 perpendicular wrist-width
  locked open waving palm) → **12-gate automated layer QA** → **live-measured 1:1 bilateral
  pure-rotation shoulder-locked dual arms** (with symmetry mirror guard) + `WinkSmile` +
  BanG-Dream-benchmarked motions & full multi-format exports → **MediaPipe browser webcam stage +
  zero-dependency Node CDP 60 FPS QA**.
- **Tier 2/3 — 40k-RMB Showcase Ultimate (`v4.0 Ultimate`, 135–157 params / 45–56 physics)**: Retains
  100% of Tier 1 and upgrades to flagship commercial fidelity:
  1. **Silky Multi-Strand Hair (11–13 strands)** + **Alternate Silky Twin-Tails** (`parallel=0.03–0.15`, staggered delays & lift).
  2. **Top-Tier Eyes & Micro-Expressions**: 2D highlight jelly physics, 5 toggleable FX eye modes
     (Normal / Starry / Heart / Dark Yandere / Spiral Dizzy / Teary Red Eyes), stacked modifier-safe
     cheek puff (`+12%` dual-swing), compact foreshortened airplane cat ears (`lift=+0.30, zoom=-0.24`),
     and built-in ambient particles (Hearts / Sparkle Stars / Anime Anger Vein).
  3. **Full Alternate Outfit via Per-Outfit Independent Component Assembly**: NEVER force-share
     incompatible legs, sleeves, or collars across outfits! Each outfit owns its own silhouette-matched
     parts (**dedicated per-outfit legs** `ob_legwear-r/l` extended `+42px` behind the skirt hem +
     2-layer back collar + intact skirt + full-width sleeves + lossless 5-finger hands), bound to the
     shared deformer hierarchy (`DeformPair_Legwear`, `top_parent`, `bot_parent`, `DeformArmR/L*`)
     and cleanly toggled via `ParamOutfit` (`0.0` vs `1.0`) with strict unique `draw_order`.
  4. **NB3 3-Layer (or Real-Photo-Guided 4-Layer) Handheld Props & Dual 3-Segment Arms**:
     `ArmRA/RB/WristR` + `ArmLA/LB/WristL` using **shared elbow bisector (`v_mid`)** (0.0px rest crack!),
     **tilted cuff-line lossless 5-finger hand extraction (`s_cuff(pf)`)**, and true 4-layer occlusion
     (`hand_grip_back < sleeve_cuff < prop < hand_grip_front`) with unclipped circumscribed-radius pivot rotation.
  5. **Bulletproof Shoulder Lock, Pure-Neck De-Duplication & Multi-Joint Cervical Neck**: Pure
     canvas-pixel `RotationDeformer` 1:1 measured shoulder-tracking chain (with bilateral symmetry
     mirror guard) + duplicate-shoulder-trimmed & `+18%` widened `l06_neck` + 2-segment curved cervical
     neck spine (`swing_put` bottom-pinned) + `DeformFaceContour`-parented 9-axis chin-cast `Multiply` shadow.

## Project Directory Convention

Create a dedicated folder per character under `projects/<character_slug>/`:
```text
projects/<character_slug>/
├── 00_ref/            # Original user-provided character reference art & real hand photos
├── 01_portrait/       # Symmetrical front half-body portrait + open-mouth RGBA (+ alt outfit/hair)
├── 01_nb3_layers/     # (v4.0 Default) Gemini Nano Banana 3 native RGBA 1K multi-layer packs
├── 02_layers/         # (Fallback) See-through 21-layer decomposed PSD(s) from RTX 5090
├── 03_layout/         # Tier 1 psd2live-layout JSON + parts + arm_joints.json + debug QA
├── 03_layout_v3_0/    # (Tier 2/3) Multi-strand hair, per-outfit independent parts, 4-layer props, FX
├── 04_model/          # Tier 1 <slug>.psd2live + qa_renders/ + exports/
└── 06_model_v3_0/     # (Tier 2/3) v4.0 Ultimate <slug>.psd2live + qa_renders/ + exports/
```

---

## Tier 1: Production Commercial Baseline (`v3.1` One-Command Pipeline)

### Stage 1: Front Portrait & Open-Mouth RGBA Preparation
1. Generate a symmetrical, front-facing half-body portrait with a **genuine transparent RGBA background** (preferred via local `codex exec -m gpt-6-sol` built-in `image_gen` — ideal for white outfits/gloves/ears and unaffected by Gemini 503 capacity spikes!) or pure solid white (`#FFFFFF`) using `image-generator`, strictly following the **5 Anti-Decomp-Failure Composition Rules** in [prompts.md](./references/prompts.md) (avoid occluded handheld props, hair draping over arms, large sheer lace, skin-hugging pendants, and tight asymmetrical bracers when planning swappable prop hands).
2. **STOP & get user approval** on the front portrait before continuing.
3. Generate a **pixel-aligned open-mouth** variant (see [prompts.md](./references/prompts.md)) — and composite ONLY the mouth mask onto the approved portrait so non-mouth pixels and alpha remain 100% identical! `step3_build_layout.py` automatically strips any baked-in facial skin halo around the mouth (`strip_mouth_skin_halo`) so `gloom`/`shy`/`angry` face tints never show a pale lip donut.
4. Mat to clean transparent RGBA and visually inspect the checkerboard preview via `read_file`:
   - **Recommended for complex hair/ribbons/sheer sleeves (`BiRefNet_HR-matting`, 2048px GPU, ~2s)**:
     ```bash
     python3 .agents/skills/live2d-creator/scripts/step1_remove_bg.py \
       projects/<slug>/01_portrait/portrait_open_mouth.jpg \
       projects/<slug>/01_portrait/portrait_open_mouth_rgba.png \
       --remote-birefnet \
       --preview projects/<slug>/01_portrait/matting_qa.png
     ```
   - **Zero-GPU local white-bg fallback** (or native transparent RGBA auto-passthrough): omit `--remote-birefnet` (or pass a precomputed `--matte <matte.png>`).
   - **Check**: Exterior & enclosed hair/ribbon/hand pockets are cleanly green-checkerboarded; white clothes, eyewhites, and teeth remain 100% opaque.

### Stage 2: Native Layer Decomposition (`v4.0` NB3 Default or Remote `See-through` Fallback)
- **Engine A — Default (`gemini-nano-banana-3` Native RGBA Decomposition, `--image-size 1K`)**:
  Follow the exact 6-call recipe in [nb3_native_decomp_engine.md](./references/nb3_native_decomp_engine.md)
  to decompose the `1:1` head crop (Head Macro 5L + Eyes/Mouth Micro 6L), `2:3` primary outfit body (6L),
  optional alternate outfit (Macro 5L + Torso/Skirt/Collar 3L), and handheld props (3L each) into
  `projects/<slug>/01_nb3_layers/` with `--background transparent --thinking-level high --output-mime-type image/png --image-size 1K`.
  - **Verify**: Confirm every call returned the expected number of crisp transparent PNGs and reassemble
    at 1:1 (`IoU >= 0.96`, `MAE <= 9.0`).
- **Engine B — Offline/GPU Fallback (Remote RTX 5090 Dual-Scale `See-through`)**:
  Run the remote GPU decomposition wrapper (Pass 1 full-body `See-through` + Pass 2 automatic **2× face-anchored head crop** for crisp eyelashes, irises, mouth, and earrings; pass `dual_sr` as the 4th arg to enable frequency-preserving `RealESRGAN_x4plus_anime_6B` high-frequency line injection without washing out painted brushwork):
```bash
bash .agents/skills/live2d-creator/scripts/step2_seethrough_remote.sh \
  projects/<slug>/01_portrait/portrait_open_mouth_rgba.png \
  projects/<slug>/02_layers \
  1280 \
  dual
```
- **Verify**: Confirm `projects/<slug>/02_layers/*.psd` (plus `*_head.psd` & `head_crop_meta.json` in `dual`/`dual_sr` mode) exist and are non-empty.
- *(Optional for Engine B long-haired characters with smeared/empty middle back hair)*: Generate an AI-inpainted back hair RGBA using Prompt #6 in [prompts.md](./references/prompts.md) and pass `--back-hair-inpaint` to Stage 3.

### Stage 3, 3.5 & 4: One-Command Layout, 12-Gate Automated QA, Rigging & Export
Run [`run_pipeline.py`](./scripts/run_pipeline.py) (executes `step3_build_layout.py` with automatic 2× head-pass merge → runs **Step 3.5 `step3_5_verify_layers.py` 12-gate layer integrity audit** generating `qa_verify/ref_vs_layout_1to1.png` + signed SHA-256 `qa_receipt.json` → auto-starts headless `psd2live` MCP `--profile full` on port `23871` → runs `step4_rig_and_export.py` → terminates MCP server in `finally:`):
```bash
python3 .agents/skills/live2d-creator/scripts/run_pipeline.py \
  --psd projects/<slug>/02_layers/portrait_open_mouth_rgba.psd \
  --ref projects/<slug>/01_portrait/portrait_open_mouth_rgba.png \
  --name <slug> \
  --project-dir projects/<slug>
```
> **Optional flags**: `--head-psd`, `--back-hair-inpaint`, `--strict-verify`, `--skip-verify`, `--with-tongue` (opt-in procedural tongue; default ships clean `WinkSmile`), `--no-ribbon`, `--joints-override joints.json`, `--skip-exports`.
> **Validator Mutation Self-Test**: Verify the 12-gate suite itself catches 10/10 injected defects via `python3 .agents/skills/live2d-creator/scripts/step3_5_verify_layers.py --self-test`.

### Stage 4.5: Interactive Browser Face-Tracking Stage & Zero-Dep Node CDP QA
Upgrade any exported `*_web/` bundle with zero-install **MediaPipe Webcam Face Tracking**, drag-to-flick hair/cloth wind physics, and a live Skeleton/Collider debug overlay — then run the zero-dependency Node.js CDP automated FPS + 4-law physics + 6-pose extreme-angle test:
```bash
python3 .agents/skills/live2d-creator/scripts/enhance_web_stage.py \
  projects/<slug>/04_model/exports/<slug>_web --title "<Display Name>"

node .agents/skills/live2d-creator/scripts/step4_5_cdp_qa.mjs \
  --web-dir projects/<slug>/04_model/exports/<slug>_web \
  --out-dir projects/<slug>/04_model/qa_renders/cdp_qa \
  --strict
```
- **Outputs**: `cdp_6pose_sheet.png` (6-angle live WebGL contact sheet) + signed `cdp_qa_receipt.json` (FPS, Avg/P95/Max ms, 4 physics laws: Rest Stability / Wind-Yaw Impulse / Damped Recovery / 30–120Hz FPS Independence, and SHA-256 of `.p2lrt` + `.wasm`).

---

## Tier 2/3: Upgrading to `v4.0 Ultimate` (40k-RMB Showcase Workflow)

Before editing or rigging any Tier 2/3 assets, read **all three**:
[nb3_native_decomp_engine.md](./references/nb3_native_decomp_engine.md),
[hands_props_layering_and_neck_guide.md](./references/hands_props_layering_and_neck_guide.md), and
[psd2live_mcp_gotchas.md](./references/psd2live_mcp_gotchas.md).

### Step A: Generate Pixel-Aligned Alternate Assets & Real-Photo-Guided Hands
1. **Second Outfit & Alternate Hairstyle**: Generate sub-pixel aligned variants referencing the
   approved front portrait (templates in [prompts.md](./references/prompts.md)). With **Engine A (v4.0 NB3)**,
   run Calls 4 & 5 directly on the Outfit B portrait to obtain clean back hair, armless body+clean winter
   thighs, intact skirt under cardigan, back-collar rim, and full-width knit arms+hands (zero `See-through`
   needed!). With Engine B fallback, matte with `step1_remove_bg.py` and run `step2_seethrough_remote.sh`.
2. **Real-Photo-Guided Handheld Props & Hands**:
   - **Never** use procedural ovals for gripping hands. Capture or source a real hand photo matching
     the raised arm's exact forearm entry angle (Right hand = forearm from bottom-right; Left hand =
     forearm from bottom-left).
   - Generate bare-wrist anime hand + prop on flat `#FFFFFF` using the real-photo prompt templates
     in [prompts.md](./references/prompts.md), then decompose into 3 clean native RGBA layers
     (`back_hand`, `intact_prop`, `front_fingers`) via **NB3 Call 6** (preferred — zero color-threshold
     splitting!).

### Step B: Prepare Per-Outfit Independent Parts, 4-Layer Hands/Props & Seam-Free Arms
Use [`v3_hand_prop_4layer_splitter.py`](./scripts/v3_hand_prop_4layer_splitter.py) + the v4.0 NB3 assembly helpers in [nb3_native_decomp_engine.md](./references/nb3_native_decomp_engine.md):
1. **4-Layer Handheld Placement** (NB3 Call 6 native 3-layer preferred; fallback `split_shaft_prop_hand_4layer` / `split_cup_prop_hand_4layer`):
   - Splits each hand+prop image into `hand_grip_back` (wrist + rear palm), `prop` (complete prop
     with shaft cleanly inpainted behind fingers), and `hand_grip_front` (ONLY thumb + 4 curled
     fingers with soft upper-palm feather strictly above the sleeve cuff).
   - Always place rest-pose rotated parts with **`place_part_unclipped()`** (circumscribed max-corner
     radius `R = ceil(2 * max_r) + 48`, never clamping rest-pose hanging props to `[0, 1280]`).
   - For extended-finger procedural hands (e.g., Peace Sign), use `LW >= 320` so fingertips never clip.
2. **2-Layer Shirt Collar Split** (`split_outfit_collar_back_front`):
   - Extracts shaded back-collar + paints warm collarbone skin behind lower V-placket into
     `outfit_b_collar_back.png`, and clears the neck hole in `outfit_b_topwear.png` to `alpha = 0`.
   - When lifting a low neckline upward (`lift_collar_neckline_upward`), localize the lift strictly
     to the **center collar/inner scarf** (`|x - cx| <= 110`, tapering to `0px` by `|x - cx| >= 158`)
     so outer shoulder scarf drapes stay anchored low over both shoulder joints.
3. **Loose Outerwear Hybrid Decomposition & Real-Photo Long-Sleeve Anatomy (Verified v3.7–v3.9)**:
   - **Hybrid Wide-Scarf/Torso + Native Unwarped Sleeves**: For loose outerwear (cardigans, hoodies,
     coats) where sleeves touch the torso/pockets, generate a 0.0px-aligned **wide-open-arms sheet**
     to extract a **100% intact torso, pockets, and wide shoulder-draping scarf/ruffle** layered
     **OVER** the upper arms (`arm_upper < topwear`) to hide ±30° shoulder seams — **NEVER**
     anisotropically stretch/warp shorter wide-pose sleeves back onto rest-pose hands! Always keep
     **100% native, unwarped rest-pose sleeves and ribbed cuffs** from the rest portrait.
   - **Anatomical Inner Upper-Arm Width Reconstruction**: Resting torsos often occlude `20–26px` of
     the inner upper sleeve, leaving raw cut upper arms visibly thinner than forearms (`~50px` vs
     `~72px`). Mirror-reconstruct the occluded inner strip (`arm_upper` only, hidden behind `topwear`
     at rest) with matching soft knit lineart so upper arms emerge at full anatomical width
     (`>= forearm width`) in T-pose and bent-arm poses.
   - **Concentric-Circle Seamless Long-Sleeve Elbow Joint (Real-Photo Modeled)**: Measure `R_EL = min(r_out_up, r_out_fo)`
     at `el` (never larger than the sleeve's own half-width!). Give `arm_upper` (behind) an unclipped
     concentric lower semicircle `dist_el <= R_EL` with soft knit rim outline so the bent outer elbow
     forms ONE continuous C¹-tangent curve with **zero double-bulb**; keep `arm_fore` (in front)
     100% opaque & unclipped for `sf_el >= 0`, strictly inside `R_EL - 0.4` with soft alpha feather
     for `sf_el < 0`, and dissolve any harsh dark inner seam outline into warm cloth-crease beige at
     the V-crook. Do **not** add an extra circular elbow disc on long sleeves.
   - **Intact Cuff Rim Protection, Tilted-Cuff Lossless 5-Finger Split & Hand-to-Cuff Fit (Verified v3.9 → v4.2)**:
     Never slice cuffs with an arbitrary fixed `sf_wr` cutoff, and **NEVER** filter bare resting hands
     by `is_skin` largest connected component (dark anime lineart separates shaded outer fingers into
     smaller components and clips them!). On an isolated NB3 arm layer, use `is_skin` ONLY to linearly
     fit the tilted straight cuff bottom edge `s_cuff(pf) = slope * pf + intercept`, keep flared outer
     cuff corners strictly on the sleeve, preserve **100% of ALL foreground pixels below `s_cuff(pf) - 2px`**
     on the hand (all 5 fingers + dark outlines + shaded fingers lossless!), tuck resting wrists `~32px`
     deep behind the cuff along the measured wrist centerline, and verify rotated waving hands at **3× zoom**.
   - **Shared Elbow Bisector Law (`v_mid = normalize(vu + vf)`)**: Upper-arm (`vu`) and forearm (`vf`)
     axes differ by ~10° at rest; splitting by separate `su <= 0` and `sf_el >= 0` leaves a 2px inner-elbow
     wedge crack! ALWAYS partition across ONE shared bisector `s_mid = (p - el) · v_mid` with `s_mid <= +2.0`
     (upper) and `s_mid >= -2.0` (forearm) so `max(up_a, fo_a) == 1.000` everywhere at rest.
   - **Per-Outfit Independent Component Assembly (Dedicated Per-Outfit Legs, Sleeves & Collars)**:
     NEVER force Outfit B to reuse Outfit A's thighs/legwear (`l02/l03_legwear`) when skirt hems, thigh
     accessories (garters/stockings), or back-skirt tails differ! Extract dedicated clean Outfit B thighs
     (`ob_legwear-r/l`) directly from NB3 Outfit B's armless body layer below `ob_bottomwear`, extend
     each thigh `+42px` smoothly upward along its edge slopes behind the skirt hem, bind them to the same
     `DeformPair_Legwear` parent at unique `draw_order` (`44/46`, strictly behind skirts `52/54`), and
     crossfade both sets cleanly on `ParamOutfit` (`0.0` vs `1.0`). Also explicitly exclude back-skirt
     tail hues from Outfit A's `garter_zone` so zero tail slivers attach to `l03_legwear-l`.
   - **Pure-Neck De-Duplication & Balanced Neck Calibration (`l06_neck`)**: Trim NB3's bare outer shoulder
     wings (`|x - cx| <= 88–94px`, strictly inside garment straps/collars) to prevent duplicate shoulders
     peeking out at ±30° yaw, widen `l06_neck` horizontally `+15–18%` for natural proportions, and apply
     center-only collar lift (`+9–16px` inside `|x - cx| <= 110px`).
4. **Dynamic Chin-Cast Neck Shadow** (`generate_dynamic_neck_shadow`):
   - Generates soft V-curved warm rose-plum `fx_neck_shadow.png` for `Multiply` clipping onto `l05_neck`.

### Step C: Full `v4.0 Ultimate` MCP Rigging & Export
Adapt [`v3_ultimate_reference_rig.py`](./scripts/v3_ultimate_reference_rig.py) (or `projects/dudu_v2/rig_dudu_v2_tier3.py` for v4.0 NB3 multi-outfit models) ensuring these **6 non-negotiable engineering invariants**:
1. **Enforce `layer_draw_order` (NOT `rig_edit_structure`) after ALL modifiers**, and assert zero ties (`real_ties={}`):
   - Per-outfit legs strictly behind both skirts: `l01_bottomwear_back (30) < l02/l03_legwear (40/42) < ob_legwear_r/l (44/46) < l04_bottomwear (52) < ob_bottomwear (54)`
   - Collar/neck stack: `outfit_b_collar_back (60) < l05_collar_back (62) < l06_neck (74) < fx_neck_shadow (78) < upper_arms (84–90) < topwear (110/114) < face (150)`
   - Right arm 4-layer stack: `hand_grip_r_back (354) < hands (358–364) < forearm_r_cuff (370–374) < prop_mic (382) < hand_grip_r_front (388)`
   - Left arm 4-layer stack: `hand_grip_l_back (394) < hands (398–400) < forearm_l_cuff (406–410) < prop_boba (418) < hand_grip_l_front (424)`
2. **Pure Canvas-Pixel 1:1 Shoulder-Tracking Chain (+ Bilateral Symmetry Mirror Guard)**:
   - **NEVER** move `RotationDeformer`s inside `DeformBodyZBreath` (`[0..1]` `WarpDeformer` teleports
     child forearms `+530px`!) and **NEVER** put torso-only `swing_put` on topwear without arms.
   - Keep `DeformShoulderR/LBodyXY → DeformShoulderR/LBodyZ → DeformArmR/LUpper → Fore → Wrist` at
     canvas root, driven by 1:1 template-matched shoulder `(dx, dy)` shifts across `BodyAngleX/Y/Z` & `Breath`
     (auto-mirroring `(-dx_opp, dy_opp)` if either side's `bx_pos`/`bx_neg` drops out `< 5px`).
3. **Multi-Joint Cervical Neck Spine**:
   - Add bottom-pinned 2-segment `swing_put(fulcrum="bottom", preset="hair", parallel=0.14, delay=0.60)`
     on `l05_neck`, parent `fx_neck_shadow` directly to `DeformFaceContour` (`masked_by=[ArtMeshNeck]`,
     `Multiply`), and lag `ParamBodyAngleX/Y/Z` behind head angles by `0.12–0.15s` with overshoot.
4. **Silky Hair / Twin-Tails `parallel` Override**:
   - Always pass explicit `parallel=0.03–0.15` in `swing_put` (default `0.70` makes hair rigid!).
5. **Re-Query `back_hair_parent` After Disabling `m7`**:
   - Disabling `m7` removes its deformer chain; query `l00_1_back_hair_center`'s `parentId` afterward
     before binding alternate hair / twin-tails.
6. **Hide Cross-Outfit Patches via Rigid Off-Canvas `translate=[0.0, 60.0]`**:
   - Never use `scale=[0.001, 0.001]` (`GEOMETRY_NEW_DEGENERATE`) or duplicate opacity BlendShapes.

---

## Mandatory Visual QA Checklist (Direct-from-MP4 + Pose Sheets)

Before presenting ANY deliverable to the user, inspect ALL of the following via `read_file`:

### Tier 1 (`v3.1`) Mandatory Checks
1. `03_layout/qa_verify/ref_vs_layout_1to1.png` & `qa_receipt.json` — **12/12 gates PASS** (IoU >= 0.90, RGB MAE <= 14, zero facial Z-order inversions, zero skirt-over-thigh overlap, zero dark collar rim over neck).
2. `03_layout/debug/elbow_bend_check.png` — crisp continuous outer sleeve outline at 120° bend AND **1:1 flush wrist-width transition** between forearm cuff and waving palm (zero width step/overhang).
3. `04_model/qa_renders/qa_01_wave_and_poses.png` — rest pose (zero elbow seam), raised open-palm wave, **±30° yaw / ±20° pitch bilateral 1:1 shoulder lock (zero shoulder gap on BOTH arms)**, and natural `WinkSmile`.
4. `04_model/qa_renders/contact_preview_wave_big.png` & `contact_preview_blink.png` — hand stays 100% in frame, ghost-free 4-frame hand swap, clean asymmetric blink.
5. `04_model/qa_renders/cdp_qa/cdp_6pose_sheet.png` & `cdp_qa_receipt.json` — live Chrome WebGL **>= 55 FPS**, **0 JS errors**, **4/4 physics laws PASS**, zero ghost silhouettes at ±30° turns, and zero mouth skin halo under `gloom` tint.

### Tier 2 (`v3.0 Ultimate`) Additional Mandatory Direct-from-MP4 Checks
> **CRITICAL**: `view_render_poses` and exported `.mp4`/`.moc3` can tie-break equal `draw_order`
> values differently, and zoomed shoulder crops alone can miss full-body arm dislocations!
1. **Full-body `qa_01` pose sheet** AND **full-body 20-frame contact sheet extracted directly from
   `ShowcaseV3_PhaseC.mp4`** — verify shoulders, elbows, forearms, wrists, and hands stay 100%
   connected across every single frame in BOTH outfits!
2. **Zoomed crops extracted directly from exported `.mp4`**:
   - **Cross-Outfit Lower-Body + 3× Hands & Thighs Comparison Sheet (Mandatory v4.2 Gate)** —
     ALWAYS render side-by-side zoomed live crops of BOTH Outfit A & Outfit B lower body, both resting
     hands (verify **all 5 fingers + dark outlines + shaded back fingers 100% intact** and **0.0px wrist gap**),
     and both outfits' thighs (verify **0 missing outer contours**, **0 cross-outfit garter bleed**, and
     **0 back-skirt tail slivers** attached to leg meshes).
   - **T-Pose (侧平举 `ParamArmRA=+72°, ParamArmLA=-72°`), 112° Bent-Arm & 3× Wrist/Cuff Zoom Seam QA** —
     ALWAYS render BOTH outfits in **±72° T-pose (侧平举)**, **112° bent-arm**, **±30° yaw shoulder turn**,
     and **3× zoomed resting + waving cuff/wrist crops**! Verify: (a) upper arm width `>=` forearm width,
     (b) **0.0px inner-elbow wedge crack** at rest & ONE smooth continuous curve at 112° bend with zero
     double-bulb or hard dark bisecting line, (c) resting & waving hands connect with **0.0px gap** and
     dead-centered wrists inside intact ribbed cuffs, and (d) **0 duplicate bare shoulders** peeking at ±30° yaw.
   - **Collar + Neck + Chin Shadow (`Outfit B`)** — verify bare skin neck rises cleanly from behind
     white front collar flaps, with soft dark inner back-collar behind the neck.
   - **Right Mic Grip + Cuff**, **Right Peace Sign**, and **Left Boba Cup + Cuff** — verify true
     4-layer occlusion (`wrist < cuff < prop < fingers`) and **zero clipping** on Peace fingertips,
     Boba dome lid, and straw tip!
   - **6 consecutive Twin-Tail swing frames** — verify fluid S-curve tip whip (never rigid sticks!).
3. **`NeckFluidityV3` full-body + closeup MP4 frames** — verify curved cervical neck flex, gliding
   9-axis chin shadow, and head-leads-body S-curve lag.
4. **GitHub Pages Static Bundle Cache-Busting (`docs/index.html`)**:
   - ALWAYS append a version query string to every deployed `.p2lrt` URL (e.g., `stage/models/<char>.p2lrt?v=3.9`)
     and bump it on every push/rollback so browser HTTP caches never serve a stale model bundle after Pages updates.

---

## Deep Technical References & Reusable Scripts

### References
- [nb3_native_decomp_engine.md](./references/nb3_native_decomp_engine.md) — **Read first for v4.0**: `gemini-nano-banana-3` native RGBA 6-call decomposition recipe, `1K` reliability law, sub-pixel `head_crop_1to1` affine mapping, and the 5 non-negotiable v4.0–v4.2 assembly invariants (per-outfit independent legs/components, shared elbow bisector `v_mid`, tilted-cuff lossless 5-finger split, duplicate-shoulder neck trim, bilateral shoulder-lock symmetry guard).
- [hands_props_layering_and_neck_guide.md](./references/hands_props_layering_and_neck_guide.md) — **Read for Tier 2/3**: 4-layer handheld occlusion stack, real-photo hand prep & unclipped pivot math, 2-layer collar split, pure-rotation 1:1 shoulder lock, multi-joint cervical spine, `parallel` hair physics trap, and direct-from-MP4 QA.
- [psd2live_mcp_gotchas.md](./references/psd2live_mcp_gotchas.md) — 14 verified `psd2live` MCP & v4.0 assembly rules (`layer_draw_order` vs `rig_edit_structure`, no `RotationDeformer` inside `WarpDeformer`, `m7` parent re-query, off-canvas `[0, 60]` hide trick, `swing_put` lowercase enums & `parallel`, `keyform_apply`, `modifier_add(type="motion")`, and v4.0 NB3 per-outfit independent assembly invariants).
- [commercial_benchmarks.md](./references/commercial_benchmarks.md) — BanG Dream! 2023 & v3.0 Ultimate 40k-RMB showcase parameter, physics, timing, and calibration benchmarks.
- [prompts.md](./references/prompts.md) — Battle-tested prompt templates for front portrait, open-mouth, sub-pixel aligned alternate outfit/hairstyle, and real-photo-guided bare anime hands + props.

### Scripts
- **Tier 1 (v1.4–v3.1 Baseline & Automated QA)**: [`run_pipeline.py`](./scripts/run_pipeline.py), [`step1_remove_bg.py`](./scripts/step1_remove_bg.py), [`step1_birefnet_remote.sh`](./scripts/step1_birefnet_remote.sh), [`step2_seethrough_remote.sh`](./scripts/step2_seethrough_remote.sh), [`step3_build_layout.py`](./scripts/step3_build_layout.py), [`step3_5_verify_layers.py`](./scripts/step3_5_verify_layers.py), [`step4_rig_and_export.py`](./scripts/step4_rig_and_export.py), [`enhance_web_stage.py`](./scripts/enhance_web_stage.py), [`step4_5_cdp_qa.mjs`](./scripts/step4_5_cdp_qa.mjs), [`hand_generator.py`](./scripts/hand_generator.py), [`pipeline_config.py`](./scripts/pipeline_config.py).
- **Tier 2 (v3.0 Ultimate)**:
  - [`v3_hand_prop_4layer_splitter.py`](./scripts/v3_hand_prop_4layer_splitter.py) — Reusable 4-layer handheld prop splitter, unclipped pivot-centered rotation placer, 2-layer collar splitter, and dynamic chin-cast neck shadow generator.
  - [`v3_ultimate_reference_rig.py`](./scripts/v3_ultimate_reference_rig.py) — Full production-verified 157-parameter / 56-physics `v3.0 Ultimate` MCP rigging & export reference script.
