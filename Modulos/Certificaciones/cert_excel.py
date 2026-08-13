"""
cert_excel.py
Utilidades COMPARTIDas para crear certificaciones QA con openpyxl (sin Excel COM).

Lo usan tanto el modo individual (crear_certificacion.py) como el masivo
(crear_certificacion_masivo.py) para no duplicar logica y garantizar que ambos
se comporten exactamente igual.

Estrategia:
- shutil copia el .xlsx de la plantilla byte a byte (preserva formatos, imagenes,
  estilos y celdas combinadas) sin necesidad de tener Excel instalado.
- openpyxl llena los campos de cabecera y duplica las filas de Test Cases
  respetando el formato de la fila plantilla (fila 21).
"""

import re
import time
import shutil
from copy import copy
from pathlib import Path


# Aprobador por defecto cuando la HU no trae uno en el CSV.
APROBADOR_DEFAULT = "Victor Alejandro Moreno Gonzalez"

# Fila de la plantilla donde empiezan los Test Cases.
FILA_PLANTILLA = 21


# ---------------------------------------------------------------------------
# Helpers de datos
# ---------------------------------------------------------------------------

def determinar_carpeta_modulo(modulo_balu: str) -> str:
    """Determina la carpeta destino (AyN / RyC / Transversal) segun el modulo Balu."""
    modulo_lower = modulo_balu.lower() if modulo_balu else ""
    if "recaudo" in modulo_lower or "cartera" in modulo_lower:
        return "RyC"
    elif "afiliaci" in modulo_lower or "novedades" in modulo_lower:
        return "AyN"
    else:
        return "Transversal"


def extraer_nombre(texto_completo: str) -> str:
    """Extrae solo el nombre (sin correo) de un texto como 'Nombre <correo>'."""
    if not texto_completo:
        return ""
    match = re.match(r'^([^<]+)', texto_completo)
    if match:
        return match.group(1).strip()
    return texto_completo.strip()


def extraer_nombre_aprobador(aprobador_completo: str) -> str:
    """Igual que extraer_nombre pero usa APROBADOR_DEFAULT si viene vacio."""
    nombre = extraer_nombre(aprobador_completo)
    return nombre if nombre else APROBADOR_DEFAULT


# ---------------------------------------------------------------------------
# Copia del formato (sin Excel COM)
# ---------------------------------------------------------------------------

def copiar_formato(origen: Path, destino: Path) -> bool:
    """
    Copia el archivo Excel de formato usando shutil (copia binaria directa).
    Preserva 100% del contenido: formatos, imagenes, estilos, celdas combinadas.
    No requiere Excel instalado.
    """
    origen = Path(origen)
    destino = Path(destino)

    if destino.exists():
        try:
            destino.unlink()
            time.sleep(0.3)  # Pausa breve para OneDrive/antivirus
        except Exception as e:
            print(f"  ADVERTENCIA: No se pudo eliminar archivo existente: {e}")

    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(origen), str(destino))
        return True
    except Exception as e:
        print(f"  ERROR al copiar archivo: {e}")
        return False


# ---------------------------------------------------------------------------
# Llenado de datos con openpyxl
# ---------------------------------------------------------------------------

def _copiar_estilo_celda(origen_celda, destino_celda):
    """Copia el estilo completo de una celda a otra (para duplicar filas de TC)."""
    if origen_celda.has_style:
        destino_celda.font = copy(origen_celda.font)
        destino_celda.border = copy(origen_celda.border)
        destino_celda.fill = copy(origen_celda.fill)
        destino_celda.number_format = origen_celda.number_format
        destino_celda.protection = copy(origen_celda.protection)
        destino_celda.alignment = copy(origen_celda.alignment)


def _copiar_fila(ws, fila_origen: int, fila_destino: int, max_col: int):
    """Copia valores, estilos y alto de una fila a otra (celdas ya desmergeadas)."""
    for col in range(1, max_col + 1):
        src = ws.cell(row=fila_origen, column=col)
        dst = ws.cell(row=fila_destino, column=col)
        dst.value = src.value
        _copiar_estilo_celda(src, dst)
    if fila_origen in ws.row_dimensions:
        ws.row_dimensions[fila_destino].height = ws.row_dimensions[fila_origen].height


