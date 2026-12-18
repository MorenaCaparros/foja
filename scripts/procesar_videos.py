"""Transcribe videos y saca capturas en esta PC. No sube los videos ni los resultados.

Lo único que usa internet es la descarga del modelo de transcripción la primera vez.
"""

import argparse
import os
import sys
from pathlib import Path

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

import av
from faster_whisper import WhisperModel
from PIL import Image, ImageChops, ImageStat

RAIZ = Path(__file__).resolve().parent.parent
EXTENSIONES = {
    ".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".3gp",
    # Audios (WhatsApp usa .ogg u .opus): se transcriben, sin capturas.
    ".ogg", ".opus", ".m4a", ".mp3", ".wav", ".aac", ".amr",
}


def marca(segundos):
    minutos, segundos = divmod(int(segundos), 60)
    horas, minutos = divmod(minutos, 60)
    return f"{horas:02}-{minutos:02}-{segundos:02}"


def cambio(anterior, actual):
    """Diferencia media (0 a 255) entre dos miniaturas en gris."""
    return ImageStat.Stat(ImageChops.difference(anterior, actual)).mean[0]


def capturar(video, carpeta, cada, umbral):
    """Guarda una imagen cada `cada` segundos, salteando las casi iguales a la anterior."""
    carpeta.mkdir(parents=True, exist_ok=True)
    for vieja in carpeta.glob("*.jpg"):
        vieja.unlink()
    guardadas, proxima, anterior = 0, 0.0, None
    with av.open(str(video)) as contenedor:
        if not contenedor.streams.video:
            return 0
        for cuadro in contenedor.decode(video=0):
            if cuadro.time is None or cuadro.time < proxima:
                continue
            proxima = cuadro.time + cada
            imagen = cuadro.to_image()
            giro = getattr(cuadro, "rotation", 0)  # videos de celular
            if giro:
                imagen = imagen.rotate(giro, expand=True)
            miniatura = imagen.convert("L").resize((160, 90), Image.Resampling.BILINEAR)
            if anterior is not None and cambio(anterior, miniatura) < umbral:
                continue
            anterior = miniatura
            imagen.save(carpeta / f"{marca(cuadro.time)}.jpg", quality=85)
            guardadas += 1
    return guardadas


def transcribir(modelo, video, destino):
    with av.open(str(video)) as contenedor:
        if not contenedor.streams.audio:
            destino.write_text("(El video no tiene audio.)\n", encoding="utf-8")
            return
    segmentos, info = modelo.transcribe(str(video), language="es", vad_filter=True)
    total = marca(info.duration).replace("-", ":")
    print(f"  audio: {total}. El avance se actualiza por tramos; puede tardar varios minutos.")
    with open(destino, "w", encoding="utf-8") as salida:
        for segmento in segmentos:
            momento = marca(segmento.start).replace("-", ":")
            salida.write(f"[{momento}] {segmento.text.strip()}\n")
            salida.flush()
            avance = min(100, int(100 * segmento.end / info.duration))
            print(f"\r  transcribiendo: {avance:3}%", end="", flush=True)
    print("\r  transcripción terminada")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--carpeta", type=Path, default=RAIZ / "videos")
    parser.add_argument("--modelo", default="small", help="tiny, base, small o medium")
    parser.add_argument("--cada", type=float, default=5, help="segundos entre capturas")
    parser.add_argument("--umbral", type=float, default=2, help="0 guarda todas las capturas")
    parser.add_argument("--rehacer", action="store_true", help="repetir los ya procesados")
    args = parser.parse_args()
    if args.cada <= 0:
        parser.error("--cada tiene que ser mayor que cero")

    videos = []
    if args.carpeta.is_dir():
        videos = sorted(p for p in args.carpeta.iterdir() if p.suffix.lower() in EXTENSIONES)
    if not videos:
        sys.exit(f"No hay videos en {args.carpeta}")

    print(f"Cargando el modelo '{args.modelo}' (la primera vez se descarga)...")
    modelo = WhisperModel(
        args.modelo, device="cpu", compute_type="int8",
        download_root=str(RAIZ / ".venv-videos" / "modelos"),
    )
    fallidos = []
    for video in videos:
        # Con la extensión, para que "a.mp4" y "a.mov" no se pisen.
        salida = args.carpeta / "resultados" / video.name.replace(".", "_")
        salida.mkdir(parents=True, exist_ok=True)
        print(f"\n{video.name}")
        terminado = salida / "completo.ok"
        if terminado.exists() and not args.rehacer:
            print("  ya estaba procesado (para repetirlo: --rehacer)")
            continue
        terminado.unlink(missing_ok=True)
        try:
            print(f"  capturas: {capturar(video, salida / 'capturas', args.cada, args.umbral)}")
            transcribir(modelo, video, salida / "transcripcion.txt")
            terminado.touch()
        except Exception as error:  # un video dañado no frena a los demás
            print(f"\n  ERROR: {error}")
            fallidos.append(video.name)

    print(f"\nResultados en {args.carpeta / 'resultados'}")
    if fallidos:
        sys.exit(f"Fallaron: {', '.join(fallidos)}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nCortado. Al volver a correrlo, saltea los videos ya terminados.")
