"""
azure_client.py
Cliente de Azure DevOps REST API para Proyecto_Certificaciones_QA (Fase 1).

Reemplaza la lectura del data.csv y el scraping de la UI: trae en vivo la
Historia de Usuario, sus Test Cases vinculados (por la relacion real
'TestedBy-Forward'), los attachments y los comentarios (Discussion).

Uso programatico:
    from azure_client import AzureDevOpsClient
    cli = AzureDevOpsClient()
    hu = cli.get_hu_completa("322237")

Self-test:
    py Modulos/Azure_API/azure_client.py 322237
"""

import os
import time
import base64
from pathlib import Path

import requests
from dotenv import load_dotenv

# Reintentos ante fallos transitorios de red / HTTP (429, 5xx)
REINTENTOS = 3
BACKOFF_BASE = 1.5            # espera = BACKOFF_BASE ** intento (1.5s, 2.25s, ...)
HTTP_TRANSITORIOS = (429, 500, 502, 503, 504)

# Relacion que vincula una HU con sus Test Cases en Azure DevOps
REL_TEST_CASE = "Microsoft.VSTS.Common.TestedBy-Forward"
REL_ATTACHMENT = "AttachedFile"

# Estados en los que un Bug se considera RESUELTO/ARREGLADO (el caso se pudo
# re-ejecutar con exito). Cualquier otro estado = bug ABIERTO -> la HU no esta
# lista para certificar. Ajustable segun el workflow de Azure del equipo.
ESTADOS_BUG_CERRADO = ("cerrado", "closed", "done")


def bug_cerrado(estado: str) -> bool:
    """True si el estado del bug indica que ya fue resuelto/cerrado."""
    e = (estado or "").lower()
    return any(k in e for k in ESTADOS_BUG_CERRADO)

# Mapeo modulo Balu -> carpeta (mismo criterio que cert_excel)
def carpeta_modulo(modulo_balu: str) -> str:
    m = (modulo_balu or "").lower()
    if "recaudo" in m or "cartera" in m:
        return "RyC"
    if "afiliaci" in m or "novedades" in m:
        return "AyN"
    return "Transversal"


def _identidad(valor):
    """Los campos de identidad de Azure llegan como dict {displayName, uniqueName}.
    Devuelve 'Nombre <correo>' si es dict, o el string tal cual."""
    if isinstance(valor, dict):
        nombre = valor.get("displayName", "")
        correo = valor.get("uniqueName", "")
        return f"{nombre} <{correo}>".strip() if correo else nombre
    return valor or ""


class AzureDevOpsError(Exception):
    pass


