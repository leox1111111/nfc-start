PYEOF
chmod 755 "$LIB/child_mode.py"
printf '#!/bin/sh\nexec /usr/bin/python3 /usr/local/lib/child-mode/child_mode.py "$@"\n' > /usr/local/bin/child-mode
chmod 755 /usr/local/bin/child-mode

if [[ ! -f /etc/child-mode/config.ini ]]; then
  cat > /etc/child-mode/config.ini <<CFGEOF
# Tryb dziecka – ustawienia. Po zmianie: sudo child-mode apply
# Dni: pn wt śr czw pt sob nd, zakresy: pn-pt, pn-sob; "codziennie".

[konto]
uzytkownik = $KONTO

[czas]
# Łączny czas przy komputerze na dzień w minutach (0 = bez limitu).
limit_dzienny = 120
# Godziny, w których wolno korzystać z komputera (poza nimi: wylogowanie).
pn-pt = 08:00-20:00
sob = 09:00-21:00
nd = 09:00-21:00

[aplikacje]
# nazwa = zawsze | nigdy | dni i godziny. Poza godzinami aplikacja jest zablokowana i zamykana.
# Działa dla aplikacji ze Snapa, Flatpaka i zwykłych programów.
firefox = nigdy
steam = pn-sob 15:30-16:30; nd 15:30-19:30

[strony]
# Rodzinny DNS (Cloudflare 1.1.1.3): blokuje strony dla dorosłych i złośliwe.
filtr_rodzinny = tak
# Własna lista, po przecinku (razem z poddomenami).
zablokowane = tiktok.com
CFGEOF
  chmod 644 /etc/child-mode/config.ini
  echo "    Utworzono /etc/child-mode/config.ini"
else
  echo "    Zostawiam istniejące /etc/child-mode/config.ini"
fi
child-mode check

echo "==> Wcześniejsze skrypty dla konta $KONTO"
child-mode cleanup

echo "==> Konto $KONTO nie może być administratorem"
for g in sudo admin; do
  if id -nG "$KONTO" | tr ' ' '\n' | grep -qx "$g"; then
    read -r -p "    $KONTO jest w grupie $g (mógłby wyłączyć kontrolę). Usunąć z grupy? [T/n] " ans
    if [[ ! "$ans" =~ ^[nN] ]]; then
      gpasswd -d "$KONTO" "$g" >/dev/null && echo "    Usunięto z $g."
    fi
  fi
done

echo "==> Przeglądarki: wyłączam DNS-over-HTTPS (inaczej filtr stron byłby omijany)"
python3 -c '
import json, os
path = "/etc/firefox/policies/policies.json"
os.makedirs(os.path.dirname(path), exist_ok=True)
try:
    data = json.load(open(path))
except (OSError, ValueError):
    data = {}
data.setdefault("policies", {})["DNSOverHTTPS"] = {"Enabled": False, "Locked": True}
json.dump(data, open(path, "w"), indent=2)
for d in ("/etc/opt/chrome/policies/managed", "/etc/chromium/policies/managed"):
    os.makedirs(d, exist_ok=True)
    json.dump({"DnsOverHttpsMode": "off"}, open(os.path.join(d, "child-mode.json"), "w"))
'

echo "==> Usługi systemd"
cat > "$UNITS/child-mode.service" <<'UNITEOF'
[Unit]
Description=Tryb dziecka - sprawdzenie co minutę

[Service]
Type=oneshot
ExecStart=/usr/local/bin/child-mode tick
UNITEOF
cat > "$UNITS/child-mode.timer" <<'UNITEOF'
[Unit]
Description=Tryb dziecka - co minutę

[Timer]
OnCalendar=*:*:00
AccuracySec=5s

[Install]
WantedBy=timers.target
UNITEOF
cat > "$UNITS/child-mode-dns.service" <<'UNITEOF'
[Unit]
Description=Tryb dziecka - filtr stron (DNS tylko dla konta dziecka)
After=network.target

[Service]
ExecStartPre=-/usr/sbin/ip addr add 127.0.0.77/32 dev lo
ExecStart=/usr/sbin/dnsmasq -k --conf-file=/etc/child-mode/dnsmasq.conf
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNITEOF
cat > "$UNITS/child-mode-net.service" <<'UNITEOF'
[Unit]
Description=Tryb dziecka - przekierowanie DNS konta dziecka
After=child-mode-dns.service network.target
Wants=child-mode-dns.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/bin/child-mode net-up
ExecStop=/usr/local/bin/child-mode net-down

[Install]
WantedBy=multi-user.target
UNITEOF
cat > "$UNITS/child-mode-api.service" <<'UNITEOF'
[Unit]
Description=Tryb dziecka - sterowanie z telefonu (NFC Start, tylko sieć lokalna)
After=network.target

[Service]
ExecStart=/usr/local/bin/child-mode serve
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNITEOF
systemctl daemon-reload
child-mode apply >/dev/null
systemctl enable child-mode-dns.service child-mode-net.service child-mode.timer child-mode-api.service >/dev/null
# restart = nowa wersja programu działa od razu (także po aktualizacji poprzedniej)
systemctl restart child-mode-dns.service child-mode-net.service child-mode-api.service child-mode.timer

if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  echo "==> Otwieram port 8766 w ufw tylko dla sieci lokalnych (telefon)"
  for net in 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12; do
    ufw allow from "$net" to any port 8766 proto tcp comment "child-mode" >/dev/null
  done
fi

sleep 1
for u in child-mode-dns.service child-mode.timer child-mode-api.service; do
  systemctl is-active --quiet "$u" || echo "!! $u nie działa: journalctl -u $u -n 30" >&2
done

echo
child-mode status
echo
echo "==> Sterowanie z telefonu: NFC Start -> zakładka Dziecko -> POŁĄCZ i zeskanuj kod:"
child-mode pair
echo
echo "Gotowe. Ustawienia z telefonu albo: sudo nano /etc/child-mode/config.ini + sudo child-mode apply"
echo "Stan: child-mode status   Kod QR ponownie: sudo child-mode pair   Odinstalowanie: sudo bash tryb-dziecka.sh --usun"
