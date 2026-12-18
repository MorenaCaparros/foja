# Instalar el sistema en el estudio

Se instala en **una sola computadora**, la que guarda los datos. Las demás no instalan nada: entran con el navegador.

**Todavía no cargar datos reales** sin haber probado antes que un backup se recupera (ver más abajo).

## Qué hace falta

- Windows 10 u 11 de 64 bits. No hace falta instalar nada más ni tener internet.
- La computadora principal prendida, y sin suspenderse, mientras las demás trabajan.
- Un disco externo o una carpeta sincronizada con la nube para la segunda copia.

## Instalar

1. Ejecutar `Instalar-EstudioJuridico-AAAA.MM.DD.exe`. Como no está firmado, Windows puede avisar «Windows protegió su PC»: **Más información → Ejecutar de todas formas**. Hacerlo solo con el archivo recibido de quien arma el sistema.
2. Opciones:
   - **Encender solo al entrar a Windows:** dejarla marcada en la computadora principal.
   - **Permitir que entren las otras computadoras:** marcarla si van a usarlo varias. Pide permiso de administrador para abrir el firewall. La red de Windows tiene que figurar como **Privada**.
3. Al abrirse por primera vez, **crear el primer usuario** (es quien administra).
4. En **Administrar → Esta PC**: **anotar la clave de los backups fuera de la computadora**, elegir la carpeta de la segunda copia y tocar **Hacer un backup ahora**.
5. En **Configuración → Usuarios**, crear uno por persona y elegirle el rol.

En las otras computadoras, abrir la dirección que muestra **Esta PC** (por ejemplo `http://NOMBRE-DE-LA-PC:8350/`) y guardarla en favoritos.

**Seguridad:** activar la conexión cifrada (abajo) antes de cargar datos reales. Aun así, usarlo solo en la red propia, con clave de Wi-Fi y sin visitas en esa red. No abrirlo a internet ni redirigir el puerto en el router.

## Conexión cifrada (HTTPS)
Recién instalado, lo que viaja entre las computadoras va **sin cifrar**. Para cifrarlo:

1. En la PC principal: **Esta PC → Activar HTTPS**. Apagar el sistema y volver a abrirlo.
2. En **Esta PC**, bajar el certificado y copiarlo a cada una de las otras computadoras (pendrive).
3. En cada una: abrir el archivo → **Instalar certificado** → **Usuario actual** → **Colocar todos los certificados en el siguiente almacén** → **Entidades de certificación raíz de confianza**. Windows pide confirmar y muestra una huella: tiene que ser la misma que figura en **Esta PC**.
4. Entrar con `https://NOMBRE-DE-LA-PC:8350/` y actualizar los favoritos. La dirección vieja con `http://` deja de funcionar.

- Chrome y Edge usan los certificados de Windows. Firefox puede necesitar importarlo en sus propias opciones. En teléfonos no está probado.
- En la PC principal se sigue entrando como siempre (usa una dirección local que no sale a la red).
- El certificado se arma en esa PC y vale 5 años, solo para su nombre y direcciones de red local. La clave con la que se firma se descarta: nadie puede crear después otro certificado en su nombre. Por eso, si cambia el nombre de la PC o vence, hay que crear otro (**Crear otro certificado**), instalarlo de nuevo en todas y quitar el anterior.
- No está en los backups: en una PC nueva se crea otro.
- Para volver atrás: **Desactivar**, o `estudio.cmd https desactivar`.

## Dónde queda cada cosa

| Qué | Dónde (pegar en el Explorador) |
|---|---|
| Programa | `%LOCALAPPDATA%\Programs\EstudioJuridico` |
| **Datos**: base, adjuntos y backups | `%LOCALAPPDATA%\EstudioJuridico` |
| Qué pasó si algo falla | `%LOCALAPPDATA%\EstudioJuridico\registro` |
| Ajustes y claves | `%LOCALAPPDATA%\EstudioJuridico\ajustes.env` |

