# Hands, Props, Layering, Collar Split & Multi-Joint Neck Engineering Guide (v3.0 Ultimate)

Battle-tested engineering playbook distilled from building the 157-parameter / 56-physics **v3.0 Ultimate** Live2D model (`utakata_tsukino_v3_0`), covering every subtle 2.5D layering, hand anatomy, shoulder-lock, neck-joint, and hair-physics pitfall.

---

## 1. Solving Non-Linear Handheld Occlusion: The 4-Layer Stack

When a character holds a microphone, drink cup, or wand while wearing long sleeves, treating "the hand" as a single layer creates an impossible 3-way occlusion cycle:
- **Sleeve cuff** must cover the **wrist** (`cuff > wrist`),
- **Hand** must wrap around the **prop** (`hand > prop`),
- **Prop lower end** (mic shaft bottom / cup bottom) must protrude **outside** and cover part of the **sleeve cuff** (`prop > cuff`).

### Proven Solution: Split the Hand into `Back (Wrist+Palm)` and `Front (Fingers+Thumb)`

Breaking the hand into two layers eliminates the cycle completely into a strictly linear, zero-tie 4-layer stack (enforced via **`layer_draw_order`**, NEVER `rig_edit_structure`):

| Layer (Back → Front) | Example `layer_draw_order` (Right / Left) | Exact Art Contents & Boundary Rules |
| :--- | :---: | :--- |
| 1. **`hand_grip_back`** | `416` / `446` | Bare wrist entering the sleeve cuff + lower/side palm heel **behind** the prop. |
| 2. **`forearm_sleeve_cuff`** | `420–423` / `450–453` | Forearm sleeve & elbow patches (Sailor + Alternate Outfit). Cleanly covers the wrist! |
| 3. **`prop` (`mic` / `boba`)** | `426` / `456` | Complete prop silhouette (shaft inpainted behind fingers). Lower end naturally protrudes **in front of** and occludes the sleeve cuff! |
| 4. **`hand_grip_front`** | `430` / `460` | **ONLY** the thumb + 4 curled fingers wrapping across the front of the prop, with a soft 12–28px alpha feather into the upper palm strictly **above** the cuff rim (never overlapping the sleeve cuff!). |

### Real-Photo-Guided Hand Generation & Unclipped Rotation Rules
1. **Never draw gripping hands with procedural ellipses** — stacked ovals look like sausages at 1024px. Instead:
   - Take or source a real-life hand reference photo matching the **exact forearm entry direction** of the character's raised arm:
     - **Character's Right Hand (viewer-LEFT)**: forearm enters from **bottom-right**; thumb wraps from the right (inner) side; 4 stepped fingers curl from the left (outer) side; lower prop hangs to the left of the wrist.
     - **Character's Left Hand (viewer-RIGHT)**: forearm enters from **bottom-left**; thumb hugs the upper-left (inner) side; 4 fingers curl around the front-right (outer) wall; lower prop sits to the right of the wrist.
   - Generate bare-wrist anime hand + prop on flat `#FFFFFF` via `image-generator` (see [prompts.md](./prompts.md)), referencing **both** the hand photo and the character's `reference.png` for skin/lineart match.
2. **Unclipped Pivot-Centered Rotation Math (CRITICAL!)**:
   - Rest-pose hands sit near `y = 1080` on a `1280×1280` canvas; hanging props (like a boba cup + straw) extend past `y = 1280` in rest pose!
   - **NEVER** paste rotated hand/prop PNGs onto a `[0, 1280]` canvas before cropping, and **NEVER** use `hypot(w, h) / 2` as half-size when `src_pivot` is off-center (it slices off fingertips or cup domes/straws!).
   - Always compute the exact circumscribed radius around `src_pivot`:
     ```python
     max_r = max(
         math.hypot(px, py),
         math.hypot(sw - px, py),
         math.hypot(px, sh - py),
         math.hypot(sw - px, sh - py),
     )
     R = int(math.ceil(2.0 * max_r)) + 48
     ```
   - Crop tightly from the `R×R` rotated square (`pad=2`) and compute exact canvas-space `at = [dst_pivot[0] - mid + x0 + w/2, dst_pivot[1] - mid + y0 + h/2]`. `psd2live` imports off-edge rest-pose parts cleanly; when the arm raises, the full prop swings cleanly inside the viewport.
   - For procedural hands (`hand_peace_r`), use generous temp canvas `LW >= 320` so extended fingertips always have `30+ px` margin.

