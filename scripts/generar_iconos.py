"""Genera el logo de Foja (static/logo.svg) y sus íconos PNG e ICO desde un mismo dibujo.

El dibujo: una foja con renglones y un sello redondo con la F, sobre fondo bordó.
Solo hace falta correrlo si cambia el logo. Necesita Pillow (está en .venv-videos):

    .venv-videos\\Scripts\\python -I scripts\\generar_iconos.py
"""

import math
from pathlib import Path

from PIL import Image, ImageDraw

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "static" / "iconos"
LOGO = RAIZ / "static" / "logo.svg"

BORDO = "#722f57"
CLARO = "#8a3a6a"
OSCURO = "#5a2244"
DOBLEZ = "#f0dde9"
RENGLON = "#e3c7d7"
PERLA = "#f0b9d6"
BLANCO = "#ffffff"
AUMENTO = 4  # se dibuja más grande y se achica, para bordes suaves

# Todo en unidades de 512.
HOJA = "M160 88H304L376 160V400A24 24 0 0 1 352 424H160A24 24 0 0 1 136 400V112A24 24 0 0 1 160 88Z"
PLIEGUE = "M304 88V140A20 20 0 0 0 324 160H376Z"
RENGLONES = [(178, 150, 270), (178, 196, 334), (178, 238, 334), (178, 280, 250)]  # x1, y, x2
GROSOR_RENGLON = 12
SELLO = (318, 352)
RADIO_BORDE, RADIO_SELLO, RADIO_PERLAS, PERLAS = 87, 77, 60, 24
# La F con serifa, en una caja de 68 × 100. Solo comandos absolutos M H V C Z.
F = ("M0 0H68V30H63C61 20 56 13 44 13H32V44H44C49 44 50 40 51 35H56V65H51C50 60 49 56 44 56"
     "H32V87C32 90 34 90 38 90H46V100H0V90H8C12 90 14 89 14 86V14C14 11 12 10 8 10H0Z")
ESCALA_F = .95
ORIGEN_F = (SELLO[0] - 31 * ESCALA_F, SELLO[1] - 50 * ESCALA_F)


def puntos_de(trazo, pasos=16):
    """Convierte el trazo de la F en una lista de puntos (aplana las curvas)."""
    import re

    fichas = re.findall(r"[MHVCZ]|-?\d+(?:\.\d+)?", trazo)
    puntos, i, x, y = [], 0, 0.0, 0.0
    while i < len(fichas):
        orden = fichas[i]
        i += 1
        if orden == "M":
            x, y = float(fichas[i]), float(fichas[i + 1])
            i += 2
        elif orden == "H":
            x = float(fichas[i])
            i += 1
        elif orden == "V":
            y = float(fichas[i])
            i += 1
        elif orden == "C":
            c = [float(v) for v in fichas[i:i + 6]]
            i += 6
            x0, y0 = x, y
            for paso in range(1, pasos + 1):
                t = paso / pasos
                u = 1 - t
                px = u**3 * x0 + 3 * u * u * t * c[0] + 3 * u * t * t * c[2] + t**3 * c[4]
                py = u**3 * y0 + 3 * u * u * t * c[1] + 3 * u * t * t * c[3] + t**3 * c[5]
                puntos.append((px, py))
            x, y = c[4], c[5]
            continue
        elif orden == "Z":
            continue
        puntos.append((x, y))
    return puntos


def perlas():
    for n in range(PERLAS):
        angulo = 2 * math.pi * n / PERLAS
        yield (SELLO[0] + RADIO_PERLAS * math.cos(angulo), SELLO[1] + RADIO_PERLAS * math.sin(angulo))


# --- SVG -----------------------------------------------------------------------------

def svg():
    renglones = "".join(
        f'<line x1="{a}" y1="{y}" x2="{b}" y2="{y}"/>' for a, y, b in RENGLONES
    )
    puntos = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2"/>' for x, y in perlas())
    ox, oy = ORIGEN_F
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="Foja">
  <defs>
    <linearGradient id="fondo" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{CLARO}"/>
      <stop offset="1" stop-color="{OSCURO}"/>
    </linearGradient>
  </defs>
  <rect width="512" height="512" rx="112" fill="url(#fondo)"/>
  <path d="{HOJA}" fill="{BLANCO}"/>
  <path d="{PLIEGUE}" fill="{DOBLEZ}"/>
  <g stroke="{RENGLON}" stroke-width="{GROSOR_RENGLON}" stroke-linecap="round">{renglones}</g>
  <circle cx="{SELLO[0]}" cy="{SELLO[1]}" r="{RADIO_BORDE}" fill="{BLANCO}"/>
  <circle cx="{SELLO[0]}" cy="{SELLO[1]}" r="{RADIO_SELLO}" fill="{BORDO}"/>
  <g fill="{PERLA}">{puntos}</g>
  <path d="{F}" fill="{BLANCO}" transform="translate({ox:.1f} {oy:.1f}) scale({ESCALA_F})"/>
