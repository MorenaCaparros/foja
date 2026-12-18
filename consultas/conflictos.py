"""Aviso de posible conflicto de intereses.

Compara por persona y por nombre. Un aviso pide revisar; que no haya avisos no descarta
un conflicto (nombres mal escritos, sociedades relacionadas, causas sin cargar).
"""

from comun.texto import normalizar
from expedientes.models import Parte
from personas.models import Persona


def _coinciden(texto):
    palabras = [p for p in normalizar(texto).replace(",", " ").split() if len(p) > 2]
    if not palabras:
        return Persona.objects.none()
    personas = Persona.objects.all()
    for palabra in palabras:
        personas = personas.filter(busqueda__contains=palabra)
    return personas


def revisar(consulta):
    """Devuelve las participaciones que conviene mirar antes de aceptar el caso."""
    partes = Parte.objects.select_related("persona", "expediente")
    avisos = []
    # Quien consulta ya fue contraparte del estudio.
    for parte in partes.filter(persona=consulta.persona, rol=Parte.Rol.CONTRARIO):
        avisos.append(("Quien consulta figura como parte contraria", parte))
    # Contra quien se quiere accionar es, o fue, cliente.
    for parte in partes.filter(persona__in=_coinciden(consulta.contraparte), rol=Parte.Rol.CLIENTE):
        avisos.append(("La contraparte coincide con un cliente del estudio", parte))
    return avisos
