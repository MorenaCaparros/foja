# Backups y restauración

Un backup es un ZIP con la base de datos y los adjuntos. Se verifica al crearlo.

## Configuración (variables de entorno de Windows)

| Variable | Uso |
|---|---|
| `LEX_BACKUP_CLAVE` | Cifra el ZIP (AES). Obligatoria para copiar afuera |
| `LEX_BACKUP_COPIA` | Segunda carpeta, ya existente: disco externo o carpeta sincronizada con la nube |
| `LEX_BACKUP_DIR` | Carpeta local. Por defecto, `backups` |
| `LEX_PG_BIN` | Solo PostgreSQL, por ejemplo `C:\Program Files\PostgreSQL\17\bin` |

**Guardar la clave también fuera de esa PC** (gestor de contraseñas o papel en lugar seguro). Sin la clave, los backups cifrados no se pueden recuperar. Si se cambia, los anteriores siguen usando la vieja.

## Uso

```powershell
.\.venv\Scripts\python.exe manage.py backup                      # conserva los últimos 30
.\.venv\Scripts\python.exe manage.py verificar_backup RUTA.zip
powershell -ExecutionPolicy Bypass -File scripts\programar-backup.ps1 -Hora 13:00
```

El resultado de cada corrida queda en `backups\registro.log`. Todavía no hay aviso automático si falla: revisarlo cada semana.

## Restaurar

1. **Detener el servidor.**
2. `.\.venv\Scripts\python.exe manage.py restaurar RUTA.zip --confirmar`
3. Iniciar el servidor y revisar algunas causas y un adjunto.

Antes de reemplazar nada se crea un backup `previo-...zip`, y los adjuntos anteriores quedan en una carpeta `media.anterior-...`. Borrarlos a mano cuando esté todo revisado. Si la base actual está rota y ese resguardo falla, agregar `--sin-resguardo`.

En una PC nueva: instalar, definir las mismas variables y restaurar.

**PostgreSQL:** restaurar sobre una base nueva y vacía. Los tests, incluidos backup y restauración, pasaron sobre PostgreSQL 17 en una instancia temporal; falta ensayarlo en el servidor definitivo.

## Prueba periódica

Una vez por mes, restaurar el último backup en otra carpeta o PC y comprobar que los datos están.
