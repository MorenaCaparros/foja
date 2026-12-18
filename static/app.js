// Comodidades de las pantallas. Todo sigue funcionando sin este archivo, salvo los recuadros.
"use strict";

const dialogo = document.getElementById("dialogo");
const contenido = document.getElementById("dialogo-contenido");
const avisoError = document.getElementById("aviso-error");
let conCambios = false;
let soltados = null;

const normalizar = (t) =>
  t.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().trim();

// Los enlaces con data-dialogo se abren en un recuadro, sin salir de la pantalla.
// Pregunta con un recuadro de Foja (en lugar del aviso del navegador). Devuelve una promesa.
window.Foja = window.Foja || {};
window.Foja.confirmar = ({ titulo, texto, si = "Sí", no = "Cancelar" }) => new Promise((resolver) => {
  const d = document.getElementById("confirmacion");
  if (!d) { resolver(window.confirm(`${titulo}
${texto}`)); return; }
  d.querySelector("h2").textContent = titulo;
  d.querySelector("p").textContent = texto;
  d.querySelector("[value=si]").textContent = si;
  d.querySelector("[value=no]").textContent = no;
  const responder = (valor) => { d.close(); resolver(valor); };
  d.onclick = (e) => {
    const boton = e.target.closest("button[value]");
    if (boton) responder(boton.value === "si");
    else if (e.target === d) responder(false);
  };
  d.oncancel = (e) => { e.preventDefault(); responder(false); };
  d.showModal();
  d.querySelector("[value=no]").focus();
});

let abierta = null;  // dirección del recuadro abierto

function abrir(url) {
  avisoError.hidden = true;
  abierta = new URL(url, location.href).pathname;
  htmx.ajax("GET", url, { target: contenido, swap: "innerHTML" });
}

// Borradores: si se cierra tocando afuera o con Esc, lo escrito queda guardado mientras
// la página siga abierta (solo en memoria: no se guarda nada en el equipo).
const borradores = new Map();
const guardables = () => [...contenido.querySelectorAll("input, select, textarea")]
  .filter((c) => c.name && !["hidden", "password", "file", "submit", "button"].includes(c.type));

function guardarBorrador() {
  if (!abierta || !conCambios) return;
  borradores.set(abierta, guardables().map((c) => [c.name, c.type, c.type === "checkbox" || c.type === "radio" ? c.checked : c.value, c.value]));
}

function recuperarBorrador() {
  const datos = abierta && borradores.get(abierta);
  if (!datos) return;
  const campos = guardables();
  for (const [nombre, tipo, valor, original] of datos) {
    const campo = campos.find((c) => c.name === nombre && (tipo !== "radio" || c.value === original));
    if (!campo) continue;
    if (tipo === "checkbox" || tipo === "radio") campo.checked = valor;
    else campo.value = valor;
  }
  conCambios = true;
  const nota = document.createElement("p");
  nota.className = "nota-borrador";
  nota.innerHTML = 'Recuperamos lo que habías escrito. <button type="button" class="enlace" data-descartar-borrador>Empezar de cero</button>';
  contenido.querySelector("form")?.prepend(nota);
}

contenido.addEventListener("click", (e) => {
  if (!e.target.closest("[data-descartar-borrador]")) return;
  borradores.delete(abierta);
  conCambios = false;
  abrir(abierta);
});
// Grupos de campos que dependen de una elección (por ejemplo, persona nueva o ya cargada).
function mostrarSegunQuien(raiz = document) {
  const elegido = raiz.querySelector("input[name=quien]:checked");
  if (!elegido) return;
  raiz.querySelectorAll("[data-quien]").forEach((g) => { g.hidden = g.dataset.quien !== elegido.value; });
}
document.addEventListener("change", (e) => {
  if (e.target.matches("input[name=quien]")) mostrarSegunQuien(e.target.form);
});
document.addEventListener("htmx:afterSwap", () => mostrarSegunQuien(contenido));
mostrarSegunQuien();

// "Seleccionar todos" y el botón que dice cuántos hay elegidos.
function contarSeleccion(form) {
  const casillas = [...document.querySelectorAll(`input[type=checkbox][form="${form.id}"]`)];
  const elegidas = casillas.filter((c) => c.checked).length;
  const boton = form.querySelector("[data-cuenta-seleccion]");
  if (boton) {
    boton.disabled = elegidas === 0;
    boton.textContent = boton.textContent.replace(/ \(\d+\)$/, "") + (elegidas ? ` (${elegidas})` : "");
  }
  const todos = form.querySelector("[data-seleccionar-todos]");
  if (todos) {
    todos.checked = casillas.length > 0 && elegidas === casillas.length;
    todos.indeterminate = elegidas > 0 && elegidas < casillas.length;
  }
}
document.addEventListener("change", (e) => {
  const todos = e.target.closest("[data-seleccionar-todos]");
  if (todos) {
    document.querySelectorAll(`input[type=checkbox][form="${todos.form.id}"]`).forEach((c) => { c.checked = todos.checked; });
    contarSeleccion(todos.form);
  } else if (e.target.matches("input[type=checkbox][form]")) {
    const form = document.getElementById(e.target.getAttribute("form"));
    if (form) contarSeleccion(form);
  }
});