---

## 2. Shirt Collar vs. Neck 2-Layer Split (Alternate Outfits)

When `See-through` decomposes a collared outfit (e.g., knit cardigan + white shirt + bow tie), it paints the **shaded gray inner back of the shirt collar** opaquely inside `topwear`. Placing `topwear` in front of `l05_neck` makes a "gray turtleneck/choker" cover the front of the character's neck!

### Proven 2-Layer Collar Split
1. **Flood-fill & extract** the shaded inner back-collar oval + top rim from `outfit_b_topwear.png` into **`outfit_b_collar_back.png`**.
2. **Fill warm collarbone skin** (sampled from the lower edge of `l05_neck`) behind the lower V-placket slit inside `outfit_b_collar_back.png` so tilting the neck never exposes a white gap below `l05_neck`.
3. **Clear** the neck opening in `outfit_b_topwear.png` to `alpha = 0` while preserving the crisp white front collar flaps & bow tie.
4. **Lock `layer_draw_order`**:
   - `outfit_b_collar_back` = **`45`** (strictly **behind** `l05_neck = 70`)
   - `l05_neck` = **`70`** (natural skin neck emerges out of the collar!)
   - `fx_neck_shadow` = **`72`** (dynamic chin-cast shadow clipped to `l05_neck`)
   - `outfit_b_topwear` = **`125`** (crisp front collar flaps & bow tie strictly **in front of** `l05_neck` and behind `l11_face = 130`).

---

## 3. Bulletproof Shoulder Lock: Pure Canvas-Pixel Arm Chain + 1:1 Torso Sync

### Why Shoulders Detach — Two Traps to NEVER Fall Into
1. **Trap A (`parent = None` root arms)**: If `DeformArmRUpper`/`LUpper` sit at static world root, any `ParamBodyAngleX/Y/Z` or `ParamBreath` shifts the torso (`DeformBodyZBreath`) away from the arms by up to `19px` horizontally and `13px` vertically!
2. **Trap B (Moving `DeformArmUpper` into `DeformBodyZBreath` warp deformer)**: `DeformBodyZBreath` is a `[0..1]` normalized `WarpDeformer`. Moving a `RotationDeformer` into it converts `DeformArmUpper`'s origin to `[0.35, 0.40]` while child `DeformArmFore`/`Wrist` compute pixel offsets from `(0.35, 0.40)` — teleporting forearms `+530px` down onto the skirt!
3. **Trap C (Torso-only `swing_put`)**: Putting a `swing_put` warp on `l09_topwear`/`outfit_b_topwear` without moving the arms detaches the shoulders by another `10–15px` on every head turn.

### Proven Solution: 1:1 Measured Pure-Rotation Shoulder-Tracking Chain
1. Keep the **entire arm hierarchy as pure canvas-pixel `RotationDeformer`s** starting at canvas root (`parent = None`):
   ```text
   DeformShoulderRBodyXY   (ParamBodyAngleX, ParamBodyAngleY — 3×3 measured originX/Y)
    └─ DeformShoulderRBodyZ (ParamBodyAngleZ, ParamBreath    — 3×2 measured originX/Y + ±2.5° tilt)
        └─ DeformArmRUpper  (ParamArmRA)
            ├─ DeformArmRElbowPatch (0.5 * ParamArmRB)
            └─ DeformArmRFore       (ParamArmRB)
                └─ DeformArmRWrist  (ParamWristR)
   ```
2. **1:1 Pixel Measurement**: Render single-pose `1:1` viewport crops around both shoulders (`neutral`, `BX=±10`, `BY=±10`, `BZ=±10`, `Breath=1.0`) and measure the exact `(dx, dy)` of each shoulder socket on `ArtMeshTopwear` via template matching.
3. Keyform `DeformShoulderR/LBodyXY` (`originX = sh_x + dx`, `originY = sh_y + dy`) and `DeformShoulderR/LBodyZ` (relative `originX = dx`, `originY = dy`, `angle = (BZ/10)*2.5`).
   - Result: **0.00px shoulder drift** across every `BodyAngleX/Y/Z` & `Breath` combination, **and 0.00px elbow/forearm dislocation**!