Los datos son de **la cuenta de Windows que instaló**: usar siempre esa. El sistema se enciende cuando se entra con ella (no alcanza con prender la computadora y dejarla en la pantalla de inicio de sesión).

## Backups

Se hace uno por día con el sistema encendido y se conservan los últimos 30. Si falla o pasa más de dos días sin hacerse, quien administra lo ve avisado en el inicio. Más detalle en [backups.md](backups.md).

## Actualizar

Ejecutar el instalador nuevo. Apaga el sistema, reemplaza el programa y, si cambia la base, guarda antes un backup `previo-actualizar-...zip`. Los datos no se tocan.

## Recuperar un backup

En la computadora principal, abrir PowerShell:

```powershell
cd "$env:LOCALAPPDATA\Programs\EstudioJuridico"
.\estudio.cmd detener
.\estudio.cmd restaurar "RUTA\backup-....zip" --confirmar
```

Después abrir el sistema con el acceso de siempre.

**En una computadora nueva:** instalar, abrir `ajustes.env`, reemplazar el valor de `LEX_BACKUP_CLAVE` por la clave anotada y recién entonces restaurar.

**Probarlo antes de depender de él:** hacer un backup, restaurarlo y revisar que estén las causas y los adjuntos.

## Quitar

Desde **Configuración de Windows → Aplicaciones**. Borra el programa y deja los datos.

## Versión portátil

El `.zip` es para probar sin instalar: descomprimir y abrir `Abrir el sistema.cmd`. No crea accesos, no se enciende solo ni abre el firewall. Usa la misma carpeta de datos.

## Armar el instalador (para quien programa)

Con `.venv` al día, Inno Setup 6 instalado y el Python portátil en `dist\descargas` (el script dice de dónde bajarlo):

```powershell
.\.venv\Scripts\python.exe scripts\armar_instalador.py
```

Inno Setup permite uso comercial; su autor pide, como pago voluntario, comprar una licencia a quien lo use con fines comerciales.

## Llevarse los datos
En **Esta PC → Exportar todo** (solo el superusuario, en la PC principal) se baja un ZIP con planillas CSV, los escritos y modelos en Word y los archivos de cada causa. También por orden: `estudio.cmd exportar D:\Carpeta`.

No es un backup (no sirve para restaurar), **no está cifrado** y no incluye las versiones anteriores de los escritos ni las claves. Cada exportación hecha desde la pantalla queda anotada en **Cambios**.

## Quién cambió qué
El superusuario tiene **Administrar → Cambios**: muestra quién cargó, modificó o borró cada cosa, y se puede filtrar por persona o ver solo lo de una causa (botón **Quién cambió qué** en la ficha). Lo borrado queda copiado ahí (los archivos adjuntos no: esos se recuperan de un backup).

Límites: se anota lo hecho desde las pantallas y el panel, desde que se instala esta función. No protege contra alguien que pueda abrir los archivos de la base en la PC.

## Claves equivocadas
Después de 5 errores con un usuario desde una PC (o 20 probando distintos usuarios), esa PC tiene que esperar 15 minutos. Para no esperar, en la PC principal, desde la carpeta del programa:

    estudio.cmd desbloquear

Cada vez que se frena un ingreso queda anotado en **Cambios**.

## Verificación en dos pasos
Cada persona la activa tocando su nombre (arriba a la derecha). Hace falta una aplicación de códigos en el teléfono; no necesita internet, pero la hora de la PC principal y la del teléfono tienen que estar bien. Al activarla se muestran 8 códigos de recuperación, una sola vez.

Si alguien pierde el teléfono y los códigos: quien administra entra a **Configuración → Usuarios**, marca a la persona y elige **Quitar la verificación en dos pasos**. Si nadie puede entrar, en la PC principal:

    estudio.cmd quitar_segundo_paso NOMBRE

La pantalla muestra un código QR para escanear. Sin HTTPS, protege contra una clave adivinada o compartida, no contra alguien que escuche la red.

