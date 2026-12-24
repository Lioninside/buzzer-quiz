"use strict";
const k = new URLSearchParams(location.search).get("k") || "";
let id = "", name = "";
// Ohne HTTPS gibt es kein crypto.randomUUID; im privaten Modus evtl. keinen Speicher.
try { id = localStorage.getItem("buzzer-id") || ""; name = localStorage.getItem("buzzer-name") || ""; } catch { /* dann eben neu */ }
if (!id) id = Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2);
const merken = () => { try { localStorage.setItem("buzzer-id", id); localStorage.setItem("buzzer-name", name); } catch { /* gilt bis zum Neuladen */ } };
merken();

let stand = null, umbenennen = false, gedrueckt = false, zuFrueh = 0, ruheBis = 0;
const senden = (d) => fetch("/api", { method: "POST", body: JSON.stringify({ ...d, id, k }) });
const aktion = (was, mehr) => senden({ aktion: was, ...mehr }).catch(() => { $("stoerung").hidden = false; });

// ---------------------------------------------------------------- Uhr
// Unterschied zwischen Server- und Handyuhr. Die schnellste Messung ist die
// genaueste; alte verfallen, weil Handyuhren mit der Zeit abweichen.
let messungen = [];
async function uhrVergleichen() {
  if (document.hidden) return;
  const los = performance.now();
  try {
    const r = await senden({ aktion: "uhr" });
    if (!r.ok) return;
    const server = parseFloat(await r.text()), da = performance.now();
    messungen.push({ weg: da - los, versatz: server - (los + da) / 2, um: da });
    messungen = messungen.filter((m) => da - m.um < 60000).slice(-30);
  } catch { /* naechstes Mal */ }
}
const serverzeit = (t = performance.now()) =>
  t + (messungen.length ? messungen.reduce((a, b) => (b.weg < a.weg ? b : a)).versatz : stand.versatz);
setInterval(uhrVergleichen, 4000);
// Im Schlaf steht die Uhr mancher Handys still, die alten Messungen sind dann falsch.
document.addEventListener("visibilitychange", () => { messungen = []; uhrVergleichen(); });

// ---------------------------------------------------------------- Bildschirm wach halten
// Die eigentliche Schnittstelle dafuer gibt es nur mit HTTPS; NoSleep spielt
// stattdessen ein unsichtbares Video. Das darf erst nach einem Tipp starten
// und haelt an, wenn die Seite im Hintergrund war.
const wach = new NoSleep();
const wachhalten = () => {
  const v = wach.noSleepVideo;
  if (!wach.isEnabled || (v && v.paused)) Promise.resolve(wach.enable()).catch(() => {});
};
document.addEventListener("click", wachhalten);
document.addEventListener("touchend", wachhalten);

// ---------------------------------------------------------------- Buzzer
function lage() {
  const s = stand;
  if (s.sieger && s.phase === "aufloesung") return ["sieg", "Richtig! +1"];
  if (s.gesperrt) return ["zu", s.phase === "aufloesung" ? "Nächstes Mal!" : "Leider falsch"];
  if (s.phase === "aufloesung") return ["zu", s.pause ? "Pause" : "Schau auf den Fernseher"];
  if (s.phase === "antwort") return ["zu", `${s.wer} antwortet`];
  if (gedrueckt) return ["gedrueckt", "Gedrückt!"];
  if (performance.now() < zuFrueh) return ["zu", "Zu früh!"];
  // Das Handy schaltet selbst um, ohne auf die Nachricht vom Server zu warten.
  if (s.phase === "frei" || (s.phase === "lesen" && serverzeit() >= s.bis)) return ["bereit", "BUZZER"];
  return ["zu", "Lesen …"];
}
function buzzerZeigen() {
  if (!stand || $("spiel").hidden || stand.dran) return;
  const [klasse, text] = lage();
  if ($("buzzer").className !== klasse) $("buzzer").className = klasse;
  if ($("buzzertext").textContent !== text) $("buzzertext").textContent = text;
}
setInterval(buzzerZeigen, 30);

$("buzzer").addEventListener("pointerdown", (e) => {
  e.preventDefault();
  const zeit = serverzeit(), art = lage()[0];
  if (art === "bereit") {
    gedrueckt = true;
    if (navigator.vibrate) navigator.vibrate(60);
    senden({ aktion: "buzzer", nummer: stand.nummer, zeit })
      .then((r) => { if (!r.ok) gedrueckt = false; }, () => { gedrueckt = false; $("stoerung").hidden = false; });
  } else if (stand.phase === "lesen" && !stand.gesperrt) zuFrueh = performance.now() + 1000;   // gegen Dauerdruecken
  buzzerZeigen();
});

// ---------------------------------------------------------------- Anzeige
function seite(welche) {
  if ($(welche).hidden) ruheBis = performance.now() + 400;      // Doppeltipps nach einem Seitenwechsel
  for (const m of document.querySelectorAll("main")) m.hidden = m.id !== welche;
}
document.addEventListener("click", (e) => {
  if (performance.now() < ruheBis) { e.stopPropagation(); e.preventDefault(); }
}, true);

