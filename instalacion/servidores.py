"""Los servidores web de la instalación, con y sin conexión cifrada."""

import threading

MAXIMO_PEDIDO = 1024 * 1024 * 1024


def cifrado(aplicacion, direccion, puerto, certificado, clave):
    """Un servidor HTTPS ya preparado. Falta llamar a `serve()`."""
    from cheroot.ssl.builtin import BuiltinSSLAdapter
    from cheroot.wsgi import Server

    servidor = Server((direccion, puerto), aplicacion, numthreads=8, server_name="estudio")
    servidor.ssl_adapter = BuiltinSSLAdapter(str(certificado), str(clave))
    servidor.max_request_body_size = MAXIMO_PEDIDO
    servidor.prepare()
    return servidor


def sin_cifrar(aplicacion, direccion, puerto, hilos=8):
    from waitress import serve

    serve(aplicacion, host=direccion, port=puerto, threads=hilos, ident=None)


def en_otro_hilo(funcion, *argumentos):
    hilo = threading.Thread(target=funcion, args=argumentos, daemon=True)
    hilo.start()
    return hilo
