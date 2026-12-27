# Copyright (C) 2026 Kxinha. This credit must be kept, see the end of LICENSE.
# SPDX-License-Identifier: GPL-3.0-or-later

"""Looks for a new release, offers it and installs it.

The check is one plain request to the release page on GitHub (GitLab when that
does not answer). It runs once a day, which the menu can turn off, and when
asked. Nothing is downloaded before Update now: see selfupdate.py.
"""
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

from PySide6.QtCore import QObject, QSettings, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import QMessageBox

from . import selfupdate, update_ui

DAY = 24 * 3600
ASSETS = {"appimage": "*.AppImage", "arch": "*.pkg.tar.zst", "deb": "*.deb",
          "rpm": "*.rpm"}
PT = {
    "Check for updates": "Procurar atualização",
    "Check for updates every day": "Procurar atualização todo dia",
    "Update to {}": "Atualizar para a {}",
    "{} {} is out.": "Saiu o {} {}.",
    "You have {}. Update now downloads it, checks it and installs it. "
    "Your password may be asked once.":
        "Você tem a {}. Atualizar agora baixa, confere e instala. "
        "A senha pode ser pedida uma vez.",
    "Update now": "Atualizar agora",
    "What's new": "Novidades",
    "Later": "Depois",
    "You have the latest version, {}.": "Você já tem a última versão, {}.",
    "Could not check for updates. {}": "Não deu para procurar atualização. {}",
    "Click here to install it.": "Clique aqui para instalar.",
}


def number(text):
    """(1, 2, 10) for 'v1.2.10'."""
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3])


def latest(github, gitlab, agent):
    """The version of the newest release, without the v."""
    error = None
    for ask in (_github, _gitlab):
        repo = github if ask is _github else gitlab
        try:
            version = ask(repo, agent) if repo else ""
        except (OSError, ValueError, KeyError) as e:
            error = error or e
            continue
        if number(version):
            return version.lstrip("vV")
    raise selfupdate.UpdateError(str(error or "No release was found."))


def _github(repo, agent):
    url = f"https://github.com/{repo}/releases/latest"
    req = urllib.request.Request(url, headers={"User-Agent": agent}, method="HEAD")
    with urllib.request.urlopen(req, timeout=20) as fh:
        return fh.url.rsplit("/tag/", 1)[1] if "/tag/" in fh.url else ""


def _gitlab(repo, agent):
    url = (f"https://gitlab.com/api/v4/projects/{repo.replace('/', '%2F')}"
           "/releases/permalink/latest")
    req = urllib.request.Request(url, headers={"User-Agent": agent})
    with urllib.request.urlopen(req, timeout=20) as fh:
        return json.loads(fh.read(512 * 1024))["tag_name"]


