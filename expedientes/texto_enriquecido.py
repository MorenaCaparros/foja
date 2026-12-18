"""Control del contenido que llega del editor de escritos."""

import nh3

ETIQUETAS = {"p", "br", "strong", "em", "u", "ol", "ul", "li", "h1", "h2", "h3", "blockquote", "a", "span"}
FORMATOS = {
    "bold", "italic", "underline", "header", "list", "indent", "align", "blockquote", "link",
    "sangria", "interlineado",
}
# Valores posibles de los formatos propios de Foja (sangría de primera línea e interlineado).
VALORES = {"sangria": {"1"}, "interlineado": {"1", "2"}}


def _filtrar(etiqueta, atributo, valor):
    if atributo == "class":
        # Solo las clases del editor (alineación, sangría).
        return " ".join(c for c in valor.split() if c.startswith("ql-")) or None
    if atributo == "data-list":
        return valor if valor in ("bullet", "ordered") else None
    return valor


def limpiar(html):
    """Deja solo el formato permitido. Se aplica siempre antes de guardar."""
    clases = {etiqueta: {"class"} for etiqueta in ETIQUETAS}
    clases["li"] = {"class", "data-list"}
    clases["a"] = {"class", "href"}
    return nh3.clean(
        html or "", tags=ETIQUETAS, attributes=clases, attribute_filter=_filtrar,
        url_schemes={"http", "https", "mailto"},
    )


def delta_valido(delta):
    """El contenido del editor: solo texto con los formatos permitidos."""
    if not isinstance(delta, dict) or not isinstance(delta.get("ops"), list):
        return False
    for op in delta["ops"]:
        if not isinstance(op, dict) or not isinstance(op.get("insert"), str):
            return False
        atributos = op.get("attributes", {})
        if not isinstance(atributos, dict) or not set(atributos) <= FORMATOS:
            return False
        if any(clave in atributos and atributos[clave] not in valores for clave, valores in VALORES.items()):
            return False
    return True
