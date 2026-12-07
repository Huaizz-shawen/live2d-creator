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

### Tier 1 — Fast Commercial Baseline (`v1.4`, One-Command)
- Pure-white (`#FFFFFF`) background matting with interior hole protection (`step1_remove_bg.py`)
- Remote GPU 21-layer semantic PSD decomposition via **See-through** (`step2_seethrough_remote.sh`)
- Articulated 3-segment waving arm with outlined zero-break elbows, half-angle elbow fold patch, fast peak-velocity palm swap, and proportional **"丁香小舌"** petite tongue (`step3_build_layout.py` + `step4_rig_and_export.py`)
- Single-command orchestrator (`run_pipeline.py`) that auto-starts and cleanly tears down the headless `psd2live` MCP server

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
│       ├── run_pipeline.py                             # Tier 1 one-command layout + MCP rig + export orchestrator
│       ├── step1_remove_bg.py                          # White-bg matting + checkerboard QA
│       ├── step2_seethrough_remote.sh                  # Remote GPU See-through 21-layer PSD wrapper
│       ├── step3_build_layout.py                       # Commercial arm/elbow/mouth/tongue layout builder
│       ├── step4_rig_and_export.py                     # Headless psd2live MCP rigging & multi-format exporter
│       ├── hand_generator.py                           # Tapered anime open-palm generator
│       ├── v3_hand_prop_4layer_splitter.py             # Tier 2 4-layer hand/prop splitter, collar splitter & neck shadow toolkit
│       └── v3_ultimate_reference_rig.py                # Tier 2 full 157-param / 56-physics v3.0 Ultimate reference rig
├── docs/assets/                                        # Lightweight showcase preview images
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

### 2. Run Tier 1 Baseline Pipeline
```bash
# Stage 1: Mat front open-mouth portrait
python3 .agents/skills/live2d-creator/scripts/step1_remove_bg.py \
  projects/<slug>/01_portrait/portrait_open_mouth.jpg \
  projects/<slug>/01_portrait/portrait_open_mouth_rgba.png \
  --preview projects/<slug>/01_portrait/matting_qa.png

# Stage 2: Remote GPU 21-layer PSD decomposition
bash .agents/skills/live2d-creator/scripts/step2_seethrough_remote.sh \
  projects/<slug>/01_portrait/portrait_open_mouth_rgba.png \
  projects/<slug>/02_layers 1280

# Stage 3 & 4: Layout + Headless psd2live MCP Rigging + Multi-Format Export
python3 .agents/skills/live2d-creator/scripts/run_pipeline.py \
  --psd projects/<slug>/02_layers/portrait_open_mouth_rgba.psd \
  --ref projects/<slug>/01_portrait/portrait_open_mouth_rgba.png \
  --name <slug> \
  --project-dir projects/<slug>
```

For Tier 2 (`v3.0 Ultimate`: alternate outfits with 2-layer collar split, silky twin-tails, 4-layer handheld props, pure-rotation shoulder lock, and multi-joint cervical neck), follow [SKILL.md](./.agents/skills/live2d-creator/SKILL.md) and [hands_props_layering_and_neck_guide.md](./.agents/skills/live2d-creator/references/hands_props_layering_and_neck_guide.md).

---

## Credits
- Automated Live2D rigging engine: [`tsunehimatoi/psd2live`](https://github.com/tsunehimatoi/psd2live)
- 21-layer anime character decomposition: **See-through** (SIGGRAPH 2026)
