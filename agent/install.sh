#!/usr/bin/env bash
# Instalacja agenta NFC Start dla bieżącego użytkownika (Ubuntu 22.04+).
# Uruchom jako zwykły użytkownik (nie root): ./install.sh
# Wystarczy raz – potem agent aktualizuje się sam (co godzinę z GitHuba).
set -euo pipefail

if [[ $EUID -eq 0 ]]; then
  echo "Uruchom jako zwykły użytkownik (skrypt sam poprosi o sudo)." >&2
  exit 1
fi

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHARE_DIR="$HOME/.local/share/nfc-start"
BIN="$HOME/.local/bin/nfc-start"
PORT="${NFC_START_PORT:-8765}"
PACKAGES=$(grep -v '^\s*#' "$SRC_DIR/packages.txt" | tr -s '[:space:]' ' ')

echo "==> Instaluję zależności (apt)"
sudo apt-get update -q
# shellcheck disable=SC2086
sudo apt-get install -y -q $PACKAGES

echo "==> Pilot: dostęp do wirtualnej myszy i klawiatury (/dev/uinput)"
# TAG+="uaccess": dostęp dostaje tylko osoba zalogowana przy komputerze (nie inni użytkownicy).
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' \
  | sudo tee /etc/udev/rules.d/70-nfc-start-uinput.rules >/dev/null
echo uinput | sudo tee /etc/modules-load.d/nfc-start-uinput.conf >/dev/null
sudo modprobe uinput || true
sudo udevadm control --reload-rules && sudo udevadm trigger --name-match=uinput || true

echo "==> Pomocnik aktualizacji: doinstalowuje pakiety wymagane przez nowe wersje"
# Działa jako root, ale NIE uruchamia kodu z GitHuba: czyta tylko listę nazw pakietów
# (packages.txt pobranej wersji) i instaluje brakujące z repozytoriów Ubuntu.
sudo tee /usr/local/sbin/nfc-start-deps >/dev/null <<EOF
#!/bin/bash
# NFC Start: doinstalowuje pakiety apt z listy packages.txt (tylko nazwy pakietów Ubuntu).
set -u
LIST="$SHARE_DIR/repo/agent/packages.txt"
[ -f "\$LIST" ] || exit 0
missing=()
while read -r p; do
  p="\${p%%#*}"; p="\$(echo "\$p" | tr -d '[:space:]')"
  [ -z "\$p" ] && continue
  [[ "\$p" =~ ^[a-z0-9][a-z0-9.+-]{1,60}\$ ]] || continue
  dpkg-query -W -f='\${Status}' "\$p" 2>/dev/null | grep -q "install ok installed" || missing+=("\$p")
done < "\$LIST"
[ \${#missing[@]} -eq 0 ] && exit 0
echo "Instaluję: \${missing[*]}"
apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "\${missing[@]}"
EOF
sudo chmod 755 /usr/local/sbin/nfc-start-deps
sudo tee /etc/systemd/system/nfc-start-deps.service >/dev/null <<'EOF'
[Unit]
Description=NFC Start - pakiety wymagane przez nową wersję agenta
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/nfc-start-deps
EOF
sudo tee /etc/systemd/system/nfc-start-deps.path >/dev/null <<EOF
[Unit]
Description=NFC Start - zmiana listy pakietów po aktualizacji

[Path]
PathChanged=$SHARE_DIR/repo/agent/packages.txt

[Install]
WantedBy=multi-user.target
EOF
sudo tee /etc/systemd/system/nfc-start-deps.timer >/dev/null <<'EOF'
[Unit]
Description=NFC Start - codzienne sprawdzenie pakietów

[Timer]
OnBootSec=10min
OnUnitActiveSec=1d

[Install]
WantedBy=timers.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now nfc-start-deps.path nfc-start-deps.timer >/dev/null

echo "==> Kopiuję pliki do $SHARE_DIR"
mkdir -p "$SHARE_DIR" "$HOME/.local/bin"
rm -rf "$SHARE_DIR/nfc_start" "$SHARE_DIR/nfc_start.prev"
cp -r "$SRC_DIR/nfc_start" "$SHARE_DIR/"
cp "$SRC_DIR/packages.txt" "$SHARE_DIR/packages.txt"
find "$SHARE_DIR" -name '__pycache__' -prune -exec rm -rf {} +
# Commit instalowanej wersji. Przy instalacji z paczki (bez git) pierwsza
# automatyczna aktualizacja i tak pobierze najnowszą wersję z GitHuba.
git -C "$SRC_DIR" rev-parse HEAD > "$SHARE_DIR/installed-commit" 2>/dev/null || echo "paczka" > "$SHARE_DIR/installed-commit"

echo "==> Usługi, autostart, menu plików, automatyczna aktualizacja (co godzinę)"
PYTHONPATH="$SHARE_DIR" /usr/bin/python3 -m nfc_start setup-user

echo "==> Konfiguracja i token"
PYTHONPATH="$SHARE_DIR" /usr/bin/python3 - "$PORT" <<'EOF'
import sys
from nfc_start.config import Config
c = Config.load()
c.ensure_token()
c.port = int(sys.argv[1])
c.save()
EOF
systemctl --user restart nfc-start.service

echo "==> Linger: usługa działa także przed zalogowaniem"
sudo loginctl enable-linger "$USER"

if command -v ufw >/dev/null && sudo ufw status | grep -q "Status: active"; then
  echo "==> Otwieram port $PORT w ufw tylko dla sieci lokalnych"
  for net in 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12; do
    sudo ufw allow from "$net" to any port "$PORT" proto tcp comment "nfc-start" >/dev/null
  done
fi

# Stary proces sesji trzyma w pamięci poprzednią wersję kodu – zawsze go wymieniamy.
pkill -u "$USER" -f "nfc_start session" 2>/dev/null || true
sleep 0.5
if [[ -n "${WAYLAND_DISPLAY:-}${DISPLAY:-}" ]]; then
  nohup "$BIN" session >/dev/null 2>&1 &
fi

sleep 1
if systemctl --user is-active --quiet nfc-start.service; then
  echo "==> Agent działa na porcie $PORT"
else
  echo "!! Usługa nie wystartowała. Sprawdź: journalctl --user -u nfc-start -n 50" >&2
fi

# Pierwsze pobranie z GitHuba w tle – od teraz aktualizacje idą same.
( "$BIN" update >/dev/null 2>&1 & )

echo
echo "Gotowe. Agent aktualizuje się sam co godzinę (ręcznie: nfc-start update)."
echo "Teraz sparuj telefon (kod QR poniżej i w oknie):"
"$BIN" pair || true
