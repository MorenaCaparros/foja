"""Un estudio nunca ve ni modifica nada de otro.

Se arman dos estudios con datos inventados. Entrando como admin del estudio A se recorren
TODAS las direcciones del sistema (también las que se agreguen en el futuro), con los
números de las cosas del estudio B, por GET y por POST. En ninguna respuesta puede aparecer
un texto de B, ninguna puede fallar con un error 500 y los datos de B tienen que quedar
iguales.
"""

import io
import re
import shutil
import tempfile
import zipfile

from django.apps import apps
from django.db import models
from django.test import TestCase, override_settings
from django.urls import URLResolver, get_resolver

from estudios import actual
from estudios.base import DelEstudio
from estudios.middleware import CLAVE_SESION
from estudios.models import Estudio, Membresia
from expedientes import datos_inventados
from usuarios.models import Usuario

MARCA = "secretob"  # en minúsculas: las búsquedas guardan el texto normalizado
# Lo que se busca: encuentra la marca, pero si la pantalla lo repite no la contiene.
BUSCAR = "secreto"

# Direcciones que no se prueban, con el motivo.
SALTEAR = {
    "salir/": "cierra la sesión del test",
}
CONVERSOR = re.compile(r"<(?:(\w+):)?(\w+)>")


def direcciones():
    """Todas las rutas del proyecto salvo el panel de Django: (ruta, nombre)."""

    def recorrer(patrones, prefijo):
        for patron in patrones:
            if isinstance(patron, URLResolver):
                if patron.namespace == "admin":
                    continue
                yield from recorrer(patron.url_patterns, prefijo + str(patron.pattern))
            else:
                yield prefijo + str(patron.pattern), patron.name

    return list(recorrer(get_resolver().url_patterns, ""))


def modelos_del_estudio():
    return [m for m in apps.get_models() if issubclass(m, DelEstudio)]


def usuarios_de(estudio, sufijo):
    with actual.activar(estudio):
        usuarios = {}
        for nombre, rol in (("socia", "admin"), ("abogada", "abogado"),
                            ("procurador", "procurador"), ("administrativo", "administrativo")):
            usuarios[nombre] = Usuario.objects.create_user(
                f"{nombre}-{sufijo}", password="clave-de-prueba", rol=rol,
                first_name=nombre,
            )
        return usuarios


def marcar(estudio):
    """Agrega la marca a todos los textos libres de B, sin pasar por `save`."""
    for modelo in modelos_del_estudio() + [Usuario]:
        campos = [
            f.name for f in modelo._meta.concrete_fields
            if isinstance(f, (models.CharField, models.TextField))
            and not f.choices and not f.unique and f.name not in ("password", "username", "email")
            and not isinstance(f, (models.EmailField, models.URLField))
        ]
        if modelo is Usuario:
            manager, objetos = Usuario.objects, Usuario.objects.filter(membresias__estudio=estudio)
        else:
            manager = modelo.todos
            objetos = manager.filter(estudio=estudio)
        for objeto in objetos:
            for campo in campos:
                largo = modelo._meta.get_field(campo).max_length or 10_000
                valor = getattr(objeto, campo) or ""
                if valor:  # los vacíos quedan vacíos: hay campos únicos si tienen algo
                    setattr(objeto, campo, f"{valor} {MARCA}"[-largo:])
            manager.filter(pk=objeto.pk).update(**{c: getattr(objeto, c) for c in campos})


def foto(estudio):
    """Todo lo de B, para comparar antes y después."""
    datos = {}
    for modelo in modelos_del_estudio():
        datos[modelo._meta.label] = sorted(
            map(str, modelo.todos.filter(estudio=estudio).values_list())
        )
    datos["usuarios"] = sorted(
        map(str, Usuario.objects.filter(membresias__estudio=estudio).values_list(
            "pk", "username", "is_active", "first_name",
        ))
    )
    datos["membresias"] = sorted(
        map(str, Membresia.objects.filter(estudio=estudio).values_list())
    )
    return datos


def contenido(respuesta):
    """El texto de la respuesta, abriendo los ZIP y archivos de Word."""
    if getattr(respuesta, "streaming", False):
        crudo = b"".join(respuesta.streaming_content)
    else:
        crudo = respuesta.content
    if crudo[:2] == b"PK":
        partes = []
        with zipfile.ZipFile(io.BytesIO(crudo)) as zf:
            for nombre in zf.namelist():
                partes.append(nombre)
                partes.append(zf.read(nombre).decode("utf-8", errors="ignore"))
        return "\n".join(partes).lower()
    return crudo.decode("utf-8", errors="ignore").lower()


class AislamientoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.media = tempfile.mkdtemp()
        cls.ajustes = override_settings(MEDIA_ROOT=cls.media)
        cls.ajustes.enable()
        cls.a = Estudio.objects.create(nombre="Estudio A", tipo="equipo")
        cls.b = Estudio.objects.create(nombre="Estudio B", tipo="equipo")
        cls.usuarios_a = usuarios_de(cls.a, "a")
        usuarios_b = usuarios_de(cls.b, "b")
        for estudio, usuarios in ((cls.a, cls.usuarios_a), (cls.b, usuarios_b)):
            with actual.activar(estudio):
                datos_inventados.cargar(usuarios, con_archivos=True)
        marcar(cls.b)
        # Números a probar: hasta tres de cada cosa de B, y sus personas usuarias.
        numeros = set(
            Usuario.objects.filter(membresias__estudio=cls.b).values_list("pk", flat=True)
        )
        numeros.add(cls.b.pk)
        for modelo in modelos_del_estudio():
            numeros.update(
                modelo.todos.filter(estudio=cls.b).order_by("pk").values_list("pk", flat=True)[:3]
            )
        cls.numeros = sorted(numeros)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.ajustes.disable()
        shutil.rmtree(cls.media, ignore_errors=True)

    def revisar(self, metodo, url, **extra):
        respuesta = getattr(self.client, metodo)(url, **extra)
        self.assertLess(respuesta.status_code, 500, f"{metodo.upper()} {url}")
        self.assertNotIn(MARCA, contenido(respuesta), f"{metodo.upper()} {url} muestra datos de B")

    def test_hay_datos_en_los_dos(self):
        self.assertGreater(len(self.numeros), 20)
        with actual.activar(self.a):
            from expedientes.models import Expediente
            self.assertTrue(Expediente.objects.exists())
            self.assertFalse(Expediente.objects.filter(caratula__icontains=MARCA).exists())

    def test_ninguna_direccion_muestra_ni_cambia_datos_de_otro_estudio(self):
        antes = foto(self.b)
        rutas = direcciones()
        self.assertGreater(len(rutas), 50)
        probadas = 0
        for socio in ("socia", "procurador"):
            self.client.force_login(self.usuarios_a[socio])
            for ruta, nombre in rutas:
                if ruta in SALTEAR:
                    continue
                if CONVERSOR.search(ruta):
                    urls = [
                        "/" + CONVERSOR.sub(lambda m, n=n: str(n), ruta)
                        for n in self.numeros
                    ]
                else:
                    urls = ["/" + ruta]
                for url in urls:
                    with self.subTest(usuario=socio, url=url, nombre=nombre):
                        # Con texto de búsqueda y filtros, por si la pantalla los usa.
                        self.revisar("get", url, data={"q": BUSCAR, "usuario": self.numeros[0]})
                        self.revisar("post", url, data={"q": BUSCAR}, HTTP_HX_REQUEST="true")
                        probadas += 1
        self.assertGreater(probadas, 500)
        self.assertEqual(foto(self.b), antes, "Cambiaron datos del estudio B")

    def test_las_consultas_sin_estudio_fallan(self):
        from expedientes.models import Expediente

        with actual.ninguno():
            with self.assertRaises(actual.SinEstudio):
                list(Expediente.objects.all())
            with self.assertRaises(actual.SinEstudio):
                Expediente(caratula="x", fuero="civil").save()

    def test_no_se_guarda_algo_de_otro_estudio(self):
        from expedientes.models import Expediente

        with actual.activar(self.b):
            ajena = Expediente.objects.first()
        with actual.activar(self.a), self.assertRaises(ValueError):
            ajena.save()

    def test_desplegables_solo_con_gente_del_estudio(self):
        with actual.activar(self.a):
            self.assertEqual(
                set(Usuario.miembros.values_list("pk", flat=True)),
                {u.pk for u in self.usuarios_a.values()},
            )

    def test_persona_en_dos_estudios_ve_solo_el_elegido(self):
        """Trabaja en A y tiene además su estudio propio B: nunca se mezclan."""
        from expedientes.models import Expediente

        abogada = self.usuarios_a["abogada"]
        Membresia.objects.create(estudio=self.b, usuario=abogada, rol="admin")
        self.client.force_login(abogada)
        with actual.activar(self.a):
            causa_a = Expediente.objects.first()
        with actual.activar(self.b):
            causa_b = Expediente.objects.first()

        # Empieza en uno de los dos; se elige A.
        self.client.post(f"/estudio/{self.a.pk}/elegir/")
        self.assertEqual(self.client.session[CLAVE_SESION], self.a.pk)
        self.assertEqual(self.client.get(f"/causas/{causa_a.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/causas/{causa_b.pk}/").status_code, 404)
        self.assertNotIn(MARCA, contenido(self.client.get("/causas/", {"q": BUSCAR})))

        # En B ve lo de B, con su rol de B, y nada de A.
        self.client.post(f"/estudio/{self.b.pk}/elegir/")
        self.assertEqual(self.client.get(f"/causas/{causa_b.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/causas/{causa_a.pk}/").status_code, 404)
        self.assertEqual(self.client.get("/cambios/").status_code, 200)  # admin solo en B

    def test_no_se_elige_un_estudio_ajeno(self):
        self.client.force_login(self.usuarios_a["socia"])
        self.assertEqual(self.client.post(f"/estudio/{self.b.pk}/elegir/").status_code, 404)
        self.assertNotEqual(self.client.session.get(CLAVE_SESION), self.b.pk)

    def test_sacada_de_todos_sus_estudios_queda_afuera(self):
        procurador = self.usuarios_a["procurador"]
        self.client.force_login(procurador)
        Membresia.objects.filter(usuario=procurador).update(activa=False)
        # No ve nada: solo la pantalla para crear un estudio o aceptar una invitación.
        from expedientes.models import Expediente

        with actual.activar(self.a):
            caratula = Expediente.objects.first().caratula
        for url in ("/", "/causas/", "/agenda/", "/personas/"):
            respuesta = self.client.get(url)
            self.assertContains(respuesta, "No estás en ningún estudio")
            self.assertNotContains(respuesta, caratula)
