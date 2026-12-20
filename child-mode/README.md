# Tryb dziecka (Ubuntu)

Kontrola rodzicielska dla jednego konta: limit dzienny, godziny, aplikacje (Snap, Flatpak, zwykłe), filtr stron, sterowanie z telefonu (NFC Start, zakładka Dziecko).

- Instalacja / aktualizacja: `sudo bash tryb-dziecka.sh [--konto stef]`
- Kod QR dla telefonu: `sudo child-mode pair` (nowy token: `--nowy`)
- Stan: `child-mode status`, odinstalowanie: `sudo bash tryb-dziecka.sh --usun`
- Budowanie instalatora: `python3 build.py` (head.sh + child_mode.py + tail.sh)

Serwer dla telefonu (port 8766, tylko sieć lokalna, token w `/etc/child-mode/api.json` z uprawnieniami 600 – konto dziecka go nie odczyta): `GET /status`, `GET/PUT /config`, `POST /bonus {"minutes":30}`, `POST /block {"until":"21:00"} | {"minutes":60} | {"clear":true}`, `POST /pause {"paused":true}`, `POST /logout`.
