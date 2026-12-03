"""SOAP 1.1 envelopes: safe parsing, XSD-driven (de)serialisation, faults.

The message shapes below mirror the XSD embedded in app/wsdl/report.wsdl (docs/ARCHITECTURE.md §5.4).
"""

import base64
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from lxml import etree

SOAP_ENV_NS = "http://schemas.xmlsoap.org/soap/envelope/"
TNS = "http://agentverse.local/report/v1"
MAX_BODY_BYTES = 5 * 1024 * 1024


# --------------------------------------------------------------------------- faults

class SoapFault(Exception):
    """A SOAP 1.1 fault. `code` is "Client" or "Server"."""

    def __init__(self, code: str, string: str):
        super().__init__(string)
        self.code = code
        self.string = string


def client_fault(reason: str) -> SoapFault:
    return SoapFault("Client", f"INVALID_REQUEST: {reason}")


REPORT_NOT_FOUND = "REPORT_NOT_FOUND"


# --------------------------------------------------------------------------- XSD shapes

@dataclass(frozen=True)
class Field:
    name: str
    type: "str | tuple[Field, ...]"   # XSD simple type name, or the fields of a complex type
    many: bool = False                # minOccurs=0 maxOccurs=unbounded


FINDING = (Field("title", "string"), Field("detail", "string"), Field("severity", "string"))
METRIC = (Field("name", "string"), Field("value", "double"), Field("unit", "string"))
AGENT_SECTION = (
    Field("agent", "string"),
    Field("score", "int"),
    Field("summary", "string"),
    Field("confidence", "double"),
    Field("finding", FINDING, many=True),
    Field("recommendation", "string", many=True),
    Field("metric", METRIC, many=True),
)
REPORT_INFO = (
    Field("reportId", "string"),
    Field("analysisId", "string"),
    Field("fileName", "string"),
    Field("sizeBytes", "long"),
    Field("createdAt", "dateTime"),
)

GENERATE_REPORT_REQUEST = (
    Field("analysisId", "string"),
    Field("projectId", "string"),
    Field("projectTitle", "string"),
    Field("projectDescription", "string"),
    Field("sector", "string"),
    Field("targetMarket", "string"),
    Field("budget", "double"),
    Field("currency", "string"),
    Field("horizonMonths", "int"),
    Field("overallScore", "int"),
    Field("verdict", "string"),
    Field("executiveSummary", "string"),
    Field("section", AGENT_SECTION, many=True),
    Field("keyRisk", "string", many=True),
    Field("nextStep", "string", many=True),
    Field("missingAgent", "string", many=True),
)
GENERATE_REPORT_RESPONSE = (
    Field("reportId", "string"),
    Field("fileName", "string"),
    Field("sizeBytes", "long"),
    Field("createdAt", "dateTime"),
)
GET_REPORT_REQUEST = (Field("reportId", "string"),)
GET_REPORT_RESPONSE = (
    Field("reportId", "string"),
    Field("projectId", "string"),
    Field("fileName", "string"),
    Field("content", "base64Binary"),
    Field("createdAt", "dateTime"),
)
LIST_REPORTS_REQUEST = (Field("projectId", "string"),)
LIST_REPORTS_RESPONSE = (Field("report", REPORT_INFO, many=True),)


# --------------------------------------------------------------------------- parsing

def _parser() -> etree.XMLParser:
    # No entity expansion, no network access, no DTD loading, bounded tree.
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        huge_tree=False,
        load_dtd=False,
        dtd_validation=False,
        remove_blank_text=True,
    )


def parse_envelope(body: bytes) -> etree._Element:
    """Return the operation element (first child of soap:Body), or raise a Client fault."""
    if len(body) > MAX_BODY_BYTES:
        raise client_fault("request body exceeds 5 MB")
    if not body.strip():
        raise client_fault("empty request body")
    try:
        root = etree.fromstring(body, parser=_parser())
    except etree.XMLSyntaxError as exc:
        raise client_fault(f"malformed XML ({exc.msg})") from None
    if root.getroottree().docinfo.doctype:
        raise client_fault("DTD / DOCTYPE is not allowed")
    if root.tag != f"{{{SOAP_ENV_NS}}}Envelope":
        raise client_fault("not a SOAP 1.1 Envelope")
    soap_body = root.find(f"{{{SOAP_ENV_NS}}}Body")
    if soap_body is None:
        raise client_fault("missing soap:Body")
    operation = next((child for child in soap_body if isinstance(child.tag, str)), None)
    if operation is None:
        raise client_fault("empty soap:Body")
    return operation


