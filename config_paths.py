"""
Configuración centralizada de rutas para el proyecto Proyecto_Certificaciones_QA.
Define todas las rutas de forma dinámica para que el proyecto sea portable entre
diferentes PCs sin necesidad de modificar código.

ESTRUCTURA DE CARPETAS
======================
El proyecto se divide en DOS ubicaciones:

1. CARPETA DE CÓDIGO (Proyecto_Certificaciones_QA/)
   - Todo el código fuente y las configuraciones.

2. CARPETA DE DATOS (EntregaCerts/)
   - Los archivos de trabajo (certificaciones, evidencias, PDFs, trazabilidad).
   - Se ubica UN nivel ARRIBA de la carpeta de código y se crea automáticamente.

Ejemplo de estructura:
    C:/Users/TuUsuario/Proyectos/
    ├── EntregaCerts/                    ← Carpeta de datos (se crea sola)
    │   ├── Certificaciones/{AyN|RyC|Transversal}/
    │   ├── Certificaciones_PDF/{AyN|RyC|Transversal}/
    │   ├── Evidencias/
    │   ├── Videos_Largos/
    │   └── trazabilidad_certificaciones.jsonl
    └── Proyecto_Certificaciones_QA/     ← Carpeta del proyecto (código)
        ├── config_paths.py
        ├── Modulos/
        ├── Assets/
        └── Logs/

¿CÓMO FUNCIONA EL ENRUTAMIENTO DINÁMICO?
========================================
1. El script detecta su propia ubicación con Path(__file__).
2. Sube un nivel (.parent) para encontrar la carpeta contenedora.
3. Desde ahí accede a "EntregaCerts" (carpeta hermana del proyecto).
4. Todas las rutas se calculan solas, sin importar dónde coloques el proyecto.
"""

from pathlib import Path

# ============================================================================
# DETECCIÓN AUTOMÁTICA DE RUTAS
# ============================================================================

# 1. Ubicación de este archivo (raíz del proyecto/código)
PROJECT_ROOT = Path(__file__).parent.resolve()
# 2. Carpeta contenedora (un nivel arriba)
PARENT_DIR = PROJECT_ROOT.parent
# 3. Carpeta de datos (hermana del proyecto)
DATA_ROOT = PARENT_DIR / "EntregaCerts"

# ============================================================================
# DIRECTORIOS DENTRO DEL PROYECTO (CÓDIGO)
# ============================================================================

ASSETS_DIR = PROJECT_ROOT / "Assets"
FORMATOS_DIR = ASSETS_DIR / "Formatos"
LOGS_DIR = PROJECT_ROOT / "Logs"
MODULOS_DIR = PROJECT_ROOT / "Modulos"

# Plantilla oficial de certificación
FORMATO_OFICIAL = FORMATOS_DIR / "Formato Oficial.xlsx"

# ============================================================================
# DIRECTORIOS EN CARPETA EXTERNA (DATOS)
# ============================================================================

# Certificaciones (archivos Excel)
CERTIFICACIONES_ROOT = DATA_ROOT / "Certificaciones"
CERTIFICACIONES_AYN = CERTIFICACIONES_ROOT / "AyN"
CERTIFICACIONES_RYC = CERTIFICACIONES_ROOT / "RyC"
CERTIFICACIONES_TRANSVERSAL = CERTIFICACIONES_ROOT / "Transversal"

# PDFs generados
PDF_ROOT = DATA_ROOT / "Certificaciones_PDF"
PDF_AYN = PDF_ROOT / "AyN"
PDF_RYC = PDF_ROOT / "RyC"
PDF_TRANSVERSAL = PDF_ROOT / "Transversal"

# Evidencias capturadas
EVIDENCIAS_ROOT = DATA_ROOT / "Evidencias"

# Buzón de videos largos: videos que NO se pueden adjuntar en Azure por tamaño.
# Estructura: Videos_Largos/HU{id}/{tc_id}/<video>. La herramienta los sube a
# Drive (junto con el resto de la evidencia del TC) y publica el link como
# comentario en el Discussion del Test Case en Azure.
VIDEOS_LARGOS_ROOT = DATA_ROOT / "Videos_Largos"

# ============================================================================
# LOGS ESPECÍFICOS
# ============================================================================

LOG_CONVERSION_PDF = LOGS_DIR / "conversion.log"
LOG_RENOMBRADO = LOGS_DIR / "renombrado.log"
# Log del comando unico de certificacion (certificar.py): traza cada paso,
# heartbeat de "sigue corriendo" y estado final OK/ERROR por corrida.
LOG_CERTIFICACION = LOGS_DIR / "certificacion.log"

# ============================================================================
# INICIALIZACIÓN AUTOMÁTICA
# ============================================================================

def crear_directorios():
    """
    Crea los directorios necesarios si no existen.

    Se ejecuta automáticamente al importar este módulo, creando la estructura
    de carpetas tanto en el proyecto (Logs) como en la carpeta externa de datos.
    """
    directorios = [
        # Proyecto (código)
        LOGS_DIR,
        # Datos (carpeta externa EntregaCerts)
        DATA_ROOT,
        CERTIFICACIONES_ROOT,
        CERTIFICACIONES_AYN,
        CERTIFICACIONES_RYC,
        CERTIFICACIONES_TRANSVERSAL,
        PDF_ROOT,
        PDF_AYN,
        PDF_RYC,
        PDF_TRANSVERSAL,
        EVIDENCIAS_ROOT,
        VIDEOS_LARGOS_ROOT,
    ]
    for directorio in directorios:
        directorio.mkdir(parents=True, exist_ok=True)

    # Mensaje informativo solo la primera vez
    if not (DATA_ROOT / ".inicializado").exists():
        print(f"✓ Estructura de carpetas creada en: {DATA_ROOT}")
        (DATA_ROOT / ".inicializado").touch()


# Crear directorios al importar este módulo
crear_directorios()

# ============================================================================
# VERSIONES STRING (compatibilidad con módulos que esperan str)
# ============================================================================

FORMATO_OFICIAL_STR = str(FORMATO_OFICIAL)
CERTIFICACIONES_ROOT_STR = str(CERTIFICACIONES_ROOT)
PDF_ROOT_STR = str(PDF_ROOT)
EVIDENCIAS_ROOT_STR = str(EVIDENCIAS_ROOT)
VIDEOS_LARGOS_ROOT_STR = str(VIDEOS_LARGOS_ROOT)
LOG_CONVERSION_PDF_STR = str(LOG_CONVERSION_PDF)
LOG_CERTIFICACION_STR = str(LOG_CERTIFICACION)
LOG_RENOMBRADO_STR = str(LOG_RENOMBRADO)
