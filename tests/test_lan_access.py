import http.client
import importlib.util
import ipaddress
import json
import ssl
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import lan_access, web_rag as web


class AccessTests(unittest.TestCase):
    def test_network(self):
        for value in ["0.0.0.0/0", "127.0.0.1/8", "8.8.8.8/24", "192.168.0.1/8",
                      "192.168.0.0/24", "192.168.0.255/24", "10.0.0.1"]:
            with self.assertRaises(ValueError):
                lan_access.interface(value)
        lan = lan_access.interface("192.168.11.23/24")
        self.assertEqual(str(lan.network), "192.168.11.0/24")
        with self.assertRaises(ValueError):
            web.WebServer(("0.0.0.0", 0))

    def start(self, **kwargs):
        server = web.WebServer(("127.0.0.1", 0), **kwargs)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.port = server.server_port
        return server

    def test_default(self):
        self.start()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(conn.close)
        conn.request("GET", "/")
        self.assertEqual(conn.getresponse().status, 200)

    @unittest.skipUnless(importlib.util.find_spec("cryptography"), "LAN dependency")
    def test_https(self):
        ip = ipaddress.IPv4Address("127.0.0.1")
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name) / "tls"
        context = lan_access.tls_context(directory, ip)
        ca = (directory / "ca.cer").read_bytes()
        lan_access.tls_context(directory, ip)
        self.assertEqual(ca, (directory / "ca.cer").read_bytes())
        server = self.start(network={ip}, password="test", context=context)
        self.assertFalse(server.verify_request(None, ("127.0.0.2", 0)))
        client = ssl.create_default_context(cadata=ca)
        auth = {"Authorization": lan_access.credentials("test")}

        def request(path, headers, body=None):
            conn = http.client.HTTPSConnection(str(ip), self.port, context=client, timeout=5)
            try:
                conn.request("GET" if body is None else "POST", path, body, headers)
                response = conn.getresponse()
                return response.status, response.read()
            finally:
                conn.close()

        for path in ["/", "/app.js", "/style.css", "/options"]:
            self.assertEqual(request(path, {})[0], 401)
        self.assertEqual(request("/", {"Authorization": "Basic wrong"})[0], 401)
        self.assertEqual(request("/", auth)[0], 200)
        self.assertEqual(request("/", dict(auth, Host="other"))[0], 403)
        with patch.object(web, "options", return_value={}):
            status, data = request("/options", auth)
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(data)["fixedModel"])
        headers = {"Content-Type": "application/json", "Origin": f"https://{ip}:{self.port}"}
        body = json.dumps({"model": web.defaults().model})
        with patch.object(web, "preview", return_value={"text": "sample"}) as preview:
            self.assertEqual(request("/preview", headers, "{}")[0], 401)
            preview.assert_not_called()
            status, data = request("/preview", dict(headers, **auth), "{}")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(data)["text"], "sample")
        with patch.object(web, "execute", return_value={"answer": "ok"}) as execute:
            self.assertEqual(request("/run", headers, body)[0], 401)
            headers.update(auth)
            self.assertEqual(request("/run", dict(headers, Origin="https://other"), body)[0], 403)
            self.assertEqual(request("/run", auth, body)[0], 403)
            self.assertEqual(request("/run", headers, "{}")[0], 403)
            execute.assert_not_called()
            self.assertEqual(request("/run", headers, body)[0], 200)
            execute.assert_called_once()
