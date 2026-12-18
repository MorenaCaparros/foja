import unicodedata


def normalizar(texto):
    """Minúsculas, sin acentos y con espacios simples: para buscar y ordenar."""
    descompuesto = unicodedata.normalize("NFKD", texto or "")
    sin_acentos = "".join(c for c in descompuesto if not unicodedata.combining(c))
    return " ".join(sin_acentos.casefold().split())
