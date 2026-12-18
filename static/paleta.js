// Ctrl+K: un recuadro para saltar a cualquier cosa sin tocar el mouse.
"use strict";

(() => {
  const paleta = document.getElementById("paleta");
  if (!paleta) return;
  const campo = document.getElementById("paleta-campo");
  const resultados = () => [...paleta.querySelectorAll("a[data-resultado]")];

  function abrir() {
    const formulario = document.getElementById("dialogo");
    if (formulario.open) return; // no se interrumpe una carga a medias
    if (!paleta.open) paleta.showModal();
    campo.focus();
    campo.select();
  }

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      e.stopPropagation();
      abrir();
    }
  }, true);

  document.addEventListener("click", (e) => {
    if (e.target.closest("#abrir-paleta, [data-abrir-paleta]")) abrir();
    if (e.target === paleta) paleta.close(); // clic afuera
  });

  paleta.addEventListener("keydown", (e) => {
    const lista = resultados();
    const actual = lista.indexOf(document.activeElement);
    if (e.key === "ArrowDown" && lista.length) {
      e.preventDefault();
      lista[Math.min(actual + 1, lista.length - 1)].focus();
    } else if (e.key === "ArrowUp" && actual >= 0) {
      e.preventDefault();
      if (actual === 0) campo.focus();
      else lista[actual - 1].focus();
    }
  });
})();
