"""Convierte escritos a Word (.docx) y trae documentos de Word al editor.

Un .docx es una carpeta comprimida con archivos XML. Se traduce solo el formato que
tiene el editor; lo demás (tablas, imágenes, notas) se informa para que nadie lo pierda
sin darse cuenta.
"""

import io
import re
import zipfile
from xml.etree import ElementTree
from xml.sax.saxutils import escape, quoteattr

MAXIMO_XML = 20 * 1024 * 1024
MAXIMO_CARACTERES = 500_000
SANGRIA = 720  # media pulgada, en vigésimos de punto
PRIMERA_LINEA = 709  # 1,25 cm: la sangría de primera línea de los escritos
# Interlineado del editor -> el de Word (240 = simple). Sin elegir, 1,5 (el predeterminado).
INTERLINEADO = {"1": 276, "2": 480}
NIVELES = 8
ENLACES = ("http://", "https://", "mailto:")

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PAQUETE = "http://schemas.openxmlformats.org/package/2006/relationships"
TIPOS = "application/vnd.openxmlformats-officedocument.wordprocessingml"
CABECERA = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
NO_VALIDOS = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")


class ArchivoInvalido(Exception):
    """El archivo no se puede leer como documento de Word."""


# --- Del editor a Word -------------------------------------------------------------

def lineas(contenido):
    """[(tramos, formato del renglón)], donde cada tramo es (texto, formato)."""
    renglones, tramos = [], []
    for op in contenido.get("ops", []):
        formato = op.get("attributes") or {}
        for trozo in re.split("(\n)", op.get("insert", "")):
            if trozo == "\n":
                renglones.append((tramos, formato))
                tramos = []
            elif trozo:
                tramos.append((trozo, formato))
    if tramos:
        renglones.append((tramos, {}))
    return renglones


def _tramo_a_xml(texto, formato, enlace=False):
    marcas = '<w:rStyle w:val="Enlace"/>' if enlace else ""
    marcas += "<w:b/>" if formato.get("bold") else ""
    marcas += "<w:i/>" if formato.get("italic") else ""
    marcas += '<w:u w:val="single"/>' if formato.get("underline") else ""
    partes = []
    for trozo in re.split("(\t)", NO_VALIDOS.sub("", texto)):
        if trozo == "\t":
            partes.append("<w:tab/>")
        elif trozo:
            partes.append(f'<w:t xml:space="preserve">{escape(trozo)}</w:t>')
    propiedades = f"<w:rPr>{marcas}</w:rPr>" if marcas else ""
    return f"<w:r>{propiedades}{''.join(partes)}</w:r>"


def _estilos():
    def parrafo(clave, nombre, extra="", letra="", base='<w:basedOn w:val="Normal"/><w:next w:val="Normal"/>'):
        return (
            f'<w:style w:type="paragraph" w:styleId="{clave}"><w:name w:val="{nombre}"/>{base}'
            f"<w:qFormat/><w:pPr>{extra}</w:pPr><w:rPr>{letra}</w:rPr></w:style>"
        )

    estilos = [
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>'
        "<w:qFormat/></w:style>",
    ]
    for nivel, tamano in ((1, 32), (2, 28), (3, 26)):
        estilos.append(parrafo(
            f"Heading{nivel}", f"heading {nivel}",
            f'<w:keepNext/><w:spacing w:before="240" w:after="120"/><w:outlineLvl w:val="{nivel - 1}"/>',
            f'<w:b/><w:sz w:val="{tamano}"/><w:szCs w:val="{tamano}"/>',
        ))
    estilos.append(parrafo("Quote", "Quote", f'<w:ind w:left="{SANGRIA}" w:right="{SANGRIA}"/>', "<w:i/>"))
    estilos.append(
        '<w:style w:type="character" w:styleId="Enlace"><w:name w:val="Hyperlink"/>'
        '<w:rPr><w:color w:val="0563C1"/><w:u w:val="single"/></w:rPr></w:style>'
    )
    return (
        f'{CABECERA}<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr>'
        '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
        '<w:sz w:val="24"/><w:szCs w:val="24"/><w:lang w:val="es-AR"/></w:rPr></w:rPrDefault>'
        '<w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="360" w:lineRule="auto"/></w:pPr>'
        f"</w:pPrDefault></w:docDefaults>{''.join(estilos)}</w:styles>"
    )