def local_name(element: etree._Element) -> str:
    return etree.QName(element).localname


def _children(element: etree._Element, name: str) -> list[etree._Element]:
    # elementFormDefault="qualified": children are in TNS; unqualified ones are tolerated too.
    return [
        child for child in element
        if isinstance(child.tag, str)
        and etree.QName(child).localname == name
        and etree.QName(child).namespace in (TNS, None)
    ]


def _convert(text: str | None, xsd_type: str, path: str) -> Any:
    raw = text or ""
    try:
        if xsd_type == "string":
            return raw
        value = raw.strip()
        if xsd_type in ("int", "long"):
            return int(value)
        if xsd_type == "double":
            number = float(value)
            if not math.isfinite(number):
                raise ValueError
            return number
        if xsd_type == "base64Binary":
            return base64.b64decode(value, validate=True)
        if xsd_type == "dateTime":
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        raise client_fault(f"invalid {xsd_type} value for {path}") from None
    raise SoapFault("Server", f"unsupported XSD type {xsd_type}")


def parse_fields(element: etree._Element, fields: tuple[Field, ...], prefix: str = "") -> dict[str, Any]:
    """XML element -> dict keyed by XSD element names; repeated elements become lists."""
    data: dict[str, Any] = {}
    for field in fields:
        path = f"{prefix}{field.name}"
        nodes = _children(element, field.name)
        if not field.many:
            if not nodes:
                raise client_fault(f"missing field {path}")
            nodes = nodes[:1]
        values = []
        for index, node in enumerate(nodes):
            item_path = f"{path}[{index}]" if field.many else path
            if isinstance(field.type, tuple):
                values.append(parse_fields(node, field.type, prefix=f"{item_path}."))
            else:
                values.append(_convert(node.text, field.type, item_path))
        data[field.name] = values if field.many else values[0]
    return data


# --------------------------------------------------------------------------- serialisation

def _format(value: Any, xsd_type: str) -> str:
    if xsd_type == "string":
        return str(value)
    if xsd_type in ("int", "long"):
        return str(int(value))
    if xsd_type == "double":
        return repr(float(value))
    if xsd_type == "base64Binary":
        return base64.b64encode(value).decode("ascii")
    if xsd_type == "dateTime":
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    raise ValueError(f"unsupported XSD type {xsd_type}")


def build_fields(parent: etree._Element, data: dict[str, Any], fields: tuple[Field, ...]) -> None:
    for field in fields:
        value = data.get(field.name)
        for item in (value or []) if field.many else [value]:
            child = etree.SubElement(parent, f"{{{TNS}}}{field.name}")
            if isinstance(field.type, tuple):
                build_fields(child, item, field.type)
            else:
                child.text = _format(item, field.type)


def _envelope() -> tuple[etree._Element, etree._Element]:
    envelope = etree.Element(f"{{{SOAP_ENV_NS}}}Envelope", nsmap={"soap": SOAP_ENV_NS, "tns": TNS})
    body = etree.SubElement(envelope, f"{{{SOAP_ENV_NS}}}Body")
    return envelope, body


def _serialise(envelope: etree._Element) -> bytes:
    return etree.tostring(envelope, xml_declaration=True, encoding="utf-8")


def build_response(element_name: str, data: dict[str, Any], fields: tuple[Field, ...]) -> bytes:
    envelope, body = _envelope()
    response = etree.SubElement(body, f"{{{TNS}}}{element_name}")
    build_fields(response, data, fields)
    return _serialise(envelope)


def build_fault(fault: SoapFault) -> bytes:
    envelope, body = _envelope()
    node = etree.SubElement(body, f"{{{SOAP_ENV_NS}}}Fault")
    # SOAP 1.1: faultcode / faultstring are unqualified.
    etree.SubElement(node, "faultcode").text = f"soap:{fault.code}"
    etree.SubElement(node, "faultstring").text = fault.string
    return _serialise(envelope)
