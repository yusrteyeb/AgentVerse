"""Raw POSTs: XML safety, malformed requests and fault format."""

import httpx
import pytest
from lxml import etree

SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
TNS = "http://agentverse.local/report/v1"
HEADERS = {"Content-Type": "text/xml; charset=utf-8"}


def post(live_server, body: bytes | str) -> httpx.Response:
    data = body.encode("utf-8") if isinstance(body, str) else body
    return httpx.post(live_server.soap_url, content=data, headers=HEADERS, timeout=30)


def fault_of(response: httpx.Response) -> tuple[str, str]:
    assert response.status_code == 500
    assert response.headers["content-type"] == "text/xml; charset=utf-8"
    tree = etree.fromstring(response.content)
    fault = tree.find(f"{{{SOAP}}}Body/{{{SOAP}}}Fault")
    return fault.findtext("faultcode"), fault.findtext("faultstring")


def envelope(inner: str) -> str:
    return f'<soap:Envelope xmlns:soap="{SOAP}" xmlns:tns="{TNS}"><soap:Body>{inner}</soap:Body></soap:Envelope>'


def test_doctype_with_entity_is_rejected_and_not_expanded(live_server, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET-CONTENT")
    body = (
        f'<?xml version="1.0"?>\n<!DOCTYPE foo [ <!ENTITY xxe SYSTEM "{secret.as_uri()}"> '
        '<!ENTITY greeting "EXPANDED-ENTITY"> ]>\n'
        + envelope("<tns:GetReportRequest><tns:reportId>&xxe;&greeting;</tns:reportId></tns:GetReportRequest>")
    )
    response = post(live_server, body)
    code, string = fault_of(response)
    assert code == "soap:Client"
    assert string == "INVALID_REQUEST: DTD / DOCTYPE is not allowed"
    assert b"TOP-SECRET-CONTENT" not in response.content
    assert b"EXPANDED-ENTITY" not in response.content


def test_billion_laughs_is_rejected(live_server):
    entities = '<!ENTITY lol "lol">' + "".join(
        f'<!ENTITY lol{i} "{("&lol" + (str(i - 1) if i > 1 else "") + ";") * 10}">' for i in range(1, 10)
    )
    body = f"<!DOCTYPE lolz [{entities}]>" + envelope(
        "<tns:GetReportRequest><tns:reportId>&lol9;</tns:reportId></tns:GetReportRequest>"
    )
    code, string = fault_of(post(live_server, body))
    assert code == "soap:Client"
    assert string.startswith("INVALID_REQUEST:")


def test_body_over_5_mb_is_rejected(live_server):
    padding = "x" * (5 * 1024 * 1024 + 10)
    body = envelope(f"<tns:GetReportRequest><tns:reportId>{padding}</tns:reportId></tns:GetReportRequest>")
    code, string = fault_of(post(live_server, body))
    assert (code, string) == ("soap:Client", "INVALID_REQUEST: request body exceeds 5 MB")


@pytest.mark.parametrize(
    "body,reason",
    [
        ("", "empty request body"),
        ("<not-closed>", "malformed XML"),
        ("<foo/>", "not a SOAP 1.1 Envelope"),
        (f'<soap:Envelope xmlns:soap="{SOAP}"/>', "missing soap:Body"),
        (envelope(""), "empty soap:Body"),
        (envelope(f'<tns:DeleteEverythingRequest xmlns:tns="{TNS}"/>'), "unknown operation DeleteEverythingRequest"),
        (envelope('<GetReportRequest xmlns="urn:other"><reportId>x</reportId></GetReportRequest>'),
         "unknown operation GetReportRequest"),
        (envelope("<tns:GetReportRequest/>"), "missing field reportId"),
        (envelope("<tns:ListReportsRequest><tns:projectId> </tns:projectId></tns:ListReportsRequest>"),
         "projectId must not be empty"),
    ],
)
def test_client_faults(live_server, body, reason):
    code, string = fault_of(post(live_server, body))
    assert code == "soap:Client"
    assert string.startswith(f"INVALID_REQUEST: {reason}")


def test_invalid_number_is_a_client_fault(live_server):
    inner = (
        "<tns:GenerateReportRequest>"
        + "".join(f"<tns:{n}>x</tns:{n}>" for n in ("analysisId", "projectId", "projectTitle", "projectDescription",
                                                      "sector", "targetMarket"))
        + "<tns:budget>beaucoup</tns:budget>"
        + "</tns:GenerateReportRequest>"
    )
    code, string = fault_of(post(live_server, envelope(inner)))
    assert (code, string) == ("soap:Client", "INVALID_REQUEST: invalid double value for budget")


def test_unqualified_children_are_tolerated(live_server):
    body = envelope("<tns:ListReportsRequest><projectId>nobody</projectId></tns:ListReportsRequest>")
    response = post(live_server, body)
    assert response.status_code == 200
    assert b"ListReportsResponse" in response.content
