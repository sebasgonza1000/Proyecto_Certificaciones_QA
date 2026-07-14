"""
videos_largos.py
Manejo de videos de evidencia que NO se pueden adjuntar en Azure DevOps por
superar el tamano permitido.

Idea (buzon local, UN solo buzon para Test Cases y Bugs):
  - El QA deja el video en una carpeta fija por HU, nombrada con el ID del
    Test Case O el ID de un Bug vinculado a alguno de los TCs de la HU:
        {VIDEOS_LARGOS_ROOT}/HU{id}/{tc_id}/<video>.mp4
        {VIDEOS_LARGOS_ROOT}/HU{id}/{bug_id}/<video>.mp4
    No hay una subcarpeta "BUG" aparte: el ID de la carpeta es lo unico que
    distingue si es evidencia de un TC o de un Bug.
  - Durante la certificacion, esos videos se FUSIONAN en la carpeta de staging
    correspondiente (la del TC, o la de evidencia del bug '{tc_id}_BUG' que ya
    usa evidencias.py), de modo que se suben a Google Drive junto con el resto
    de la evidencia (y quedan cubiertos por el link "Ver evidencia" del Excel/
    PDF para los TC, o por el mismo folder de evidencia del bug).
  - Tras subirlos, se publica el link directo del video como COMENTARIO en el
    Discussion del Test Case o del Bug en Azure (requiere PAT con permiso de
    escritura).

Uso programatico (lo invoca certificar.py):
    from videos_largos import fusionar_videos_en_staging, comentar_videos_en_azure
    videos_por_tc, videos_por_bug = fusionar_videos_en_staging(
        hu_id, base_local, cerrados, info_por_tc)
    comentar_videos_en_azure(cli, videos_por_tc, videos_por_bug, links_archivos_por_tc)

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
from generar_certificacion import nombre_carpeta_bug

# Extensiones consideradas "video" (el resto del buzon tambien se sube, pero
# estas son las que tipicamente rebotan en Azure por tamano).
EXT_VIDEO = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".m4v"}


def carpeta_buzon_hu(hu_id) -> Path:
    """Carpeta del buzon para una HU (no la crea)."""
    return Path(VIDEOS_LARGOS_ROOT) / f"HU{hu_id}"


def videos_en_buzon(hu_id, tc_ids=None, bug_a_tc=None) -> tuple:
    """Devuelve (por_tc, por_bug) con los archivos que el QA dejo en el buzon.

    Cada subcarpeta se identifica por su nombre: puede ser el ID de un Test
    Case o el ID de un Bug vinculado (mismo buzon para ambos, sin carpetas
    extra):
        por_tc  = {tc_id: [Path, ...]}
        por_bug = {bug_id: (tc_id, [Path, ...])}

    Si se pasan `tc_ids`/`bug_a_tc`, las carpetas que no coincidan con ningun
    TC cerrado ni Bug vinculado se ignoran (se avisa), para no enlazar
    evidencia a casos que no se estan certificando. Sin esos argumentos (uso
    de diagnostico por CLI) se acepta cualquier carpeta tal cual, como TC.
    """
    base = carpeta_buzon_hu(hu_id)
    if not base.is_dir():
        return {}, {}

    tc_ids = {str(t) for t in tc_ids} if tc_ids is not None else None
    bug_a_tc = {str(k): str(v) for k, v in bug_a_tc.items()} if bug_a_tc else {}
    sin_referencia = tc_ids is None and not bug_a_tc

    por_tc, por_bug = {}, {}
    for sub in base.iterdir():
        if not sub.is_dir():
            continue
        nombre = sub.name.strip()
        archivos = [f for f in sub.iterdir() if f.is_file()]
        if not archivos:
            continue
        if sin_referencia or (tc_ids is not None and nombre in tc_ids):
            por_tc[nombre] = archivos
        elif nombre in bug_a_tc:
            por_bug[nombre] = (bug_a_tc[nombre], archivos)
        else:
            print(f"  [AVISO] Buzon: hay archivos en '{nombre}' pero no coincide "
                  f"con ningun Test Case cerrado ni Bug vinculado de la HU; se omite.")
    return por_tc, por_bug


def _copiar_a_staging(archivo: Path, destino_dir: Path) -> str:
    destino_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(archivo, destino_dir / archivo.name)
    return archivo.name


def fusionar_videos_en_staging(hu_id, base_local: Path, test_cases,
                               info_por_tc: dict = None) -> tuple:
    """Copia los videos del buzon a la carpeta de staging de su Test Case o Bug.

    `base_local` es la carpeta 'Evidencias HU{id}' (la misma que usa el
    EvidenceManager). Un video de TC se copia a base_local/{tc_id}/; un video
    de Bug se copia a base_local/{tc_id}_BUG/ (la misma carpeta donde ya cae
    la evidencia de ese bug descargada de Azure), identificando a que TC
    pertenece el bug via `info_por_tc` (el dict que arma analizar_bugs()).
    En ambos casos el DriveUploader los sube como un archivo mas de la carpeta.

    Devuelve (videos_por_tc, videos_por_bug):
        videos_por_tc  = {tc_id: [nombres]}
        videos_por_bug = {bug_id: {"tc_id": tc_id, "nombres": [nombres]}}
    """
    base_local = Path(base_local)
    tc_ids = [str(tc["id"]) for tc in test_cases]
    bug_a_tc = {str(b["id"]): tc_id for tc_id, info in (info_por_tc or {}).items()
                for b in info["bugs"]}
    por_tc, por_bug = videos_en_buzon(hu_id, tc_ids, bug_a_tc)
    if not por_tc and not por_bug:
        return {}, {}

    videos_por_tc = {}
    for tc_id, archivos in por_tc.items():
        nombres = [_copiar_a_staging(a, base_local / tc_id) for a in archivos]
        videos_por_tc[tc_id] = nombres
        print(f"  Buzon TC {tc_id}: {len(nombres)} video(s) -> staging "
              f"({', '.join(nombres)})")

    videos_por_bug = {}
    for bug_id, (tc_id, archivos) in por_bug.items():
        carpeta = nombre_carpeta_bug(tc_id)
        nombres = [_copiar_a_staging(a, base_local / carpeta) for a in archivos]
        videos_por_bug[bug_id] = {"tc_id": tc_id, "nombres": nombres}
        print(f"  Buzon BUG {bug_id} (TC {tc_id}): {len(nombres)} video(s) -> "
              f"staging ({', '.join(nombres)})")

    return videos_por_tc, videos_por_bug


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
                             videos_por_bug: dict, links_archivos_por_tc: dict,
                             modo_test=False) -> dict:
    """Publica en el Discussion de cada Test Case y de cada Bug un comentario
    con el link de Drive de su(s) video(s) largo(s).

    `videos_por_tc`        : {tc_id: [nombres]}  (de fusionar_videos_en_staging).
    `videos_por_bug`       : {bug_id: {"tc_id","nombres"}}  (idem).
    `links_archivos_por_tc`: {nombre_carpeta: {nombre: url}}  (del DriveUploader;
                              la carpeta de un bug es '{tc_id}_BUG', ver
                              nombre_carpeta_bug()).
    `modo_test`            : si True, el comentario se marca con [PRUEBA].

    Devuelve {tc_id_o_bug_id: "ok" | mensaje_de_error}.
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

    for bug_id, info in (videos_por_bug or {}).items():
        links_bug = links_archivos_por_tc.get(nombre_carpeta_bug(info["tc_id"]), {})
        items = [(n, links_bug.get(n)) for n in info["nombres"]]
        try:
            cli.add_comment(bug_id, _comentario_html(items, modo_test))
            n_ok = sum(1 for _, u in items if u)
            print(f"  Azure BUG {bug_id}: comentario publicado con {n_ok} link(s) de video.")
            resultado[bug_id] = "ok"
        except Exception as e:
            print(f"  [ERROR] No se pudo comentar en el BUG {bug_id}: {e}")
            resultado[bug_id] = str(e)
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
    enbuzon, _ = videos_en_buzon(hu_id)
    if not enbuzon:
        print("  (vacio) Deja los videos en: "
              f"{base}\\<tc_id o bug_id>\\<video>.mp4")
        return
    for id_, archivos in enbuzon.items():
        print(f"  {id_}: {len(archivos)} archivo(s)")
        for a in archivos:
            mb = a.stat().st_size / (1024 * 1024)
            print(f"     - {a.name} ({mb:.1f} MB)")


if __name__ == "__main__":
    main()
