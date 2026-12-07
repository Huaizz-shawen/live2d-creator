# Battle-Tested Image Generation Prompts (v1.4 – v3.1 Ultimate)

Use these templates when preparing the character portrait, open-mouth base, AI-inpainted back hair, alternate outfits, alternate hairstyles, and real-photo-guided handheld prop hands.

---

## 0. Pre-Generation "Anti-Decomp-Failure" Composition Rules (Read Before Generating!)

Before spending GPU / rigging time, **explicitly avoid these 5 high-risk compositions** in your front anchor portrait (learned from real multi-character failures & peer `live2d-forge` production benchmarks):

1. **No handheld props occluded by clothing or torso**: Draw the base anchor portrait **empty-handed**; add handheld props (swords, mics, cups, gourds) later via dedicated 4-layer hand+prop overlays.
2. **No hair draping across arms/sleeves**: Keep side hair cleanly behind shoulders or inside the shoulder silhouette so `See-through` never fuses hair pixels into `handwear-l`/`handwear-r`.
3. **No large semi-transparent lace / sheer veils over skin or background**: Translucent overlays confuse both matting and semantic layer decomposition; use crisp opaque cel-shaded fabrics instead.
4. **No tight skin-hugging pendants or complex crisscrossing ribbons forming tiny enclosed background holes**: Keep chokers/ribbons cleanly seated against clothes/hair without thin floating loops (or use `step1_remove_bg.py --remote-birefnet` if the character design mandates flowing ribbons!).
5. **If planning Tier 2 swappable handheld prop hands**: Prefer **loose/flared sleeves or clean symmetrical cuffs** at the wrist rather than tight asymmetrical wrapped bracers/gauntlets (tight form-fitting bracers reveal seam angles when swapping wrist poses; for characters with tight bracers like LiBai, keep original intact arms and focus Tier 2 on flagship Facial FX + Physics!).

> **Transparent-BG Tip**: When using an image generator that natively supports transparent RGBA output (e.g., GPT Image transparent mode), prefer direct transparent output to avoid matting entirely — `step1_remove_bg.py` automatically detects and preserves authentic RGBA inputs!

---

## 1. Front-Facing Symmetrical Half-Body Portrait (Anchor Image)

> **Goal**: Clean symmetrical front-facing anime half-body standing illustration, arms resting naturally at sides (slightly clear of waist so arms decompose cleanly!), pure solid white background (`#FFFFFF`) or native transparent background, closed clean anime lineart, zero perspective tilt.

```text
Create a clean, high-resolution 2D Japanese anime Live2D character sheet illustration of <CHARACTER_NAME>, matching the character design, hair, eyes, and outfit in <REFERENCE_IMAGE_PATH>.

STRICT LIVE2D COMPOSITION REQUIREMENTS:
1. Front-facing symmetrical standing half-body / thigh-up portrait (head to mid-thigh, centered with generous top/left/right margins).
2. Arms hanging naturally straight down along both sides with a small clean gap between arms and waist/skirt (do NOT cross arms, do NOT hold props in hands, do NOT put hands on hips or chest).
3. Head completely level and facing directly forward (0° yaw, 0° tilt), looking straight at camera.
4. Expression: calm gentle closed-mouth smile (or soft open smile if generating the open-mouth base directly).
5. Anti-decomposition-failure hygiene:
   - Keep hair cleanly separated from both arms/sleeves (NO hair locks crossing in front of the arms).
   - Avoid large semi-transparent lace/veils or tangled floating ribbons creating tiny enclosed white pockets.
   - Avoid complex skin-hugging thin chains/pendants draped over the neck (keep collars/neckwear crisp and readable).
6. Art style: crisp anime cel-shaded light-novel / Live2D illustration with clean closed lineart, flat even front lighting (no dramatic side cast shadows, no bloom/lens flare, no particles, NOT semi-realistic).
7. Background: pure flat uniform solid white (#FFFFFF), zero gradients, zero shadows, zero text/watermarks.
8. Aspect ratio: 3:4 portrait.
```

