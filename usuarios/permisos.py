"""Qué puede hacer cada rol. Son valores iniciales: hay que confirmarlos con el estudio.

Administrador/a (socio/a) puede todo dentro de su estudio, incluido manejar a las personas,
borrar causas o personas y ver el registro de cambios.
"""

from .models import Usuario

VER = ("view",)
CARGAR = ("view", "add")
EDITAR = ("view", "add", "change")
TODO = ("view", "add", "change", "delete")

MODELOS_DEL_ESTUDIO = (
    "personas.persona", "expedientes.expediente", "expedientes.parte",
    "expedientes.movimiento", "expedientes.documento", "expedientes.escrito",
    "agenda.evento", "agenda.diainhabil", "caducidad.control", "caducidad.regla",
    "plazos.plazo", "modelos.modelo", "honorarios.honorario", "honorarios.pago",
    "honorarios.valorunidad", "honorarios.gasto", "consultas.consulta", "estudios.invitacion",
)

PERMISOS_POR_ROL = {
    Usuario.Rol.ADMIN: dict.fromkeys(MODELOS_DEL_ESTUDIO, TODO),
    Usuario.Rol.ABOGADO: {
        "personas.persona": EDITAR,
        "expedientes.expediente": EDITAR,
        "expedientes.parte": TODO,
        "expedientes.movimiento": TODO,
        "expedientes.documento": TODO,
        "expedientes.escrito": TODO,
        "agenda.evento": TODO,
        "agenda.diainhabil": TODO,
        "caducidad.control": TODO,
        "caducidad.regla": TODO,
        "plazos.plazo": TODO,
        "modelos.modelo": TODO,
        "honorarios.honorario": TODO,
        "honorarios.pago": TODO,
        "honorarios.valorunidad": TODO,
        "honorarios.gasto": TODO,
        "consultas.consulta": TODO,
    },
    Usuario.Rol.PROCURADOR: {
        "personas.persona": EDITAR,
        "expedientes.expediente": ("view", "change"),
        "expedientes.parte": VER,
        "expedientes.movimiento": EDITAR,
        "expedientes.documento": CARGAR,
        "expedientes.escrito": EDITAR,
        "agenda.evento": EDITAR,
        "agenda.diainhabil": VER,
        "caducidad.control": EDITAR,
        "caducidad.regla": VER,
        "plazos.plazo": VER,
        "modelos.modelo": EDITAR,
        "consultas.consulta": EDITAR,
    },
    Usuario.Rol.ADMINISTRATIVO: {
        "personas.persona": EDITAR,
        "expedientes.expediente": EDITAR,
        "expedientes.parte": EDITAR,
        "expedientes.movimiento": VER,
        "expedientes.documento": CARGAR,
        "expedientes.escrito": VER,
        "agenda.evento": EDITAR,
        "agenda.diainhabil": VER,
        "caducidad.control": VER,
        "caducidad.regla": VER,
        "plazos.plazo": VER,
        "modelos.modelo": VER,
        "honorarios.honorario": VER,
        "honorarios.pago": CARGAR,
        "honorarios.valorunidad": VER,
        "honorarios.gasto": CARGAR,
        "consultas.consulta": EDITAR,
    },
}


def permisos_del_rol(rol):
    """Devuelve permisos con el formato de Django: "app.accion_modelo"."""
    permisos = set()
    for etiqueta, acciones in PERMISOS_POR_ROL.get(rol, {}).items():
        app, modelo = etiqueta.split(".")
        permisos.update(f"{app}.{accion}_{modelo}" for accion in acciones)
    return permisos
