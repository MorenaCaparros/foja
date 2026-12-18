"""Datos de ejemplo para mostrar y probar el sistema. TODO ES INVENTADO.

Nombres, documentos, teléfonos, domicilios, montos y valores del JUS no corresponden a
nadie ni sirven como referencia. Los correos usan el dominio reservado example.com.
"""

import io
import zipfile
from datetime import time, timedelta
from decimal import Decimal
from xml.sax.saxutils import escape

from django.core.files.base import ContentFile
from django.utils import timezone
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from agenda import feriados
from agenda.models import DiaInhabil, Evento
from caducidad.models import Control, Regla, Suspension
from consultas.models import Consulta
from honorarios.models import Honorario, Pago, ValorUnidad, convertir, valor_vigente
from modelos.models import Modelo
from modelos.relleno import a_html
from personas.models import Persona

from .models import Documento, Escrito, Expediente, Movimiento, Parte

# clave: (apellido, nombre)
PERSONAS = {
    "ejemplo": ("Ejemplo", "Ana"), "ficticio": ("Ficticio", "Juan"),
    "muestra": ("Muestra", "Pedro"), "inventada": ("Inventada S.A.", ""),
    "prueba": ("Prueba", "Lucía"), "alvarez": ("Álvarez Demo", "José"),
    "modelo": ("Modelo", "Rita"), "supuesto": ("Supuesto", "Carlos"),
    "simulada": ("Simulada", "Marta"), "hipotetico": ("Hipotético", "Raúl"),
    "fantasia": ("Fantasía S.R.L.", ""), "imaginario": ("Imaginario", "Hugo"),
    "quimera": ("Quimera Seguros S.A.", ""), "borrador": ("Borrador", "Nélida"),
    "ensayo": ("Ensayo", "Tomás"), "perito": ("Peritaje Demo", "Silvia"),
    "letrado": ("Letrado Ficticio", "Omar"), "testigo": ("Testigo Inventado", "Julia"),
}

# número, carátula, fuero, estado, departamento, antigüedad en días, partes
CAUSAS = [
    (1, "Ejemplo, Ana c/ Ficticio, Juan s/ Daños y perjuicios", "civil", "tramite", "La Plata",
     420, [("ejemplo", "cliente"), ("ficticio", "contrario"), ("letrado", "letrado_contrario"),
           ("perito", "perito"), ("testigo", "testigo")]),
    (2, "Muestra, Pedro c/ Inventada S.A. s/ Despido", "laboral", "tramite", "La Plata",
     380, [("muestra", "cliente"), ("inventada", "contrario")]),
    (3, "Prueba, Lucía s/ Sucesión ab intestato", "civil", "paralizado", "La Plata",
     500, [("prueba", "cliente")]),
    (4, "Álvarez Demo, José c/ Modelo, Rita s/ Alimentos", "familia", "archivado", "Quilmes",
     700, [("alvarez", "cliente"), ("modelo", "contrario")]),
    (5, "Supuesto, Carlos c/ Quimera Seguros S.A. s/ Cumplimiento de contrato", "civil",
     "tramite", "Mercedes", 300, [("supuesto", "cliente"), ("quimera", "contrario")]),
    (6, "Fantasía S.R.L. c/ Hipotético, Raúl s/ Cobro ejecutivo", "civil", "tramite",
     "La Plata", 210, [("fantasia", "cliente"), ("hipotetico", "contrario")]),
    (7, "Simulada, Marta c/ Fantasía S.R.L. s/ Accidente de trabajo", "laboral", "tramite",
     "Quilmes", 260, [("simulada", "cliente"), ("inventada", "contrario")]),
    (8, "Imaginario, Hugo c/ Municipalidad Inventada s/ Pretensión anulatoria",
     "contencioso", "tramite", "La Plata", 330, [("imaginario", "cliente")]),
    (9, "Borrador, Nélida c/ Ensayo, Tomás s/ Desalojo", "paz", "tramite", "Mercedes",
     150, [("borrador", "cliente"), ("ensayo", "contrario")]),
    (10, "Ensayo, Tomás s/ Violencia familiar (carátula de ejemplo)", "familia", "tramite",
     "Quilmes", 60, [("ensayo", "cliente")]),
    (11, "Hipotético, Raúl - Reclamo previo por vicios en la obra", "civil", "extrajudicial",
     "La Plata", 25, [("hipotetico", "cliente"), ("fantasia", "contrario")]),
    (12, "Modelo, Rita c/ Supuesto, Carlos s/ Escrituración", "civil", "tramite", "La Plata",
     610, [("modelo", "cliente"), ("supuesto", "contrario")]),
]