> **Human-in-the-loop Gate (Pre-Rig Readiness Check)**: ALWAYS show the generated front portrait to the user and verify: (a) symmetrical 0° face, (b) clear arm-to-waist gaps, (c) zero hair-over-arm overlaps, (d) clean closed anime lineart, before moving to open-mouth generation and GPU decomposition.

---

## 2. Pixel-Aligned Open-Mouth Variant (Base for `See-through`)

```text
Edit <APPROVED_FRONT_PORTRAIT_PATH> ONLY at the mouth region:
- Keep the entire image — head, hair, eyes, eyebrows, nose, face contour, neck, outfit, arms, hands, pose, lighting, and pure white background — 100% pixel-identical.
- Change ONLY the closed mouth into a cute, modest happy anime open-mouth smile showing a crisp white upper teeth row, warm dark-crimson oral cavity, and soft pink lower tongue.
- Do NOT make the mouth overly wide or gaping; keep delicate bishoujo proportions.
```

---

## 3. Pixel-Aligned Second Outfit Variant (`ParamOutfit` — Sub-Pixel Lock)

> **Goal**: Edit ONLY the clothing so head, face, hair, pose, arm silhouette, and scale stay pixel-identical (`face_MAE < 8/255`), enabling seamless outfit swapping on shared 3-segment arm bones after `See-through` decomposition.

```text
Edit <BASE_PORTRAIT_RGBA_OR_WHITEBG_PATH> ONLY to change the character's outfit into <OUTFIT_B_DESCRIPTION> (e.g., cream-beige Japanese preppy V-neck knit cardigan with dark-brown buttons, left-chest school crest, white collared shirt + burgundy/navy tartan bow tie, matching tartan pleated skirt, and long cream knit sleeves):
1. Keep the head, face, eyes, mouth, neck, hair, body posture, shoulder width, arm angles, hand positions, canvas framing, and pure solid white (#FFFFFF) background 100% pixel-identical in position and scale!
2. Long sleeves MUST follow the exact same straight hanging arm contours and wrist positions as the original outfit so both outfits share the exact same shoulder/elbow/wrist Live2D joints.
3. Match the exact cel-shaded anime art style, lineart thickness, and flat front lighting of the original image.
4. Pure flat uniform solid white (#FFFFFF) background, zero shadows, zero text.
```

---

## 4. Pixel-Aligned Alternate Hairstyle Variant (`ParamHairTwinTails`)

```text
Edit <BASE_PORTRAIT_RGBA_OR_WHITEBG_PATH> ONLY to change the character's back hairstyle into <HAIRSTYLE_B_DESCRIPTION> (e.g., lush long silky twin-tails tied high on both sides with matching navy/burgundy satin ribbon bows):
1. Keep the face, eyes, eyebrows, mouth, front bangs, cheek side-locks, neck, outfit, arms, hands, body position, scale, and pure solid white (#FFFFFF) background 100% pixel-identical!
2. Replace ONLY the long straight back hair behind the shoulders with lush, symmetrically cascading twin-tails with graceful flowing tips and matching hair color/gloss highlights.
3. Keep generous white margins on left and right so the twin-tail tips are NEVER cropped by the canvas edge.
```

---

## 5. Real-Photo-Guided Bare Anime Hand + Handheld Prop (for 4-Layer Occlusion!)

> **Why**: Using a real hand photo (matching exact raised-arm forearm entry angle) + character `reference.png` produces natural anime girl hands (stepped fingers, nails, graceful thumb wrap) instead of robotic procedural ovals — and omitting clothing makes the 4-layer split (`wrist_back < sleeve_cuff < prop < front_fingers`) razor-clean!

