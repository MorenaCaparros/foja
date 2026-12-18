"""Reglas para sumar, cambiar y sacar personas de un estudio.

- Nunca se queda un estudio sin admin: no se saca, no se baja de rol y no se va el último.
- A quien no es admin lo saca cualquier admin.
- A un admin no lo saca otro admin solo: lo pide uno y lo confirma otro distinto (de quien
  pide y de quien sale). Si no hay un tercero, o si el estudio así lo eligió, decide soporte.
- Quien se va o es sacado deja de ver el estudio en el pedido siguiente. Sus causas, sus
  vencimientos y sus consultas pueden pasar a otra persona del estudio.
"""

from django.db import transaction
from django.utils import timezone

from auditoria import registro
from usuarios.models import Usuario

from . import actual, correo
from .models import Estudio, Invitacion, Membresia, PedidoDeBaja

ADMIN = Usuario.Rol.ADMIN


class NoSePuede(Exception):
    """La regla no deja hacerlo. El mensaje se muestra tal cual."""


def admins(estudio_id):
    return Membresia.objects.filter(estudio_id=estudio_id, activa=True, rol=ADMIN)


def miembro(estudio_id, usuario_id):
    """La membresía activa de esa persona en ese estudio, o NoSePuede."""
    membresia = Membresia.objects.filter(
        estudio_id=estudio_id, usuario_id=usuario_id, activa=True,
    ).select_related("usuario", "estudio").first()
    if membresia is None:
        raise NoSePuede("Esa persona no está en el estudio.")
    return membresia


def _es_admin(estudio_id, usuario):
    return admins(estudio_id).filter(usuario=usuario).exists()


def _exigir_admin(estudio_id, usuario):
    if not _es_admin(estudio_id, usuario):
        raise NoSePuede("Solo quien administra el estudio puede hacerlo.")


def pendientes_de(membresia):
    """Cuántas cosas sin terminar tiene a su cargo (para pedir a quién pasarlas)."""
    from agenda.models import Evento
    from consultas.models import Consulta
    from expedientes.models import Expediente

    usuario = membresia.usuario
    with actual.activar(membresia.estudio_id):
        return (
            Expediente.objects.filter(responsable=usuario).count()
            + Evento.objects.filter(responsable=usuario, cumplido=False).count()
            + Consulta.objects.filter(responsable=usuario).count()
        )


@transaction.atomic
def cambiar_rol(membresia, rol, por):
    _exigir_admin(membresia.estudio_id, por)
    if rol not in Usuario.Rol.values:
        raise NoSePuede("Ese rol no existe.")
    if membresia.rol == ADMIN and rol != ADMIN:
        if membresia.usuario_id != por.pk:
            raise NoSePuede(
                "A otra persona administradora no se le cambia el rol: hay que pedir sacarla, "
                "y eso lo confirma otro admin o soporte."
            )
        if admins(membresia.estudio_id).count() == 1:
            raise NoSePuede("Sos la única persona administradora: primero nombrá a otra.")
    era_admin = membresia.rol == ADMIN
    membresia.rol = rol
    membresia.save(update_fields=["rol"])
    if rol == ADMIN and not era_admin:
        # Todos los admins se enteran: un admin nuevo puede confirmar salidas de otros.
        correo.avisar_admins(
            membresia.estudio_id, "hay una persona administradora nueva",
            f"{correo.nombre(por)} hizo admin de «{membresia.estudio}» a "
            f"{correo.nombre(membresia.usuario)}.",
            sin=[por],
        )
        registro.anotar(
            "cambio", "estudios.membresia",
            f"{correo.nombre(por)} hizo admin a {correo.nombre(membresia.usuario)}.",
            objeto_id=membresia.pk, estudio_id=membresia.estudio_id,
        )


@transaction.atomic
def sacar(membresia, por, reasignar_a=None):
    """Sacar a alguien que no es admin."""
    _exigir_admin(membresia.estudio_id, por)
    if membresia.usuario_id == por.pk:
        raise NoSePuede("Para irte del estudio usá «Irme del estudio».")
    if membresia.rol == ADMIN:
        raise NoSePuede("A una persona administradora hay que pedir sacarla.")
    _dar_de_baja(membresia, reasignar_a, motivo=f"La sacó {correo.nombre(por)}")


@transaction.atomic
def irse(membresia, reasignar_a=None):
    if membresia.rol == ADMIN and admins(membresia.estudio_id).count() == 1:
        raise NoSePuede(
            "Sos la única persona administradora: antes de irte nombrá a otra persona admin."
        )
    _dar_de_baja(membresia, reasignar_a, motivo="Se fue del estudio")