function zeigen(s) {
  const vorher = stand;
  stand = s;
  if (s.phase !== "frei" && s.phase !== "lesen") gedrueckt = false;   // naechste Gelegenheit
  s.versatz = s.jetzt - performance.now();
  if (!messungen.length) uhrVergleichen();
  // Wer beim Start gerade schlief, kommt von selbst wieder dazu.
  if (!s.dabei && vorher && vorher.dabei && !umbenennen) { aktion("beitreten", { name }); return; }
  if (!s.dabei || umbenennen) {
    if ($("beitreten").hidden) { $("name").value = name; seite("beitreten"); }
    return;
  }
  document.documentElement.style.setProperty("--f", s.farbe);
  document.querySelectorAll(".ich").forEach((e) => { e.textContent = s.name; });
  const chef = s.leitung;
  if (s.phase === "lobby") {
    seite("lobby");
    $("chef").hidden = !chef;
    $("warten").textContent = chef ? `${s.zahl} ${s.zahl === 1 ? "Handy ist" : "Handys sind"} dabei. Du startest, wenn alle da sind.` : "Du bist dabei! Gleich geht es los.";
    for (const feld of ["auswahl", "anzahl"]) for (const b of $(feld).children) b.className = b.dataset.wert === String(s[feld]) ? "an" : "";
    return;
  }
  if (s.phase === "ende") {
    seite("ende");
    $("endstand").textContent = `Du hast ${s.punkte} ${s.punkte === 1 ? "Punkt" : "Punkte"}. Rangliste am Fernseher.`;
    for (const b of ["nochmals", "einrichten", "feierabend"]) $(b).hidden = !chef;
    return;
  }
  seite("spiel");
  $("punkte").textContent = `${s.punkte} ${s.punkte === 1 ? "Punkt" : "Punkte"}`;
  $("buzzer").hidden = s.dran; $("antworten").hidden = !s.dran;
  if (s.dran && !(vorher && vorher.dran && vorher.nummer === s.nummer)) {
    $("antworten").replaceChildren(...s.optionen.map((o, i) => {
      const b = el("button", "", `${"ABC"[i]}  ${o}`);
      b.style.background = `var(--${"abc"[i]})`;
      b.disabled = s.falsch.includes(i);
      b.onclick = async () => {
        const knoepfe = [...$("antworten").children];
        for (const x of knoepfe) x.disabled = x !== b;
        const r = await aktion("antwort", { wahl: i });
        if (!r) knoepfe.forEach((x, j) => { x.disabled = s.falsch.includes(j); });    // nicht angekommen
      };
      return b;
    }));
    ruheBis = performance.now() + 350;          // der Finger liegt noch vom Buzzern da
  }
  $("leitung").hidden = !chef || s.dran;
  $("weiter").textContent = s.phase === "aufloesung" ? "Nächste Frage" : "Überspringen";
  $("weiter").disabled = s.phase === "antwort";
  $("pause").textContent = s.pause ? "Weiterspielen" : "Pause";
  buzzerZeigen();
}

// ---------------------------------------------------------------- Knoepfe
$("formular").onsubmit = async (e) => {
  e.preventDefault();
  const neu = $("name").value.trim();
  if (!neu) { $("name").focus(); return; }
  name = neu; merken();
  umbenennen = false;
  $("name").blur();
  const r = await aktion("beitreten", { name });
  $("voll").hidden = !r || r.ok;
};
$("umbenennen").onclick = () => { umbenennen = true; zeigen(stand); };
for (const feld of ["auswahl", "anzahl"]) for (const b of $(feld).children)
  b.onclick = () => aktion("einstellen", { [feld]: feld === "anzahl" ? +b.dataset.wert : b.dataset.wert });
$("start").onclick = $("nochmals").onclick = () => aktion("start");
$("weiter").onclick = () => aktion("weiter", { nummer: stand.nummer, phase: stand.phase });
$("pause").onclick = () => aktion("pause");
$("abbrechen").onclick = () => { if (confirm("Spiel abbrechen? Die Punkte sind dann weg.")) aktion("abbrechen"); };
$("einrichten").onclick = () => aktion("abbrechen");
$("schliessen").onclick = $("feierabend").onclick = () => { if (confirm("Spiel am Fernseher schliessen?")) aktion("schliessen"); };
document.addEventListener("gesturestart", (e) => e.preventDefault());

if (!k) $("hinweistext").textContent = "Bitte den QR-Code am Fernseher scannen.";
else verbinden(`/ereignisse/handy?k=${encodeURIComponent(k)}&id=${id}`, {
  stand: zeigen,
  verbunden: (ja) => { $("stoerung").hidden = ja; },
  schluss: () => { stand = null; seite("hinweis"); $("hinweistext").textContent = "Das Spiel ist zu. Bis zum nächsten Mal!"; },
});
