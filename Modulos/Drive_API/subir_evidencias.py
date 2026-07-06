"""
subir_evidencias.py
Sube las evidencias locales de una HU a Google Drive y devuelve los links de
cada carpeta de Test Case, para luego escribirlos en el Excel de certificacion
(Fase 4).

Estructura que respeta/crea en Drive (segun la convencion existente):
  {Modulo}/Documentos de Certificacion/Evidencias/Evidencias HU{id}/{titulo_TC}/
  {Modulo}/Documentos de Certificacion/Certificaciones/   (para los PDF)

Convencion estandarizada (los nombres historicos eran inconsistentes):
  - Carpeta de HU:  "Evidencias HU{id}"
  - Carpeta de TC:  el titulo del Test Case (CP_HU..._Nombre)
  - PDF de cert:    "Certificacion_QA_HU{id}.pdf"
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from drive_client import DriveClient

# Custom.ModuloBalu -> nombre de carpeta en Drive
def carpeta_drive_modulo(modulo_balu: str) -> str:
    m = (modulo_balu or "").lower()
    if "recaudo" in m or "cartera" in m:
        return "Recaudo y Cartera"
    if "afiliaci" in m or "novedades" in m:
        return "Afiliaciones y Novedades"
    return "Transversales"

DOCS_CERT = "Documentos de Certificacion"
SUBCARPETA_EVIDENCIAS = "Evidencias"
SUBCARPETA_CERTS = "Certificaciones"


class DriveUploader:
    def __init__(self, drive: DriveClient = None):
        self.d = drive or DriveClient()

    # ------------------------------------------------------------------
    # Resolucion de rutas en Drive (crea lo que falte)
    # ------------------------------------------------------------------
    def _modulo_id(self, modulo_balu: str) -> str:
        nombre = carpeta_drive_modulo(modulo_balu)
        fid = self.d.buscar_carpeta(nombre, self.d.qa_root)
        if not fid:
            raise RuntimeError(f"No existe la carpeta de modulo '{nombre}' en el Drive QA.")
        return fid

    def _docs_id(self, modulo_id: str) -> str:
        return self.d.crear_carpeta(DOCS_CERT, modulo_id)

    def carpeta_evidencias_hu(self, modulo_balu: str, hu_id) -> str:
        docs = self._docs_id(self._modulo_id(modulo_balu))
        ev_parent = self.d.crear_carpeta(SUBCARPETA_EVIDENCIAS, docs)
        return self.d.crear_carpeta(f"Evidencias HU{hu_id}", ev_parent)

    def carpeta_certificaciones(self, modulo_balu: str) -> str:
        docs = self._docs_id(self._modulo_id(modulo_balu))
        return self.d.crear_carpeta(SUBCARPETA_CERTS, docs)

    # ------------------------------------------------------------------
    # Subida
    # ------------------------------------------------------------------
    def subir_evidencias_hu(self, hu, base_local: Path) -> dict:
        """
        Sube las evidencias locales de cada Test Case.
        `hu` es el dict de AzureClient.get_hu_completa (usa id, modulo_balu, test_cases).
        `base_local` es la carpeta 'Evidencias HU{id}' generada por EvidenceManager.

        Devuelve la url de la carpeta de HU, {tc_id: url_carpeta_cp} y, por TC,
        el link directo de cada archivo subido {tc_id: {nombre_archivo: url}}
        (este ultimo se usa para enlazar el video largo en el Discussion de Azure).
        """
        base_local = Path(base_local)
        hu_folder_id = self.carpeta_evidencias_hu(hu["modulo_balu"], hu["id"])
        print(f"  Carpeta HU en Drive: {self.d.link_carpeta(hu_folder_id)}")

        links_por_tc = {}
        links_archivos_por_tc = {}
        from evidencias import limpiar_nombre  # reutiliza el sanitizador

        for tc in hu["test_cases"]:
            # La carpeta local y la de Drive se nombran con el ID del caso
            carpeta_local = base_local / limpiar_nombre(str(tc["id"]))
            if not carpeta_local.is_dir():
                continue
            archivos = [f for f in carpeta_local.iterdir() if f.is_file()]
            if not archivos:
                continue

            cp_id = self.d.crear_carpeta(str(tc["id"]), hu_folder_id)
            # Archivos ya presentes en la carpeta de Drive (para no duplicar al
            # recertificar: Drive no reemplaza por nombre, crea una copia nueva).
            existentes = {f["name"]: f for f in self.d.listar(cp_id)}
            archivos_links = {}
            n_subidos = n_omitidos = 0
            for archivo in archivos:
                ya = existentes.get(archivo.name)
                if ya:
                    archivos_links[archivo.name] = (
                        ya.get("webViewLink")
                        or f"https://drive.google.com/file/d/{ya['id']}/view")
                    n_omitidos += 1
                    continue
                info = self.d.subir_archivo(archivo, cp_id)
                archivos_links[archivo.name] = info.get("webViewLink")
                n_subidos += 1
            links_por_tc[str(tc["id"])] = self.d.link_carpeta(cp_id)
            links_archivos_por_tc[str(tc["id"])] = archivos_links
            print(f"    TC {tc['id']}: {n_subidos} subidos"
                  + (f", {n_omitidos} ya existian" if n_omitidos else "")
                  + f" -> {self.d.link_carpeta(cp_id)}")

        return {"hu_folder": self.d.link_carpeta(hu_folder_id),
                "links_por_tc": links_por_tc,
                "links_archivos_por_tc": links_archivos_por_tc}

    def links_evidencias_hu(self, hu) -> dict:
        """Recupera los links de Drive de la evidencia YA subida, sin re-subir.

        Sirve para REANUDAR la certificacion cuando las evidencias ya estan en
        Drive pero falto generar/subir el PDF. Resuelve la carpeta 'Evidencias
        HU{id}', y para cada Test Case con una subcarpeta (nombrada con el id del
        caso) que contenga archivos, devuelve el link de esa carpeta.

        Devuelve {hu_folder, links_por_tc, total_archivos}.
        """
        hu_folder_id = self.carpeta_evidencias_hu(hu["modulo_balu"], hu["id"])
        subcarpetas = {f["name"]: f for f in self.d.listar(hu_folder_id, solo_carpetas=True)}

        links_por_tc = {}
        total_archivos = 0
        for tc in hu["test_cases"]:
            info = subcarpetas.get(str(tc["id"]))
            if not info:
                continue
            archivos = [a for a in self.d.listar(info["id"])
                        if a.get("mimeType") != "application/vnd.google-apps.folder"]
            if not archivos:
                continue
            links_por_tc[str(tc["id"])] = self.d.link_carpeta(info["id"])
            total_archivos += len(archivos)
            print(f"    TC {tc['id']}: {len(archivos)} archivos en Drive -> "
                  f"{self.d.link_carpeta(info['id'])}")

        return {"hu_folder": self.d.link_carpeta(hu_folder_id),
                "links_por_tc": links_por_tc,
                "total_archivos": total_archivos}

    def subir_certificacion(self, modulo_balu, ruta_local) -> dict:
        """Sube el xlsx/pdf de certificacion a la carpeta Certificaciones del modulo."""
        certs_id = self.carpeta_certificaciones(modulo_balu)
        archivo = self.d.subir_archivo(ruta_local, certs_id)
        return {"id": archivo.get("id"), "link": archivo.get("webViewLink"),
                "carpeta_certs": self.d.link_carpeta(certs_id)}


TEXTO_LINK = "Ver evidencia"


def escribir_links_en_excel(ruta_excel, links_por_tc: dict, texto=TEXTO_LINK):
    """Escribe los links de Drive en la columna F del Excel (por TC id en columna C).

    Usa un texto corto clickable ('Ver evidencia') con el hipervinculo real, en
    lugar de pegar la URL larga.

    Devuelve (n_escritos, urls_en_orden) donde urls_en_orden son los links en el
    mismo orden (de arriba a abajo) en que aparecen en el Excel; ese orden se usa
    luego para inyectar los enlaces en el PDF.
    """
    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.load_workbook(str(ruta_excel))
    ws = wb.active
    urls_en_orden = []
    fila = 21
    while True:
        tc_id = ws.cell(row=fila, column=3).value
        if tc_id is None:
            break
        tc_str = str(tc_id).strip()
        if "." in tc_str and tc_str.replace(".", "").isdigit():
            tc_str = str(int(float(tc_str)))
        if len(tc_str) > 12 or "CONCLUSION" in tc_str.upper() or "CONCLUSIÓN" in tc_str.upper():
            break
        if tc_str in links_por_tc:
            celda = ws.cell(row=fila, column=6)  # Columna F (Evidencia)
            celda.value = texto
            celda.hyperlink = links_por_tc[tc_str]
            celda.font = Font(color="0563C1", underline="single")
            urls_en_orden.append(links_por_tc[tc_str])
        fila += 1
    wb.save(str(ruta_excel))
    return len(urls_en_orden), urls_en_orden


def inyectar_hipervinculos_pdf(ruta_pdf, urls_en_orden, texto=TEXTO_LINK) -> int:
    """
    Inyecta enlaces clickables en el PDF sobre el texto 'Ver evidencia'.

    Necesario porque Excel (ExportAsFixedFormat) NO exporta los hipervinculos de
    celda al PDF en esta version. Se localiza el texto con pdfplumber y se agrega
    una anotacion /Link con pypdf, en el mismo orden (arriba->abajo) que urls_en_orden.
    """
    if not urls_en_orden:
        return 0

    import os
    import pdfplumber
    from pypdf import PdfReader, PdfWriter
    from pypdf.annotations import Link

    palabras = texto.split()
    ultima = palabras[-1]
    primera = palabras[0]

    regiones = []
    with pdfplumber.open(str(ruta_pdf)) as pdf:
        for pnum, page in enumerate(pdf.pages):
            words = page.extract_words()
            for w in words:
                if w["text"] == ultima:
                    fila_top = w["top"]
                    ini = next((v for v in words if v["text"] == primera
                                and abs(v["top"] - fila_top) < 4 and v["x1"] <= w["x0"] + 2), None)
                    x0 = ini["x0"] if ini else w["x0"]
                    top = min(w["top"], ini["top"]) if ini else w["top"]
                    bottom = max(w["bottom"], ini["bottom"]) if ini else w["bottom"]
                    regiones.append((pnum, x0, w["x1"], top, bottom, page.height))

    regiones.sort(key=lambda r: (r[0], r[3]))  # pagina, luego de arriba a abajo

    reader = PdfReader(str(ruta_pdf))
    writer = PdfWriter()
    writer.append(reader)

    inyectados = 0
    for (pnum, x0, x1, top, bottom, H), url in zip(regiones, urls_en_orden):
        rect = (x0 - 2, H - bottom - 2, x1 + 2, H - top + 2)
        writer.add_annotation(page_number=pnum, annotation=Link(rect=rect, url=url))
        inyectados += 1

    tmp = str(ruta_pdf) + ".tmp"
    with open(tmp, "wb") as f:
        writer.write(f)
    os.replace(tmp, str(ruta_pdf))
    return inyectados
