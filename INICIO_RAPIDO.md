# Inicio rápido

Puesta en marcha en un equipo nuevo, en 7 pasos. El detalle de cada uno está en
[`README.md`](README.md) (§4 y §5); aquí va lo mínimo para dejarlo corriendo.

> **Las credenciales no están en el repositorio, y es a propósito.** Si el OAuth de
> Google viviera aquí, cualquiera con acceso al proyecto tendría las llaves del Drive
> de QA. Cada equipo aprovisiona las suyas (pasos 3 y 4).

---

## 1. Clonar la rama

`master` tiene otro contenido: hay que pedir la rama explícitamente. Y clona **dentro de
una carpeta contenedora**, porque `EntregaCerts` (donde caen certificaciones, PDFs y
evidencias) se crea sola como carpeta **hermana** del proyecto.

```bash
mkdir -p ~/Certificaciones && cd ~/Certificaciones
git clone --branch 421-Balu-Certificaciones --single-branch \
  "https://dev.azure.com/Linktic/Quality%20Assurance/_git/Quality%20Assurance" \
  Proyecto_Certificaciones_QA
cd Proyecto_Certificaciones_QA
```

El último argumento renombra la carpeta; sin él quedaría `Quality Assurance`, que no
dice qué hay dentro. Estructura resultante:

```
~/Certificaciones/
├── EntregaCerts/                   ← datos (se crea sola en la primera corrida)
└── Proyecto_Certificaciones_QA/    ← este repositorio
```

## 2. Dependencias

```bash
pip3 install -r requirements.txt
```

Python 3.9 o superior. Y para exportar el PDF hace falta **LibreOffice** (macOS/Linux)
o **Microsoft Excel** (Windows).

## 3. Variables de entorno

```bash
cp .env.example .env        # Windows: Copy-Item .env.example .env
```

Completa en el `.env`:

| Variable | De dónde sale |
|---|---|
| `AZURE_DEVOPS_ORG` | `Linktic` |
| `AZURE_DEVOPS_PROJECT` | El proyecto de las HU (ej. `368 - GAL`) |
| `AZURE_DEVOPS_PAT` | PAT con scopes **Work Items (Read & Write)** + **Test Management (Read)** |
| `DRIVE_QA_ROOT_FOLDER_ID` | El ID de la URL de la carpeta raíz de QA en Drive |

## 4. Credenciales de Google (`credentials_drive.json`)

Es el único archivo que no se genera solo. Dos caminos:

- **Reusar el OAuth Client del equipo:** pídelo por un **canal seguro** (gestor de
  contraseñas o unidad cifrada — nunca chat ni correo) y guárdalo en la raíz del proyecto.
- **Crear uno propio:** README §5.3. Ojo con el paso de **publicar la app**: si se omite,
  Google caduca el token cada ~7 días y toca reautorizar constantemente.

## 5. Autorizar Drive

```bash
python3 Modulos/Drive_API/drive_client.py login
```

Abre el navegador y genera `token_drive.json`. **Cada equipo hace su propio login**; los
tokens no se copian entre máquinas.

## 6. Verificar

```bash
python3 Modulos/Azure_API/probar_conexion.py <ID_HU>   # Azure DevOps
python3 Modulos/Drive_API/drive_client.py              # Drive (sin argumentos = test)
```

El de Drive debe imprimir tu cuenta y las subcarpetas por módulo de la raíz de QA.

## 7. Certificar

```bash
python3 certificar.py <ID_HU>              # certificación oficial
python3 certificar.py <ID_HU> --test       # ensayo (archivos con sufijo _TEST)
python3 certificar.py <ID_HU> --reanudar   # retomar si murió al exportar el PDF
```

También hay lanzadores con doble clic: `Certificar QA.command` (macOS) y
`Certificar.bat` (Windows).

---

## Antes de correrlo: dos precondiciones

La certificación **aborta sin generar nada** si la HU no las cumple:

- Debe tener **al menos un Test Case en `Closed`**. Regla del proyecto: un caso se cierra
  solo si su resultado fue EXITOSO; FALLIDO y PENDIENTE se quedan en `Design`.
- **No puede haber bugs abiertos** vinculados a la HU.

## Archivos que nunca se suben al repositorio

Están en `.gitignore` y hay que ponerlos a mano en cada equipo:

| Archivo | Cómo se consigue |
|---|---|
| `.env` | Copiar de `.env.example` y rellenar (paso 3) |
| `credentials_drive.json` | Canal seguro, o crearlo en Google Cloud (paso 4) |
| `token_drive.json` | Se genera solo con `login` (paso 5) |

## Si algo falla

Cada corrida deja su traza en `Logs/certificacion.log`: en qué paso iba, los latidos de
"sigue corriendo" y el estado final OK/ERROR. Problemas frecuentes en README §11.