---

## 4. Multi-Joint Anatomical Cervical Spine (Eliminating "Bobblehead" Stiffness)

In `psd2live`'s default `modern-full` rig, `ArtMeshNeck` (`l05_neck`) has **`0` head-tracking keyforms** — it stays completely frozen while `DeformHeadRotation` spins the head on a single rigid pivot!

### 3-Part Supple Head–Neck–Body Rig (100% Modifier-Safe)
1. **2-Segment Curved Cervical Spine (`neck_cervical_spine`)**:
   - Apply `swing_put(targets=[l05_neck], preset="hair", fulcrum="bottom")`:
     - Lateral: `segments=2, magnitude=0.22, softness=0.44, parallel=0.14`, physics `length=5.6, mobility=0.91, delay=0.60, acceleration=1.48, output_scale=1.60` (C7 base stays anchored inside the collar while C1–C5 arches flexibly into an S-curve with ~0.08s biological inertia).
     - Vertical: `segments=1, magnitude=0.08, softness=0.52, parallel=0.15, zoom=0.07`, physics `length=5.0, delay=0.54` (elongates smoothly on gaze-up, compresses under chin on nod-down).
2. **Dynamic 9-Axis Chin-Cast Neck Shadow (`fx_neck_shadow.png`)**:
   - Soft V-curved warm rose-plum shadow (`Multiply`, `opacity=0.65`, `layer_draw_order=72`), parented directly to **`DeformFaceContour`** and clipped via **`masked_by=[ArtMeshNeck]`**.
   - Automatically glides down/up/sideways/tilts with the chin in full 9-axis without needing manual keyforms (avoiding `GEOMETRY_INVALID_TOPOLOGY` on soft-blurred meshes!).
3. **Organic Motion Phrasing**:
   - Always lag `ParamBodyAngleX/Y/Z` behind `ParamAngleX/Y/Z` by **`0.12–0.15s`**, and use **fast-start → soft-settle + micro-overshoot** curves rather than symmetric sine waves.

---

## 5. Silky Multi-Strand Hair & Twin-Tails (`parallel` Trap!) + Mandatory MP4 QA

### Avoiding "Rigid Stick" Hair Physics
- `psd2live`'s `swing_put` defaults to **`parallel = 0.70`** (70% rigid-body block shift!) if `parallel` is omitted!
- Always pass explicit low `parallel` values:
  - **Long straight hair / back wings**: `segments=3, parallel=0.10–0.15`
  - **Long Twin-Tails**: `segments=3, parallel=0.03, magnitude=0.54, softness=0.35, lift=0.10, length=17.5/18.6, mobility=0.96, delay=1.32/1.44, acceleration=1.48, output_scale=2.35` + vertical bounce (`parallel=0.05, zoom=0.06`)
  - **Twin-tail satin bows & cat ears**: `parallel=0.08–0.10`

### Mandatory Direct-from-MP4 Full-Body + Closeup QA Rule
`view_render_poses` and exported `.mp4`/`.moc3` runtimes can tie-break equal `draw_order` values differently, and zoomed shoulder crops alone can miss full-body arm dislocations! **Before ANY delivery, ALWAYS inspect ALL 4 via `read_file`:**
1. **Full-body `qa_01` pose sheet** + **full-body 20-frame MP4 contact sheet** (verify shoulders, elbows, forearms, wrists, and hands stay 100% connected across every frame!).
2. **Zoomed crops extracted directly from the exported `.mp4`** of:
   - Shirt collar + neck + chin shadow (`Outfit B`),
   - Right Mic hand + cuff & Left Boba hand + cuff (verify 4-layer occlusion & unclipped fingertips/dome/straw!),
   - 6 consecutive twin-tail swing frames (verify fluid S-curve tip whip, not rigid sticks!).
3. **Both full-body AND closeup exported `.mp4` videos** (including `NeckFluidityV3`).
