"""
crear_certificacion_masivo.py
Crea certificaciones QA de forma masiva.

- Procesa todas las HU del CSV (con filtro opcional por tester)
- Omite HU sin Test Cases y las que ya tienen certificacion
- Usa shutil + openpyxl (cert_excel), SIN Excel COM -> ya no requiere Excel
  instalado y evita el error -2147221005.
- Rutas centralizadas en config_paths (misma ubicacion que el resto de modulos).
"""

import sys
import os
import csv
import time
from pathlib import Path

# Raiz del proyecto (Certificaciones -> Modulos -> Proyecto_Certificaciones_QA) para importar config_paths
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config_paths import FORMATO_OFICIAL, CSV_PATH, CERTIFICACIONES_ROOT
from cert_excel import (
    determinar_carpeta_modulo,
    extraer_nombre,
    copiar_formato,
    llenar_certificacion,
)


def leer_todas_las_hu() -> list:
    """
    Lee todas las HU y sus Test Cases desde el CSV.
    Los Test Cases se asignan por posicion: pertenecen a la HU que les precede
    en el CSV hasta que aparezca la siguiente HU.
    """
    hu_list = []
    current_hu = None

    with open(CSV_PATH, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            work_item_type = row.get('Work Item Type', '')
            row_id = row.get('ID', '')

            if work_item_type == 'User Story':
                if current_hu is not None:
                    hu_list.append(current_hu)
                current_hu = {
                    'id': row_id,
                    'title': row.get('Title', ''),
                    'iteration_path': row.get('Iteration Path', ''),
                    'modulo_balu': row.get('Modulo Balu', ''),
                    'aprobador_qa': row.get('Aprobador QA', ''),
                    'tester': row.get('Tester', ''),
                    'test_cases': []
                }

            elif work_item_type == 'Test Case' and current_hu is not None:
                current_hu['test_cases'].append({
                    'id': row_id,
                    'title': row.get('Title', '')
                })

    if current_hu is not None:
        hu_list.append(current_hu)

    return hu_list


def obtener_testers_unicos(hu_list: list) -> list:
    """Obtiene la lista de testers unicos de las HU."""
    testers = set()
    for hu in hu_list:
        tester = extraer_nombre(hu.get('tester', ''))
        if tester:
            testers.add(tester)
    return sorted(list(testers))


def mostrar_menu_testers(testers: list) -> list:
    """Muestra el menu de seleccion de testers y retorna los seleccionados."""
    print("\n  Testers disponibles:")
    print("  " + "-" * 50)
    print("  [0] TODOS los testers")
    for idx, tester in enumerate(testers, 1):
        print(f"  [{idx}] {tester}")
    print("  " + "-" * 50)

    while True:
        seleccion = input("\n  Ingrese los numeros separados por coma (ej: 1,3,5) o 0 para todos: ").strip()

        if seleccion == '0':
            return testers

        try:
            indices = [int(x.strip()) for x in seleccion.split(',')]
            seleccionados = []
            for idx in indices:
                if 1 <= idx <= len(testers):
                    seleccionados.append(testers[idx - 1])
                else:
                    print(f"  ERROR: Indice {idx} fuera de rango")
                    continue

            if seleccionados:
                return seleccionados
            else:
                print("  ERROR: No se selecciono ningun tester valido")
        except ValueError:
            print("  ERROR: Ingrese solo numeros separados por coma")


def crear_certificacion_completa(origen: Path, destino: Path, hu_data: dict) -> bool:
    """
    Crea una certificacion completa: copia el formato (shutil) y la llena (openpyxl).
    No usa Excel COM.
    """
    if not copiar_formato(origen, destino):
        return False
    return llenar_certificacion(destino, hu_data, verbose=False)


def main():
    print("\n" + "=" * 70)
    print("       CREACION MASIVA DE CERTIFICACIONES QA")
    print("=" * 70 + "\n")

    # [1/6] Verificar archivos
    print("[1/6] Verificando archivos necesarios...")

    if not FORMATO_OFICIAL.exists():
        print(f"  ERROR: No se encuentra el formato en: {FORMATO_OFICIAL}")
        input("\nPresione Enter para salir...")
        sys.exit(1)
    print(f"  [OK] Formato oficial encontrado")

    if not CSV_PATH.exists():
        print(f"  ERROR: No se encuentra el CSV en: {CSV_PATH}")
        input("\nPresione Enter para salir...")
        sys.exit(1)
    print(f"  [OK] CSV de datos encontrado")

    # [2/6] Leer todas las HU
    print("\n[2/6] Leyendo datos del CSV...")
    todas_las_hu = leer_todas_las_hu()
    print(f"  Total de HU encontradas: {len(todas_las_hu)}")

    # [3/6] Seleccion de testers
    print("\n[3/6] Seleccion de Testers...")
    testers_disponibles = obtener_testers_unicos(todas_las_hu)

    if not testers_disponibles:
        print("  ADVERTENCIA: No se encontraron testers en las HU")
        testers_seleccionados = []
    else:
        print(f"  Se encontraron {len(testers_disponibles)} testers")
        testers_seleccionados = mostrar_menu_testers(testers_disponibles)
        print(f"\n  Testers seleccionados: {len(testers_seleccionados)}")
        for t in testers_seleccionados:
            print(f"    - {t}")

    # Filtrar HU por testers seleccionados
    if testers_seleccionados:
        hu_filtradas = [
            hu for hu in todas_las_hu
            if extraer_nombre(hu.get('tester', '')) in testers_seleccionados
        ]
    else:
        hu_filtradas = todas_las_hu

    print(f"\n  HU despues del filtro por tester: {len(hu_filtradas)}")

    # [4/6] Filtrar HU sin Test Cases
    print("\n[4/6] Filtrando HU sin Test Cases...")
    hu_con_tc = [hu for hu in hu_filtradas if len(hu.get('test_cases', [])) > 0]
    hu_sin_tc = [hu for hu in hu_filtradas if len(hu.get('test_cases', [])) == 0]

    print(f"  HU con Test Cases: {len(hu_con_tc)}")
    print(f"  HU sin Test Cases (se omitiran): {len(hu_sin_tc)}")

    if hu_sin_tc:
        print("  HUs omitidas por falta de TCs:")
        for hu in hu_sin_tc[:10]:
            print(f"    - HU{hu['id']}: {hu['title'][:45]}...")
        if len(hu_sin_tc) > 10:
            print(f"    ... y {len(hu_sin_tc) - 10} mas")

    # [5/6] Filtrar HU que ya tienen certificacion
    print("\n[5/6] Verificando certificaciones existentes...")
    hu_a_procesar = []
    hu_omitidas = []

    for hu in hu_con_tc:
        carpeta = determinar_carpeta_modulo(hu['modulo_balu'])
        archivo = CERTIFICACIONES_ROOT / carpeta / f"Certificacion_QA_{hu['id']}.xlsx"
        if archivo.exists():
            hu_omitidas.append(hu)
        else:
            hu_a_procesar.append(hu)

    print(f"  Certificaciones existentes (se omitiran): {len(hu_omitidas)}")
    print(f"  Certificaciones a crear: {len(hu_a_procesar)}")

    if not hu_a_procesar:
        print("\n  No hay certificaciones nuevas para crear.")
        input("\nPresione Enter para salir...")
        sys.exit(0)

    # Confirmar ejecucion
    print(f"\n  Se crearan {len(hu_a_procesar)} certificaciones nuevas.")
    confirmar = input("  Desea continuar? (S/N): ").strip().upper()
    if confirmar != 'S':
        print("  Operacion cancelada.")
        input("\nPresione Enter para salir...")
        sys.exit(0)

    # [6/6] Procesar certificaciones (openpyxl, sin Excel COM)
    print("\n[6/6] Creando certificaciones...")
    print("-" * 70)

    creadas = 0
    errores = 0
    inicio = time.time()

    for idx, hu in enumerate(hu_a_procesar, 1):
        hu_id = hu['id']
        carpeta = determinar_carpeta_modulo(hu['modulo_balu'])
        destino_dir = CERTIFICACIONES_ROOT / carpeta
        destino_dir.mkdir(parents=True, exist_ok=True)
        archivo_destino = destino_dir / f"Certificacion_QA_{hu_id}.xlsx"

        print(f"\n  [{idx}/{len(hu_a_procesar)}] HU{hu_id} -> {carpeta}/")
        print(f"      TCs: {len(hu['test_cases'])} | {hu['title'][:45]}...")

        if crear_certificacion_completa(FORMATO_OFICIAL, archivo_destino, hu):
            print("      [OK] Creada")
            creadas += 1
        else:
            print("      [ERROR] No se pudo crear")
            errores += 1

    tiempo_total = time.time() - inicio

    # Resumen final
    print("\n" + "=" * 70)
    print("                      RESUMEN DE EJECUCION")
    print("=" * 70)
    print(f"\n  Certificaciones creadas:    {creadas}")
    print(f"  Omitidas (ya existian):     {len(hu_omitidas)}")
    print(f"  Omitidas (sin Test Cases):  {len(hu_sin_tc)}")
    print(f"  Errores:                    {errores}")
    print(f"  Tiempo total:               {tiempo_total:.1f} segundos")
    print(f"\n  Ubicacion: {CERTIFICACIONES_ROOT}")

    input("\nPresione Enter para salir...")


if __name__ == "__main__":
    main()