def _numeracion(numeradas):
    """Una definición para las viñetas y una lista propia por cada numeración."""
    def definicion(clave, formato, texto):
        niveles = "".join(
            f'<w:lvl w:ilvl="{n}"><w:start w:val="1"/><w:numFmt w:val="{formato}"/>'
            f'<w:lvlText w:val="{texto(n)}"/><w:lvlJc w:val="left"/>'
            f'<w:pPr><w:ind w:left="{SANGRIA * (n + 1)}" w:hanging="360"/></w:pPr></w:lvl>'
            for n in range(NIVELES + 1)
        )
        return f'<w:abstractNum w:abstractNumId="{clave}">{niveles}</w:abstractNum>'

    listas = ['<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>']
    for numero in range(2, numeradas + 2):
        reinicios = "".join(
            f'<w:lvlOverride w:ilvl="{n}"><w:startOverride w:val="1"/></w:lvlOverride>'
            for n in range(NIVELES + 1)
        )
        listas.append(f'<w:num w:numId="{numero}"><w:abstractNumId w:val="1"/>{reinicios}</w:num>')
    return (
        f'{CABECERA}<w:numbering xmlns:w="{W}">'
        f'{definicion(0, "bullet", lambda n: "•")}{definicion(1, "decimal", lambda n: f"%{n + 1}.")}'
        f"{''.join(listas)}</w:numbering>"
    )


def a_docx(contenido):
    """El escrito como archivo de Word, en hoja A4."""
    parrafos, enlaces = [], {}
    numeradas, en_numerada = 0, False
    for tramos, formato in lineas(contenido):
        propiedades = []
        nivel = min(int(formato.get("indent") or 0), NIVELES)
        lista = formato.get("list")
        if lista == "ordered" and not en_numerada:
            numeradas += 1
        en_numerada = lista == "ordered" or (en_numerada and lista == "bullet" and nivel > 0)
        if formato.get("header") in (1, 2, 3):
            propiedades.append(f'<w:pStyle w:val="Heading{formato["header"]}"/>')
        elif formato.get("blockquote"):
            propiedades.append('<w:pStyle w:val="Quote"/>')
        if lista in ("bullet", "ordered"):
            numero = 1 if lista == "bullet" else numeradas + 1
            propiedades.append(f'<w:numPr><w:ilvl w:val="{nivel}"/><w:numId w:val="{numero}"/></w:numPr>')
        elif nivel or formato.get("sangria"):
            primera = f' w:firstLine="{PRIMERA_LINEA}"' if formato.get("sangria") else ""
            propiedades.append(f'<w:ind w:left="{SANGRIA * nivel}"{primera}/>')
        if formato.get("interlineado") in INTERLINEADO:
            propiedades.append(
                f'<w:spacing w:after="0" w:line="{INTERLINEADO[formato["interlineado"]]}" w:lineRule="auto"/>'
            )
        alineacion = {"center": "center", "right": "right", "justify": "both"}.get(formato.get("align"))
        if alineacion:
            propiedades.append(f'<w:jc w:val="{alineacion}"/>')

        cuerpo, posicion = [], 0
        while posicion < len(tramos):
            destino = str(tramos[posicion][1].get("link") or "")
            if not destino.startswith(ENLACES):
                cuerpo.append(_tramo_a_xml(*tramos[posicion]))
                posicion += 1
                continue
            clave = enlaces.setdefault(destino, f"rId{len(enlaces) + 10}")
            juntos = []
            while posicion < len(tramos) and tramos[posicion][1].get("link") == destino:
                juntos.append(_tramo_a_xml(*tramos[posicion], enlace=True))
                posicion += 1
            cuerpo.append(f'<w:hyperlink r:id="{clave}">{"".join(juntos)}</w:hyperlink>')
        encabezado = f"<w:pPr>{''.join(propiedades)}</w:pPr>" if propiedades else ""
        parrafos.append(f"<w:p>{encabezado}{''.join(cuerpo)}</w:p>")

    # A4 con margen izquierdo ancho, para el cosido. A confirmar con el estudio.
    hoja = (
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1417" w:right="1134" '
        'w:bottom="1134" w:left="1701" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>'
    )
    documento = (
        f'{CABECERA}<w:document xmlns:w="{W}" xmlns:r="{R}">'
        f"<w:body>{''.join(parrafos) or '<w:p/>'}{hoja}</w:body></w:document>"
    )
    relaciones = [
        f'<Relationship Id="rId1" Type="{R}/styles" Target="styles.xml"/>',
        f'<Relationship Id="rId2" Type="{R}/numbering" Target="numbering.xml"/>',
    ] + [
        f'<Relationship Id="{clave}" Type="{R}/hyperlink" '
        f'Target={quoteattr(NO_VALIDOS.sub("", destino))} TargetMode="External"/>'
        for destino, clave in enlaces.items()
    ]
    partes = "".join(
        f'<Override PartName="/word/{nombre}.xml" ContentType="{TIPOS}.{tipo}+xml"/>'
        for nombre, tipo in (
            ("document", "document.main"), ("styles", "styles"), ("numbering", "numbering"),
        )
    )
    archivos = {
        "[Content_Types].xml": (
            f'{CABECERA}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Default Extension="xml" ContentType="application/xml"/>{partes}</Types>'
        ),
        "_rels/.rels": (
            f'{CABECERA}<Relationships xmlns="{PAQUETE}"><Relationship Id="rId1" '
            f'Type="{R}/officeDocument" Target="word/document.xml"/></Relationships>'
        ),
        "word/document.xml": documento,
        "word/styles.xml": _estilos(),
        "word/numbering.xml": _numeracion(numeradas),
        "word/_rels/document.xml.rels": (
            f'{CABECERA}<Relationships xmlns="{PAQUETE}">{"".join(relaciones)}</Relationships>'
        ),
    }
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as comprimido:
        for nombre, texto in archivos.items():
            comprimido.writestr(nombre, texto)
    return salida.getvalue()


