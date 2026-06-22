"""
drive_client.py
Cliente de Google Drive con OAuth de usuario (Fase 4).

Autoriza una sola vez (abre el navegador) y guarda el token para las siguientes
ejecuciones. Permite localizar carpetas existentes por modulo, crear subcarpetas,
subir archivos y obtener los links compartibles.

Primera vez (autorizar):
  py Modulos/Drive_API/drive_client.py login

Probar (lista la carpeta raiz QA):
  py Modulos/Drive_API/drive_client.py test
"""

import os
import sys
import unicodedata
from pathlib import Path

from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# Scope completo: necesario para VER y escribir en carpetas existentes del Drive
# corporativo (drive.file solo veria lo que crea la app, no las carpetas QA actuales).
SCOPES = ["https://www.googleapis.com/auth/drive"]

PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
MIME_FOLDER = "application/vnd.google-apps.folder"


def _normalizar(nombre: str) -> str:
    """Normaliza un nombre para comparar sin tildes ni mayusculas/minusculas.
    'Documentos de Certificacion' == 'Documentos de Certificación'."""
    s = unicodedata.normalize("NFKD", nombre or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(s.split()).lower()


class DriveError(Exception):
    pass


class DriveClient:
    def __init__(self):
        load_dotenv(PROJECT_ROOT / ".env")
        self.cred_file = PROJECT_ROOT / os.getenv("DRIVE_CREDENTIALS_FILE", "credentials_drive.json")
        self.token_file = PROJECT_ROOT / os.getenv("DRIVE_TOKEN_FILE", "token_drive.json")
        self.qa_root = os.getenv("DRIVE_QA_ROOT_FOLDER_ID", "").strip()
        self._service = None

    # ------------------------------------------------------------------
    # Autenticacion
    # ------------------------------------------------------------------
    def _credenciales(self):
        creds = None
        if self.token_file.exists():
            creds = Credentials.from_authorized_user_file(str(self.token_file), SCOPES)
        if creds and creds.valid:
            return creds
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not self.cred_file.exists():
                raise DriveError(
                    f"No existe el archivo de credenciales OAuth:\n  {self.cred_file}\n"
                    "Descargalo de Google Cloud (OAuth Client ID tipo 'Desktop app').")
            flow = InstalledAppFlow.from_client_secrets_file(str(self.cred_file), SCOPES)
            creds = flow.run_local_server(port=0)
        self.token_file.write_text(creds.to_json(), encoding="utf-8")
        return creds

    @property
    def service(self):
        if self._service is None:
            self._service = build("drive", "v3", credentials=self._credenciales(),
                                  cache_discovery=False)
        return self._service

    # ------------------------------------------------------------------
    # Operaciones de carpetas / archivos
    # ------------------------------------------------------------------
    def buscar_carpeta(self, nombre, parent_id=None):
        """Busca una carpeta por nombre dentro de un padre. Devuelve id o None.

        Compara ignorando tildes y mayusculas/minusculas: la API de Drive con
        'name =' es sensible a ambos, lo que provocaba crear carpetas duplicadas
        (p.ej. 'Documentos de Certificacion' vs la real 'Documentos de
        Certificación'). Lista las carpetas del padre y compara normalizado.
        """
        objetivo = _normalizar(nombre)
        q = f"mimeType = '{MIME_FOLDER}' and trashed = false"
        if parent_id:
            q += f" and '{parent_id}' in parents"
        page_token = None
        while True:
            res = self.service.files().list(
                q=q, spaces="drive", fields="nextPageToken, files(id, name)",
                supportsAllDrives=True, includeItemsFromAllDrives=True,
                pageSize=100, pageToken=page_token).execute()
            for a in res.get("files", []):
                if _normalizar(a["name"]) == objetivo:
                    return a["id"]
            page_token = res.get("nextPageToken")
            if not page_token:
                break
        return None

    def crear_carpeta(self, nombre, parent_id=None):
        """Crea una carpeta (o devuelve la existente si ya esta)."""
        existente = self.buscar_carpeta(nombre, parent_id)
        if existente:
            return existente
        meta = {"name": nombre, "mimeType": MIME_FOLDER}
        if parent_id:
            meta["parents"] = [parent_id]
        carpeta = self.service.files().create(
            body=meta, fields="id", supportsAllDrives=True).execute()
        return carpeta["id"]

    def subir_archivo(self, ruta_local, parent_id, nombre=None):
        """Sube un archivo a una carpeta. Devuelve el id."""
        ruta_local = Path(ruta_local)
        meta = {"name": nombre or ruta_local.name, "parents": [parent_id]}
        media = MediaFileUpload(str(ruta_local), resumable=True)
        archivo = self.service.files().create(
            body=meta, media_body=media, fields="id, webViewLink",
            supportsAllDrives=True).execute()
        return archivo

    def enviar_a_papelera(self, file_id):
        """Manda un archivo a la papelera (no lo borra permanentemente).

        Usa update(trashed=True) en vez de delete(): mover a la papelera solo
        requiere permiso de edicion sobre el archivo (sirve cuando no hay permiso
        para el borrado definitivo). Devuelve True si quedo en la papelera.
        """
        self.service.files().update(
            fileId=file_id, body={"trashed": True},
            supportsAllDrives=True).execute()
        return True

    def link_carpeta(self, folder_id):
        return f"https://drive.google.com/drive/folders/{folder_id}"

    def listar(self, parent_id, solo_carpetas=False):
        """Lista el contenido de una carpeta."""
        q = f"'{parent_id}' in parents and trashed = false"
        if solo_carpetas:
            q += f" and mimeType = '{MIME_FOLDER}'"
        res = self.service.files().list(
            q=q, spaces="drive", fields="files(id, name, mimeType, webViewLink)",
            supportsAllDrives=True, includeItemsFromAllDrives=True,
            pageSize=100).execute()
        return res.get("files", [])


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def main():
    accion = sys.argv[1] if len(sys.argv) > 1 else "test"
    cli = DriveClient()

    if accion == "login":
        cli._credenciales()
        print("\n[OK] Autorizacion completada. Token guardado en token_drive.json")
        return

    # test: validar acceso y listar la raiz QA
    print("\n== PRUEBA DE CONEXION - GOOGLE DRIVE ==")
    if not cli.qa_root:
        print("  ADVERTENCIA: DRIVE_QA_ROOT_FOLDER_ID esta vacio en el .env.")
        print("  Aun asi probamos la autenticacion listando 'Mi unidad'...")
        info = cli.service.about().get(fields="user(emailAddress)").execute()
        print(f"  [OK] Autenticado como: {info['user']['emailAddress']}")
        return

    info = cli.service.about().get(fields="user(emailAddress)").execute()
    print(f"  Autenticado como: {info['user']['emailAddress']}")
    print(f"  Carpeta raiz QA (id): {cli.qa_root}")
    hijos = cli.listar(cli.qa_root, solo_carpetas=True)
    print(f"  Subcarpetas encontradas: {len(hijos)}")
    for h in hijos[:20]:
        print(f"     - {h['name']}")


if __name__ == "__main__":
    main()
