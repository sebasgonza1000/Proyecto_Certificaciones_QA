"""
evidencias.py
Descarga de evidencias de Test Cases desde Azure DevOps (Fase 2).

Por cada Test Case descarga a una carpeta propia:
  - Los archivos adjuntos (Attachments): imagenes, PDF, Word, Excel, video, etc.
  - Las imagenes embebidas en los comentarios del Discussion.
  - El texto de los comentarios (evidencia escrita) en un .html consolidado.

Estructura local generada (carpeta de staging antes de subir a Drive):
  {EVIDENCIAS_ROOT}/Evidencias HU{id}/{titulo_del_TC}/
      <attachments...>
      discussion_img_1.png ...
      _discussion.html

Uso:
  py Modulos/Azure_API/evidencias.py 322237
"""

import re
import sys
import html
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# Permitir ejecutar como script: agregar raiz al path
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config_paths import EVIDENCIAS_ROOT
from azure_client import AzureDevOpsClient

_INVALIDOS = r'[<>:"/\\|?*]'


def limpiar_nombre(nombre: str, max_len: int = 150) -> str:
    """Vuelve un texto seguro para usar como nombre de carpeta/archivo en Windows."""
    limpio = re.sub(_INVALIDOS, "_", nombre or "")
    limpio = re.sub(r"\s+", " ", limpio).strip().rstrip(".")
    return limpio[:max_len] or "sin_nombre"


def _extension_de_url(url: str, default: str = ".png") -> str:
    """Intenta deducir la extension del archivo embebido (param fileName=...)."""
    q = parse_qs(urlparse(url).query)
    nombre = (q.get("fileName") or q.get("filename") or [""])[0]
    if "." in nombre:
        return "." + nombre.rsplit(".", 1)[-1]
    return default