# causa: [(hace cuántos días, texto)]
MOVIMIENTOS = {
    1: [(410, "Se presenta demanda\nSe acompaña documental."), (395, "Primer proveído: por presentado."),
        (370, "Cédula de traslado diligenciada"), (340, "Contesta demanda"),
        (200, "Se abre la causa a prueba"), (90, "Se presenta pericia\nSe corre traslado a las partes."),
        (40, "Impugnación de pericia")],
    2: [(375, "Inicio de demanda laboral"), (300, "Contestación de demanda"),
        (170, "Auto de apertura a prueba")],
    3: [(480, "Inicio del sucesorio"), (390, "Publicación de edictos")],
    4: [(690, "Demanda de alimentos"), (480, "Sentencia"), (460, "Archivo")],
    5: [(295, "Demanda"), (220, "Traslado notificado"), (190, "Contesta demanda y opone excepciones")],
    6: [(205, "Inicio del juicio ejecutivo"), (180, "Mandamiento de intimación de pago"),
        (96, "Pedido de embargo")],
    7: [(255, "Demanda"), (120, "Se designa perito médico"), (15, "Perito acepta el cargo")],
    8: [(320, "Demanda contencioso administrativa"), (240, "Traslado a la demandada")],
    9: [(145, "Demanda de desalojo"), (100, "Cédula de notificación")],
    10: [(58, "Presentación inicial"), (50, "Audiencia fijada")],
    12: [(600, "Demanda de escrituración"), (400, "Apertura a prueba"), (215, "Oficio al Registro")],
}

# causa y días desde hoy -> título propio y palabras clave, como los carga el estudio
TITULOS = {
    (1, 340): ("Contestación de la demandada", "contestación, traslado"),
    (1, 90): ("Pericia mecánica presentada", "pericia, traslado"),
    (1, 40): ("Impugnamos la pericia mecánica", "pericia, impugnación"),
    (2, 170): ("Se abre la prueba laboral", "prueba"),
    (6, 180): ("Mandamiento librado", "mandamiento, embargo"),
    (7, 15): ("El perito médico acepta el cargo", "pericia"),
}

# causa, días desde hoy, hora, tipo, título, responsable, cumplido
EVENTOS = [
    (1, -3, None, "vencimiento", "Contestar traslado de la impugnación", "abogada", False),
    (6, -1, None, "tarea", "Pedir turno para diligenciar el embargo", "procurador", False),
    (None, 0, None, "tarea", "Llamar al contador (ejemplo)", "abogada", False),
    (2, 0, time(10, 30), "audiencia", "Audiencia de vista de causa", "abogada", False),
    (7, 2, None, "vencimiento", "Observar la pericia médica", "abogada", False),
    (5, 4, None, "tarea", "Preparar interrogatorio de testigos", "procurador", False),
    (10, 6, time(9, 0), "audiencia", "Audiencia con el equipo técnico", "abogada", False),
    (1, 12, time(11, 0), "audiencia", "Audiencia preliminar", "abogada", False),
    (9, 15, None, "vencimiento", "Presentar liquidación de costas", "procurador", False),
    (8, 24, None, "vencimiento", "Ofrecer prueba", "abogada", False),
    (None, 9, time(17, 0), "tarea", "Reunión del estudio", "administrativo", False),
    (1, -20, None, "vencimiento", "Presentar puntos de pericia", "abogada", True),
    (2, -35, time(9, 30), "audiencia", "Audiencia de conciliación", "abogada", True),
]

