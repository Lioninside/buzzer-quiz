#!/usr/bin/env python3
"""Buzzer-Quiz: Fragen am Fernseher, jedes Handy ist ein Buzzer.

Ein Prozess, nur Standardbibliothek:
  * die Klasse Quiz kennt als einzige den Stand,
  * ein HTTP-Server schickt ihn per Server-Sent Events an Fernseher und Handys,
    die antworten mit POST /api,
  * Firefox zeigt die Fernsehseite im Vollbild.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import random
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ORT = Path(__file__).resolve().parent
STAND = Path(os.environ.get("BUZZER_STAND", "~/.config/buzzer-quiz/stand.json")).expanduser()
PROFIL = Path(os.environ.get("BUZZER_PROFIL", "~/.mozilla/firefox-buzzer-quiz")).expanduser()

SPIELER_MAX = 10
ANZAHLEN = (10, 15, 20)
AUSWAHLEN = ("gemischt", "kinder", "erwachsene")
FARBEN = ("#ff6b4a", "#2fa8ff", "#3ddc97", "#ffd166", "#c08bff",
          "#ff8fc7", "#4de1e1", "#ff9f43", "#b8e04a", "#d7dbe8")

FREI = 20.0           # so lange darf gebuzzert werden
ANTWORT = 8.0         # Zeit fuer die Antwort nach dem Buzzern
AUFLOESUNG = 7.0
SAMMELN = 0.2         # auf Buzzer warten, die langsamer durchs WLAN kommen
RUECKSTAND = 0.4      # so weit darf ein Handy seinen Druck zurueckdatieren
KOERPER_MAX = 16 * 1024

TYPEN = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8"}


def fragen_lesen(ordner: Path) -> dict[str, list[dict]]:
    return {art: json.loads((ordner / f"{art}.json").read_text(encoding="utf-8"))
            for art in ("kinder", "erwachsene")}


class Quiz:
    """Der ganze Stand. Jede Methode laeuft unter self.sperre.

    Phasen: lobby -> lesen -> frei -> antwort -> aufloesung -> lesen ... -> ende
    Nach einer falschen Antwort geht es von antwort zurueck zu lesen, sehr kurz.
    """

    def __init__(self, fragen: dict[str, list[dict]], stand: Path):
        self.sperre = threading.RLock()
        self.fragen = fragen
        self.datei = stand
        self.hoerer: list[Hoerer] = []
        self.schluss = threading.Event()
        self.jetzt = time.monotonic     # im Test ersetzt
        self.auswahl, self.anzahl = "gemischt", 10
        self.gespielt: set[str] = set()
        self.token = secrets.token_hex(4)
        self._laden()
        self.adresse = ""
        self.spieler: dict[str, dict] = {}
        self._lobby()

    # --- Gemerktes: Einstellungen und schon gespielte Fragen -----------------

    def _laden(self) -> None:
        try:
            d = json.loads(self.datei.read_text(encoding="utf-8"))
            self._einstellen(d)
            self.gespielt = {str(f) for f in d.get("gespielt", [])}
            if re.fullmatch(r"[0-9a-f]{8}", str(d.get("token"))):
                self.token = d["token"]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as fehler:
            print(f"Stand nicht lesbar, starte mit Vorgaben: {fehler}", file=sys.stderr)

    def _speichern(self) -> None:
        d = {"auswahl": self.auswahl, "anzahl": self.anzahl, "token": self.token,
             "gespielt": sorted(self.gespielt)}
        try:
            self.datei.parent.mkdir(parents=True, exist_ok=True)
            neu = self.datei.with_suffix(".neu")
            neu.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            neu.replace(self.datei)
        except OSError as fehler:
            print(f"Stand nicht gespeichert: {fehler}", file=sys.stderr)

    def _einstellen(self, d: dict) -> None:
        if d.get("auswahl") in AUSWAHLEN:
            self.auswahl = d["auswahl"]
        if d.get("anzahl") in ANZAHLEN:
            self.anzahl = d["anzahl"]

    # --- Spieler -------------------------------------------------------------

    def _da(self, kennung: str) -> bool:
        return any(h.kennung == kennung for h in self.hoerer)

    @property
    def leitung(self) -> str:
        """Das zuerst beigetretene Handy, das gerade verbunden ist."""
        return next((k for k in self.spieler if self._da(k)), "")

    def _beitreten(self, kennung: str, name) -> bool:
        name = " ".join(str(name).split())[:14]
        if not name:
            return False
        if kennung in self.spieler:
            self.spieler[kennung]["name"] = name
            return True
        if len(self.spieler) >= SPIELER_MAX:
            weg = next((k for k in self.spieler if not self._da(k)), None)
            if weg is None or self.phase != "lobby":
                return False
            del self.spieler[weg]
        belegt = {s["farbe"] for s in self.spieler.values()}
        self.spieler[kennung] = {"name": name, "punkte": 0,
                                 "farbe": next(f for f in FARBEN if f not in belegt)}
        return True

    # --- Ablauf --------------------------------------------------------------

    def _lobby(self) -> None:
        self.phase = "lobby"
        self.nummer = 0
        self.frage: dict | None = None
        self.optionen: list[str] = []
        self.pause = False
        self.bis = 0.0              # wann die Phase von selbst endet
        self._frage_leeren()

    def _frage_leeren(self) -> None:
        self.falsch: list[int] = []
        self.gesperrt: set[str] = set()
        self.buzzer: dict[str, float] = {}
        self.dran = ""
        self.sieger = ""

    def _ziehen(self) -> dict:
        art = self.auswahl
        if art == "gemischt":       # abwechselnd, damit beide gleich oft drankommen
            art = ("kinder", "erwachsene")[self.nummer % 2]
        alle = self.fragen[art]
        frei = [f for f in alle if f["frage"] not in self.gespielt]
        if not frei:
            self.gespielt.difference_update(f["frage"] for f in alle)
            frei = [f for f in alle if f is not self.frage] or alle
        frage = random.choice(frei)
        self.gespielt.add(frage["frage"])
        self._speichern()
        return frage

    def _naechste(self) -> None:
        if self.nummer >= self.anzahl:
            self.phase = "ende"
            return
        self.frage = self._ziehen()
        self.nummer += 1
        self.optionen = random.sample([self.frage["antwort"], *self.frage["falsch"]], 3)
        self._frage_leeren()
        # Je laenger der Text, desto laenger bleiben die Buzzer zu.
        zeichen = len(self.frage["frage"]) + sum(map(len, self.optionen))
        self._lesen(max(4.0, min(8.0, 2 + zeichen / 25)))

    def _lesen(self, sekunden: float) -> None:
        self.phase = "lesen"
        self.buzzer = {}
        self.dran = ""
        self.bis = self.jetzt() + sekunden

    def _aufloesen(self) -> None:
        self.phase = "aufloesung"
        self.dran = ""
        self.bis = self.jetzt() + AUFLOESUNG

    def _daneben(self, wahl: int | None) -> None:
        self.gesperrt.add(self.dran)
        if wahl is not None:
            self.falsch.append(wahl)
        uebrig = [k for k in self.spieler if k not in self.gesperrt and self._da(k)]
        # Nach zwei falschen Antworten waere die dritte geschenkt.
        if len(self.falsch) >= 2 or not uebrig:
            self._aufloesen()
        else:
            self._lesen(1.5)

    def takt(self) -> None:
        """Alles, was mit der Zeit von selbst geschieht."""
        with self.sperre:
            jetzt, vorher = self.jetzt(), self.phase
            if self.phase == "lesen" and jetzt >= self.bis:
                self.phase, self.bis = "frei", self.bis + FREI
                self.frei_ab = self.bis - FREI
            elif self.phase == "frei" and self.buzzer:
                if jetzt >= self.sammeln_bis:
                    self.dran = min(self.buzzer, key=self.buzzer.get)
                    self.phase, self.bis = "antwort", jetzt + ANTWORT
            elif self.phase == "frei" and jetzt >= self.bis:
                self._aufloesen()
            elif self.phase == "antwort" and jetzt >= self.bis:
                self._daneben(None)
            elif (self.phase == "aufloesung" and jetzt >= self.bis
                  and not self.pause and self.leitung):
                self._naechste()
            if self.phase != vorher:
                self.melden()

    def buzzern(self, kennung: str, zeit) -> bool:
        """zeit: Moment des Drucks in Serverzeit (ms), vom Handy umgerechnet.

        Verglichen wird der Druck und nicht die Ankunft, sonst gewaenne das
        Handy mit dem besseren Empfang."""
        self.takt()
        if self.phase != "frei" or kennung in self.gesperrt or kennung in self.buzzer:
            return False
        jetzt = self.jetzt()
        gedrueckt = zeit / 1000 if type(zeit) in (int, float) else jetzt
        gedrueckt = max(jetzt - RUECKSTAND, min(jetzt, gedrueckt))
        if gedrueckt < self.frei_ab:
            return False
        if not self.buzzer:
            self.sammeln_bis = jetzt + SAMMELN
        self.buzzer[kennung] = gedrueckt
        return True

    def aktion(self, kennung: str, d: dict, fernseher: bool = False) -> bool:
        """Eine Eingabe. False: passt nicht (mehr) zum Stand."""
        with self.sperre:
            was = d.get("aktion")
            if not fernseher:
                if was == "beitreten":
                    if not self._beitreten(kennung, d.get("name")):
                        return False
                    self.melden()
                    return True
                if kennung not in self.spieler:
                    return False
                if was == "buzzer":
                    return d.get("nummer") == self.nummer and self.buzzern(kennung, d.get("zeit"))
                if was == "antwort":
                    return self._antworten(kennung, d.get("wahl"))
                if kennung != self.leitung:
                    return False
            return self._leiten(was, d)

    def _antworten(self, kennung: str, wahl) -> bool:
        if (self.phase != "antwort" or kennung != self.dran or type(wahl) is not int
                or not 0 <= wahl < 3 or wahl in self.falsch):
            return False
        if self.optionen[wahl] == self.frage["antwort"]:
            self.spieler[kennung]["punkte"] += 1
            self.sieger = kennung
            self._aufloesen()
        else:
            self._daneben(wahl)
        self.melden()
        return True

    def _leiten(self, was, d: dict) -> bool:
        if was == "einstellen" and self.phase == "lobby":
            self._einstellen(d)
        elif was == "start" and self.phase in ("lobby", "ende"):
            self.spieler = {k: s for k, s in self.spieler.items() if self._da(k)}
            if not self.spieler:
                return False
            for s in self.spieler.values():
                s["punkte"] = 0
            self._lobby()
            self._naechste()
        elif was == "weiter" and d.get("nummer") == self.nummer and d.get("phase") == self.phase:
            if self.phase == "aufloesung":
                self.pause = False
                self._naechste()
            elif self.phase in ("lesen", "frei") and not self.buzzer:
                self._aufloesen()   # Frage ueberspringen
            else:
                return False
        elif was == "pause" and self.phase not in ("lobby", "ende"):
            self.pause = not self.pause
            if self.phase == "aufloesung" and not self.pause:
                self._naechste()
        elif was == "abbrechen" and self.phase != "lobby":
            self._lobby()
        elif was == "schliessen" and self.phase in ("lobby", "ende"):
            self.schluss.set()
        else:
            return False
        self.melden()
        return True

    # --- Verteilen -----------------------------------------------------------

    def sicht(self, h: "Hoerer") -> dict:
        d = {"phase": self.phase, "nummer": self.nummer, "anzahl": self.anzahl,
             "auswahl": self.auswahl, "pause": self.pause,
             "jetzt": self.jetzt() * 1000, "bis": self.bis * 1000}
        aufgeloest = self.phase == "aufloesung"
        if h.rolle == "tv":
            d.update(
                adresse=f"{self.adresse}/?k={self.token}" if self.adresse else "",
                frage=self.frage["frage"] if self.frage else "", optionen=self.optionen,
                falsch=self.falsch,
                # Die Loesung geht erst raus, wenn sie gezeigt wird.
                richtig=self.optionen.index(self.frage["antwort"]) if aufgeloest else None,
                spieler=[{**s, "da": self._da(k), "gesperrt": k in self.gesperrt,
                          "dran": k == self.dran, "sieger": k == self.sieger,
                          "leitung": k == self.leitung} for k, s in self.spieler.items()])
            return d
        ich = self.spieler.get(h.kennung)
        d.update(dabei=bool(ich), leitung=h.kennung == self.leitung, zahl=len(self.spieler))
        if ich:
            d.update(name=ich["name"], farbe=ich["farbe"], punkte=ich["punkte"],
                     gesperrt=h.kennung in self.gesperrt, dran=h.kennung == self.dran,
                     sieger=h.kennung == self.sieger, falsch=self.falsch,
                     wer=self.spieler[self.dran]["name"] if self.dran else "")
            if h.kennung == self.dran:
                d["optionen"] = self.optionen
        return d

    def melden(self) -> None:
        with self.sperre:
            for h in self.hoerer:
                h.senden("stand", self.sicht(h))

    def anmelden(self, h: "Hoerer") -> None:
        with self.sperre:
            self.hoerer.append(h)
            self.melden()

    def abmelden(self, h: "Hoerer") -> None:
        with self.sperre:
            if h in self.hoerer:
                self.hoerer.remove(h)
                self.melden()

    def adresse_setzen(self, adresse: str) -> None:
        with self.sperre:
            if adresse != self.adresse:
                self.adresse = adresse
                self.melden()


class Hoerer:
    """Eine offene Verbindung zu Fernseher oder Handy."""

    def __init__(self, rolle: str, kennung: str = ""):
        self.rolle, self.kennung = rolle, kennung
        self.post: queue.Queue = queue.Queue(maxsize=5000)
        self.zu = False

    def senden(self, art: str, daten) -> None:
        # Sofort zu Text machen: die Listen aendern sich danach weiter.
        text = f"event: {art}\ndata: {json.dumps(daten, ensure_ascii=False)}\n\n"
        try:
            self.post.put_nowait(text.encode())
        except queue.Full:
            self.zu = True         # verbindet sich neu und holt den ganzen Stand


def handler(quiz: Quiz):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True
        timeout = 60

        def log_message(self, *_):
            pass

        def _antwort(self, code: int, inhalt: bytes = b"", typ: str = "text/plain; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(inhalt)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(inhalt)

        def _lokal(self) -> bool:
            return self.client_address[0].startswith("127.")

        def do_GET(self):
            url = urlsplit(self.path)
            frage = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path == "/":
                return self._datei("handy.html")
            if url.path == "/tv":
                return self._datei("tv.html") if self._lokal() else self._antwort(403)
            if url.path.startswith("/statik/"):
                return self._datei(url.path[len("/statik/"):])
            if url.path == "/ereignisse/tv":
                return self._ereignisse(Hoerer("tv")) if self._lokal() else self._antwort(403)
            if url.path == "/ereignisse/handy":
                if frage.get("k") != quiz.token or not frage.get("id"):
                    return self._antwort(403)
                return self._ereignisse(Hoerer("handy", frage["id"][:40]))
            return self._antwort(404)

        def _datei(self, name: str):
            pfad = ORT / "statik" / name
            if not re.fullmatch(r"[a-z]+\.(html|js|css)", name) or not pfad.is_file():
                return self._antwort(404)
            return self._antwort(200, pfad.read_bytes(), TYPEN[pfad.suffix])

        def _ereignisse(self, h: Hoerer):
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            # Ein Handy ohne WLAN meldet sich nicht ab: nach 10 s ohne Antwort ist es weg.
            if hasattr(socket, "TCP_USER_TIMEOUT"):
                self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, 10000)
            quiz.anmelden(h)
            try:
                while not h.zu and not quiz.schluss.is_set():
                    try:
                        self.wfile.write(h.post.get(timeout=3))
                    except queue.Empty:
                        # Haelt die Leitung offen und merkt, wenn sie weg ist.
                        self.wfile.write(b"event: puls\ndata: 0\n\n")
                while not h.zu and not h.post.empty():
                    self.wfile.write(h.post.get_nowait())
                if quiz.schluss.is_set():
                    self.wfile.write(b"event: schluss\ndata: 0\n\n")
            except OSError:
                pass
            finally:
                quiz.abmelden(h)

        def do_POST(self):
            try:
                laenge = int(self.headers.get("Content-Length", 0))
            except ValueError:
                laenge = -1
            if self.path not in ("/api", "/api/tv") or not 0 <= laenge <= KOERPER_MAX:
                self.close_connection = True
                return self._antwort(404)
            roh = self.rfile.read(laenge)
            tv = self.path == "/api/tv"
            if tv and not self._lokal():
                return self._antwort(403)
            try:
                d = json.loads(roh)
                kennung = "" if tv else str(d["id"])[:40]
                token = quiz.token if tv else d["k"]
                was = d["aktion"]
            except (ValueError, KeyError, TypeError):
                return self._antwort(400)
            if token != quiz.token or not (tv or kennung):
                return self._antwort(403)
            if was == "uhr":        # Uhrenvergleich fuer faires Buzzern
                return self._antwort(200, f"{quiz.jetzt() * 1000:.3f}".encode())
            return self._antwort(200 if quiz.aktion(kennung, d, tv) else 409)

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # Ein Handy, das mitten im Satz weggeht, ist kein Fehler.
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)


def eigene_ip() -> str:
    """Adresse im WLAN, ohne ein Paket zu schicken. Leer, wenn es keine gibt."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        ip = s.getsockname()[0]
        if not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        s.close()
    # Kein Weg nach draussen, das lokale Netz kann trotzdem stehen.
    try:
        aus = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return next((ip for ip in aus.split() if "." in ip and not ip.startswith("127.")), "")


