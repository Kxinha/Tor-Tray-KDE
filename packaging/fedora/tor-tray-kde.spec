%global appname tor-tray-kde
%global bindir  tor-tray

Name:           %{appname}
Version:        1.3.0
Release:        1%{?dist}
Summary:        System-tray controller for the Tor service on KDE

License:        GPL-3.0-or-later
URL:            https://github.com/Kxinha/Tor-Tray-KDE
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch
BuildRequires:  systemd-rpm-macros

Requires:       python3
Requires:       python3-pyside6
Requires:       tor
Requires:       polkit
Requires:       curl

%description
A tray-only controller for the Tor service. No window: everything lives in the
tray icon's menu.

It reads the running service and the world-readable torrc and lets you change
the exit country, circuit lifetime (MaxCircuitDirtiness), exit and exclude
nodes, strict nodes and the stream timeout. Reading state is unprivileged;
changing the service or the torrc goes through a small root helper via pkexec,
validated with tor --verify-config and rolled back on error.

The icon is drawn as vector at runtime in four selectable styles and animates
per state: off, connecting, connected and no-connection.

Not affiliated with the Tor Project.

%prep
%autosetup -n %{name}-%{version}

%build
# pure python, nothing to build

%install
install -d %{buildroot}%{_datadir}/%{appname}/tortray
install -m 0644 tortray/*.py %{buildroot}%{_datadir}/%{appname}/tortray/

install -Dm 0755 packaging/%{bindir}   %{buildroot}%{_bindir}/%{bindir}
install -Dm 0755 helper/tor-tray-helper %{buildroot}%{_libexecdir}/tor-tray-helper
install -Dm 0644 polkit/io.github.gabrielmf1998.tortray.policy \
    %{buildroot}%{_datadir}/polkit-1/actions/io.github.gabrielmf1998.tortray.policy
install -Dm 0644 systemd/%{bindir}.service \
    %{buildroot}%{_userunitdir}/%{bindir}.service
install -Dm 0644 systemd/%{bindir}.desktop \
    %{buildroot}%{_datadir}/applications/%{bindir}.desktop

for size in 48 64 128 256; do
    install -Dm 0644 assets/%{bindir}-${size}.png \
        %{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/%{bindir}.png
done

%files
%license LICENSE
%doc README.md
%{_datadir}/%{appname}/
%{_bindir}/%{bindir}
%{_libexecdir}/tor-tray-helper
%{_datadir}/polkit-1/actions/io.github.gabrielmf1998.tortray.policy
%{_userunitdir}/%{bindir}.service
%{_datadir}/applications/%{bindir}.desktop
%{_datadir}/icons/hicolor/*/apps/%{bindir}.png

%post
# a per-user tray app: not auto-enabled. The user runs it from the menu, or:
#   systemctl --user enable --now tor-tray

%changelog
* Thu Dec 10 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.3.0-1
- Check for updates in the menu: downloads, checks and installs the new version.

* Sat Aug 30 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.2.1-1
- Enlarge the tray icon so it matches the size of other tray icons.

* Sat Aug 30 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.2.0-1
- Show the SOCKS proxy URL (socks5://host:port) with a Copy Proxy URL button; auto-detected from the torrc.
- Ship .deb, Arch .pkg.tar.zst and an AppImage in addition to the RPM; Tor is a dependency everywhere.
- Online distro-detecting installer.

* Sat Aug 30 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.1.0-1
- More controls: entry country, exclude-all-nodes, IPv6, copy exit IP, copy diagnostics, test connection.
- Per-item tooltips explaining each function.
- Seven icon styles, nine colour schemes, better per-state animations.
- Fix connection flapping: use check.torproject.org and keep 'connected' sticky through a single blip.

* Sat Aug 30 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.0.0-1
- First release.
