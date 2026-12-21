# Foja

**Sistema de gestión para estudios jurídicos de la Provincia de Buenos Aires.**
*Case management system for law firms in Buenos Aires Province, Argentina.* · [English below](#english)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL%20%7C%20SQLite-336791?logo=postgresql&logoColor=white)
![Tests](https://img.shields.io/badge/tests-Django%20TestCase-success)

> Versión pública para portfolio. El sistema está en prueba con un estudio real: este repositorio no tiene datos, documentos ni notas del estudio. Todo lo que aparece en la demo es inventado.

**[Probar la demo](https://estudio-demo-digx.onrender.com)** · usuario `visita` · clave `visita-foja-2026`. Si estaba dormida, tarda alrededor de un minuto en abrir. Es compartida: no cargar datos reales.

---

## Por qué existe

Los estudios chicos suelen usar Lex Doctor: funciona, pero es caro y se ve viejo. Foja nació de relevar cómo trabaja un estudio de verdad (qué pantallas usa, qué le falta, qué hace a mano) y armar algo propio, cómodo y que no dependa de internet.

## Cómo se usa

Se instala como un **`.exe`** en la computadora del estudio que guarda los datos. Las demás no instalan nada: entran por el navegador, dentro de la oficina. No necesita internet. También puede correr en un servidor con PostgreSQL.

## Qué hace

**Causas y personas.** Ficha del expediente con toda su historia, partes, movimientos y documentos. Búsqueda mientras se escribe (`Ctrl + K`) en causas, personas, escritos, adjuntos y agenda, que lee dentro de PDF, `.docx`, `.odt`, `.txt` y `.csv`, sin importar los acentos.

**Escritos.** Editor con guardado automático e **historial de versiones** (se aparta una copia cuando cambia la persona, cada tanto y antes de borrar mucho texto). Descarga en Word A4 e importación desde `.docx` conservando el formato. Modelos con datos de la causa (`{{caratula}}`, `{{cliente}}`).

**Agenda y plazos.** Calendario sincronizado con **Google Calendar**, avisos de vencimientos y causas dormidas, y una **calculadora de plazos procesales** que tiene en cuenta el tipo de notificación, ferias, feriados, asuetos del departamento judicial y distancia.

**Cálculos.** Liquidación laboral con cada fórmula a la vista, antes y después de la ley 27.802. Control de caducidad de instancia. Honorarios en JUS.

**Seguridad.** Roles con permisos distintos (abogado/a, procurador/a, administrativo/a), verificación en dos pasos opcional, bloqueo tras 5 claves equivocadas, **registro de cambios** con el antes y el después, HTTPS dentro de la oficina con certificado propio, backups verificados y exportación completa en ZIP para no depender del sistema. Ver [docs/seguridad.md](docs/seguridad.md).

**Más.** Avisos al celular (Web Push), herramientas PDF (unir y separar páginas), listados para imprimir o abrir en Excel, pegado de actuaciones copiadas de la MEV.

> La calculadora de plazos, la liquidación y la caducidad son **MVP sin validar**: las tiene que revisar una abogada o abogado antes de usarlas con casos reales.

## Stack

| Capa | Tecnología |
|---|---|
| Backend | Python 3.12, Django 5.2 |
| Base de datos | SQLite en modo WAL (instalación local) o PostgreSQL (servidor) |
| Servidor local | Waitress + WhiteNoise, HTTPS con Cheroot y certificado propio |
| Instalador | Inno Setup (`.exe` para Windows) |
| Integraciones | Google Calendar, Google Drive, ingreso con Google, Web Push |
| Documentos | pypdf, lectura y escritura de `.docx`, sanitizado con nh3 |
| Seguridad | 2FA (TOTP con QR), cifrado de backups, registro de auditoría |
| Calidad | 41 archivos de tests de Django, GitHub Actions, Dependabot |

## Probarlo en tu compu

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:LEX_DEBUG = "1"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py datos_demo --local   # datos inventados
.\.venv\Scripts\python.exe manage.py runserver
```

Abrir http://127.0.0.1:8000/. Se crean los usuarios `abogada`, `procurador` y `administrativo`; la clave queda en `acceso-local.txt`. Tests: `manage.py test`.

Para publicar tu propia demo gratuita: [docs/demo.md](docs/demo.md).

## Documentación

- [Detalle técnico completo](docs/detalle.md): variables de entorno, permisos por rol, atajos y comandos
- [Instalación en el estudio](docs/instalacion.md) · [Backups](docs/backups.md) · [Servidor](docs/servidor.md)
- [Seguridad](docs/seguridad.md) · [Google](docs/google.md) · [Diseño](docs/diseno.md)
- [Plazos](docs/plazos.md) · [Liquidación](docs/liquidacion.md) · [Caducidad](docs/caducidad.md)

---

<a id="english"></a>

## English

**Foja** is a case management system for small law firms in Buenos Aires Province, Argentina, built as a modern alternative to the legacy software most of them pay for. It is currently being piloted by a real law firm; this public version contains no client data, documents or internal notes.

**[Try the live demo](https://estudio-demo-digx.onrender.com)** · user `visita` · password `visita-foja-2026`. Made-up data, interface in Spanish. It may take about a minute to wake up. It is shared, so please don't enter real data.

**How it runs.** A single Windows **`.exe`** installs it on the office computer that stores the data; everyone else connects from the browser on the local network, with no internet required. It can also run on a server with PostgreSQL.

**Highlights**

- Case files with full history, parties, filings and attachments, plus instant search (`Ctrl + K`) across cases, people, documents and calendar, including the text inside PDF and Word files.
- Document editor with autosave and **version history**, Word export and import that keeps formatting, and templates filled with case data.
- Calendar synced with **Google Calendar**, deadline alerts, and a **procedural deadline calculator** that accounts for court recesses, holidays and distance.
- Labor settlement calculator with every formula shown, case expiry tracking and fees.
- Role-based permissions, optional two-factor auth, lockout after failed logins, a full **audit log** with before/after values, in-office HTTPS, verified backups and a complete ZIP export so the firm never gets locked in.

**Stack.** Python 3.12, Django 5.2, SQLite (WAL) or PostgreSQL, Waitress, WhiteNoise, Inno Setup, Google Calendar/Drive APIs, Web Push, pypdf, TOTP 2FA, 41 Django test modules, GitHub Actions and Dependabot.

**Run it locally** with the commands above (`datos_demo --local` loads made-up sample data). Documentation is in Spanish, in [`docs/`](docs/).

---

Hecho por **Morena Caparrós** · [Portfolio](https://morenacaparros.github.io) · [LinkedIn](https://www.linkedin.com/in/morenacaparros/) · [GitHub](https://github.com/MorenaCaparros)
