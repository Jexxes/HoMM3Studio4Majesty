"""Animation playback & frame-scrubbing timeline bar with 8-direction turntable support."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...art.sprite_model import AnimationDir, AnimationSet, SpriteFrame, UnifiedSprite


class TimelineBar(QWidget):
    """Controls animation set, direction, frame scrubbing, playback, and turntable rotation."""

    frame_changed = Signal(object, object)  # (SpriteFrame | None, footprint | None)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sprite: UnifiedSprite | None = None
        self._playing = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(4)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Set:"))
        self.set_combo = QComboBox()
        self.set_combo.setMinimumWidth(170)
        self.set_combo.currentIndexChanged.connect(self._on_set_changed)
        row1.addWidget(self.set_combo)

        row1.addWidget(QLabel("Dir:"))
        self.dir_combo = QComboBox()
        self.dir_combo.setMinimumWidth(80)
        self.dir_combo.currentIndexChanged.connect(self._on_dir_changed)
        row1.addWidget(self.dir_combo)

        self.turntable_chk = QCheckBox("Turntable")
        self.turntable_chk.setToolTip("Automatically cycle through all directions after each animation loop")
        row1.addWidget(self.turntable_chk)

        row1.addStretch()
        row1.addWidget(QLabel("Delay (ms):"))
        self.delay_spin = QSpinBox()
        self.delay_spin.setRange(20, 2000)
        self.delay_spin.setSingleStep(10)
        self.delay_spin.setValue(100)
        self.delay_spin.valueChanged.connect(self._on_delay_changed)
        row1.addWidget(self.delay_spin)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.prev_btn = QPushButton("◀")
        self.prev_btn.setFixedWidth(30)
        self.prev_btn.clicked.connect(lambda: self.step_frame(-1))
        row2.addWidget(self.prev_btn)

        self.play_btn = QPushButton("▶ Play")
        self.play_btn.setFixedWidth(72)
        self.play_btn.clicked.connect(self.toggle_play)
        row2.addWidget(self.play_btn)

        self.next_btn = QPushButton("▶")
        self.next_btn.setFixedWidth(30)
        self.next_btn.clicked.connect(lambda: self.step_frame(1))
        row2.addWidget(self.next_btn)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 0)
        self.slider.valueChanged.connect(self._emit_current)
        row2.addWidget(self.slider, stretch=1)

        self.frame_lbl = QLabel("0 / 0")
        self.frame_lbl.setMinimumWidth(56)
        self.frame_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row2.addWidget(self.frame_lbl)
        layout.addLayout(row2)

    def set_sprite(self, sprite: UnifiedSprite | None) -> None:
        self.stop()
        self._sprite = sprite
        self.set_combo.blockSignals(True)
        self.set_combo.clear()
        best_idx = 0
        if sprite is not None:
            # Prefer Active (192) or Inactive (208) for buildings, Walk (1) or Stand (8) for units
            preferred_order = (192, 208, 1, 8)
            for pref in preferred_order:
                found = next((i for i, s in enumerate(sprite.sets) if s.set_id == pref), None)
                if found is not None:
                    best_idx = found
                    break
            for s in sprite.sets:
                self.set_combo.addItem(s.name, s.set_id)
            self.set_combo.setCurrentIndex(best_idx)
        self.set_combo.blockSignals(False)
        self._on_set_changed(best_idx)

    def current_set(self) -> AnimationSet | None:
        if self._sprite is None or not self._sprite.sets:
            return None
        idx = self.set_combo.currentIndex()
        if 0 <= idx < len(self._sprite.sets):
            return self._sprite.sets[idx]
        return None

    def current_dir(self) -> AnimationDir | None:
        s = self.current_set()
        if s is None or not s.directions:
            return None
        idx = self.dir_combo.currentIndex()
        if 0 <= idx < len(s.directions):
            return s.directions[idx]
        return None

    def current_frame(self) -> SpriteFrame | None:
        d = self.current_dir()
        if d is None or not d.frames:
            return None
        idx = self.slider.value()
        if 0 <= idx < len(d.frames):
            return d.frames[idx]
        return None

    def _on_set_changed(self, _idx: int) -> None:
        s = self.current_set()
        self.dir_combo.blockSignals(True)
        self.dir_combo.clear()
        best_dir = 0
        if s is not None:
            for d in s.directions:
                self.dir_combo.addItem(d.name, d.direction_index)
            # For 8-direction units, face South-East / South (index 3 or 4) by default
            if len(s.directions) == 8:
                best_dir = 3
            self.dir_combo.setCurrentIndex(best_dir)
            self.delay_spin.blockSignals(True)
            self.delay_spin.setValue(max(20, min(2000, s.delay_ms)))
            self.delay_spin.blockSignals(False)
            self._timer.setInterval(self.delay_spin.value())
        self.dir_combo.blockSignals(False)
        self._on_dir_changed(best_dir)

    def _on_dir_changed(self, _idx: int) -> None:
        d = self.current_dir()
        n = len(d.frames) if d is not None else 0
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(0, n - 1))
        self.slider.setValue(0)
        self.slider.blockSignals(False)
        self._emit_current()

    def _on_delay_changed(self, val: int) -> None:
        s = self.current_set()
        if s is not None:
            s.delay_ms = val
        self._timer.setInterval(val)

    def toggle_play(self) -> None:
        if self._playing:
            self.stop()
        else:
            d = self.current_dir()
            if d is None or (len(d.frames) <= 1 and not self.turntable_chk.isChecked()):
                return
            self._playing = True
            self.play_btn.setText("❚❚ Pause")
            self._timer.start(self.delay_spin.value())

    def stop(self) -> None:
        self._playing = False
        self._timer.stop()
        self.play_btn.setText("▶ Play")

    def step_frame(self, delta: int) -> None:
        d = self.current_dir()
        if d is None or not d.frames:
            return
        n = len(d.frames)
        nxt = (self.slider.value() + delta) % n
        self.slider.setValue(nxt)

    def _on_tick(self) -> None:
        d = self.current_dir()
        s = self.current_set()
        if d is None or s is None or not d.frames:
            self.stop()
            return
        n = len(d.frames)
        nxt = self.slider.value() + 1
        if nxt >= n:
            nxt = 0
            if self.turntable_chk.isChecked() and len(s.directions) > 1:
                next_dir = (self.dir_combo.currentIndex() + 1) % len(s.directions)
                self.dir_combo.setCurrentIndex(next_dir)
                return
        self.slider.setValue(nxt)

    def _emit_current(self) -> None:
        d = self.current_dir()
        fr = self.current_frame()
        total = len(d.frames) if d is not None else 0
        cur = self.slider.value() + 1 if total > 0 else 0
        self.frame_lbl.setText(f"{cur} / {total}")
        self.frame_changed.emit(fr, d.footprint if d is not None else None)
