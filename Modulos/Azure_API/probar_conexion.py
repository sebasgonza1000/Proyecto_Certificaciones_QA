"""
probar_conexion.py
Prueba que el PAT de Azure DevOps este bien configurado en el archivo .env.

Que hace:
  1. Lee las credenciales del .env (NUNCA las imprime).
  2. Lista los proyectos de la organizacion (valida autenticacion).
  3. Opcionalmente trae un work item de ejemplo para validar el proyecto.

Uso:
  py Modulos/Azure_API/probar_conexion.py
  py Modulos/Azure_API/probar_conexion.py 322237   (prueba con una HU concreta)
"""

import sys
import base64
from pathlib import Path

import requests
from dotenv import load_dotenv
import os

# Raiz del proyecto (Azure_API -> Modulos -> Proyecto_Certificaciones_QA)
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
ENV_PATH = PROJECT_ROOT / ".env"


def cargar_config():
    """Carga y valida las variables de entorno necesarias."""
    if not ENV_PATH.exists():
        print(f"  ERROR: No existe el archivo .env en:\n         {ENV_PATH}")
        print("  -> Copia .env.example a .env y pega tu PAT.")
        sys.exit(1)

    load_dotenv(ENV_PATH)
    org = os.getenv("AZURE_DEVOPS_ORG", "").strip()
    project = os.getenv("AZURE_DEVOPS_PROJECT", "").strip()
    pat = os.getenv("AZURE_DEVOPS_PAT", "").strip()
    api_version = os.getenv("AZURE_DEVOPS_API_VERSION", "7.1").strip()

    if not pat:
        print("  ERROR: AZURE_DEVOPS_PAT esta vacio en el .env.")
        print("  -> Pega tu Personal Access Token en esa variable.")
        sys.exit(1)
    if not org:
        print("  ERROR: AZURE_DEVOPS_ORG esta vacio en el .env.")
        sys.exit(1)

    return org, project, pat, api_version


def auth_header(pat: str) -> dict:
    """Construye el header de autenticacion Basic (usuario vacio + PAT)."""
    token = base64.b64encode(f":{pat}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def main():
    print("\n" + "=" * 65)
    print("      PRUEBA DE CONEXION - AZURE DEVOPS API")
    print("=" * 65 + "\n")

    org, project, pat, api_version = cargar_config()
    headers = auth_header(pat)

    print(f"  Organizacion: {org}")
    print(f"  Proyecto:     {project}")
    print(f"  PAT:          ***configurado*** (longitud {len(pat)})\n")

    # 1. Listar proyectos (valida autenticacion)
    url_proyectos = f"https://dev.azure.com/{org}/_apis/projects?api-version={api_version}"
    print("[1/2] Validando autenticacion (listando proyectos)...")
    try:
        r = requests.get(url_proyectos, headers=headers, timeout=30)
    except Exception as e:
        print(f"  ERROR de red: {e}")
        sys.exit(1)

    if r.status_code == 401 or r.status_code == 203:
        print("  ERROR: Autenticacion fallida (401/203). El PAT es invalido o expiro,")
        print("         o no tiene el scope 'Work Items (Read)'.")
        sys.exit(1)
    if r.status_code != 200:
        print(f"  ERROR: HTTP {r.status_code}: {r.text[:200]}")
        sys.exit(1)

    proyectos = r.json().get("value", [])
    print(f"  [OK] Autenticacion correcta. {len(proyectos)} proyectos visibles:")
    for p in proyectos[:10]:
        print(f"       - {p.get('name')}")
    if not any(p.get("name") == project for p in proyectos):
        print(f"\n  ADVERTENCIA: El proyecto '{project}' no aparece en la lista.")
        print("  Revisa AZURE_DEVOPS_PROJECT en el .env (debe coincidir exacto).")

    # 2. Traer un work item de ejemplo
    hu_id = sys.argv[1] if len(sys.argv) > 1 else None
    print("\n[2/2] Probando lectura de un work item...")
    if not hu_id:
        print("  (Pasa un ID de HU como argumento para probar: py probar_conexion.py 322237)")
        print("\n  Conexion basica OK. Listo para la Fase 1.")
        return

    url_wi = (f"https://dev.azure.com/{org}/{project}/_apis/wit/workitems/"
              f"{hu_id}?api-version={api_version}")
    r2 = requests.get(url_wi, headers=headers, timeout=30)
    if r2.status_code != 200:
        print(f"  ERROR HTTP {r2.status_code} al leer la HU {hu_id}: {r2.text[:200]}")
        sys.exit(1)

    campos = r2.json().get("fields", {})
    print(f"  [OK] Work item {hu_id} leido:")
    print(f"       Tipo:   {campos.get('System.WorkItemType')}")
    print(f"       Titulo: {str(campos.get('System.Title'))[:60]}")
    print(f"       Estado: {campos.get('System.State')}")
    print(f"       Sprint: {campos.get('System.IterationPath')}")
    print("\n  Conexion y lectura OK. Listo para construir el AzureClient (Fase 1).")


if __name__ == "__main__":
    main()
