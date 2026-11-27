# Commercial Live2D Benchmarks (BanG Dream! 2023 + v3.0 Ultimate 40k-RMB Showcase)

Key rigging, art, and motion benchmarks extracted from BanG Dream! `Demo_model/` (`lisa_casual-2023.moc`,
`texture_01.png`, `lisa_casual-2023.physics.json`, `sys-urafes-YK-001~008.mtn`) and our flagship
40k-RMB-benchmarked **v3.0 Ultimate** production rig (`utakata_tsukino_v3_0`, 157 live parameters / 56 physics groups).

## 1. Articulated Arm, Elbow & Hand-Swap Architecture
- **3-Segment Nested Chain**: `Shoulder (ParamArmRA/LA) -> Elbow (ParamArmRB/LB) -> Wrist (ParamWristR/L)` + swappable hand sprites (`ParamHandRMode`: Rest / Wave Palm / Peace Sign / Mic Grip; `ParamHandLMode`: Rest / Open Palm / Boba Grip).
- **Zero-Break Elbow on White Backgrounds**:
  - Measure true sleeve centerline & exact half-width `R_up` at elbow (`~37.5%` down arm height).
  - Upper sleeve gets a 100% opaque circular dome (`R_up`) with **matching dark outer anime outline stroke** around the bottom arc.
  - Forearm top cap stays slightly inside (`R_fo = R_up - 3.5`) so it never washes pale white over the upper outline.
  - **Half-Angle Elbow Fold Patch** (`DeformArmRElbowPatch` rotating at `0.5 * ParamArmRB`, opacity `0 → 1` across `25° → 85°`) adds delicate inner-crook anime fabric fold creases while leaving rest pose 100% pixel-identical to source art.
- **Graceful Tapered Waving Palm**: Fingers taper softly toward fingertips with gentle organic outward fanning, arched thumb, whisper-thin ~1.1px warm-mauve lineart, sakura fingertip blush, and only two minimal curved palm shading strokes.

## 2. Commercial Animation Timing & Physics Rules (30fps)
| Feature | Commercial Benchmark (`BanG Dream!`) | Implementation |
| :--- | :--- | :--- |
| **Asymmetric Blink** | 3–4f fast close (`0.11s`) → 5–7f clear closed beat (`0.17s`) → 6–7f ease-out open (`0.22s`) + joyful `1.12–1.40` sparkle overshoot | `bangdream_blink_segment(t_start, hold=0.17, overshoot=1.14)` |
| **Peak-Velocity Hand Swap** | 4–5f (`0.13s`) crisp swap right at maximum forearm velocity (zero double-hand ghosting!) | `ParamHandRMode`: crisp `0.13s` swap at mid-lift peak speed |
| **Anticipation & Buoyancy** | Subtle downward dip before lifting arm, buoyant upward body lift during wave | `ParamBodyAngleY`: `0 → -2.8 → +3.6` + `-2°` shoulder anticipation tuck |
| **Head-Leads-Body S-Curve** | Head (`AngleX/Y/Z`) leads Body (`BodyAngleX/Y/Z`) by `0.12–0.15s`; Wrist lags Forearm by `~0.16s` | Built into `Wave`, `Blink`, `Tongue`, `ShowcaseV3_PhaseC`, and `NeckFluidityV3` |
| **Bishoujo 「丁香小舌」** | Width `~1/3` mouth, peeks only `~4.5–5.5px` past lower lip, slightly off-center + tilted `-7°`, soft half-open smiling mouth (`0.44`) | Proportional `make_dingxiang_tongue_full()` + VTS deadzone `[0.12, 1.0] → [0.0, 0.95]` |
| **Natural Speech Opening** | Avoid gaping mouth during normal speech | `Talk` `ParamMouthOpenY * 0.64` (cap `0.50`) + VTS `MouthOpen [0, 0.92] → [0, 0.80]`, `smooth=10` |

## 3. v3.0 Ultimate (40k-RMB Showcase) Engineering Benchmarks
Verified on `projects/utakata_tsukino/10_model_v3_0/`:

| Subsystem | v3.0 Ultimate Benchmark | Key Rigging / Physics Values |
| :--- | :--- | :--- |
| **Model Scale & Density** | `157` live parameters, `56` physics groups, `14` VTS hotkey `.exp3.json` expressions | Zero `cmo3` roundtrip; single-pass headless MCP build |
| **Silky Multi-Strand Hair** | 13 staggered strands (bangs + side locks + multi-layer back hair) + 3-segment silky Twin-Tails | `parallel=0.03–0.15` (never default `0.70`!), staggered `delay=0.72..1.44`, `lift=0.08..0.10`, `output_scale=1.9..2.35` |
| **Top-Tier Eye Jelly & FX** | 2D independent eye-highlight jelly + 5 toggleable eye modes (Normal / Starry / Heart / Dark / Spiral) | Dual-axis `swing_put` on highlights (`mobility=0.92`, `delay=0.45`) + non-destructive opacity toggles |
| **Real-Photo 4-Layer Props** | Non-linear occlusion `hand_grip_back < forearm_cuff < prop < hand_grip_front` | Strict `layer_draw_order` separation (`416/420–423/426/430` & `446/450–453/456/460`); unclipped `R = ceil(2*max_r) + 48` |
| **2-Layer Collar / Neck Split** | Bare neck emerges naturally from collared alternate outfit with zero gray neck-cover artifact | `outfit_b_collar_back (45)` + warm collarbone skin fill < `l05_neck (70)` < `fx_neck_shadow (72)` < `outfit_b_topwear (125)` |
| **Bulletproof Shoulder Lock** | `0.00px` shoulder drift across all `BodyAngleX/Y/Z` & `Breath`, `0.00px` forearm drop | Pure canvas-pixel `DeformShoulderR/LBodyXY -> BodyZ -> ArmUpper -> Fore -> Wrist` with 1:1 measured `(dx, dy)` |
| **Multi-Joint Cervical Neck** | Supple S-curve neck flex + gliding 9-axis chin shadow (zero bobblehead stiffness) | Bottom-pinned 2-seg `swing_put(parallel=0.14, delay=0.60)` on `l05_neck` + `DeformFaceContour`-parented `fx_neck_shadow` (`Multiply`, `masked_by=[ArtMeshNeck]`) |
| **Flagship Showcase Exports** | `ShowcaseV3_PhaseC` (18s full 1024px + closeup 768px + ProRes 4444 alpha MOV) + `NeckFluidityV3` (8s) | Direct-from-MP4 full-body + zoomed-crop QA mandatory before delivery |
