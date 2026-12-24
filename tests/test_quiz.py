#!/usr/bin/env python3
"""Selbsttest ohne Browser und Netz.  Aufruf: python3 tests/test_quiz.py"""

import http.client
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ORT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ORT))
sys.dont_write_bytecode = True
import server  # noqa: E402

FRAGEN = {art: [{"frage": f"{art} {i}?", "antwort": "ja", "falsch": ["nein", "nie"]} for i in range(12)]
          for art in ("kinder", "erwachsene")}


class Basis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.datei = Path(self.tmp.name) / "x" / "stand.json"
        self.quiz = self.neu()
        self.zeit = 1000.0
        self.quiz.jetzt = lambda: self.zeit
        self.hoerer = {}
        for k in "abc":
            self.dazu(k)

    def neu(self):
        return server.Quiz(FRAGEN, self.datei)

    def dazu(self, k):
        self.hoerer[k] = server.Hoerer("handy", k)
        self.quiz.anmelden(self.hoerer[k])
        return self.tu(k, "beitreten", name=k.upper())

    def tu(self, wer, aktion, **mehr):
        return self.quiz.aktion(wer, {"aktion": aktion, **mehr})

    def warten(self, sekunden):
        self.zeit += sekunden
        self.quiz.takt()

    def frei(self):
        self.warten(self.quiz.bis - self.zeit)
        self.assertEqual(self.quiz.phase, "frei")

    def buzzer(self, wer, vor=0.0):
        return self.tu(wer, "buzzer", nummer=self.quiz.nummer, zeit=(self.zeit - vor) * 1000)

    def dran(self, wer):
        self.assertTrue(self.buzzer(wer))
        self.warten(0.25)
        self.assertEqual((self.quiz.phase, self.quiz.dran), ("antwort", wer))

    def wahl(self, richtig):
        q = self.quiz
        return next(i for i, o in enumerate(q.optionen)
                    if (o == "ja") == richtig and i not in q.falsch)


class Ablauf(Basis):
    def test_ganzes_spiel(self):
        self.assertTrue(self.tu("a", "start"))
        for n in range(1, 11):
            self.assertEqual(self.quiz.nummer, n)
            self.frei()
            self.dran("b")
            self.assertTrue(self.tu("b", "antwort", wahl=self.wahl(True)))
            self.assertEqual(self.quiz.phase, "aufloesung")
            self.warten(server.AUFLOESUNG)
        self.assertEqual(self.quiz.phase, "ende")
        self.assertEqual([s["punkte"] for s in self.quiz.spieler.values()], [0, 10, 0])
        self.assertTrue(self.tu("a", "start"))
        self.assertEqual([s["punkte"] for s in self.quiz.spieler.values()], [0, 0, 0])

    def test_falsch_sperrt_und_andere_duerfen(self):
        self.tu("a", "start")
        self.frei()
        self.dran("a")
        self.assertTrue(self.tu("a", "antwort", wahl=self.wahl(False)))
        self.assertEqual(self.quiz.phase, "lesen")
        self.frei()
        self.assertFalse(self.buzzer("a"))
        self.dran("b")
        self.assertFalse(self.tu("b", "antwort", wahl=self.quiz.falsch[0]))
        self.assertTrue(self.tu("b", "antwort", wahl=self.wahl(False)))
        self.assertEqual(self.quiz.phase, "aufloesung")      # die dritte waere geschenkt
        self.assertEqual(sum(s["punkte"] for s in self.quiz.spieler.values()), 0)

    def test_antwortzeit_laeuft_ab(self):
        self.tu("a", "start")
        self.frei()
        for wer in "abc":
            self.dran(wer)
            self.warten(server.ANTWORT)
            self.assertIn(wer, self.quiz.gesperrt)
            if wer != "c":
                self.frei()
        self.assertEqual(self.quiz.phase, "aufloesung")

    def test_niemand_buzzert(self):
        self.tu("a", "start")
        self.frei()
        self.warten(server.FREI)
        self.assertEqual(self.quiz.phase, "aufloesung")

    def test_pause_ueberspringen_abbrechen(self):
        self.tu("a", "start")
        self.assertTrue(self.tu("a", "weiter", nummer=1, phase="lesen"))
        self.assertFalse(self.tu("a", "weiter", nummer=1, phase="lesen"))   # doppelt getippt
        self.tu("a", "pause")
        self.warten(60)
        self.assertEqual((self.quiz.phase, self.quiz.nummer), ("aufloesung", 1))
        self.tu("a", "pause")
        self.assertEqual(self.quiz.nummer, 2)
        self.assertTrue(self.tu("a", "abbrechen"))
        self.assertEqual(self.quiz.phase, "lobby")


class Fairness(Basis):
    def setUp(self):
        super().setUp()
        self.tu("a", "start")
        self.frei()
        self.warten(1)

    def test_druck_zaehlt_nicht_ankunft(self):
        self.assertTrue(self.buzzer("a", vor=0.01))
        self.zeit += 0.1
        self.assertTrue(self.buzzer("b", vor=0.15))     # frueher gedrueckt, spaeter da
        self.warten(0.15)
        self.assertEqual(self.quiz.dran, "b")

    def test_schummeln_hat_grenzen(self):
        self.assertTrue(self.buzzer("a", vor=0.3))
        self.zeit += 0.19
        self.assertTrue(self.tu("b", "buzzer", nummer=1, zeit=0))
        self.assertGreaterEqual(self.quiz.buzzer["b"], self.zeit - server.RUECKSTAND)
        self.assertTrue(self.tu("c", "buzzer", nummer=1, zeit="x"))

    def test_zu_frueh_und_falsche_frage(self):
        self.tu("a", "weiter", nummer=1, phase="frei")
        self.tu("a", "weiter", nummer=1, phase="aufloesung")
        self.assertFalse(self.buzzer("a"))
        self.frei()
        self.assertFalse(self.buzzer("a", vor=0.1))      # vor der Freigabe gedrueckt
        self.assertFalse(self.tu("a", "buzzer", nummer=1, zeit=self.zeit * 1000))
        self.assertTrue(self.buzzer("a"))


