# Proyecto_Certificaciones_QA

**Automatiza de punta a punta la certificación QA de una Historia de Usuario (HU):**
desde Azure DevOps hasta el PDF final subido a Google Drive, con **un solo comando**.

```bash
py certificar.py 371765
```

> En macOS/Linux usa `python3` en vez de `py`.

---

## 1. ¿Qué problema resuelve? (para la presentación)

Certificar una HU a mano implica: entrar a Azure, revisar cada caso de prueba,
descargar sus evidencias una por una, subirlas a Drive ordenadas por módulo,
llenar el Excel del formato oficial, poner los enlaces, exportar a PDF, revisar
que los links funcionen y registrar la entrega. Es **lento, repetitivo y propenso
a errores**.

Esta herramienta lo hace **todo automáticamente con solo el ID de la HU**, en vivo
contra las APIs de **Azure DevOps** y **Google Drive** (sin exportar CSV ni hacer
scraping de la interfaz). Además deja **trazabilidad completa de bugs**: qué casos
fallaron, con qué evidencia, y cómo quedaron tras el arreglo.

**En una frase:** *un comando convierte el estado real de una HU en Azure en un
PDF de certificación con evidencias en Drive, listo para entregar.*

---

## 2. Flujo automático (8 pasos)

Con solo el ID de la HU, el comando ejecuta:

1. **Consulta Azure DevOps** (API REST): trae la HU, sus Test Cases vinculados
   (relación `TestedBy`) y **los bugs relacionados a cada caso**.
2. **Analiza bugs y decide el resultado de cada caso.** Si algún bug relacionado
   sigue **abierto**, la HU no está lista → **no se genera** la certificación y se
   listan los pendientes.
3. **Descarga evidencias** de cada Test Case cerrado (Attachments + imágenes del
   Discussion + comentario en texto plano). Para los casos que fallaron, también
   descarga la **evidencia del bug**.
4. **Sube las evidencias a Google Drive** (API), en la carpeta del módulo.
5. **Genera el Excel** desde la plantilla oficial, en **dos secciones** (ver más
   abajo), con Estado, Observaciones y enlaces de evidencia clickables.
6. **Exporta a PDF** (Excel COM en Windows, o **LibreOffice** headless en Mac/Linux).
7. **Inyecta los hipervínculos** clickables en el PDF y sube **solo el PDF**.
8. **Registra la certificación** en un log de trazabilidad (`.jsonl`).

> **Evidencia pesada / videos largos:** entre los pasos 3 y 4 se fusiona lo que
> haya en el buzón local (ver sección *Evidencia pesada / videos largos*).

---

## 3. Trazabilidad de bugs (lo nuevo — clave para la presentación)

El formato oficial tiene **dos secciones**, y la herramienta las llena así:

### Sección 2 — "Información del resultado de las pruebas"
Aparecen **todos** los casos de prueba cerrados:

| Situación del caso | Estado | Evidencia | Observaciones |
|---|---|---|---|
| Pasó, con evidencia | `Paso` | enlace a la evidencia del caso | `N/A` |
| Pasó/cerrado **sin** evidencia (caso deprecado/obsoleto) | `Paso` | — | el comentario que dejó el QA en el Discussion (texto plano) |
| **Falló** (tiene un bug relacionado) | `Falló` | enlace a la evidencia **del bug** | título del bug + enlace al bug en Azure |

### Sección 3 — "Resultados de la re ejecución de pruebas"
Aparecen **solo los casos que fallaron**, ya re-ejecutados con éxito:

| Estado | Evidencia | Observaciones |
|---|---|---|
| `Paso` | enlace a la evidencia buena **del propio caso** (la re-ejecución tras el arreglo) | `N/A` |

**Resultado:** la certificación muestra la historia completa de cada caso que tuvo
un defecto: *falló aquí está la evidencia del bug* → *se arregló, aquí está la
evidencia de que ya funciona*.

### ¿Cómo se sabe que un caso falló?
Porque tiene un **Bug relacionado en Azure**. La herramienta detecta el bug por
**cualquier tipo de relación** del caso (Related, Parent/Child, etc.), **no** por
el nombre del bug. Basta con enlazar el bug al caso de prueba en Azure.

- Bug **cerrado** (estado *Cerrado/Closed/Done*) → el caso salió `Falló` en la
  Sección 2 y `Paso` en la Sección 3.
- Bug **abierto** → la HU no está lista: la certificación **no se genera**.

---

## 4. Requisitos

