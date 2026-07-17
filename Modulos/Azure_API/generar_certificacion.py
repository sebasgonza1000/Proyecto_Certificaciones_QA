"""
generar_certificacion.py
Genera la certificacion QA en Excel directamente desde Azure DevOps (Fase 3).

Reemplaza al flujo basado en data.csv:
  - Trae la HU y sus Test Cases en vivo (AzureClient).
  - Incluye SOLO los Test Cases en estado 'Closed' (ejecutados/cerrados).
  - Llena Estado automaticamente (columna E) ademas de ID y Nombre.
  - Copia la plantilla con shutil y la llena con openpyxl (sin Excel COM).

Uso:
  py Modulos/Azure_API/generar_certificacion.py 322237
"""

import sys
from pathlib import Path

# Raiz del proyecto + carpeta de helpers de Excel
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
for p in (PROJECT_ROOT, PROJECT_ROOT / "Modulos" / "Certificaciones"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from config_paths import FORMATO_OFICIAL, CERTIFICACIONES_ROOT
from azure_client import AzureDevOpsClient
from cert_excel import copiar_formato, llenar_certificacion
from evidencias import limpiar_nombre

# Estados que se consideran "cerrado" (incluidos en la certificacion)
ESTADOS_CERRADOS = {"closed", "cerrado", "done"}

# Estado y observacion por defecto
ESTADO_PASO = "Paso"
ESTADO_FALLO = "Falló"
OBS_DEFECTO = "N/A"


def filtrar_cerrados(test_cases: list) -> list:
    return [tc for tc in test_cases if str(tc.get("estado", "")).lower() in ESTADOS_CERRADOS]


def nombre_carpeta_bug(tc_id) -> str:
    """Nombre de la carpeta que reune la evidencia de TODOS los bugs de un caso."""
    return limpiar_nombre(f"{tc_id}_BUG")


def analizar_bugs(cli: AzureDevOpsClient, cerrados: list) -> tuple:
    """Para cada Test Case cerrado, busca los Bugs vinculados (cualquier relacion).

    Devuelve (info_por_tc, bugs_abiertos):
      - info_por_tc[tc_id] = {"bugs": [ {id,title,estado,cerrado,web_url}... ],
                              "failed": bool}   (failed = tiene al menos un bug)
      - bugs_abiertos = [ (tc_id, bug) ... ]  bugs vinculados que NO estan cerrados.
    """
    info_por_tc = {}
    bugs_abiertos = []
    for tc in cerrados:
        wi = cli.get_work_item(tc["id"], expand="relations")
        bugs = cli.get_bugs_de_tc(wi)
        info_por_tc[str(tc["id"])] = {"bugs": bugs, "failed": bool(bugs)}
        for b in bugs:
            if not b["cerrado"]:
                bugs_abiertos.append((str(tc["id"]), b))
    return info_por_tc, bugs_abiertos


def construir_secciones(cerrados: list, info_por_tc: dict,
                        comentarios_txt: dict, links_por_carpeta: dict) -> dict:
    """Arma las filas de la Seccion 2 (Resultado) y Seccion 3 (Re ejecucion).

    - comentarios_txt[tc_id]  = texto plano del Discussion del caso.
    - links_por_carpeta[nombre_carpeta] = url de la carpeta de Drive.
    """
    seccion2, seccion3 = [], []

    for tc in cerrados:
        tc_id = str(tc["id"])
        info = info_por_tc.get(tc_id, {"bugs": [], "failed": False})
        link_tc = links_por_carpeta.get(tc_id)

        if info["failed"]:
            # ---- FALLO: fila en Seccion 2 con la evidencia de TODOS sus bugs ----
            # La evidencia de todos los bugs del caso se reune en una sola carpeta
            # '{tc_id}_BUG', asi que un unico "Ver evidencia" la cubre completa.
            carpeta_bug = nombre_carpeta_bug(tc_id)
            obs = "; ".join(f"{b['title']} (#{b['id']})" for b in info["bugs"])
            seccion2.append({
                "id": tc_id, "title": tc["title"], "estado": ESTADO_FALLO,
                "observaciones": obs, "observacion_link": info["bugs"][0]["web_url"],
                "evidencia_link": links_por_carpeta.get(carpeta_bug),
            })
            # ---- Re-ejecucion OK: fila en Seccion 3 con evidencia del caso ----
            seccion3.append({
                "id": tc_id, "title": tc["title"], "estado": ESTADO_PASO,
                "observaciones": OBS_DEFECTO, "observacion_link": None,
                "evidencia_link": link_tc,
            })
        else:
            # ---- PASO: fila en Seccion 2 ----
            # link_tc ya refleja el contenido FINAL de la carpeta en Drive (incluye
            # los videos largos fusionados en el staging antes de subir), asi que
            # es la senal correcta de "tiene evidencia" -- un conteo de adjuntos
            # tomado antes de esa fusion se queda en 0 para TCs cuya unica
            # evidencia es un video del buzon.
            tiene_evidencia = link_tc is not None
            if tiene_evidencia:
                obs = OBS_DEFECTO
                evid = link_tc
            else:
                # Sin evidencia (p.ej. caso deprecado/obsoleto): dejar el comentario
                comentario = (comentarios_txt.get(tc_id) or "").strip()
                obs = comentario or OBS_DEFECTO
                evid = None
            seccion2.append({
                "id": tc_id, "title": tc["title"], "estado": ESTADO_PASO,
                "observaciones": obs, "observacion_link": None,
                "evidencia_link": evid,
            })

    return {"seccion2": seccion2, "seccion3": seccion3}


def generar(hu_id, cli: AzureDevOpsClient = None, hu: dict = None,
            cerrados: list = None, secciones: dict = None,
            base_dir: Path = None) -> dict:
    """Genera la certificacion de una HU en Excel a partir de las `secciones` ya
    construidas (Seccion 2 Resultado + Seccion 3 Re ejecucion).

    Devuelve un dict con 'ok', 'archivo' y 'urls' (links de evidencia en orden,
    para inyectar en el PDF).
    """
    cli = cli or AzureDevOpsClient()
    if hu is None:
        hu = cli.get_hu_completa(hu_id)
    if cerrados is None:
        cerrados = filtrar_cerrados(hu["test_cases"])

    if not cerrados:
        print("  ADVERTENCIA: La HU no tiene Test Cases en estado cerrado. No se genera.")
        return {"ok": False, "motivo": "sin_tcs_cerrados", "hu": hu_id}

    if secciones is None:
        # Sin analisis de bugs/evidencia: todos como 'Paso' sin links.
        secciones = construir_secciones(
            cerrados, {tc["id"]: {"bugs": [], "failed": False} for tc in cerrados},
            {}, {})

    # El sprint de la certificacion es el de los Test Cases (mas especifico que
    # el de la HU, p.ej. '368 - GAL\\Sprint 50').
    sprint_tc = next((tc["sprint"] for tc in cerrados if tc.get("sprint")), hu["sprint"])
    hu_data = {
        "id": hu["id"],
        "iteration_path": sprint_tc,
        "modulo_balu": hu["modulo_balu"],
        "aprobador_qa": hu["aprobador_qa"],
        "responsable": hu["responsable"],
    }

    base = Path(base_dir or CERTIFICACIONES_ROOT) / hu["carpeta"]
    base.mkdir(parents=True, exist_ok=True)
    destino = base / f"Certificacion_QA_{hu_id}.xlsx"

    print(f"  Generando: {destino}")
    if not copiar_formato(FORMATO_OFICIAL, destino):
        return {"ok": False, "motivo": "error_copia", "hu": hu_id}
    ok, urls = llenar_certificacion(destino, hu_data, secciones, verbose=True)
    if not ok:
        return {"ok": False, "motivo": "error_llenado", "hu": hu_id}

    n_fallidos = len(secciones.get("seccion3", []))
    print(f"  [OK] Certificacion creada: {len(cerrados)} casos "
          f"({n_fallidos} con bug -> re ejecucion).")
    return {"ok": True, "hu": hu_id, "archivo": str(destino), "urls": urls,
            "tcs_incluidos": len(cerrados)}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: py generar_certificacion.py <ID_HU>  (usa certificar.py para el flujo completo)")
        sys.exit(1)
    r = generar(sys.argv[1])
    print("\nResultado:", r)
