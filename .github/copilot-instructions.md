
# Copilot instructions for Proyecto_Certificaciones_QA

- This repo is a Python automation tool that turns an Azure DevOps HU into a QA certification PDF with evidence uploaded to Google Drive.
- The main orchestration entrypoint is `certificar.py`. It runs the full 8-step workflow from Azure + Drive to Excel + PDF.

## Architecture and boundaries

- `certificar.py`: orchestrates the whole flow. It uses:
  - `Modulos/Azure_API/azure_client.py` to talk to Azure DevOps REST APIs.
  - `Modulos/Azure_API/evidencias.py` to download attachments, discussion images, and plain-text discussion evidence.
  - `Modulos/Azure_API/generar_certificacion.py` + `Modulos/Certificaciones/cert_excel.py` to generate the Excel certification from the official template.
  - `Modulos/Drive_API/drive_client.py` and `Modulos/Drive_API/subir_evidencias.py` to upload evidence and PDF to Google Drive.
  - `Modulos/Conversion_PDF/convertir_a_pdf.py` to convert Excel to PDF.

- `config_paths.py` centralizes all file-system paths and routes data files into a sibling `EntregaCerts/` directory. That folder is created automatically when importing `config_paths.py`.
- `Modulos/Azure_API/videos_largos.py` handles oversized local evidence files in `EntregaCerts/Videos_Largos/HU{hu}/{tc_id}` and publishes Drive links back to Azure comments.
- `_Legacy/` contains archived historic code and is not part of the active certification workflow.

## Important patterns

- Azure logic uses relationships, not naming: test cases are linked via `Microsoft.VSTS.Common.TestedBy-Forward`, and bugs are found from any work item relation on the TC.
- A bug is considered resolved only if its state contains `cerrado`, `closed`, or `done`. Open bugs stop certification generation.
- Evidence is uploaded to Drive in a strict folder tree by module:
  - `{Modulo}/Documentos de Certificacion/Evidencias/Evidencias HU{hu}/{tc_folder}`
  - `{Modulo}/Documentos de Certificacion/Certificaciones/Certificacion_QA_HU{hu}.pdf`
- Drive uploads avoid duplicates by checking existing file names in the target folder before uploading.
- Excel links are written as `Ver evidencia` in the XLSX and then re-injected into the exported PDF with `pdfplumber` + `pypdf`, because Excel export often drops hyperlinks.
- Excel generation duplicates the template row at `FILA_PLANTILLA = 21` and preserves merged cells/styles, so any change to the template structure is sensitive.

## Developer workflows

- Install dependencies:
  - `pip install -r requirements.txt`
- Set up secrets from `.env.example` into `.env`; do not commit `.env`, `credentials_drive.json` or `token_drive.json`.
- Verify dynamic paths:
  - `python3 verificar_rutas.py`
- Test Azure access:
  - `python3 Modulos/Azure_API/probar_conexion.py <HU>`
- Authorize Drive:
  - `python3 Modulos/Drive_API/drive_client.py login`
- Validate Drive access:
  - `python3 Modulos/Drive_API/drive_client.py test`
- Run the full certification flow:
  - `python3 certificar.py <HU>`
  - `python3 certificar.py <HU> --test` for `_TEST` Drive suffixes.

## What to edit and what to preserve

- Add new Azure or Drive logic only in the `Modulos/` package.
- Keep `certificar.py` as the single high-level workflow and do not duplicate stage orchestration in other scripts.
- Use `config_paths.py` for any new filesystem paths so the repo remains portable.
- Avoid changing the official Excel template format unless you also update `Modulos/Certificaciones/cert_excel.py` row insertion logic.

## External integration points

- Azure DevOps REST API via `requests` and PAT auth in `Modulos/Azure_API/azure_client.py`.
- Google Drive API via OAuth desktop flow in `Modulos/Drive_API/drive_client.py`.
- PDF conversion uses Excel COM on Windows or LibreOffice headless on macOS/Linux.

## Notes for AI agents

- Do not invent a `tests/` workflow: this repo has no test suite or CI configuration.
- Follow the existing naming and Drive folder conventions: `Evidencias HU{hu}`, `Certificacion_QA_HU{hu}.pdf`, `tc_id` folders and `tc_id_BUG{bug_id}` bundles.
- When modifying certification output, inspect `Modulos/Certificaciones/cert_excel.py`, `Modulos/Azure_API/generar_certificacion.py`, and the template at `Assets/Formatos/Formato Oficial.xlsx`.
- Use `verificar_rutas.py` and `Modulos/Drive_API/drive_client.py test` to validate path and Drive integration changes.
