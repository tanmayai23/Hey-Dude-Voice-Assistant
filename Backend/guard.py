"""Keeps other websites out of the app.

The window talks to Python through a local web address, and any website open in a browser on this PC can
try to reach that address too. Only requests made by the app's own page get past this check.
"""
from urllib.parse import urlparse

HOSTS = ("localhost", "127.0.0.1")
PAGE_RULES = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
              "font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self' ws://{host}; "
              "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def allowed(environ):
    host, origin = environ.get("HTTP_HOST", ""), environ.get("HTTP_ORIGIN")
    if urlparse("//" + host).hostname not in HOSTS:  # a website whose own name was pointed at this PC
        return False
    if environ.get("HTTP_SEC_FETCH_SITE") in ("cross-site", "same-site"):
        return False
    if origin is None:  # browsers always name the page that opens a connection or sends data
        return "wsgi.websocket" not in environ and environ.get("REQUEST_METHOD") in ("GET", "HEAD")
    return origin == f"http://{host}"


def protect(app):
    """Wrap the web app so that every request is checked first."""
    def guarded(environ, start_response):
        socket = environ.get("wsgi.websocket")
        if not allowed(environ):
            print(f"🛡️  Refused a request from {environ.get('HTTP_ORIGIN') or environ.get('HTTP_HOST')!r}")
            if socket:
                socket.close()
                return []
            start_response("403 Forbidden", [("Content-Type", "text/plain")])
            return [b"Not allowed."]

        def start(status, headers, *more):
            names = {name.lower() for name, _ in headers}
            extra = {"Content-Security-Policy": PAGE_RULES.format(host=environ["HTTP_HOST"]), "X-Frame-Options": "DENY",
                     "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
            return start_response(status, headers + [(k, v) for k, v in extra.items() if k.lower() not in names], *more)
        return app(environ, start)
    return guarded
