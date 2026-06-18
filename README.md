# Proyecto_Certificaciones_QA

Automatiza de punta a punta la certificacion QA de una Historia de Usuario (HU):
desde Azure DevOps hasta el PDF final subido a Google Drive, con **un solo comando**.

```bash
py certificar.py 322237
```

---

## Que hace (flujo automatico)

Con solo el ID de la HU, el comando ejecuta 8 pasos seguidos:

1. **Consulta Azure DevOps** (API REST): trae la HU y sus Test Cases vinculados
   (relacion `TestedBy-Forward`), campos, criterios de aceptacion y comentarios.
2. **Descarga evidencias** de cada Test Case cerrado: archivos adjuntos
   (Attachments) + imagenes embebidas en el Discussion + texto de los comentarios.
3. **Sube las evidencias a Google Drive** (API), en la carpeta del modulo.
4. **Genera el Excel** de certificacion desde la plantilla oficial (solo TCs cerrados).
5. **Escribe los links de Drive** en el Excel (columna Evidencia).
6. **Exporta a PDF**.
7. **Inyecta los hipervinculos** clickables en el PDF y sube **solo el PDF**.
8. **Registra la certificacion** en un log de trazabilidad.

> El motor es 100% API (Azure DevOps REST + Google Drive API). Ya **no** depende
> del `data.csv` exportado a mano ni del scraping de la interfaz.

> **Videos largos:** si dejaste videos en el buzon (ver seccion *Videos largos
> que no caben en Azure*), entre los pasos 2 y 3 se fusionan al paquete de
> evidencia y, tras subirlos a Drive, se publica su link como comentario en el
> Discussion del Test Case.

---

## Requisitos

- **Python 3.11+**
- **Microsoft Excel** instalado (para exportar a PDF). Si no hay Excel, usa
  **LibreOffice** headless como respaldo automatico.
- Acceso a **Azure DevOps** (Personal Access Token) y a **Google Drive** (OAuth).

### Dependencias

```bash
pip install -r requirements.txt
```

---

## Configuracion inicial (una sola vez)

### 1. Variables de entorno (`.env`)

Copia la plantilla y completa tus datos:

```bash
Copy-Item .env.example .env
```

| Variable | Descripcion |
|----------|-------------|
| `AZURE_DEVOPS_ORG` | Organizacion (ej: `Linktic`) |
| `AZURE_DEVOPS_PROJECT` | Proyecto (ej: `368 - GAL`) |
| `AZURE_DEVOPS_PAT` | Personal Access Token (scopes: Work Items=**Read & Write**, Test Management=Read). El *Write* solo se usa para comentar el link del video largo; si tu PAT es solo lectura, la certificacion termina igual pero ese comentario fallara con aviso. |
| `DRIVE_QA_ROOT_FOLDER_ID` | ID de la carpeta raiz de QA en Drive (la de la URL `drive.google.com/drive/folders/<ID>`) |
| `DRIVE_CREDENTIALS_FILE` | `credentials_drive.json` (OAuth client de Google Cloud) |
| `DRIVE_TOKEN_FILE` | `token_drive.json` (se genera solo al autorizar) |

> El `.env`, `credentials_drive.json` y `token_drive.json` estan en `.gitignore`
> y **nunca** se suben al repositorio.

### 2. Credenciales de Azure DevOps (PAT)

1. Azure DevOps -> avatar -> **Personal Access Tokens** -> **New Token**.
2. Scopes minimos: **Work Items (Read & Write)** y **Test Management (Read)**.
   El permiso de escritura sobre Work Items es necesario para publicar el
   comentario con el link del video largo en el Discussion del Test Case.
3. Pega el token en `AZURE_DEVOPS_PAT` dentro del `.env`.
4. Verifica: `py Modulos/Azure_API/probar_conexion.py 322237`

### 3. Credenciales de Google Drive (OAuth)

