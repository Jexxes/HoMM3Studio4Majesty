"""Interactive PySide6 sprite preview canvas with zoom, pan, anchor/footprint dragging,
overlay/shadow toggles, background swatches, and Warrior scale reference.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QMouseEvent, QPainter, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import QWidget

from ...art.sprite_model import SpriteFrame, composite_frame_rgba

BACKGROUNDS: dict[str, QColor | None] = {
    "Grass": QColor(60, 92, 46),
    "Dirt": QColor(94, 76, 54),
    "Dark": QColor(30, 32, 38),
    "Grey": QColor(102, 102, 102),
    "Checker": None,
    "White": QColor(240, 240, 240),
}


def rgba_to_pixmap(rgba: np.ndarray) -> QPixmap:
    arr = np.ascontiguousarray(rgba, dtype=np.uint8)
    h, w = arr.shape[:2]
    qimg = QImage(arr.data, w, h, w * 4, QImage.Format.Format_RGBA8888)
    return QPixmap.fromImage(qimg.copy())


class SpriteCanvas(QWidget):
    """High-DPI-friendly crisp pixel canvas for inspecting and editing sprite anchors/footprints."""

    anchor_changed = Signal(int, int)
    footprint_changed = Signal(int, int, int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 260)
        self.setMouseTracking(True)

        self._frame: SpriteFrame | None = None
        self._footprint: tuple[int, int, int, int] | None = None
        self._scale_ref: SpriteFrame | None = None
        self._pixmap: QPixmap | None = None
        self._ref_pixmap: QPixmap | None = None
        self._empty_message: str = "No sprite selected"

        self.zoom: float = 2.0
        self.pan = QPointF(0.0, 0.0)
        self.bg_name: str = "Grass"
        self.show_shadow: bool = True
        self.show_overlay: bool = True
        self.show_anchor: bool = True
        self.show_footprint: bool = True
        self.show_scale_ref: bool = False
        self.interactive_edit: bool = True

        self._drag_mode: str | None = None  # "pan" | "anchor"
        self._drag_start = QPointF()
        self._pan_start = QPointF()

    def set_frame(
        self,
        frame: SpriteFrame | None,
        footprint: tuple[int, int, int, int] | None = None,
    ) -> None:
        self._frame = frame
        self._footprint = footprint
        if frame is not None:
            self._empty_message = "No sprite selected"
        self._rebuild_pixmap()
        self.update()

    def set_error_message(self, message: str) -> None:
        self._frame = None
        self._pixmap = None
        self._empty_message = message
        self.update()

    def set_scale_reference(self, ref_frame: SpriteFrame | None) -> None:
        self._scale_ref = ref_frame
        self._ref_pixmap = rgba_to_pixmap(composite_frame_rgba(ref_frame)) if ref_frame else None
        self.update()

    def set_zoom(self, zoom: float) -> None:
        self.zoom = max(0.5, min(10.0, float(zoom)))
        self.update()

    def reset_view(self) -> None:
        self.pan = QPointF(0.0, 0.0)
        self.update()

    def set_background(self, name: str) -> None:
        if name in BACKGROUNDS:
            self.bg_name = name
            self.update()

    def set_display_options(
        self,
        *,
        show_shadow: bool | None = None,
        show_overlay: bool | None = None,
        show_anchor: bool | None = None,
        show_footprint: bool | None = None,
        show_scale_ref: bool | None = None,
    ) -> None:
        dirty = False
        if show_shadow is not None and show_shadow != self.show_shadow:
            self.show_shadow = show_shadow
            dirty = True
        if show_overlay is not None and show_overlay != self.show_overlay:
            self.show_overlay = show_overlay
            dirty = True
        if show_anchor is not None:
            self.show_anchor = show_anchor
        if show_footprint is not None:
            self.show_footprint = show_footprint
        if show_scale_ref is not None:
            self.show_scale_ref = show_scale_ref
        if dirty:
            self._rebuild_pixmap()
        self.update()

    def _rebuild_pixmap(self) -> None:
        if self._frame is None:
            self._pixmap = None
            return
        comp = composite_frame_rgba(
            self._frame,
            show_shadow=self.show_shadow,
            show_overlay=self.show_overlay,
        )
        self._pixmap = rgba_to_pixmap(comp)

    def _origin_screen(self) -> QPointF:
        """Screen coordinates of the sprite's anchor `(0, 0)`."""
        return QPointF(self.width() * 0.5 + self.pan.x(), self.height() * 0.62 + self.pan.y())

    def _screen_to_sprite(self, pt: QPointF) -> tuple[int, int]:
        orig = self._origin_screen()
        assert self._frame is not None
        sx = (pt.x() - orig.x()) / self.zoom + self._frame.hx
        sy = (pt.y() - orig.y()) / self.zoom + self._frame.hy
        return int(round(sx)), int(round(sy))

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

        # Background
        bg = BACKGROUNDS.get(self.bg_name)
        if bg is not None:
            p.fillRect(self.rect(), bg)
        else:
            tile = 16
            c1, c2 = QColor(70, 70, 74), QColor(92, 92, 98)
            for y in range(0, self.height(), tile):
                for x in range(0, self.width(), tile):
                    p.fillRect(x, y, tile, tile, c1 if ((x // tile + y // tile) % 2 == 0) else c2)

        if self._frame is None or self._pixmap is None:
            p.setPen(QColor(220, 190, 180) if self._empty_message != "No sprite selected" else QColor(180, 180, 190))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self._empty_message)
            return

        orig = self._origin_screen()
        z = self.zoom
        fr = self._frame

        # Draw main sprite anchored at `orig`
        top_left = QPointF(orig.x() - fr.hx * z, orig.y() - fr.hy * z)
        target_rect = QRectF(top_left.x(), top_left.y(), fr.width * z, fr.height * z)
        p.drawPixmap(target_rect, self._pixmap, QRectF(0, 0, fr.width, fr.height))

        # Optional scale reference (Majesty Warrior standing beside the sprite)
        if self.show_scale_ref and self._scale_ref is not None and self._ref_pixmap is not None:
            rf = self._scale_ref
            ref_anchor_x = target_rect.right() + 24.0 * z
            ref_anchor_y = orig.y()
            r_rect = QRectF(
                ref_anchor_x - rf.hx * z,
                ref_anchor_y - rf.hy * z,
                rf.width * z,
                rf.height * z,
            )
            p.drawPixmap(r_rect, self._ref_pixmap, QRectF(0, 0, rf.width, rf.height))
            p.setPen(QColor(220, 220, 220))
            p.drawText(QPointF(r_rect.left(), r_rect.bottom() + 14), "Warrior (scale)")

        # Footprint rectangle
        if self.show_footprint and self._footprint is not None:
            x0, y0, x1, y1 = self._footprint
            fp_rect = QRectF(
                orig.x() + x0 * z,
                orig.y() + y0 * z,
                (x1 - x0) * z,
                (y1 - y0) * z,
            )
            pen = QPen(QColor(255, 224, 64), 1.5, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(QBrush(QColor(255, 224, 64, 28)))
            p.drawRect(fp_rect)

        # Anchor crosshair
        if self.show_anchor:
            pen = QPen(QColor(255, 72, 72), 1.5)
            p.setPen(pen)
            p.drawLine(QPointF(orig.x() - 10, orig.y()), QPointF(orig.x() + 10, orig.y()))
            p.drawLine(QPointF(orig.x(), orig.y() - 10), QPointF(orig.x(), orig.y() + 10))
            p.drawEllipse(orig, 4, 4)

        # HUD info corner
        p.setPen(QColor(235, 235, 240))
        info = f"{fr.width}x{fr.height}px | Anchor ({fr.hx}, {fr.hy}) | Zoom {z:.1f}x"
        if self._footprint is not None:
            info += f" | Footprint {self._footprint}"
        p.fillRect(6, 6, len(info) * 7 + 14, 22, QColor(15, 16, 20, 175))
        p.drawText(12, 21, info)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        factor = 1.2 if delta > 0 else (1.0 / 1.2)
        self.set_zoom(self.zoom * factor)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position()
        if event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton):
            self._drag_mode = "pan"
            self._drag_start = pos
            self._pan_start = QPointF(self.pan)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() == Qt.MouseButton.LeftButton and self.interactive_edit and self._frame is not None:
            orig = self._origin_screen()
            if (pos - orig).manhattanLength() <= 16:
                self._drag_mode = "anchor"
                self.setCursor(Qt.CursorShape.CrossCursor)
                return
            # Otherwise left-drag pans smoothly
            self._drag_mode = "pan"
            self._drag_start = pos
            self._pan_start = QPointF(self.pan)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position()
        if self._drag_mode == "pan":
            self.pan = self._pan_start + (pos - self._drag_start)
            self.update()
        elif self._drag_mode == "anchor" and self._frame is not None:
            sx, sy = self._screen_to_sprite(pos)
            self._frame.hx = sx
            self._frame.hy = sy
            self.anchor_changed.emit(sx, sy)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._drag_mode = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
