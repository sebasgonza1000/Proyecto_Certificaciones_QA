"""
certificar.py
COMANDO UNICO de certificacion QA de punta a punta.

Con solo el ID de la Historia de Usuario hace TODO el proceso:
  1. Consulta la HU y sus Test Cases en Azure DevOps (API REST).
  2. Descarga las evidencias (Attachments + Discussion) de los TCs cerrados.
  3. Sube las evidencias a Google Drive (carpeta por modulo).
  4. Genera el Excel de certificacion (Estado=Paso, Obs=N/A, sprint del TC).
  5. Escribe los links de Drive en el Excel.
  6. Exporta a PDF e inyecta los hipervinculos clickables.
  7. Sube SOLO el PDF a la carpeta Certificaciones del modulo.
  8. Registra la certificacion en el log de trazabilidad.

Uso:
  py certificar.py 322237            # ejecucion oficial
  py certificar.py 322237 --test     # modo prueba (carpetas/archivos con sufijo _TEST)
"""

import sys
import json
import argparse
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.resolve()
for _p in (PROJECT_ROOT,
           PROJECT_ROOT / "Modulos" / "Azure_API",
           PROJECT_ROOT / "Modulos" / "Drive_API",
           PROJECT_ROOT / "Modulos" / "Conversion_PDF",
           PROJECT_ROOT / "Modulos" / "Certificaciones"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from config_paths import EVIDENCIAS_ROOT, DATA_ROOT
from azure_client import AzureDevOpsClient
from evidencias import EvidenceManager
from generar_certificacion import (generar, filtrar_cerrados, analizar_bugs,
                                   construir_secciones, nombre_carpeta_bug)
from subir_evidencias import DriveUploader, inyectar_hipervinculos_pdf
from videos_largos import fusionar_videos_en_staging, comentar_videos_en_azure
import convertir_a_pdf as cpdf

REGISTRO_TRAZABILIDAD = DATA_ROOT / "trazabilidad_certificaciones.jsonl"


def _paso(n, total, titulo):
    print(f"\n[{n}/{total}] {titulo}")


def certificar(hu_id: str, modo_test: bool = False) -> dict:
    sufijo = "_TEST" if modo_test else ""
    total = 8
    print("\n" + "=" * 70)
    print(f"   CERTIFICACION QA AUTOMATICA - HU{hu_id}" + ("  [MODO TEST]" if modo_test else ""))
    print("=" * 70)

    cli = AzureDevOpsClient()

    # 1. Consultar HU + Test Cases + analizar bugs vinculados
    _paso(1, total, "Consultando HU, Test Cases y bugs en Azure DevOps...")
    hu = cli.get_hu_completa(hu_id)
    cerrados = filtrar_cerrados(hu["test_cases"])
    print(f"  {hu['title'][:55]}")
    print(f"  Modulo: {hu['modulo_balu']} | TCs: {len(hu['test_cases'])} totales -> "
          f"{len(cerrados)} cerrados")
    if not cerrados:
        print("  ERROR: No hay Test Cases cerrados; no se puede certificar.")
        return {"ok": False, "motivo": "sin_tcs_cerrados", "hu": hu_id}

    info_por_tc, bugs_abiertos = analizar_bugs(cli, cerrados)
    n_fallidos = sum(1 for v in info_por_tc.values() if v["failed"])
    print(f"  Casos con bug relacionado: {n_fallidos}")

    # Si hay bugs ABIERTOS, la HU no esta lista: no se genera la certificacion.
    if bugs_abiertos:
        print("\n  ERROR: Hay bugs ABIERTOS (sin cerrar) relacionados. La HU no esta")
        print("         lista para certificar. Bugs pendientes:")
        for tc_id, b in bugs_abiertos:
            print(f"           - TC {tc_id} -> BUG {b['id']} [{b['estado']}] {b['title'][:50]}")
        return {"ok": False, "motivo": "bugs_abiertos", "hu": hu_id,
                "bugs_abiertos": [(t, b["id"]) for t, b in bugs_abiertos]}

    # 2. Descargar evidencias (de cada TC y, en los fallidos, de su bug)
    _paso(2, total, "Descargando evidencias (Attachments + Discussion)...")
    em = EvidenceManager(cli)
    base_local = Path(EVIDENCIAS_ROOT) / f"Evidencias HU{hu_id}"
    total_adj = total_img = 0
    evidencia_counts = {}
    comentarios_txt = {}
    for tc in cerrados:
        tc_id = str(tc["id"])
        r = em.descargar_evidencias_tc(tc["id"], tc["title"], base_local)
        total_adj += r["attachments"]
        total_img += r["imagenes_discussion"]
        evidencia_counts[tc_id] = r["attachments"] + r["imagenes_discussion"]
        comentarios_txt[tc_id] = r.get("comentario_texto", "")
        detalle = f"    TC {tc['id']}: {r['attachments']} adj + {r['imagenes_discussion']} img"
        # Evidencia de TODOS los bug(s) del caso fallido, reunida en una sola
        # carpeta '{tc_id}_BUG' (el primero limpia, los siguientes acumulan).
        for i, bug in enumerate(info_por_tc[tc_id]["bugs"]):
            rb = em.descargar_evidencias_tc(
                bug["id"], bug["title"], base_local,
                nombre_carpeta=nombre_carpeta_bug(tc_id), limpiar=(i == 0))
            detalle += (f" | BUG {bug['id']}: {rb['attachments']} adj + "
                        f"{rb['imagenes_discussion']} img")
        print(detalle)
    print(f"  Local: {base_local}")

    # 2b. Fusionar videos largos del buzon en el staging (TC o Bug, si los hay)
    videos_por_tc, videos_por_bug = fusionar_videos_en_staging(
        hu_id, base_local, cerrados, info_por_tc)
    if videos_por_tc or videos_por_bug:
        n_tc = sum(len(v) for v in videos_por_tc.values())
        n_bug = sum(len(v["nombres"]) for v in videos_por_bug.values())
        msg = f"  Videos largos del buzon: {n_tc} en {len(videos_por_tc)} TC(s)"
        if videos_por_bug:
            msg += f" + {n_bug} en {len(videos_por_bug)} bug(s)"
        print(msg)

    # 3. Subir evidencias a Drive
    _paso(3, total, "Subiendo evidencias a Google Drive...")
    hu_drive = dict(hu)
    hu_drive["id"] = f"{hu_id}{sufijo}"
    up = DriveUploader()
    res = up.subir_evidencias_hu(hu_drive, base_local)
    links = res["links_por_carpeta"]

    # 3b. Publicar en Azure el link de Drive de cada video largo (Discussion)
    if videos_por_tc or videos_por_bug:
        print("  Publicando links de video en el Discussion de Azure...")
        comentar_videos_en_azure(cli, videos_por_tc, videos_por_bug,
                                 res["links_archivos_por_tc"], modo_test=modo_test)

    # 4. Generar Excel de certificacion (2 secciones: Resultado + Re ejecucion)
    _paso(4, total, "Generando Excel de certificacion...")
    secciones = construir_secciones(cerrados, info_por_tc, evidencia_counts,
                                    comentarios_txt, links)
    rgen = generar(hu_id, cli=cli, hu=hu, cerrados=cerrados, secciones=secciones)
    if not rgen.get("ok"):
        return rgen
    xlsx = Path(rgen["archivo"])

    # 5. (los links de evidencia ya se escribieron al generar el Excel)
    _paso(5, total, "Links de evidencia escritos en el Excel...")
    urls = rgen["urls"]
    print(f"  Links escritos: {len(urls)}")

    # 6. Exportar a PDF
    _paso(6, total, "Exportando a PDF...")
    pdf = xlsx.with_suffix(".pdf")
    ok, msg = cpdf.convertir_excel_a_pdf(str(xlsx), str(pdf))
    if not ok:
        print(f"  ERROR al generar PDF: {msg}")
        return {"ok": False, "motivo": "error_pdf", "hu": hu_id}

    # 7. Inyectar hipervinculos en el PDF y subir SOLO el PDF
    _paso(7, total, "Inyectando hipervinculos en el PDF y subiendo...")
    inyectados = inyectar_hipervinculos_pdf(pdf, urls)
    print(f"  Hipervinculos en PDF: {inyectados}")
    certs_id = up.carpeta_certificaciones(hu["modulo_balu"])
    nombre_pdf = f"Certificacion_QA_HU{hu_id}{sufijo}.pdf"
    r_pdf = up.d.subir_archivo(pdf, certs_id, nombre=nombre_pdf)
    pdf_link = r_pdf.get("webViewLink")

    # 8. Trazabilidad
    _paso(8, total, "Registrando trazabilidad...")
    registro = {
        "hu": hu_id,
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "modulo": hu["modulo_balu"],
        "tcs_totales": len(hu["test_cases"]),
        "tcs_certificados": len(cerrados),
        "tcs_con_bug": n_fallidos,
        "evidencias_attachments": total_adj,
        "evidencias_discussion": total_img,
        "carpeta_evidencias_drive": res["hu_folder"],
        "pdf_drive": pdf_link,
        "xlsx_local": str(xlsx),
        "pdf_local": str(pdf),
        "modo_test": modo_test,
    }
    REGISTRO_TRAZABILIDAD.parent.mkdir(parents=True, exist_ok=True)
    with open(REGISTRO_TRAZABILIDAD, "a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")

    # Resumen
    print("\n" + "=" * 70)
    print(f"   CERTIFICACION HU{hu_id} COMPLETADA")
    print("=" * 70)
    print(f"  Test Cases certificados : {len(cerrados)} ({n_fallidos} con bug -> re ejecucion)")
    print(f"  Evidencias subidas      : {total_adj} adj + {total_img} img")
    print(f"  Carpeta evidencias Drive: {res['hu_folder']}")
    print(f"  PDF en Drive            : {pdf_link}")
    print(f"  Local (xlsx + pdf)      : {xlsx.parent}")
    print(f"  Trazabilidad            : {REGISTRO_TRAZABILIDAD}")
    registro["ok"] = True
    return registro


def main():
    parser = argparse.ArgumentParser(description="Certificacion QA automatica de una HU.")
    parser.add_argument("hu", help="ID de la Historia de Usuario (ej: 322237)")
    parser.add_argument("--test", action="store_true",
                        help="Modo prueba: nombres con sufijo _TEST en Drive")
    args = parser.parse_args()

    if not str(args.hu).isdigit():
        print("ERROR: el ID de la HU debe ser numerico.")
        sys.exit(1)

    try:
        r = certificar(args.hu, modo_test=args.test)
        sys.exit(0 if r.get("ok") else 1)
    except Exception as e:
        print(f"\nERROR inesperado: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
