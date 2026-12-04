# report-service/

**Owner:** Chedly Belkhiria

Report Service: a contract-first **SOAP 1.1** service (FastAPI + lxml, port 8003) that generates, stores and serves the PDF feasibility reports.
Contract: `contracts/report.wsdl`; `app/wsdl/report.wsdl` is a byte-identical copy, and a test enforces it. Spec: `docs/ARCHITECTURE.md` §5.4.

## Layout

```
app/
  main.py            FastAPI app: GET /health, GET /soap?wsdl, POST /soap
  config.py          Settings (REPORTS_DIR, REPORTS_DB, PUBLIC_SOAP_URL)
  wsdl/report.wsdl   copy of contracts/report.wsdl (served with soap:address rewritten)
  soap/envelope.py   safe XML parsing, XSD-driven (de)serialisation, SOAP faults
  soap/handlers.py   GenerateReport / GetReport / ListReports + dispatch table
  storage.py         SQLite metadata (table reports) + PDFs in REPORTS_DIR/<reportId>.pdf
  pdf.py             render_report(data) -> PDF bytes (French feasibility report, reportlab platypus)
  styles.py          fonts, colours, paragraph styles
  formatting.py      French labels, number/money/date formatting, text escaping
  fonts/             DejaVuSans (4 styles) + LICENSE-DejaVu.txt
scripts/render_sample.py   renders tests/fixtures/sample_report.json to out/*.local.pdf (+ PNGs)
tests/               pytest: uvicorn in a background thread + zeep client from the served WSDL; PDF rendering
```

## Endpoints

| Method & path | Purpose |
|---|---|
| `GET /health` | `{"status":"ok","service":"report-service"}` |
| `GET /soap?wsdl` | The WSDL (`text/xml; charset=utf-8`), with `soap:address/@location` set to `PUBLIC_SOAP_URL`. Any query containing `wsdl` works. |
| `POST /soap` | SOAP 1.1 endpoint. Dispatch uses the first child of `soap:Body`; `SOAPAction` is accepted but not required. |

## Operations (document/literal wrapped, namespace `http://agentverse.local/report/v1`)

| Operation | Request → Response | Notes |
|---|---|---|
| `GenerateReport` | `GenerateReportRequest` → `reportId, fileName, sizeBytes, createdAt` | Renders and stores the PDF. **Idempotent per `analysisId`**: a second call returns the same `reportId`, overwrites the file and refreshes `sizeBytes` / `createdAt`. File name: `agentverse-<slug-of-title>-<yyyyMMdd>.pdf` (ASCII slug, UTC date). |
| `GetReport` | `reportId` → `reportId, projectId, fileName, content (base64), createdAt` | `REPORT_NOT_FOUND` if unknown or the file is missing. |
| `ListReports` | `projectId` → `report[]` (`reportId, analysisId, fileName, sizeBytes, createdAt`) | Newest first; empty list for an unknown project. |

Faults are standard SOAP 1.1 `soap:Fault`, always returned with HTTP 500:

| `faultcode` | `faultstring` | When |
|---|---|---|
| `soap:Client` | `REPORT_NOT_FOUND` | Unknown `reportId` |
| `soap:Client` | `INVALID_REQUEST: <reason>` | Malformed XML, DOCTYPE, body over 5 MB, not a SOAP 1.1 envelope, unknown operation, missing field (`missing field section[0].metric[1].unit`), bad number, empty id, `overallScore` outside 0–100, unknown `verdict`, negative `budget` |
| `soap:Server` | `Internal server error` | Anything unexpected (logged with a stack trace) |

XML safety:
- The parser runs with `resolve_entities=False`, `no_network=True`, `load_dtd=False` and `huge_tree=False`.
- Any `<!DOCTYPE>` is rejected, which blocks XXE and billion-laughs attacks.
- Bodies over 5 MB are refused while they are being read.

## The PDF report

`render_report(data)` takes the parsed `GenerateReportRequest` (keys = XSD names) and renders an A4 report in French:
- **Layout:** white background, teal `#1F7A8C` headings and rules, 2 cm margins.
- **Footer:** "AgentVerse — Rapport de faisabilité" on the left and "page X / Y" on the right, on every page.

