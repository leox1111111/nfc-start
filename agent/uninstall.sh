#!/usr/bin/env bash
# Usuwa agenta NFC Start. Opcja --keep-config zostawia token i setupy.
set -euo pipefail

KEEP_CONFIG=0
[[ "${1:-}" == "--keep-config" ]] && KEEP_CONFIG=1

if [[ $EUID -eq 0 ]]; then
  echo "Uruchom jako zwykły użytkownik." >&2
  exit 1
fi

PORT=8765
CFG="$HOME/.config/nfc-start/config.json"
if [[ -f "$CFG" ]]; then
  PORT="$(/usr/bin/python3 -c "import json;print(json.load(open('$CFG')).get('port',8765))" 2>/dev/null || echo 8765)"
fi

echo "==> Zatrzymuję usługę"
systemctl --user disable --now nfc-start.service nfc-start-update.timer 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/nfc-start.service"
rm -f "$HOME/.config/systemd/user/nfc-start-update.service"
rm -f "$HOME/.config/systemd/user/nfc-start-update.timer"
systemctl --user daemon-reload || true

pkill -u "$USER" -f "nfc_start session" 2>/dev/null || true

echo "==> Usuwam pliki"
rm -f "$HOME/.config/autostart/nfc-start-session.desktop"
rm -f "$HOME/.local/share/applications/nfc-start-pair.desktop"
rm -f "$HOME/.local/bin/nfc-start"
rm -rf "$HOME/.local/share/nfc-start"
rm -rf "$HOME/.local/state/nfc-start"
if [[ $KEEP_CONFIG -eq 0 ]]; then
  rm -rf "$HOME/.config/nfc-start"
fi

if command -v ufw >/dev/null && sudo ufw status | grep -q "Status: active"; then
  echo "==> Usuwam reguły ufw"
  for net in 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12; do
    sudo ufw delete allow from "$net" to any port "$PORT" proto tcp >/dev/null 2>&1 || true
  done
fi

echo "==> Usuwam pomocnika pakietów i regułę uinput"
sudo systemctl disable --now nfc-start-deps.path nfc-start-deps.timer 2>/dev/null || true
sudo rm -f /etc/systemd/system/nfc-start-deps.service /etc/systemd/system/nfc-start-deps.path \
  /etc/systemd/system/nfc-start-deps.timer /usr/local/sbin/nfc-start-deps \
  /etc/udev/rules.d/70-nfc-start-uinput.rules /etc/modules-load.d/nfc-start-uinput.conf
sudo systemctl daemon-reload || true
rm -f "$HOME/.local/share/nautilus/scripts/Wyślij na telefon (NFC Start)"

echo "==> Wyłączam linger"
sudo loginctl disable-linger "$USER" || true

echo "Agent NFC Start usunięty. Pakiety apt (python3-aiohttp itd.) zostały w systemie."
