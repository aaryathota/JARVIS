"""
Lock JARVIS's local web servers to this PC.

Both Flask servers used CORS(app) with every origin allowed and no auth, so ANY website open in
your browser could POST to http://localhost:5000/api/shorts (upload to your channel) or
http://127.0.0.1:8000/api/command (run commands). This guard:
  * removes cross-origin access (no CORS headers are sent at all),
  * rejects requests whose Host header is not this machine (blocks DNS-rebinding attacks),
  * rejects state-changing requests (POST/PUT/DELETE) whose Origin/Referer is another site,
  * lets the public tunnel host reach ONLY the Instagram routes Meta needs.
Used by: server.py, dashboard_server.py
"""

import os
from urllib.parse import urlparse

from flask import abort, request

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
PUBLIC_PATH_PREFIXES = ("/instagram/media/", "/instagram/callback")


def _hostname(netloc):
    return (urlparse("//" + (netloc or "")).hostname or "").lower()


def _public_host():
    url = os.getenv("PUBLIC_BASE_URL", "")
    return (urlparse(url).hostname or "").lower() if url and "YOUR_PUBLIC_HOST" not in url else ""


def protect(app):
    @app.before_request
    def _guard():
        host = _hostname(request.host)
        if host not in LOCAL_HOSTS:
            # A public tunnel may only reach the Instagram media/callback routes
            if not (host and host in {_public_host(), os.getenv("JARVIS_TUNNEL_HOST", "").lower()}
                    and request.path.startswith(PUBLIC_PATH_PREFIXES)):
                abort(403)
            return None
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            source = request.headers.get("Origin") or request.headers.get("Referer")
            if source and _hostname(urlparse(source).netloc) not in LOCAL_HOSTS:
                abort(403)
        return None

    @app.after_request
    def _headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    return app
