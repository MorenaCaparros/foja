def en_esta_pc(request):
    """¿El pedido viene de la misma PC donde corre el sistema?"""
    return request.META.get("REMOTE_ADDR") in ("127.0.0.1", "::1")
