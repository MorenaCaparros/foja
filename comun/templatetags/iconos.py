from django import template
from django.templatetags.static import static
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def icono(nombre, clase="ic"):
    """Un ícono de static/iconos.svg, del color del texto. Decorativo: lo nombra el texto al lado."""
    return format_html(
        '<svg class="{}" aria-hidden="true" focusable="false"><use href="{}#{}"></use></svg>',
        clase, static("iconos.svg"), nombre,
    )


@register.simple_tag(takes_context=True)
def actual(context, nombre, exacto=False):
    """Marca la sección en la que se está, para el menú: aria-current="page"."""
    from django.urls import NoReverseMatch, reverse

    request = context.get("request")
    try:
        direccion = reverse(nombre)
    except NoReverseMatch:
        return ""
    if request is None:
        return ""
    coincide = request.path == direccion if exacto else request.path.startswith(direccion)
    return format_html(' aria-current="page"') if coincide else ""
