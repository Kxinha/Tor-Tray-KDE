# Copyright (C) 2026 Kxinha. This credit must be kept, see the end of LICENSE.
# SPDX-License-Identifier: GPL-3.0-or-later

"""
Tray icons drawn at runtime with QPainter.

Everything is vector in a normalized 100x100 space, scaled to whatever the tray
asks for, so the icon is crisp at 22px on the panel and still crisp at 128px in
a notification without shipping a single image file.

Seven styles, nine colour schemes, and an animation per state:
    off         static, dimmed
    connecting  a dot orbits the mark (busy)
    connected   a ring emanates outward (a healthy pulse)
    error       the mark blinks red

With a fixed colour scheme the mark keeps that colour and a small corner dot
carries the state colour, so the state stays readable at any accent.

The onion / rings motif is an original stylization of onion routing; it is not
the Tor Project trademark.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

SIZES = (22, 32, 48, 64, 128)

# key -> label shown in the menu
STYLES = {
    "onion":  "Onion (rings)",
    "pulse":  "Pulse",
    "shield": "Shield",
    "lock":   "Lock",
    "globe":  "Globe",
    "bars":   "Signal bars",
    "dot":    "Dot",
}

# key -> (label, accent hex or None for status colours)
SCHEMES = {
    "semantic": ("Status colours (green / amber / red)", None),
    "violet":   ("Violet", "#a45cff"),
    "cyan":     ("Cyan", "#22d3ee"),
    "blue":     ("Blue", "#4a9eff"),
    "green":    ("Green", "#3ddc84"),
    "amber":    ("Amber", "#ffb020"),
    "magenta":  ("Magenta", "#ff5ecb"),
    "white":    ("White", "#e6e6ea"),
    "mono":     ("Monochrome", "#c7c7cc"),
}

C_OFF = QColor("#8a8a92")
C_CONNECTING = QColor("#ffb020")
C_CONNECTED = QColor("#3ddc84")
C_ERROR = QColor("#ff453a")


def state_color(state: str) -> QColor:
    return {
        "off": C_OFF,
        "connecting": C_CONNECTING,
        "connected": C_CONNECTED,
        "error": C_ERROR,
    }.get(state, C_OFF)


def scheme_accent(scheme: str) -> str | None:
    return SCHEMES.get(scheme, SCHEMES["semantic"])[1]


def _pulse(phase: float, lo: float = 0.5) -> float:
    return lo + (1 - lo) * (0.5 + 0.5 * math.cos(phase * 2 * math.pi))


def _pen(p: QPainter, color: QColor, width: float) -> None:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)


# ── style shapes (draw the mark in `color`) ─────────────────

def _s_onion(p, color, phase):
    for i, r in enumerate((46, 32, 18)):
        c = QColor(color)
        c.setAlpha(min(255, color.alpha()) - i * 25)
        _pen(p, c, 7)
        p.drawEllipse(QPointF(50, 50), r, r)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawEllipse(QPointF(50, 50), 9, 9)


def _s_pulse(p, color, phase):
    _pen(p, color, 7)
    p.drawEllipse(QPointF(50, 50), 37, 37)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawEllipse(QPointF(50, 50), 15, 15)


def _s_shield(p, color, phase):
    path = QPainterPath(QPointF(50, 7))
    path.lineTo(90, 22)
    path.lineTo(90, 56)
    path.quadTo(90, 88, 50, 95)
    path.quadTo(10, 88, 10, 56)
    path.lineTo(10, 22)
    path.closeSubpath()
    _pen(p, color, 7.5)
    p.drawPath(path)
    _pen(p, color, 9)
    p.drawLine(QPointF(35, 52), QPointF(46, 65))
    p.drawLine(QPointF(46, 65), QPointF(68, 36))


def _s_lock(p, color, phase):
    _pen(p, color, 7.5)
    # shackle
    p.drawArc(QRectF(31, 14, 38, 42), 0, 180 * 16)
    p.drawLine(QPointF(31, 34), QPointF(31, 52))
    p.drawLine(QPointF(69, 34), QPointF(69, 52))
    # body
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(22, 50, 56, 44), 9, 9)
    # keyhole
    hole = QColor(0, 0, 0, 150)
    p.setBrush(hole)
    p.drawEllipse(QPointF(50, 67), 6, 6)
    p.drawRoundedRect(QRectF(47, 67, 6, 16), 2.5, 2.5)


def _s_globe(p, color, phase):
    _pen(p, color, 6.5)
    p.drawEllipse(QPointF(50, 50), 44, 44)
    p.drawLine(QPointF(6, 50), QPointF(94, 50))
    p.drawArc(QRectF(24, 6, 52, 88), 0, 360 * 16)   # vertical meridian
    p.drawArc(QRectF(6, 24, 88, 52), 0, 360 * 16)   # curved latitude


def _s_bars(p, color, phase):
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    for x, h in ((26, 36), (50, 56), (74, 76)):
        p.drawRoundedRect(QRectF(x - 9, 90 - h, 18, h), 5, 5)


def _s_dot(p, color, phase):
    _pen(p, color, 8.5)
    p.drawEllipse(QPointF(50, 50), 41, 41)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawEllipse(QPointF(50, 50), 21, 21)


_DRAW = {
    "onion": _s_onion, "pulse": _s_pulse, "shield": _s_shield, "lock": _s_lock,
    "globe": _s_globe, "bars": _s_bars, "dot": _s_dot,
}


# ── animations layered on top ───────────────────────────────

def _orbit(p, color, phase):
    """A dot orbiting the mark with a short fading trail — the busy state."""
    r = 41
    n = 6
    for k in range(n):
        a = (phase - k * 0.035) * 2 * math.pi
        c = QColor(color)
        c.setAlpha(int(220 * (1 - k / n)))
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        rad = 7.5 * (1 - k / (n * 1.6))
        p.drawEllipse(QPointF(50 + r * math.cos(a), 50 + r * math.sin(a)), rad, rad)


def _emanate(p, color, phase):
    """A ring growing outward and fading — the healthy connected pulse."""
    t = phase
    rr = 34 + 13 * t
    c = QColor(color)
    c.setAlpha(int(130 * (1 - t)))
    _pen(p, c, 5)
    p.drawEllipse(QPointF(50, 50), rr, rr)


def _corner_dot(p, color):
    p.setPen(QPen(QColor(0, 0, 0, 160), 3))
    p.setBrush(color)
    p.drawEllipse(QPointF(77, 77), 14, 14)


# ── compose ─────────────────────────────────────────────────

def _render(style: str, state: str, phase: float, scheme: str, size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.scale(size / 100.0, size / 100.0)

    accent = scheme_accent(scheme)
    base = QColor(accent) if accent else state_color(state)

    mark = QColor(base)
    if state == "off":
        mark.setAlpha(95)
    elif state == "error":
        mark.setAlpha(int(255 * _pulse(phase, 0.3)))
    elif state == "connecting":
        mark.setAlpha(200)
    else:
        mark.setAlpha(255)

    if state == "connected":
        _emanate(p, base, phase)
    _DRAW.get(style, _s_onion)(p, mark, phase)
    if state == "connecting":
        _orbit(p, base if accent else QColor("#ffffff"), phase)
    if accent is not None:
        _corner_dot(p, state_color(state))

    p.end()
    return pm


def make_icon(style: str, state: str, phase: float = 0.0, scheme: str = "semantic") -> QIcon:
    icon = QIcon()
    for s in SIZES:
        icon.addPixmap(_render(style, state, phase, scheme, s))
    return icon
