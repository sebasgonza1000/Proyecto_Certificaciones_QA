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

# Estados que se consideran "cerrado" (incluidos en la certificacion)
ESTADOS_CERRADOS = {"closed", "cerrado", "done"}


def filtrar_cerrados(test_cases: list) -> list:
    return [tc for tc in test_cases if str(tc.get("estado", "")).lower() in ESTADOS_CERRADOS]


def generar(hu_id, cli: AzureDevOpsClient = None, base_dir: Path = None, hu: dict = None) -> dict:
    """Genera la certificacion de una HU. Devuelve un dict con el resultado.

    Si se pasa `hu` (ya consultada), evita una llamada extra a Azure.
    """
    cli = cli or AzureDevOpsClient()
    if hu is None:
        hu = cli.get_hu_completa(hu_id)

    todos = hu["test_cases"]
    cerrados = filtrar_cerrados(todos)

    print(f"\n  HU{hu_id} | {hu['title'][:55]}")
    print(f"  Modulo: {hu['modulo_balu']} ({hu['carpeta']}) | Aprobador: {hu['aprobador_qa'].split('<')[0].strip()}")
    print(f"  Test Cases: {len(todos)} totales -> {len(cerrados)} cerrados (incluidos)")

    if not cerrados:
        print("  ADVERTENCIA: La HU no tiene Test Cases en estado cerrado. No se genera.")
        return {"ok": False, "motivo": "sin_tcs_cerrados", "hu": hu_id}

    # El sprint de la certificacion es el de los Test Cases (mas especifico que
    # el de la HU, p.ej. '368 - GAL\\Sprint 50').
    sprint_tc = next((tc["sprint"] for tc in cerrados if tc.get("sprint")), hu["sprint"])

    # Mapear al formato que espera cert_excel.
    # Estado fijo 'Paso' y Observaciones 'N/A' (convencion de la certificacion).
    hu_data = {
        "id": hu["id"],
        "iteration_path": sprint_tc,
        "modulo_balu": hu["modulo_balu"],
        "aprobador_qa": hu["aprobador_qa"],
        "responsable": hu["responsable"],
        "test_cases": [
            {"id": tc["id"], "title": tc["title"], "estado": "Paso", "observaciones": "N/A"}
            for tc in cerrados
        ],
    }

    # Ruta destino
    base = Path(base_dir or CERTIFICACIONES_ROOT) / hu["carpeta"]
    base.mkdir(parents=True, exist_ok=True)
    destino = base / f"Certificacion_QA_{hu_id}.xlsx"

    print(f"  Generando: {destino}")
    if not copiar_formato(FORMATO_OFICIAL, destino):
        return {"ok": False, "motivo": "error_copia", "hu": hu_id}
    if not llenar_certificacion(destino, hu_data, verbose=True):
        return {"ok": False, "motivo": "error_llenado", "hu": hu_id}

    print(f"  [OK] Certificacion creada con {len(cerrados)} Test Cases cerrados.")
    return {"ok": True, "hu": hu_id, "archivo": str(destino),
            "tcs_incluidos": len(cerrados), "tcs_totales": len(todos)}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: py generar_certificacion.py <ID_HU>")
        sys.exit(1)
    r = generar(sys.argv[1])
    print("\nResultado:", r)
