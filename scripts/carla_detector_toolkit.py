"""Install only the CUDA 12.4.1 compiler, runtime headers and CCCL in a fresh user prefix."""
import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.request import urlopen

BASE = "https://developer.download.nvidia.com/compute/cuda/redist/"


def install(root):
    root.mkdir(parents=True, exist_ok=False)
    with urlopen(BASE+"redistrib_12.4.1.json", timeout=60) as stream:
        manifest = json.load(stream)
    pins = {}
    for component in ("cuda_nvcc", "cuda_cudart", "cuda_cccl"):
        meta = manifest[component]["linux-x86_64"]
        with tempfile.TemporaryFile() as archive:
            with urlopen(BASE+meta["relative_path"], timeout=120) as stream:
                shutil.copyfileobj(stream, archive)
            archive.seek(0)
            if hashlib.file_digest(archive,"sha256").hexdigest() != meta["sha256"]:
                raise ValueError(f"Invalid NVIDIA archive digest: {component}")
            archive.seek(0)
            subprocess.run(["tar","xJ","--strip-components=1","-C",str(root)],stdin=archive,check=True)
        pins[component] = meta
    if not (root/"lib64").exists():
        (root/"lib64").symlink_to("lib",target_is_directory=True)
    subprocess.run([root/"bin/nvcc","--version"],check=True)
    (root/"components.json").write_text(json.dumps(pins,indent=2)+"\n")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("fresh_prefix",type=Path)
    install(ap.parse_args().fresh_prefix)
