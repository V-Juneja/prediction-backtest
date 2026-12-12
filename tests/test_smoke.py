import pp
from pp.hardware import detect


def test_version():
    assert pp.__version__ == "0.1.0"


def test_hardware():
    info = detect()
    assert {
        "platform", "machine", "cpu_brand", "logical_cores", "physical_cores",
        "ram_bytes", "gpu", "torch_available", "mps_available", "cuda_available",
    } <= info.keys()
