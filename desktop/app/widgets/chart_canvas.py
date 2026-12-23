"""Dark transparent Matplotlib canvas widget for PySide6."""

from __future__ import annotations

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PySide6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget

from desktop.app.theme import configure_matplotlib_dark


class ChartCanvas(QWidget):
    """Wraps a Matplotlib Figure inside a transparent Qt widget with safe redraws."""

    def __init__(
        self,
        width: float = 4.0,
        height: float = 2.6,
        dpi: int = 100,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        configure_matplotlib_dark()
        self.figure = Figure(figsize=(width, height), dpi=dpi)
        self.figure.patch.set_alpha(0.0)
        self.canvas = FigureCanvas(self.figure)
        self.canvas.setStyleSheet("background: transparent;")
        self.canvas.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.setMinimumWidth(180)
        self.setMinimumHeight(int(height * 72))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)

    def clear(self) -> None:
        self.figure.clear()
        self.figure.patch.set_alpha(0.0)

    def show_empty(self, message: str = "No data yet") -> None:
        self.clear()
        ax = self.figure.add_subplot(111)
        ax.set_facecolor((0.0, 0.0, 0.0, 0.0))
        ax.axis("off")
        ax.text(
            0.5,
            0.5,
            message,
            ha="center",
            va="center",
            color="#64748B",
            fontsize=10,
            transform=ax.transAxes,
        )
        self.draw()

    def draw(self) -> None:
        try:
            self.figure.tight_layout(pad=1.1)
        except Exception:  # noqa: BLE001
            pass
        self.canvas.draw_idle()