def insertar_filas_tc(ws, fila_plantilla: int, n: int):
    """
    Inserta `n` filas extra inmediatamente debajo de la fila plantilla, replicando
    su formato, y desplaza hacia abajo todo lo que viene despues (incluidas las
    celdas combinadas multi-fila).

    Estrategia robusta frente a celdas combinadas (lo que rompia el enfoque
    anterior con "MergedCell object is read-only"):
      1. Foto de todos los merges y se DESMERGEA todo (celdas vuelven escribibles).
      2. Se desplazan las filas por debajo de la plantilla `n` posiciones.
      3. Se llenan las `n` filas nuevas como copia de la fila plantilla.
      4. Se reconstruyen los merges reclasificando segun su posicion:
         - por encima de la plantilla   -> se mantienen igual
         - dentro de la fila plantilla   -> se replican a cada fila nueva
         - que cruzan la fila plantilla   -> se extienden `n` filas
         - por debajo de la plantilla     -> se desplazan `n` filas
    """
    if n <= 0:
        return

    max_col = ws.max_column

    # 1. Foto de merges y desmergear todo
    originales = [(m.min_row, m.min_col, m.max_row, m.max_col)
                  for m in list(ws.merged_cells.ranges)]
    for m in list(ws.merged_cells.ranges):
        ws.unmerge_cells(str(m))

    max_row = ws.max_row

    # 2. Desplazar filas por debajo de la plantilla (de abajo hacia arriba)
    for r in range(max_row, fila_plantilla, -1):
        _copiar_fila(ws, r, r + n, max_col)

    # 3. Llenar las filas nuevas como copia de la fila plantilla
    for i in range(1, n + 1):
        _copiar_fila(ws, fila_plantilla, fila_plantilla + i, max_col)

    # 4. Reconstruir merges
    for (r1, c1, r2, c2) in originales:
        if r2 < fila_plantilla:
            ws.merge_cells(start_row=r1, start_column=c1, end_row=r2, end_column=c2)
        elif r1 == fila_plantilla and r2 == fila_plantilla:
            for i in range(0, n + 1):
                ws.merge_cells(start_row=fila_plantilla + i, start_column=c1,
                               end_row=fila_plantilla + i, end_column=c2)
        elif r1 > fila_plantilla:
            ws.merge_cells(start_row=r1 + n, start_column=c1,
                           end_row=r2 + n, end_column=c2)
        else:
            ws.merge_cells(start_row=r1, start_column=c1,
                           end_row=r2 + n, end_column=c2)


def _escribir_en_celda_o_merge(ws, cell_ref: str, valor):
    """
    Escribe un valor en una celda, incluso si forma parte de un rango combinado.
    openpyxl solo permite escribir en la celda superior-izquierda del merge.
    """
    from openpyxl.utils import coordinate_to_tuple
    row, col = coordinate_to_tuple(cell_ref)
    celda = ws.cell(row=row, column=col)

    # Si la celda es parte de un merge, buscar la celda maestra
    for merged_range in ws.merged_cells.ranges:
        if (merged_range.min_row <= row <= merged_range.max_row and
                merged_range.min_col <= col <= merged_range.max_col):
            celda = ws.cell(row=merged_range.min_row, column=merged_range.min_col)
            break

    celda.value = valor


TEXTO_LINK_EVIDENCIA = "Ver evidencia"


def _filas_encabezado_id(ws) -> list:
    """Devuelve las filas donde aparece el encabezado 'ID Caso Prueba' (col C).
    La primera es la Seccion 2 (Resultado) y la segunda la Seccion 3 (Re ejecucion).
    """
    filas = []
    for r in range(1, ws.max_row + 1):
        v = ws.cell(row=r, column=3).value
        if v and "ID Caso Prueba" in str(v):
            filas.append(r)
    return filas


