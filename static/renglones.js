// "Otros conceptos": un renglón por concepto, con su importe, en lugar de escribir todo junto.
// Guarda en el mismo campo de texto, como «Concepto: importe» por renglón. Sin este archivo
// se escribe a mano en ese formato.
"use strict";

(() => {
  function armar(area) {
    if (area.dataset.renglonesListo) return;
    area.dataset.renglonesListo = "1";
    const caja = document.createElement("div");
    caja.className = "renglones";
    const agregar = document.createElement("button");
    agregar.type = "button";
    agregar.className = "boton suave chico";
    agregar.textContent = "+ Agregar concepto";
    area.hidden = true;
    area.after(caja, agregar);

    const escribir = () => {
      area.value = [...caja.querySelectorAll(".renglon")]
        .map((r) => [r.querySelector(".concepto").value.trim().replace(/:/g, " "), r.querySelector(".importe").value.trim()])
        .filter(([c, i]) => c || i)
        .map(([c, i]) => `${c}: ${i}`).join(String.fromCharCode(10));
      area.dispatchEvent(new Event("input", { bubbles: true }));
    };

    const renglon = (concepto = "", importe = "") => {
      const fila = document.createElement("div");
      fila.className = "renglon";
      fila.innerHTML = '<input class="concepto" type="text" placeholder="Concepto (ej. Horas extra)" aria-label="Concepto">'
        + '<input class="importe" type="text" inputmode="decimal" placeholder="Importe" aria-label="Importe">'
        + '<button type="button" class="boton suave chico" aria-label="Quitar este concepto">✕</button>';
      fila.querySelector(".concepto").value = concepto;
      fila.querySelector(".importe").value = importe;
      fila.querySelector("button").addEventListener("click", () => { fila.remove(); escribir(); });
      fila.addEventListener("input", escribir);
      caja.append(fila);
      return fila;
    };

    for (const linea of area.value.split(/\r?\n/)) {
      if (!linea.trim()) continue;
      const i = linea.lastIndexOf(":");
      renglon(i >= 0 ? linea.slice(0, i).trim() : linea.trim(), i >= 0 ? linea.slice(i + 1).trim() : "");
    }
    if (!caja.children.length) renglon();
    agregar.addEventListener("click", () => renglon().querySelector(".concepto").focus());
  }

  const armarTodo = (raiz = document) => raiz.querySelectorAll("textarea[data-renglones]").forEach(armar);
  document.addEventListener("DOMContentLoaded", () => armarTodo());
  document.addEventListener("htmx:afterSwap", (e) => armarTodo(e.detail.target));
})();
