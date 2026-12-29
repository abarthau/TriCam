"""Accélération par le circuit graphique Intel (OpenVINO), uniquement si elle fonctionne vraiment.

Un mauvais pilote peut faire planter tout le programme : le premier essai se fait donc à part.
"""
import json
import subprocess
import sys
import time

_results = {}


class Intel:
    def __init__(self, path):
        import openvino as ov
        core = ov.Core()
        devices = [d for d in core.available_devices if d.startswith("GPU")
                   and "intel" in core.get_property(d, "FULL_DEVICE_NAME").lower()]
        if not devices:
            raise RuntimeError("aucun circuit graphique Intel visible")
        self.name = core.get_property(devices[0], "FULL_DEVICE_NAME")
        self.model = core.compile_model(core.read_model(path), devices[0], {"PERFORMANCE_HINT": "LATENCY"})

    def run(self, tensor):
        return self.model(tensor)[self.model.output(0)]


def try_intel(path):
    """Renvoie {"ok", "name", "ms"} ou {"ok": False, "reason"}."""
    path = str(path)
    if path not in _results:
        try:
            p = subprocess.run([sys.executable, "-m", "app.accel", path], capture_output=True, text=True, timeout=240)
            _results[path] = json.loads(p.stdout.strip().splitlines()[-1]) if p.returncode == 0 and p.stdout.strip() else {
                "ok": False, "reason": "le pilote graphique a planté pendant l'essai"}
        except subprocess.TimeoutExpired:
            _results[path] = {"ok": False, "reason": "essai trop long"}
        except (OSError, ValueError) as exc:
            _results[path] = {"ok": False, "reason": str(exc)}
    return _results[path]


def _main(path):
    import numpy as np
    import onnxruntime as ort
    try:
        gpu = Intel(path)
    except ImportError:
        return {"ok": False, "reason": "cette image Docker ne contient pas OpenVINO (utilisez le tag « intel »)"}
    except Exception as exc:
        return {"ok": False, "reason": str(exc).splitlines()[0][:160]}
    cpu = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
    x = np.random.default_rng(0).uniform(0, 255, (1, 3, 640, 640)).astype(np.float32)
    expected = cpu.run(None, {cpu.get_inputs()[0].name: x})[0]
    if np.abs(gpu.run(x)[..., 4:] - expected[..., 4:]).max() > 0.05:
        return {"ok": False, "reason": "résultats différents de ceux du processeur"}
    start = time.time()
    for _ in range(5):
        gpu.run(x)
    return {"ok": True, "name": gpu.name, "ms": round((time.time() - start) * 200)}


if __name__ == "__main__":
    print(json.dumps(_main(sys.argv[1])))