- **Python 3.9+**
- Para exportar a PDF: **Microsoft Excel** (Windows) **o LibreOffice** (Mac/Linux,
  se usa en modo headless automáticamente).
- Acceso a **Azure DevOps** (Personal Access Token) y **Google Drive** (OAuth).

### Dependencias
```bash
pip install -r requirements.txt
```

---

## 5. Configuración inicial (una sola vez)

### 5.1 Variables de entorno (`.env`)
Copia la plantilla y completa tus datos:
```bash
cp .env.example .env      # en Windows: Copy-Item .env.example .env
```

| Variable | Descripción |
|----------|-------------|
| `AZURE_DEVOPS_ORG` | Organización (ej: `Linktic`) |
| `AZURE_DEVOPS_PROJECT` | Proyecto (ej: `368 - GAL`) |
| `AZURE_DEVOPS_PAT` | Personal Access Token (scopes: Work Items = **Read & Write**, Test Management = Read). El *Write* solo se usa para comentar el link de la evidencia pesada. |
| `DRIVE_QA_ROOT_FOLDER_ID` | ID de la carpeta raíz de QA en Drive (el de la URL `drive.google.com/drive/folders/<ID>`) |
| `DRIVE_CREDENTIALS_FILE` | `credentials_drive.json` (OAuth client de Google Cloud) |
| `DRIVE_TOKEN_FILE` | `token_drive.json` (se genera solo al autorizar) |

> El `.env`, `credentials_drive.json` y `token_drive.json` están en `.gitignore` y
> **nunca** se suben al repositorio.

### 5.2 Azure DevOps (PAT)
1. Azure DevOps → avatar → **Personal Access Tokens** → **New Token**.
2. Scopes: **Work Items (Read & Write)** y **Test Management (Read)**.
3. Pega el token en `AZURE_DEVOPS_PAT` dentro del `.env`.
4. Verifica: `py Modulos/Azure_API/probar_conexion.py 371765`

