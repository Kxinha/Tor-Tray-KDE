# Copyright (C) 2026 Kxinha. This credit must be kept, see the end of LICENSE.
# SPDX-License-Identifier: GPL-3.0-or-later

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
from PySide6.QtGui import QAction, QActionGroup, QCursor
from PySide6.QtWidgets import (QApplication, QInputDialog, QMenu, QMessageBox,
                               QSystemTrayIcon)

from . import __version__, icons, selfupdate, tor, updater

APP = "Tor Tray"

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
        self._notify_probe = False

        # off by default: the check is a request that does not go through Tor
        self.updater = updater.Updater(
            self, name=APP, package="tor-tray-kde", launcher="/usr/bin/tor-tray",
            version=__version__, github="Kxinha/Tor-Tray-KDE",
            gitlab="kxinha/Tor-Tray-KDE", tray=self, auto=False,
            overwrite="*tor-tray*,*tortray*")
        self._build_menu()
        self.activated.connect(self._on_activated)

        self.poll = QTimer(self)
        self.poll.timeout.connect(self.refresh)
        self.poll.start(4000)
        self.anim = QTimer(self)
        self.anim.timeout.connect(self._tick)
        self.anim.start(120)

        self.refresh()

    # ── settings ────────────────────────────────────────────
    def style_name(self) -> str:
        s = self.settings.value("style", "onion")
        return s if s in icons.STYLES else "onion"

    def scheme(self) -> str:
        s = self.settings.value("scheme", "semantic")
        return s if s in icons.SCHEMES else "semantic"

    # ── menu ────────────────────────────────────────────────
    def _act(self, menu, label, tip, slot, checkable=False):
        a = QAction(label, menu)
        if tip:
            a.setToolTip(tip)
        if checkable:
            a.setCheckable(True)
        if slot is not None:
            a.triggered.connect(slot)
        menu.addAction(a)
        return a

    def _build_menu(self) -> None:
        m = QMenu()
        m.setToolTipsVisible(True)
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
        self.a_proxy = QAction("", m)
        self.a_proxy.setEnabled(False)
        m.addAction(self.a_proxy)

        m.addSeparator()
        self.a_copyproxy = self._act(
            m, "Copy Proxy URL",
            "Copy the SOCKS5 proxy address (e.g. socks5://127.0.0.1:9050).",
            self._copy_proxy)
        self.a_newnym = self._act(
            m, "New Circuit (New Identity)",
            "Switch to a fresh Tor path and a new exit IP now.",
            lambda: self._priv_call("newnym"))
        self.a_test = self._act(
            m, "Test Connection",
            "Check right now whether traffic actually goes through Tor.",
            self._test_connection)
        self.a_copyip = self._act(
            m, "Copy Exit IP",
            "Copy the current exit IP to the clipboard.", self._copy_ip)

        m.addSeparator()

        svc = m.addMenu("Service")
        svc.setToolTipsVisible(True)
        svc.menuAction().setToolTip("Start, stop or reload the Tor service.")
        self._act(svc, "Start", "Start the Tor service.",
                  lambda: self._priv_call("start"))
        self._act(svc, "Stop", "Stop the Tor service.",
                  lambda: self._priv_call("stop"))
        self._act(svc, "Restart", "Fully restart Tor (new process).",
                  lambda: self._priv_call("restart"))
        self._act(svc, "Reload", "Re-read the config without dropping circuits.",
                  lambda: self._priv_call("reload"))
        svc.addSeparator()
        self.a_boot = self._act(
            svc, "Start Tor on Boot",
            "Enable or disable the Tor service at system startup.",
            self._toggle_boot, checkable=True)

        # Exit country
        cm = m.addMenu("Exit Country")
        cm.setToolTipsVisible(True)
        cm.menuAction().setToolTip("Force the last hop (exit) into a country — ExitNodes.")
        self.g_country = QActionGroup(cm)
        self._country_actions = {}
        for code, label in COUNTRIES:
            a = self._act(cm, label, f"Exit through {label} (ExitNodes {{{code}}}).",
                          lambda _c=False, x=code: self._set("ExitNodes", "{%s}" % x),
                          checkable=True)
            self.g_country.addAction(a)
            self._country_actions[code] = a
        cm.addSeparator()
        self._act(cm, "United States + Canada", "Prefer exits in the US or Canada.",
                  lambda: self._set("ExitNodes", "{us},{ca}"))
        self._act(cm, "Pin fastest exits (measure)",
                  "Measure nearby exit relays and pin the quickest by fingerprint.",
                  self._pin_fastest)
        self._act(cm, "Any (clear)", "Remove the exit restriction (any country).",
                  lambda: self._set("ExitNodes", ""))
        self._act(cm, "Custom…", "Set ExitNodes by hand (countries or $fingerprints).",
                  self._custom("ExitNodes"))

        # Entry country
        enm = m.addMenu("Entry Country")
        enm.setToolTipsVisible(True)
        enm.menuAction().setToolTip("Force the first hop (guard) into a country — EntryNodes.")
        self.g_entry = QActionGroup(enm)
        self._entry_actions = {}
        for code, label in COUNTRIES:
            a = self._act(enm, label, f"Enter through {label} (EntryNodes {{{code}}}).",
                          lambda _c=False, x=code: self._set("EntryNodes", "{%s}" % x),
                          checkable=True)
            self.g_entry.addAction(a)
            self._entry_actions[code] = a
        enm.addSeparator()
        self._act(enm, "Any (clear)", "Remove the entry restriction (default guards).",
                  lambda: self._set("EntryNodes", ""))
        self._act(enm, "Custom…", "Set EntryNodes by hand.", self._custom("EntryNodes"))

        # Circuit lifetime
        dm = m.addMenu("Circuit Lifetime")
        dm.setToolTipsVisible(True)
        dm.menuAction().setToolTip("How long Tor keeps a path before rotating — MaxCircuitDirtiness.")
        self.g_dirty = QActionGroup(dm)
        self._dirty_actions = {}
        for val, label in DIRTINESS:
            a = self._act(dm, label, "Longer = the same exit IP sticks around longer.",
                          lambda _c=False, x=val: self._set("MaxCircuitDirtiness", x),
                          checkable=True)
            self.g_dirty.addAction(a)
            self._dirty_actions[val] = a

        # Stream timeout
        sm = m.addMenu("Stream Timeout")
        sm.setToolTipsVisible(True)
        sm.menuAction().setToolTip("Drop a slow stream and try a new circuit — CircuitStreamTimeout.")
        self.g_stream = QActionGroup(sm)
        self._stream_actions = {}
        for val, label in STREAM:
            a = self._act(sm, label, "Lower = give up sooner on a stalled connection.",
                          lambda _c=False, x=val: self._set("CircuitStreamTimeout", x),
                          checkable=True)
            self.g_stream.addAction(a)
            self._stream_actions[val] = a

        # Exclude exit nodes
        em = m.addMenu("Exclude Exit Nodes")
        em.setToolTipsVisible(True)
        em.menuAction().setToolTip("Never exit through these — ExcludeExitNodes.")
        self.g_excl = QActionGroup(em)
        self._excl_actions = {}
        for val, label in (("{br}", "Brazil (BR)"), ("", "None")):
            a = self._act(em, label, "Countries or $fingerprints to avoid as the exit.",
                          lambda _c=False, x=val: self._set("ExcludeExitNodes", x),
                          checkable=True)
            self.g_excl.addAction(a)
            self._excl_actions[val] = a
        self._act(em, "Custom…", "Set ExcludeExitNodes by hand.",
                  self._custom("ExcludeExitNodes"))

        # Exclude all nodes
        xm = m.addMenu("Exclude Nodes (all hops)")
        xm.setToolTipsVisible(True)
        xm.menuAction().setToolTip("Never use these at any position — ExcludeNodes.")
        self.g_xnodes = QActionGroup(xm)
        self._xnodes_actions = {}
        for val, label in (("{br}", "Brazil (BR)"), ("", "None")):
            a = self._act(xm, label, "Countries or $fingerprints to avoid everywhere.",
                          lambda _c=False, x=val: self._set("ExcludeNodes", x),
                          checkable=True)
            self.g_xnodes.addAction(a)
            self._xnodes_actions[val] = a
        self._act(xm, "Custom…", "Set ExcludeNodes by hand.", self._custom("ExcludeNodes"))

        self.a_strict = self._act(
            m, "Strict Nodes",
            "Treat the exclude lists as hard rules, even if it breaks connectivity — StrictNodes.",
            lambda on: self._set("StrictNodes", "1" if on else "0"), checkable=True)
        self.a_ipv6 = self._act(
            m, "Use IPv6",
            "Let Tor reach relays over IPv6 too — ClientUseIPv6.",
            lambda on: self._set("ClientUseIPv6", "1" if on else "0"), checkable=True)

        m.addSeparator()

        am = m.addMenu("Appearance")
        am.setToolTipsVisible(True)
        stm = am.addMenu("Icon style")
        g_style = QActionGroup(stm)
        for key, label in icons.STYLES.items():
            a = self._act(stm, label, "Tray icon shape.",
                          lambda _c=False, x=key: self._set_style(x), checkable=True)
            a.setChecked(key == self.style_name())
            g_style.addAction(a)
        com = am.addMenu("Colour")
        g_scheme = QActionGroup(com)
        for key, (label, _accent) in icons.SCHEMES.items():
            a = self._act(com, label, "Tray icon colours.",
                          lambda _c=False, x=key: self._set_scheme(x), checkable=True)
            a.setChecked(key == self.scheme())
            g_scheme.addAction(a)

        self.a_autostart = self._act(
            m, "Launch tray at login",
            "Start this tray automatically when you log in.",
            self._toggle_autostart, checkable=True)

        m.addSeparator()
        self._act(m, "Copy Diagnostics",
                  "Copy status and settings to the clipboard for troubleshooting.",
                  self._copy_diag)
        self.updater.add_to(m)
        self._act(m, "About", "What this app is.", self._about)
        self._act(m, "Quit", "Close the tray icon.", QApplication.quit)

        self.setContextMenu(m)

    # ── polling / animation ─────────────────────────────────
    def refresh(self) -> None:
        self.st.active = tor.is_active()
        self.st.boot_enabled = tor.is_boot_enabled()
        self.st.config = tor.read_config()

        if self.st.active:
            self.st.socks_up = tor.socks_listening()
            if self.st.socks_up and self._probe is None:
                self._probe_countdown -= 1
                if self._probe_countdown <= 0:
                    self._start_probe()
            elif not self.st.socks_up:
                self.st.connected = False
        else:
            self.st.socks_up = self.st.connected = False
            self.st.exit_ip = self.st.exit_country = ""
            self.st._failures = 0

        self._update_menu()
        self._update_icon()

    def _start_probe(self) -> None:
        self._probe = QProcess(self)
        self._probe.finished.connect(self._probe_done)
        self.st.checking = True
        argv = tor.curl_exit_argv()
        self._probe.start(argv[0], argv[1:])

    def _probe_done(self, _code, _status) -> None:
        out = ""
        if self._probe is not None:
            out = bytes(self._probe.readAllStandardOutput()).decode(errors="replace")
        self._probe = None
        self.st.checking = False
        ip = tor.parse_exit_ip(out)
        if ip:
            self.st.connected = True
            self.st.exit_ip = ip
            self.st.exit_country = tor.country_of(ip).upper()
            self.st._failures = 0
        else:
            self.st._failures += 1
            # sticky: one blip does not flip us to "disconnected"
            if self.st._failures >= 2:
                self.st.connected = False
                self.st.exit_ip = self.st.exit_country = ""
        # re-probe sooner while unsettled, lazily once connected
        self._probe_countdown = 6 if self.st.connected else 3
        if self._notify_probe:
            self._notify_probe = False
            if self.st.connected:
                self.showMessage(APP, f"On Tor — exit {self.st.exit_ip} "
                                 f"({self.st.exit_country}).",
                                 QSystemTrayIcon.Information, 5000)
            else:
                self.showMessage(APP, "Not reaching the internet through Tor yet.",
                                 QSystemTrayIcon.Warning, 5000)
        self._update_menu()
        self._update_icon()

    def _tick(self) -> None:
        self.phase = (self.phase + 0.045) % 1.0
        if self.st.state in ("connecting", "connected", "error"):
            self._update_icon()

    def _labels(self):
        return {"off": "Off", "connecting": "Connecting…",
                "connected": "Connected", "error": "No connection"}

    def _update_icon(self) -> None:
        self.setIcon(icons.make_icon(self.style_name(), self.st.state,
                                     self.phase, self.scheme()))
        tip = f"{APP} — {self._labels().get(self.st.state, '')}"
        if self.st.connected and self.st.exit_ip:
            tip += f"\nExit: {self.st.exit_ip} ({self.st.exit_country})"
        self.setToolTip(tip)

    def _update_menu(self) -> None:
        dots = {"off": "○", "connecting": "◐", "connected": "●", "error": "✕"}
        self.a_status.setText(f"{dots.get(self.st.state,'○')}  "
                              f"{self._labels().get(self.st.state,'')}")
        if self.st.connected and self.st.exit_ip:
            self.a_exit.setText(f"Exit: {self.st.exit_ip} ({self.st.exit_country})")
            self.a_exit.setVisible(True)
        else:
            self.a_exit.setVisible(False)
        self.a_proxy.setText(f"Proxy: {self.proxy_url()}")

        self.a_newnym.setEnabled(self.st.active)
        self.a_test.setEnabled(self.st.active)
        self.a_copyip.setEnabled(bool(self.st.exit_ip))
        self.a_boot.setChecked(self.st.boot_enabled)
        self.a_autostart.setChecked(self._autostart_enabled())

        cfg = self.st.config
        for code, a in self._country_actions.items():
            a.setChecked(cfg.get("ExitNodes", "") == "{%s}" % code)
        for code, a in self._entry_actions.items():
            a.setChecked(cfg.get("EntryNodes", "") == "{%s}" % code)
        for val, a in self._dirty_actions.items():
            a.setChecked(val == cfg.get("MaxCircuitDirtiness", ""))
        for val, a in self._stream_actions.items():
            a.setChecked(val == cfg.get("CircuitStreamTimeout", ""))
        for val, a in self._excl_actions.items():
            a.setChecked(val == cfg.get("ExcludeExitNodes", ""))
        for val, a in self._xnodes_actions.items():
            a.setChecked(val == cfg.get("ExcludeNodes", ""))
        self.a_strict.setChecked(cfg.get("StrictNodes", "") == "1")
        self.a_ipv6.setChecked(cfg.get("ClientUseIPv6", "") == "1")

    # ── actions ─────────────────────────────────────────────
    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.MiddleClick):
            self.contextMenu().popup(QCursor.pos())

    def _set_style(self, key: str) -> None:
        self.settings.setValue("style", key)
        self._update_icon()

    def _set_scheme(self, key: str) -> None:
        self.settings.setValue("scheme", key)
        self._update_icon()

    def _set(self, key: str, value: str) -> None:
        cfg = dict(self.st.config)
        cfg[key] = value
        args = ["apply"] + [f"{k}={cfg.get(k, '')}" for k in tor.MANAGED_KEYS]
        self._priv_call(*args)

    def _custom(self, key: str):
        def go():
            cur = self.st.config.get(key, "")
            text, ok = QInputDialog.getText(
                None, APP, f"{key} (e.g. {{de}} or $FINGERPRINT,$FINGERPRINT):", text=cur)
            if ok:
                self._set(key, text.strip())
        return go

    def _pin_fastest(self) -> None:
        self.showMessage(APP, "Measuring exit latency… this takes a moment.",
                         QSystemTrayIcon.Information, 4000)
        self._priv_call("fastest")

    def _test_connection(self) -> None:
        self._notify_probe = True
        self._probe_countdown = 0
        if self._probe is None and self.st.socks_up:
            self._start_probe()

    def proxy_url(self) -> str:
        host, port = tor.socks_addr()
        return f"socks5://{host}:{port}"

    def _copy_proxy(self) -> None:
        url = self.proxy_url()
        QApplication.clipboard().setText(url)
        self.showMessage(APP, f"Copied {url}", QSystemTrayIcon.Information, 2500)

    def _copy_ip(self) -> None:
        if self.st.exit_ip:
            QApplication.clipboard().setText(self.st.exit_ip)
            self.showMessage(APP, f"Copied {self.st.exit_ip}",
                             QSystemTrayIcon.Information, 2500)

    def _copy_diag(self) -> None:
        host, port = tor.socks_addr()
        cfg = self.st.config
        lines = [
            f"{APP} diagnostics",
            f"state: {self.st.state}",
            f"service active: {self.st.active}   boot-enabled: {self.st.boot_enabled}",
            f"socks: {host}:{port} listening={self.st.socks_up}",
            f"exit: {self.st.exit_ip or '-'} ({self.st.exit_country or '-'})",
            "config:",
        ] + [f"  {k} = {cfg.get(k, '') or '-'}" for k in tor.MANAGED_KEYS]
        QApplication.clipboard().setText("\n".join(lines))
        self.showMessage(APP, "Diagnostics copied to the clipboard.",
                         QSystemTrayIcon.Information, 2500)

    def _toggle_boot(self, on: bool) -> None:
        self._priv_call("enable" if on else "disable")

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
        if code not in (0, 126):  # 126 = user dismissed the pkexec prompt
            self.showMessage(APP, err or f"Action failed (exit {code}).",
                             QSystemTrayIcon.Critical, 6000)
        self._probe_countdown = 0
        QTimer.singleShot(1200, self.refresh)

    def _about(self) -> None:
        box = QMessageBox()
        box.setWindowTitle(APP)
        box.setIcon(QMessageBox.Information)
        box.setText(
            f"<b>Tor Tray {__version__}</b><br>"
            "A tray-only controller for the Tor service on KDE.<br><br>"
            "It reads the running service and your torrc and lets you change the "
            "exit / entry country, circuit lifetime, exit / exclude nodes, strict "
            "nodes, IPv6 and the stream timeout — applied through a small root "
            "helper. Hover any menu item for a one-line explanation.<br><br>"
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
    code = app.exec()
    selfupdate.restart_if_wanted()
    return code
