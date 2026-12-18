class CookiesCifradas:
    """Si el pedido llegó cifrado, sus cookies no pueden viajar nunca sin cifrar.

    Se decide en cada pedido porque en la misma instalación conviven la red con HTTPS y
    el acceso sin cifrar desde la propia PC.
    """

    def __init__(self, siguiente):
        self.siguiente = siguiente

    def __call__(self, request):
        respuesta = self.siguiente(request)
        if request.is_secure():
            for cookie in respuesta.cookies.values():
                cookie["secure"] = True
        return respuesta