### A. Character's Right Hand Holding Handheld Prop (Viewer-LEFT, Forearm from Bottom-Right)
```text
Generate a high-resolution anime illustration of a cute anime girl's right hand holding <PROP_DESCRIPTION>, strictly matching BOTH:
1. The exact hand pose, finger curvature, thumb wrap, wrist angle, and proportion of the real-life reference photo <USER_HAND_PHOTO_PATH> (forearm/wrist entering from BOTTOM-RIGHT, slender right hand gripping the vertical shaft, thumb wrapping leftward across the upper handle, four slender tapered fingers curling cleanly from the left side across the front in a natural stepped curve from index highest to pinky lowest, and the lower end of the prop extending straight downward cleanly to the left of the wrist).
2. The exact anime cel-shaded art style, skin color, soft shading, and clean warm dark lineart of the character in <CHARACTER_REFERENCE_PATH>.

CRITICAL RULES:
- Pure solid flat #FFFFFF white background, NO background shadows, NO room background, NO text/logos.
- DO NOT draw any clothing, jacket, or sleeve! Draw ONLY the bare slender anime girl's hand, wrist (extending slightly down-right cleanly so it tucks into a Live2D sleeve), and the vertical prop.
- Keep generous white margin all around so no part of the prop or fingers touches the image border.
- Delicate, feminine, anatomically accurate anime girl's fingers with subtle knuckle creases and soft cel-shaded nails.
```

### B. Character's Left Hand Holding Cup / Prop (Viewer-RIGHT, Forearm from Bottom-Left)
```text
Generate a high-resolution anime illustration of a cute anime girl's left hand holding <CUP_OR_PROP_DESCRIPTION>, strictly matching BOTH:
1. The exact hand pose, finger placement, thumb curve, wrist angle, and proportion of the real-life reference photo <USER_CUP_HAND_PHOTO_PATH> (forearm/wrist entering from BOTTOM-LEFT, thumb curving gently around the upper-left wall, four slender fingers curling cleanly around the front-right wall in a natural stepped curve from index highest to pinky lowest, leaving the center and lower half clearly visible, and the bottom extending cleanly downward to the right of the wrist).
2. The exact anime cel-shaded art style, skin color, soft shading, and clean warm dark lineart of the character in <CHARACTER_REFERENCE_PATH>.

CRITICAL RULES:
- Pure solid flat #FFFFFF white background, NO shadows, NO logos, NO room background.
- DO NOT draw any clothing or sleeve! Draw ONLY the bare slender anime girl's hand, wrist (extending slightly down-left), and the vertical cup/prop with crisp anime lineart cleanly separating fingers/thumb from the cup wall.
- Keep generous white margin all around (especially above any straw or dome lid!).
```

---

## 6. AI Back-Hair Occlusion Inpainting (Zero "Slime" Blur Behind Neck/Body)

> **Why**: When a character with long hair turns their head (`ParamAngleX/Z`), the center back-hair occluded by the neck and torso becomes visible. Simple CV/Telea fill turns the occluded area into flat "slime" without hair strands. Use this prompt whenever `See-through`'s extracted `back hair` has a smeared/empty middle gap, then pass the matted RGBA to `step3_build_layout.py --back-hair-inpaint <back_hair_inpaint_rgba.png>`.

```text
Using <RAW_BACK_HAIR_LAYER_ON_WHITE_BG_PATH> and <CHARACTER_REFERENCE_PATH> as reference, paint ONLY the complete uninterrupted back-hair layer of the character as a standalone anime asset on pure solid flat white (#FFFFFF):
1. Keep the outer silhouette, left/right strand tips, hair color gradient, highlights, and canvas framing 100% pixel-aligned with <RAW_BACK_HAIR_LAYER_ON_WHITE_BG_PATH>.
2. Fill in the occluded middle area behind the head, neck, and shoulders with continuous, crisp anime cel-shaded vertical hair strands, subtle inner shadow depth (darker behind the neck), and clean tapered hair tips — NO flat blurred smudges, NO body/neck/clothes/face drawn!
3. Match the exact anime lineart weight and palette of <CHARACTER_REFERENCE_PATH>.
4. Pure flat uniform solid white (#FFFFFF) background, zero shadows, zero text.
```
