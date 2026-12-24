// Alle Geraeusche werden gerechnet, es gibt keine Tondateien.
"use strict";
const Klang = (() => {
  let ctx, laut;
  function bereit() {
    if (!ctx) {
      const Kontext = window.AudioContext || window.webkitAudioContext;
      if (!Kontext) return false;
      ctx = new Kontext();
      laut = ctx.createGain();
      laut.gain.value = 0.35;
      laut.connect(ctx.destination);
    }
    if (ctx.state === "suspended") ctx.resume();
    return true;
  }
  function ton(von, bis, ab, dauer, { form = "triangle", staerke = 0.6 } = {}) {
    const t = ctx.currentTime + ab, o = ctx.createOscillator(), g = ctx.createGain();
    o.type = form;
    o.frequency.setValueAtTime(von, t);
    o.frequency.exponentialRampToValueAtTime(bis, t + dauer);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(staerke, t + 0.015);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dauer);
    o.connect(g).connect(laut);
    o.start(t); o.stop(t + dauer + 0.05);
  }
  const folge = (toene, schritt, dauer, mehr) => toene.forEach((f, i) => ton(f, f, i * schritt, dauer, mehr));
  const spiele = (f) => (...a) => { if (bereit()) f(...a); };
  return {
    beitritt: spiele(() => ton(420, 840, 0, 0.18, { form: "sine" })),
    frage: spiele(() => folge([392, 494, 587], 0.09, 0.16)),
    frei: spiele(() => ton(880, 880, 0, 0.28, { form: "square", staerke: 0.3 })),
    // Jeder Platz hat seinen eigenen Buzzerton.
    buzzer: spiele((i) => { const f = 150 * 1.19 ** (i % 10); ton(f, f, 0, 0.45, { form: "sawtooth", staerke: 0.7 }); ton(f * 1.5, f * 1.5, 0, 0.45, { form: "square", staerke: 0.25 }); }),
    tick: spiele(() => ton(900, 900, 0, 0.05, { staerke: 0.25 })),
    richtig: spiele(() => { folge([523, 659, 784], 0.1, 0.18); [523, 659, 784, 1047].forEach((f) => ton(f, f, 0.32, 0.9, { form: "sawtooth", staerke: 0.13 })); }),
    falsch: spiele(() => { ton(230, 150, 0, 0.3, { form: "sawtooth", staerke: 0.5 }); ton(180, 90, 0.3, 0.5, { form: "sawtooth", staerke: 0.5 }); }),
    niemand: spiele(() => folge([392, 370, 349, 330], 0.2, 0.24)),
    ende: spiele(() => { folge([523, 523, 523, 659, 784], 0.14, 0.2, { form: "square", staerke: 0.25 }); [523, 659, 784, 1047].forEach((f) => ton(f, f, 0.8, 1.4, { form: "sawtooth", staerke: 0.14 })); }),
  };
})();
