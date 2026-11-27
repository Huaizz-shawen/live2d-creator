#!/usr/bin/env bash
# Step 2: Upload RGBA portrait to remote GPU Linux workstation, run See-through
# (SIGGRAPH 2026) 21-layer semantic decomposition with --tblr_split, and pull PSD back.
#
# Usage:
#   export LIVE2D_GPU_HOST="user@your-gpu-host"   # or configure in <repo>/.env
#   step2_seethrough_remote.sh <local_rgba_png> <local_out_dir> [resolution=1280]
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <local_rgba_png> <local_out_dir> [resolution=1280]" >&2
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

GPU_HOST="${LIVE2D_GPU_HOST:?Please set LIVE2D_GPU_HOST (in environment or ${WORKSPACE_ROOT}/.env)}"
REMOTE_ROOT="${LIVE2D_GPU_REMOTE_DIR:-~/Workspace/live2d-creator}"
CONDA_ENV="${LIVE2D_GPU_CONDA_ENV:-see_through}"

STEM="$(basename "${LOCAL_IMG%.*}")"
REMOTE_IN="${REMOTE_ROOT}/jobs/${STEM}/input"
REMOTE_OUT="${REMOTE_ROOT}/jobs/${STEM}/output"

mkdir -p "${LOCAL_OUT}"

echo "[1/3] Uploading ${LOCAL_IMG} -> ${GPU_HOST}:${REMOTE_IN}/ ..."
ssh "${GPU_HOST}" "mkdir -p ${REMOTE_IN} ${REMOTE_OUT}"
scp "${LOCAL_IMG}" "${GPU_HOST}:${REMOTE_IN}/$(basename "${LOCAL_IMG}")"

echo "[2/3] Running See-through on ${GPU_HOST} (resolution=${RESOLUTION}, --save_to_psd --tblr_split) ..."
ssh "${GPU_HOST}" "bash -lc '
  set -euo pipefail
  source \$(conda info --base)/etc/profile.d/conda.sh
  conda activate ${CONDA_ENV}
  cd ${REMOTE_ROOT}/see-through
  PYTHONPATH=common python inference/scripts/inference_psd.py \
    --srcp ${REMOTE_IN}/$(basename "${LOCAL_IMG}") \
    --save_dir ${REMOTE_OUT} \
    --repo_id_layerdiff ${REMOTE_ROOT}/models/seethroughv0.0.2_layerdiff3d \
    --repo_id_depth ${REMOTE_ROOT}/models/seethroughv0.0.1_marigold \
    --resolution ${RESOLUTION} \
    --save_to_psd \
    --tblr_split
'"

echo "[3/3] Pulling decomposed PSD -> ${LOCAL_OUT}/ ..."
scp "${GPU_HOST}:${REMOTE_OUT}/*.psd" "${LOCAL_OUT}/"
ls -lh "${LOCAL_OUT}"/*.psd
echo "Done! See-through PSD ready in ${LOCAL_OUT}/"
