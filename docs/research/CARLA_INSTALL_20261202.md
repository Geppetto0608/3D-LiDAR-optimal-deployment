# CARLA 1.0: Installation Only

## Scope

On December 2, 2026 the user requested CARLA 1.0 installation, then explicitly
deferred its use. This task installs the official Linux package and its bundled
Python API in a separate environment. It does **not** start the simulator,
create scenarios, collect LiDAR data, or validate placement performance.

Installation completed at **11:39:32 KST**. The official bundled CPython 3.12
wheel installed as **carla 1.0**. Gzip CRC/tar extraction and isolated `pip check`
passed. Status is **`installed_not_run`**, recorded in
`/mnt/hdd/hj_ws_results/carla_1_0/installation.json`. This is not runtime validation.

## Isolation

- Storage root: `/mnt/hdd/hj_ws_results/carla_1_0/`.
- Python environment: `venv/` under that root, separate from project `.venv`.
- Archive: `downloads/CARLA_1.0.tar.gz` (the active download uses `.part`).
- Package: `package/Carla-1.0-Linux-Shipping/` under that root.
- No system package upgrades, Docker images, GPU allocation, background CARLA
  server, MCP registration, or changes to ongoing experiment configuration.
- Download and extraction use shared host resources, so installation does not
  constitute an isolated timing-benchmark interval for other experiments.
- The large package and Python environment are local artifacts, not Git assets.

The extracted package occupies about 15 GiB and the environment about 119 MiB.
The downloaded archive is retained (14,097,432,298 bytes). Its local SHA-256 is:

```text
01581e8c6ef48b10094ed564129c74028ba65c10f7cd048da78d8e022881be0c
```

The login shell exposes existing ROS packages through `PYTHONPATH`; they were
not installed into this environment. Metadata checks use Python isolated mode
(`-I`) to ignore inherited Python paths. The receipt distinguishes environment
packages from packages merely visible through the inherited shell environment.

These checks do not import CARLA or start its server:

```bash
/mnt/hdd/hj_ws_results/carla_1_0/venv/bin/python3 -I -m pip check
/mnt/hdd/hj_ws_results/carla_1_0/venv/bin/python3 -I -c \
  'from importlib.metadata import version; print(version("carla"))'
```

## Official Sources

- [CARLA 1.0 announcement](https://carla.org/2026/11/17/release-1.0/)
- [Tagged release](https://github.com/carla-simulator/carla/releases/tag/1.0)
- [Linux package](https://downloads.carlasim.com/Linux/CARLA_1.0.tar.gz)
- [Quick start](https://carla-ue5.readthedocs.io/en/latest/start_quickstart/)
- [Agentic CARLA](https://carla-ue5.readthedocs.io/en/latest/agent_skills/)

The release uses Unreal Engine 5.8. Bundled agent skills can help an AI assistant
write scenario code; their presence is not a configured or tested prompt-driven
workflow in this project. Additional maps and the Unreal editor are not installed.
CARLA Town maps are simulator maps, not surveyed Yeongjong Haneul City geometry.

## Verification Boundary

Installation checks cover archive integrity, file presence and installed Python
distribution metadata only. A local SHA-256 identifies downloaded bytes; it is
not an independently published upstream signature. Server startup, API connection,
GPU rendering, LiDAR operation, coordinate calibration, library transfer and
coverage comparisons are all **not run** at the user's request.