# causa, comienzo del nombre de la regla, días desde el último acto, extras
CONTROLES = [
    (1, "Civil y comercial · primera", 40, {}),
    (2, "Laboral · demás", 170, {}),
    (5, "Civil y comercial · primera", 190, {}),
    (6, "Sumario, sumarísimo", 96, {"intimada_hace": 2}),
    (8, "Contencioso administrativo", 240, {"suspendido_hace": 60}),
    (9, "Justicia de paz", 100, {}),
    (3, "Sucesiones", 390, {}),
    (12, "Civil y comercial · primera", 215, {"reactivada": True}),
]

CENTRO, JUSTIFICADO, DERECHA = {"align": "center"}, {"align": "justify"}, {"align": "right"}

# causa, días, título, párrafos (texto, formato)
ESCRITOS = [
    (1, 40, "Impugna pericia", [
        ("IMPUGNA PERICIA", CENTRO), ("SEÑOR JUEZ:", {}),
        ("Que vengo a impugnar la pericia presentada en autos por los fundamentos que se "
         "exponen a continuación. Texto inventado para probar el editor y la búsqueda.", JUSTIFICADO),
        ("La metodología utilizada no fue explicada", {"list": "bullet"}),
        ("No se respondieron los puntos ofrecidos", {"list": "bullet"}),
        ("Proveer de conformidad.", DERECHA)]),
    (1, 200, "Ofrece prueba", [
        ("OFRECE PRUEBA", CENTRO),
        ("Se ofrece prueba documental, testimonial, informativa y pericial mecánica.", JUSTIFICADO)]),
    (2, 170, "Solicita apertura a prueba", [
        ("SEÑOR PRESIDENTE:", {}),
        ("Se solicita la apertura de la causa a prueba y la fijación de audiencia.", JUSTIFICADO)]),
    (5, 190, "Contesta excepciones", [
        ("Se contestan las excepciones opuestas y se pide su rechazo con costas.", JUSTIFICADO)]),
    (6, 96, "Pide embargo", [
        ("Se solicita embargo preventivo sobre los haberes del demandado.", JUSTIFICADO)]),
    (12, 215, "Acompaña oficio", [
        ("Se acompaña oficio diligenciado ante el Registro de la Propiedad.", JUSTIFICADO)]),
]

MODELOS = [
    ("Escrito simple (ejemplo)", "escrito", [
        ("SEÑOR JUEZ:", {}),
        ("{{usuario}}, por {{cliente}}, en los autos \"{{caratula}}\" (N° {{numero}}), a V.S. "
         "digo:", JUSTIFICADO),
        ("[Completar el pedido]", JUSTIFICADO), ("Proveer de conformidad.", DERECHA)]),
    ("Cédula de notificación (ejemplo)", "cedula", [
        ("CÉDULA", CENTRO),
        ("Sr./Sra. {{contraria}}, con domicilio en {{contraria_domicilio}}.", {}),
        ("Se le hace saber que en los autos \"{{caratula}}\", que tramitan ante {{juzgado}}, "
         "se ha dictado la resolución que se transcribe: [transcribir].", JUSTIFICADO),
        ("La Plata, {{hoy}}.", DERECHA)]),
    ("Oficio (ejemplo)", "oficio", [
        ("OFICIO", CENTRO), ("Al organismo: [destinatario]", {}),
        ("En los autos \"{{caratula}}\" (N° {{numero}}) se solicita informe sobre [objeto].",
         JUSTIFICADO)]),
    ("Carta documento de intimación (ejemplo)", "carta", [
        ("{{contraria}}: en representación de {{cliente}}, DNI {{cliente_dni}}, intimo a usted "
         "para que en el plazo de [días] cumpla con [obligación].", JUSTIFICADO),
        ("{{usuario}} - {{hoy}}", DERECHA)]),
]


def _texto_enriquecido(parrafos):
    operaciones = []
    for texto, formato in parrafos:
        operaciones.append({"insert": texto})
        salto = {"insert": "\n"}
        if formato:
            salto["attributes"] = formato
        operaciones.append(salto)
    contenido = {"ops": operaciones}
    return contenido, a_html(contenido)


