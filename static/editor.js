// Editor de escritos con guardado automático. Nunca descarta lo que está en pantalla.
"use strict";

(() => {
  const form = document.getElementById("escrito");
  const estado = document.getElementById("estado-guardado");
  const conflicto = document.getElementById("conflicto");
  const ESPERA = 1500;
  const REINTENTO = 10000;

  // Formatos propios de un escrito: sangría de primera línea e interlineado (1,5 si no se elige).
  const Parchment = Quill.import("parchment");
  const bloque = { scope: Parchment.Scope.BLOCK };
  Quill.register(new Parchment.ClassAttributor("sangria", "ql-sangria", { ...bloque, whitelist: ["1"] }), true);
  Quill.register(new Parchment.ClassAttributor("interlineado", "ql-interlineado", { ...bloque, whitelist: ["1", "2"] }), true);

  // Atajos al estilo Markdown, al escribir al principio del renglón y apretar espacio.
  const AL_EMPEZAR = { "#": ["header", 1], "##": ["header", 2], ">": ["blockquote", true] };
  const atajos = {
    marcas: {
      key: " ",
      collapsed: true,
      prefix: /^(#{1,2}|>)$/,
      handler(rango, contexto) {
        const [formato, valor] = AL_EMPEZAR[contexto.prefix];
        const inicio = rango.index - contexto.prefix.length;
        this.quill.deleteText(inicio, contexto.prefix.length, "user");
        this.quill.formatLine(inicio, 1, formato, valor, "user");
        return false;
      },
    },
  };

  // **negrita**, *cursiva* y __subrayado__: al tipear la marca que cierra, antes de que entre.
  const enLinea = (key, prefix, formato, abre, cierra) => ({
    key, collapsed: true, prefix, shiftKey: null,  // "*" y "_" se escriben con Mayúscula
    handler(rango, contexto) {
      const texto = contexto.prefix.match(prefix)[1];
      const desde = rango.index - texto.length - abre - cierra;
      this.quill.deleteText(desde, texto.length + abre + cierra, "user");
      const previos = Object.fromEntries(["bold", "italic", "underline", "link"]
        .filter((f) => contexto.format[f]).map((f) => [f, contexto.format[f]]));
      this.quill.insertText(desde, texto, { ...previos, [formato]: true }, "user");
      this.quill.setSelection(desde + texto.length, 0, "user");
      this.quill.format(formato, false, "user");  // lo que sigue va sin ese formato
      return false;
    },
  });
  atajos.negrita = enLinea("*", /\*\*([^*\n]+)\*$/, "bold", 2, 1);
  atajos.cursiva = enLinea("*", /(?:^|[^*])\*([^*\s][^*\n]*)$/, "italic", 1, 0);
  atajos.subrayado = enLinea("_", /__([^_\n]+)_$/, "underline", 2, 1);

  const editor = new Quill("#editor", {
    theme: "snow",
    modules: {
      toolbar: {
        container: "#herramientas",
        handlers: {
          // Un toque: justificado y con sangría en todos los párrafos comunes.
          "formato-escrito"() {
            const quill = this.quill;
            quill.getLines(0, quill.getLength()).forEach((linea) => {
              const f = linea.formats();
              if (f.header || f.list || f.blockquote || linea.domNode.tagName !== "P"
                  || linea.domNode.textContent.trim() === "") return;
              const desde = quill.getIndex(linea);
              quill.formatLine(desde, 1, { align: f.align === "center" ? "center" : "justify", sangria: "1" }, "user");
            });
          },
        },
      },
      keyboard: { bindings: atajos },
    },
    // Sin imágenes ni colores: lo pegado desde Word queda con estos formatos.
    formats: ["bold", "italic", "underline", "header", "list", "indent", "align", "blockquote", "link", "sangria", "interlineado"],
  });

  const inicial = JSON.parse(document.getElementById("contenido-inicial").textContent);
  if (inicial.ops) editor.setContents(inicial, "silent");
  editor.history.clear();
  editor.root.setAttribute("aria-label", "Texto del escrito");
  editor.root.setAttribute("spellcheck", "true");
  editor.root.lang = "es-AR";

  let cambios = 0;      // cuántas veces se modificó
  let guardados = 0;    // hasta qué modificación llegó al servidor
  let enCurso = null;
  let reloj = null;
  let trabado = false;  // hay un conflicto: no se guarda más sobre este escrito

  const mostrar = (texto, clase = "") => {
    estado.textContent = texto;
    estado.className = clase;
  };

  function datos() {
    const cuerpo = new FormData(form);
    cuerpo.set("contenido", JSON.stringify(editor.getContents()));
    cuerpo.set("html", editor.root.innerHTML);
    // El token se lee de la cookie: cambia si se volvió a iniciar sesión en otra pestaña.
    const token = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    if (token) cuerpo.set("csrfmiddlewaretoken", token[1]);
    return cuerpo;
  }

  async function enviar(url) {
    let respuesta;
    try {
      respuesta = await fetch(url, { method: "POST", body: datos(), redirect: "manual" });
    } catch {
      throw { reintentar: true, mensaje: "Sin conexión con el servidor" };
    }
    if (respuesta.type === "opaqueredirect" || respuesta.status === 403) {
      throw {
        reintentar: true,
        mensaje: "La sesión venció o no tenés permiso. Ingresá en otra pestaña",
      };
    }
    const json = await respuesta.json().catch(() => ({}));
    if (!respuesta.ok) {
      throw {
        conflicto: respuesta.status === 409,
        reintentar: respuesta.status >= 500,
        mensaje: json.error || `No se pudo guardar (error ${respuesta.status})`,
      };
    }
    return json;
  }

  function programar(ms = ESPERA) {
    clearTimeout(reloj);
    reloj = setTimeout(guardar, ms);
  }

  // Devuelve true si todo lo escrito quedó guardado.
  async function guardar() {
    clearTimeout(reloj);
    if (trabado) return false;
    if (enCurso) {
      await enCurso;
      return guardar();
    }
    if (cambios === guardados) return true;
    const hasta = cambios;
    mostrar("Guardando…");
    enCurso = enviar(form.action).then(
      (json) => {
        form.elements.version.value = json.version;
        guardados = hasta;
        const hora = new Date().toLocaleTimeString("es-AR", { hour: "2-digit", minute: "2-digit" });
        if (cambios === guardados) mostrar(`Guardado ${hora}`, "ok");
        else programar();
        return true;
      },
      (error) => {
        if (error.conflicto) {
          trabado = true;
          document.getElementById("conflicto-texto").textContent = error.mensaje;
          conflicto.hidden = false;
        }
        mostrar(`SIN GUARDAR. ${error.mensaje}`, "mal");
        if (error.reintentar) programar(REINTENTO);
        return false;
      },
    );
    const resultado = await enCurso;
    enCurso = null;
    return resultado && cambios === guardados;
  }

  function cambio() {
    cambios++;
    if (trabado) return;
    mostrar("Cambios sin guardar…");
    programar();
  }

  editor.on("text-change", (delta, anterior, origen) => {
    if (origen === "user") cambio();
  });
  form.querySelectorAll(".datos-escrito input, .datos-escrito select").forEach((campo) =>
    campo.addEventListener("input", cambio));

  // En los modelos: inserta {{dato}} donde está el cursor.
  const insertar = document.getElementById("insertar-dato");
  insertar?.addEventListener("change", () => {
    if (!insertar.value) return;
    const { index } = editor.getSelection(true);
    const texto = `{{${insertar.value}}}`;
    editor.insertText(index, texto, "user");
    editor.setSelection(index + texto.length, 0, "silent");
    insertar.value = "";
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    guardar();
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      guardar();
    }
  });

  // Solo se imprime, descarga o mira el historial si lo escrito ya quedó guardado.
  document.querySelectorAll("[data-tras-guardar]").forEach((boton) =>
    boton.addEventListener("click", async () => {
      if (await guardar()) window.location.href = boton.dataset.trasGuardar;
    }));

  document.getElementById("guardar-copia")?.addEventListener("click", async (e) => {
    e.target.disabled = true;
    try {
      const json = await enviar(form.dataset.copiar);
      guardados = cambios;
      window.location.href = json.url;
    } catch (error) {
      e.target.disabled = false;
      mostrar(`SIN GUARDAR. ${error.mensaje}`, "mal");
    }
  });

  // Si se va a otra pantalla de Foja con cambios pendientes, pregunta Foja.
  document.addEventListener("click", async (e) => {
    const enlace = e.target.closest("a[href]");
    if (!enlace || cambios === guardados || enlace.target || enlace.hasAttribute("download")
        || enlace.hasAttribute("data-dialogo") || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (new URL(enlace.href, location.href).origin !== location.origin) return;
    e.preventDefault();
    const salir = await window.Foja.confirmar({
      titulo: "¿Salir sin guardar?", texto: "Hay cambios en el escrito que todavía no se guardaron.",
      si: "Salir sin guardar", no: "Seguir editando",
    });
    if (salir) {
      guardados = cambios;  // que el navegador no vuelva a preguntar
      window.location.href = enlace.href;
    }
  });

  // Al cerrar la pestaña o usar "atrás" con cambios pendientes, solo el navegador puede preguntar.
  window.addEventListener("beforeunload", (e) => {
    if (cambios !== guardados) {
      e.preventDefault();
      e.returnValue = "";
    }
  });

  editor.focus();
})();
