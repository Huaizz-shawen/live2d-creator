# `psd2live` Headless MCP Field Manual (v1.4 – v3.0 Gotchas & Verified Solutions)

Hard-won rules discovered during production Live2D builds (`utakata_tsukino` v1.1 → v3.0 Ultimate, 157 params / 56 physics groups) with `psd2live` v3.8.4:

1. **Always start headless MCP with `--profile full` & `cfg.MCP_TOKEN`**
   - `--profile core` exposes only 30 tools and omits `layer_import_images`.
   - Use `./gradlew run --args="mcp --port 23871 --token <cfg.MCP_TOKEN> --store <DIR> --profile full"` with `JAVA_HOME=/opt/homebrew/opt/openjdk@21`. Short custom bearer tokens are rejected with `IllegalArgumentException: Agent MCP bearer token is invalid` — always use `cfg.MCP_TOKEN` from `pipeline_config.py`.
   - Always terminate the server daemon in `finally:` so port `23871` is released.

2. **NEVER use `cmo3` export → re-import roundtrip to bypass modifier conflicts**
   - Exporting to `.cmo3` and calling `project_import_cmo3` corrupts `ArtMeshMouth` rendering into vertical stripes.
   - **Correct architecture (zero roundtrip)**: Omit manually articulated layers (arms, swappable hands, handheld props, alternate outfits/hairstyles, external protruding tongue) from the initial layout JSON so `m1 rig.scaffold` never owns them; after `rig_generate(modern-full)` finishes, import those PNGs via `layer_import_images`.

3. **NEVER call `canvas_warp` on modifier-owned meshes (`ArtMeshFace`, `ArtMeshIridesL/R`, etc.)**
   - Doing so rips the mesh out of `m1` and breaks the modifier stack (wiping all ~106 native parameters down to 1!).
   - **Safe alternative for Cheek Puff (`ParamCheekPuff`)**: Use `swing_put(preset="accessory", fulcrum="top", offset_along=0.48, physics_enabled=False, motions=[{"kind": "vertical", "segments": 1, "parameters": ["ParamCheekPuff"], "magnitude": 0.018, "zoom": 0.22, "softness": 0.78}])` — 100% modifier-safe!
   - **Safe alternative for Shrunken Shock Pupils**: Use `rig_deform(scale=[0.70, 0.70])` on native `ParamEyeBallForm = -1.0` across `ParamBrowLY/RY` keys.

4. **NEVER bind external meshes to `DeformEyeGazeL/R`**
   - Binding external eye overlays (Heart/Star/Dark irises) to `DeformEyeGazeL/R` breaks `m2 eye/fitted` and drops all 24 eye parameters!
   - **Correct pattern**: Parent eye overlays to `face_parent` (`DeformFaceContour`), clip via `masked_by=[eyewhite_l/r]`, lock `layer_draw_order` strictly between highlights (`250`) and eyelashes (`260`), and drive 3×3 gaze tracking via `rig_deform(translate)` on `ParamEyeBallX/Y` directly.

5. **ALWAYS use `layer_draw_order`, NEVER rely on `rig_edit_structure(static, draw_order=...)`!**
   - `rig_edit_structure(static, draw_order=...)` does **NOT** override layer-derived draw order — imported layers above the highest manifest layer silently clamp to the max manifest layer's order (e.g. `370.0`), creating **draw-order ties** that sort arbitrarily in exported `.mp4`/`.moc3` vs `view_render_poses` (causing back-palm to jump in front of props and cuffs!).
   - **Correct pattern**: Call `layer_draw_order(target=<real_layer_id>, order=<0..1000>)` for EVERY imported layer AFTER all `swing_put` and `modifier_add` calls, then assert exact values via `workspace_inspect({"target": "mesh:<id>"})`.

6. **NEVER nest `RotationDeformer` chains inside a `[0..1]` `WarpDeformer` (`DeformBodyZBreath`)**
   - Moving `DeformArmRUpper` into `DeformBodyZBreath` puts its origin into `[0..1]` normalized warp coordinates (`[0.348, 0.398]`), causing child `DeformArmRFore`/`DeformArmRWrist` to compute pixel offsets from `(0.35, 0.40)` and drop `+530px` onto the skirt!
   - **Correct pattern**: Keep the entire arm tree as a pure canvas-pixel `RotationDeformer` chain at canvas root, preceded by 1:1 measured shoulder-tracking deformers:
     `DeformShoulderR/LBodyXY (BodyAngleX/Y)` → `DeformShoulderR/LBodyZ (BodyAngleZ/Breath)` → `DeformArmR/LUpper` → `Fore` → `Wrist`.
   - Use `keyform_apply` geometry fields `"originX"`, `"originY"`, `"angle"`, `"scale"` (canvas pixels, **y-down**!) — NOT `"origin"`.