def _dar_de_baja(membresia, reasignar_a, motivo):
    estudio_id, usuario = membresia.estudio_id, membresia.usuario
    if reasignar_a is not None:
        miembro(estudio_id, reasignar_a.pk)  # tiene que ser del mismo estudio
        if reasignar_a.pk == usuario.pk:
            raise NoSePuede("Elegí a otra persona para pasarle sus cosas.")
        _reasignar(estudio_id, usuario, reasignar_a)
    membresia.activa = False
    membresia.save(update_fields=["activa"])
    _cortar_google(estudio_id, usuario)
    # Pedidos para sacarla que quedaron abiertos: ya no hacen falta.
    with actual.activar(estudio_id):
        PedidoDeBaja.objects.filter(persona=usuario, resuelto=None, anulado=False).update(
            resuelto=timezone.now(),
        )
    registro.anotar(
        "baja", "estudios.membresia", f"{correo.nombre(usuario)} ya no está en el estudio. {motivo}.",
        objeto_id=membresia.pk, estudio_id=estudio_id,
    )
    correo.avisar_admins(
        estudio_id, "una persona dejó el estudio",
        f"{correo.nombre(usuario)} ya no forma parte de «{membresia.estudio}». {motivo}.",
        sin=[usuario],
    )


def _cortar_google(estudio_id, usuario):
    """Quien se va deja de recibir la agenda en su Google.

    Si el Drive del estudio era de su cuenta, se desconecta: los archivos nuevos no pueden
    seguir yendo al Drive de alguien que ya no está.
    """
    from agenda.models import ConexionGoogle
    from drive.models import ConexionDrive

    ConexionGoogle.todos.filter(estudio_id=estudio_id, usuario=usuario).update(token_cifrado="", ultimo_error="")
    drive = ConexionDrive.todos.filter(estudio_id=estudio_id, conectada_por=usuario).exclude(token_cifrado="")
    if drive.update(token_cifrado="", ultimo_error="Se desconectó porque quien lo conectó dejó el estudio."):
        correo.avisar_admins(
            estudio_id, "hay que volver a conectar el Google Drive",
            f"El Drive del estudio estaba conectado con la cuenta de {correo.nombre(usuario)}, que ya no "
            "forma parte del estudio. Hasta que un admin conecte otra cuenta no se pueden subir archivos.",
            sin=[usuario],
        )


def _reasignar(estudio_id, de, a):
    from agenda.models import Evento
    from consultas.models import Consulta
    from expedientes.models import Expediente

    with actual.activar(estudio_id), registro.sin_registrar():
        causas = Expediente.objects.filter(responsable=de).update(responsable=a)
        eventos = Evento.objects.filter(responsable=de, cumplido=False).update(responsable=a)
        consultas = Consulta.objects.filter(responsable=de).update(responsable=a)
    if causas or eventos or consultas:
        registro.anotar(
            "cambio", "estudios.membresia",
            f"Pasaron de {correo.nombre(de)} a {correo.nombre(a)}: {causas} causas, "
            f"{eventos} vencimientos o tareas y {consultas} consultas.",
            estudio_id=estudio_id,
        )


# --- Sacar a un admin ----------------------------------------------------------------

@transaction.atomic
def pedir_baja_admin(membresia, por):
    estudio_id = membresia.estudio_id
    _exigir_admin(estudio_id, por)
    if membresia.rol != ADMIN:
        raise NoSePuede("Esa persona no es admin: se la puede sacar directamente.")
    if membresia.usuario_id == por.pk:
        raise NoSePuede("Para irte del estudio usá «Irme del estudio».")
    with actual.activar(estudio_id):
        if any(p.pendiente for p in PedidoDeBaja.objects.filter(persona=membresia.usuario)):
            raise NoSePuede("Ya hay un pedido abierto para sacar a esa persona.")
        terceros = admins(estudio_id).exclude(usuario_id__in=[por.pk, membresia.usuario_id])
        para_soporte = (
            membresia.estudio.baja_de_admin == Estudio.BajaDeAdmin.SOPORTE or not terceros.exists()
        )
        pedido = PedidoDeBaja.objects.create(
            persona=membresia.usuario, pedido_por=por, para_soporte=para_soporte,
        )
    quien, sale = correo.nombre(por), correo.nombre(membresia.usuario)
    texto = f"{quien} pidió sacar a {sale} de «{membresia.estudio}»."
    if para_soporte:
        correo.avisar_soporte("pedido para sacar a un admin", texto + " Lo decide soporte.")
        correo.avisar_admins(estudio_id, "pedido para sacar a un admin",
                             texto + " Como no hay otra persona admin que lo confirme, lo decide soporte.",
                             sin=[por])
    else:
        correo.avisar_admins(estudio_id, "pedido para sacar a un admin",
                             texto + " Tiene que confirmarlo otra persona admin, desde "
                             "«Personas del estudio». Vence en 7 días.", sin=[por])
    return pedido