1. En [Google Cloud Console](https://console.cloud.google.com): habilita **Google Drive API**.
2. Crea un **OAuth Client ID** tipo **App de escritorio** y descarga el JSON.
3. Guardalo como `credentials_drive.json` en la raiz del proyecto.
4. Autoriza (abre el navegador la primera vez):
   `py Modulos/Drive_API/drive_client.py login`
5. Verifica: `py Modulos/Drive_API/drive_client.py test`

---

## Uso

```bash
py certificar.py 322237          # ejecucion oficial
py certificar.py 322237 --test   # modo prueba (carpetas/archivos con sufijo _TEST)
```

---

## Videos largos que no caben en Azure

Azure DevOps rechaza adjuntar videos que superan el tamano permitido. Para esos
casos hay un **buzon local**: dejas el video ahi y la herramienta lo sube a Drive
con el resto de la evidencia y publica su enlace en el Test Case.

**1. Deja el video en el buzon**, organizado por HU y por ID de Test Case:

```
EntregaCerts\Videos_Largos\HU{id_HU}\{id_TC}\<video>.mp4
```

Ejemplo: `EntregaCerts\Videos_Largos\HU322237\426327\demo_caso.mp4`

> La carpeta `Videos_Largos` se crea sola. Para ver que hay en el buzon de una HU:
> `py Modulos/Azure_API/videos_largos.py 322237`

**2. Corre la certificacion normal** (`py certificar.py 322237`). La herramienta:

- Copia el video al paquete de evidencia del TC y lo **sube a Google Drive**
  (queda dentro del enlace "Ver evidencia" del Excel/PDF).
- Publica un **comentario en el Discussion** del Test Case en Azure con el enlace
  clickable al video en Drive.

**Notas:**
- Si dejas un video para un TC que **no** esta cerrado / no se certifica, se omite
  con un aviso (no enlaza nada incorrecto).
- El comentario en Azure es una **escritura** y requiere PAT con permiso *Work
  Items (Read & Write)*. Si el PAT es de solo lectura, el resto de la
  certificacion termina bien y solo ese paso muestra un aviso.

---

## Estructura del proyecto

El proyecto separa **codigo** (`Proyecto_Certificaciones_QA/`) y **datos** (`EntregaCerts/`, carpeta
hermana creada automaticamente). Las rutas estan centralizadas en `config_paths.py`.

```
Proyecto_Certificaciones_QA/                                  <- codigo
|-- certificar.py                         <- COMANDO UNICO (orquestador)
|-- config_paths.py                       <- rutas centralizadas
|-- requirements.txt
|-- .env                                  <- credenciales (no se sube)
|-- credentials_drive.json / token_drive.json
|
|-- Assets/
|   +-- Formatos/Formato Oficial.xlsx     <- plantilla de certificacion
|
|-- Modulos/                              <- flujo por API (unico activo)
|   |-- Azure_API/
|   |   |-- azure_client.py               <- HU + Test Cases + attachments + comentarios
|   |   |-- evidencias.py                 <- descarga de evidencias (EvidenceManager)
|   |   |-- generar_certificacion.py      <- genera el Excel desde Azure
|   |   |-- videos_largos.py              <- buzon de videos + comentario en Azure
|   |   +-- probar_conexion.py            <- test del PAT
|   |
|   |-- Drive_API/
|   |   |-- drive_client.py               <- OAuth, crear carpetas, subir, links
|   |   +-- subir_evidencias.py           <- subida + links en Excel + inyeccion en PDF
|   |
|   |-- Certificaciones/
|   |   +-- cert_excel.py                 <- logica Excel compartida (openpyxl)
|   |
|   +-- Conversion_PDF/convertir_a_pdf.py <- Excel -> PDF (Excel COM o LibreOffice)
|
+-- _Legacy/                              <- codigo antiguo archivado (CSV/Selenium)
    |   (Analisis, Renombrado, Control_Ejecucion,
    |    Evidencias_Azure, Links_Drive, crear_certificacion*)
    +-- ... se puede borrar; reemplazado por el flujo por API

EntregaCerts/                             <- datos (carpeta hermana, externa)
|-- Certificaciones/{AyN|RyC|Transversal}/Certificacion_QA_{HU}.xlsx + .pdf
|-- Evidencias/Evidencias HU{HU}/{TC_id}/...
|-- Videos_Largos/HU{HU}/{TC_id}/<video>   <- buzon de videos largos (entrada manual)
+-- trazabilidad_certificaciones.jsonl
```

---

## Convenciones

### Certificacion (Excel/PDF)
- Una fila por Test Case **cerrado** (los `Design`/no ejecutados se omiten).
- Columna **Estado** = `Paso`; columna **Observaciones** = `N/A`.
- **Sprint** = el del Test Case (ej. `368 - GAL\Sprint 50`).
- Columna **Evidencia** = enlace clickable ("Ver evidencia") a la carpeta de Drive.

### Evidencias
- Carpeta de cada Test Case = el **ID** del caso (ej. `426327`).
- Archivos de evidencia = el **nombre** del caso de prueba (`CP_HU..._Nombre`).

### Estructura en Google Drive
```
{Modulo}/Documentos de Certificacion/
   |-- Evidencias/Evidencias HU{HU}/{TC_id}/<evidencias>
   +-- Certificaciones/Certificacion_QA_HU{HU}.pdf
```

Mapeo de modulo (`Custom.ModuloBalu`) a carpeta de Drive:
`Recaudo y Cartera`, `Afiliaciones y Novedades`, `Transversales`.

---

## Notas importantes

- **Excel no exporta hipervinculos al PDF** en algunas versiones; por eso el
  sistema los **inyecta** despues con `pdfplumber` + `pypdf` sobre el texto
  "Ver evidencia". Por eso el enlace funciona tanto en el Excel como en el PDF.
- **Sin duplicados al recertificar:** la carpeta local de evidencias de cada Test
  Case se limpia antes de descargar, y la subida a Drive **omite los archivos
  cuyo nombre ya exista** en la carpeta del TC (Drive no reemplaza por nombre,
  crearia copias). Asi recertificar una HU no acumula evidencias repetidas.
- El Drive de QA es una **unidad compartida**; el usuario tiene rol *Contributor*:
  puede **crear/subir/renombrar pero no borrar**. El flujo solo sube, asi que no
  afecta. Para limpiar artefactos hay que marcarlos `BORRAR_` y que un
  administrador los elimine.
- El **codigo antiguo** (captura por Selenium, scraping de Drive, generacion desde
  `data.csv`) fue archivado en `_Legacy/` al migrar al flujo por API. Se conserva
  por referencia y puede borrarse (`Remove-Item -Recurse -Force _Legacy`).

---

## Solucion de problemas

| Problema | Solucion |
|----------|----------|
| `Autenticacion fallida` (Azure) | PAT invalido/expirado o sin scopes. Regenera el PAT. |
| `No existe el archivo de credenciales OAuth` | Falta `credentials_drive.json` en la raiz. |
| Drive pide login de nuevo | Borra `token_drive.json` y vuelve a `drive_client.py login`. |
| El PDF no genera | Verifica que Excel no este abierto, o instala LibreOffice. |
| No hay Test Cases cerrados | La HU no tiene TCs en estado cerrado; no se certifica. |
| `PAT no tiene permiso de ESCRITURA` al comentar video | El PAT es de solo lectura. Regeneralo con scope **Work Items (Read & Write)**. |
| El video del buzon no se subio | Revisa que la ruta sea `Videos_Largos\HU{id}\{id_TC}\` y que el TC este cerrado (`py Modulos/Azure_API/videos_largos.py {id_HU}`). |

---

## Autor

Sistema de automatizacion de certificaciones QA - LinkTic.