7. **Disable `m7` via `modifier_enable`, then RE-QUERY `back_hair_parent`!**
   - Calling `physics_put` on modifier-owned `m7`/`m10` fails; disable `m7` cleanly with `modifier_enable(id="m7", enabled=False)`.
   - Disabling `m7` destroys all `modifier:m7:...SourceChain` deformers! Always re-inspect `l00_1_back_hair_center`'s `parentId` (which falls back to `DeformFaceContour`) **after** disabling `m7` before importing Twin-Tails or back-hair extras.

8. **`rig_deform` units, safety gates & BlendShape hide trick**
   - `rig_deform` `translate` `delta` is in **normalized mesh bounds** (`x-right`, `y-down` on imported meshes), NOT pixels! (e.g., on a 43×49px iris overlay, `±7.5px / ±5.5px` gaze = `[±0.175, ∓0.112]`; on 420×250px heart particles, `±14px` float = `[0.0, ±0.055]`).
   - `scale=[0.001, 0.001]` triggers `GEOMETRY_NEW_DEGENERATE`. To hide a normal-param-driven mesh (like Sailor elbow fold patch `m_ep_r` on `ParamArmRB`) when a `blend_shape` (`ParamOutfit=1.0`) is active, use rigid off-canvas translation `{"type": "translate", "delta": [0.0, 60.0]}` at `{"ParamArmRB": 0.0, "ParamOutfit": 1.0}` — passes safety gate 100% and moves it `3000px` off-canvas at all angles!
   - Soft-blurred low-alpha PNGs (like `fx_neck_shadow.png`) can fail `keyform_apply` with `GEOMETRY_INVALID_TOPOLOGY`. Parent them directly to `DeformFaceContour` with `masked_by=[ArtMeshNeck]` instead of keyforming their mesh vertices!

9. **`swing_put` enum casing & `parallel` rigid-body trap**
   - `preset` (`"hair"`, `"cloth"`, `"accessory"`) and `fulcrum` (`"auto"`, `"top"`, `"bottom"`, `"left"`, `"right"`) MUST be **lowercase**.
   - `rig_edit_structure` `blend_mode` MUST be **PascalCase** (`"Normal"`, `"Multiply"`, `"AdditiveGlow"`).
   - **CRITICAL**: `swing_put` defaults `"parallel"` to **`0.70`** (rigid-body block shift!). Always explicitly pass `"parallel": 0.03–0.15` for silky hair/twin-tails/bows/cat-ears/cervical neck!

10. **Author custom motions via `modifier_add(type="motion")`, NOT `motion_put`**
    - `motion_put` runs pre-modifier and strips all modifier-created parameters (`ParamEyeLOpen`, `ParamAngleX/Y/Z`, etc.) on export.
    - `modifier_add(type="motion", version=1, targets=[{"kind": "mesh", "id": face_mesh}], config=<clip>)` preserves 100% of all 157 parameters into `.motion3.json`, `.mp4`, and `.mov`.
    - Clamp final motion key times to `math.floor(duration * 1000) / 1000` to avoid float32 range errors.

11. **`layer_import_images` & general MCP schema reminders**
    - `LayerImport.placedLayer` trims transparent borders (`alpha > 0`) and centers on `at=[cx, cy]` at 1:1 scale. Always compute `at` from the tight non-zero alpha bounding box (even if off-canvas in rest pose!).
    - Do NOT pass a modifier deformer ID directly to `layer_import_images`; import first, then `object_edit_appearance(action="bind", kind="mesh", space="canvas")`. Use `action="move", kind="rotation", space="local"` for deformers.
    - `workspace_inspect(scope="objects")` max `limit` is `24` (paginate via `res["next"]`) and omits `draw_order` — query `workspace_inspect({"target": "mesh:<id>"})` for exact `static.draw_order`.
    - Synchronous ops (`swing_put`, `hit_area_preset`) must NOT receive `wait_ms`.
    - `view_render_poses` accepts `background` in `["transparent", "checkerboard"]` and max `columns=3`.
    - Full-scaffold modifiers (`eye.highlight`, `mouth.tongue`, `outfit.ribbons`, `outfit.skirt`) require `targets = m1["targets"]`.

