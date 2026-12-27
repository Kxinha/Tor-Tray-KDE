# Copyright (C) 2026 Kxinha. This credit must be kept, see the end of LICENSE.
# SPDX-License-Identifier: GPL-3.0-or-later

import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
app = QApplication(["gen"])
from tortray import icons
here = os.path.dirname(__file__)
for size in (48, 64, 128, 256):
    pm = icons._render("onion", "connected", 0.0, "semantic", size)
    pm.save(os.path.join(here, f"tor-tray-{size}.png"))
    print("wrote", f"tor-tray-{size}.png")