@transaction.atomic
def confirmar_baja(pedido, por):
    """Lo confirma otro admin (ni quien pidió ni quien sale) o, si es para soporte, soporte."""
    if not pedido.pendiente:
        raise NoSePuede("Ese pedido ya no está abierto.")
    estudio_id = pedido.estudio_id
    if pedido.para_soporte:
        if not por.is_superuser:
            raise NoSePuede("Este pedido lo decide soporte.")
    else:
        _exigir_admin(estudio_id, por)
        if por.pk in (pedido.persona_id, pedido.pedido_por_id):
            raise NoSePuede("Lo tiene que confirmar otra persona admin.")
        # Si no, quien pide podría nombrar admin a alguien de confianza para que confirme.
        if not admins(estudio_id).filter(usuario=por, admin_desde__lte=pedido.creado).exists():
            raise NoSePuede(
                "Lo tiene que confirmar alguien que ya era admin cuando se hizo el pedido."
            )
    membresia = Membresia.objects.filter(
        estudio_id=estudio_id, usuario_id=pedido.persona_id, activa=True,
    ).select_related("usuario", "estudio").first()
    with actual.activar(estudio_id):
        pedido.confirmado_por, pedido.resuelto = por, timezone.now()
        pedido.save(update_fields=["confirmado_por", "resuelto"])
        if membresia is None:
            return  # ya no estaba
        if membresia.rol == ADMIN and admins(estudio_id).count() == 1:
            raise NoSePuede("Es la única persona administradora: no se la puede sacar.")
        _dar_de_baja(membresia, None, motivo=(
            f"Lo pidió {correo.nombre(pedido.pedido_por) if pedido.pedido_por else 'un admin'} "
            f"y lo confirmó {'soporte' if pedido.para_soporte else correo.nombre(por)}"
        ))


def anular_baja(pedido, por):
    """Lo anula quien lo pidió (se arrepintió) o soporte (rechazado)."""
    if not pedido.pendiente:
        raise NoSePuede("Ese pedido ya no está abierto.")
    if not (por.is_superuser or pedido.pedido_por_id == por.pk):
        raise NoSePuede("Solo quien lo pidió puede anularlo.")
    with actual.activar(pedido.estudio_id):
        pedido.anulado = True
        pedido.save(update_fields=["anulado"])


# --- Invitaciones --------------------------------------------------------------------

MAXIMO_INVITACIONES = 20


def invitar(estudio_id, email, rol, por):
    _exigir_admin(estudio_id, por)
    email = email.strip().lower()
    if rol not in Usuario.Rol.values:
        raise NoSePuede("Ese rol no existe.")
    if Membresia.objects.filter(estudio_id=estudio_id, activa=True, usuario__email__iexact=email).exists():
        raise NoSePuede("Esa persona ya está en el estudio.")
    with actual.activar(estudio_id):
        abiertas = [i for i in Invitacion.objects.all() if i.vigente]
        if len(abiertas) >= MAXIMO_INVITACIONES:
            raise NoSePuede("Hay demasiadas invitaciones sin usar. Anulá alguna antes.")
        for vieja in abiertas:
            if vieja.email == email:
                vieja.anulada = True  # una sola vigente por correo
                vieja.save(update_fields=["anulada"])
        return Invitacion.objects.create(email=email, rol=rol, invitada_por=por)


@transaction.atomic
def aceptar(invitacion, usuario):
    """Suma a la persona al estudio con el rol de la invitación. Un solo uso."""
    invitacion = Invitacion.todos.select_for_update().get(pk=invitacion.pk)
    if not invitacion.vigente:
        raise NoSePuede("La invitación venció, ya se usó o la anularon.")
    with actual.activar(invitacion.estudio_id):
        Membresia.objects.update_or_create(
            estudio_id=invitacion.estudio_id, usuario=usuario,
            defaults={"rol": invitacion.rol, "activa": True},
        )
        invitacion.usada = timezone.now()
        invitacion.save(update_fields=["usada"])
    correo.avisar_admins(
        invitacion.estudio_id, "se sumó una persona",
        f"{correo.nombre(usuario)} aceptó la invitación y ya está en «{invitacion.estudio}» "
        f"como {Usuario.Rol(invitacion.rol).label}.",
        sin=[usuario],
    )
