"""Búsqueda en todo: causas, personas, escritos, archivos, movimientos y agenda."""

from dataclasses import dataclass

from django.db.models import Q
from django.urls import reverse

from agenda.models import Evento
from comun.texto import normalizar
from personas.models import Persona

from .busqueda import buscar as buscar_causas
from .models import Documento, Escrito, Movimiento

MINIMO = 2
ALREDEDOR = 70


@dataclass
class Hallazgo:
    titulo: str
    detalle: str
    url: str
    fragmento: tuple = ()  # (antes, coincidencia, después)


def fragmento(texto, palabras):
    """Un recorte del texto alrededor de la primera palabra encontrada."""
    if not texto:
        return ()
    # Posición de cada carácter normalizado dentro del texto original.
    normal, origen = [], []
    for posicion, caracter in enumerate(texto):
        convertido = " " if caracter.isspace() else normalizar(caracter)
        normal.append(convertido)
        origen.extend([posicion] * len(convertido))
    normal = "".join(normal)
    for palabra in palabras:
        inicio = normal.find(palabra)
        if inicio < 0:
            continue
        desde, hasta = origen[inicio], origen[inicio + len(palabra) - 1] + 1
        antes = texto[max(0, desde - ALREDEDOR):desde]
        despues = texto[hasta:hasta + ALREDEDOR]
        return (
            ("…" if desde > ALREDEDOR else "") + antes,
            texto[desde:hasta],
            despues + ("…" if hasta + ALREDEDOR < len(texto) else ""),
        )
    return ()


def _con_todas(queryset, campo, palabras):
    for palabra in palabras:
        queryset = queryset.filter(**{f"{campo}__contains": palabra})
    return queryset


def buscar(texto, usuario, causa=None, limite=20):
    """Devuelve [(grupo, [Hallazgo], hay_más)] con lo que el usuario puede ver."""
    palabras = normalizar(texto).split()
    if not palabras or len("".join(palabras)) < MINIMO:
        return []
    grupos = []
    puede = usuario.has_perm
    ve_causas = puede("expedientes.view_expediente")

    def agregar(nombre, queryset, convertir):
        filas = list(queryset[:limite + 1])
        if filas:
            grupos.append((nombre, [convertir(f) for f in filas[:limite]], len(filas) > limite))

    def en_causa(queryset):
        return queryset.filter(expediente=causa) if causa else queryset

    if ve_causas and not causa:
        agregar("Causas", buscar_causas(texto), lambda c: Hallazgo(
            c.caratula, " · ".join(p for p in (c.numero, c.get_fuero_display()) if p),
            reverse("ficha", args=[c.pk]),
        ))
    if puede("personas.view_persona") and not causa:
        agregar(
            "Personas", _con_todas(Persona.objects.order_by("busqueda"), "busqueda", palabras),
            lambda p: Hallazgo(str(p), p.telefono, reverse("persona", args=[p.pk])),
        )
    if not ve_causas:
        return grupos
    if puede("expedientes.view_escrito"):
        abrir = "escrito_editar" if puede("expedientes.change_escrito") else "escrito_ver"
        escritos = en_causa(Escrito.objects.filter(eliminado=None).select_related("expediente"))
        agregar(
            "Escritos",
            _con_todas(escritos.defer("contenido", "html"), "busqueda", palabras).order_by("-fecha", "-pk"),
            lambda e: Hallazgo(
                e.titulo, f"{e.fecha:%d/%m/%Y} · {e.expediente.caratula}",
                reverse(abrir, args=[e.pk]), fragmento(e.texto, palabras),
            ),
        )
    if puede("expedientes.view_documento"):
        documentos = en_causa(Documento.objects.select_related("expediente"))
        agregar(
            "Archivos",
            _con_todas(documentos, "busqueda", palabras).order_by("-fecha", "-pk"),
            lambda d: Hallazgo(
                d.titulo, f"{d.fecha:%d/%m/%Y} · {d.expediente.caratula} · {d.nombre_original}",
                reverse("descargar_documento", args=[d.pk]), fragmento(d.texto, palabras),
            ),
        )
    if puede("expedientes.view_movimiento"):
        movimientos = en_causa(Movimiento.objects.select_related("expediente"))
        movimientos = _con_todas(movimientos, "busqueda", palabras)
        agregar("Movimientos", movimientos.order_by("-fecha", "-pk"), lambda m: Hallazgo(
            m.encabezado[:120],
            " · ".join(p for p in (
                f"{m.fecha:%d/%m/%Y}", m.expediente.caratula, m.palabras_clave,
            ) if p),
            reverse("ficha", args=[m.expediente_id]), fragmento(m.descripcion, palabras),
        ))
    if puede("agenda.view_evento"):
        eventos = en_causa(Evento.objects.select_related("expediente"))
        for palabra in texto.split():
            eventos = eventos.filter(Q(titulo__icontains=palabra) | Q(notas__icontains=palabra))
        agregar("Agenda", eventos.order_by("-fecha", "-pk"), lambda e: Hallazgo(
            e.titulo,
            f"{e.fecha:%d/%m/%Y} · {e.get_tipo_display()}"
            + (f" · {e.expediente.caratula}" if e.expediente else ""),
            reverse("ficha", args=[e.expediente_id]) if e.expediente_id
            else f"{reverse('agenda')}?mes={e.fecha:%Y-%m}",
        ))
    return grupos
