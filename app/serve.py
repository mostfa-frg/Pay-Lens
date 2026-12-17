"""Require peer certificates from a private, role-specific issuing CA."""

import os
import ssl
import uvicorn


def serve(target):
    uvicorn.run(
        target,
        host="0.0.0.0",
        port=8000,
        access_log=False,
        proxy_headers=False,
        ssl_certfile=os.environ["SERVER_CERT"],
        ssl_keyfile=os.environ["SERVER_KEY"],
        ssl_ca_certs=os.environ["CLIENT_CA"],
        ssl_cert_reqs=ssl.CERT_REQUIRED,
    )


if __name__ == "__main__":
    serve("app.main:app")