def _escribir_fila_caso(ws, fila: int, caso: dict, urls_en_orden: list):
    """Escribe una fila de caso (ID, Nombre, Estado, Evidencia, Observaciones).

    `caso`: {id, title, estado, observaciones, evidencia_link, observacion_link}.
    Si trae evidencia_link, pone el texto clickable 'Ver evidencia' y agrega la
    url a urls_en_orden (para inyectarla luego en el PDF, de arriba a abajo).
    """
    from openpyxl.styles import Font

    ws.cell(row=fila, column=3).value = caso["id"]      # C: ID
    ws.cell(row=fila, column=4).value = caso["title"]   # D: Nombre
    if caso.get("estado"):
        ws.cell(row=fila, column=5).value = caso["estado"]   # E: Estado

    # F: Evidencia (link clickable). Guardamos tambien el ID del caso para poder
    # verificar, al inyectar en el PDF, que cada enlace cae en la fila correcta.
    if caso.get("evidencia_link"):
        celda = ws.cell(row=fila, column=6)
        celda.value = TEXTO_LINK_EVIDENCIA
        celda.hyperlink = caso["evidencia_link"]
        celda.font = Font(color="0563C1", underline="single")
        urls_en_orden.append({"id": str(caso["id"]), "url": caso["evidencia_link"]})

    # G (combinada G:I, maestra col 7): Observaciones
    if caso.get("observaciones") is not None:
        gcel = ws.cell(row=fila, column=7)
        gcel.value = caso["observaciones"]
        if caso.get("observacion_link"):   # link al bug en Azure
            gcel.hyperlink = caso["observacion_link"]
            gcel.font = Font(color="0563C1", underline="single")


# ---------------------------------------------------------------------------
# Configuracion de impresion
# ---------------------------------------------------------------------------

def _ultima_fila_con_contenido(ws, max_col: int = None) -> int:
    """Ultima fila con algo escrito, buscando de abajo hacia arriba.

    La plantilla arrastra cientos de filas vacias en su 'used range' (653 filas
    cuando el contenido real termina en la 29). Si no se acota el area de
    impresion, esas filas se vuelven paginas en blanco al final del PDF.
    """
    max_col = max_col or ws.max_column
    for fila in range(ws.max_row, 0, -1):
        for col in range(1, max_col + 1):
            valor = ws.cell(row=fila, column=col).value
            if valor is not None and str(valor).strip():
                return fila
    return 1


def configurar_impresion(ws) -> int:
    """Deja la configuracion de impresion DENTRO del .xlsx.

    Sin esto, cada motor de conversion produce un PDF distinto:

      - Excel COM (Windows) reescribe estos mismos ajustes en tiempo de
        ejecucion -- ver convertir_a_pdf._convertir_con_excel_com() -- asi que
        el PDF sale bien aunque el archivo venga mal configurado.
      - LibreOffice headless (Mac/Linux y el pipeline de Azure) NO admite estos
        ajustes por linea de comandos: respeta lo que traiga el archivo. Y la
        plantilla viene en horizontal, con escala fija del 65%, margenes anchos
        y sin centrar, de modo que el PDF salia desalineado y desbordado.

    Fijandolos en el propio archivo, ambos motores producen el mismo resultado
    y el .xlsx tambien queda bien para quien lo abra o lo imprima a mano.

    Devuelve la ultima fila incluida en el area de impresion.
    """
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.page import PageMargins
    from openpyxl.worksheet.properties import PageSetupProperties

    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_LETTER

    # OJO: en OOXML 'scale' y 'fitToPage' son excluyentes. La plantilla trae
    # scale=65 fijo; si no se anula, fitToWidth se ignora EN SILENCIO y la
    # certificacion se sigue desbordando a medida que crecen los Test Cases.
    ws.page_setup.scale = None
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)

    ws.page_margins = PageMargins(left=0.25, right=0.25, top=0.5, bottom=0.5)
    ws.print_options.horizontalCentered = True
    ws.print_options.verticalCentered = False
    ws.print_options.gridLines = False

    # El area llega hasta la ultima fila con contenido, NO hasta el ultimo caso:
    # debajo de la Seccion 3 la plantilla trae el bloque "CONCLUSION DE
    # ACEPTACION DEL DESARROLLO", que se perderia si se cortara antes.
    ultima_fila = _ultima_fila_con_contenido(ws)
    ws.print_area = f"A1:{get_column_letter(ws.max_column)}{ultima_fila}"
    return ultima_fila


