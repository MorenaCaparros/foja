"""Completa un modelo con los datos de una causa.

Solo se reemplazan los nombres de la lista VARIABLES: no se interpreta ningún código.
"""

import re

from django.utils import formats, timezone
from django.utils.html import escape

from expedientes.models import Parte

PATRON = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")

VARIABLES = {
    "caratula": "Carátula",
    "numero": "Número de causa",
    "fuero": "Fuero",
    "juzgado": "Juzgado o tribunal",
    "departamento": "Departamento judicial",
    "cliente": "Cliente",
    "cliente_dni": "DNI del cliente",
    "cliente_cuit": "CUIT del cliente",
    "cliente_domicilio": "Domicilio del cliente",
    "contraria": "Parte contraria",
    "contraria_domicilio": "Domicilio de la contraria",
    "letrado_contrario": "Letrado/a de la contraria",
    "usuario": "Quien redacta",
    "hoy": "Fecha de hoy",
}


def _unir(valores):
    valores = [v for v in valores if v]
    if len(valores) < 2:
        return "".join(valores)
    return f"{', '.join(valores[:-1])} y {valores[-1]}"


def datos_de(expediente, usuario):
    partes = list(expediente.partes.select_related("persona").order_by("pk"))

    def personas(rol, campo=None):
        elegidas = [p.persona for p in partes if p.rol == rol]
        if campo is None:
            return _unir([f"{p.nombre} {p.apellido}".strip() for p in elegidas])
        # Si a alguna le falta el dato, se marca como faltante: no se completa a medias.
        valores = [getattr(p, campo) for p in elegidas]
        return _unir(valores) if all(valores) else ""

    return {
        "caratula": expediente.caratula,
        "numero": expediente.numero,
        "fuero": expediente.get_fuero_display(),
        "juzgado": expediente.juzgado,
        "departamento": expediente.departamento_judicial,
        "cliente": personas(Parte.Rol.CLIENTE),
        "cliente_dni": personas(Parte.Rol.CLIENTE, "dni"),
        "cliente_cuit": personas(Parte.Rol.CLIENTE, "cuit"),
        "cliente_domicilio": personas(Parte.Rol.CLIENTE, "domicilio"),
        "contraria": personas(Parte.Rol.CONTRARIO),
        "contraria_domicilio": personas(Parte.Rol.CONTRARIO, "domicilio"),
        "letrado_contrario": personas(Parte.Rol.LETRADO_CONTRARIO),
        "usuario": usuario.get_full_name() or usuario.username,
        "hoy": formats.date_format(timezone.localdate(), r"j \d\e F \d\e Y"),
    }


def completar(contenido, datos):
    """Devuelve (contenido nuevo, datos que faltan, nombres desconocidos)."""
    # Se junta todo el texto: una variable puede estar partida por el formato.
    tramos = [(op["insert"], op.get("attributes")) for op in contenido.get("ops", [])]
    texto = "".join(t for t, _ in tramos)
    formato_en = []
    for trozo, atributos in tramos:
        formato_en.extend([atributos] * len(trozo))

    faltan, desconocidos, salida, posicion = [], [], [], 0

    def copiar(desde, hasta):
        while desde < hasta:
            fin = desde + 1
            while fin < hasta and formato_en[fin] == formato_en[desde] and texto[fin - 1] != "\n" and texto[fin] != "\n":
                fin += 1
            salida.append((texto[desde:fin], formato_en[desde]))
            desde = fin

    for hallazgo in PATRON.finditer(texto):
        nombre = hallazgo.group(1)
        if nombre not in VARIABLES:
            desconocidos.append(nombre)
            continue
        copiar(posicion, hallazgo.start())
        valor = " ".join(str(datos.get(nombre) or "").split())
        if not valor:
            faltan.append(VARIABLES[nombre])
            valor = f"[FALTA: {VARIABLES[nombre]}]"
        salida.append((valor, formato_en[hallazgo.start()]))
        posicion = hallazgo.end()
    copiar(posicion, len(texto))

    operaciones = [
        {"insert": t, **({"attributes": a} if a else {})} for t, a in salida
    ]
    return {"ops": operaciones}, list(dict.fromkeys(faltan)), list(dict.fromkeys(desconocidos))


def _en_linea(texto, atributos):
    html = escape(texto)
    for marca, etiqueta in (("underline", "u"), ("italic", "em"), ("bold", "strong")):
        if atributos.get(marca):
            html = f"<{etiqueta}>{html}</{etiqueta}>"
    if atributos.get("link"):
        html = f'<a href="{escape(atributos["link"])}">{html}</a>'
    return html


def a_html(contenido):
    """El HTML equivalente al que arma el editor, para ver e imprimir sin abrirlo."""
    bloques, linea, lista = [], "", None

    def cerrar_lista():
        nonlocal lista
        if lista is not None:
            bloques.append(f"<ol>{''.join(lista)}</ol>")
            lista = None

    for op in contenido.get("ops", []):
        atributos = op.get("attributes", {})
        for numero, trozo in enumerate(re.split("(\n)", op["insert"])):
            if trozo != "\n":
                if trozo:
                    linea += _en_linea(trozo, atributos)
                continue
            clases = []
            if atributos.get("align"):
                clases.append(f"ql-align-{atributos['align']}")
            if atributos.get("indent"):
                clases.append(f"ql-indent-{atributos['indent']}")
            clase = f' class="{escape(" ".join(clases))}"' if clases else ""
            cuerpo = linea or "<br>"
            if atributos.get("list") in ("bullet", "ordered"):
                lista = [] if lista is None else lista
                lista.append(
                    f'<li data-list="{atributos["list"]}"{clase}>'
                    f'<span class="ql-ui"></span>{cuerpo}</li>'
                )
            else:
                cerrar_lista()
                if atributos.get("header") in (1, 2, 3):
                    etiqueta = f"h{atributos['header']}"
                elif atributos.get("blockquote"):
                    etiqueta = "blockquote"
                else:
                    etiqueta = "p"
                bloques.append(f"<{etiqueta}{clase}>{cuerpo}</{etiqueta}>")
            linea = ""
    cerrar_lista()
    if linea:
        bloques.append(f"<p>{linea}</p>")
    return "".join(bloques)