# --- De Word al editor -------------------------------------------------------------

def _w(nombre):
    return f"{{{W}}}{nombre}"


def _local(elemento):
    return elemento.tag.rsplit("}", 1)[-1]


def _valor(elemento, camino, atributo="val"):
    hijo = elemento.find("/".join(_w(p) for p in camino.split("/"))) if elemento is not None else None
    return None if hijo is None else hijo.get(_w(atributo))


def _leer_xml(comprimido, nombre):
    if nombre not in comprimido.namelist():
        return None
    with comprimido.open(nombre) as entrada:
        contenido = entrada.read(MAXIMO_XML + 1)
    # Se rechaza lo desmesurado y las definiciones de entidades.
    if len(contenido) > MAXIMO_XML or b"<!ENTITY" in contenido or b"<!DOCTYPE" in contenido:
        raise ArchivoInvalido("El documento es demasiado grande o tiene un formato no admitido.")
    return ElementTree.fromstring(contenido)


def _marcas(propiedades):
    """Negrita, cursiva y subrayado indicados en un rPr: {nombre: sí o no}."""
    resultado = {}
    if propiedades is None:
        return resultado
    for etiqueta, nombre in (("b", "bold"), ("i", "italic"), ("u", "underline")):
        elemento = propiedades.find(_w(etiqueta))
        if elemento is not None:
            resultado[nombre] = elemento.get(_w("val")) not in ("0", "false", "off", "none")
    return resultado


def _parrafo_propio(propiedades):
    """Lo que un pPr dice sobre alineación, sangría, lista y nivel de título."""
    if propiedades is None:
        return {}
    datos = {}
    pares = (
        ("jc", "jc", "val"), ("izquierda", "ind", "left"), ("izquierda", "ind", "start"),
        ("primera", "ind", "firstLine"), ("lista", "numPr/numId", "val"),
        ("nivel", "numPr/ilvl", "val"), ("titulo", "outlineLvl", "val"),
        ("renglon", "spacing", "line"), ("regla", "spacing", "lineRule"),
    )
    for clave, camino, atributo in pares:
        valor = _valor(propiedades, camino, atributo)
        if valor is not None:
            datos[clave] = valor
    return datos


