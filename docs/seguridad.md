# Seguridad de Foja

Qué normas se siguen, cómo se cumplen y qué hacer si algo sale mal.
Foja guarda datos de clientes de estudios jurídicos, con secreto profesional. Algunos son
datos sensibles (salud, causas penales, familia). Por eso se apunta al nivel 2 de OWASP ASVS,
el que se pide para aplicaciones con datos personales delicados.

Revisado el 02/12/2026.

## Normas que aplican

| Norma | Qué es | Obligatoria |
|---|---|---|
| **Ley 25.326** de Protección de Datos Personales, arts. 9 y 10 | Seguridad y confidencialidad de los datos | Sí |
| **Resolución AAIP 47/2018**, Anexo I | Medidas de seguridad *recomendadas* para datos en sistemas informáticos; Anexo II, aviso de incidentes | No, pero la AAIP la usa para sancionar |
| **Secreto profesional** del abogado | Lo que el cliente confía no sale del estudio | Sí |
| **OWASP Top 10:2025** | Las diez fallas web más comunes | Referencia |
| **OWASP ASVS 5.0**, nivel 2 | Lista de controles verificables | Referencia |
| **Lista de Django para internet** (`check --deploy`) | Configuración segura del framework | Referencia |
| **Google API Services User Data Policy** | Uso limitado de los datos de Google | Sí, para usar Calendar y Drive |
| **IRAM-ISO/IEC 27001** (ISO/IEC 27001:2022) | Sistema de gestión de seguridad de la información: riesgos, políticas, responsables, mejora | No; se certifica con auditoría externa |
| **ISO/IEC 27002:2022** | Catálogo de 93 controles para cumplir la 27001 | Referencia |
| **ISO/IEC 27701** | Suma la protección de datos personales a la 27001 | Referencia |
| **ISO/IEC 27018** | Datos personales en servicios en la nube (el caso de Foja) | Referencia |

Hay proyectos para reemplazar la Ley 25.326 (por ejemplo, 1751-D-2026, con multas de hasta el
3 % de la facturación). **No están aprobados.** Revisar su avance antes de abrir a estudios
desconocidos.

**Sobre las ISO:** por ahora no se certifica. Se sigue su estructura para que, si un estudio
grande o la AAIP piden pruebas, esté casi todo armado. Las tres secciones que siguen (datos,
proveedores y riesgos) son lo que la 27001 pide por escrito.

## Qué datos hay y dónde están

| Datos | Dónde | Quién accede |
|---|---|---|
| Causas, movimientos, agenda, consultas, honorarios | Base de Supabase (Ohio, EE. UU.) | Las personas del estudio, según su rol |
| Escritos y sus versiones | Base de Supabase | Las personas del estudio |
| Clientes y contrarios: nombre, DNI, domicilio, contacto. Puede haber datos sensibles (salud, familia, penal) | Base de Supabase | Las personas del estudio |
| Adjuntos (DNI, poderes, PDF de las causas) | Google Drive **de cada estudio** | El estudio y quien tenga acceso a ese Drive |
| Cuentas: correo, clave (solo su hash), dos pasos | Base de Supabase | Nadie la ve; soporte, por el panel |
| Autorizaciones de Google | Base de Supabase, cifradas | Solo el servidor |
| Registro de cambios y frenos de ingreso | Base de Supabase | Admins de cada estudio y soporte |
| Registros del servidor (ingresos, errores) | Render | Soporte |
| En la PC del estudio (instalador): todo lo anterior | Disco de esa PC y sus backups cifrados | Quien use esa PC |

## Proveedores

Los datos pasan por estas empresas. Antes de abrir a estudios desconocidos, **pedir y guardar
sus certificados de seguridad** (ISO 27001 o SOC 2) y sus condiciones sobre datos personales. No
están verificados todavía.

| Proveedor | Para qué | Datos que toca | Certificados |
|---|---|---|---|
| Render | Servidor de la web (Ohio) | Todo, mientras se usa | A verificar |
| Supabase | Base de datos (Ohio) | Todo lo guardado | A verificar |
| Google | Ingreso, Calendar y Drive de cada estudio | Agenda, adjuntos y correo de quien conecta | A verificar |
| GitHub | Código y tareas programadas | Ningún dato de clientes; claves de las tareas | A verificar |
| Correo de Foja | Invitaciones, confirmaciones y avisos | Correos y nombres de las personas | A verificar |

## Riesgos

