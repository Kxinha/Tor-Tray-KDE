"""
Tray icons drawn at runtime with QPainter.

Everything is vector in a normalized 100x100 space, scaled to whatever the tray
asks for, so the icon is crisp at 22px on the panel and still crisp at 128px in
a notification without shipping a single image file.

Four styles the user can pick from, four states, and each state animates:
    off         static, dimmed
    connecting  a sweep rotates around the mark
    connected   the mark breathes (gentle pulse)
    error       a slow red blink

The onion/rings motif is an original stylization of onion routing; it is not the
Tor Project trademark.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap

SIZES = (22, 32, 48, 64, 128)

# key -> label shown in the menu
STYLES = {
    "onion":  "Onion (rings)",
    "shield": "Shield",
    "dot":    "Dot",
    "bars":   "Signal bars",
}

# semantic colours per state
C_OFF = QColor("#8a8a92")
C_CONNECTING = QColor("#ffb020")
C_CONNECTED = QColor("#3ddc84")
C_ERROR = QColor("#ff453a")
C_DIM = QColor(255, 255, 255, 40)
C_SHADOW = QColor(0, 0, 0, 140)


def state_color(state: str) -> QColor:
    return {
        "off": C_OFF,
        "connecting": C_CONNECTING,
        "connected": C_CONNECTED,
        "error": C_ERROR,
    }.get(state, C_OFF)


def _pulse(phase: float, lo: float = 0.55) -> float:
    """lo..1 breathing."""
    return lo + (1 - lo) * (0.5 + 0.5 * math.cos(phase * 2 * math.pi))


def _pen(p: QPainter, color: QColor, width: float, cap=Qt.RoundCap) -> None:
    pen = QPen(color, width)
    pen.setCapStyle(cap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)


def _sweep(p: QPainter, color: QColor, phase: float, radius: float, width: float) -> None:
    """A rotating 90-degree arc used as the 'busy' indicator."""
    _pen(p, color, width)
    rect = QRectF(50 - radius, 50 - radius, radius * 2, radius * 2)
    start = int((-phase * 360) * 16)
    p.drawArc(rect, start, 90 * 16)


# ── styles ──────────────────────────────────────────────────

def _draw_onion(p: QPainter, color: QColor, state: str, phase: float) -> None:
    # three concentric rings + a node in the middle
    glow = _pulse(phase) if state == "connected" else 1.0
    for i, r in enumerate((40, 28, 16)):
        c = QColor(color)
        c.setAlpha(150 if state == "off" else 210 - i * 20)
        _pen(p, c, 6.5)
        p.drawEllipse(QPointF(50, 50), r, r)
    node = QColor(color)
    node.setAlpha(int(255 * glow))
    p.setPen(Qt.NoPen)
    p.setBrush(node)
    p.drawEllipse(QPointF(50, 50), 7.5, 7.5)


def _draw_shield(p: QPainter, color: QColor, state: str, phase: float) -> None:
    path = QPainterPath(QPointF(50, 10))
    path.lineTo(84, 24)
    path.lineTo(84, 54)
    path.quadTo(84, 82, 50, 92)
    path.quadTo(16, 82, 16, 54)
    path.lineTo(16, 24)
    path.closeSubpath()
    c = QColor(color)
    c.setAlpha(150 if state == "off" else 235)
    _pen(p, c, 7)
    p.drawPath(path)
    # inner check / node
    glow = _pulse(phase) if state == "connected" else 1.0
    node = QColor(color)
    node.setAlpha(int(255 * glow))
    _pen(p, node, 8)
    p.drawLine(QPointF(38, 52), QPointF(47, 62))
    p.drawLine(QPointF(47, 62), QPointF(64, 40))


def _draw_dot(p: QPainter, color: QColor, state: str, phase: float) -> None:
    ring = QColor(color)
    ring.setAlpha(150 if state == "off" else 220)
    _pen(p, ring, 8)
    p.drawEllipse(QPointF(50, 50), 34, 34)
    glow = _pulse(phase, lo=0.35) if state == "connected" else 1.0
    fill = QColor(color)
    fill.setAlpha(int(255 * glow))
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawEllipse(QPointF(50, 50), 18, 18)


def _draw_bars(p: QPainter, color: QColor, state: str, phase: float) -> None:
    heights = (28, 46, 64)
    xs = (28, 50, 72)
    p.setPen(Qt.NoPen)
    for i, (x, h) in enumerate(zip(xs, heights)):
        c = QColor(color)
        if state == "connected":
            c.setAlpha(int(255 * _pulse(phase - i * 0.15)))
        else:
            c.setAlpha(150 if state == "off" else 230)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(x - 8, 84 - h, 16, h), 5, 5)


_DRAW = {
    "onion": _draw_onion,
    "shield": _draw_shield,
    "dot": _draw_dot,
    "bars": _draw_bars,
}


def _render(style: str, state: str, phase: float, size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.scale(size / 100.0, size / 100.0)

    color = state_color(state)
    if state == "error":
        # slow blink between full and dim red
        blink = _pulse(phase, lo=0.3)
        color = QColor(color)
        color.setAlpha(int(255 * blink))

    _DRAW.get(style, _draw_onion)(p, color, state, phase)

    if state == "connecting":
        _sweep(p, QColor("#ffffff"), phase, radius=46, width=7)

    p.end()
    return pm


def make_icon(style: str, state: str, phase: float = 0.0) -> QIcon:
    icon = QIcon()
    for s in SIZES:
        icon.addPixmap(_render(style, state, phase, s))
    return icon
