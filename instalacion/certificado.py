"""El certificado con el que las PCs de la oficina reconocen a la PC principal (HTTPS).

Se arma una autoridad propia, se firma con ella el certificado del servidor y **la clave
de la autoridad se descarta**: nadie puede firmar después otro certificado en su nombre,
aunque copie la carpeta de datos. Además la autoridad solo vale para los nombres de esta
PC y para direcciones de redes locales.

Si cambia el nombre de la PC hay que crear otro e instalarlo de nuevo en cada computadora.
"""

import ipaddress
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

AUTORIDAD = "estudio-juridico.crt"  # lo que se instala en cada computadora
SERVIDOR = "servidor.crt"
CLAVE = "servidor.key"
ANIOS = 5
REDES_LOCALES = (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
)


def carpeta(datos):
    return datos / "certificado"


def rutas(datos):
    base = carpeta(datos)
    return base / AUTORIDAD, base / SERVIDOR, base / CLAVE


def _nombres_validos(anfitriones):
    """Separa nombres y direcciones de red local; descarta lo que no puede ir."""
    redes = [ipaddress.ip_network(r) for r in REDES_LOCALES]
    nombres, direcciones = [], []
    for anfitrion in anfitriones:
        try:
            direccion = ipaddress.ip_address(anfitrion)
        except ValueError:
            if anfitrion and anfitrion.isascii() and " " not in anfitrion:
                nombres.append(anfitrion.lower())
            continue
        if any(direccion in red for red in redes):
            direcciones.append(direccion)
    return list(dict.fromkeys(nombres)), list(dict.fromkeys(direcciones))


def _usos(**activos):
    todos = dict.fromkeys([
        "digital_signature", "content_commitment", "key_encipherment", "data_encipherment",
        "key_agreement", "key_cert_sign", "crl_sign", "encipher_only", "decipher_only",
    ], False)
    return x509.KeyUsage(**{**todos, **activos})


def crear(datos, anfitriones, ahora=None):
    """Crea (o reemplaza) los tres archivos. Devuelve la ruta del que se instala."""
    nombres, direcciones = _nombres_validos(anfitriones)
    if not nombres:
        raise ValueError("No se pudo saber el nombre de esta PC.")
    ahora = ahora or datetime.now(timezone.utc)
    desde, hasta = ahora - timedelta(days=1), ahora + timedelta(days=365 * ANIOS)
    equipo = next((n for n in nombres if n != "localhost"), nombres[0])

    clave_autoridad = ec.generate_private_key(ec.SECP256R1())
    clave_servidor = ec.generate_private_key(ec.SECP256R1())
    autoridad = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, f"Estudio Juridico ({equipo})"[:64]),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Estudio Juridico"),
    ])
    permitidos = [x509.DNSName(n) for n in nombres]
    permitidos += [x509.IPAddress(ipaddress.ip_network(r)) for r in REDES_LOCALES]
    id_autoridad = x509.SubjectKeyIdentifier.from_public_key(clave_autoridad.public_key())

    raiz = (
        x509.CertificateBuilder().subject_name(autoridad).issuer_name(autoridad)
        .public_key(clave_autoridad.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(desde).not_valid_after(hasta)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(_usos(key_cert_sign=True, crl_sign=True), critical=True)
        .add_extension(x509.NameConstraints(permitidos, None), critical=True)
        .add_extension(id_autoridad, critical=False)
        .sign(clave_autoridad, hashes.SHA256())
    )
    servidor = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, equipo[:64])]))
        .issuer_name(autoridad)
        .public_key(clave_servidor.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(desde).not_valid_after(hasta)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(_usos(digital_signature=True), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName(n) for n in nombres]
                + [x509.IPAddress(d) for d in direcciones]
            ),
            critical=False,
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(id_autoridad),
            critical=False,
        )
        .sign(clave_autoridad, hashes.SHA256())
    )

    ruta_autoridad, ruta_servidor, ruta_clave = rutas(datos)
    carpeta(datos).mkdir(parents=True, exist_ok=True)
    pem = serialization.Encoding.PEM
    ruta_clave.write_bytes(clave_servidor.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    ruta_servidor.write_bytes(servidor.public_bytes(pem))
    ruta_autoridad.write_bytes(raiz.public_bytes(pem))
    return ruta_autoridad


def existe(datos):
    return all(ruta.is_file() for ruta in rutas(datos))


def revisar(datos, equipo, ahora=None):
    """Datos del certificado actual y qué le pasa, o None si no hay ninguno."""
    if not existe(datos):
        return None
    ruta_autoridad, ruta_servidor, _ = rutas(datos)
    raiz = x509.load_pem_x509_certificate(ruta_autoridad.read_bytes())
    servidor = x509.load_pem_x509_certificate(ruta_servidor.read_bytes())
    nombres = servidor.extensions.get_extension_for_class(
        x509.SubjectAlternativeName,
    ).value.get_values_for_type(x509.DNSName)
    ahora = ahora or datetime.now(timezone.utc)
    vence = servidor.not_valid_after_utc
    problema = ""
    if equipo.lower() not in nombres:
        problema = "Esta PC cambió de nombre: crear otro certificado e instalarlo de nuevo."
    elif vence - ahora < timedelta(days=60):
        problema = "El certificado está por vencer: crear otro e instalarlo de nuevo."
    # La «huella digital» que muestra Windows, para comparar antes de instalarlo.
    huella = raiz.fingerprint(hashes.SHA1()).hex()  # noqa: S303 (solo para reconocerlo)
    return {"huella": huella, "vence": vence, "problema": problema, "nombres": nombres}