def _pdf(lineas):
    """Un PDF chico con texto, o en blanco para simular un escaneo."""
    escritor = PdfWriter()
    pagina = escritor.add_blank_page(width=595, height=842)
    if lineas:
        fuente = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        })
        pagina[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): escritor._add_object(fuente)}),
        })
        ordenes = "".join(
            f"BT /F1 12 Tf 60 {780 - 22 * i} Td ({linea}) Tj ET\n" for i, linea in enumerate(lineas)
        )
        flujo = DecodedStreamObject()
        flujo.set_data(ordenes.encode("cp1252"))
        pagina[NameObject("/Contents")] = escritor._add_object(flujo)
    salida = io.BytesIO()
    escritor.write(salida)
    return salida.getvalue()


def _docx(parrafos):
    cuerpo = "".join(f"<w:p><w:r><w:t>{escape(p)}</w:t></w:r></w:p>" for p in parrafos)
    espacio = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    paquete = "http://schemas.openxmlformats.org/package/2006"
    archivos = {
        "[Content_Types].xml":
            f'<Types xmlns="{paquete}/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>",
        "_rels/.rels":
            f'<Relationships xmlns="{paquete}/relationships"><Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>',
        "word/document.xml": f'<w:document xmlns:w="{espacio}"><w:body>{cuerpo}</w:body></w:document>',
    }
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as comprimido:
        for nombre, contenido in archivos.items():
            comprimido.writestr(nombre, contenido)
    return salida.getvalue()


def _personas():
    personas = {}
    for numero, (clave, (apellido, nombre)) in enumerate(PERSONAS.items(), 1):
        juridica = not nombre
        # A algunas les falta un dato, para ver cómo avisan los modelos.
        sin_documento = clave in ("ejemplo", "testigo")
        personas[clave] = Persona.objects.create(
            apellido=apellido, nombre=nombre,
            tipo="juridica" if juridica else "humana",
            dni="" if juridica or sin_documento else f"{numero:08}",
            cuit=f"{30000000000 + numero}" if juridica else "",
            email=f"{clave}@example.com", telefono=f"221 000-{numero:04}",
            domicilio=f"Calle Inventada {100 + numero}, Localidad Ficticia",
            notas="Persona inventada.",
        )
    return personas


def _causas(hoy, usuarios, personas):
    causas = {}
    for numero, caratula, fuero, estado, departamento, antiguedad, partes in CAUSAS:
        causa = Expediente.objects.create(
            numero=f"DEMO-{numero:04}", caratula=caratula, fuero=fuero, estado=estado,
            departamento_judicial=departamento,
            juzgado="" if estado == "extrajudicial" else f"Juzgado de ejemplo N° {numero}",
            responsable=usuarios["procurador" if numero in (6, 9) else "abogada"],
            fecha_inicio=hoy - timedelta(days=antiguedad),
            enlace_mev="" if estado == "extrajudicial" else "https://mev.scba.gov.ar/",
        )
        for clave, rol in partes:
            Parte.objects.create(expediente=causa, persona=personas[clave], rol=rol)
        for dias, texto in MOVIMIENTOS.get(numero, []):
            titulo, claves = TITULOS.get((numero, dias), ("", ""))
            Movimiento.objects.create(
                expediente=causa, fecha=hoy - timedelta(days=dias), descripcion=texto,
                titulo=titulo, palabras_clave=claves, cargado_por=usuarios["abogada"],
            )
        causas[numero] = causa
    return causas


def _escritos_y_archivos(hoy, usuario, causas, con_archivos):
    for numero, dias, titulo, parrafos in ESCRITOS:
        contenido, html = _texto_enriquecido(parrafos)
        Escrito.objects.create(
            expediente=causas[numero], titulo=titulo, fecha=hoy - timedelta(days=dias),
            hora=time(10, 0), contenido=contenido, html=html,
            creado_por=usuario, modificado_por=usuario,
        )
    if con_archivos:
        cargar_archivos(usuario, hoy)


