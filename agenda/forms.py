from django import forms

from comun.formularios import CampoFecha, CampoHora
from expedientes.models import Expediente
from usuarios.models import Usuario

from .models import Evento


class EventoForm(forms.ModelForm):
    # La causa se elige buscando, no con una lista de cientos de opciones.
    expediente = forms.ModelChoiceField(
        Expediente.objects.all(), required=False, widget=forms.HiddenInput,
    )
    plantilla_campos = "agenda/_campos_evento.html"

    class Meta:
        model = Evento
        fields = [
            "tipo", "titulo", "fecha", "hora", "responsable", "expediente", "notas", "cumplido",
        ]
        widgets = {
            "titulo": forms.TextInput(attrs={"autofocus": True}),
            "fecha": CampoFecha,
            "hora": CampoHora,
            "notas": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, enlace_borrar="", **kwargs):
        super().__init__(*args, **kwargs)
        self.enlace_borrar = enlace_borrar
        if self.instance.pk is None:  # lo que se está agendando todavía no se cumplió
            del self.fields["cumplido"]
        activos = Usuario.miembros.filter(is_active=True)
        if self.instance.responsable_id:
            activos = activos | Usuario.objects.filter(pk=self.instance.responsable_id)
        self.fields["responsable"].queryset = activos.order_by("last_name", "username")

    @property
    def causa_elegida(self):
        valor = self["expediente"].value()
        valor = getattr(valor, "pk", valor)
        return Expediente.objects.filter(pk=valor).first() if str(valor or "").isdigit() else None
