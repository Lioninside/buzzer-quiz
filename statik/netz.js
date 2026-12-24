"use strict";
// Verbindung zum Server, die sich selbst wieder aufbaut. Der Browser gaebe
// nach manchen Fehlern auf, darum nicht auf EventSource allein verlassen.
function verbinden(url, { stand, schluss, verbunden }) {
  let quelle, puls, zuEnde = false;
  const los = () => {
    clearTimeout(puls);
    if (quelle) quelle.close();
    if (zuEnde) return;
    quelle = new EventSource(url);
    const lebt = () => {
      clearTimeout(puls);
      puls = setTimeout(() => { verbunden(false); los(); }, 9000);
    };
    lebt();
    quelle.addEventListener("puls", lebt);
    quelle.addEventListener("stand", (e) => { lebt(); verbunden(true); stand(JSON.parse(e.data)); });
    quelle.addEventListener("schluss", () => {
      zuEnde = true; clearTimeout(puls); quelle.close(); if (schluss) schluss();
    });
    quelle.onerror = () => {
      quelle.close(); clearTimeout(puls); verbunden(false);
      puls = setTimeout(los, 1500);
    };
  };
  // Bildschirm aus heisst weg: sonst bliebe ein schlafendes Handy in der Leitung.
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) return los();
    clearTimeout(puls);
    if (quelle) quelle.close();
  });
  los();
}

// Text immer ueber textContent: Namen kommen von aussen.
function el(name, klasse, text) {
  const e = document.createElement(name);
  if (klasse) e.className = klasse;
  if (text !== undefined) e.textContent = text;
  return e;
}
const $ = (id) => document.getElementById(id);
