"""Estilos y scripts con el contenido en el nombre, para que el navegador no use una versión vieja.

No se reescriben referencias dentro de los archivos: los de terceros (como el editor) traen
referencias a archivos que no se distribuyen y harían fallar la publicación.
"""

from whitenoise.storage import CompressedManifestStaticFilesStorage


class Estaticos(CompressedManifestStaticFilesStorage):
    patterns = ()
    manifest_strict = False  # un archivo sin versión se sirve con su nombre de siempre
