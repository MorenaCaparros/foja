// Buscadores en desplegables: se escribe para filtrar y se elige con el mouse o el teclado.
//  - <select data-buscable> o cualquier desplegable largo (más de 8 opciones): mismo valor, con buscador.
//  - <input data-combo="departamentos|juzgados">: sugerencias del catálogo de la SCBA; se puede escribir otro.
// Sin este archivo todo sigue funcionando con los controles comunes.
"use strict";

(() => {
  const MAXIMO = 80;  // sugerencias a la vista
  const normalizar = (t) => (t || "").normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
  let catalogo = null;
  const traerCatalogo = () => (catalogo ??= fetch("/organismos.json", { credentials: "same-origin" })
    .then((r) => (r.ok ? r.json() : null)).catch(() => null));
  let numero = 0;

  function opcionesDelCatalogo(input, datos) {
    if (!datos) return [];
    if (input.dataset.combo === "departamentos") return datos.departamentos.map((d) => ({ texto: d }));
    const form = input.form || input.closest("form");
    const fuero = form?.querySelector("[name=fuero]")?.value || "";
    const depto = form?.querySelector("[name=departamento_judicial], [name=departamento]")?.value || "";
    const desde = depto && datos.organismos[depto] ? { [depto]: datos.organismos[depto] } : datos.organismos;
    const salida = [];
    for (const [nombreDepto, porFuero] of Object.entries(desde)) {
      for (const [f, organismos] of Object.entries(porFuero)) {
        if (fuero && fuero !== "otro" && f !== fuero) continue;
        for (const o of organismos) salida.push({ texto: o, detalle: depto ? "" : nombreDepto });
      }
    }
    for (const [f, nombres] of Object.entries(datos.generales || {})) {
      if (!fuero || f === fuero || f === "otro") nombres.forEach((n) => salida.push({ texto: n, detalle: "" }));
    }
    return salida;
  }

  function armar(control) {
    if (control.dataset.comboListo) return;
    control.dataset.comboListo = "1";
    const esSelect = control.tagName === "SELECT";
    const id = `combo-${++numero}`;
    const envoltorio = document.createElement("span");
    envoltorio.className = "combo";
    control.parentNode.insertBefore(envoltorio, control);
    const campo = esSelect ? document.createElement("input") : control;
    if (esSelect) {
      campo.type = "text";
      campo.className = "combo-campo";
      campo.autocomplete = "off";
      campo.setAttribute("aria-label", control.getAttribute("aria-label") || control.labels?.[0]?.textContent || "");
      if (control.id) { campo.id = control.id; control.id = ""; }  // la etiqueta apunta al buscador
      control.hidden = true;
      control.tabIndex = -1;
      envoltorio.append(campo, control);
    } else {
      envoltorio.append(control);
    }
    const lista = document.createElement("ul");
    lista.className = "combo-lista";
    lista.id = id;
    lista.setAttribute("role", "listbox");
    lista.hidden = true;
    envoltorio.append(lista);
    campo.setAttribute("role", "combobox");
    campo.setAttribute("aria-autocomplete", "list");
    campo.setAttribute("aria-controls", id);
    campo.setAttribute("aria-expanded", "false");

    const textoElegido = () => control.selectedOptions?.[0]?.value ? control.selectedOptions[0].text : "";
    if (esSelect) {
      campo.value = textoElegido();
      campo.placeholder = control.options[0]?.value === "" ? control.options[0].text : "Buscar…";
    }
    let opciones = [];
    let activa = -1;
    // <input list="..."> : se usan sus opciones y se quita la lista del navegador.
    const datalist = !esSelect && control.list
      ? [...control.list.options].map((o) => ({ texto: o.value })) : null;
    if (datalist) control.removeAttribute("list");

    async function todas() {
      if (esSelect) return [...control.options].map((o) => ({ texto: o.text, valor: o.value }));
      if (datalist) return datalist;
      return opcionesDelCatalogo(campo, await traerCatalogo());
    }

    async function mostrar(filtrar = true) {
      const palabras = normalizar(filtrar ? campo.value : "").split(/\s+/).filter(Boolean);
      opciones = (await todas()).filter((o) => palabras.every((p) => normalizar(`${o.texto} ${o.detalle || ""}`).includes(p)));
      const total = opciones.length;
      opciones = opciones.slice(0, MAXIMO);
      lista.replaceChildren(...opciones.map((o, i) => {
        const li = document.createElement("li");
        li.id = `${id}-${i}`;
        li.setAttribute("role", "option");
        li.textContent = o.texto;
        if (o.detalle) {
          const d = document.createElement("small");
          d.textContent = o.detalle;
          li.append(d);
        }
        li.addEventListener("mousedown", (e) => { e.preventDefault(); elegir(i); });
        return li;
      }));
      if (!opciones.length) {
        const li = document.createElement("li");
        li.className = "combo-nada";
        li.textContent = esSelect ? "No hay coincidencias" : "Sin coincidencias: queda lo que escribiste";
        lista.append(li);
      } else if (total > MAXIMO) {
        const li = document.createElement("li");
        li.className = "combo-nada";
        li.textContent = `…y ${total - MAXIMO} más: escribí para achicar la lista`;
        lista.append(li);
      }
      activa = -1;
      lista.hidden = false;
      campo.setAttribute("aria-expanded", "true");
    }

    function cerrar() {
      lista.hidden = true;
      campo.setAttribute("aria-expanded", "false");
      campo.removeAttribute("aria-activedescendant");
    }

    function marcar(i) {
      const items = lista.querySelectorAll("[role=option]");
      items.forEach((li, j) => li.classList.toggle("activa", j === i));
      activa = i;
      if (items[i]) {
        campo.setAttribute("aria-activedescendant", items[i].id);
        items[i].scrollIntoView({ block: "nearest" });
      }
    }

    function elegir(i) {
      const o = opciones[i];
      if (!o) return;
      if (esSelect) {
        control.value = o.valor;
        campo.value = o.valor === "" ? "" : o.texto;
        control.dispatchEvent(new Event("change", { bubbles: true }));
      } else {
        campo.value = o.texto;
        campo.dispatchEvent(new Event("input", { bubbles: true }));
        campo.dispatchEvent(new Event("change", { bubbles: true }));
      }
      cerrar();
    }

    campo.addEventListener("focus", () => { if (esSelect) campo.select(); mostrar(!esSelect); });
    campo.addEventListener("input", (e) => { if (e.isTrusted) mostrar(); });
    campo.addEventListener("blur", () => {
      cerrar();
      if (esSelect) {
        if (campo.value.trim() === "" && control.options[0]?.value === "") {
          if (control.value !== "") { control.value = ""; control.dispatchEvent(new Event("change", { bubbles: true })); }
        } else {
          campo.value = textoElegido();  // lo escrito sin elegir no cambia la opción
        }
      }
    });
    campo.addEventListener("keydown", (e) => {
      const abierta = !lista.hidden;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (!abierta) { mostrar(false); return; }
        const n = opciones.length;
        if (n) marcar(e.key === "ArrowDown" ? (activa + 1) % n : (activa - 1 + n) % n);
      } else if (e.key === "Enter" && abierta && activa >= 0) {
        e.preventDefault();
        elegir(activa);
      } else if (e.key === "Escape" && abierta) {
        e.preventDefault();
        e.stopPropagation();  // no cerrar el recuadro: solo la lista
        cerrar();
      }
    });
    // En los formularios, el que elige fuero o departamento cambia las sugerencias.
    if (!esSelect && campo.form) {
      campo.form.addEventListener("change", (e) => {
        if (e.target.name === "fuero" && document.activeElement === campo) mostrar();
      });
    }
  }

  function armarTodo(raiz = document) {
    raiz.querySelectorAll("select[data-buscable], select:not([multiple])").forEach((s) => {
      if (s.dataset.buscable !== undefined || s.options.length > 8) {
        if (s.dataset.sinBuscar === undefined) armar(s);
      }
    });
    raiz.querySelectorAll("input[data-combo], input[list]").forEach(armar);
  }

  document.addEventListener("DOMContentLoaded", () => armarTodo());
  document.addEventListener("htmx:afterSwap", (e) => armarTodo(e.detail.target));
})();
