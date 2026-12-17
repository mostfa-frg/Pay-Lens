"""Exercise HTTPS serialization and certificate enforcement on loopback."""

import shutil
import socket
import ssl
import subprocess
import threading
import time

import httpx
import pytest
import uvicorn
from app.services.chat_reports import remote
from app.services.chat_security import Question
from demo.chat_lab import Lab
from bank import service
from starlette.requests import Request


@pytest.mark.skipif(not shutil.which("openssl"), reason="requires OpenSSL")
def test_private_transport(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    monkeypatch.setattr(service, "get_settings", lambda: lab.cfg)
    monkeypatch.setattr(service, "redis_store", lambda _: lab.store)
    monkeypatch.setattr(service, "load_sql", lab.load)

    def cert(label):
        pem = str(tmp_path / (label + ".pem"))
        key = str(tmp_path / (label + ".key"))
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-keyout",
                key,
                "-out",
                pem,
                "-days",
                "1",
                "-subj",
                "/CN=" + label,
                "-addext",
                "subjectAltName=IP:127.0.0.1",
            ],
            check=True,
            capture_output=True,
        )
        return pem, key

    server, secret = cert("server")
    client, key = cert("client")
    cfg = lab.cfg
    cfg.chat_cert, cfg.chat_key, cfg.chat_ca = client, key, server
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    cfg.chat_bank_url = f"https://127.0.0.1:{sock.getsockname()[1]}"
    svc = uvicorn.Server(
        uvicorn.Config(
            service.api,
            ssl_certfile=server,
            ssl_keyfile=secret,
            ssl_ca_certs=client,
            ssl_cert_reqs=ssl.CERT_REQUIRED,
            log_level="error",
            ws="none",
        )
    )
    thread = threading.Thread(target=svc.run, kwargs=dict(sockets=[sock]), daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if svc.started:
                break
            time.sleep(0.01)
        assert svc.started
        with pytest.raises(httpx.TransportError):
            httpx.get(
                cfg.chat_bank_url + "/internal/ready",
                verify=ssl.create_default_context(cafile=server),
                trust_env=False,
                timeout=2,
            )
        q = Question(question="My spending this month")
        h = lab.headers("Nour", q.question)
        request = Request(
            {
                "type": "http",
                "headers": [(b"authorization", h["Authorization"].encode())],
            }
        )
        assert "175.75" in remote(request, q, cfg)["reply"]["answer"]
    finally:
        svc.should_exit = True
        thread.join(timeout=5)
        sock.close()
