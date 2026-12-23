"""The drawn pieces: figures, the charge meter and the cell chart."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from PyQt6.QtCore import QEvent, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPalette
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ..i18n import number, t


@dataclass(frozen=True)
class Colors:
    above: str
    below: str
    good: str
    warning: str
    critical: str


LIGHT = Colors("#257de0", "#ec4647", "#0aac23", "#fbb315", "#dc3c3d")
DARK = Colors("#338ced", "#eb6263", "#0aac23", "#fbb315", "#dc3c3d")


def colors(widget: QWidget) -> Colors:
    """The set selected for the desktop's current light or dark theme."""
    return DARK if widget.palette().color(QPalette.ColorRole.Window).lightness() < 128 else LIGHT


def muted(widget: QWidget) -> QColor:
    """The secondary text colour: the text, partly faded into the window."""
    text = widget.palette().color(QPalette.ColorRole.WindowText)
    back = widget.palette().color(QPalette.ColorRole.Window)
    return QColor(*(round(0.68 * a + 0.32 * b) for a, b in zip(
        text.getRgb()[:3], back.getRgb()[:3], strict=True)))


def scaled(font: QFont, factor: float, bold: bool = False) -> QFont:
    font = QFont(font)
    font.setPointSizeF(font.pointSizeF() * factor)
    if bold:
        font.setWeight(QFont.Weight.DemiBold)
    return font


class MutedLabel(QLabel):
    """Secondary text that follows the theme."""

    def __init__(self, text: str = "", wrap: bool = False):
        super().__init__(text)
        self.setWordWrap(wrap)
        self._recolor()

    def _recolor(self) -> None:
        self.setStyleSheet(f"color: {muted(self.parentWidget() or self.window()).name()}")

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ApplicationPaletteChange:
            self.setStyleSheet("")
            self._recolor()


class Figure(QWidget):
    """A small label over a number."""

    def __init__(self, label: str, size: float = 1.35):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        self._label = MutedLabel(label)
        self._value = QLabel("–")
        self._value.setFont(scaled(self.font(), size, bold=True))
        self._value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self._label)
        layout.addWidget(self._value)

    def set(self, value: str, label: str | None = None) -> None:
        self._value.setText(value)
        if label is not None:
            self._label.setText(label)


class Card(QFrame):
    def __init__(self, title: str = ""):
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setAutoFillBackground(True)
        self.setBackgroundRole(QPalette.ColorRole.Base)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 14, 18, 16)
        self.body.setSpacing(10)
        if title:
            heading = QLabel(title)
            heading.setFont(scaled(self.font(), 1.1, bold=True))
            self.body.addWidget(heading)


