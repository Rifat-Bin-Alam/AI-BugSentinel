"""Hardware detection and lightweight CPU/RAM/GPU resource monitoring."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import threading
import time
from typing import Any

import numpy as np

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore[assignment]


def _query_nvidia_smi() -> dict[str, Any] | None:
    """Query GPU name, VRAM, and driver via nvidia-smi if available."""
    if shutil.which("nvidia-smi") is None:
        return None
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,utilization.gpu,driver_version",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        line = proc.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in line.split(",")]
        return {
            "name": parts[0],
            "vram_total_mb": float(parts[1]),
            "vram_used_mb": float(parts[2]),
            "gpu_util_percent": float(parts[3]),
            "driver_version": parts[4],
        }
    except Exception:  # noqa: BLE001
        return None


def _check_xgboost_cuda() -> bool:
    """Return True if XGBoost is installed and can run a tiny CUDA fit."""
    try:
        import xgboost as xgb

        X = np.array([[0.0, 1.0], [1.0, 0.0], [0.2, 0.8], [0.9, 0.1]], dtype=np.float32)
        y = np.array([0, 1, 0, 1], dtype=np.int32)
        clf = xgb.XGBClassifier(
            n_estimators=2,
            max_depth=2,
            tree_method="hist",
            device="cuda",
            verbosity=0,
        )
        clf.fit(X, y)
        return True
    except Exception:  # noqa: BLE001
        return False


def detect_hardware_profile(probe_cuda: bool = True) -> dict[str, Any]:
    """Inspect local CPU, RAM, GPU, and optional ML acceleration libraries."""
    profile: dict[str, Any] = {
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "cpu_processor": platform.processor(),
        "cpu_logical_threads": os.cpu_count(),
        "cpu_physical_cores": psutil.cpu_count(logical=False) if psutil else None,
        "ram_total_gb": (
            round(psutil.virtual_memory().total / (1024**3), 2) if psutil else None
        ),
        "gpu": _query_nvidia_smi(),
        "libraries": {
            "psutil": psutil is not None,
            "xgboost": False,
            "xgboost_cuda": False,
            "lightgbm": False,
        },
    }

    try:
        import xgboost  # noqa: F401

        profile["libraries"]["xgboost"] = True
        if probe_cuda and profile["gpu"] is not None:
            profile["libraries"]["xgboost_cuda"] = _check_xgboost_cuda()
    except ImportError:
        pass

    try:
        import lightgbm  # noqa: F401

        profile["libraries"]["lightgbm"] = True
    except ImportError:
        pass

    return profile


class ResourceMonitor:
    """Context manager tracking wall time, process peak RAM, CPU%, and optional GPU stats."""

    def __init__(self, monitor_gpu: bool = False, sample_interval_sec: float = 0.20) -> None:
        self.monitor_gpu = monitor_gpu and (shutil.which("nvidia-smi") is not None)
        self.sample_interval_sec = sample_interval_sec
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._start_time = 0.0
        self._start_rss_mb = 0.0

        self.wall_time_sec: float = 0.0
        self.peak_ram_mb: float | None = None
        self.ram_delta_mb: float | None = None
        self.avg_cpu_percent: float | None = None
        self.peak_gpu_util_percent: float | None = None
        self.peak_vram_mb: float | None = None

        self._ram_samples: list[float] = []
        self._cpu_samples: list[float] = []
        self._gpu_util_samples: list[float] = []
        self._vram_samples: list[float] = []

    def _sample_once(self, proc: Any) -> None:
        if proc is not None:
            try:
                rss_mb = proc.memory_info().rss / (1024**2)
                self._ram_samples.append(rss_mb)
                self._cpu_samples.append(proc.cpu_percent(interval=None))
            except Exception:  # noqa: BLE001
                pass
        if self.monitor_gpu:
            info = _query_nvidia_smi()
            if info is not None:
                self._gpu_util_samples.append(info["gpu_util_percent"])
                self._vram_samples.append(info["vram_used_mb"])

    def _loop(self, proc: Any) -> None:
        while not self._stop_event.wait(self.sample_interval_sec):
            self._sample_once(proc)

    def __enter__(self) -> ResourceMonitor:
        proc = psutil.Process(os.getpid()) if psutil is not None else None
        if proc is not None:
            try:
                self._start_rss_mb = proc.memory_info().rss / (1024**2)
                self._ram_samples.append(self._start_rss_mb)
                # Prime cpu_percent counter.
                proc.cpu_percent(interval=None)
            except Exception:  # noqa: BLE001
                pass
        if self.monitor_gpu:
            info = _query_nvidia_smi()
            if info is not None:
                self._gpu_util_samples.append(info["gpu_util_percent"])
                self._vram_samples.append(info["vram_used_mb"])

        self._start_time = time.perf_counter()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, args=(proc,), daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.wall_time_sec = float(time.perf_counter() - self._start_time)
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

        proc = psutil.Process(os.getpid()) if psutil is not None else None
        self._sample_once(proc)

        if self._ram_samples:
            self.peak_ram_mb = round(float(max(self._ram_samples)), 2)
            self.ram_delta_mb = round(float(self.peak_ram_mb - self._start_rss_mb), 2)
        if self._cpu_samples:
            # First sample can be 0 right after priming.
            nonzero = [v for v in self._cpu_samples if v > 0]
            self.avg_cpu_percent = round(
                float(np.mean(nonzero)) if nonzero else float(np.mean(self._cpu_samples)), 1
            )
        if self._gpu_util_samples:
            self.peak_gpu_util_percent = round(float(max(self._gpu_util_samples)), 1)
        if self._vram_samples:
            self.peak_vram_mb = round(float(max(self._vram_samples)), 1)

    def to_dict(self) -> dict[str, Any]:
        return {
            "wall_time_sec": round(self.wall_time_sec, 4),
            "peak_ram_mb": self.peak_ram_mb,
            "ram_delta_mb": self.ram_delta_mb,
            "avg_cpu_percent": self.avg_cpu_percent,
            "peak_gpu_util_percent": self.peak_gpu_util_percent,
            "peak_vram_mb": self.peak_vram_mb,
        }
