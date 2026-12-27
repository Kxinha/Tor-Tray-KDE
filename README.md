# Tor Tray (KDE)

A **system-tray-only** controller for the Tor service. No window — everything
lives in the tray icon's menu.

It reads the running service and your world-readable `torrc`, and lets you flip
the settings you actually touch, then applies them through a small root helper.

Not affiliated with the Tor Project.

## Install

Every package installs **Tor** as a dependency, so you get a working setup in
one step.

### Quick install (any distro)

Detects your distro and installs the right package:

```sh
curl -fsSL https://raw.githubusercontent.com/Kxinha/Tor-Tray-KDE/main/install-online.sh | sh
```

### Fedora / RHEL / derivatives

```sh
sudo dnf install -y https://github.com/Kxinha/Tor-Tray-KDE/releases/latest/download/tor-tray-kde.rpm
```

### Debian / Ubuntu / derivatives

```sh
curl -fL -o tor-tray-kde.deb https://github.com/Kxinha/Tor-Tray-KDE/releases/latest/download/tor-tray-kde.deb
sudo apt install -y ./tor-tray-kde.deb
```

### Arch / derivatives

```sh
curl -fL -o tor-tray-kde.pkg.tar.zst https://github.com/Kxinha/Tor-Tray-KDE/releases/latest/download/tor-tray-kde.pkg.tar.zst
sudo pacman -U tor-tray-kde.pkg.tar.zst
```

### AppImage (portable)

```sh
curl -fL -o tor-tray.AppImage https://github.com/Kxinha/Tor-Tray-KDE/releases/latest/download/Tor-Tray-KDE-x86_64.AppImage
chmod +x tor-tray.AppImage
./tor-tray.AppImage
```

The AppImage needs `tor` and `python3-pyside6` on the system, and on first run
it installs the root helper + polkit policy via a one-time password prompt
(pkexec cannot run the helper from inside the AppImage). For a fully
self-contained setup, prefer a native package above.

### From source

```sh
sudo ./install.sh    # needs python3, python3-pyside6, tor, polkit, curl
```

Then launch **Tor Tray** from the application menu, or run `tor-tray`.

## What it does

- **Status at a glance** — a vector icon that animates per state:
  *off*, *connecting*, *connected*, *no-connection*. The tooltip and menu show
  the live exit IP and country. Hover any menu item for a one-line explanation.
- **Proxy URL** — shows `socks5://host:port` (auto-detected from the torrc) with
  a **Copy Proxy URL** button, so you can paste it into any app any time.
- **Service** — Start / Stop / Restart / Reload, and *Start Tor on Boot*.
- **New Circuit** — sends `NEWNYM` for a fresh identity, plus a *Test Connection*
  that checks right now whether traffic really goes through Tor.
- **Exit / Entry Country** — pick a country (`ExitNodes` / `EntryNodes`),
  `US + CA`, *Any*, a custom value, or **Pin fastest exits** (measures nearby
  relays and pins the quickest).
- **Circuit Lifetime** — `MaxCircuitDirtiness` (10 min … 24 h).
- **Stream Timeout** — `CircuitStreamTimeout`.
- **Exclude Exit Nodes / Exclude Nodes** — `ExcludeExitNodes` and `ExcludeNodes`.
- **Strict Nodes** — `StrictNodes` toggle. **Use IPv6** — `ClientUseIPv6`.
- **Appearance** — seven icon styles and nine colour schemes.
- **Check for updates** — downloads the new version, checks its SHA256, installs
  it and restarts the tray. *Check for updates every day* is off at first,
  because that request does not go through Tor.
- **Copy Exit IP**, **Copy Diagnostics**, **Launch tray at login**.

## How it works

Reading state needs no privileges: the service state comes from `systemctl`,
the SOCKS port is probed with a plain TCP connect, connectivity and the exit IP
come from a request through the proxy to `check.torproject.org`, and the
settings are parsed from `torrc`.

Anything that changes the service or the config is handed to
`/usr/libexec/tor-tray-helper`, run as root through **pkexec**. A polkit policy
(`auth_admin_keep`) means you authenticate once per session. The helper is
deliberately small: it validates every value, writes a fenced block in the
`torrc`, checks it with `tor --verify-config`, and rolls back on error.

The managed settings live between these markers in your `torrc`, so the app
never touches the rest of your configuration:

```
# >>> tor-tray managed (edit via the tray) >>>
ExitNodes {us}
ExcludeExitNodes {br}
MaxCircuitDirtiness 3600
# <<< tor-tray managed <<<
```

A recovery copy of the previous `torrc` is kept at `/etc/tor/torrc.bak-tortray`.

## Build the packages

```sh
./packaging/build-packages.sh   # .rpm, .deb, .pkg.tar.zst, .AppImage into dist/
```

## License

[GPL-3.0-or-later](LICENSE). Copyright (C) 2026 Kxinha.

You can use, change and share this project. If you share it, changed or not, the source code has to stay open under the same license, and the credit to Kxinha with the link to this repository has to stay. That credit is an additional term under section 7(b) of the GPL, written at the end of [LICENSE](LICENSE).
