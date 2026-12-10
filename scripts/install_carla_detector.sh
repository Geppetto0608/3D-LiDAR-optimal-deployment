#!/usr/bin/env bash
# Optional clean reproduction. Never reuse an existing prefix or change system CUDA.
set -euo pipefail
E=${1:?New absolute environment prefix required}
[[ "$E" == /* && ! -e "$E" ]]
REPO="$(cd "$(dirname "$0")/.." && pwd)"
unset PYTHONPATH
mkdir -p "$E"
python3 -m venv --without-pip "$E/venv"
P="$E/venv/bin/python"
"$REPO/.venv/bin/python" -I -m pip --python "$P" install pip 'setuptools<81' wheel ninja packaging
python3 "$REPO/scripts/carla_detector_toolkit.py" "$E/cuda"
git clone https://github.com/open-mmlab/OpenPCDet.git "$E/OpenPCDet"
git -C "$E/OpenPCDet" switch --detach 233f849829b6ac19afb8af8837a0246890908755
"$P" -I -m pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cu124
"$P" -I -m pip install numpy==1.26.4
"$P" -I -m pip install --no-build-isolation SharedArray==3.2.4
"$P" -I -m pip install numpy==1.26.4 spconv-cu124==2.3.8 numba==0.60.0 scipy==1.15.3 \
  scikit-image tqdm pyyaml pyquaternion tensorboardX easydict einops opencv-python==4.11.0.86 \
  av2==0.3.6 pandas==2.2.3 pyarrow==17.0.0 kornia==0.6.8 polars==1.32.3 \
  'matplotlib<3.10' universal_pathlib
DETECTOR_ENV="$E" bash "$REPO/scripts/build_carla_openpcdet.sh"
"$P" -I -m pip check
gcc -O2 -Wall -Werror -shared -fPIC "$REPO/scripts/carla_detector_loopback.c" -ldl -o "$E/loopback.so"
