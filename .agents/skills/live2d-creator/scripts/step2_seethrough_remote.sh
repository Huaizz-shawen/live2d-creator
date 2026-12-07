#!/usr/bin/env bash
# Step 2: Upload RGBA portrait to remote GPU Linux workstation, run See-through
# (SIGGRAPH 2026) 21-layer semantic decomposition with --tblr_split, and pull PSD(s) back.
#
# Supports Dual-Scale Face Pass (`dual` / `dual_sr`):
#   1. Pass 1 (Full Body): runs See-through on the full portrait at [resolution].
#   2. Pass 2 (2x Face-Anchored Head Pass, when mode=dual or dual_sr):
#      - Locates the character face from Pass 1's `face` layer largest connected component
#      - Crops a 2.55x face-centered square directly from the high-res source portrait
#      - (When mode=dual_sr) Applies RealESRGAN_x4plus_anime_6B with frequency-preserving
#        high-frequency line injection (keeps painted tone & brushwork from original while
#        sharpening eyelashes, iris rims, and mouth lineart)
#      - Runs See-through on the head crop to emit `<stem>_head.psd` + `head_crop_meta.json`
#
# Usage:
#   export LIVE2D_GPU_HOST="user@your-gpu-host"   # or configure in <repo>/.env
#   step2_seethrough_remote.sh <local_rgba_png> <local_out_dir> [resolution=1280] [mode=dual|dual_sr|single]
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <local_rgba_png> <local_out_dir> [resolution=1280] [mode=dual|dual_sr|single]" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_ROOT="${LIVE2D_WORKSPACE_ROOT:-$(cd "${SCRIPT_DIR}/../../../.." && pwd)}"
if [ -f "${WORKSPACE_ROOT}/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "${WORKSPACE_ROOT}/.env"
  set +a
fi

LOCAL_IMG="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
LOCAL_OUT="$2"
RESOLUTION="${3:-1280}"
MODE="${4:-dual}"

GPU_HOST="${LIVE2D_GPU_HOST:?Please set LIVE2D_GPU_HOST (in environment or ${WORKSPACE_ROOT}/.env)}"
REMOTE_ROOT="${LIVE2D_GPU_REMOTE_DIR:-~/Workspace/live2d-creator}"
CONDA_ENV="${LIVE2D_GPU_CONDA_ENV:-see_through}"

STEM="$(basename "${LOCAL_IMG%.*}")"
BASENAME="$(basename "${LOCAL_IMG}")"
REMOTE_IN="${REMOTE_ROOT}/jobs/${STEM}/input"
REMOTE_OUT="${REMOTE_ROOT}/jobs/${STEM}/output"
REMOTE_HEAD_IN="${REMOTE_ROOT}/jobs/${STEM}/head_input"
REMOTE_HEAD_OUT="${REMOTE_ROOT}/jobs/${STEM}/head_output"

mkdir -p "${LOCAL_OUT}"

echo "[1/4] Uploading ${LOCAL_IMG} -> ${GPU_HOST}:${REMOTE_IN}/ ..."
ssh "${GPU_HOST}" "mkdir -p ${REMOTE_IN} ${REMOTE_OUT} ${REMOTE_HEAD_IN} ${REMOTE_HEAD_OUT}"
scp "${LOCAL_IMG}" "${GPU_HOST}:${REMOTE_IN}/${BASENAME}"

if [ "${SKIP_PASS1:-0}" = "1" ]; then
  echo "[2/4] SKIP_PASS1=1 set; reusing existing Pass 1 PSD on ${GPU_HOST}."
else
  echo "[2/4] Running Pass 1 Full-Body See-through on ${GPU_HOST} (resolution=${RESOLUTION}, mode=${MODE}) ..."
  ssh "${GPU_HOST}" "bash -lc '
    set -euo pipefail
    source \$(conda info --base)/etc/profile.d/conda.sh
    conda activate ${CONDA_ENV}
    cd ${REMOTE_ROOT}/see-through
    PYTHONPATH=common python inference/scripts/inference_psd.py \
      --srcp ${REMOTE_IN}/${BASENAME} \
      --save_dir ${REMOTE_OUT} \
      --repo_id_layerdiff ${REMOTE_ROOT}/models/seethroughv0.0.2_layerdiff3d \
      --repo_id_depth ${REMOTE_ROOT}/models/seethroughv0.0.1_marigold \
      --resolution ${RESOLUTION} \
      --save_to_psd \
      --tblr_split
  '"
fi

if [ "${MODE}" = "dual" ] || [ "${MODE}" = "dual_sr" ]; then
  echo "[3/4] Running Pass 2 (2x Face-Anchored Head Pass, mode=${MODE}) on ${GPU_HOST} ..."
  ssh "${GPU_HOST}" "bash -lc '
    set -euo pipefail
    source \$(conda info --base)/etc/profile.d/conda.sh
    conda activate ${CONDA_ENV}
    python3 - \"${REMOTE_IN}/${BASENAME}\" \"${REMOTE_OUT}\" \"${REMOTE_HEAD_IN}/${STEM}_head.png\" \"${REMOTE_OUT}/head_crop_meta.json\" \"${MODE}\" \"${REMOTE_ROOT}/models\" <<\"PY\"
import json, sys, urllib.request
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
from psd_tools import PSDImage

src_path = Path(sys.argv[1]).expanduser()
out_dir = Path(sys.argv[2]).expanduser()
head_img_path = Path(sys.argv[3]).expanduser()
meta_path = Path(sys.argv[4]).expanduser()
mode = sys.argv[5]
models_dir = Path(sys.argv[6]).expanduser()

psds = sorted(out_dir.glob(\"*.psd\"))
if not psds:
    raise FileNotFoundError(f\"No Pass 1 PSD found in {out_dir}\")
psd = PSDImage.open(psds[0])
pw, ph = psd.width, psd.height

# Locate face layer in Pass 1 PSD
face_layer = None
def walk(node):
    for l in node:
        if l.is_group():
            yield from walk(l)
        else:
            yield l
for l in walk(psd):
    if l.name.strip().lower() == \"face\":
        face_layer = l
        break
if face_layer is None:
    raise RuntimeError(\"Face layer not found in Pass 1 PSD; cannot build 2x head crop\")

full_face = np.zeros((ph, pw), dtype=np.uint8)
fpil = face_layer.topil().convert(\"RGBA\")
fl, ft, _, _ = face_layer.bbox
x0, y0 = max(0, fl), max(0, ft)
x1, y1 = min(pw, fl + fpil.width), min(ph, ft + fpil.height)
full_face[y0:y1, x0:x1] = np.array(fpil)[y0 - ft : y1 - ft, x0 - fl : x1 - fl, 3]

mask = full_face > 30
pad_m = max(12, int(min(pw, ph) * 0.02))
mask[:pad_m, :] = False; mask[-pad_m:, :] = False; mask[:, :pad_m] = False; mask[:, -pad_m:] = False
n_cc, lbl, st, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
if n_cc > 1:
    best = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    mask = (lbl == best)
fys, fxs = np.where(mask)
if len(fys) == 0:
    raise RuntimeError(\"Empty face mask after filtering\")

fcx, fcy = 0.5 * (fxs.min() + fxs.max()), 0.5 * (fys.min() + fys.max())
fw, fh = max(1, int(fxs.max() - fxs.min())), max(1, int(fys.max() - fys.min()))
span = int(round(max(fw, fh) * 2.55))
span = max(int(min(pw, ph) * 0.34), min(int(min(pw, ph) * 0.58), span))
bx0 = max(0, min(pw - span, int(round(fcx - span * 0.50))))
by0 = max(0, min(ph - span, int(round(fcy - span * 0.52))))
bx1, by1 = bx0 + span, by0 + span

# Build PSD-aligned RGBA source so crop box maps 1:1 to PSD coordinates
src_im = Image.open(src_path).convert(\"RGBA\")
scale_s = min(pw / src_im.width, ph / src_im.height)
nw, nh = int(round(src_im.width * scale_s)), int(round(src_im.height * scale_s))
ox, oy = (pw - nw) // 2, (ph - nh) // 2
# Crop directly from original high-res source using inverse transform to preserve max detail!
sx0 = max(0, int(round((bx0 - ox) / scale_s)))
sy0 = max(0, int(round((by0 - oy) / scale_s)))
sx1 = min(src_im.width, int(round((bx1 - ox) / scale_s)))
sy1 = min(src_im.height, int(round((by1 - oy) / scale_s)))

# Place exact crop onto white-free transparent square matching [bx0:bx1, by0:by1] in PSD space
aligned_full = Image.new(\"RGBA\", (pw, ph), (0, 0, 0, 0))
aligned_full.paste(src_im.resize((nw, nh), Image.Resampling.LANCZOS), (ox, oy))
crop_rgba = aligned_full.crop((bx0, by0, bx1, by1))

# If original source is higher res than PSD canvas, resample crop directly from original source
if scale_s < 0.98 and (sx1 - sx0) > span:
    src_crop = src_im.crop((sx0, sy0, sx1, sy1))
    crop_rgba = src_crop.resize((max(span, src_crop.width), max(span, src_crop.height)), Image.Resampling.LANCZOS)

sr_applied = False
if mode == \"dual_sr\":
    try:
        import torch
        from spandrel import ModelLoader
        models_dir.mkdir(parents=True, exist_ok=True)
        wpath = models_dir / \"RealESRGAN_x4plus_anime_6B.pth\"
        if not wpath.exists():
            print(\"[dual_sr] Downloading RealESRGAN_x4plus_anime_6B.pth ...\")
            urllib.request.urlretrieve(
                \"https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth\",
                wpath,
            )
        rgb_np = np.array(
            Image.alpha_composite(Image.new(\"RGBA\", crop_rgba.size, (255, 255, 255, 255)), crop_rgba).convert(\"RGB\")
        )
        srm = ModelLoader().load_from_file(str(wpath)).cuda().eval()
        with torch.no_grad():
            y = srm(torch.from_numpy(rgb_np).float().div(255.0).permute(2, 0, 1)[None].cuda())
        sr = y[0].permute(1, 2, 0).clamp(0, 1).cpu().numpy().astype(np.float32) * 255.0
        # Frequency-preserving fusion: keep original low-freq tone & brushwork, inject SR high-freq lines only
        up = np.asarray(
            Image.fromarray(rgb_np).resize((sr.shape[1], sr.shape[0]), Image.Resampling.LANCZOS),
            dtype=np.float32,
        )
        fused = sr - cv2.GaussianBlur(sr, (0, 0), 6.0) + cv2.GaussianBlur(up, (0, 0), 6.0)
        sr_hi = sr - cv2.GaussianBlur(sr, (0, 0), 2.5)
        line_w = np.clip(np.abs(sr_hi).mean(axis=2, keepdims=True) / 18.0, 0.0, 1.0)
        fused = fused + (up - cv2.GaussianBlur(up, (0, 0), 2.5)) * (1.0 - line_w)
        alpha_up = np.array(
            crop_rgba.split()[3].resize((sr.shape[1], sr.shape[0]), Image.Resampling.LANCZOS),
            dtype=np.uint8,
        )
        crop_rgba = Image.fromarray(
            np.dstack([np.clip(fused, 0, 255).round().astype(np.uint8), alpha_up]),
            mode=\"RGBA\",
        )
        del srm
        torch.cuda.empty_cache()
        sr_applied = True
        print(f\"[dual_sr] Applied frequency-preserving anime SR -> {crop_rgba.size}\")
    except Exception as exc:
        print(f\"[dual_sr] Warning: SR unavailable ({exc}); continuing with clean 2x crop\")

head_res = min(int(max(pw, ph)), 1024)
crop_rgba.resize((head_res, head_res), Image.Resampling.LANCZOS).save(head_img_path)
sc_val = round(head_res / float(span), 4)
meta = {
    \"box\": [bx0, by0, bx1, by1],
    \"psd_size\": [pw, ph],
    \"head_input_size\": [head_res, head_res],
    \"scale\": sc_val,
    \"sr_applied\": sr_applied,
}
meta_path.write_text(json.dumps(meta, indent=2) + \"\\n\", encoding=\"utf-8\")
print(f\"[head_crop] box=({bx0},{by0},{bx1},{by1}) scale={sc_val}x sr={sr_applied}\")
PY

    cd ${REMOTE_ROOT}/see-through
    PYTHONPATH=common python inference/scripts/inference_psd.py \
      --srcp ${REMOTE_HEAD_IN}/${STEM}_head.png \
      --save_dir ${REMOTE_HEAD_OUT} \
      --repo_id_layerdiff ${REMOTE_ROOT}/models/seethroughv0.0.2_layerdiff3d \
      --repo_id_depth ${REMOTE_ROOT}/models/seethroughv0.0.1_marigold \
      --resolution 1024 \
      --save_to_psd \
      --tblr_split
  '"
else
  echo "[3/4] Single-pass mode selected; skipping 2x head pass."
fi

echo "[4/4] Pulling decomposed PSD(s) -> ${LOCAL_OUT}/ ..."
scp "${GPU_HOST}:${REMOTE_OUT}/*.psd" "${LOCAL_OUT}/"
if [ "${MODE}" = "dual" ] || [ "${MODE}" = "dual_sr" ]; then
  scp "${GPU_HOST}:${REMOTE_HEAD_OUT}/*.psd" "${LOCAL_OUT}/" || true
  scp "${GPU_HOST}:${REMOTE_OUT}/head_crop_meta.json" "${LOCAL_OUT}/" || true
fi
ls -lh "${LOCAL_OUT}"/*.psd "${LOCAL_OUT}"/head_crop_meta.json 2>/dev/null || ls -lh "${LOCAL_OUT}"/*.psd
echo "Done! See-through PSD(s) ready in ${LOCAL_OUT}/"
