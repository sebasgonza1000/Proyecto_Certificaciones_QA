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
import time
import argparse
import threading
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

from config_paths import EVIDENCIAS_ROOT, DATA_ROOT, LOG_CERTIFICACION
from azure_client import AzureDevOpsClient
from evidencias import EvidenceManager
from generar_certificacion import generar, filtrar_cerrados
from subir_evidencias import DriveUploader, escribir_links_en_excel, inyectar_hipervinculos_pdf
from videos_largos import fusionar_videos_en_staging, comentar_videos_en_azure
import convertir_a_pdf as cpdf

REGISTRO_TRAZABILIDAD = DATA_ROOT / "trazabilidad_certificaciones.jsonl"


class _Log:
    """Log simple a archivo + consola, con timestamp y nivel.

    Cada corrida queda registrada en LOG_CERTIFICACION: paso a paso, los avisos
    de 'sigue corriendo' (heartbeat) y el estado final (OK / ERROR). Asi, si el
    proceso se vuelve a quedar pegado, el log muestra en que paso fue y a que hora
    se emitio el ultimo latido.
    """

    def __init__(self, ruta=LOG_CERTIFICACION):
        self.ruta = Path(ruta)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._f = open(self.ruta, "a", encoding="utf-8")

    def _escribir(self, nivel, msg, consola=True):
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            self._f.write(f"[{ts}] [{nivel:5}] {msg}\n")
            self._f.flush()
        if consola:
            print(msg)

    def info(self, msg, consola=True):
        self._escribir("INFO", msg, consola)

    def error(self, msg, consola=True):
        self._escribir("ERROR", msg, consola)

    def cerrar(self):
        try:
            self._f.close()
        except Exception:
            pass


class _Heartbeat:
    """Avisa periodicamente al log que un paso largo SIGUE corriendo.

    Uso:
        with _Heartbeat(log, "Exportando a PDF"):
            ...paso largo...
    Cada `intervalo` segundos escribe '... sigue corriendo (Ns)'. Si el paso se
    cuelga, el ultimo latido marca hasta cuando estuvo vivo el proceso.
    """

    def __init__(self, log: "_Log", etiqueta: str, intervalo: int = 15):
        self.log = log
        self.etiqueta = etiqueta
        self.intervalo = intervalo
        self._stop = threading.Event()
        self._hilo = threading.Thread(target=self._latir, daemon=True)
        self._t0 = None

    def _latir(self):
        while not self._stop.wait(self.intervalo):
            transcurrido = int(time.monotonic() - self._t0)
            self.log.info(f"    ... {self.etiqueta}: sigue corriendo ({transcurrido}s)",
                          consola=False)

    def __enter__(self):
        self._t0 = time.monotonic()
        self._hilo.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        return False


def _registrar_trazabilidad(registro: dict):
    """Escribe el registro de trazabilidad SIN duplicar la HU.

    Si ya existe un registro para la misma HU y mismo modo (test/oficial), se
    reemplaza por el nuevo en vez de agregar una linea extra. Asi recertificar la
    misma HU deja un unico registro actualizado.
    """
    ruta = REGISTRO_TRAZABILIDAD
    ruta.parent.mkdir(parents=True, exist_ok=True)

    previos = []
    if ruta.exists():
        with open(ruta, encoding="utf-8") as f:
            for linea in f:
                linea = linea.strip()
                if not linea:
                    continue
                try:
                    r = json.loads(linea)
                except json.JSONDecodeError:
                    continue  # ignora lineas corruptas en vez de romper
                mismo = (str(r.get("hu")) == str(registro["hu"])
                         and bool(r.get("modo_test")) == bool(registro["modo_test"]))
                if mismo:
                    continue  # descarta el registro anterior de esta HU
                previos.append(r)

    previos.append(registro)
    with open(ruta, "w", encoding="utf-8") as f:
        for r in previos:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _paso(n, total, titulo, log: "_Log" = None):
    linea = f"\n[{n}/{total}] {titulo}"
    if log:
        log.info(linea)
    else:
        print(linea)