13. **Interactive Parameter-Driven `swing_put` (`ParamCheekPuff`, `ParamEarDroop`) & `SwingDeformer.kt` Sign Rules**:
    - `SwingAlgorithm.kt` ALWAYS ignores any custom `parameters` field passed to `swing_put` and creates a private output parameter `modifier:<swing_id>:7377696e673a<kind_hex>3a30` (`-1..+1`).
    - When `physics_enabled=False`, NOTHING drives that private parameter until you bind a **`modifier_add(type="physics", version=1)`** taking your public slider (`ParamCheekPuff` / `ParamEarDroop`) in `inputs` and the generated `modifier:<id>:swing:...` parameter(s) in `outputs` (`scale=2.4`).
    - **CRITICAL Normalization Rule for `[0.0, 1.0]` inputs**: `normalization` MUST include BOTH `"position": {"min": -10.0, "default": 0.0, "max": 10.0}` AND `"angle": {"min": 0.0, "default": 0.0, "max": 30.0}` (NEVER `[-30, 30]`, which maps `0.0` rest to `-30°` and warps the mesh at neutral rest!).
    - **CRITICAL `SwingDeformer.kt` `lift` Sign Rule (`newAlong = px*L - b*sin(a) - lift*L*d^2`)**: **Positive `lift` (+0.25..+0.35)** *subtracts* from length (foreshortens/shrinks airplane ears cleanly!), whereas negative `lift` stretches ears longer! Combine positive `lift` with negative `zoom` (`-0.24`) so folded airplane ears shrink compactly instead of looking oversized.
    - **Stacking >0.50 Cheek Puff**: Single `swing_put` clamps `zoom <= 0.50`; to boost cheek ballooning cleanly, stack a second localized lower-cheek `swing_put` (`offset_along=0.62, zoom=0.18`) and wire BOTH swing outputs into the same `phys_cheek_puff` modifier.
    - **Chunking `keyform_apply`**: Keep `changes` array `<= 80` items per RPC call (larger arrays trigger `array length outside allowed range`).
    - **Multi-Axis Hand & Prop Truth Tables**: Prefer `kind="normal"` (`0..1`) for `ParamOutfit`, `ParamPropMic`, and `ParamPropBoba` so multi-outfit hands (`m_hr_r`, `m_hw_r`, `ob_hr_r`, `ob_hw_r`) can use exact 2×3×2 opacity truth tables with zero `KEY_INCOMPLETE` or BlendShape-delta conflicts.
    - **Loose Outerwear Hybrid Split, Concentric Elbow Joint & Intact Cuff Rim (Verified v3.7–v3.9)**:
      1. *Hybrid Wide-Scarf/Torso + Native Sleeves*: Extract intact torso/pockets/wide shoulder-draping scarf from a 0.0px-aligned wide-arms sheet (layered above `arm_upper`), and pair with **100% native unwarped rest-pose sleeves** — never stretch/warp shorter wide-pose sleeves onto rest-pose hands (causes upper-arm creases & cut cuffs). Localize any upward collar lift (`|x - cx| <= 110`) so outer scarf shoulder drapes stay anchored low over shoulder joints.
      2. *Anatomical Upper-Arm Width*: Reconstruct the `20–26px` inner upper-sleeve strip occluded behind the resting torso (`arm_upper` only, hidden behind `topwear` at rest) with mirrored knit grain + soft lineart so upper arms are naturally `>=` forearm width when raised.
      3. *Concentric-Circle Seamless Elbow (`R_EL = min(r_out_up, r_out_fo)`)*: Give `arm_upper` an unclipped lower concentric semicircle (`dist_el <= R_EL`, soft outline) and keep `arm_fore` 100% opaque & unclipped for `sf_el >= 0` (clipping to `R_EL - 0.4` with soft alpha feather strictly for `sf_el < 0`, dissolving harsh dark inner seam lines into warm cloth-crease beige at the V-crook). Omit extra floating circular elbow discs on long sleeves — eliminates double-bulb/lollipop elbow bumps completely.
      4. *Intact Ribbed Cuff Rim & 3× Hand-Cuff Check*: Terminate the cuff strictly at `sf_hand_min` (excluding only `hand_skin` + its dark side-outline whiskers below `sf_hand_min + 1px` — never a fixed short `sf_wr` cutoff!), tuck resting wrists `~32px` deep behind the cuff along the measured wrist centerline, and pre-simulate rotated waving hands at 3× zoom before rigging.
      5. *GitHub Pages Cache-Busting*: Always version `.p2lrt` URLs in `docs/index.html` (`stage/models/<char>.p2lrt?v=X.Y`) on every deploy or revert so browsers fetch the new bundle immediately.

