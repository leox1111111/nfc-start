#!/usr/bin/env bash
# Instalacja agenta NFC Start dla bieżącego użytkownika (Ubuntu 22.04+).
# Uruchom jako zwykły użytkownik (nie root): ./install.sh
set -euo pipefail

if [[ $EUID -eq 0 ]]; then
  echo "Uruchom jako zwykły użytkownik (skrypt sam poprosi o sudo)." >&2
  exit 1
fi

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHARE_DIR="$HOME/.local/share/nfc-start"
BIN="$HOME/.local/bin/nfc-start"
UNIT_DIR="$HOME/.config/systemd/user"
AUTOSTART="$HOME/.config/autostart/nfc-start-session.desktop"
MENU_ENTRY="$HOME/.local/share/applications/nfc-start-pair.desktop"
PORT="${NFC_START_PORT:-8765}"

echo "==> Instaluję zależności (apt)"
sudo apt-get update -q
sudo apt-get install -y -q python3 python3-gi python3-gi-cairo gir1.2-gtk-4.0 python3-aiohttp \
  python3-qrcode wmctrl libglib2.0-bin git pulseaudio-utils brightnessctl libnotify-bin \
  python3-evdev playerctl xdg-user-dirs python3-pil

echo "==> Pilot: dostęp do wirtualnej myszy i klawiatury (/dev/uinput)"
# TAG+="uaccess": dostęp dostaje tylko osoba zalogowana przy komputerze (nie inni użytkownicy).
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' \
  | sudo tee /etc/udev/rules.d/70-nfc-start-uinput.rules >/dev/null
echo uinput | sudo tee /etc/modules-load.d/nfc-start-uinput.conf >/dev/null
sudo modprobe uinput || true
sudo udevadm control --reload-rules && sudo udevadm trigger --name-match=uinput || true

echo "==> Kopiuję pliki do $SHARE_DIR"
mkdir -p "$SHARE_DIR" "$HOME/.local/bin" "$UNIT_DIR" "$(dirname "$AUTOSTART")" "$(dirname "$MENU_ENTRY")"
rm -rf "$SHARE_DIR/nfc_start"
cp -r "$SRC_DIR/nfc_start" "$SHARE_DIR/"
find "$SHARE_DIR" -name '__pycache__' -prune -exec rm -rf {} +
# Commit instalowanej wersji. Przy instalacji z paczki (bez git) pierwsza
# automatyczna aktualizacja i tak pobierze najnowszą wersję z GitHuba.
git -C "$SRC_DIR" rev-parse HEAD > "$SHARE_DIR/installed-commit" 2>/dev/null || echo "paczka" > "$SHARE_DIR/installed-commit"

cat > "$BIN" <<EOF
#!/bin/sh
export PYTHONPATH="$SHARE_DIR\${PYTHONPATH:+:\$PYTHONPATH}"
exec /usr/bin/python3 -m nfc_start "\$@"
EOF
chmod 755 "$BIN"

echo "==> Konfiguracja i token"
"$BIN" status >/dev/null
/usr/bin/python3 - "$PORT" <<EOF
import sys
sys.path.insert(0, "$SHARE_DIR")
from nfc_start.config import Config
c = Config.load()
c.ensure_token()
c.port = int(sys.argv[1])
c.save()
EOF

echo "==> Usługa systemd użytkownika"
cat > "$UNIT_DIR/nfc-start.service" <<EOF
[Unit]
Description=NFC Start - agent (serwer HTTP)
After=default.target

[Service]
Type=simple
ExecStart=$BIN serve
Restart=on-failure
RestartSec=3
NoNewPrivileges=true

[Install]
WantedBy=default.target
EOF
echo "==> Automatyczna aktualizacja (3 min po starcie i co 6 h)"
cat > "$UNIT_DIR/nfc-start-update.service" <<EOF
[Unit]
Description=NFC Start - aktualizacja agenta z GitHuba

[Service]
Type=oneshot
ExecStart=$BIN update
EOF
cat > "$UNIT_DIR/nfc-start-update.timer" <<EOF
[Unit]
Description=NFC Start - sprawdzanie aktualizacji

[Timer]
OnBootSec=3min
OnUnitActiveSec=6h
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl --user daemon-reload
systemctl --user enable nfc-start.service >/dev/null
systemctl --user enable --now nfc-start-update.timer >/dev/null
systemctl --user restart nfc-start.service

echo "==> Linger: usługa działa także przed zalogowaniem"
sudo loginctl enable-linger "$USER"

echo "==> Autostart ekranu konfiguracji po zalogowaniu"
cat > "$AUTOSTART" <<EOF
[Desktop Entry]
Type=Application
Name=NFC Start (sesja)
Comment=Pokazuje ekran konfiguracji po poleceniu z telefonu
Exec=$BIN session
NoDisplay=true
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=2
EOF

cat > "$MENU_ENTRY" <<EOF
[Desktop Entry]
Type=Application
Name=NFC Start - parowanie telefonu
Comment=Pokazuje kod QR do sparowania aplikacji na telefonie
Exec=$BIN pair
Icon=nfc
Terminal=false
Categories=Utility;
EOF

echo "==> Menu plików: Skrypty -> Wyślij na telefon"
NAUTILUS_SCRIPTS="$HOME/.local/share/nautilus/scripts"
mkdir -p "$NAUTILUS_SCRIPTS"
cat > "$NAUTILUS_SCRIPTS/Wyślij na telefon (NFC Start)" <<EOF
#!/bin/sh
# Prawy klik na plikach -> Skrypty -> Wyślij na telefon (NFC Start)
exec "$BIN" send "\$@"
EOF
chmod 755 "$NAUTILUS_SCRIPTS/Wyślij na telefon (NFC Start)"

if command -v ufw >/dev/null && sudo ufw status | grep -q "Status: active"; then
  echo "==> Otwieram port $PORT w ufw tylko dla sieci lokalnych"
  for net in 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12; do
    sudo ufw allow from "$net" to any port "$PORT" proto tcp comment "nfc-start" >/dev/null
  done
fi

# Stary proces sesji trzyma w pamięci poprzednią wersję kodu – zawsze go wymieniamy.
pkill -u "$USER" -f "nfc_start session" 2>/dev/null || true
sleep 0.5
# Jeśli instalujesz z sesji graficznej, uruchom nowy proces sesji od razu
# (inaczej wystartuje z autostartu przy następnym logowaniu).
if [[ -n "${WAYLAND_DISPLAY:-}${DISPLAY:-}" ]]; then
  nohup "$BIN" session >/dev/null 2>&1 &
fi

sleep 1
if systemctl --user is-active --quiet nfc-start.service; then
  echo "==> Agent działa na porcie $PORT"
else
  echo "!! Usługa nie wystartowała. Sprawdź: journalctl --user -u nfc-start -n 50" >&2
fi

case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) echo "Uwaga: dodaj ~/.local/bin do PATH albo używaj pełnej ścieżki $BIN" ;;
esac

echo
echo "Gotowe. Teraz sparuj telefon (kod QR poniżej i w oknie):"
"$BIN" pair || true
