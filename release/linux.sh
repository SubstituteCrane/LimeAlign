#!/bin/sh
# dist/LimeAlign -> out/*.deb and out/*.tar.gz.  Run from the project folder after PyInstaller.
set -eu
cd "$(dirname "$0")/.."
V=$(python3 release/version.py); D=$(python3 release/version.py deb)
P=$(mktemp -d); trap 'rm -rf "$P"' EXIT; chmod 755 "$P"
mkdir -p out "$P/DEBIAN" "$P/opt" "$P/usr/bin" "$P/usr/lib/udev/rules.d" "$P/usr/share/applications" "$P/usr/share/icons/hicolor/256x256/apps"
cp -r dist/LimeAlign "$P/opt/limealign"
ln -s /opt/limealign/LimeAlign "$P/usr/bin/limealign"
cp release/70-limealign-minidsp.rules "$P/usr/lib/udev/rules.d/"
cp assets/icon.png "$P/usr/share/icons/hicolor/256x256/apps/limealign.png"
cat > "$P/usr/share/applications/limealign.desktop" <<END
[Desktop Entry]
Type=Application
Name=Lime Align
Comment=Align several subwoofers
Comment[ru]=Согласование нескольких сабвуферов
Exec=/opt/limealign/LimeAlign %f
Icon=limealign
Categories=AudioVideo;Audio;
END
cat > "$P/DEBIAN/control" <<END
Package: limealign
Version: $D
Architecture: amd64
Maintainer: ${MAINTAINER:-Lime Align <noreply@users.noreply.github.com>}
Installed-Size: $(du -sk "$P/opt" | cut -f1)
Depends: libc6, libasound2 | libasound2t64, libgl1, libegl1, libfontconfig1, libxkbcommon0, libxkbcommon-x11-0, libdbus-1-3, libwayland-client0, libwayland-cursor0, libwayland-egl1
Section: sound
Priority: optional
Description: Lime Align: align several subwoofers
 Level, delay, polarity, all-pass and PEQ from measurements, with miniDSP upload.
END
cat > "$P/DEBIAN/postinst" <<'END'
#!/bin/sh
# the rule for the miniDSP starts working at once, without unplugging the device
udevadm control --reload-rules 2>/dev/null && udevadm trigger --subsystem-match=hidraw 2>/dev/null || true
END
chmod -R u=rwX,go=rX "$P"; chmod 755 "$P/DEBIAN/postinst"
dpkg-deb --root-owner-group --build "$P" "out/limealign_${V}_amd64.deb"
tar -C dist --owner=0 --group=0 -czf "out/LimeAlign-$V-Linux-x64.tar.gz" LimeAlign
ls -l out
