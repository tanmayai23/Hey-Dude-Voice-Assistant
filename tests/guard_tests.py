"""Only the app's own window may talk to it.  Run: python -m unittest tests.guard_tests"""
import unittest
from unittest import mock

from Backend import guard

HOST = "localhost:8006"


def ask(host=HOST, method="GET", **headers):
    """The status and headers a request gets. headers are WSGI names, without HTTP_."""
    environ = {"HTTP_HOST": host, "REQUEST_METHOD": method}
    environ.update({name if name.startswith("wsgi") else "HTTP_" + name: value for name, value in headers.items()})
    seen, app = [], mock.Mock(side_effect=lambda environ, start: start("200 OK", [("Content-Type", "text/html")]) or [b"page"])
    with mock.patch("builtins.print"):
        guard.protect(app)(environ, lambda status, sent, *_: seen.append((status, dict(sent))))
    return app.called, *(seen[0] if seen else (None, {}))


class GuardTests(unittest.TestCase):
    def test_the_app_itself_gets_in(self):
        self.assertTrue(ask()[0])
        self.assertTrue(ask(host="127.0.0.1:8006", method="POST", ORIGIN="http://127.0.0.1:8006")[0])
        self.assertTrue(ask(**{"ORIGIN": "http://" + HOST, "wsgi.websocket": mock.Mock()})[0])

    def test_other_websites_do_not(self):
        for origin in ("https://evil.example", "http://localhost:3000", "http://localhost:8006.evil.example", "null"):
            self.assertEqual(ask(method="POST", ORIGIN=origin)[:2], (False, "403 Forbidden"), origin)
        for site in ("cross-site", "same-site"):
            self.assertFalse(ask(SEC_FETCH_SITE=site)[0], site)
        self.assertFalse(ask(method="POST")[0])  # no origin at all

    def test_a_foreign_connection_is_closed(self):
        for headers in ({"ORIGIN": "https://evil.example"}, {}):
            socket = mock.Mock()
            self.assertFalse(ask(**headers, **{"wsgi.websocket": socket})[0])
            socket.close.assert_called_once()

    def test_a_website_renamed_to_this_pc_does_not(self):
        for host in ("evil.example:8006", "localhost.evil.example:8006", "localhost@evil.example", ""):
            self.assertFalse(ask(host=host, ORIGIN="http://" + host)[0], host)

    def test_pages_cannot_be_embedded(self):
        headers = ask()[2]
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertIn("ws://" + HOST, headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Frame-Options"], "DENY")

    def test_a_stricter_page_rule_is_kept(self):
        sent = {}
        guard.protect(lambda environ, start: start("200 OK", [("Content-Security-Policy", "sandbox")]) or [])(
            {"HTTP_HOST": HOST, "REQUEST_METHOD": "GET"}, lambda status, headers, *_: sent.update(headers))
        self.assertEqual(sent["Content-Security-Policy"], "sandbox")


if __name__ == "__main__":
    unittest.main()
