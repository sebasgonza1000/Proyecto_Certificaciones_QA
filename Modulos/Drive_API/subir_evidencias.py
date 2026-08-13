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
import unicodedata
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

DOCS_CERT = "Documentos de Certificación"
SUBCARPETA_EVIDENCIAS = "Evidencias"
SUBCARPETA_CERTS = "Certificaciones"


def _normalizar(nombre: str) -> str:
    """minusculas y sin tildes, para comparar nombres de carpeta sin que un
    acento faltante (p.ej. 'Certificacion' vs 'Certificación') cree una
    carpeta duplicada en Drive."""
    sin_tildes = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    return sin_tildes.strip().lower()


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
        # Busqueda tolerante a tildes: en Drive coexisten "Documentos de
        # Certificacion" y "Documentos de Certificación" segun el modulo; una
        # comparacion exacta por nombre crea una carpeta duplicada.
        objetivo = _normalizar(DOCS_CERT)
        for carpeta in self.d.listar(modulo_id, solo_carpetas=True):
            if _normalizar(carpeta["name"]) == objetivo:
                return carpeta["id"]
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
        Sube TODAS las subcarpetas de evidencia de la HU (una por Test Case y,
        cuando aplica, una por Bug: '{tc_id}_BUG{bug_id}').

        `hu` es el dict de AzureClient.get_hu_completa (usa id, modulo_balu).
        `base_local` es la carpeta 'Evidencias HU{id}' generada por EvidenceManager.

        Devuelve la url de la carpeta de HU, {nombre_carpeta: url_carpeta} y, por
        carpeta, el link directo de cada archivo subido {nombre_carpeta: {archivo: url}}
        (esto ultimo se usa para enlazar el video largo en el Discussion de Azure;
        las carpetas de TC siguen nombradas con el id del caso, asi que sigue
        funcionando igual).
        """
        base_local = Path(base_local)
        hu_folder_id = self.carpeta_evidencias_hu(hu["modulo_balu"], hu["id"])
        print(f"  Carpeta HU en Drive: {self.d.link_carpeta(hu_folder_id)}")

        links_por_carpeta = {}
        links_archivos_por_carpeta = {}

        carpetas = sorted([d for d in base_local.iterdir() if d.is_dir()],
                          key=lambda p: p.name)
        for carpeta_local in carpetas:
            nombre = carpeta_local.name
            archivos = [f for f in carpeta_local.iterdir() if f.is_file()]
            if not archivos:
                continue

            cp_id = self.d.crear_carpeta(nombre, hu_folder_id)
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
            links_por_carpeta[nombre] = self.d.link_carpeta(cp_id)
            links_archivos_por_carpeta[nombre] = archivos_links
            print(f"    {nombre}: {n_subidos} subidos"
                  + (f", {n_omitidos} ya existian" if n_omitidos else "")
                  + f" -> {self.d.link_carpeta(cp_id)}")

        return {"hu_folder": self.d.link_carpeta(hu_folder_id),
                "links_por_carpeta": links_por_carpeta,
                "links_archivos_por_carpeta": links_archivos_por_carpeta,
                # Alias de compatibilidad (videos largos usan estos nombres;
                # las carpetas de TC estan nombradas con el id del caso):
                "links_por_tc": links_por_carpeta,
                "links_archivos_por_tc": links_archivos_por_carpeta}

    def links_evidencias_hu(self, hu) -> dict:
        """Recupera los links de Drive de la evidencia YA subida, sin re-subir.

        Sirve para REANUDAR la certificacion cuando las evidencias ya estan en
        Drive pero falto generar/subir el PDF. Resuelve la carpeta 'Evidencias
        HU{id}' y devuelve el link de cada subcarpeta con archivos: tanto las de
        Test Case (nombradas con el id del caso) como las de Bug ('{tc_id}_BUG'),
        para que la certificacion regenerada tenga la misma evidencia (incluida
        la de los casos fallidos) que una corrida normal.

        Devuelve {hu_folder, links_por_tc, total_archivos}.
        """
        hu_folder_id = self.carpeta_evidencias_hu(hu["modulo_balu"], hu["id"])
        subcarpetas = {f["name"]: f for f in self.d.listar(hu_folder_id, solo_carpetas=True)}

        links_por_tc = {}
        total_archivos = 0
        for nombre, info in subcarpetas.items():
            archivos = [a for a in self.d.listar(info["id"])
                        if a.get("mimeType") != "application/vnd.google-apps.folder"]
            if not archivos:
                continue
            links_por_tc[nombre] = self.d.link_carpeta(info["id"])
            total_archivos += len(archivos)
            print(f"    {nombre}: {len(archivos)} archivos en Drive -> "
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


import re as _re

_ID_CASO = _re.compile(r"^\d{4,8}$")   # los IDs de caso son numeros de 4-8 digitos


def inyectar_hipervinculos_pdf(ruta_pdf, urls_en_orden, texto=TEXTO_LINK) -> int:
    """
    Inyecta enlaces clickables en el PDF sobre el texto 'Ver evidencia'.

    Necesario porque Excel (ExportAsFixedFormat) NO exporta los hipervinculos de
    celda al PDF en esta version. Se localiza el texto con pdfplumber y se agrega
    una anotacion /Link con pypdf.

    `urls_en_orden` es una lista de {"id": <id_caso>, "url": <link>} en el mismo
    orden (arriba->abajo) en que aparecen las filas en el Excel.

    BLINDAJE (F1): por cada region 'Ver evidencia' se detecta el ID del caso en
    esa misma fila del PDF y se enlaza la url de ESE id. Si no hay url para el id
    de la fila, NO se inyecta ese enlace y se avisa: preferimos un enlace faltante
    y visible antes que uno equivocado.

    El emparejamiento es POR ID, no por posicion. Emparejar por posicion (zip)
    fallaba cuando el PDF no exponia el mismo numero de celdas que urls habia:
    el desfase arrancaba en la primera fila y se omitian TODOS los enlaces. Pasaba
    con las HU con muchos bugs, porque el mismo id aparece en la seccion Resultado
    y otra vez en Re ejecucion (HU434575: 31 urls, 26 celdas, 0 inyectados).
    Cuando un id se repite, sus urls se consumen en orden (FIFO), que es el mismo
    en que se escribieron las filas del Excel.
    """
    if not urls_en_orden:
        return 0

    import os
    import pdfplumber
    from pypdf import PdfReader, PdfWriter
    from pypdf.annotations import Link

    # Compatibilidad: aceptar tanto [{"id","url"}] como una lista de urls sueltas.
    esperados = []
    for item in urls_en_orden:
        if isinstance(item, dict):
            esperados.append((str(item.get("id", "")), item["url"]))
        else:
            esperados.append((None, item))

    palabras = texto.split()
    ultima, primera = palabras[-1], palabras[0]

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
                    # ID del caso en la misma fila: token numerico mas a la izquierda.
                    fila_ids = [v for v in words
                                if abs(v["top"] - fila_top) < 4 and _ID_CASO.match(v["text"])]
                    fila_ids.sort(key=lambda v: v["x0"])
                    id_fila = fila_ids[0]["text"] if fila_ids else None
                    regiones.append({"pnum": pnum, "x0": x0, "x1": w["x1"],
                                     "top": top, "bottom": bottom, "H": page.height,
                                     "id": id_fila})

    regiones.sort(key=lambda r: (r["pnum"], r["top"]))  # pagina, luego arriba->abajo

    if len(regiones) != len(esperados):
        print(f"  [AVISO] El PDF tiene {len(regiones)} celdas 'Ver evidencia' pero se "
              f"esperaban {len(esperados)} enlaces. Se enlazan solo las filas cuyo "
              f"ID coincide (para no enlazar evidencia equivocada).")

    reader = PdfReader(str(ruta_pdf))
    writer = PdfWriter()
    writer.append(reader)

    # Una cola de urls por cada id de caso: si un id se repite (aparece en la
    # seccion Resultado y otra vez en Re ejecucion), sus urls se consumen en el
    # mismo orden en que se escribieron las filas del Excel.
    from collections import defaultdict, deque
    hay_ids = any(id_esp for id_esp, _ in esperados)
    pendientes = defaultdict(deque)
    for id_esp, url in esperados:
        pendientes[id_esp].append(url)

    def _siguiente_url(reg):
        """URL que corresponde a esta fila, o None si no se puede determinar."""
        if not hay_ids:
            # Compatibilidad: lista de urls sueltas -> se respeta el orden.
            cola = pendientes[None]
            return cola.popleft() if cola else None
        if not reg["id"]:
            print("  [AVISO] No se pudo leer el ID de una fila 'Ver evidencia'; "
                  "se omite ese enlace por seguridad.")
            return None
        cola = pendientes.get(reg["id"])
        if not cola:
            print(f"  [AVISO] La fila con ID {reg['id']} no tiene evidencia pendiente "
                  f"para ese caso; se omite ese enlace por seguridad.")
            return None
        return cola.popleft()

    inyectados = omitidos = 0
    for reg in regiones:
        url = _siguiente_url(reg)
        if url is None:
            omitidos += 1
            continue
        rect = (reg["x0"] - 2, reg["H"] - reg["bottom"] - 2,
                reg["x1"] + 2, reg["H"] - reg["top"] + 2)
        writer.add_annotation(page_number=reg["pnum"], annotation=Link(rect=rect, url=url))
        inyectados += 1

    sobrantes = sum(len(c) for c in pendientes.values())
    if sobrantes:
        print(f"  [AVISO] {sobrantes} evidencia(s) del Excel sin celda 'Ver evidencia' "
              f"localizable en el PDF; ese enlace no quedo clickable.")

    tmp = str(ruta_pdf) + ".tmp"
    with open(tmp, "wb") as f:
        writer.write(f)
    os.replace(tmp, str(ruta_pdf))
    if omitidos:
        print(f"  [AVISO] {omitidos} enlace(s) omitido(s) por no poder verificar la fila.")
    return inyectados
