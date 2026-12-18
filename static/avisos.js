// Activar y desactivar los avisos en este equipo (pantalla Mi cuenta → Avisos).
"use strict";

(() => {
  const caja = document.getElementById("este-equipo");
  if (!caja) return;
  const estado = document.getElementById("estado-equipo");
  const activar = document.getElementById("activar-avisos");
  const desactivar = document.getElementById("desactivar-avisos");
  const iphone = document.getElementById("instrucciones-iphone");
  const csrf = document.querySelector("[name=csrfmiddlewaretoken]")?.value;
  const clave = caja.dataset.clave;

  const esIOS = /iPhone|iPad|iPod/.test(navigator.userAgent)
    || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const instalada = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone;

  function mostrar(texto, puedeActivar, puedeDesactivar) {
    estado.textContent = texto;
    activar.hidden = !puedeActivar;
    desactivar.hidden = !puedeDesactivar;
  }

  function bytes(base64) {
    const relleno = "=".repeat((4 - (base64.length % 4)) % 4);
    const crudo = atob((base64 + relleno).replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(crudo, (c) => c.charCodeAt(0));
  }

  function equipo() {
    const ua = navigator.userAgent;
    const sistema = /Android/.test(ua) ? "Android" : esIOS ? "iPhone o iPad"
      : /Windows/.test(ua) ? "Windows" : /Mac/.test(ua) ? "Mac" : /Linux/.test(ua) ? "Linux" : "Equipo";
    const navegador = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox"
      : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "navegador";
    return `${navegador} en ${sistema}`;
  }

  async function enviar(url, datos) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify(datos),
    });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "No se pudo guardar.");
  }

  async function revisar() {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
      if (esIOS && !instalada) {
        iphone.hidden = false;
        return mostrar("En iPhone, primero agregá Foja a la pantalla de inicio.", false, false);
      }
      return mostrar("Este navegador no puede recibir avisos.", false, false);
    }
    if (!clave) return mostrar("Los avisos todavía no están configurados en el servidor.", false, false);
    if (Notification.permission === "denied") {
      return mostrar("Bloqueaste los avisos para Foja. Habilitalos desde los permisos del navegador.", false, false);
    }
    const registro = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    const actual = await registro.pushManager.getSubscription();
    if (actual) mostrar("Este equipo recibe avisos.", false, true);
    else mostrar("Este equipo no recibe avisos.", true, false);
  }

  activar.addEventListener("click", async () => {
    activar.disabled = true;
    try {
      const permiso = await Notification.requestPermission();
      if (permiso !== "granted") return revisar();
      const registro = await navigator.serviceWorker.ready;
      const suscripcion = await registro.pushManager.subscribe({
        userVisibleOnly: true, applicationServerKey: bytes(clave),
      });
      await enviar(caja.dataset.suscribir, { ...suscripcion.toJSON(), equipo: equipo() });
      location.reload();
    } catch (error) {
      mostrar(`No se pudo activar: ${error.message}`, true, false);
    } finally {
      activar.disabled = false;
    }
  });

  desactivar.addEventListener("click", async () => {
    const registro = await navigator.serviceWorker.ready;
    const suscripcion = await registro.pushManager.getSubscription();
    if (suscripcion) {
      await enviar(caja.dataset.quitar, { endpoint: suscripcion.endpoint }).catch(() => {});
      await suscripcion.unsubscribe();
    }
    location.reload();
  });

  revisar().catch((error) => mostrar(`No se pudo revisar: ${error.message}`, false, false));
})();