// Al enviar, el borrador ya no hace falta.
contenido.addEventListener("submit", () => borradores.delete(abierta));

// Tocar fuera del recuadro lo cierra, guardando lo escrito.
dialogo.addEventListener("click", (e) => {
  if (e.target !== dialogo) return;
  const r = dialogo.getBoundingClientRect();
  const afuera = e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  if (afuera) cerrarGuardando();
});

function cerrarGuardando() {
  guardarBorrador();
  cerrar(true);
}

// Si hay algo escrito, se pregunta dentro del mismo recuadro (no con el aviso del navegador).
const confirmarCierre = document.getElementById("confirmar-cierre");

function cerrar(forzar = false) {
  if (conCambios && !forzar && confirmarCierre) {
    confirmarCierre.hidden = false;
    confirmarCierre.querySelector("[data-seguir]").focus();
    return;
  }
  if (confirmarCierre) confirmarCierre.hidden = true;
  conCambios = false;
  dialogo.close();
}

confirmarCierre?.addEventListener("click", (e) => {
  if (e.target.closest("[data-descartar]")) {
    borradores.delete(abierta);
    cerrar(true);
  }
  if (e.target.closest("[data-seguir]")) {
    confirmarCierre.hidden = true;
    contenido.querySelector("input:not([type=hidden]), select, textarea")?.focus();
  }
});

document.addEventListener("click", (e) => {
  const enlace = e.target.closest("a[data-dialogo]");
  if (enlace && window.htmx && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
    e.preventDefault();
    soltados = null;
    abrir(enlace.href);
  }
  if (e.target.closest("[data-cerrar]")) {
    if (!conCambios) borradores.delete(abierta);
    cerrar();
  }
  if (e.target.closest("[data-imprimir]")) window.print();
});

document.addEventListener("htmx:afterSwap", (e) => {
  if (e.detail.target !== contenido) return;
  if (confirmarCierre) confirmarCierre.hidden = true;
  if (!dialogo.open) {
    conCambios = false;
    dialogo.showModal();
    recuperarBorrador();
  }
  const archivos = contenido.querySelector("input[type=file]");
  if (archivos && soltados) {
    archivos.files = soltados;
    soltados = null;
    conCambios = true;
  }
  const foco = contenido.querySelector("[autofocus], .con-error input, input:not([type=hidden]), select, textarea");
  if (foco) foco.focus();
});

contenido.addEventListener("input", (e) => {
  if (!e.target.matches("[data-sin-enviar]")) conCambios = true;
});

// Los menús de arriba se cierran al tocar afuera, al irse con el teclado o con Esc.
const menus = document.querySelectorAll("details.menu");
const cerrarMenus = (menos) =>
  menus.forEach((m) => { if (m !== menos) m.open = false; });

document.addEventListener("click", (e) => cerrarMenus(e.target.closest("details.menu")));
document.addEventListener("focusin", (e) => cerrarMenus(e.target.closest("details.menu")));
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  const abierto = [...menus].find((m) => m.open);
  if (!abierto) return;
  abierto.open = false;
  abierto.querySelector("summary").focus();
});

// Esc cierra como tocar afuera: guarda lo escrito para la próxima vez.
dialogo.addEventListener("cancel", (e) => {
  e.preventDefault();
  if (confirmarCierre && !confirmarCierre.hidden) confirmarCierre.hidden = true;  // Esc = seguir editando
  else cerrarGuardando();
});

function mostrarError(texto) {
  if (dialogo.open) dialogo.close();
  avisoError.textContent = texto;
  avisoError.hidden = false;
  avisoError.scrollIntoView({ block: "nearest" });
}
document.addEventListener("htmx:responseError", (e) => {
  const codigo = e.detail.xhr.status;
  if (codigo === 403) mostrarError("No tenés permiso para hacer eso. Si la sesión venció, recargá la página.");
  else mostrarError(`No se pudo completar (error ${codigo}). Revisá si quedó guardado antes de repetir.`);
});
document.addEventListener("htmx:sendError", () =>
  mostrarError("No hay conexión con el servidor del estudio. No se guardó."));