class Spieler(Basis):
    def test_nur_die_leitung_steuert(self):
        self.assertFalse(self.tu("b", "start"))
        self.assertFalse(self.tu("fremd", "start"))
        self.quiz.abmelden(self.hoerer["a"])
        self.assertEqual(self.quiz.leitung, "b")
        self.assertTrue(self.tu("b", "start"))
        self.assertNotIn("a", self.quiz.spieler)

    def test_wiederkommen_behaelt_punkte(self):
        self.tu("a", "start")
        self.quiz.spieler["b"]["punkte"] = 3
        self.quiz.abmelden(self.hoerer["b"])
        self.dazu("b")
        self.assertEqual(self.quiz.spieler["b"]["punkte"], 3)

    def test_hoechstens_zehn(self):
        for i in range(7):
            self.assertTrue(self.dazu(f"x{i}"))
        self.assertFalse(self.dazu("zuviel"))
        self.assertEqual(len({s["farbe"] for s in self.quiz.spieler.values()}), 10)
        self.quiz.abmelden(self.hoerer["x3"])
        self.assertTrue(self.tu("zuviel", "beitreten", name="Neu"))

    def test_loesung_bleibt_geheim(self):
        tv = server.Hoerer("tv")
        self.tu("a", "start")
        self.frei()
        self.assertIsNone(self.quiz.sicht(tv)["richtig"])
        self.dran("a")
        self.assertNotIn("antwort", json.dumps(self.quiz.sicht(tv)).replace('"phase": "antwort"', ""))
        self.assertIn("optionen", self.quiz.sicht(self.hoerer["a"]))
        self.assertNotIn("optionen", self.quiz.sicht(self.hoerer["b"]))


class Fragen(Basis):
    def test_keine_wiederholung_auch_nach_neustart(self):
        self.tu("a", "einstellen", auswahl="kinder", anzahl=10)
        gesehen = []
        for quiz in (self.quiz, None):
            quiz = quiz or self.neu()
            self.assertEqual(quiz.auswahl, "kinder")
            gesehen += [quiz._ziehen()["frage"] for _ in range(6)]
        self.assertEqual(len(set(gesehen)), 12)
        self.assertTrue(quiz._ziehen())                  # alle durch, beginnt von vorn

    def test_gemischt_wechselt_ab(self):
        self.tu("a", "start")
        arten = []
        for _ in range(10):
            arten.append(self.quiz.frage["frage"].split()[0])
            self.quiz._naechste()
        self.assertEqual(arten.count("kinder"), 5)

    def test_kaputter_stand(self):
        self.datei.parent.mkdir()
        self.datei.write_text("{kaputt")
        self.assertEqual(self.neu().auswahl, "gemischt")

    def test_fragendateien(self):
        alle = [f for liste in server.fragen_lesen(ORT / "fragen").values() for f in liste]
        self.assertEqual(len({f["frage"] for f in alle}), len(alle))
        for f in alle:
            texte = [f["antwort"], *f["falsch"]]
            self.assertEqual((set(f), len(texte)), ({"frage", "antwort", "falsch"}, 3), f)
            self.assertEqual(len({t.lower() for t in texte}), 3, f)
            self.assertNotRegex(" ".join([f["frage"], *texte]), "[ß—]")


class Prozess(unittest.TestCase):
    def test_start_zugang_und_ende_ohne_rest_firefox(self):
        with tempfile.TemporaryDirectory() as tmp:
            falsch = Path(tmp) / "firefox"
            # Wie ein Wrapper: das eigentliche Firefox laeuft losgeloest weiter.
            falsch.write_text('#!/bin/bash\nsetsid bash -c \'while :; do sleep 0.2; done\' "$@" &\n')
            falsch.chmod(0o755)
            profil = f"{tmp}/profil"
            p = subprocess.Popen([ORT / "buzzer-quiz", "--port", "8799"], env={
                **os.environ, "PATH": f"{tmp}:{os.environ['PATH']}", "BUZZER_PROFIL": profil,
                "BUZZER_STAND": f"{tmp}/stand.json", "BUZZER_IP": "127.0.0.1"})
            try:
                time.sleep(1)
                self.assertIsNone(p.poll())
                self.assertEqual(self.post("/api", {"id": "x", "k": "falsch", "aktion": "start"}), 403)
                self.assertEqual(self.post("/api", []), 400)
                self.assertEqual(self.post("/api/tv", {"aktion": "start"}), 409)      # niemand da
                self.assertEqual(self.post("/api/tv", {"aktion": "schliessen"}), 200)
                self.assertEqual(p.wait(12), 0)
                rest = subprocess.run(["pgrep", "-f", profil], capture_output=True, text=True).stdout
                self.assertEqual(rest, "")
            finally:
                p.kill()

    def post(self, pfad, d):
        c = http.client.HTTPConnection("127.0.0.1", 8799, timeout=5)
        c.request("POST", pfad, json.dumps(d))
        status = c.getresponse().status
        c.close()
        return status


if __name__ == "__main__":
    unittest.main()
