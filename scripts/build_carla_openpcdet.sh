#!/usr/bin/env bash
# Run inside the detector environment only; never install into the project or CARLA venv.
set -eu
E=${DETECTOR_ENV:-$HOME/.local/share/trc-pcdet-20261207}
unset PYTHONPATH
export CUDA_HOME="$E/cuda" TORCH_CUDA_ARCH_LIST=8.6 MAX_JOBS=4
export PATH="$E/venv/bin:$CUDA_HOME/bin:$PATH"
cd "$E/OpenPCDet"
test "$(git rev-parse HEAD)" = 233f849829b6ac19afb8af8837a0246890908755
export CPATH="$(find "$E/venv/lib/python3.12/site-packages/nvidia" -type d -name include | paste -sd:)"
python -I -c 'import torch; assert torch.version.cuda=="12.4" and torch.cuda.is_available()'
# The upstream regular wheel omits namespace-only subdirectories imported by the model registry.
python -I -m pip install --no-build-isolation --no-deps --config-settings editable_mode=compat -e .
python -I -c 'import torch,pcdet; from pcdet.models import build_network; from pcdet.ops.iou3d_nms import iou3d_nms_utils as op; b=torch.tensor([[0,0,0,4,2,1,0]],dtype=torch.float32,device="cuda"); assert torch.allclose(op.boxes_iou3d_gpu(b,b),torch.ones(1,1,device=b.device)); print(pcdet.__version__, torch.cuda.get_device_name())'
