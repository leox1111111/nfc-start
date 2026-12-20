#!/usr/bin/env bash
# Tryb dziecka dla Ubuntu – kontrola rodzicielska dla jednego konta.
#
# Instalacja:      sudo bash tryb-dziecka.sh            (domyślnie konto: stef)
# Inne konto:      sudo bash tryb-dziecka.sh --konto fel
# Odinstalowanie:  sudo bash tryb-dziecka.sh --usun
#
# Co robi:
#  - przenosi wcześniejsze skrypty i reguły dla tego konta do kopii zapasowej (/var/backups),
#  - dzienny limit czasu i godziny korzystania z komputera (ostrzeżenia 10/5/1 min, potem wylogowanie),
#  - aplikacje dozwolone tylko w wybranych godzinach albo zablokowane (np. Steam, Firefox),
#  - filtr stron (rodzinny DNS + własna lista) tylko dla tego konta,
#  - działa jako root co minutę – dziecko nie może go wyłączyć,
#  - sterowanie z telefonu: aplikacja NFC Start, zakładka Dziecko (kod QR: sudo child-mode pair).
# Ponowne uruchomienie aktualizuje poprzednią wersję i zostawia ustawienia.
# Ustawienia: /etc/child-mode/config.ini, po zmianie: sudo child-mode apply
set -euo pipefail
trap 'echo "!! Błąd w linii $LINENO (polecenie: $BASH_COMMAND). Instalacja przerwana." >&2' ERR

KONTO="stef"
USUN=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --konto) KONTO="$2"; shift 2 ;;
    --usun) USUN=1; shift ;;
    *) echo "Nieznana opcja: $1" >&2; exit 1 ;;
  esac
done

if [[ $EUID -ne 0 ]]; then
  echo "Uruchom przez sudo: sudo bash $0" >&2
  exit 1
fi

LIB=/usr/local/lib/child-mode
UNITS=/etc/systemd/system

if [[ $USUN -eq 1 ]]; then
  echo "==> Wyłączam tryb dziecka"
  if [[ -x /usr/local/bin/child-mode ]]; then
    /usr/local/bin/child-mode unblock-all || true
  fi
  systemctl disable --now child-mode.timer child-mode-net.service child-mode-dns.service child-mode-api.service 2>/dev/null || true
  rm -f "$UNITS/child-mode.timer" "$UNITS/child-mode.service" "$UNITS/child-mode-net.service" "$UNITS/child-mode-dns.service"
  rm -f "$UNITS/child-mode-api.service" /etc/child-mode/api.json
  if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
    for net in 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12; do
      ufw delete allow from "$net" to any port 8766 proto tcp >/dev/null 2>&1 || true
    done
  fi
  systemctl daemon-reload
  ip addr del 127.0.0.77/32 dev lo 2>/dev/null || true
  rm -rf "$LIB" /usr/local/bin/child-mode /var/lib/child-mode
  rm -f /etc/opt/chrome/policies/managed/child-mode.json /etc/chromium/policies/managed/child-mode.json
  echo "Zostawiam /etc/child-mode/config.ini (usuń ręcznie, jeśli niepotrzebny)."
  echo "Kopie starych skryptów: /var/backups/child-mode-stare-*"
  exit 0
fi

if ! id "$KONTO" >/dev/null 2>&1; then
  echo "Nie ma konta '$KONTO'. Podaj właściwe: sudo bash $0 --konto NAZWA" >&2
  exit 1
fi

echo "==> Pakiety"
if ! apt-get update -qq; then
  echo "!! apt-get update nie powiódł się (internet? inna instalacja w tle?) – próbuję dalej" >&2
fi
if ! apt-get install -y -q acl dnsmasq-base iptables libnotify-bin python3 qrencode; then
  echo "!! Nie udało się zainstalować pakietów. Zamknij Centrum oprogramowania / aktualizacje i spróbuj ponownie." >&2
  exit 1
fi

if [[ -f "$LIB/child_mode.py" ]]; then
  OLD="$(grep -m1 '^VERSION = ' "$LIB/child_mode.py" | cut -d'"' -f2 || true)"
  echo "==> Aktualizuję poprzednią wersję (${OLD:-1.0}) – ustawienia zostają"
fi

echo "==> Program"
mkdir -p "$LIB" /etc/child-mode /var/lib/child-mode
cat > "$LIB/child_mode.py" <<'PYEOF'