class ChargeMeter(QWidget):
    """A thin bar filled to the state of charge."""

    def __init__(self) -> None:
        super().__init__()
        self._percent: float | None = None
        self.setFixedHeight(10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set(self, percent: float | None) -> None:
        self._percent = percent
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(self.rect())
        groove = self.palette().color(QPalette.ColorRole.WindowText)
        groove.setAlpha(34)
        outline = QPainterPath()
        outline.addRoundedRect(track, 5, 5)
        painter.fillPath(outline, groove)
        if self._percent:
            painter.setClipPath(outline)
            track.setWidth(track.width() * self._percent / 100)
            painter.fillRect(track, QColor(colors(self).above))


class CellChart(QWidget):
    """Each cell's distance from the average, in millivolts.

    Bars start at the average, not at zero volts: cells sit within a few
    millivolts of one another, which a bar of the whole voltage cannot show.
    """

    TOP, BOTTOM, LEFT = 22, 22, 46

    def __init__(self) -> None:
        super().__init__()
        self._cells: list[tuple[int, float]] = []
        self._limit = 5.0
        self.setMouseTracking(True)
        self.setMinimumHeight(190)

    def sizeHint(self) -> QSize:
        return QSize(640, 210)

    def set(self, cells: list[tuple[int, float]]) -> None:
        self._cells = cells
        if cells:
            worst = max(abs(d) for _, d in self._deviations())
            self._limit = next(
                (s for s in (5, 10, 20, 50, 100, 200, 500, 1000) if s >= worst), 5000
            )
        self.update()

    def _deviations(self) -> list[tuple[int, float]]:
        average = sum(v for _, v in self._cells) / len(self._cells)
        return [(n, 1000 * (v - average)) for n, v in self._cells]

    def _slot(self) -> float:
        return (self.width() - self.LEFT) / len(self._cells)

    def paintEvent(self, _event) -> None:
        if not self._cells:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(scaled(self.font(), 0.88))
        ink, faint, tone = self.palette().color(QPalette.ColorRole.WindowText), muted(self), colors(self)
        middle = self.TOP + (self.height() - self.TOP - self.BOTTOM) / 2
        reach = middle - self.TOP
        grid = QColor(ink)
        for value in (self._limit, 0, -self._limit):
            y = middle - reach * value / self._limit
            grid.setAlpha(90 if value == 0 else 30)
            painter.setPen(grid)
            painter.drawLine(self.LEFT, round(y), self.width(), round(y))
            painter.setPen(faint)
            painter.drawText(
                QRectF(0, y - 9, self.LEFT - 8, 18),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                number(value, "" if value else "mV", signed=True),
            )
        slot = self._slot()
        bar = min(24.0, slot * 0.6)
        volts = [v for _, v in self._cells]
        for i, (cell, deviation) in enumerate(self._deviations()):
            center = self.LEFT + slot * (i + 0.5)
            length = reach * deviation / self._limit
            shape = QPainterPath()
            if abs(length) >= 1:
                radius = min(4.0, abs(length))
                box = QRectF(center - bar / 2, middle - max(length, 0), bar, abs(length))
                shape.addRoundedRect(box, radius, radius)
                square = QRectF(box)  # keep the end on the baseline square
                square.setHeight(box.height() / 2)
                if length > 0:
                    square.moveBottom(box.bottom())
                shape.addRect(square)
                shape.setFillRule(Qt.FillRule.WindingFill)
                painter.fillPath(shape.simplified(), QColor(tone.above if length > 0 else tone.below))
            painter.setPen(faint)
            below = QRectF(center - slot / 2, self.height() - self.BOTTOM + 3, slot, 18)
            painter.drawText(below, Qt.AlignmentFlag.AlignCenter, str(cell))
            # only the first of equals is labelled; the figures below mark them all
            extremes = (volts.index(max(volts)), volts.index(min(volts)))
            if i in extremes and max(volts) != min(volts):
                painter.setPen(ink)
                y = middle - length - 19 if length > 0 else middle - length + 2
                painter.drawText(
                    QRectF(center - 40, y, 80, 18), Qt.AlignmentFlag.AlignCenter,
                    number(deviation, "", 1, signed=True),
                )

    def mouseMoveEvent(self, event) -> None:
        i = int((event.position().x() - self.LEFT) // self._slot()) if self._cells else -1
        if 0 <= i < len(self._cells):
            cell, volts = self._cells[i]
            text = f"{t('Cell {n}', n=cell)}\n{number(volts, 'V', 3)}"
            text += f"\n{number(self._deviations()[i][1], 'mV', 1, signed=True)}"
            QToolTip.showText(event.globalPosition().toPoint(), text, self)
        else:
            QToolTip.hideText()


class Pairs(QWidget):
    """Names on the left, values on the right."""

    def __init__(self) -> None:
        super().__init__()
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(18)
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(0, 1)
        self._rows: list[tuple[QLabel, QLabel]] = []

    def set(self, rows: list[tuple[str, str]]) -> None:
        while len(self._rows) < len(rows):
            name, value = MutedLabel(), QLabel()
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row = len(self._rows)
            self._grid.addWidget(name, row, 0)
            self._grid.addWidget(value, row, 1)
            self._rows.append((name, value))
        for i, (name, value) in enumerate(self._rows):
            name.setVisible(i < len(rows))
            value.setVisible(i < len(rows))
            if i < len(rows):
                name.setText(rows[i][0])
                value.setText(rows[i][1])


class Alert(QLabel):
    """A state said with an icon, words and a colour, never colour alone."""

    ICONS: ClassVar = {"good": "✓", "warning": "⚠", "critical": "✖"}

    def set(self, level: str, text: str) -> None:
        tone = getattr(colors(self), level)
        self.setTextFormat(Qt.TextFormat.RichText)
        escaped = text.replace("&", "&amp;").replace("<", "&lt;")
        self.setText(f'<span style="color:{tone}">{self.ICONS[level]}</span>&nbsp; {escaped}')
