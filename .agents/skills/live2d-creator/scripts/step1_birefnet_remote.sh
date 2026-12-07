#!/usr/bin/env bash
# Step 1 (Optional GPU Matting): Upload portrait to remote GPU workstation, run
# ZhengPeng7/BiRefNet_HR-matting (MIT, 2048px, ~2s on GPU) to produce a crisp
# 8-bit grayscale alpha matte (preserving flyaway hair, sheer fabric, and enclosed
# pockets), and pull the matte PNG back locally for `step1_remove_bg.py --matte`.
#
# Usage:
#   export LIVE2D_GPU_HOST="user@your-gpu-host"   # or configure in <repo>/.env
#   step1_birefnet_remote.sh <local_portrait_img> <local_matte_png> [size=2048]
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <local_portrait_img> <local_matte_png> [size=2048]" >&2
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
LOCAL_OUT_DIR="$(mkdir -p "$(dirname "$2")" && cd "$(dirname "$2")" && pwd)"
LOCAL_MATTE="${LOCAL_OUT_DIR}/$(basename "$2")"
SIZE="${3:-2048}"

GPU_HOST="${LIVE2D_GPU_HOST:?Please set LIVE2D_GPU_HOST (in environment or ${WORKSPACE_ROOT}/.env)}"
REMOTE_ROOT="${LIVE2D_GPU_REMOTE_DIR:-~/Workspace/live2d-creator}"
CONDA_ENV="${LIVE2D_GPU_CONDA_ENV:-see_through}"

STEM="$(basename "${LOCAL_IMG%.*}")"
REMOTE_DIR="${REMOTE_ROOT}/jobs/${STEM}/birefnet"
REMOTE_IN="${REMOTE_DIR}/$(basename "${LOCAL_IMG}")"
REMOTE_MATTE="${REMOTE_DIR}/${STEM}_matte.png"

echo "[1/3] Uploading ${LOCAL_IMG} -> ${GPU_HOST}:${REMOTE_IN} ..."
ssh "${GPU_HOST}" "mkdir -p ${REMOTE_DIR}"
scp "${LOCAL_IMG}" "${GPU_HOST}:${REMOTE_IN}"

echo "[2/3] Running BiRefNet_HR-matting (${SIZE}px, fp16) on ${GPU_HOST} ..."
ssh "${GPU_HOST}" "bash -lc '
  set -euo pipefail
  source \$(conda info --base)/etc/profile.d/conda.sh
  conda activate ${CONDA_ENV}
  python3 - \"${REMOTE_IN}\" \"${REMOTE_MATTE}\" \"${SIZE}\" <<\"PY\"
import sys
from pathlib import Path
import numpy as np
import torch
from PIL import Image
from torchvision import transforms
from transformers import AutoModelForImageSegmentation

src_path = str(Path(sys.argv[1]).expanduser())
dst_path = str(Path(sys.argv[2]).expanduser())
size = int(sys.argv[3])
REPO = \"ZhengPeng7/BiRefNet_HR-matting\"
REVISION = \"5d6b6f8adcb5b417c871b1d84ceaae9871355b7f\"

dev = \"cuda\" if torch.cuda.is_available() else \"cpu\"
model = AutoModelForImageSegmentation.from_pretrained(
    REPO, revision=REVISION, trust_remote_code=True
).to(dev).eval()
if dev == \"cuda\":
    model = model.half()

tf = transforms.Compose([
    transforms.Resize((size, size)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
])

im = Image.open(src_path)
if im.mode == \"RGBA\":
    rgb = Image.alpha_composite(
        Image.new(\"RGBA\", im.size, (255, 255, 255, 255)), im
    ).convert(\"RGB\")
else:
    rgb = im.convert(\"RGB\")

x = tf(rgb).unsqueeze(0).to(dev)
if dev == \"cuda\":
    x = x.half()

with torch.no_grad():
    pred = model(x)[-1].sigmoid().float().cpu()[0, 0].numpy()

matte = Image.fromarray((pred * 255.0).clip(0, 255).astype(np.uint8)).resize(
    rgb.size, Image.Resampling.LANCZOS
)
matte.save(dst_path)
print(f\"[BiRefNet_HR] saved matte {dst_path} ({rgb.size[0]}x{rgb.size[1]})\")
PY
'"

echo "[3/3] Pulling alpha matte -> ${LOCAL_MATTE} ..."
scp "${GPU_HOST}:${REMOTE_MATTE}" "${LOCAL_MATTE}"
ls -lh "${LOCAL_MATTE}"
echo "Done! Apply matte via: python3 step1_remove_bg.py <input> <output_rgba.png> --matte ${LOCAL_MATTE}"