def cargar_archivos(usuario, hoy=None):
    """Los adjuntos inventados, en las causas de ejemplo (DEMO-...) y en la ficha de una
    clienta. Se puede llamar después, por ejemplo al conectar el Drive. Devuelve cuántos."""
    from personas.models import ArchivoPersona

    hoy = hoy or timezone.localdate()
    causas = {int(c.numero[5:]): c for c in Expediente.objects.filter(numero__regex=r"^DEMO-[0-9]+$")}
    archivos = [
        (1, 90, "Pericia mecánica", "pericia.pdf", _pdf([
            "INFORME PERICIAL (documento inventado)",
            "Se estima una velocidad aproximada de circulación de ejemplo.",
            "Conclusión: sin valor, solo para probar la búsqueda."])),
        (1, 370, "Cédula diligenciada (escaneo)", "cedula.pdf", _pdf([])),
        (2, 300, "Contestación de la demandada", "contestacion.docx", _docx([
            "Documento inventado.", "La demandada niega la fecha de ingreso y la remuneración."])),
        (6, 180, "Mandamiento", "mandamiento.pdf", _pdf([
            "MANDAMIENTO DE INTIMACION DE PAGO (inventado)"])),
        (5, 220, "Póliza de seguro", "poliza.txt", b"Poliza inventada. Cobertura de ejemplo."),
    ]
    cantidad = 0
    for numero, dias, titulo, nombre, contenido in archivos:
        if numero in causas:
            Documento.objects.create(
                expediente=causas[numero], titulo=titulo, fecha=hoy - timedelta(days=dias),
                archivo=ContentFile(contenido, name=nombre), subido_por=usuario,
            )
            cantidad += 1
    clienta = Persona.objects.filter(apellido="Ejemplo", nombre="Ana").first()
    if clienta:
        for titulo, nombre, lineas in (
            ("DNI (inventado)", "dni.pdf", ["DOCUMENTO INVENTADO", "Sin validez: solo para probar."]),
            ("Poder general judicial", "poder.pdf", ["PODER GENERAL JUDICIAL (inventado)"]),
        ):
            ArchivoPersona.objects.create(
                persona=clienta, titulo=titulo, archivo=ContentFile(_pdf(lineas), name=nombre),
                subido_por=usuario,
            )
            cantidad += 1
    return cantidad


def _agenda(hoy, usuarios, causas):
    for numero, dias, hora, tipo, titulo, responsable, cumplido in EVENTOS:
        Evento.objects.create(
            expediente=causas.get(numero), fecha=hoy + timedelta(days=dias), hora=hora,
            tipo=tipo, titulo=titulo, responsable=usuarios[responsable], cumplido=cumplido,
        )
    anio = hoy.year + 1
    if not DiaInhabil.objects.filter(desde__year=anio, origen=feriados.OFICIAL).exists():
        try:
            feriados.guardar(anio, feriados.provisorios(anio), feriados.PROVISORIO)
        except feriados.ErrorFeriados:
            pass  # no hay lista provisoria para ese año
    feriados.cargar_ferias(hoy.year)


def _caducidad(hoy, causas):
    for numero, nombre, dias, extras in CONTROLES:
        regla = Regla.objects.filter(
            jurisdiccion=feriados.PROVINCIA, nombre__startswith=nombre,
        ).first()
        if regla is None:  # alguien la cambió o la borró
            continue
        intimada = extras.get("intimada_hace")
        control = Control.objects.create(
            expediente=causas[numero], regla=regla, ultimo_acto=hoy - timedelta(days=dias),
            acto="Acto de ejemplo", reactivada=extras.get("reactivada", False),
            intimada_el=None if intimada is None else hoy - timedelta(days=intimada),
        )
        if "suspendido_hace" in extras:
            Suspension.objects.create(
                control=control, desde=hoy - timedelta(days=extras["suspendido_hace"]),
                motivo="Acuerdo de partes (inventado)",
            )


