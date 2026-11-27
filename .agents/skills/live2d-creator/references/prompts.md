# Battle-Tested Image Generation Prompts (v1.4 – v3.0 Ultimate)

Use these templates when preparing the character portrait, alternate outfits, alternate hairstyles, and real-photo-guided handheld prop hands.

---

## 1. Front-Facing Symmetrical Half-Body Portrait (Anchor Image)

> **Goal**: Clean symmetrical front-facing anime half-body standing illustration, arms resting naturally at sides (slightly clear of waist so arms decompose cleanly!), pure solid white background (`#FFFFFF`), closed clean anime lineart, zero perspective tilt.

```text
Create a clean, high-resolution 2D Japanese anime Live2D character sheet illustration of <CHARACTER_NAME>, matching the character design, hair, eyes, and outfit in <REFERENCE_IMAGE_PATH>.

STRICT LIVE2D COMPOSITION REQUIREMENTS:
1. Front-facing symmetrical standing half-body / thigh-up portrait (head to mid-thigh, centered with generous top/left/right margins).
2. Arms hanging naturally straight down along both sides with a small clean gap between arms and waist/skirt (do NOT cross arms, do NOT put hands on hips or chest).
3. Head completely level and facing directly forward (0° yaw, 0° tilt), looking straight at camera.
4. Expression: calm gentle closed-mouth smile (or soft open smile if generating the open-mouth base directly).
5. Art style: crisp anime cel-shaded light-novel / Live2D illustration with clean closed lineart, flat even front lighting (no dramatic side cast shadows, no bloom/lens flare, no particles).
6. Background: pure flat uniform solid white (#FFFFFF), zero gradients, zero shadows, zero text/watermarks.
7. Aspect ratio: 3:4 portrait.
```

> **Human-in-the-loop Gate**: ALWAYS show the generated front portrait to the user for visual approval before moving to open-mouth generation and GPU decomposition.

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
