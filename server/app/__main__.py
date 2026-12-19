"""Starts the server over HTTPS: python -m app"""
import logging
import os

import uvicorn

from .main import CERT_DIR, create_app
from .tls import ensure_certificates


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cert, key = os.environ.get("TLS_CERT"), os.environ.get("TLS_KEY")
    if not (cert and key):
        c, k, _ = ensure_certificates(CERT_DIR)
        cert, key = str(c), str(k)
    uvicorn.run(create_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8443")),
                ssl_certfile=cert, ssl_keyfile=key, proxy_headers=True, log_level="info",
                timeout_keep_alive=30)  # longer than the app keeps idle connections


if __name__ == "__main__":
    main()