class Browser:
    """Firefox im Vollbild, mit eigenem Profil.

    Beim Beenden darf kein Firefox uebrig bleiben: der Bilderrahmen haelt jedes
    laufende Firefox fuer seinen Kiosk. Gesucht wird deshalb nach dem Profil und
    nicht nur nach dem gestarteten Prozess, der ein Wrapper sein kann.
    """

    def __init__(self, url: str):
        PROFIL.mkdir(parents=True, exist_ok=True)
        (PROFIL / "user.js").write_bytes((ORT / "firefox-user.js").read_bytes())
        self.prozess = subprocess.Popen(
            ["firefox", "--no-remote", "--new-instance", "--kiosk", "--profile", str(PROFIL), url],
            stdin=subprocess.DEVNULL)

    def _pids(self) -> list[int]:
        pids = []
        for eintrag in Path("/proc").iterdir():
            if not eintrag.name.isdigit() or int(eintrag.name) == os.getpid():
                continue
            try:
                if str(PROFIL).encode() in (eintrag / "cmdline").read_bytes().split(b"\0"):
                    pids.append(int(eintrag.name))
            except OSError:
                continue
        return pids

    def laeuft(self) -> bool:
        return self.prozess.poll() is None or bool(self._pids())

    def beenden(self) -> None:
        for sig, frist in ((signal.SIGTERM, 6), (signal.SIGKILL, 2)):
            for pid in self._pids():
                try:
                    os.kill(pid, sig)
                except OSError:
                    pass
            bis = time.monotonic() + frist
            while time.monotonic() < bis:
                if not self.laeuft():
                    return
                time.sleep(0.1)