Contents, in order:
1. Header: project title; sector · target market · budget (`85 000 TND`) · horizon; generation date (`1er décembre 2026`, UTC); analysis id.
2. Verdict box: `64 / 100` and « Favorable » (green) / « Favorable sous conditions » (amber) / « Défavorable » (red).
3. "Le projet" (description), plus a grey **Analyse partielle** notice when `missingAgent` is not empty.
4. Synthèse exécutive.
5. Scores par dimension: horizontal bar chart coloured by score band (≥ 70 green, 50–69 amber, < 50 red), then a table (Dimension, Score, Confiance).
6. One section per agent, in the order financial, technical, market, risk: score and confidence, summary, key-metrics table, findings with Élevé/Moyen/Faible tags (HIGH first), and recommendations. The risk section uses "Risques identifiés" / "Mesures de réduction" instead.
7. Risques clés, Prochaines étapes.

Robustness:
- **Escaping:** all user and LLM text is escaped, so `<`, `>` and `&` are shown literally and never interpreted.
- **Page flow:** long texts wrap and flow across pages, a finding stays with its detail, and headings never end a page.
- **Empty data:** empty lists show "—".

Number formatting: thousands use a narrow no-break space and decimals use a comma (`38,5 %`). Units are shown as `mois`, `personnes`, `/ 5`, or the currency code.

**Fonts:** the built-in Helvetica only covers WinAnsi, so it can't draw the narrow no-break space or `≈ → ≥`. DejaVuSans is therefore bundled in `app/fonts/` (Bitstream Vera / DejaVu license, `LICENSE-DejaVu.txt`). It renders `é è à ç ô œ € ’ « »` and those symbols.

Preview the report:

```powershell
.\.venv\Scripts\python scripts\render_sample.py --png
# -> out\sample-full.local.pdf (5 pages), out\sample-partial.local.pdf (3 pages) + one PNG per page
```

`out/` is gitignored.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `REPORTS_DIR` | `./data/reports` | PDF files (`<reportId>.pdf`) |
| `REPORTS_DB` | `./data/reports.db` | SQLite metadata |
| `PUBLIC_SOAP_URL` | `http://localhost:8003/soap` | Endpoint advertised in the served WSDL (compose: `http://report-service:8003/soap`) |

Folders and the table are created automatically at startup.

## Install / run / test (PowerShell)

```powershell
cd C:\dev\agentverse\report-service
python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --port 8003 --reload
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m zeep http://localhost:8003/soap?wsdl     # lists the 3 operations
```

## Raw SOAP example (`GetReport` with `Invoke-WebRequest`)

```powershell
$body = @'
<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"
               xmlns:tns="http://agentverse.local/report/v1">
  <soap:Body>
    <tns:GetReportRequest>
      <tns:reportId>PUT-A-REPORT-ID-HERE</tns:reportId>
    </tns:GetReportRequest>
  </soap:Body>
</soap:Envelope>
'@
try {
  $r = Invoke-WebRequest http://localhost:8003/soap -Method Post -UseBasicParsing `
    -ContentType 'text/xml; charset=utf-8' `
    -Headers @{ SOAPAction = '"http://agentverse.local/report/v1/GetReport"' } -Body $body
  $xml = [xml]$r.Content
  $b64 = $xml.Envelope.Body.GetReportResponse.content
  [IO.File]::WriteAllBytes("$PWD\report.local.pdf", [Convert]::FromBase64String($b64))
} catch {
  # A fault comes back as HTTP 500, so Invoke-WebRequest throws. Rewind and read the response body.
  $stream = $_.Exception.Response.GetResponseStream(); $stream.Position = 0
  $fault = ([xml](New-Object IO.StreamReader($stream)).ReadToEnd()).Envelope.Body.Fault
  "$($fault.faultcode): $($fault.faultstring)"     # e.g. soap:Client: REPORT_NOT_FOUND
}
```

With zeep (Python):

```python
from zeep import Client
client = Client("http://localhost:8003/soap?wsdl")
info = client.service.GenerateReport(analysisId="a-1", projectId="p-1", projectTitle="Drone agricole", ...)
pdf = client.service.GetReport(reportId=info.reportId).content          # bytes, starts with %PDF
client.service.ListReports(projectId="p-1")
```

The type prefix in zeep is `ns0`, not `tns`: `client.get_element("ns0:GenerateReportRequest")`.

## Docker

```powershell
docker build -t agentverse-report report-service          # from C:\dev\agentverse
docker run -p 8003:8003 -v agentverse-reports:/data agentverse-report
```

The image sets `REPORTS_DIR=/data/reports` and `REPORTS_DB=/data/reports.db` and declares the `/data` volume.