def certificar(hu_id: str, modo_test: bool = False, log: "_Log" = None,
               reanudar: bool = False) -> dict:
    log = log or _Log()
    sufijo = "_TEST" if modo_test else ""
    total = 8
    log.info("\n" + "=" * 70)
    log.info(f"   CERTIFICACION QA AUTOMATICA - HU{hu_id}"
             + ("  [MODO TEST]" if modo_test else ""))
    log.info("=" * 70)

    cli = AzureDevOpsClient()

    # 1. Consultar HU + Test Cases
    _paso(1, total, "Consultando HU y Test Cases en Azure DevOps...", log)
    hu = cli.get_hu_completa(hu_id)
    cerrados = filtrar_cerrados(hu["test_cases"])
    log.info(f"  {hu['title'][:55]}")
    log.info(f"  Modulo: {hu['modulo_balu']} | TCs: {len(hu['test_cases'])} totales -> "
             f"{len(cerrados)} cerrados")
    if not cerrados:
        log.error("  ERROR: No hay Test Cases cerrados; no se puede certificar.")
        return {"ok": False, "motivo": "sin_tcs_cerrados", "hu": hu_id}

    hu_drive = dict(hu)
    hu_drive["test_cases"] = cerrados
    hu_drive["id"] = f"{hu_id}{sufijo}"
    base_local = Path(EVIDENCIAS_ROOT) / f"Evidencias HU{hu_id}"
    up = DriveUploader()

    if reanudar:
        # MODO REANUDAR: las evidencias ya estan en Drive (la corrida anterior se
        # quedo pegada al exportar el PDF). No se vuelve a descargar de Azure ni a
        # subir nada; solo se recuperan los links de lo ya subido.
        _paso(2, total, "[REANUDAR] Recuperando links de evidencias ya subidas a Drive...", log)
        res = up.links_evidencias_hu(hu_drive)
        links = res["links_por_tc"]
        total_adj = res["total_archivos"]
        total_img = 0
        if not links:
            log.error("  ERROR: no se encontraron evidencias en Drive para reanudar. "
                      "Corre la certificacion normal (sin --reanudar).")
            return {"ok": False, "motivo": "sin_evidencias_drive", "hu": hu_id}
        log.info(f"  Links recuperados: {len(links)} TC(s), {total_adj} archivos en Drive")
    else:
        # 2. Descargar evidencias de los TCs cerrados
        _paso(2, total, "Descargando evidencias (Attachments + Discussion)...", log)
        em = EvidenceManager(cli)
        total_adj = total_img = 0
        for tc in cerrados:
            r = em.descargar_evidencias_tc(tc["id"], tc["title"], base_local)
            total_adj += r["attachments"]
            total_img += r["imagenes_discussion"]
            log.info(f"    TC {tc['id']}: {r['attachments']} adj + {r['imagenes_discussion']} img")
        log.info(f"  Local: {base_local}")

        # 2b. Fusionar videos largos del buzon en el staging (si los hay)
        videos_por_tc = fusionar_videos_en_staging(hu_id, base_local, cerrados)
        if videos_por_tc:
            log.info(f"  Videos largos del buzon: {sum(len(v) for v in videos_por_tc.values())} "
                     f"en {len(videos_por_tc)} TC(s)")

        # 3. Subir evidencias a Drive
        _paso(3, total, "Subiendo evidencias a Google Drive...", log)
        res = up.subir_evidencias_hu(hu_drive, base_local)
        links = res["links_por_tc"]

        # 3b. Publicar en Azure el link de Drive de cada video largo (Discussion)
        if videos_por_tc:
            log.info("  Publicando links de video en el Discussion de Azure...")
            comentar_videos_en_azure(cli, videos_por_tc, res["links_archivos_por_tc"],
                                     modo_test=modo_test)

    # 4. Generar Excel de certificacion
    _paso(4, total, "Generando Excel de certificacion...", log)
    rgen = generar(hu_id, cli=cli, hu=hu)
    if not rgen.get("ok"):
        return rgen
    xlsx = Path(rgen["archivo"])

    # 5. Escribir links de Drive en el Excel
    _paso(5, total, "Escribiendo links de evidencia en el Excel...", log)
    n_links, urls = escribir_links_en_excel(xlsx, links)
    log.info(f"  Links escritos: {n_links}")

    # 6. Exportar a PDF (con timeout + heartbeat: si Excel se cuelga, no se queda
    #    pegado para siempre; el log avisa cada 15s que sigue corriendo).
    _paso(6, total, "Exportando a PDF...", log)
    pdf = xlsx.with_suffix(".pdf")
    with _Heartbeat(log, "Exportando a PDF"):
        ok, msg = cpdf.convertir_excel_a_pdf_timeout(str(xlsx), str(pdf), timeout=240)
    if not ok:
        log.error(f"  ERROR al generar PDF: {msg}")
        return {"ok": False, "motivo": "error_pdf", "hu": hu_id, "detalle": msg}

    # 7. Inyectar hipervinculos en el PDF y subir SOLO el PDF
    _paso(7, total, "Inyectando hipervinculos en el PDF y subiendo...", log)
    inyectados = inyectar_hipervinculos_pdf(pdf, urls)
    log.info(f"  Hipervinculos en PDF: {inyectados}")
    certs_id = up.carpeta_certificaciones(hu["modulo_balu"])
    nombre_pdf = f"Certificacion_QA_HU{hu_id}{sufijo}.pdf"
    # Evitar PDF duplicado al recertificar: Drive no reemplaza por nombre, crea
    # una copia nueva. Mandamos a la papelera el/los PDF anteriores con el mismo
    # nombre antes de subir el nuevo (papelera, no borrado definitivo).
    previos = [f for f in up.d.listar(certs_id) if f["name"] == nombre_pdf]
    for p in previos:
        try:
            up.d.enviar_a_papelera(p["id"])
            log.info(f"  PDF anterior enviado a la papelera: {nombre_pdf} ({p['id']})")
        except Exception as e:  # noqa: BLE001 - no abortar si no se pudo trashear
            log.error(f"  No se pudo enviar a la papelera el PDF anterior {p['id']}: {e}")
    r_pdf = up.d.subir_archivo(pdf, certs_id, nombre=nombre_pdf)
    pdf_link = r_pdf.get("webViewLink")

    # 8. Trazabilidad (sin duplicar la HU: actualiza el registro si ya existia)
    _paso(8, total, "Registrando trazabilidad...", log)
    registro = {
        "hu": hu_id,
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "modulo": hu["modulo_balu"],
        "tcs_totales": len(hu["test_cases"]),
        "tcs_certificados": len(cerrados),
        "evidencias_attachments": total_adj,
        "evidencias_discussion": total_img,
        "carpeta_evidencias_drive": res["hu_folder"],
        "pdf_drive": pdf_link,
        "xlsx_local": str(xlsx),
        "pdf_local": str(pdf),
        "modo_test": modo_test,
        "reanudado": reanudar,
    }
    _registrar_trazabilidad(registro)

    # Resumen
    log.info("\n" + "=" * 70)
    log.info(f"   CERTIFICACION HU{hu_id} COMPLETADA")
    log.info("=" * 70)
    log.info(f"  Test Cases certificados : {len(cerrados)}")
    log.info(f"  Evidencias subidas      : {total_adj} adj + {total_img} img")
    log.info(f"  Carpeta evidencias Drive: {res['hu_folder']}")
    log.info(f"  PDF en Drive            : {pdf_link}")
    log.info(f"  Local (xlsx + pdf)      : {xlsx.parent}")
    log.info(f"  Trazabilidad            : {REGISTRO_TRAZABILIDAD}")
    registro["ok"] = True
    return registro


