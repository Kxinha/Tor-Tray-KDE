"""
Tor Tray — a system-tray-only controller for the Tor service on KDE.

No window: everything lives in the tray icon's menu. Reading state is
unprivileged; anything that changes the service or the torrc is handed to a
small root helper through pkexec, which asks for the password once and caches
it for the session (polkit auth_admin_keep).
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QProcess, QSettings, QTimer
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import (QApplication, QInputDialog, QMenu, QMessageBox,
                               QSystemTrayIcon)

from . import icons, tor

APP = "Tor Tray"

# code -> menu label, for the exit-country submenu
COUNTRIES = [
    ("us", "United States"), ("ca", "Canada"), ("gb", "United Kingdom"),
    ("de", "Germany"), ("nl", "Netherlands"), ("fr", "France"),
    ("se", "Sweden"), ("ch", "Switzerland"), ("fi", "Finland"),
    ("no", "Norway"), ("ro", "Romania"), ("lu", "Luxembourg"),
    ("es", "Spain"), ("at", "Austria"), ("cz", "Czechia"),
    ("pl", "Poland"), ("is", "Iceland"),
]

DIRTINESS = [("600", "10 minutes (default)"), ("1800", "30 minutes"),
             ("3600", "1 hour"), ("21600", "6 hours"), ("86400", "24 hours")]

STREAM = [("", "Off (default)"), ("30", "30 seconds"),
          ("60", "60 seconds"), ("120", "120 seconds")]


def helper_path() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in ("/usr/libexec/tor-tray-helper",
                 os.path.join(here, "..", "helper", "tor-tray-helper")):
        if os.path.exists(cand):
            return os.path.abspath(cand)
    return "tor-tray-helper"


class Tray(QSystemTrayIcon):
    def __init__(self) -> None:
        super().__init__()
        self.settings = QSettings("tor-tray", "tor-tray")
        self.st = tor.Status()
        self.phase = 0.0
        self._probe: QProcess | None = None
        self._priv: QProcess | None = None
        self._probe_countdown = 0

        self._build_menu()
        self.setToolTip(APP)
        self.activated.connect(self._on_activated)

        self.poll = QTimer(self)
        self.poll.timeout.connect(self.refresh)
        self.poll.start(4000)

        self.anim = QTimer(self)
        self.anim.timeout.connect(self._tick)
        self.anim.start(120)

        self.refresh()

    # ── settings helpers ────────────────────────────────────
    def style_name(self) -> str:
        s = self.settings.value("style", "onion")
        return s if s in icons.STYLES else "onion"

    # ── menu ────────────────────────────────────────────────
    def _build_menu(self) -> None:
        m = QMenu()
        self.menu = m

        self.header = QAction(APP, m)
        self.header.setEnabled(False)
        m.addAction(self.header)
        self.a_status = QAction("", m)
        self.a_status.setEnabled(False)
        m.addAction(self.a_status)
        self.a_exit = QAction("", m)
        self.a_exit.setEnabled(False)
        m.addAction(self.a_exit)

        m.addSeparator()
        self.a_newnym = QAction("New Circuit (New Identity)", m)
        self.a_newnym.triggered.connect(lambda: self._priv_call("newnym"))
        m.addAction(self.a_newnym)

        m.addSeparator()

        # Service
        svc = m.addMenu("Service")
        for label, cmd in (("Start", "start"), ("Stop", "stop"),
                           ("Restart", "restart"), ("Reload", "reload")):
            a = QAction(label, svc)
            a.triggered.connect(lambda _c=False, x=cmd: self._priv_call(x))
            svc.addAction(a)
        svc.addSeparator()
        self.a_boot = QAction("Start Tor on Boot", svc)
        self.a_boot.setCheckable(True)
        self.a_boot.triggered.connect(self._toggle_boot)
        svc.addAction(self.a_boot)

        # Exit Country
        cm = m.addMenu("Exit Country")
        self.g_country = QActionGroup(cm)
        self.g_country.setExclusive(True)
        self._country_actions = {}
        for code, label in COUNTRIES:
            a = QAction(label, cm)
            a.setCheckable(True)
            a.triggered.connect(lambda _c=False, x=code: self._set_exit("{%s}" % x))
            self.g_country.addAction(a)
            cm.addAction(a)
            self._country_actions[code] = a
        cm.addSeparator()
        a_usca = QAction("United States + Canada", cm)
        a_usca.triggered.connect(lambda: self._set_exit("{us},{ca}"))
        cm.addAction(a_usca)
        a_fast = QAction("Pin fastest exits (measure)", cm)
        a_fast.triggered.connect(self._pin_fastest)
        cm.addAction(a_fast)
        a_any = QAction("Any (clear)", cm)
        a_any.triggered.connect(lambda: self._set_exit(""))
        cm.addAction(a_any)
        a_custom = QAction("Custom…", cm)
        a_custom.triggered.connect(self._custom_exit)
        cm.addAction(a_custom)

        # Circuit lifetime (MaxCircuitDirtiness)
        dm = m.addMenu("Circuit Lifetime")
        self.g_dirty = QActionGroup(dm)
        self._dirty_actions = {}
        for val, label in DIRTINESS:
            a = QAction(label, dm)
            a.setCheckable(True)
            a.triggered.connect(lambda _c=False, x=val: self._set_key("MaxCircuitDirtiness", x))
            self.g_dirty.addAction(a)
            dm.addAction(a)
            self._dirty_actions[val] = a

        # Stream timeout (CircuitStreamTimeout)
        sm = m.addMenu("Stream Timeout")
        self.g_stream = QActionGroup(sm)
        self._stream_actions = {}
        for val, label in STREAM:
            a = QAction(label, sm)
            a.setCheckable(True)
            a.triggered.connect(lambda _c=False, x=val: self._set_key("CircuitStreamTimeout", x))
            self.g_stream.addAction(a)
            sm.addAction(a)
            self._stream_actions[val] = a

        # Exclude exit nodes
        em = m.addMenu("Exclude Exit Nodes")
        self.g_excl = QActionGroup(em)
        self._excl_actions = {}
        for val, label in (("{br}", "Brazil (BR)"), ("", "None")):
            a = QAction(label, em)
            a.setCheckable(True)
            a.triggered.connect(lambda _c=False, x=val: self._set_key("ExcludeExitNodes", x))
            self.g_excl.addAction(a)
            em.addAction(a)
            self._excl_actions[val] = a
        a_ex_custom = QAction("Custom…", em)
        a_ex_custom.triggered.connect(self._custom_exclude)
        em.addAction(a_ex_custom)

        # Strict nodes
        self.a_strict = QAction("Strict Nodes", m)
        self.a_strict.setCheckable(True)
        self.a_strict.triggered.connect(
            lambda on: self._set_key("StrictNodes", "1" if on else "0"))
        m.addAction(self.a_strict)

        m.addSeparator()

        # Appearance (icon style)
        am = m.addMenu("Appearance")
        g_style = QActionGroup(am)
        for key, label in icons.STYLES.items():
            a = QAction(label, am)
            a.setCheckable(True)
            a.setChecked(key == self.style_name())
            a.triggered.connect(lambda _c=False, x=key: self._set_style(x))
            g_style.addAction(a)
            am.addAction(a)

        self.a_autostart = QAction("Launch tray at login", m)
        self.a_autostart.setCheckable(True)
        self.a_autostart.triggered.connect(self._toggle_autostart)
        m.addAction(self.a_autostart)

        m.addSeparator()
        a_about = QAction("About", m)
        a_about.triggered.connect(self._about)
        m.addAction(a_about)
        a_quit = QAction("Quit", m)
        a_quit.triggered.connect(QApplication.quit)
        m.addAction(a_quit)

        self.setContextMenu(m)

    # ── polling / animation ─────────────────────────────────
    def refresh(self) -> None:
        self.st.active = tor.is_active()
        self.st.boot_enabled = tor.is_boot_enabled()
        self.st.config = tor.read_config()

        if self.st.active:
            self.st.socks_up = tor.socks_listening()
            if self.st.socks_up:
                self._probe_countdown -= 1
                if self._probe is None and self._probe_countdown <= 0:
                    self._start_probe()
            else:
                self.st.connected = False
        else:
            self.st.socks_up = False
            self.st.connected = False
            self.st.exit_ip = ""
            self.st.exit_country = ""
            self.st._failures = 0

        self._update_menu()
        self._update_icon()

    def _start_probe(self) -> None:
        self._probe = QProcess(self)
        self._probe.finished.connect(self._probe_done)
        argv = tor.curl_exit_argv()
        self.st.checking = True
        self._probe.start(argv[0], argv[1:])

    def _probe_done(self, code, _status) -> None:
        out = ""
        if self._probe is not None:
            out = bytes(self._probe.readAllStandardOutput()).decode(errors="replace").strip()
        self.st.checking = False
        ip = out if out.count(".") == 3 and out.replace(".", "").isdigit() else ""
        if ip:
            self.st.connected = True
            self.st.exit_ip = ip
            self.st.exit_country = tor.country_of(ip).upper()
            self.st._failures = 0
        else:
            self.st.connected = False
            self.st._failures += 1
        self._probe = None
        self._probe_countdown = 6  # ~24s between successful probes
        self._update_menu()
        self._update_icon()

    def _tick(self) -> None:
        self.phase = (self.phase + 0.045) % 1.0
        if self.st.state in ("connecting", "connected", "error"):
            self._update_icon()

    def _update_icon(self) -> None:
        self.setIcon(icons.make_icon(self.style_name(), self.st.state, self.phase))
        labels = {"off": "Off", "connecting": "Connecting…",
                  "connected": "Connected", "error": "No connection"}
        tip = f"{APP} — {labels.get(self.st.state, '')}"
        if self.st.connected and self.st.exit_ip:
            tip += f"\nExit: {self.st.exit_ip} ({self.st.exit_country})"
        self.setToolTip(tip)

    def _update_menu(self) -> None:
        dots = {"off": "○", "connecting": "◐", "connected": "●", "error": "✕"}
        labels = {"off": "Off", "connecting": "Connecting…",
                  "connected": "Connected", "error": "No connection"}
        self.a_status.setText(f"{dots.get(self.st.state,'○')}  {labels.get(self.st.state,'')}")
        if self.st.connected and self.st.exit_ip:
            self.a_exit.setText(f"Exit: {self.st.exit_ip} ({self.st.exit_country})")
            self.a_exit.setVisible(True)
        else:
            self.a_exit.setVisible(False)

        self.a_newnym.setEnabled(self.st.active)
        self.a_boot.setChecked(self.st.boot_enabled)
        self.a_autostart.setChecked(self._autostart_enabled())

        cfg = self.st.config
        exit_v = cfg.get("ExitNodes", "")
        for code, a in self._country_actions.items():
            a.setChecked(exit_v == "{%s}" % code)

        dirty = cfg.get("MaxCircuitDirtiness", "")
        for val, a in self._dirty_actions.items():
            a.setChecked(val == dirty)

        stream = cfg.get("CircuitStreamTimeout", "")
        for val, a in self._stream_actions.items():
            a.setChecked(val == stream)

        excl = cfg.get("ExcludeExitNodes", "")
        for val, a in self._excl_actions.items():
            a.setChecked(val == excl)

        self.a_strict.setChecked(cfg.get("StrictNodes", "") == "1")

    # ── actions ─────────────────────────────────────────────
    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.MiddleClick):
            self.contextMenu().popup(self.geometry().bottomLeft())

    def _set_style(self, key: str) -> None:
        self.settings.setValue("style", key)
        self._update_icon()

    def _set_exit(self, value: str) -> None:
        self._apply({"ExitNodes": value})

    def _set_key(self, key: str, value: str) -> None:
        self._apply({key: value})

    def _custom_exit(self) -> None:
        cur = self.st.config.get("ExitNodes", "")
        text, ok = QInputDialog.getText(
            None, APP, "ExitNodes (e.g. {de} or $FINGERPRINT,$FINGERPRINT):", text=cur)
        if ok:
            self._apply({"ExitNodes": text.strip()})

    def _custom_exclude(self) -> None:
        cur = self.st.config.get("ExcludeExitNodes", "")
        text, ok = QInputDialog.getText(
            None, APP, "ExcludeExitNodes (e.g. {br},{ru}):", text=cur)
        if ok:
            self._apply({"ExcludeExitNodes": text.strip()})

    def _apply(self, changes: dict) -> None:
        cfg = dict(self.st.config)
        cfg.update(changes)
        args = ["apply"]
        for k in tor.MANAGED_KEYS:
            args.append(f"{k}={cfg.get(k, '')}")
        self._priv_call(*args)

    def _pin_fastest(self) -> None:
        self.showMessage(APP, "Measuring exit latency… this takes a moment.",
                         QSystemTrayIcon.Information, 4000)
        self._priv_call("fastest")

    def _toggle_boot(self, on: bool) -> None:
        self._priv_call("enable" if on else "disable")

    # ── autostart of the tray (per-user, no root) ───────────
    @staticmethod
    def _autostart_enabled() -> bool:
        r = tor._run(["systemctl", "--user", "is-enabled", "tor-tray.service"], timeout=4)
        return bool(r and r.stdout.strip().startswith("enabled"))

    def _toggle_autostart(self, on: bool) -> None:
        tor._run(["systemctl", "--user", "enable" if on else "disable",
                  "tor-tray.service"], timeout=6)

    # ── privileged helper via pkexec ────────────────────────
    def _priv_call(self, *args) -> None:
        if self._priv is not None:
            return
        self._priv = QProcess(self)
        self._priv.finished.connect(lambda code, _s: self._priv_done(code))
        self._priv.start("pkexec", [helper_path(), *args])

    def _priv_done(self, code) -> None:
        err = ""
        if self._priv is not None:
            err = bytes(self._priv.readAllStandardError()).decode(errors="replace").strip()
        self._priv = None
        if code != 0 and code != 126:  # 126 = user dismissed the pkexec prompt
            self.showMessage(APP, err or f"Action failed (exit {code}).",
                             QSystemTrayIcon.Critical, 6000)
        self._probe_countdown = 0
        QTimer.singleShot(1200, self.refresh)

    def _about(self) -> None:
        box = QMessageBox()
        box.setWindowTitle(APP)
        box.setIcon(QMessageBox.Information)
        box.setText(
            "<b>Tor Tray</b><br>"
            "A tray-only controller for the Tor service on KDE.<br><br>"
            "It reads the running service and the torrc and lets you change "
            "the exit country, circuit lifetime, exit/exclude nodes, strict "
            "nodes and stream timeout — applied through a root helper.<br><br>"
            "Not affiliated with the Tor Project.")
        box.exec()


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("tor-tray")
    if not QSystemTrayIcon.isSystemTrayAvailable():
        sys.stderr.write("No system tray available.\n")
        return 1
    tray = Tray()
    tray.show()
    return app.exec()
