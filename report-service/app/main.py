"""FastAPI application exposing the SOAP 1.1 Report Service on /soap."""

import logging
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse
from lxml import etree
from starlette.concurrency import run_in_threadpool

from app.config import Settings, get_settings
from app.soap import handlers
from app.soap.envelope import MAX_BODY_BYTES, SoapFault, build_fault, client_fault
from app.storage import ReportStorage

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s - %(message)s"
WSDL_PATH = Path(__file__).parent / "wsdl" / "report.wsdl"
WSDL_SOAP_NS = "http://schemas.xmlsoap.org/wsdl/soap/"
XML_MEDIA_TYPE = "text/xml; charset=utf-8"

log = logging.getLogger(__name__)


@lru_cache
def served_wsdl(public_soap_url: str) -> bytes:
    """The contract WSDL with soap:address/@location rewritten to PUBLIC_SOAP_URL."""
    tree = etree.parse(str(WSDL_PATH), parser=etree.XMLParser(resolve_entities=False, no_network=True))
    for address in tree.iter(f"{{{WSDL_SOAP_NS}}}address"):
        address.set("location", public_soap_url)
    return etree.tostring(tree, xml_declaration=True, encoding="utf-8")


async def read_limited_body(request: Request) -> bytes:
    """Read the body, refusing anything above MAX_BODY_BYTES without buffering it all."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise client_fault("request body exceeds 5 MB")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise client_fault("request body exceeds 5 MB")
        chunks.append(chunk)
    return b"".join(chunks)


def fault_response(fault: SoapFault) -> Response:
    return Response(content=build_fault(fault), status_code=500, media_type=XML_MEDIA_TYPE)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)

    app = FastAPI(title="AgentVerse Report Service", version="1.0.0")
    app.state.settings = settings
    app.state.storage = ReportStorage(settings.reports_dir, settings.reports_db)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "report-service"}

    @app.get("/soap", tags=["soap"], summary="WSDL (GET /soap?wsdl)")
    def get_wsdl(request: Request) -> Response:
        if "wsdl" not in request.url.query.lower():
            return PlainTextResponse("SOAP endpoint: POST SOAP 1.1 envelopes here; WSDL at /soap?wsdl", status_code=400)
        return Response(content=served_wsdl(settings.public_soap_url), media_type=XML_MEDIA_TYPE)

    @app.post("/soap", tags=["soap"], summary="SOAP 1.1 endpoint (GenerateReport, GetReport, ListReports)")
    async def soap_endpoint(request: Request) -> Response:
        try:
            body = await read_limited_body(request)
            # Parsing and PDF rendering are CPU/disk-bound: keep them off the event loop.
            content = await run_in_threadpool(handlers.dispatch, body, app.state.storage)
        except SoapFault as fault:
            log.info("SOAP fault %s: %s", fault.code, fault.string)
            return fault_response(fault)
        except Exception:
            log.exception("Unexpected error while handling a SOAP request")
            return fault_response(SoapFault("Server", "Internal server error"))
        return Response(content=content, media_type=XML_MEDIA_TYPE)

    log.info("Report Service ready (reports_dir=%s, public_soap_url=%s)", settings.reports_dir, settings.public_soap_url)
    return app


app = create_app()
