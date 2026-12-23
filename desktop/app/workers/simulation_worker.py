"""Background QThread worker for running Simulation Lab scenarios."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QThread, Signal

from desktop.app.services.detection_service import DetectionService
from desktop.app.services.simulation_service import SimulationService


class SimulationWorker(QThread):
    """Generates synthetic HDFS logs and scores them with the real ML engine off the UI thread."""

    progress_changed = Signal(int, str)
    simulation_finished = Signal(dict)
    simulation_failed = Signal(str)

    def __init__(
        self,
        detection_service: DetectionService,
        simulation_service: SimulationService,
        scenario_key: str,
        num_blocks: int,
        anomaly_ratio: float,
        seed: int,
        operating_point: str,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self._detection_service = detection_service
        self._sim_service = simulation_service
        self._scenario_key = scenario_key
        self._num_blocks = num_blocks
        self._anomaly_ratio = anomaly_ratio
        self._seed = seed
        self._operating_point = operating_point

    def run(self) -> None:
        try:
            if not self._detection_service.is_loaded():
                self.simulation_failed.emit("Production ML model is not loaded.")
                return
            self.progress_changed.emit(25, "Generating synthetic HDFS log traces...")
            result = self._sim_service.run_simulation(
                detection_service=self._detection_service,
                scenario_key=self._scenario_key,
                num_blocks=self._num_blocks,
                anomaly_ratio=self._anomaly_ratio,
                seed=self._seed,
                operating_point=self._operating_point,
            )
            self.progress_changed.emit(100, "Simulation complete.")
            self.simulation_finished.emit(result)
        except Exception as exc:  # noqa: BLE001
            self.simulation_failed.emit(str(exc))
