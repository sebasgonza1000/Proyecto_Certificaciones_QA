"""
crear_certificacion.py
Script unificado para crear UNA certificacion QA (modo individual).

- Usa shutil para copiar el formato (preserva 100% el archivo original byte a byte)
- Usa openpyxl para llenar los datos (sin necesidad de Excel instalado)
- Las rutas salen de config_paths (fuente unica de verdad), por lo que las
  certificaciones quedan en la misma ubicacion que esperan el resto de modulos
  (PDF, Control de Ejecucion, Links Drive).

La logica de Excel vive en cert_excel.py (compartida con el modo masivo).
"""

import sys
import os
import csv
from pathlib import Path

# Raiz del proyecto (Certificaciones -> Modulos -> Proyecto_Certificaciones_QA) para importar config_paths
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config_paths import FORMATO_OFICIAL, CSV_PATH, CERTIFICACIONES_ROOT
from cert_excel import (
    determinar_carpeta_modulo,
    extraer_nombre_aprobador,
    copiar_formato,
    llenar_certificacion,
)


def leer_datos_hu(hu_id: str) -> dict:
    """
    Lee los datos de una HU desde el CSV.
    Los Test Cases se asignan por posicion: pertenecen a la HU que les precede
    en el CSV hasta que aparezca la siguiente HU.
    """
    hu_data = None
    test_cases = []
    encontrada = False

    with open(CSV_PATH, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            work_item_type = row.get('Work Item Type', '')
            row_id = row.get('ID', '')

            if work_item_type == 'User Story':
                if encontrada:
                    break
                if row_id == hu_id:
                    encontrada = True
                    hu_data = {
                        'id': row_id,
                        'title': row.get('Title', ''),
                        'iteration_path': row.get('Iteration Path', ''),
                        'modulo_balu': row.get('Modulo Balu', ''),
                        'aprobador_qa': row.get('Aprobador QA', ''),
                    }

            elif work_item_type == 'Test Case' and encontrada:
                test_cases.append({
                    'id': row_id,
                    'title': row.get('Title', '')
                })

    if hu_data:
        hu_data['test_cases'] = test_cases
    return hu_data


def main():
    print("\n" + "=" * 65)
    print("      CREACION DE CERTIFICACION QA - MODO INDIVIDUAL")
    print("=" * 65 + "\n")

    # [1/5] Verificar archivos
    print("[1/5] Verificando archivos necesarios...")

    if not FORMATO_OFICIAL.exists():
        print(f"  ERROR: No se encuentra el formato en:")
        print(f"         {FORMATO_OFICIAL}")
        input("\nPresione Enter para salir...")
        sys.exit(1)
    print(f"  [OK] Formato oficial encontrado")

    if not CSV_PATH.exists():
        print(f"  ERROR: No se encuentra el CSV en:")
        print(f"         {CSV_PATH}")
        input("\nPresione Enter para salir...")
        sys.exit(1)
    print(f"  [OK] CSV de datos encontrado")

    # [2/5] Solicitar ID
    print("\n[2/5] Identificacion de Historia de Usuario")
    hu_id = input("  Ingrese el ID de la HU (ej: 83439): ").strip()

    if not hu_id.isdigit():
        print("  ERROR: El ID debe ser numerico")
        input("\nPresione Enter para salir...")
        sys.exit(1)

    # [3/5] Leer datos del CSV
    print(f"\n[3/5] Buscando HU{hu_id} en el CSV...")
    hu_data = leer_datos_hu(hu_id)

    if not hu_data:
        print(f"  ERROR: No se encontro la HU con ID {hu_id}")
        input("\nPresione Enter para salir...")
        sys.exit(1)

    print(f"  [OK] HU encontrada:")
    print(f"       Titulo: {hu_data['title'][:55]}...")
    print(f"       Modulo: {hu_data['modulo_balu']}")
    print(f"       Aprobador: {extraer_nombre_aprobador(hu_data['aprobador_qa'])}")
    print(f"       Test Cases: {len(hu_data['test_cases'])}")

    # Determinar ruta destino
    carpeta = determinar_carpeta_modulo(hu_data['modulo_balu'])
    destino_dir = CERTIFICACIONES_ROOT / carpeta
    destino_dir.mkdir(parents=True, exist_ok=True)
    archivo_destino = destino_dir / f"Certificacion_QA_{hu_id}.xlsx"

    # Verificar si ya existe
    if archivo_destino.exists():
        print(f"\n  ADVERTENCIA: El archivo ya existe:")
        print(f"  {archivo_destino}")
        respuesta = input("  Desea sobrescribirlo? (S/N): ").strip().upper()
        if respuesta != 'S':
            print("  Operacion cancelada.")
            input("\nPresione Enter para salir...")
            sys.exit(0)

    # [4/5] Copiar formato con shutil
    print(f"\n[4/5] Copiando formato oficial...")
    if not copiar_formato(FORMATO_OFICIAL, archivo_destino):
        print("  ERROR: No se pudo copiar el formato")
        input("\nPresione Enter para salir...")
        sys.exit(1)
    print(f"  Copia completada: {archivo_destino.name}")

    # [5/5] Llenar datos con openpyxl
    print(f"\n[5/5] Llenando datos de certificacion...")
    if not llenar_certificacion(archivo_destino, hu_data):
        print("  ERROR: No se pudo llenar la certificacion")
        input("\nPresione Enter para salir...")
        sys.exit(1)

    # Exito
    print("\n" + "=" * 65)
    print("           CERTIFICACION CREADA EXITOSAMENTE")
    print("=" * 65)
    print(f"\n  Archivo: {archivo_destino}\n")

    abrir = input("  Desea abrir el archivo? (S/N): ").strip().upper()
    if abrir == 'S':
        os.startfile(archivo_destino)

    input("\nPresione Enter para salir...")


if __name__ == "__main__":
    main()