### 5.3 Google Drive (OAuth)
1. En [Google Cloud Console](https://console.cloud.google.com): habilita **Google Drive API**.
2. Crea un **OAuth Client ID** tipo **App de escritorio** y descarga el JSON.
3. Guárdalo como `credentials_drive.json` en la raíz del proyecto.
4. **Publica la app** (antes de autorizar) en [Pantalla de consentimiento OAuth](https://console.cloud.google.com/auth/audience):
   botón **PUBLICAR APLICACIÓN** → estado **En producción**.
5. Autoriza (abre el navegador): `py Modulos/Drive_API/drive_client.py login`
6. Verifica: `py Modulos/Drive_API/drive_client.py test`

> **El paso 4 va antes del 5, no es opcional.** Mientras la app está en estado
> *Testing*, Google caduca el refresh token **cada ~7 días** y toca repetir el
> `login`. En *En producción* esa caducidad desaparece. Y como la caducidad queda
> fijada al emitir el token, publicar **después** no rescata a los tokens ya
> emitidos: si te pasa, corre `login` otra vez.
>
> Publicar **no** es lo mismo que *verificar*: la app sigue sin verificar, así que
> al autorizar verás la pantalla "Google no ha verificado esta aplicación" →
> **Configuración avanzada** → **Ir a `<proyecto>` (no seguro)**. Es esperado.
>
> La opción "Interno" (mejor aún: sin caducidad y sin pantalla de app no
> verificada) solo aparece si el proyecto vive en una organización de Google
> Workspace. Con una cuenta personal solo tendrás "Externo".

> **Truco útil si tu empresa bloquea crear proyectos en Google Cloud:** crea el
> proyecto y el OAuth Client ID con una **cuenta personal**, y al autorizar
> (`login`) inicia sesión con la **cuenta corporativa** (la que tiene acceso a la
> unidad compartida de QA). La app la crea tu cuenta personal, pero quien sube es
> la corporativa. Ojo con no mezclarlas: la consola de Google Cloud se administra
> con la **personal** (es la dueña del proyecto) y el `login` se hace con la
> **corporativa**.

### 5.4 Instalar en otro PC
El `git pull` trae **solo código**. Estos archivos están en `.gitignore` y hay que
ponerlos a mano en cada equipo:

| Archivo | Cómo se consigue |
|---------|------------------|
| `.env` | Copiar de `.env.example` y rellenar (§5.1) |
| `credentials_drive.json` | Copiar por un canal seguro desde otro PC, o re-descargar de Google Cloud. **Nunca subirlo al repo.** |
| `token_drive.json` | Se genera solo con `drive_client.py login` |

Cada equipo hace su propio `login` y tiene su propio token; no se copian entre PCs.
En cambio, **publicar la app (§5.3 paso 4) se hace una sola vez por proyecto de
Google Cloud** y aplica a todos los equipos que usen esas credenciales. Si otro PC
usa un proyecto de Google Cloud distinto, hay que publicar ese también.

> Clona dentro de una carpeta contenedora: `EntregaCerts` (los datos) se crea
> automáticamente como **hermana** de la carpeta del proyecto, un nivel arriba
> (ver §4 y `config_paths.py`).

---

## 6. Uso

```bash
py certificar.py 371765          # ejecución oficial
py certificar.py 371765 --test   # modo prueba (nombres con sufijo _TEST en Drive)
```

En macOS existe además un **ejecutable de doble clic** (`Certificar QA.command`)
que solo pide el ID de la HU.

---

## 7. Evidencia pesada / videos largos que no caben en Azure

Azure DevOps rechaza adjuntar archivos que superan cierto tamaño (típicamente
videos largos o muchas evidencias). Para esos casos hay un **buzón local único**
(el mismo para Test Cases y para Bugs): dejas ahí el archivo y la herramienta lo
sube a Drive con el resto de la evidencia y publica su enlace en Azure.

**1. Deja el archivo en el buzón**, organizado por HU y por **ID** — de un Test
Case o de un Bug vinculado a alguno de los TCs de la HU (no hay carpeta "BUG"
aparte: el ID de la subcarpeta es lo único que distingue de cuál se trata):
```
EntregaCerts/Videos_Largos/HU{id_HU}/{id_TC}/<archivo>
EntregaCerts/Videos_Largos/HU{id_HU}/{id_Bug}/<archivo>
```
Ejemplos: `EntregaCerts/Videos_Largos/HU371765/466358/demo_caso.mp4` (TC) o
`EntregaCerts/Videos_Largos/HU371765/466518/demo_bug.mp4` (Bug).

> La carpeta `Videos_Largos` se crea sola. Acepta **cualquier** tipo de archivo
> (video, imagen, PDF…). Para ver qué hay en el buzón de una HU:
> `py Modulos/Azure_API/videos_largos.py 371765`

**2. Corre la certificación normal.** La herramienta:
- Copia el archivo al paquete de evidencia correspondiente y lo **sube a Google
  Drive**: si es de un TC, a su carpeta (queda dentro del enlace "Ver evidencia"
  del Excel/PDF); si es de un Bug, a la carpeta de evidencia de ese bug
  (`{TC_id}_BUG`, la misma donde ya cae lo descargado de Azure).
- Publica un **comentario en el Discussion** del Test Case o del Bug en Azure
  (según corresponda) con el enlace clickable en Drive.

**Notas:**
- Si dejas un archivo con un ID que **no** corresponde a un TC cerrado ni a un
  Bug vinculado de la HU, se omite con un aviso.
- El comentario en Azure es una **escritura** y requiere PAT con permiso *Work
  Items (Read & Write)*. Si el PAT es de solo lectura, la certificación termina
  bien y solo ese paso muestra un aviso.

---

## 8. Estructura del proyecto

Separa **código** (`Proyecto_Certificaciones_QA/`) y **datos** (`EntregaCerts/`,
carpeta hermana creada automáticamente). Las rutas están centralizadas en
`config_paths.py`.

```
Proyecto_Certificaciones_QA/                  <- código
|-- certificar.py                             <- COMANDO ÚNICO (orquestador de los 8 pasos)
|-- config_paths.py                           <- rutas centralizadas (portable)
|-- requirements.txt
|-- .env                                      <- credenciales (no se sube)
|-- credentials_drive.json / token_drive.json <- OAuth (no se suben)
|
|-- Assets/Formatos/Formato Oficial.xlsx      <- plantilla de certificación (2 secciones)
|
|-- Modulos/
|   |-- Azure_API/
|   |   |-- azure_client.py             <- HU + Test Cases + bugs + attachments + comentarios
|   |   |-- evidencias.py               <- descarga de evidencias + Discussion en texto plano
|   |   |-- generar_certificacion.py    <- analiza bugs y arma las 2 secciones del Excel
|   |   |-- videos_largos.py            <- buzón de evidencia pesada + comentario en Azure
|   |   +-- probar_conexion.py          <- test del PAT
|   |-- Drive_API/
|   |   |-- drive_client.py             <- OAuth, carpetas, subir, links
|   |   +-- subir_evidencias.py         <- subida a Drive + inyección de hipervínculos en PDF
|   |-- Certificaciones/
|   |   +-- cert_excel.py               <- llenado del Excel (2 secciones, celdas combinadas)
|   +-- Conversion_PDF/convertir_a_pdf.py <- Excel -> PDF (Excel COM o LibreOffice)
|
+-- _Legacy/                            <- código antiguo archivado (CSV/Selenium), se puede borrar

EntregaCerts/                                 <- datos (carpeta hermana, externa)
|-- Certificaciones/{AyN|RyC|Transversal}/Certificacion_QA_{HU}.xlsx + .pdf
|-- Evidencias/Evidencias HU{HU}/{TC_id}/...            <- evidencia del caso
|                              /{TC_id}_BUG/...         <- evidencia de TODOS los bugs del caso (fallidos)
|-- Videos_Largos/HU{HU}/{TC_id o Bug_id}/<archivo>     <- buzón de evidencia pesada (entrada manual)
+-- trazabilidad_certificaciones.jsonl
```

---

## 9. Convenciones

### Certificación (Excel/PDF)
- **Sección 2 (Resultado):** una fila por Test Case cerrado; los que tienen bug
  salen `Falló`, el resto `Paso`.
- **Sección 3 (Re ejecución):** solo los casos que fallaron, en `Paso`.
- **Sprint** = el del Test Case (ej. `368 - GAL\Sprint 53`).
- Columna **Evidencia** = enlace clickable ("Ver evidencia") a la carpeta de Drive.

### Evidencias
- Carpeta de cada Test Case = el **ID** del caso (ej. `466358`).
- Carpeta de evidencia de bug = `{TC_id}_BUG` (ej. `466360_BUG`), reúne la
  evidencia de **todos** los bugs vinculados a ese caso.
- El Discussion se guarda como **texto plano** (`..._discussion.txt`), sin HTML.

### Estructura en Google Drive
```
{Módulo}/Documentos de Certificacion/
   |-- Evidencias/Evidencias HU{HU}/{TC_id | TC_id_BUG}/<evidencias>
   +-- Certificaciones/Certificacion_QA_HU{HU}.pdf
```
Mapeo de módulo (`Custom.ModuloBalu`) → carpeta de Drive:
`Recaudo y Cartera`, `Afiliaciones y Novedades`, `Transversales`.

---

## 10. Notas técnicas importantes

- **Hipervínculos en el PDF:** algunas versiones de Excel no exportan los enlaces
  de celda al PDF; por eso el sistema los **inyecta** después con `pdfplumber` +
  `pypdf` sobre el texto "Ver evidencia". En LibreOffice se exportan de forma
  nativa (por eso el PDF puede tener doble enlace: ambos correctos).
- **Sin duplicados al recertificar:** la carpeta local de cada caso se limpia antes
  de descargar, y la subida a Drive **omite los archivos cuyo nombre ya exista**
  (Drive no reemplaza por nombre, crearía copias).
- **Drive de QA = unidad compartida:** el usuario tiene rol *Contributor* (crea,
  sube, renombra, pero **no borra**). El flujo solo sube, así que no afecta.
- **Código antiguo** (Selenium, scraping, `data.csv`) archivado en `_Legacy/`; se
  conserva por referencia y puede borrarse.

---

## 11. Solución de problemas

| Problema | Solución |
|----------|----------|
| `Autenticacion fallida` (Azure) | PAT inválido/expirado o sin scopes. Regenera el PAT. |
| `No existe el archivo de credenciales OAuth` | Falta `credentials_drive.json` en la raíz. |
| `invalid_grant: Token has been expired or revoked` | El refresh token murió. Corre `drive_client.py login`. Si se repite cada ~7 días, la app sigue en modo *Testing*: publícala (§5.3 paso 4). |
| El PDF no genera | Cierra Excel si está abierto, o instala LibreOffice. |
| `Hay bugs ABIERTOS` | La HU tiene bugs sin cerrar. Ciérralos en Azure y vuelve a correr. |
| No hay Test Cases cerrados | La HU no tiene casos en estado cerrado; no se certifica. |
| El archivo del buzón no se subió | Revisa que la ruta sea `Videos_Largos/HU{id}/{id_TC}/` y que el caso esté cerrado. |

---

## Autor
Sistema de automatización de certificaciones QA — LinkTic.