class EvidenceManager:
    def __init__(self, client: AzureDevOpsClient = None):
        self.cli = client or AzureDevOpsClient()

    def _imagenes_de_comentarios(self, comentarios) -> list:
        """Extrae URLs de imagenes embebidas en el Discussion.

        Azure puede devolverlas como HTML (<img src="...">) o como Markdown
        (![image.png](.../_apis/wit/attachments/...)).
        """
        urls = []
        vistos = set()
        for c in comentarios:
            texto = c.get("texto", "")

            candidatos = []
            candidatos.extend(re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', texto))
            candidatos.extend(re.findall(r'!\[[^\]]*\]\(([^)]+)\)', texto))

            for src in candidatos:
                src = html.unescape(src)
                if "/_apis/wit/attachments/" in src and src not in vistos:
                    urls.append(src)
                    vistos.add(src)
        return urls

    @staticmethod
    def _nombre_unico(carpeta: Path, base: str, ext: str, usados: set) -> str:
        """Genera un nombre de archivo unico dentro de la carpeta a partir del
        nombre del caso de prueba (base) + extension, agregando _2, _3... si choca."""
        cand = f"{base}{ext}"
        i = 2
        while cand in usados or (carpeta / cand).exists():
            cand = f"{base}_{i}{ext}"
            i += 1
        usados.add(cand)
        return cand

    def descargar_evidencias_tc(self, tc_id, tc_title, carpeta_hu: Path) -> dict:
        """
        Descarga toda la evidencia de un Test Case.

        Convencion:
          - La carpeta del TC se nombra con el ID del caso (ej. '426327').
          - Cada archivo de evidencia se nombra con el NOMBRE del caso de prueba
            (CP_HU..._Nombre), agregando _2, _3... si hay varios.

        La carpeta del TC se limpia al inicio para que una recertificacion no
        acumule copias duplicadas (_2, _3...) de la misma evidencia.
        """
        carpeta = Path(carpeta_hu) / limpiar_nombre(str(tc_id))  # carpeta = ID del caso
        if carpeta.exists():
            for f in carpeta.iterdir():
                if f.is_file():
                    f.unlink()
        carpeta.mkdir(parents=True, exist_ok=True)
        base_nombre = limpiar_nombre(tc_title)                   # archivos = nombre del caso
        usados = set()

        resumen = {"tc": tc_id, "titulo": tc_title, "attachments": 0,
                   "imagenes_discussion": 0, "comentarios": 0, "errores": []}

        # 1. Attachments del Test Case
        wi = self.cli.get_work_item(tc_id, expand="relations")
        for a in self.cli.get_attachments(wi):
            ext = Path(a["name"]).suffix  # conservar la extension original
            destino = carpeta / self._nombre_unico(carpeta, base_nombre, ext, usados)
            try:
                self.cli.download_attachment(a["url"], destino)
                resumen["attachments"] += 1
            except Exception as e:
                resumen["errores"].append(f"attachment {a['name']}: {e}")

        # 2. Discussion: comentarios + imagenes embebidas
        comentarios = self.cli.get_comments(tc_id)
        resumen["comentarios"] = len(comentarios)
        imgs = self._imagenes_de_comentarios(comentarios)
        for url in imgs:
            destino = carpeta / self._nombre_unico(
                carpeta, base_nombre, _extension_de_url(url), usados)
            try:
                self.cli.download_attachment(url, destino)
                resumen["imagenes_discussion"] += 1
            except Exception as e:
                resumen["errores"].append(f"img discussion: {e}")

        # 3. Texto del Discussion como evidencia escrita (con el nombre del caso)
        if comentarios:
            self._guardar_discussion(carpeta, base_nombre, tc_id, tc_title, comentarios)

        return resumen

    @staticmethod
    def _guardar_discussion(carpeta: Path, base_nombre, tc_id, tc_title, comentarios):
        partes = [f"<h2>{html.escape(str(tc_title))} (TC {tc_id})</h2>"]
        for c in comentarios:
            partes.append(
                f"<hr><p><b>{html.escape(c.get('autor',''))}</b> "
                f"&mdash; {html.escape(c.get('fecha',''))}</p>{c.get('texto','')}")
        (carpeta / f"{base_nombre}_discussion.html").write_text(
            "<html><meta charset='utf-8'><body>" + "".join(partes) + "</body></html>",
            encoding="utf-8")

    def descargar_evidencias_hu(self, hu_id, base_dir: Path = None) -> dict:
        """Descarga la evidencia de todos los Test Cases de una HU."""
        hu = self.cli.get_hu_completa(hu_id)
        base = Path(base_dir or EVIDENCIAS_ROOT) / f"Evidencias HU{hu_id}"
        base.mkdir(parents=True, exist_ok=True)

        print(f"\n  HU{hu_id} | {hu['title'][:50]}")
        print(f"  Modulo: {hu['modulo_balu']} ({hu['carpeta']}) | TCs: {len(hu['test_cases'])}")
        print(f"  Carpeta destino: {base}\n")

        resultados = []
        for i, tc in enumerate(hu["test_cases"], 1):
            print(f"  [{i}/{len(hu['test_cases'])}] TC {tc['id']} [{tc['estado']}] "
                  f"{tc['title'][:45]}...", end=" ")
            r = self.descargar_evidencias_tc(tc["id"], tc["title"], base)
            total = r["attachments"] + r["imagenes_discussion"]
            print(f"-> {r['attachments']} adj + {r['imagenes_discussion']} img"
                  + (f"  [{len(r['errores'])} errores]" if r["errores"] else ""))
            resultados.append(r)

        # Resumen
        tot_adj = sum(r["attachments"] for r in resultados)
        tot_img = sum(r["imagenes_discussion"] for r in resultados)
        tcs_con_evidencia = sum(1 for r in resultados
                                if r["attachments"] + r["imagenes_discussion"] > 0)
        print(f"\n  RESUMEN: {tcs_con_evidencia}/{len(resultados)} TCs con evidencia | "
              f"{tot_adj} attachments + {tot_img} imagenes de Discussion")
        return {"hu": hu_id, "carpeta": str(base), "test_cases": resultados,
                "tcs_con_evidencia": tcs_con_evidencia}


if __name__ == "__main__":
    hu = sys.argv[1] if len(sys.argv) > 1 else "322237"
    EvidenceManager().descargar_evidencias_hu(hu)
