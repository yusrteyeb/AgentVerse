from pathlib import Path

import httpx
from lxml import etree

REPO = Path(__file__).resolve().parents[2]
SERVICE_WSDL = REPO / "report-service" / "app" / "wsdl" / "report.wsdl"
CONTRACT_WSDL = REPO / "contracts" / "report.wsdl"
WSDL_SOAP_NS = "http://schemas.xmlsoap.org/wsdl/soap/"


def test_wsdl_is_byte_identical_to_contract():
    assert SERVICE_WSDL.read_bytes() == CONTRACT_WSDL.read_bytes()


def test_served_wsdl_has_rewritten_location(live_server):
    for url in (live_server.wsdl_url, f"{live_server.soap_url}?WSDL", f"{live_server.soap_url}?singleWsdl"):
        response = httpx.get(url)
        assert response.status_code == 200
        assert response.headers["content-type"] == "text/xml; charset=utf-8"
        tree = etree.fromstring(response.content)
        locations = [a.get("location") for a in tree.iter(f"{{{WSDL_SOAP_NS}}}address")]
        assert locations == [live_server.soap_url]


def test_get_soap_without_wsdl_query_is_400(live_server):
    assert httpx.get(live_server.soap_url).status_code == 400


def test_health(live_server):
    response = httpx.get(f"{live_server.base_url}/health")
    assert response.json() == {"status": "ok", "service": "report-service"}