14. **`v4.0` Nano Banana 3 Native-Decomp & Per-Outfit Independent Assembly Rules (Verified `dudu v2.0 → v2.2`)**:
    - **`1K` Multi-Layer Reliability Law**: Always call `gemini-nano-banana-3` with `--image-size 1K --background transparent --thinking-level high --output-mime-type image/png` for 3–6 layer responses (`2K` hits HTTP/2 `unexpected EOF` after ~125s; `1K` completes in 80–110s and maps ~1:1 onto `1280×1280`).
    - **Shared Elbow Bisector (`v_mid = normalize(vu + vf)`)**: Upper-arm (`vu`) and forearm (`vf`) angles differ by ~10°; splitting with separate `su <= 0` and `sf_el >= 0` leaves a 2px inner-elbow wedge crack! ALWAYS partition across ONE shared bisector `s_mid = (p - el) · v_mid` (`up: s_mid <= +2.0`, `fo: s_mid >= -2.0`) so `max(up_a, fo_a) == 1.000` everywhere at rest.
    - **Tilted Cuff-Line Lossless 5-Finger Hand Split (`s_cuff(pf)`)**: NEVER extract bare fingers via `is_skin` largest-connected-component filtering (dark anime outlines disconnect shaded outer fingers and drop them!). Fit `s_cuff(pf) = slope * pf + intercept` from the wrist top edge, keep flared outer knit cuff corners on the sleeve, preserve **100% of ALL foreground pixels below `s_cuff(pf) - 2px`** on the hand, and add a `32px` wrist tuck behind the cuff.
    - **Per-Outfit Dedicated Legs (`ob_legwear-r/l` on `DeformPair_Legwear`)**: NEVER reuse Outfit A's `l02/l03_legwear` for Outfit B when skirt silhouettes or thigh accessories differ! Extract Outfit B's own clean thighs strictly below `ob_bottomwear`, extend them `+42px` smoothly upward along each thigh's edge slopes behind the skirt hem, import under `parent_map["l02_legwear-r"]` (`DeformPair_Legwear`) at unique `draw_order` (`44/46`, strictly behind skirts `52/54`), and toggle BOTH sets cleanly on `ParamOutfit`. Exclude back-skirt tail hues from Outfit A's `garter_zone` so zero tail slivers leak onto `l03_legwear-l`.
    - **Pure-Neck Cylinder Clip (No Trapezius Wings!) & Bilateral Shoulder-Lock Mirror Guard**: Trim NB3 `l06_neck` outer trapezius/shoulder wings strictly to the narrowest collar opening (`|x - cx| <= 44px`, NOT `±94px`!), because during `±10°` `ParamBodyAngleX` torso sway `l07_topwear`'s ruffled collar translates horizontally further than `DeformNeck` — wide trapezius slopes (`±92px`) will pop out behind the opposite side of the collar and look like a dislocated neck! In `measure_shoulder_shifts`, if either side's `bx_pos`/`bx_neg` drops out (`|dx| < 5px`), automatically mirror `(-dx_opp, dy_opp)` from the valid opposite side.
    - **CRITICAL: `psd2live 3.8.4` `physics3.json` Scientific-Notation + 63-Byte Truncation Bug**: When exporting `vtube-studio` / Cubism runtime, `psd2live 3.8.4` corrupts hex `"swing:"` (`7377696e673a`) into scientific notation (`7377696` + **673 zeroes**), silently killing **100% of `swing_put` physics outputs** (hair strands, ahoge, cat ears, cheek puff, airplane ears, skirt swing, glasses glare) in Cubism Web / PixiJS / VTube Studio (even though `psd2live`'s internal MP4 preview still works from in-memory IDs!). Additionally, `.moc3` truncates parameter IDs to 63 chars (64-byte C strings) and disambiguates duplicates with `-2/-3/-4` (`m34` cloth sim, long `swing_put` IDs) while `physics3.json` emits untruncated IDs. **ALWAYS run `repair_physics3_ids()` from `step4_rig_and_export.py`** right after every `project_export_target` and assert **100% of `Output[].Destination.Id` match `*.cdi3.json`** + zero `"0000000000"` substrings!
    - **Never call `canvas_rotation(..., add_to="parent_of_selected")` on an `m1`-owned mesh (e.g. `l06_neck`)**: Inserting a base `RotationDeformer` directly inside `m1`'s generated deformer tree invalidates `m1` parent hashes (`face_parent` not found) and strips `ParamBodyAngleX` from the model. For `m1`-owned meshes, use modifiers (`swing_put` / `modifier_add`) instead, and keep `canvas_rotation` strictly on root-imported limbs/props!
    - **Collar-Locked Neck Replacement (`m1` `ArtMeshNeck` 3× `ParamBodyAngleX` Overshoot Fix)**: `psd2live`'s `m1` moves `ArtMeshNeck` **~3× further horizontally** on `ParamBodyAngleX` (`±8.2px` at `±7.2`) than `ArtMeshTopwear` (`±2.7px`), making the neck visibly dislocate and pop out of narrow collars during left/right body sway. **Canonical fix**: leave `m1`'s `ArtMeshNeck` untouched in `m1` with `static opacity = 0.0`, import `parts/l06_neck.png` directly onto `top_parent` (`DeformBodyZBreath` — exact same deformer as the collars!) as `m_neck_clean`, mask `m_neck_shadow` to `[m_neck_clean]`, and apply subtle `fulcrum="bottom", parallel=0.0, magnitude=0.025` `neck_cervical_spine` on `m_neck_clean` -> **0.0px neck-to-collar drift** across all body axes!
