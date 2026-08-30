# Tor Tray (KDE)

A **system-tray-only** controller for the Tor service. No window — everything
lives in the tray icon's menu.

It reads the running service and your world-readable `torrc`, and lets you flip
the settings you actually touch, then applies them through a small root helper.

Not affiliated with the Tor Project.

## What it does

- **Status at a glance** — a vector icon that animates per state:
  *off*, *connecting*, *connected*, *no-connection*. The tooltip and menu show
  the live exit IP and country.
- **Service** — Start / Stop / Restart / Reload, and *Start Tor on Boot*.
- **New Circuit** — sends `NEWNYM` for a fresh identity.
- **Exit Country** — pick a country, `US + CA`, *Any*, a custom `ExitNodes`
  value, or **Pin fastest exits** (measures nearby exit relays and pins the
  quickest by fingerprint).
- **Circuit Lifetime** — `MaxCircuitDirtiness` (10 min … 24 h).
- **Stream Timeout** — `CircuitStreamTimeout`.
- **Exclude Exit Nodes** — `ExcludeExitNodes` (e.g. Brazil) or custom.
- **Strict Nodes** — `StrictNodes` toggle.
- **Appearance** — four icon styles (onion, shield, dot, signal bars).
- **Launch tray at login** — enables the per-user systemd unit.

## Install

### Fedora (RPM)

```sh
./packaging/build-packages.sh
sudo dnf install ./dist/tor-tray-kde-*.rpm
```

Then launch **Tor Tray** from the application menu, or run `tor-tray`.

### From source (any distro)

```sh
sudo ./install.sh
```

Requires `python3`, `python3-pyside6`, `tor`, `polkit`, and `curl`.

## How it works

Reading state needs no privileges: the service state comes from `systemctl`,
the SOCKS port is probed with a plain TCP connect, connectivity and the exit IP
come from a `curl` through the proxy, and the settings are parsed from `torrc`.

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

## License

MIT.
