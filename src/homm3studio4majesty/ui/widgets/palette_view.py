"""256-color Majesty SPLT / HoMM3 palette inspector widget."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QToolTip, QWidget


class PaletteView(QWidget):
    """Renders a 16x16 palette swatch grid, highlighting Majesty keys 247..254 (green) & 255 (shadow)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette: np.ndarray | None = None
        self._cell = 13
        self.setFixedSize(QSize(16 * self._cell + 2, 16 * self._cell + 2))
        self.setMouseTracking(True)

    def set_palette(self, palette_rgb: np.ndarray | None) -> None:
        self._palette = palette_rgb
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(24, 25, 30))
        if self._palette is None:
            p.setPen(QColor(150, 150, 160))
            p.drawText(self.rect(), 0x84, "No 8-bit palette")
            return

        c = self._cell
        for i in range(min(256, len(self._palette))):
            row, col = divmod(i, 16)
            r, g, b = int(self._palette[i, 0]), int(self._palette[i, 1]), int(self._palette[i, 2])
            x, y = 1 + col * c, 1 + row * c
            p.fillRect(x, y, c - 1, c - 1, QColor(r, g, b))
            if i == 255:
                p.setPen(QPen(QColor(255, 80, 255), 1.5))
                p.drawRect(x, y, c - 2, c - 2)
            elif i >= 247:
                p.setPen(QPen(QColor(80, 255, 120), 1))
                p.drawRect(x, y, c - 2, c - 2)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._palette is None:
            return
        pos = event.position()
        col = int((pos.x() - 1) // self._cell)
        row = int((pos.y() - 1) // self._cell)
        if 0 <= col < 16 and 0 <= row < 16:
            idx = row * 16 + col
            if idx < len(self._palette):
                r, g, b = int(self._palette[idx, 0]), int(self._palette[idx, 1]), int(self._palette[idx, 2])
                note = ""
                if idx == 255:
                    note = " [Shadow Key]"
                elif idx >= 247:
                    note = " [Effect Edge Key]"
                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    f"Index {idx}: RGB({r}, {g}, {b}){note}",
                    self,
                )