</svg>
'''


# --- PNG -----------------------------------------------------------------------------

def color(hexa):
    return tuple(int(hexa[i:i + 2], 16) for i in (1, 3, 5))


def fondo(lado, redondeo):
    """Cuadrado con degradé diagonal; `redondeo` en unidades de 512 (0 = sin redondear)."""
    vertical = Image.linear_gradient("L").resize((lado, lado))
    degrade = Image.blend(vertical, vertical.rotate(90), .5)  # de arriba a la izquierda hacia abajo a la derecha
    imagen = Image.composite(Image.new("RGB", (lado, lado), color(OSCURO)),
                             Image.new("RGB", (lado, lado), color(CLARO)), degrade).convert("RGBA")
    if redondeo:
        mascara = Image.new("L", (lado, lado), 0)
        ImageDraw.Draw(mascara).rounded_rectangle(
            (0, 0, lado - 1, lado - 1), radius=redondeo * lado / 512, fill=255)
        imagen.putalpha(mascara)
    return imagen


def foja(imagen, escala):
    """La hoja, los renglones y el sello, centrados; `escala` 1 = como en el SVG."""
    lado = imagen.width
    k = lado / 512 * escala

    def p(x, y):
        return (lado / 2 + (x - 256) * k, lado / 2 + (y - 256) * k)

    def circulo(dibujo, centro, radio, relleno):
        x, y = p(*centro)
        dibujo.ellipse((x - radio * k, y - radio * k, x + radio * k, y + radio * k), fill=relleno)

    # Hoja: rectángulo redondeado al que se le corta la esquina de arriba a la derecha.
    hoja = Image.new("RGBA", imagen.size, (0, 0, 0, 0))
    capa = ImageDraw.Draw(hoja)
    capa.rounded_rectangle((*p(136, 88), *p(376, 424)), radius=24 * k, fill=BLANCO)
    capa.polygon([p(304, 80), p(384, 80), p(384, 160), p(376, 160), p(304, 88)], fill=(0, 0, 0, 0))
    imagen.alpha_composite(hoja)
    dibujo = ImageDraw.Draw(imagen)
    dibujo.polygon([p(304, 88), p(304, 140), p(324, 160), p(376, 160)], fill=DOBLEZ)
    for x1, y, x2 in RENGLONES:
        medio = GROSOR_RENGLON / 2
        dibujo.rounded_rectangle((*p(x1 - medio, y - medio), *p(x2 + medio, y + medio)),
                                 radius=medio * k, fill=RENGLON)
    circulo(dibujo, SELLO, RADIO_BORDE, BLANCO)
    circulo(dibujo, SELLO, RADIO_SELLO, BORDO)
    for centro in perlas():
        circulo(dibujo, centro, 3.2, PERLA)
    ox, oy = ORIGEN_F
    dibujo.polygon([p(ox + x * ESCALA_F, oy + y * ESCALA_F) for x, y in puntos_de(F)], fill=BLANCO)
    return imagen


def sello(imagen):
    """Para tamaños chicos (pestaña del navegador): solo el sello con la F, bien grande."""
    lado = imagen.width
    k = lado / 512
    dibujo = ImageDraw.Draw(imagen)
    for radio, relleno in ((214, BLANCO), (182, BORDO)):
        dibujo.ellipse((256 * k - radio * k, 256 * k - radio * k,
                        256 * k + radio * k, 256 * k + radio * k), fill=relleno)
    escala = 2.5
    ox, oy = 256 - 31 * escala, 256 - 50 * escala
    dibujo.polygon([((ox + x * escala) * k, (oy + y * escala) * k) for x, y in puntos_de(F)],
                   fill=BLANCO)
    return imagen


def chico(lado):
    grande = sello(fondo(lado * AUMENTO, 112))
    return grande.resize((lado, lado), Image.LANCZOS)


def icono(lado, *, redondeo, escala):
    grande = foja(fondo(lado * AUMENTO, redondeo), escala)
    return grande.resize((lado, lado), Image.LANCZOS)


def main():
    LOGO.write_text(svg(), encoding="utf-8")
    DESTINO.mkdir(parents=True, exist_ok=True)
    for lado in (192, 512):
        # "any": con las esquinas redondeadas propias.
        icono(lado, redondeo=112, escala=1).save(DESTINO / f"foja-{lado}.png")
        # "maskable": el celular recorta la forma; el dibujo queda dentro de la zona segura.
        icono(lado, redondeo=0, escala=.72).save(DESTINO / f"foja-maskable-{lado}.png")
    # iPhone redondea solo y no admite transparencias.
    icono(180, redondeo=0, escala=.86).convert("RGB").save(DESTINO / "apple-touch-icon.png")
    # En la pestaña del navegador la hoja no se distingue: va solo el sello.
    chico(32).save(DESTINO / "favicon-32.png")
    chico(256).save(DESTINO / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    print(f"Logo en {LOGO} e íconos en {DESTINO}")


if __name__ == "__main__":
    main()