Probabilidad e impacto: bajo, medio o alto. Revisar esta tabla una vez por año y después de
cada incidente.

| Riesgo | Prob. | Impacto | Qué se hace | Falta |
|---|---|---|---|---|
| Un estudio ve datos de otro | Baja | Alto | Aislamiento por estudio y su test sobre todas las direcciones | — |
| Alguien adivina o roba una clave | Media | Alto | Claves de 12, freno de intentos, dos pasos (obligatorio para admins) | Que todos usen dos pasos |
| Un admin saca a otros para quedarse con el estudio | Baja | Alto | Confirma otro admin previo o soporte; aviso a todos | — |
| Se pierde la base de la web | Baja | Alto | Supabase | **Backups propios y una restauración ensayada** |
| Se filtra una clave del servidor (Render, Supabase, Google) | Baja | Alto | Claves solo en Render y en `.env`, fuera de GitHub | Cambiarlas una vez por año |
| Falla conocida en una dependencia | Media | Medio | `pip-audit` semanal y Dependabot | Revisar htmx y Quill a mano |
| Script ajeno en una pantalla (XSS) | Baja | Alto | Escape de plantillas, `nh3` y CSP | — |
| Se borra o se llena el Drive del estudio | Media | Medio | Aviso de cuota y "archivo no disponible" | — |
| Se roba o se rompe la PC del estudio (instalador) | Media | Alto | Backups cifrados con segunda copia | Cifrar el disco (BitLocker) |
| Alguien deja la sesión abierta en una PC compartida | Media | Medio | Vence a las 12 h; el navegador no guarda las pantallas | — |
| Una persona que se fue sigue entrando | Baja | Alto | Baja del estudio corta el acceso y Google | Revisar accesos cada 3 meses |
| Google corta el acceso por no estar verificada la app | Media | Medio | Tope de 100 usuarios conocido | Dominio propio y verificación |

## Rutina

- **Cada 3 meses:** cada admin revisa en «Personas del estudio» quién está y con qué rol.
  Soporte revisa quién es superusuario.
- **Cada año:**
  - repetir esta revisión;
  - actualizar la tabla de riesgos;
  - cambiar las claves de Supabase y Google;
  - ensayar la restauración de un backup.
- **Al sumar un proveedor:** agregarlo a la tabla y pedir sus certificados.

## Cómo se cumple

### Control de acceso (OWASP A01)
- Cada estudio ve solo lo suyo. Una consulta sin estudio activo falla. Lo prueba
  `estudios/tests_aislamiento.py`, sobre todas las direcciones.
- Hay roles por estudio. El panel `/admin/` es solo para soporte.
- **Para sacar a un admin** hace falta que lo confirme otro. Desde el 02/12/2026:
  - quien confirma tiene que ser admin desde **antes** del pedido;
  - cuando alguien pasa a ser admin, se avisa a todos los admins;
  - si el estudio eligió «decide soporte», solo soporte puede volver atrás.
- **Autorización de Google:** queda atada al estudio desde el que se pidió. Si la persona
  cambia de estudio en el medio, no se guarda.
- **Supabase:** todas las tablas tienen seguridad por fila prendida y sin reglas. Así la API
  pública de Supabase no ve nada. Después de cada `migrate` se prende sola en las tablas nuevas
  (`estudios/senales.py`). Revisado el 02/12/2026: 44 de 44 tablas.

### Configuración (A02)
- HTTPS obligatorio y cookies solo por HTTPS.
- HSTS de un año, también para subdominios. La precarga en los navegadores queda para
  cuando haya dominio propio.
- **Cabeceras del navegador** (`comun/seguridad.py`):
  - política de contenido (CSP) que solo deja correr scripts de Foja;
  - prohibido mostrar Foja dentro de otra página;
  - sin cámara, micrófono, ubicación ni pagos;
  - otros sitios no pueden leer los adjuntos.
- Las pantallas de quien ingresó **no quedan guardadas en el navegador**: pensado para PCs
  compartidas y para el botón «atrás» después de salir.
- `manage.py check --deploy` sin avisos.

### Dependencias (A03)
- **GitHub Actions** (`.github/workflows/seguridad.yml`) revisa las dependencias con
  `pip-audit` y la configuración con `check --deploy`. Corre al cambiarlas y todos los lunes.
