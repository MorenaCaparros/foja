from django.conf import settings


def drive(request):
    """Para las pantallas: si los archivos van a Drive y, a los admins, si hay que avisar algo."""
    datos = {"drive_activo": settings.LEX_ARCHIVOS_EN_DRIVE}
    usuario = getattr(request, "user", None)
    if not (settings.LEX_ARCHIVOS_EN_DRIVE and getattr(request, "estudio_id", None)
            and usuario and usuario.is_authenticated and usuario.es_admin):
        return datos
    from .servicio import conexion

    con = conexion()
    if con is None:
        datos["aviso_drive"] = "sin_conectar"
    elif con.ultimo_error:
        datos["aviso_drive"] = "error"
    elif con.aviso:
        datos["aviso_drive"] = "cuota"
        datos["drive_porcentaje"] = con.porcentaje
    return datos