def main():
    parser = argparse.ArgumentParser(description="Certificacion QA automatica de una HU.")
    parser.add_argument("hu", help="ID de la Historia de Usuario (ej: 322237)")
    parser.add_argument("--test", action="store_true",
                        help="Modo prueba: nombres con sufijo _TEST en Drive")
    parser.add_argument("--reanudar", action="store_true",
                        help="Reanudar: las evidencias ya estan en Drive; salta la "
                             "descarga/subida y solo genera el Excel, el PDF y lo sube.")
    args = parser.parse_args()

    if not str(args.hu).isdigit():
        print("ERROR: el ID de la HU debe ser numerico.")
        sys.exit(1)

    log = _Log()
    log.info(f"\n########## INICIO certificacion HU{args.hu}"
             + ("  [MODO TEST]" if args.test else "")
             + ("  [REANUDAR]" if args.reanudar else "") + " ##########")
    log.info(f"Log de esta corrida: {log.ruta}")
    try:
        r = certificar(args.hu, modo_test=args.test, log=log, reanudar=args.reanudar)
        if r.get("ok"):
            log.info(f"########## FIN OK  - HU{args.hu} certificada correctamente ##########")
            sys.exit(0)
        motivo = r.get("motivo", "desconocido")
        detalle = r.get("detalle", "")
        log.error(f"########## FIN ERROR - HU{args.hu} no se certifico "
                  f"(motivo: {motivo}{'; ' + detalle if detalle else ''}) ##########")
        sys.exit(1)
    except Exception as e:
        import traceback
        log.error(f"\nERROR inesperado: {e}", consola=True)
        log.error(traceback.format_exc(), consola=True)
        log.error(f"########## FIN ERROR - HU{args.hu} fallo por excepcion ##########")
        sys.exit(1)
    finally:
        log.cerrar()


if __name__ == "__main__":
    main()
