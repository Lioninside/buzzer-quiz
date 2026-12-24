# Buzzer-Quiz

Siehe `README.md`. Regeln für Änderungen:

- **Öffentliches Repo:** keine Namen, Adressen oder andere persönliche Angaben, auch nicht in Fragen oder falschen Antworten.
- Eigenständig: keine Verbindung zu einem anderen Quiz, die Fragen liegen nur hier.
- Nur Python-Standardbibliothek, kein Build, keine Ressourcen aus dem Internet.
- Nur `Quiz` in `server.py` kennt den Stand; die Seiten zeigen ihn bloss an.
- Die Lösung geht erst zur Auflösung an den Fernseher (`Quiz.sicht`), nie vorher.
- Beim Buzzern zählt der Moment des Drucks, nicht die Ankunft (`Quiz.buzzern`).
- Beim Beenden darf kein Firefox übrig bleiben, sonst startet der Bilderrahmen nicht richtig.
- Texte in Schweizer Schreibweise: `ss` statt Eszett, Halbgeviertstrich.
- Test: `python3 tests/test_quiz.py`