- **Dependabot** (`.github/dependabot.yml`) propone las actualizaciones.
- `pyzipper` se subió a 0.4 (CVE-2026-44722): la versión anterior dejaba ver una suma de
  control de los archivos dentro de los backups cifrados.
- htmx y Quill vienen copiados en `static/vendor/`: revisarlos a mano cada tanto.

### Cifrado (A04)
- Conexión cifrada con la base (`sslmode=require`) y con el navegador.
- Las autorizaciones de Google se guardan cifradas.
- Backups de la PC del estudio cifrados con AES (ver [backups.md](backups.md)).
- **Ojo:** `LEX_SECRET_KEY` cifra las conexiones de Google. Si se cambia, hay que reconectarlas.

### Inyección (A05)
- Las consultas van por el ORM de Django, sin SQL armado a mano con datos de afuera.
- Las plantillas escapan todo.
- El texto de los escritos se limpia con `nh3` antes de guardarse.

### Ingreso (A07)
- Claves de **12 caracteres como mínimo**, que no sean comunes ni parecidas al usuario.
  Antes eran 8. Las claves actuales siguen sirviendo; el mínimo vale al crear o cambiar una.
- Verificación en dos pasos, obligatoria para admins y soporte.
- **Freno de intentos:**
  - 5 errores con un usuario desde una PC;
  - 20 desde una PC, con cualquier usuario;
  - 30 con una cuenta, desde cualquier lado.
- El tope por cuenta **no frena a los navegadores donde esa persona ya entró bien**. Así nadie
  puede dejarla afuera a propósito. Es la «cookie de equipo» de OWASP: lleva una huella
  firmada, no el usuario.
- La sesión se corta tras 12 horas sin uso. Al cambiar la seguridad de la cuenta, se cierran
  las demás sesiones.
- Las acciones delicadas piden la clave otra vez.

### Registro y alertas (A09)
- **Registro de cambios:** quién cargó, cambió o borró cada cosa, y los frenos de ingreso.
- **Registros de Render:** cada ingreso y cada freno, con el número de cuenta y la dirección.
  No se anotan claves ni usuarios equivocados.

### Para quien encuentre una falla
- `/.well-known/security.txt` (RFC 9116) dice a dónde escribir. Usa `LEX_CONTACTO_SEGURIDAD`
  o, si no está, el correo de los avisos al celular.

## Si hay un incidente

Un incidente es, por ejemplo, alguien que entró sin permiso, datos de un estudio a la vista de
otro, una clave filtrada o un backup perdido.

1. **Cortar.**
   - Cambiar la clave filtrada (Render, Supabase, Google o GitHub).
   - Si fue una cuenta de Foja, desactivarla desde el panel.
   - Si hace falta, suspender el servicio en Render.
2. **Guardar evidencia** antes de tocar más: registros de Render, registro de cambios y hora
   de cada cosa.
3. **Ver el alcance:** qué estudios, qué datos y desde cuándo.
4. **Avisar.**
   - A los admins de cada estudio afectado, lo antes posible.
   - A la **AAIP**, con el formulario del Anexo II de la Res. 47/2018, a
     `incidente.seguridad@aaip.gob.ar`. Hoy es recomendado; los proyectos de ley lo vuelven
     obligatorio.
5. **Arreglar y anotar** en la bitácora interna del proyecto qué pasó y qué se cambió, sin datos de
   clientes.

## Pendiente

- [ ] **Backups de la base de la web fuera de Supabase.** El plan gratuito no da copias que
      se puedan bajar. Hay que decidir a dónde van (cifrados) y cada cuánto.
- [ ] **Dominio propio:** precarga de HSTS y verificación de Google.
- [ ] **Responsable de los datos** en la política de privacidad (nombre y domicilio, Ley
      25.326), e inscripción de la base en el registro de la AAIP si corresponde.
- [ ] **Consultar con un abogado** el secreto profesional y el contrato con cada estudio:
      quién es responsable y quién encargado del tratamiento.
- [ ] Usuarios creados desde el panel: quedan en el estudio de soporte.
- [ ] Optativo: revisar las claves contra filtraciones conocidas (Have I Been Pwned). Solo
      manda los 5 primeros caracteres de un hash de la clave.
- [ ] Pedir los certificados de seguridad de los proveedores (tabla de arriba).
- [ ] Una política de seguridad breve, firmada, y una guía corta para quienes usan Foja: claves,
      dos pasos y PCs compartidas.
- [ ] Repetir esta revisión antes de abrir a estudios desconocidos y una vez por año.
