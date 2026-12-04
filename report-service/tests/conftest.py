"""Fixtures: the real app served by uvicorn in a background thread, with temporary storage."""

import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
import uvicorn
from zeep import Client

from app.config import Settings
from app.main import create_app


@dataclass
class LiveServer:
    base_url: str
    settings: Settings

    @property
    def soap_url(self) -> str:
        return f"{self.base_url}/soap"

    @property
    def wsdl_url(self) -> str:
        return f"{self.base_url}/soap?wsdl"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def live_server(tmp_path_factory) -> Iterator[LiveServer]:
    data = tmp_path_factory.mktemp("report-data")
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    settings = Settings(
        reports_dir=str(data / "reports"),
        reports_db=str(data / "reports.db"),
        public_soap_url=f"{base_url}/soap",
    )
    server = uvicorn.Server(uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("uvicorn did not start")
        time.sleep(0.05)
    yield LiveServer(base_url=base_url, settings=settings)
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="session")
def soap_client(live_server) -> Client:
    """zeep client built from the WSDL served by the running service."""
    return Client(live_server.wsdl_url)