document.addEventListener("keydown", (e) => {
  const buscador = document.getElementById("busqueda");
  const escribiendo = e.target.matches("input, textarea, select");

  if (e.key === "/" && !escribiendo && !dialogo.open && buscador) {
    e.preventDefault();
    buscador.focus();
    buscador.select();
    return;
  }
  // Enter en el buscador de personas del recuadro no envía el formulario.
  if (e.key === "Enter" && e.target.matches("[data-sin-enviar]")) e.preventDefault();

  // Flechas para recorrer resultados y Enter para abrir.
  const filas = [...document.querySelectorAll("a[data-fila]")];
  if (!filas.length || dialogo.open) return;
  const actual = filas.indexOf(document.activeElement);
  const enBuscador = e.target.matches("[data-abre-primero]");
  if (e.key === "ArrowDown" && (enBuscador || actual >= 0)) {
    e.preventDefault();
    filas[Math.min(actual + 1, filas.length - 1)].focus();
  } else if (e.key === "ArrowUp" && actual >= 0) {
    e.preventDefault();
    if (actual === 0) buscador.focus();
    else filas[actual - 1].focus();
  } else if (e.key === "Enter" && enBuscador) {
    e.preventDefault();
    // Se piden los resultados de lo escrito antes de abrir, por si todavía no llegaron.
    const form = e.target.form;
    htmx.ajax("GET", `${form.getAttribute("action")}?${new URLSearchParams(new FormData(form))}`,
      { target: "#resultados", swap: "innerHTML" })
      .then(() => document.querySelector("a[data-fila]")?.click());
  }
});

// Filtros que se aplican apenas se elige una opción (por ejemplo, la agenda de una persona).
document.addEventListener("change", (e) => {
  if (e.target.matches("[data-enviar-al-cambiar]")) e.target.form.requestSubmit();
});

// Elegir un plazo frecuente completa los días.
document.addEventListener("change", (e) => {
  if (!e.target.matches("select[name=plazo]")) return;
  e.target.form.querySelector("[name=dias]").value =
    e.target.selectedOptions[0]?.dataset.dias || "";
});

// Copiar el resultado. Fuera de la PC principal (sin HTTPS) no hay portapapeles moderno.
document.querySelectorAll("[data-copiar]").forEach((boton) => {
  const origen = document.getElementById(boton.dataset.copiar);
  boton.hidden = false;
  boton.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(origen.value);
    } catch {
      origen.hidden = false;
      origen.select();
      const copiado = document.execCommand("copy");
      if (!copiado) return; // queda a la vista, seleccionado, para copiarlo a mano
      origen.hidden = true;
    }
    boton.textContent = "Copiado";
  });
});

// Un clic suma la palabra clave ya usada al campo, sin repetirla.
document.addEventListener("click", (e) => {
  const boton = e.target.closest("button[data-clave]");
  if (!boton) return;
  const campo = boton.closest("form").querySelector("[name=palabras_clave]");
  const claves = campo.value.split(",").map((c) => c.trim()).filter(Boolean);
  if (!claves.some((c) => normalizar(c) === normalizar(boton.dataset.clave))) {
    claves.push(boton.dataset.clave);
    campo.value = claves.join(", ");
    conCambios = true;
  }
});

// Buscar dentro de la historia de una causa, sin ir al servidor.
const filtroHistoria = document.getElementById("busqueda-historia");
if (filtroHistoria) {
  filtroHistoria.addEventListener("input", () => {
    const palabras = normalizar(filtroHistoria.value).split(/\s+/).filter(Boolean);
    let visibles = 0;
    const items = document.querySelectorAll(".historia li[data-texto]");
    items.forEach((li) => {
      li.hidden = !palabras.every((p) => li.dataset.texto.includes(p));
      if (!li.hidden) visibles++;
    });
    document.getElementById("sin-coincidencias").hidden = !items.length || visibles > 0;
  });
}

// Arrastrar archivos a la ficha (o al recuadro) los deja listos para subir.
const traeArchivos = (e) => e.dataTransfer?.types.includes("Files");
document.addEventListener("dragover", (e) => {
  if (!traeArchivos(e)) return;
  e.preventDefault(); // evita que el navegador abra el archivo y se pierda la pantalla
  document.body.classList.add("arrastrando");
});
document.addEventListener("dragleave", (e) => {
  if (!e.relatedTarget) document.body.classList.remove("arrastrando");
});
document.addEventListener("drop", (e) => {
  if (!traeArchivos(e)) return;
  e.preventDefault();
  document.body.classList.remove("arrastrando");
  const campo = dialogo.open && contenido.querySelector("input[type=file]");
  const boton = document.getElementById("subir");
  if (campo) {
    campo.files = e.dataTransfer.files;
    conCambios = true;
  } else if (!dialogo.open && boton) {
    soltados = e.dataTransfer.files;
    abrir(boton.href);
  }
});

// <form data-confirmar="explicación">: pregunta con el aviso de Foja antes de mandar.
document.addEventListener("submit", async (e) => {
  const form = e.target.closest("form[data-confirmar]");
  if (!form || form.dataset.confirmado) return;
  e.preventDefault();
  const si = await window.Foja.confirmar({
    titulo: "¿Seguro?", texto: form.dataset.confirmar, si: "Sí, seguir", no: "Cancelar",
  });
  if (si) {
    form.dataset.confirmado = "1";
    form.requestSubmit();
  }
});