class _Documento:
    def __init__(self, comprimido):
        self.estilos, self.listas, self.enlaces = {}, {}, {}
        self.predeterminado = None
        self.perdidos = {}
        estilos = _leer_xml(comprimido, "word/styles.xml")
        for estilo in estilos.findall(_w("style")) if estilos is not None else []:
            clave = estilo.get(_w("styleId"))
            self.estilos[clave] = estilo
            if estilo.get(_w("type")) == "paragraph" and estilo.get(_w("default")) in ("1", "true"):
                self.predeterminado = clave
        numeracion = _leer_xml(comprimido, "word/numbering.xml")
        if numeracion is not None:
            definiciones = {
                d.get(_w("abstractNumId")): {
                    n.get(_w("ilvl")): _valor(n, "numFmt") for n in d.findall(_w("lvl"))
                }
                for d in numeracion.findall(_w("abstractNum"))
            }
            for lista in numeracion.findall(_w("num")):
                self.listas[lista.get(_w("numId"))] = definiciones.get(
                    _valor(lista, "abstractNumId"), {},
                )
        relaciones = _leer_xml(comprimido, "word/_rels/document.xml.rels")
        for relacion in relaciones if relaciones is not None else []:
            if relacion.get("TargetMode") == "External":
                self.enlaces[relacion.get("Id")] = relacion.get("Target", "")

    def cadena(self, clave):
        """El estilo y aquellos en los que se basa, del más general al más propio."""
        estilos, vistos = [], set()
        while clave in self.estilos and clave not in vistos:
            vistos.add(clave)
            estilos.append(self.estilos[clave])
            clave = _valor(self.estilos[clave], "basedOn")
        return estilos[::-1]

    def perder(self, que):
        self.perdidos[que] = self.perdidos.get(que, 0) + 1

    def parrafo(self, parrafo):
        """Devuelve los renglones del editor que salen de un párrafo."""
        propiedades = parrafo.find(_w("pPr"))
        clave = _valor(propiedades, "pStyle") or self.predeterminado
        datos, marcas, nombres = {}, {}, []
        for estilo in self.cadena(clave):
            datos.update(_parrafo_propio(estilo.find(_w("pPr"))))
            marcas.update(_marcas(estilo.find(_w("rPr"))))
            nombres.append((_valor(estilo, "name") or "").lower())
        propio = _parrafo_propio(propiedades)
        datos.update(propio)
        nombre = nombres[-1] if nombres else ""

        formato = {}
        titulo = re.fullmatch(r"(?:heading|t[ií]tulo) ?(\d)", nombre)
        if titulo:
            formato["header"] = min(int(titulo.group(1)), 3)
        elif nombre in ("title", "puesto"):
            formato["header"] = 1
        elif datos.get("titulo") in ("0", "1", "2"):
            formato["header"] = int(datos["titulo"]) + 1
        elif nombre in ("quote", "intense quote", "cita", "cita destacada"):
            formato["blockquote"] = True
        if "header" in formato or "blockquote" in formato:
            marcas = {}  # ese aspecto ya lo da el tipo de párrafo

        alineacion = {
            "center": "center", "right": "right", "end": "right", "both": "justify",
            "distribute": "justify",
        }.get(datos.get("jc"))
        if alineacion:
            formato["align"] = alineacion

        lista = datos.get("lista")
        if lista and lista != "0" and "header" not in formato:
            nivel = datos.get("nivel") or "0"
            tipo = self.listas.get(lista, {}).get(nivel)
            if tipo != "none":
                formato["list"] = "bullet" if tipo == "bullet" else "ordered"
                if nivel.isdigit() and int(nivel):
                    formato["indent"] = min(int(nivel), NIVELES)
        elif "blockquote" not in formato:
            try:
                sangria = round(int(datos.get("izquierda") or 0) / SANGRIA)
                primera = int(datos.get("primera") or 0)
            except ValueError:
                sangria = primera = 0
            if sangria > 0:
                formato["indent"] = min(sangria, NIVELES)
            if primera >= SANGRIA / 2:
                formato["sangria"] = "1"
        if datos.get("regla") in (None, "auto") and (datos.get("renglon") or "").isdigit():
            renglon = int(datos["renglon"])
            if renglon <= 300:
                formato["interlineado"] = "1"
            elif renglon >= 420:
                formato["interlineado"] = "2"

        renglones = [[]]
        self.recorrer(parrafo, marcas, renglones)
        return [(tramos, formato) for tramos in renglones]

    def recorrer(self, elemento, base, renglones, enlace=""):
        for hijo in elemento:
            nombre = _local(hijo)
            if nombre in ("pPr", "rPr", "del", "moveFrom", "Fallback"):
                continue
            if nombre == "r":
                self.tramo(hijo, base, renglones, enlace)
            elif nombre == "hyperlink":
                destino = self.enlaces.get(hijo.get(f"{{{R}}}id"), "")
                self.recorrer(hijo, base, renglones, destino if destino.startswith(ENLACES) else "")
            else:
                self.recorrer(hijo, base, renglones, enlace)

    def tramo(self, tramo, base, renglones, enlace):
        propiedades = tramo.find(_w("rPr"))
        marcas = dict(base)
        for estilo in self.cadena(_valor(propiedades, "rStyle")):
            if not enlace:
                marcas.update(_marcas(estilo.find(_w("rPr"))))
        marcas.update(_marcas(propiedades))
        formato = {nombre: True for nombre, si in marcas.items() if si}
        if enlace:
            formato["link"] = enlace
        for hijo in tramo:
            nombre = _local(hijo)
            if nombre == "t":
                renglones[-1].append(((hijo.text or "").replace("\n", " "), formato))
            elif nombre in ("tab", "ptab"):
                renglones[-1].append(("\t", formato))
            elif nombre == "noBreakHyphen":
                renglones[-1].append(("-", formato))
            elif nombre in ("br", "cr"):
                if hijo.get(_w("type")) not in ("page", "column"):
                    renglones.append([])
            elif nombre in ("drawing", "pict", "object", "AlternateContent"):
                self.perder("imágenes, firmas o cuadros de texto")
            elif nombre in ("footnoteReference", "endnoteReference"):
                self.perder("notas al pie")

    def bloques(self, elemento):
        for hijo in elemento:
            nombre = _local(hijo)
            if nombre == "p":
                yield from self.parrafo(hijo)
            elif nombre == "tbl":
                self.perder("tablas (su texto quedó como renglones sueltos)")
                for fila in hijo.iter(_w("tr")):
                    celdas = [
                        " ".join(
                            "".join(t.text or "" for t in p.iter(_w("t")))
                            for p in celda.iter(_w("p"))
                        ).strip()
                        for celda in fila.findall(_w("tc"))
                    ]
                    yield [(" | ".join(celdas), {})], {}
            elif nombre in ("sdt", "sdtContent", "customXml", "ins", "moveTo"):
                yield from self.bloques(hijo)


