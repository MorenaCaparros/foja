"""Listados para imprimir o abrir con Excel: causas (recorrida) y agenda."""

import csv
import io
from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Max, Prefetch
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from agenda.models import Evento
from comun.formularios import CampoFecha
from comun.vistas import requiere
from respaldos.exportar import _celda

from .models import Expediente, Parte

MAXIMO_DIAS = 366
AGRUPAR = [("juzgado", "Juzgado"), ("responsable", "Responsable"), ("", "Sin agrupar")]


class Persona(forms.ModelChoiceField):
    def label_from_instance(self, usuario):
        return usuario.get_full_name() or usuario.username


def _responsable():
    return Persona(
        get_user_model().miembros.filter(is_active=True).order_by("first_name", "username"),
        label="Responsable", required=False, empty_label="Todo el estudio",
    )


class CausasForm(forms.Form):
    estado = forms.ChoiceField(
        label="Estado", required=False,
        choices=[("", "Todos menos archivadas"), *Expediente.Estado.choices],
    )
    fuero = forms.ChoiceField(
        label="Fuero", required=False, choices=[("", "Todos"), *Expediente.Fuero.choices],
    )
    departamento = forms.CharField(label="Departamento judicial", required=False, max_length=80)
    agrupar = forms.ChoiceField(label="Agrupar por", required=False, choices=AGRUPAR)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsable"] = _responsable()


class AgendaForm(forms.Form):
    desde = forms.DateField(label="Desde", widget=CampoFecha)
    hasta = forms.DateField(label="Hasta", widget=CampoFecha)
    tipo = forms.ChoiceField(
        label="Tipo", required=False, choices=[("", "Todos"), *Evento.Tipo.choices],
    )
    atrasados = forms.BooleanField(
        label="Incluir lo pendiente de antes", required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsable"] = _responsable()

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get("desde"), datos.get("hasta")
        if desde and hasta:
            if hasta < desde:
                self.add_error("hasta", "No puede ser anterior a la fecha inicial.")
            elif (hasta - desde).days > MAXIMO_DIAS:
                self.add_error("hasta", "El período no puede superar un año.")
        return datos


def _nombre(usuario):
    return (usuario.get_full_name() or usuario.username) if usuario else ""


def _causas(datos):
    causas = Expediente.objects.select_related("responsable").annotate(
        ultimo=Max("movimientos__fecha"),
    ).prefetch_related(Prefetch(
        "partes", Parte.objects.filter(rol=Parte.Rol.CLIENTE).select_related("persona"),
        to_attr="clientes",
    ))
    if datos["estado"]:
        causas = causas.filter(estado=datos["estado"])
    else:
        causas = causas.exclude(estado=Expediente.Estado.ARCHIVADO)
    if datos["fuero"]:
        causas = causas.filter(fuero=datos["fuero"])
    if datos["departamento"]:
        causas = causas.filter(departamento_judicial__iexact=datos["departamento"].strip())
    if datos["responsable"]:
        causas = causas.filter(responsable=datos["responsable"])

    agrupar = datos["agrupar"]
    grupos = {}
    for causa in causas.order_by("departamento_judicial", "juzgado", "caratula_busqueda"):
        if agrupar == "juzgado":
            clave = " · ".join(filter(None, [causa.juzgado, causa.departamento_judicial]))
            clave = clave or "Sin juzgado cargado"
        elif agrupar == "responsable":
            clave = _nombre(causa.responsable) or "Sin responsable"
        else:
            clave = ""
        grupos.setdefault(clave, []).append(causa)
    if agrupar == "responsable":
        grupos = dict(sorted(grupos.items()))
    elif not agrupar:
        grupos = {k: sorted(v, key=lambda c: c.caratula_busqueda) for k, v in grupos.items()}

    titulos = [
        "Número", "Carátula", "Cliente", "Fuero", "Juzgado", "Departamento", "Responsable",
        "Estado", "Último movimiento",
    ]
    filas = (
        [c.numero, c.caratula, ", ".join(str(p.persona) for p in c.clientes),
         c.get_fuero_display(), c.juzgado, c.departamento_judicial, _nombre(c.responsable),
         c.get_estado_display(), c.ultimo]
        for lista in grupos.values() for c in lista
    )
    return list(grupos.items()), sum(map(len, grupos.values())), titulos, filas


def _agenda(datos, ver_causas):
    eventos = Evento.objects.select_related("expediente", "responsable")
    rango = eventos.filter(fecha__range=(datos["desde"], datos["hasta"]))
    if datos["atrasados"]:
        rango = rango | eventos.filter(fecha__lt=datos["desde"], cumplido=False)
    if datos["tipo"]:
        rango = rango.filter(tipo=datos["tipo"])
    if datos["responsable"]:
        rango = rango.filter(responsable=datos["responsable"])
    lista = list(rango.order_by("fecha", "hora", "pk"))
    titulos = ["Fecha", "Hora", "Tipo", "Título", "Causa", "Juzgado", "Responsable", "Cumplido"]
    filas = (
        [e.fecha, e.hora, e.get_tipo_display(), e.titulo,
         str(e.expediente) if ver_causas and e.expediente else "",
         e.expediente.juzgado if ver_causas and e.expediente else "",
         _nombre(e.responsable), e.cumplido]
        for e in lista
    )
    return lista, len(lista), titulos, filas


def _descarga(nombre, titulos, filas):
    texto = io.StringIO()
    # Igual que al exportar todo: punto y coma, marca UTF-8 y sin fórmulas coladas.
    planilla = csv.writer(texto, delimiter=";")
    planilla.writerow(titulos)
    planilla.writerows([_celda(valor) for valor in fila] for fila in filas)
    respuesta = HttpResponse(
        texto.getvalue().encode("utf-8-sig"), content_type="text/csv; charset=utf-8",
    )
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}-{timezone.localdate()}.csv"'
    return respuesta


@requiere()
def ver(request):
    ver_causas = request.user.has_perm("expedientes.view_expediente")
    ver_agenda = request.user.has_perm("agenda.view_evento")
    if not (ver_causas or ver_agenda):
        raise PermissionDenied
    que = request.GET.get("que")
    que = que if que in ("causas", "agenda") else "causas"
    if (que == "causas" and not ver_causas) or (que == "agenda" and not ver_agenda):
        raise PermissionDenied

    hoy = timezone.localdate()
    # Al entrar sin filtros ya se ve el listado habitual.
    inicial = (
        {"agrupar": "juzgado"} if que == "causas"
        else {"desde": hoy, "hasta": hoy + timedelta(days=7), "atrasados": True}
    )
    clase = CausasForm if que == "causas" else AgendaForm
    if "ver" in request.GET:
        form = clase(request.GET)
    else:
        form = clase({k: v for k, v in inicial.items()}, initial=inicial)
    contexto = {
        "que": que, "form": form, "hoy": hoy,
        "ver_causas": ver_causas, "ver_agenda": ver_agenda,
    }
    if form.is_valid():
        if que == "causas":
            resultado, cantidad, titulos, filas = _causas(form.cleaned_data)
        else:
            resultado, cantidad, titulos, filas = _agenda(form.cleaned_data, ver_causas)
        if request.GET.get("ver") == "excel":
            return _descarga(que, titulos, filas)
        contexto.update(resultado=resultado, cantidad=cantidad, datos=form.cleaned_data)
    return render(request, "expedientes/listados.html", contexto)
