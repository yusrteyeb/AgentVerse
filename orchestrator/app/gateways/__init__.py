"""Outbound gateways: agents (gRPC), report (SOAP), callback (HTTP). Interfaces + mock implementations."""

from .agents import AgentsGateway, MockAgentsGateway, get_agents_gateway
from .callback import CallbackSender, HttpCallbackSender, LoggingCallbackSender, get_callback_sender
from .report import (
    MockReportGateway,
    ReportGateway,
    ReportGenerationError,
    SoapReportGateway,
    build_report_request,
    get_report_gateway,
)

__all__ = [
    "AgentsGateway",
    "CallbackSender",
    "HttpCallbackSender",
    "LoggingCallbackSender",
    "MockAgentsGateway",
    "MockReportGateway",
    "ReportGateway",
    "ReportGenerationError",
    "SoapReportGateway",
    "build_report_request",
    "get_agents_gateway",
    "get_callback_sender",
    "get_report_gateway",
]
