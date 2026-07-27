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
import re
import sys
import unicodedata
from pathlib import Path

from dotenv import load_dotenv
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

# Scope completo: necesario para VER y escribir en carpetas existentes del Drive
# corporativo (drive.file solo veria lo que crea la app, no las carpetas QA actuales).
SCOPES = ["https://www.googleapis.com/auth/drive"]

PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
MIME_FOLDER = "application/vnd.google-apps.folder"

# Reintentos de la API de Google (execute(num_retries=...) aplica backoff
# exponencial aleatorizado ante 5xx y limites de tasa).
DRIVE_REINTENTOS = 3

# Archivos nativos de Google (Doc/Sheet/Slide) no se pueden descargar tal cual:
# hay que EXPORTARLOS a un formato real. Mapea mimeType nativo -> (mimeType de
# exportacion, extension del archivo resultante).
GOOGLE_EXPORT = {
    "application/vnd.google-apps.document": ("application/pdf", ".pdf"),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    "application/vnd.google-apps.presentation": ("application/pdf", ".pdf"),
}

# Patrones de URL de Drive/Docs que pueden traer el ID del archivo.
_PATRON_ID_RUTA = re.compile(r"/(?:file|document|spreadsheets|presentation)/d/([a-zA-Z0-9_-]{10,})")
_PATRON_ID_QUERY = re.compile(r"[?&]id=([a-zA-Z0-9_-]{10,})")


def extraer_id_drive(url: str):
    """Extrae el fileId de un link de Google Drive/Docs (cualquier formato usual).

    Soporta: /file/d/ID/view, /document|spreadsheets|presentation/d/ID/...,
    y ?id=ID (open?id=... o uc?id=...). Devuelve None si no matchea ninguno
    (p.ej. un link a una carpeta, que no tiene sentido "descargar").
    """
    m = _PATRON_ID_RUTA.search(url)
    if m:
        return m.group(1)
    m = _PATRON_ID_QUERY.search(url)
    if m:
        return m.group(1)
    return None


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
    def _credenciales(self, forzar_login=False):
        """Devuelve credenciales validas de Drive.

        Si el token guardado caduco intenta refrescarlo. En modo Testing de
        Google el refresh token muere cada ~7 dias ('invalid_grant'); en ese
        caso NO sirve de nada reintentar: hay que reautorizar desde cero, asi
        que se cae al flujo de navegador en vez de reventar con un stacktrace.
        `forzar_login=True` ignora el token existente (lo usa el CLI 'login').
        """
        creds = None
        if self.token_file.exists() and not forzar_login:
            creds = Credentials.from_authorized_user_file(str(self.token_file), SCOPES)
        if creds and creds.valid:
            return creds
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError:
                creds = None  # token revocado -> reautorizar abajo
        else:
            creds = None
        if creds is None:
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
                pageSize=100, pageToken=page_token).execute(num_retries=DRIVE_REINTENTOS)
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
            body=meta, fields="id", supportsAllDrives=True
        ).execute(num_retries=DRIVE_REINTENTOS)
        return carpeta["id"]

    def subir_archivo(self, ruta_local, parent_id, nombre=None):
        """Sube un archivo a una carpeta. Devuelve el id."""
        ruta_local = Path(ruta_local)
        meta = {"name": nombre or ruta_local.name, "parents": [parent_id]}
        media = MediaFileUpload(str(ruta_local), resumable=True)
        archivo = self.service.files().create(
            body=meta, media_body=media, fields="id, webViewLink",
            supportsAllDrives=True).execute(num_retries=DRIVE_REINTENTOS)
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

    def obtener_metadata(self, file_id: str) -> dict:
        """Metadata minima {id, name, mimeType} de un archivo por su ID."""
        return self.service.files().get(
            fileId=file_id, fields="id, name, mimeType",
            supportsAllDrives=True).execute(num_retries=DRIVE_REINTENTOS)

    def descargar_archivo(self, file_id: str, destino: Path, mime_type: str = None) -> Path:
        """Descarga un archivo de Drive por su ID a `destino`.

        Si es un archivo nativo de Google (Doc/Sheet/Slide) no se puede bajar
        tal cual: se EXPORTA (PDF o XLSX segun GOOGLE_EXPORT) y `destino` se
        ajusta con esa extension. Devuelve la ruta final donde quedo escrito.
        """
        destino = Path(destino)
        export = GOOGLE_EXPORT.get(mime_type)
        if export:
            export_mime, ext = export
            destino = destino.with_suffix(ext)
            request = self.service.files().export_media(fileId=file_id, mimeType=export_mime)
        else:
            request = self.service.files().get_media(fileId=file_id, supportsAllDrives=True)
        destino.parent.mkdir(parents=True, exist_ok=True)
        with open(destino, "wb") as f:
            downloader = MediaIoBaseDownload(f, request)
            done = False
            while not done:
                _, done = downloader.next_chunk(num_retries=DRIVE_REINTENTOS)
        return destino

    def listar(self, parent_id, solo_carpetas=False):
        """Lista el contenido de una carpeta."""
        q = f"'{parent_id}' in parents and trashed = false"
        if solo_carpetas:
            q += f" and mimeType = '{MIME_FOLDER}'"
        res = self.service.files().list(
            q=q, spaces="drive", fields="files(id, name, mimeType, webViewLink)",
            supportsAllDrives=True, includeItemsFromAllDrives=True,
            pageSize=100).execute(num_retries=DRIVE_REINTENTOS)
        return res.get("files", [])


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def main():
    accion = sys.argv[1] if len(sys.argv) > 1 else "test"
    cli = DriveClient()

    if accion == "login":
        # Siempre desde cero: si el token viejo esta revocado no se puede
        # reutilizar, y reautorizar es justo lo que pide este comando.
        cli._credenciales(forzar_login=True)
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
