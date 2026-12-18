// Claro u oscuro. Se carga antes que la página para que no parpadee.
"use strict";

(() => {
  const raiz = document.documentElement;
  const sistema = window.matchMedia("(prefers-color-scheme: dark)");

  function guardado() {
    try {
      const valor = localStorage.getItem("tema");
      return valor === "claro" || valor === "oscuro" ? valor : null;
    } catch {
      return null; // navegador sin almacenamiento
    }
  }

  // El botón muestra el sol en modo oscuro y la luna en el claro (ver iconos.svg).
  function marcar(boton, oscuro) {
    const uso = boton.querySelector("use");
    if (uso) uso.setAttribute("href", uso.getAttribute("href").replace(/#.*$/, oscuro ? "#sol" : "#luna"));
    boton.title = oscuro ? "Pasar a modo claro" : "Pasar a modo oscuro";
    boton.setAttribute("aria-label", boton.title);
  }

  const aplicar = () => {
    raiz.dataset.tema = guardado() || (sistema.matches ? "oscuro" : "claro");
    const boton = document.getElementById("cambiar-tema");
    if (boton) marcar(boton, raiz.dataset.tema === "oscuro");
  };

  aplicar();
  sistema.addEventListener("change", aplicar);
  document.addEventListener("DOMContentLoaded", aplicar);
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#cambiar-tema")) return;
    const nuevo = raiz.dataset.tema === "oscuro" ? "claro" : "oscuro";
    try {
      localStorage.setItem("tema", nuevo);
    } catch {
      // sin almacenamiento: vale solo para esta pantalla
    }
    raiz.dataset.tema = nuevo;
    marcar(document.getElementById("cambiar-tema"), nuevo === "oscuro");
  });
})();
