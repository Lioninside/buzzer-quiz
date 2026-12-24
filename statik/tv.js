"use strict";
let stand = null, versatz = 0, codeText = null, davor = {}, ticks = null;

function codeMalen(leinwand, text) {
  const qr = qrcode(0, "M");
  qr.addData(text);
  qr.make();
  const n = qr.getModuleCount(), rand = 4, s = leinwand.getContext("2d");
  // Ganze Pixel pro Feld, sonst wird der Code unscharf und schlecht lesbar.
  const k = 12;
  leinwand.width = leinwand.height = (n + 2 * rand) * k;
  s.fillStyle = "#fff"; s.fillRect(0, 0, leinwand.width, leinwand.height);
  s.fillStyle = "#000";
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++)
    if (qr.isDark(y, x)) s.fillRect((x + rand) * k, (y + rand) * k, k, k);
}

const aktion = (name, mehr) => fetch("/api/tv", { method: "POST", body: JSON.stringify({ aktion: name, ...mehr }) }).catch(() => {});
const weiter = () => aktion("weiter", { nummer: stand.nummer, phase: stand.phase });
const ARTEN = { gemischt: "Kinder und Erwachsene gemischt", kinder: "Kinderfragen", erwachsene: "Erwachsenenfragen" };

function person(s, mitPunkten, klassen = {}) {
  const li = el("li", Object.keys(klassen).filter((k) => klassen[k]).join(" "));
  li.style.setProperty("--f", s.farbe);
  li.append(el("span", "punkt"), el("span", "name", s.name));
  if (mitPunkten) li.append(el("span", "zahl", s.punkte));
  return li;
}

function lobby(s) {
  if (s.adresse !== codeText) {
    codeText = s.adresse;
    $("qr").hidden = !codeText;
    $("adresse").textContent = codeText ? codeText.replace("http://", "") : "Kein WLAN gefunden. Bitte die Verbindung prüfen.";
    if (codeText) codeMalen($("qr"), codeText);
  }
  $("dabei").replaceChildren(...s.spieler.map((p) => person(p, false, { weg: !p.da })));
  const chef = s.spieler.find((p) => p.leitung);
  $("hinweis").textContent = chef ? `${s.anzahl} Fragen, ${ARTEN[s.auswahl]}. ${chef.name} startet das Spiel am Handy.`
    : "Handy im gleichen WLAN wie der Fernseher?";
}

function frage(s) {
  const dran = s.spieler.find((p) => p.dran), sieger = s.spieler.find((p) => p.sieger), l = $("lage");
  $("nummer").textContent = `Frage ${s.nummer} von ${s.anzahl}`;
  const text = { lesen: s.falsch.length || s.spieler.some((p) => p.gesperrt) ? "Falsch! Gleich weiter …" : "Lesen …", frei: "Buzzer frei!",
    antwort: dran && `${dran.name} antwortet`,
    aufloesung: s.pause ? "Pause" : sieger ? `Richtig, ${sieger.name}!` : "Aufgelöst" }[s.phase];
  if (l.textContent !== text) { l.className = ""; void l.offsetWidth; }
  l.textContent = text;
  l.className = s.phase === "aufloesung" && sieger && !s.pause ? "antwort" : s.phase;
  l.style.setProperty("--f", (dran || sieger || {}).farbe);
  $("text").textContent = s.frage;
  $("text").className = s.frage.length > 75 ? "lang" : "";
  $("optionen").replaceChildren(...s.optionen.map((o, i) => {
    const li = el("li", s.richtig === i ? "richtig" : s.falsch.includes(i) || s.richtig !== null ? "falsch" : "");
    li.style.setProperty("--f", `var(--${"abc"[i]})`);
    li.append(el("b", "", "ABC"[i]), el("span", "", o));
    return li;
  }));
  $("spieler").replaceChildren(...s.spieler.map((p) => person(p, true,
    { weg: !p.da, gesperrt: p.gesperrt, dran: p.dran, sieger: p.sieger && s.phase === "aufloesung" })));
}