def desde_docx(archivo):
    """Devuelve (contenido para el editor, avisos de lo que no se pudo traer)."""
    try:
        with zipfile.ZipFile(archivo) as comprimido:
            cuerpo = _leer_xml(comprimido, "word/document.xml")
            if cuerpo is None or cuerpo.find(_w("body")) is None:
                raise ArchivoInvalido("El archivo no es un documento de Word (.docx).")
            documento = _Documento(comprimido)
            renglones = list(documento.bloques(cuerpo.find(_w("body"))))
            con_membrete = any(
                any((t.text or "").strip() for t in _leer_xml(comprimido, nombre).iter(_w("t")))
                or next(_leer_xml(comprimido, nombre).iter(_w("drawing")), None) is not None
                for nombre in comprimido.namelist()
                if re.fullmatch(r"word/(header|footer)\d*\.xml", nombre)
            )
    except ArchivoInvalido:
        raise
    except Exception as error:  # un archivo dañado o con contraseña falla de muchas maneras
        raise ArchivoInvalido(
            "No se pudo leer. Tiene que ser un .docx sin contraseña (los .doc viejos no sirven)."
        ) from error

    operaciones, largo = [], 0

    def sumar(texto, formato):
        if operaciones and operaciones[-1].get("attributes", {}) == formato:
            operaciones[-1]["insert"] += texto
        else:
            operaciones.append({"insert": texto, **({"attributes": formato} if formato else {})})

    for tramos, formato in renglones:
        for texto, marcas in tramos:
            texto = NO_VALIDOS.sub("", texto)
            largo += len(texto)
            if texto:
                sumar(texto, marcas)
        sumar("\n", formato)
        largo += 1
        if largo > MAXIMO_CARACTERES:
            raise ArchivoInvalido("El documento es demasiado largo para el editor.")
    if not "".join(op["insert"] for op in operaciones).strip():
        raise ArchivoInvalido("El documento no tiene texto.")

    avisos = [f"{que}: {cantidad}" for que, cantidad in documento.perdidos.items()]
    if con_membrete:
        avisos.append("encabezados y pies de página")
    return {"ops": operaciones}, avisos
