import tomllib
from pathlib import Path

import pp
from pp.hardware import detect


def test_version():
    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    assert pp.__version__ == project["project"]["version"]


def test_hardware():
    info = detect()
    assert {
        "platform", "machine", "cpu_brand", "logical_cores", "physical_cores",
        "ram_bytes", "gpu", "torch_available", "mps_available", "cuda_available",
    } <= info.keys()