def llenar_certificacion(ruta_excel: Path, hu_data: dict, secciones: dict,
                         verbose: bool = True):
    """
    Llena la certificacion usando openpyxl, en DOS secciones:
      - Seccion 2 'Resultado de las pruebas' (fila 21): todos los casos.
      - Seccion 3 'Re ejecucion de pruebas'  (fila 27): solo los casos que
        fallaron, ya re-ejecutados con exito.

    `hu_data`: id, iteration_path, modulo_balu, aprobador_qa.
    `secciones`: {'seccion2': [casos...], 'seccion3': [casos...]}.
    Cada caso: {id, title, estado, observaciones, evidencia_link, observacion_link}.

    Devuelve (ok: bool, urls_en_orden: list). urls_en_orden son los links de
    evidencia en el orden (arriba->abajo) en que aparecen, para inyectarlos en el PDF.
    """
    import openpyxl

    def _log(msg):
        if verbose:
            print(msg)

    seccion2 = secciones.get("seccion2", [])
    seccion3 = secciones.get("seccion3", [])

    try:
        wb = openpyxl.load_workbook(str(ruta_excel))
        ws = wb.active

        # -- Campos de cabecera --------------------------------------------
        # F13 = "Responsable que solicita" -> es el responsable (System.AssignedTo
        # de la HU), NO el Aprobador QA. Se mantiene el aprobador como respaldo
        # solo si la HU no trae responsable asignado.
        nombre_responsable = extraer_nombre(hu_data.get('responsable', ''))
        if not nombre_responsable:
            nombre_responsable = extraer_nombre_aprobador(hu_data.get('aprobador_qa', ''))
        _escribir_en_celda_o_merge(ws, "F13", nombre_responsable)

        hu_texto = f"HU{hu_data['id']} - {hu_data.get('iteration_path', '')}"
        _escribir_en_celda_o_merge(ws, "H12", hu_texto)
        _escribir_en_celda_o_merge(ws, "H13", hu_data.get('modulo_balu', ''))

        # -- Localizar el inicio de cada seccion ---------------------------
        encabezados = _filas_encabezado_id(ws)
        if len(encabezados) < 2:
            print("  ERROR: no se encontraron las dos secciones (Resultado / Re ejecucion) en la plantilla.")
            return False, []
        sec2_inicio = encabezados[0] + 1   # fila plantilla de la Seccion 2 (21)

        # 1) Insertar filas de la Seccion 2 (empuja hacia abajo la Seccion 3)
        _log(f"    Seccion 2 (Resultado): {len(seccion2)} casos")
        if len(seccion2) > 1:
            insertar_filas_tc(ws, sec2_inicio, len(seccion2) - 1)

        # 2) Re-localizar la Seccion 3 (ya desplazada) e insertar sus filas
        encabezados = _filas_encabezado_id(ws)
        sec3_inicio = encabezados[1] + 1
        _log(f"    Seccion 3 (Re ejecucion): {len(seccion3)} casos")
        if len(seccion3) > 1:
            insertar_filas_tc(ws, sec3_inicio, len(seccion3) - 1)

        # 3) Llenar. El orden de urls debe ser arriba->abajo: primero Seccion 2.
        urls_en_orden = []
        for i, caso in enumerate(seccion2):
            _escribir_fila_caso(ws, sec2_inicio + i, caso, urls_en_orden)
        for i, caso in enumerate(seccion3):
            _escribir_fila_caso(ws, sec3_inicio + i, caso, urls_en_orden)

        # 4) Configuracion de impresion, para que el PDF salga igual con Excel
        #    COM (Windows) y con LibreOffice (Mac/Linux y el pipeline de Azure).
        ultima_fila = configurar_impresion(ws)
        _log(f"    Impresion: vertical, ajustado a 1 pagina de ancho, "
             f"area A1:{ultima_fila}")

        wb.save(str(ruta_excel))
        return True, urls_en_orden

    except Exception as e:
        print(f"  ERROR al llenar certificacion: {e}")
        import traceback
        traceback.print_exc()
        return False, []
