"""Junta en una sola lista cronológica todo lo que pasó (o va a pasar) en una causa."""

from dataclasses import dataclass
from datetime import date, time

from django.urls import reverse
from django.utils import timezone

from comun.texto import normalizar

TIPOS = {
    "movimiento": "Movimientos", "escrito": "Escritos", "archivo": "Archivos", "agenda": "Agenda",
}


AVISOS_DE_TEXTO = {
    "sin_texto": " · escaneado: no se puede buscar adentro",
    "error": " · no se pudo leer su texto",
}


@dataclass
class Item:
    tipo: str
    etiqueta: str
    fecha: date
    hora: time | None
    titulo: str
    detalle: str
    autor: object
    objeto: object
    url: str = ""
    editar: str = ""
    borrar: str = ""
    marcar: str = ""
    estado: str = ""
    icono: str = "⤓"
    imprimir: str = ""
    claves: tuple = ()
    pasar: str = ""
    presentado: date | None = None

    @property
    def texto_busqueda(self):
        return normalizar(f"{self.titulo} {self.detalle} {self.etiqueta} {' '.join(self.claves)}")


def armar(expediente, usuario, tipo="", descendente=False):
    """Devuelve los ítems que el usuario puede ver, con las acciones que puede hacer."""
    hoy = timezone.localdate()
    items = []

    def accion(permiso, nombre, pk):
        return reverse(nombre, args=[pk]) if usuario.has_perm(permiso) else ""

    if tipo in ("", "movimiento") and usuario.has_perm("expedientes.view_movimiento"):
        ve_escritos = usuario.has_perm("expedientes.view_escrito")
        for m in expediente.movimientos.select_related("cargado_por", "escrito"):
            origen = m.escrito if ve_escritos and m.escrito and not m.escrito.eliminado else None
            items.append(Item(
                "movimiento", "Movimiento", m.fecha, None, m.encabezado, m.resto,
                m.cargado_por, m, claves=tuple(m.claves),
                url=reverse("escrito_ver", args=[origen.pk]) if origen else "", icono="✎",
                editar=accion("expedientes.change_movimiento", "movimiento_editar", m.pk),
                borrar=accion("expedientes.delete_movimiento", "movimiento_borrar", m.pk),
            ))

    if tipo in ("", "escrito") and usuario.has_perm("expedientes.view_escrito"):
        puede_editar = usuario.has_perm("expedientes.change_escrito")
        escritos = expediente.escritos.filter(eliminado=None).select_related("modificado_por")
        presentados = dict(
            expediente.movimientos.exclude(escrito=None).values_list("escrito_id", "fecha")
        )
        for e in escritos.defer("contenido", "html"):
            pasar = "" if e.pk in presentados else accion(
                "expedientes.add_movimiento", "escrito_presentar", e.pk,
            )
            abrir = "escrito_editar" if puede_editar else "escrito_ver"
            items.append(Item(
                "escrito", "Escrito", e.fecha, e.hora, e.titulo, "", e.modificado_por, e,
                url=reverse(abrir, args=[e.pk]), icono="✎",
                borrar=accion("expedientes.delete_escrito", "escrito_borrar", e.pk),
                imprimir=reverse("escrito_ver", args=[e.pk]),
                pasar=pasar, presentado=presentados.get(e.pk),
            ))

    if tipo in ("", "archivo") and usuario.has_perm("expedientes.view_documento"):
        for d in expediente.documentos.select_related("subido_por").defer("texto", "busqueda"):
            items.append(Item(
                "archivo", "Archivo", d.fecha, None, d.titulo,
                d.nombre_original + AVISOS_DE_TEXTO.get(d.texto_estado, ""),
                d.subido_por, d,
                url=reverse("descargar_documento", args=[d.pk]),
                editar=accion("expedientes.change_documento", "documento_editar", d.pk),
                borrar=accion("expedientes.delete_documento", "documento_borrar", d.pk),
            ))

    if tipo in ("", "agenda") and usuario.has_perm("agenda.view_evento"):
        for e in expediente.eventos.select_related("responsable"):
            if e.cumplido:
                estado = "cumplido"
            else:
                estado = "vencido" if e.fecha < hoy else "pendiente"
            items.append(Item(
                "agenda", e.get_tipo_display(), e.fecha, e.hora, e.titulo, e.notas,
                e.responsable, e, estado=estado,
                editar=accion("agenda.change_evento", "evento_editar", e.pk),
                borrar=accion("agenda.delete_evento", "evento_borrar", e.pk),
                marcar=accion("agenda.change_evento", "evento_marcar", e.pk),
            ))

    items.sort(
        key=lambda i: (i.fecha, i.hora or time.min, i.objeto.pk), reverse=descendente,
    )
    return items