def _honorarios(hoy, causas, personas):
    for dias, pesos in [(700, 800), (300, 900), (60, 1000)]:
        ValorUnidad.objects.get_or_create(
            unidad="JUS", vigente_desde=hoy - timedelta(days=dias),
            defaults={"pesos": pesos, "norma": "VALOR INVENTADO, no usar"},
        )
    # causa, quién paga, concepto, unidad, cantidad, días, pagos (días, pesos)
    filas = [
        (1, "ejemplo", "Pacto de honorarios: primera cuota", "JUS", 20, 400, [(250, 7200), (30, 5000)]),
        (2, "muestra", "Regulación provisoria", "JUS", 15, 90, []),
        (4, "alvarez", "Regulación en sentencia", "JUS", 10, 480, [(450, 8000)]),
        (6, "fantasia", "Gestión de cobro", "ARS", 150000, 100, [(50, 50000)]),
        (None, "hipotetico", "Consulta escrita", "ARS", 30000, 20, [(18, 30000)]),
    ]
    for numero, persona, concepto, unidad, cantidad, dias, pagos in filas:
        honorario = Honorario.objects.create(
            expediente=causas.get(numero), persona=personas[persona], concepto=concepto,
            unidad=unidad, cantidad=cantidad, fecha=hoy - timedelta(days=dias),
        )
        for hace, pesos in pagos:
            fecha = hoy - timedelta(days=hace)
            valor = valor_vigente(unidad, fecha)
            if valor is None:
                continue
            Pago.objects.create(
                honorario=honorario, fecha=fecha, pesos=pesos,
                unidades=convertir(Decimal(pesos), valor),
                valor_usado=None if unidad == "ARS" else valor, medio="Transferencia (ejemplo)",
            )


def _modelos():
    for nombre, categoria, parrafos in MODELOS:
        contenido, html = _texto_enriquecido(parrafos)
        Modelo.objects.get_or_create(
            nombre=nombre,
            defaults={"categoria": categoria, "contenido": contenido, "html": html},
        )


def _consultas(hoy, usuarios, causas):
    # apellido, asunto, contraparte, estado, hace, próximo contacto (días), causa
    filas = [
        ("Interesada", "Reclamo por producto defectuoso", "Muestra, Pedro", "nueva", 1, 0, None),
        ("Aspirante", "Despido sin causa", "Quimera Seguros S.A.", "presupuestada", 8, -2, None),
        ("Consultante", "Sucesión familiar", "", "documentacion", 20, 5, None),
        ("Visitante", "Divorcio", "", "nueva", 3, 3, None),
        ("Postergado", "Reclamo por ruidos", "", "descartada", 90, None, None),
        ("Aceptante", "Desalojo", "Ensayo, Tomás", "convertida", 160, None, 9),
    ]
    for numero, (apellido, asunto, contraparte, estado, hace, proximo, causa) in enumerate(filas, 101):
        persona = Persona.objects.create(
            apellido=apellido, nombre="Inventado", telefono=f"221 000-{numero:04}",
            email=f"{apellido.lower()}@example.com", notas="Persona inventada.",
        )
        Consulta.objects.create(
            persona=persona, asunto=asunto, contraparte=contraparte, estado=estado,
            fecha=hoy - timedelta(days=hace), responsable=usuarios["abogada"],
            proximo_contacto=None if proximo is None else hoy + timedelta(days=proximo),
            origen="Recomendación (ejemplo)", expediente=causas.get(causa),
            presupuesto="5 JUS (ejemplo)" if estado == "presupuestada" else "",
        )


def cargar(usuarios, con_archivos):
    """Crea todo el juego de datos. `usuarios`: abogada, procurador y administrativo."""
    hoy = timezone.localdate()
    personas = _personas()
    causas = _causas(hoy, usuarios, personas)
    _escritos_y_archivos(hoy, usuarios["abogada"], causas, con_archivos)
    _agenda(hoy, usuarios, causas)
    _caducidad(hoy, causas)
    _honorarios(hoy, causas, personas)
    _modelos()
    _consultas(hoy, usuarios, causas)
