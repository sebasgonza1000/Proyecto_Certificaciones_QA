"""
videos_largos.py
Manejo de videos de evidencia que NO se pueden adjuntar en Azure DevOps por
superar el tamano permitido.

Idea (buzon local):
  - El QA deja el video en una carpeta fija por HU y Test Case:
        {VIDEOS_LARGOS_ROOT}/HU{id}/{tc_id}/<video>.mp4
  - Durante la certificacion, esos videos se FUSIONAN en la carpeta de staging
    del Test Case, de modo que se suben a Google Drive junto con el resto de la
    evidencia (y quedan cubiertos por el link "Ver evidencia" del Excel/PDF).
  - Tras subirlos, se publica el link directo del video como COMENTARIO en el
    Discussion del Test Case en Azure (requiere PAT con permiso de escritura).

Uso programatico (lo invoca certificar.py):
    from videos_largos import fusionar_videos_en_staging, comentar_videos_en_azure
    mapa = fusionar_videos_en_staging(hu_id, base_local, cerrados)
    comentar_videos_en_azure(cli, mapa, links_archivos_por_tc)

Uso directo (solo lista lo que hay en el buzon de una HU):
    py Modulos/Azure_API/videos_largos.py 322237
"""

import sys
import html
import shutil
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config_paths import VIDEOS_LARGOS_ROOT
from azure_client import AzureDevOpsClient

# Extensiones consideradas "video" (el resto del buzon tambien se sube, pero
# estas son las que tipicamente rebotan en Azure por tamano).
EXT_VIDEO = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".m4v"}


def carpeta_buzon_hu(hu_id) -> Path:
    """Carpeta del buzon para una HU (no la crea)."""
    return Path(VIDEOS_LARGOS_ROOT) / f"HU{hu_id}"


def videos_en_buzon(hu_id, tc_ids=None) -> dict:
    """Devuelve {tc_id: [Path, ...]} con los archivos que el QA dejo en el buzon.

    Si se pasa `tc_ids`, solo considera esos Test Cases (los demas se ignoran y
    se avisa, para no enlazar videos a casos que no se estan certificando).
    """
    base = carpeta_buzon_hu(hu_id)
    if not base.is_dir():
        return {}

    tc_ids = {str(t) for t in tc_ids} if tc_ids is not None else None
    encontrados = {}
    for sub in base.iterdir():
        if not sub.is_dir():
            continue
        tc_id = sub.name.strip()
        archivos = [f for f in sub.iterdir() if f.is_file()]
        if not archivos:
            continue
        if tc_ids is not None and tc_id not in tc_ids:
            print(f"  [AVISO] Buzon: hay videos para el TC {tc_id} pero no esta "
                  f"entre los Test Cases cerrados de la HU; se omite.")
            continue
        encontrados[tc_id] = archivos
    return encontrados


def fusionar_videos_en_staging(hu_id, base_local: Path, test_cases) -> dict:
    """Copia los videos del buzon a la carpeta de staging de cada Test Case.

    `base_local` es la carpeta 'Evidencias HU{id}' (la misma que usa el
    EvidenceManager). Cada video se copia a base_local/{tc_id}/ para que el
    DriveUploader lo suba como un archivo mas del caso.

    Devuelve {tc_id: [nombres_de_archivo_copiados]} para luego enlazarlos en Azure.
    """
    base_local = Path(base_local)
    tc_ids = [str(tc["id"]) for tc in test_cases]
    enbuzon = videos_en_buzon(hu_id, tc_ids)
    if not enbuzon:
        return {}

    copiados = {}
    for tc_id, archivos in enbuzon.items():
        destino_dir = base_local / tc_id
        destino_dir.mkdir(parents=True, exist_ok=True)
        nombres = []
        for archivo in archivos:
            destino = destino_dir / archivo.name
            shutil.copy2(archivo, destino)
            nombres.append(archivo.name)
        copiados[tc_id] = nombres
        print(f"  Buzon TC {tc_id}: {len(nombres)} video(s) -> staging "
              f"({', '.join(nombres)})")
    return copiados


def _comentario_html(items, modo_test=False) -> str:
    """Construye el HTML del comentario a partir de [(nombre, url), ...]."""
    prefijo = "<b>[PRUEBA]</b> " if modo_test else ""
    lineas = [f"<div>{prefijo}Evidencia en video adjuntada en Google Drive "
              "(no cargada en Azure por superar el tamano permitido):</div><ul>"]
    for nombre, url in items:
        nombre_e = html.escape(nombre)
        if url:
            lineas.append(f'<li><a href="{html.escape(url)}">{nombre_e}</a></li>')
        else:
            lineas.append(f"<li>{nombre_e} (sin link disponible)</li>")
    lineas.append("</ul>")
    return "".join(lineas)


def comentar_videos_en_azure(cli: AzureDevOpsClient, videos_por_tc: dict,
                             links_archivos_por_tc: dict, modo_test=False) -> dict:
    """Publica en el Discussion de cada Test Case un comentario con el link de
    Drive de su(s) video(s).

    `videos_por_tc`        : {tc_id: [nombres]}  (lo que devolvio fusionar_...).
    `links_archivos_por_tc`: {tc_id: {nombre: url}}  (lo que devolvio el uploader).
    `modo_test`            : si True, el comentario se marca con [PRUEBA].

    Devuelve {tc_id: "ok" | mensaje_de_error}.
    """
    resultado = {}
    for tc_id, nombres in videos_por_tc.items():
        links_tc = links_archivos_por_tc.get(tc_id, {})
        items = [(n, links_tc.get(n)) for n in nombres]
        try:
            cli.add_comment(tc_id, _comentario_html(items, modo_test))
            n_ok = sum(1 for _, u in items if u)
            print(f"  Azure TC {tc_id}: comentario publicado con {n_ok} link(s) de video.")
            resultado[tc_id] = "ok"
        except Exception as e:
            print(f"  [ERROR] No se pudo comentar en el TC {tc_id}: {e}")
            resultado[tc_id] = str(e)
    return resultado


# ----------------------------------------------------------------------
# CLI: lista lo que hay en el buzon de una HU (diagnostico)
# ----------------------------------------------------------------------
def main():
    if len(sys.argv) < 2:
        print("Uso: py Modulos/Azure_API/videos_largos.py <ID_HU>")
        print(f"Buzon base: {VIDEOS_LARGOS_ROOT}")
        sys.exit(1)
    hu_id = sys.argv[1]
    base = carpeta_buzon_hu(hu_id)
    print(f"\n== BUZON DE VIDEOS LARGOS - HU{hu_id} ==")
    print(f"  Carpeta: {base}")
    enbuzon = videos_en_buzon(hu_id)
    if not enbuzon:
        print("  (vacio) Deja los videos en: "
              f"{base}\\<tc_id>\\<video>.mp4")
        return
    for tc_id, archivos in enbuzon.items():
        print(f"  TC {tc_id}: {len(archivos)} archivo(s)")
        for a in archivos:
            mb = a.stat().st_size / (1024 * 1024)
            print(f"     - {a.name} ({mb:.1f} MB)")


if __name__ == "__main__":
    main()
