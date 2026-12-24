# Buzzer-Quiz

Quiz für das Wohnzimmer: Die Frage steht am Fernseher, jedes Handy ist ein
Buzzer. Wer zuerst drückt, antwortet.

Läuft auf Linux Mint im Heimnetz, ohne Internet, ohne App und ohne Konto.
Nötig sind nur Python 3 und Firefox.

## Spielen

```bash
./buzzer-quiz
```

1. Handys ins gleiche WLAN wie der Fernseher, QR-Code scannen, Name eintippen.
   Zwei bis zehn Handys; ein Handy pro Team geht auch.
2. Das zuerst beigetretene Handy leitet: Fragen und Anzahl wählen, starten.
3. Frage lesen, buzzern, A, B oder C antippen.

Richtig gibt einen Punkt. Falsch oder zu langsam: für diese Frage gesperrt, die
anderen dürfen weiter. Minuspunkte gibt es nicht.

Am Fernseher geht alles auch mit Maus oder Tastatur: Leertaste = starten oder
nächste Frage, `P` = Pause, `Esc` = abbrechen.

Einstellungen und schon gespielte Fragen bleiben auf dem Rechner in
`~/.config/buzzer-quiz/stand.json`, damit sich nichts wiederholt.

## Fragen ändern

`fragen/kinder.json` und `fragen/erwachsene.json`, eine Frage pro Zeile mit
einer richtigen und zwei falschen Antworten.

## Wenn etwas klemmt

| Problem | Lösung |
|---|---|
| Handy lädt die Seite nicht | Gleiches WLAN? Kein Gäste-WLAN: das trennt die Geräte. Ist die Firewall an: `sudo ufw allow 8792/tcp` |
| Mehrere Netze, falsche Adresse im Code | `BUZZER_IP=192.168.1.20 ./buzzer-quiz` |
| Handy schaltet den Bildschirm aus | Einschalten genügt, Name und Punkte bleiben. Sonst die Bildschirmsperre länger einstellen |
| «Port 8792 ist nicht frei» | Das Spiel läuft schon |

## Entwickeln

```bash
python3 tests/test_quiz.py
./buzzer-quiz --ohne-browser
```

Der zweite Befehl startet nur den Server; Fernsehseite im Browser unter
`http://127.0.0.1:8792/tv`.

| Datei | Aufgabe |
|---|---|
| `server.py` | Spielregeln, HTTP-Server, Firefox starten und beenden |
| `statik/tv.*`, `statik/handy.*` | die beiden Oberflächen |
| `statik/netz.js`, `statik/klang.js` | Verbindung, Töne |
| `statik/qrcode.js` | [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) 1.4.4, MIT-Lizenz, unverändert |
| `statik/nosleep.js` | [NoSleep.js](https://github.com/richtr/NoSleep.js) 0.12.0, MIT-Lizenz, unverändert |