def main() -> int:
    ap = argparse.ArgumentParser(description="Buzzer-Quiz: jedes Handy ist ein Buzzer")
    ap.add_argument("--port", type=int, default=8792)
    ap.add_argument("--ohne-browser", action="store_true", help="nur der Server, zum Entwickeln")
    args = ap.parse_args()

    quiz = Quiz(fragen_lesen(ORT / "fragen"), STAND)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: quiz.schluss.set())
    try:
        server = Server(("0.0.0.0", args.port), handler(quiz))
    except OSError as fehler:
        print(f"Port {args.port} ist nicht frei – laeuft das Spiel schon? ({fehler})", file=sys.stderr)
        return 1
    threading.Thread(target=server.serve_forever, daemon=True).start()

    browser = None
    try:
        if args.ohne_browser:
            print(f"Fernseher: http://127.0.0.1:{args.port}/tv", flush=True)
        else:
            browser = Browser(f"http://127.0.0.1:{args.port}/tv")
        naechste = 0.0
        while not quiz.schluss.wait(0.04):
            quiz.takt()
            if browser and browser.prozess.poll() is not None and not browser.laeuft():
                break
            if time.monotonic() >= naechste:
                naechste = time.monotonic() + 5
                ip = os.environ.get("BUZZER_IP") or eigene_ip()
                quiz.adresse_setzen(f"http://{ip}:{args.port}" if ip else "")
        time.sleep(0.4 if quiz.schluss.is_set() else 0)   # Abschied noch zustellen
    except FileNotFoundError:
        print("Firefox nicht gefunden.", file=sys.stderr)
        return 1
    finally:
        quiz.schluss.set()
        if browser:
            browser.beenden()
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