function ende(s) {
  const best = Math.max(...s.spieler.map((p) => p.punkte));
  const vorne = s.spieler.filter((p) => p.punkte === best).map((p) => p.name);
  $("sieger").textContent = best === 0 ? "Das war knifflig!" : vorne.length > 3 ? "Gleichstand!"
    : `${vorne.join(" und ")} ${vorne.length > 1 ? "gewinnen" : "gewinnt"}!`;
  const n = s.spieler.length;
  $("rangliste").style.gridTemplateRows = `repeat(${n > 5 ? Math.ceil(n / 2) : n}, auto)`;
  $("rangliste").replaceChildren(...[...s.spieler].sort((a, b) => b.punkte - a.punkte)
    .map((p) => person(p, true, { erster: best > 0 && p.punkte === best })));
}

function tasten(s) {
  const k = [];
  if (s.phase === "lobby") k.push(["Starten (Leertaste)", () => aktion("start")], ["Spiel schliessen", schliessen]);
  else if (s.phase === "ende") k.push(["Nochmals (Leertaste)", () => aktion("start")], ["Neue Runde einrichten (Esc)", () => aktion("abbrechen")], ["Spiel schliessen", schliessen]);
  else {
    if (s.phase !== "antwort") k.push([s.phase === "aufloesung" ? "Nächste Frage (Leertaste)" : "Frage überspringen (Leertaste)", weiter]);
    k.push([s.pause ? "Weiterspielen (P)" : s.phase === "aufloesung" ? "Pause (P)" : "Pause nach dieser Frage (P)", () => aktion("pause")], ["Abbrechen (Esc)", () => aktion("abbrechen")]);
  }
  $("tasten").replaceChildren(...k.map(([t, f]) => { const b = el("button", "", t); b.tabIndex = -1; b.onclick = f; return b; }));
}
const schliessen = () => aktion("schliessen");
$("tasten").addEventListener("mousedown", (e) => e.preventDefault());
addEventListener("keydown", (e) => {
  if (e.repeat || e.ctrlKey || e.altKey || !stand) return;
  const aussen = stand.phase === "lobby" || stand.phase === "ende";
  if (e.key === " " || e.key === "Enter") { e.preventDefault(); aussen ? aktion("start") : weiter(); }
  else if (e.key === "p" || e.key === "P") aktion("pause");
  else if (e.key === "Escape") aktion("abbrechen");
});

function klaenge(s) {
  const jetzt = `${s.phase}/${s.nummer}`;
  if (davor.phase === undefined) return;          // Seite frisch geladen
  if (s.phase === "lobby" && s.spieler.length > davor.zahl) Klang.beitritt();
  if (jetzt === davor.jetzt) return;
  if (s.phase === "lesen") davor.phase === "antwort" ? Klang.falsch() : Klang.frage();
  if (s.phase === "frei") Klang.frei();
  if (s.phase === "antwort") Klang.buzzer(s.spieler.findIndex((p) => p.dran));
  if (s.phase === "aufloesung") s.spieler.some((p) => p.sieger) ? Klang.richtig() : davor.phase === "antwort" ? Klang.falsch() : Klang.niemand();
  if (s.phase === "ende") Klang.ende();
}

function zeigen(s) {
  stand = s;
  versatz = s.jetzt - performance.now();
  const laeuft = !["lobby", "ende"].includes(s.phase);
  $("lobby").hidden = s.phase !== "lobby"; $("frage").hidden = !laeuft; $("ende").hidden = s.phase !== "ende";
  if (s.phase === "lobby") lobby(s); else if (laeuft) frage(s); else ende(s);
  tasten(s);
  klaenge(s);
  davor = { phase: s.phase, jetzt: `${s.phase}/${s.nummer}`, zahl: s.spieler.length };
  uhr();
}
function uhr() {
  if (!stand) return;
  const rest = Math.max(0, Math.ceil((stand.bis - versatz - performance.now()) / 1000));
  const zeigt = stand.phase === "antwort" || (stand.phase === "frei" && rest <= 10);
  $("uhr").textContent = zeigt ? rest : "";
  if (zeigt && ticks !== rest && stand.phase === "antwort") Klang.tick();
  ticks = zeigt ? rest : null;
}
setInterval(uhr, 100);

verbinden("/ereignisse/tv", { stand: zeigen, verbunden: (ja) => { $("stoerung").hidden = ja; } });