class Updater(QObject):
    """
    name      what the user sees            package   name of the package
    launcher  command a package installs    version   the running one
    github, gitlab   owner/project          tray      QSystemTrayIcon or None
    auto      check every day by default
    overwrite files install.sh left in /usr, for pacman to take over
    script    install.sh of the source archive, for copies in the home folder
    root      without a script: folder the source archive is laid over
    """
    changed = Signal()
    _checked = Signal(str, str, bool)      # version, error, asked

    def __init__(self, parent, *, name, package, launcher, version, github,
                 gitlab="", tray=None, auto=True, overwrite="", script="",
                 root="", window=None, pt=None):
        super().__init__(parent)
        self.name, self.package, self.launcher = name, package, launcher
        self.version, self.github, self.gitlab = version, github, gitlab
        self.tray, self.window = tray, window
        self.overwrite, self.script, self.root = overwrite, script, root
        self.pt = pt or (lambda: False)
        self.agent = f"{package}/{version}"
        self.available = ""
        self._busy, self._dialog, self._notice = False, None, 0.0
        self.store = QSettings("kxinha-updates", package)

        self.action = QAction(self)
        self.action.triggered.connect(
            lambda: self.offer() if self.available else self.check(True))
        self.auto = QAction(self)
        self.auto.setCheckable(True)
        self.auto.setChecked(str(self.store.value("auto", auto)).lower() == "true")
        self.auto.toggled.connect(
            lambda on: self.store.setValue("auto", str(on).lower()))
        self.retranslate()
        self._checked.connect(self._answer)
        if tray is not None:
            tray.messageClicked.connect(self._clicked)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._daily)
        self._timer.start(3600 * 1000)
        QTimer.singleShot(60 * 1000, self._daily)

    def tr_(self, text, *args):
        return (PT.get(text, text) if self.pt() else text).format(*args)

    def retranslate(self):
        self.action.setText(
            self.tr_("Update to {}", self.available) if self.available
            else self.tr_("Check for updates"))
        self.auto.setText(self.tr_("Check for updates every day"))

    def add_to(self, menu):
        """Put both lines in a menu. The actions are ours, so a menu that is
        cleared and filled again can simply call this again."""
        menu.addAction(self.action)
        menu.addAction(self.auto)

    @property
    def page(self):
        return f"https://github.com/{self.github}/releases/latest"

    # -- looking ----------------------------------------------------------
    def _daily(self):
        try:
            last = float(self.store.value("last", 0) or 0)
        except ValueError:
            last = 0.0
        if self.auto.isChecked() and abs(time.time() - last) > DAY:
            self.check(False)

    def check(self, asked=True):
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._look, args=(asked,), daemon=True).start()

    def _look(self, asked):
        try:
            found, error = latest(self.github, self.gitlab, self.agent), ""
        except selfupdate.UpdateError as e:
            found, error = "", str(e)
        self._checked.emit(found, error, asked)

    def _answer(self, found, error, asked):
        self._busy = False
        if found:
            self.store.setValue("last", time.time())
            newer = number(found) > number(self.version)
            new = newer and found != self.available
            self.available = found if newer else ""
            self.retranslate()
            self.changed.emit()
        if asked:
            if self.available:
                self.offer()
            else:
                text = (self.tr_("Could not check for updates. {}", error) if error
                        else self.tr_("You have the latest version, {}.", self.version))
                box = QMessageBox(QMessageBox.Warning if error else
                                  QMessageBox.Information, self.name, text,
                                  QMessageBox.Ok, self.window)
                box.exec()
        elif found and new and self.tray is not None:
            self._notice = time.monotonic()
            self.tray.showMessage(
                self.tr_("{} {} is out.", self.name, found),
                self.tr_("Click here to install it."), self.tray.icon(), 10000)

    def _clicked(self):
        if self._notice and time.monotonic() - self._notice < 120:
            self._notice = 0.0
            self.offer()

    # -- installing -------------------------------------------------------
    def offer(self):
        if self._dialog is not None:
            self._dialog.raise_()
            self._dialog.activateWindow()
            return
        box = QMessageBox(self.window)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle(self.name)
        box.setText(self.tr_("{} {} is out.", self.name, self.available))
        box.setInformativeText(self.tr_(
            "You have {}. Update now downloads it, checks it and installs it. "
            "Your password may be asked once.", self.version))
        now = box.addButton(self.tr_("Update now"), QMessageBox.AcceptRole)
        page = box.addButton(self.tr_("What's new"), QMessageBox.HelpRole)
        box.addButton(self.tr_("Later"), QMessageBox.RejectRole)
        box.setDefaultButton(now)
        box.exec()
        if box.clickedButton() is now:
            self.start()
        elif box.clickedButton() is page:
            QDesktopServices.openUrl(QUrl(self.page))

    def start(self):
        version = self.available
        self._dialog = update_ui.InstallDialog(
            self.window, self.name, version, self.page,
            lambda progress: self.install(version, progress), self.pt())
        self._dialog.finished.connect(lambda _r: setattr(self, "_dialog", None))
        self._dialog.show()

    def install(self, version, progress=None):
        """Download, check and install `version`; returns the command that opens
        it. Blocks, so it runs off the interface's thread."""
        me = os.path.realpath(__file__)
        same = [sys.executable, *sys.orig_argv[1:]]
        kind = selfupdate.install_kind(me, self.package)
        if kind == "git":
            self._git(os.path.dirname(me))
            return same
        overwrite, source = "", False
        if kind == "copy":
            if (self.script or self.root) and not me.startswith(("/usr/", "/opt/")):
                source = True
            else:
                kind, overwrite = selfupdate.package_kind(), self.overwrite
        bases = [f"https://github.com/{self.github}/releases/download/v{version}"]
        if self.gitlab:
            bases.append(f"https://gitlab.com/{self.gitlab}/-/releases/v{version}/downloads")
        base, files = selfupdate.release_files(bases, self.agent)
        want = f"{self.package}-{version}.tar.gz" if source else ASSETS.get(kind, "-")
        name = next((n for n in sorted(files) if fnmatch.fnmatch(n, want)), "")
        if not name:
            raise selfupdate.UpdateError("This release has no package for this system.")
        tmp = selfupdate.workdir()
        try:
            path = os.path.join(tmp, name)
            selfupdate.download(f"{base}/{name}", path, files[name], self.agent, progress)
            if source:
                self._source(path, tmp)
                return same
            if kind == "appimage":
                target = selfupdate.appimage()
                selfupdate.replace_file(path, target, 0o755)
                return [target, *sys.argv[1:]]
            selfupdate.install_package(kind, path, overwrite=overwrite)
            return [self.launcher, *sys.argv[1:]]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @staticmethod
    def _git(folder):
        r = subprocess.run(["git", "-C", folder, "pull", "--ff-only"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, errors="replace")
        if r.returncode:
            raise selfupdate.UpdateError(f"git pull gave an error:\n{r.stdout.strip()[-600:]}")

    def _source(self, archive, tmp):
        top = selfupdate.unpack(archive, os.path.join(tmp, "src"))
        if not self.script:
            selfupdate.lay_over(top, self.root)
            return
        r = subprocess.run(["bash", os.path.join(top, self.script)], cwd=top,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, errors="replace")
        if r.returncode:
            tail = "\n".join(r.stdout.strip().splitlines()[-6:])
            raise selfupdate.UpdateError(f"The installer gave an error:\n{tail}")
