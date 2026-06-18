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
| `AZURE_DEVOPS_PAT` | Personal Access Token (scopes: Work Items=Read, Test Management=Read) |
| `DRIVE_QA_ROOT_FOLDER_ID` | ID de la carpeta raiz de QA en Drive (la de la URL `drive.google.com/drive/folders/<ID>`) |
| `DRIVE_CREDENTIALS_FILE` | `credentials_drive.json` (OAuth client de Google Cloud) |
| `DRIVE_TOKEN_FILE` | `token_drive.json` (se genera solo al autorizar) |

> El `.env`, `credentials_drive.json` y `token_drive.json` estan en `.gitignore`
> y **nunca** se suben al repositorio.

### 2. Credenciales de Azure DevOps (PAT)

1. Azure DevOps -> avatar -> **Personal Access Tokens** -> **New Token**.
2. Scopes minimos: **Work Items (Read)** y **Test Management (Read)**.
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

---

## Autor

Sistema de automatizacion de certificaciones QA - LinkTic.