class AzureDevOpsClient:
    def __init__(self, env_path: Path = None):
        root = Path(__file__).parent.parent.parent.resolve()
        load_dotenv(env_path or (root / ".env"))

        self.org = os.getenv("AZURE_DEVOPS_ORG", "").strip()
        self.project = os.getenv("AZURE_DEVOPS_PROJECT", "").strip()
        pat = os.getenv("AZURE_DEVOPS_PAT", "").strip()
        self.api_version = os.getenv("AZURE_DEVOPS_API_VERSION", "7.1").strip()

        if not (self.org and pat):
            raise AzureDevOpsError(
                "Falta AZURE_DEVOPS_ORG o AZURE_DEVOPS_PAT en el .env")

        self.base = f"https://dev.azure.com/{self.org}"
        self.proj_base = f"{self.base}/{self.project}"

        token = base64.b64encode(f":{pat}".encode()).decode()
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Basic {token}"})

    # ------------------------------------------------------------------
    # HTTP helper
    # ------------------------------------------------------------------
    def _con_reintentos(self, hacer_peticion, descripcion):
        """Ejecuta una peticion HTTP reintentando ante errores transitorios
        (timeouts, cortes de red, HTTP 429/5xx) con backoff exponencial.

        `hacer_peticion` es un callable sin argumentos que devuelve un Response.
        """
        for intento in range(1, REINTENTOS + 1):
            try:
                r = hacer_peticion()
            except requests.exceptions.RequestException as e:
                if intento < REINTENTOS:
                    time.sleep(BACKOFF_BASE ** intento)
                    continue
                raise AzureDevOpsError(
                    f"Error de red tras {REINTENTOS} intentos ({descripcion}): {e}")
            if r.status_code in HTTP_TRANSITORIOS and intento < REINTENTOS:
                time.sleep(BACKOFF_BASE ** intento)
                continue
            return r
        return r

    def _get(self, url, params=None, stream=False):
        params = dict(params or {})
        params.setdefault("api-version", self.api_version)
        r = self._con_reintentos(
            lambda: self.session.get(url, params=params, timeout=60, stream=stream),
            f"GET {url}")
        if r.status_code in (401, 203):
            raise AzureDevOpsError(
                "Autenticacion fallida (PAT invalido/expirado o sin permisos).")
        if r.status_code != 200:
            raise AzureDevOpsError(f"HTTP {r.status_code}: {r.text[:200]}")
        return r

    def _request(self, method, url, params=None, json_body=None):
        """Helper para operaciones de escritura (POST/PATCH). Requiere que el PAT
        tenga permiso de escritura sobre work items."""
        params = dict(params or {})
        params.setdefault("api-version", self.api_version)
        r = self._con_reintentos(
            lambda: self.session.request(method, url, params=params,
                                         json=json_body, timeout=60),
            f"{method} {url}")
        if r.status_code in (401, 203):
            raise AzureDevOpsError(
                "Autenticacion fallida o el PAT no tiene permiso de ESCRITURA "
                "sobre work items (necesario para comentar en el Test Case).")
        if r.status_code == 403:
            raise AzureDevOpsError(
                "HTTP 403: el PAT no tiene permiso para escribir/comentar en este work item.")
        if r.status_code not in (200, 201):
            raise AzureDevOpsError(f"HTTP {r.status_code}: {r.text[:200]}")
        return r

    # ------------------------------------------------------------------
    # Work items
    # ------------------------------------------------------------------
    def get_work_item(self, wid, expand="relations") -> dict:
        url = f"{self.proj_base}/_apis/wit/workitems/{wid}"
        return self._get(url, {"$expand": expand}).json()

    def get_work_items_batch(self, ids, fields=None) -> list:
        """Trae varios work items de una sola vez (hasta 200)."""
        if not ids:
            return []
        url = f"{self.proj_base}/_apis/wit/workitems"
        params = {"ids": ",".join(str(i) for i in ids)}
        if fields:
            params["fields"] = ",".join(fields)
        else:
            params["$expand"] = "fields"
        return self._get(url, params).json().get("value", [])

    # ------------------------------------------------------------------
    # Relaciones derivadas
    # ------------------------------------------------------------------
    @staticmethod
    def _ids_por_relacion(work_item, rel_tipo) -> list:
        ids = []
        for r in work_item.get("relations", []):
            if r.get("rel") == rel_tipo and "/workItems/" in r.get("url", "").replace("workitems", "workItems"):
                ids.append(int(r["url"].rstrip("/").split("/")[-1]))
            elif r.get("rel") == rel_tipo and "/workitems/" in r.get("url", "").lower():
                ids.append(int(r["url"].rstrip("/").split("/")[-1]))
        return ids

    def get_test_cases(self, hu_work_item) -> list:
        """Devuelve los Test Cases vinculados a la HU (relacion TestedBy)."""
        ids = self._ids_por_relacion(hu_work_item, REL_TEST_CASE)
        if not ids:
            return []
        tcs = self.get_work_items_batch(ids, fields=[
            "System.Id", "System.Title", "System.State",
            "System.WorkItemType", "System.AssignedTo", "System.IterationPath",
        ])
        resultado = []
        for tc in tcs:
            f = tc.get("fields", {})
            resultado.append({
                "id": str(tc.get("id")),
                "title": f.get("System.Title", ""),
                "tipo": f.get("System.WorkItemType", ""),
                "estado": f.get("System.State", ""),
                "responsable": _identidad(f.get("System.AssignedTo")),
                "sprint": f.get("System.IterationPath", ""),
            })
        # Ordenar por id para estabilidad
        resultado.sort(key=lambda t: int(t["id"]))
        return resultado

    def web_url(self, wid) -> str:
        """URL de la pagina web (editor) de un work item, para enlazar el bug."""
        from urllib.parse import quote
        return f"{self.base}/{quote(self.project)}/_workitems/edit/{wid}"

    def get_bugs_de_tc(self, tc_work_item) -> list:
        """Devuelve los Bugs vinculados a un Test Case por CUALQUIER relacion
        (Related, Parent/Child, etc.). No depende del nombre del bug.

        Cada bug: {id, title, estado, cerrado(bool), web_url}.
        """
        ids = []
        for r in tc_work_item.get("relations", []):
            url = r.get("url", "")
            # Solo relaciones a otros work items (excluye attachments, etc.)
            if "/_apis/wit/workitems/" in url.lower():
                try:
                    ids.append(int(url.rstrip("/").split("/")[-1]))
                except ValueError:
                    pass
        if not ids:
            return []
        items = self.get_work_items_batch(ids, fields=[
            "System.Id", "System.WorkItemType", "System.State", "System.Title"])
        bugs = []
        for it in items:
            f = it.get("fields", {})
            if f.get("System.WorkItemType") == "Bug":
                estado = f.get("System.State", "")
                bugs.append({
                    "id": str(it.get("id")),
                    "title": f.get("System.Title", ""),
                    "estado": estado,
                    "cerrado": bug_cerrado(estado),
                    "web_url": self.web_url(it.get("id")),
                })
        bugs.sort(key=lambda b: int(b["id"]))
        return bugs

    def get_attachments(self, work_item) -> list:
        """Lista de attachments {name, url} del work item."""
        out = []
        for r in work_item.get("relations", []):
            if r.get("rel") == REL_ATTACHMENT:
                out.append({
                    "name": r.get("attributes", {}).get("name", "archivo"),
                    "url": r.get("url", ""),
                })
        return out

    def download_attachment(self, url, dest_path: Path) -> bool:
        dest_path = Path(dest_path)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        r = self._get(url, {"download": "true"}, stream=True)
        with open(dest_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        return True

    def get_comments(self, wid) -> list:
        """Comentarios (Discussion) de un work item.

        La API de comentarios requiere api-version con sufijo '-preview'.
        """
        url = f"{self.proj_base}/_apis/wit/workItems/{wid}/comments"
        try:
            data = self._get(url, {"api-version": f"{self.api_version}-preview"}).json()
        except AzureDevOpsError:
            return []
        return [{"texto": c.get("text", ""),
                 "autor": _identidad(c.get("createdBy")),
                 "fecha": c.get("createdDate", "")}
                for c in data.get("comments", [])]

    def add_comment(self, wid, texto_html: str) -> dict:
        """Agrega un comentario al Discussion de un work item (escritura).

        Se usa para dejar en el Test Case el enlace de Drive del video que no se
        pudo adjuntar en Azure por tamano. `texto_html` admite HTML (enlaces).
        """
        url = f"{self.proj_base}/_apis/wit/workItems/{wid}/comments"
        return self._request(
            "POST", url,
            params={"api-version": f"{self.api_version}-preview.3"},
            json_body={"text": texto_html}).json()

    # ------------------------------------------------------------------
    # Vista consolidada de la HU
    # ------------------------------------------------------------------
    def get_hu_completa(self, hu_id) -> dict:
        """
        Trae todo lo necesario para certificar una HU:
        datos de cabecera + test cases + attachments + #comentarios.
        """
        wi = self.get_work_item(hu_id, expand="relations")
        f = wi.get("fields", {})

        modulo = f.get("Custom.ModuloBalu", "")
        return {
            "id": str(wi.get("id")),
            "title": f.get("System.Title", ""),
            "tipo": f.get("System.WorkItemType", ""),
            "estado": f.get("System.State", ""),
            "sprint": f.get("System.IterationPath", ""),
            "modulo_balu": modulo,
            "carpeta": carpeta_modulo(modulo),
            "aprobador_qa": _identidad(f.get("Custom.AprobadorQA")),
            "responsable": _identidad(f.get("System.AssignedTo")),
            "descripcion": f.get("System.Description", ""),
            "criterios_aceptacion": f.get("Microsoft.VSTS.Common.AcceptanceCriteria", ""),
            "num_comentarios": f.get("System.CommentCount", 0),
            "test_cases": self.get_test_cases(wi),
            "attachments": self.get_attachments(wi),
        }


# ----------------------------------------------------------------------
# Self-test
# ----------------------------------------------------------------------
def _selftest(hu_id):
    cli = AzureDevOpsClient()
    print(f"\n== HU {hu_id} (en vivo desde Azure) ==")
    hu = cli.get_hu_completa(hu_id)
    for k in ("title", "tipo", "estado", "sprint", "modulo_balu", "carpeta",
              "aprobador_qa", "responsable", "num_comentarios"):
        v = hu[k]
        print(f"  {k:20}: {str(v)[:70]}")
    print(f"  criterios_aceptacion: {'SI' if hu['criterios_aceptacion'] else 'no'} "
          f"({len(hu['criterios_aceptacion'])} chars HTML)")

    print(f"\n  TEST CASES vinculados: {len(hu['test_cases'])}")
    for tc in hu["test_cases"][:5]:
        print(f"    - {tc['id']} [{tc['estado']}] {tc['title'][:50]}")
    if len(hu["test_cases"]) > 5:
        print(f"    ... y {len(hu['test_cases']) - 5} mas")

    print(f"\n  ATTACHMENTS en la HU: {len(hu['attachments'])}")
    for a in hu["attachments"]:
        print(f"    - {a['name']}")


if __name__ == "__main__":
    import sys
    _selftest(sys.argv[1] if len(sys.argv) > 1 else "322237")
