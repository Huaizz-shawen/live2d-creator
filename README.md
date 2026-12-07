# Live2D Creator Workflow (`v3.1 Ultimate`)

> 🎮 **Live Interactive WebGL Stage (Try in Browser with Webcam Face Tracking!)**:  
> **[https://huaizz-shawen.github.io/live2d-creator/](https://huaizz-shawen.github.io/live2d-creator/)**  
> Direct links: [dudu (v3.1 Tier 1)](https://huaizz-shawen.github.io/live2d-creator/?char=dudu) · [LiBai (v3.1 Tier 2)](https://huaizz-shawen.github.io/live2d-creator/?char=libai) · [Utakata Tsukino (v3.0 Ultimate)](https://huaizz-shawen.github.io/live2d-creator/?char=tsukino)

End-to-end **2D Anime Illustration → Commercial Live2D VTuber Model** agentic workflow and reusable Antigravity Skill — capable of producing flagship showcase-grade models (**157 live parameters / 56 physics groups**, VTube Studio Standard + VBridger ARKit, CMO3/CAN3, interactive WebGL + MediaPipe webcam face tracking, MP4 & ProRes 4444 transparent MOV).

### What's New in `v3.1`
- **BiRefNet-HR Neural Matting + Native RGBA Pass-Through** (`step1_birefnet_remote.sh` / `step1_remove_bg.py --remote-birefnet`)
- **Dual-Scale `See-through` Decomposition (Full Body + 2× Face-Anchored Head Pass + Frequency-Preserving Anime SR)** (`step2_seethrough_remote.sh`)
- **Universal Layout Hygiene**: Automatic Marigold facial Z-order correction, 2-layer back-collar split + dark-rim cleanup, high-low back-skirt split behind legs, and zero-visibility hallucinated layer pruning (`step3_build_layout.py`)
- **12-Gate Automated Layer Integrity Verifier + 10/10 Mutation Self-Test + SHA-256 QA Receipt** (`step3_5_verify_layers.py`)
- **Zero-Install MediaPipe Browser Stage + Zero-Dependency Node CDP 4-Law Physics & 6-Pose QA** (`enhance_web_stage.py`, `step4_5_cdp_qa.mjs`)

---

## Showcase (`v3.0 Ultimate` Sample Output)

### Feature Matrix: Dual Outfits, Silky Twin-Tails, Cat Ears, Glasses, 5 Eye Modes, 4-Layer Handheld Props & Dual 3-Segment Arms
![v3.0 Ultimate Feature Combos](./docs/assets/qa_01_phase_c_combos.png)

### 20-Frame Full-Body Motion Contact Sheet (Direct from Exported MP4)
![v3.0 Ultimate 20-Frame Showcase](./docs/assets/contact_showcase_v3.png)

> **Video Previews**: Download or stream the exported `1024×1024` full-body showcase MP4 (`6.8 MB`), `768×768` closeup showcase MP4 (`7.3 MB`), and multi-joint cervical neck fluidity closeup MP4 (`2.5 MB`) from the [**v3.0.0 GitHub Release**](https://github.com/Huaizz-shawen/live2d-creator/releases/tag/v3.0.0).

---

## Key Capabilities

### Tier 1 — Production Commercial Baseline (`v3.1`, One-Command)
- **Tri-mode Portrait Matting**: Native transparent RGBA auto-passthrough, remote GPU `BiRefNet_HR-matting` (`step1_birefnet_remote.sh`, 2048px ~2s), or local zero-GPU white-bg flood fill (`step1_remove_bg.py`)
- **Dual-Scale Remote GPU Decomposition**: Full-body `See-through` + automatic `2×` face-anchored head pass + optional frequency-preserving `RealESRGAN_x4plus_anime_6B` line injection (`step2_seethrough_remote.sh`)
- **Universal Layout Hygiene**: Automatic Marigold facial Z-order correction, zero-visibility hallucinated layer pruning, 2-layer back-collar split + dark-rim cleanup, high-low back-skirt split behind thighs, exterior mouth skin-halo stripping (zero glowing lip donut under `gloom`/`shy`/`angry` tints), and 1:1 perpendicular wrist-width locked open waving palm (`step3_build_layout.py` + `hand_generator.py`)
- **12-Gate Automated Layer QA + 10/10 Mutation Self-Test**: Fail-closed integrity suite with 1:1 reference-vs-layout heatmap and SHA-256 `qa_receipt.json` (`step3_5_verify_layers.py`)
- **Live-Measured 1:1 Bilateral Shoulder-Locked Arms & Rigging**: Pure canvas-pixel `DeformShoulderBodyXY → BodyZ → ArmUpper` tracking across `BodyAngleX/Y/Z` & `Breath`, `WinkSmile` default (`--with-tongue` opt-in), BanG-Dream-benchmarked motions, and one-command headless MCP lifecycle (`run_pipeline.py` + `step4_rig_and_export.py`)
- **Zero-Install MediaPipe Browser Stage & Node CDP QA**: Upgrades any `*_web/` export with in-browser webcam 52-Blendshape face tracking, wind-drag physics, and skeleton debug overlay (`enhance_web_stage.py`), verified by zero-dependency Node CDP 4-law physics & 6-pose capture (`step4_5_cdp_qa.mjs`)

### Tier 2 — Flagship `v3.0 Ultimate` Engineering Highlights
- **Silky Multi-Strand Hair (13 strands) & Alternate Twin-Tails**: Staggered delays, lift, and explicit low `parallel=0.03–0.15` (avoiding `psd2live`'s default `0.70` rigid-stick trap).
- **Top-Tier Eye Jelly & Micro-Expressions**: 2D independent eye-highlight jelly physics, 5 toggleable eye FX modes (Normal / Starry / Heart / Dark / Spiral), modifier-safe real cheek puff, and built-in ambient particles (Hearts / Stars / Anger Vein).
- **Non-Linear 4-Layer Handheld Occlusion Stack**: Solves the `cuff > wrist`, `hand > prop`, `prop > cuff` occlusion cycle by splitting real-photo-guided hands into:
  ```text
  hand_grip_back (416/446) < forearm_sleeve_cuff (420-423/450-453) < prop (426/456) < hand_grip_front (430/460)
  ```
  with exact circumscribed max-corner pivot rotation (`place_part_unclipped`) so extended fingertips, cup domes, and straws are never clipped.
- **2-Layer Shirt Collar vs. Neck Split**: Separates shaded inner back-collar + warm collarbone fill (`draw_order=45`) behind `l05_neck (70)` and crisp front collar flaps (`125`) in front.
- **Bulletproof Shoulder Lock (0.00px Drift / 0.00px Forearm Drop)**: Pure canvas-pixel `RotationDeformer` chain (`DeformShoulderBodyXY → BodyZ → ArmUpper → Fore → Wrist`) driven by 1:1 measured shoulder pixel shifts — never nesting `RotationDeformer`s inside `[0..1]` `WarpDeformer`s.
- **Multi-Joint Cervical Neck Spine**: Bottom-pinned 2-segment curved neck flex (`swing_put`, `parallel=0.14`) + `DeformFaceContour`-parented 9-axis chin-cast `Multiply` neck shadow + head-leads-body `0.14s` S-curve lag.

---

## Repository Layout

```text
.
├── .agents/skills/live2d-creator/
│   ├── SKILL.md                                        # Master Tier 1 & Tier 2 agentic skill workflow
│   ├── references/
│   │   ├── hands_props_layering_and_neck_guide.md      # 4-layer occlusion, collar split, shoulder lock, neck spine & MP4 QA
│   │   ├── psd2live_mcp_gotchas.md                     # 11 verified headless psd2live MCP engineering rules
│   │   ├── prompts.md                                  # Portrait, alt outfit/hair & real-photo hand prompt templates
│   │   └── commercial_benchmarks.md                    # BanG Dream! & v3.0 40k-RMB showcase rigging/timing benchmarks
│   └── scripts/
│       ├── pipeline_config.py                          # Portable env / .env configuration
│       ├── run_pipeline.py                             # Tier 1 v3.1 one-command layout + 12-gate QA + MCP rig + export
│       ├── step1_remove_bg.py                          # Native RGBA / BiRefNet-HR matte / local white-bg matting
│       ├── step1_birefnet_remote.sh                    # Remote GPU BiRefNet_HR-matting (2048px, ~2s)
│       ├── step2_seethrough_remote.sh                  # Remote GPU dual-scale See-through (Full + 2x Face Pass + SR)
│       ├── step3_build_layout.py                       # Commercial layout builder (Z-order, collar/skirt split, mouth halo strip, 1:1 wrist)
│       ├── step3_5_verify_layers.py                    # 12-gate layer integrity verifier + 10/10 mutation self-test + SHA-256 receipt
│       ├── step4_rig_and_export.py                     # Headless psd2live MCP rigging (1:1 live shoulder lock) & multi-format exporter
│       ├── enhance_web_stage.py                        # MediaPipe webcam face-tracking, wind drag & skeleton debug web stage
│       ├── step4_5_cdp_qa.mjs                          # Zero-dependency Node CDP FPS, 4-law physics & 6-pose live WebGL QA
│       ├── hand_generator.py                           # 1:1 wrist-width-locked tapered anime open-palm generator
│       ├── v3_hand_prop_4layer_splitter.py             # Tier 2 4-layer hand/prop splitter, collar splitter & neck shadow toolkit
│       └── v3_ultimate_reference_rig.py                # Tier 2 full 157-param / 56-physics v3.0 Ultimate reference rig
├── docs/                                               # GitHub Pages interactive multi-character Live2D showcase stage & assets
├── .env.example                                        # Environment config template
├── requirements.txt                                    # Python dependencies
└── .gitignore
```

---

## Quick Start

### 1. Prerequisites & Upstream Dependencies
1. **Python 3.10+** & **FFmpeg**:
   ```bash
   pip install -r requirements.txt
   ```
2. **JDK 21** (required by `psd2live` headless MCP):
   - macOS Homebrew: `brew install openjdk@21`
3. **Clone upstream [`psd2live`](https://github.com/tsunehimatoi/psd2live)** into the repo root:
   ```bash
   git clone https://github.com/tsunehimatoi/psd2live.git psd2live
   ```
4. **Remote GPU `See-through` worker**: Set up `See-through` (SIGGRAPH 2026) on a CUDA GPU host reachable via SSH, then copy `.env.example` → `.env` and fill in `LIVE2D_GPU_HOST`:
   ```bash
   cp .env.example .env
   ```

### 2. Run Tier 1 (`v3.1`) Production Pipeline
```bash
# Stage 1: Mat front open-mouth portrait (auto-preserves native RGBA; add --remote-birefnet for complex white-bg art)
python3 .agents/skills/live2d-creator/scripts/step1_remove_bg.py \
  projects/<slug>/01_portrait/portrait_open_mouth.png \
  projects/<slug>/01_portrait/portrait_open_mouth_rgba.png \
  --preview projects/<slug>/01_portrait/matting_qa.png

# Stage 2: Remote GPU Dual-Scale See-through (Full Body 1280 + 2x Face Pass)
bash .agents/skills/live2d-creator/scripts/step2_seethrough_remote.sh \
  projects/<slug>/01_portrait/portrait_open_mouth_rgba.png \
  projects/<slug>/02_layers 1280 dual

# Stage 3, 3.5 & 4: Layout + Strict 12-Gate QA + Live 1:1 Shoulder-Locked MCP Rigging + Multi-Format Export
python3 .agents/skills/live2d-creator/scripts/run_pipeline.py \
  --psd projects/<slug>/02_layers/portrait_open_mouth_rgba.psd \
  --ref projects/<slug>/01_portrait/portrait_open_mouth_rgba.png \
  --name <slug> \
  --project-dir projects/<slug> \
  --strict-verify

# Stage 4.5: Upgrade Web Stage with MediaPipe Webcam Tracking + Run Zero-Dep Node CDP 4-Law Physics & 6-Pose QA
python3 .agents/skills/live2d-creator/scripts/enhance_web_stage.py \
  projects/<slug>/04_model/exports/<slug>_web --title "<Display Name>"
node .agents/skills/live2d-creator/scripts/step4_5_cdp_qa.mjs \
  --web-dir projects/<slug>/04_model/exports/<slug>_web \
  --out-dir projects/<slug>/04_model/qa_renders/cdp_qa --strict
```

For Tier 2 (`v3.0 Ultimate`: alternate outfits with 2-layer collar split, silky twin-tails, 4-layer handheld props, pure-rotation shoulder lock, and multi-joint cervical neck), follow [SKILL.md](./.agents/skills/live2d-creator/SKILL.md) and [hands_props_layering_and_neck_guide.md](./.agents/skills/live2d-creator/references/hands_props_layering_and_neck_guide.md).

---

## Credits
- Automated Live2D rigging engine: [`tsunehimatoi/psd2live`](https://github.com/tsunehimatoi/psd2live)
- 21-layer anime character decomposition: [`shitagaki-lab/see-through`](https://github.com/shitagaki-lab/see-through) (SIGGRAPH 2026)
- High-resolution alpha matting & anime SR: [`ZhengPeng7/BiRefNet`](https://github.com/ZhengPeng7/BiRefNet) (`BiRefNet_HR-matting`), [`xinntao/Real-ESRGAN`](https://github.com/xinntao/Real-ESRGAN)
- In-browser webcam face tracking: [`google-ai-edge/mediapipe`](https://github.com/google-ai-edge/mediapipe)
- Dual-scale 2× face pass, fail-closed QA gates + mutation testing & zero-dep Node CDP QA patterns inspired by [`pengx17/live2d-forge`](https://github.com/pengx17/live2d-forge)
