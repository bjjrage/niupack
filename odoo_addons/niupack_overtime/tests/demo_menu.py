"""Local demo launcher. Set NIUPACK_DEMO_ODOO_SHELL to the isolated Odoo shell command."""
import argparse
import base64
import io
import re
import subprocess
import threading
import time
from html import escape
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from urllib.parse import parse_qs, urlsplit

import requests
import zxingcpp
from bs4 import BeautifulSoup
from PIL import Image

from demo_session import create_demo_session


ROLES = {
    "produccion": ("Producción", "/web#action=niupack_overtime.action_batch"),
    "jose": ("José", "/my/overtime"),
    "ana": ("Ana", "/my/overtime"),
    "rrhh": ("RR. HH.", "/web#action=niupack_overtime.action_records"),
}
MARK = re.compile(r"/my/overtime/mark/[A-Za-z0-9_-]{43}")
TABLET = re.compile(r"/niupack/overtime/tablet(?:/\d+|/code|/status/\d+)?")
PUBLIC = re.compile(r"/(?:web/assets/[\w./-]+|web/static/[\w./-]+|website/translations/[a-f0-9]+|logo\.png|web/image/website/\d+/favicon)")


class Menu(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # QR codes and session values stay out of request logs.

    def reply(self, status, body=b"", content_type="text/html; charset=utf-8", **headers):
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def page(self, title, content, status=200):
        html = (f'<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" '
                f'content="width=device-width, initial-scale=1"><title>{title}</title>'
                '<style>body{font:18px system-ui;margin:2rem}li,button{padding:.6rem}a{color:#714b67}</style>'
                f'<main><h1>{title}</h1>{content}</main></html>')
        self.reply(status, html.encode())

    def do_GET(self):
        self.handle_demo(False)

    def do_POST(self):
        self.handle_demo(True)

    def handle_demo(self, post):
        try:
            self.dispatch(post)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except (requests.RequestException, RuntimeError, ValueError, OSError, subprocess.SubprocessError):
            self.page("Odoo no pudo responder", '<a href="">Volver a consultar</a>', 503)

    def dispatch(self, post):
        cfg = self.server
        host = self.headers.get("Host", "")
        path = urlsplit(self.path).path
        if cfg.mobile:
            valid = host == cfg.phone
        else:
            valid = host == cfg.menu or host in cfg.role_hosts
        if not valid or not self.path.startswith("/") or self.path.startswith("//") or ".." in self.path:
            return self.send_error(403)
        if post and self.headers.get("Origin", "http://" + host) != "http://" + host:
            return self.send_error(403)
        size = int(self.headers.get("Content-Length", 0))
        if not 0 <= size <= 16384:
            return self.send_error(413)
        data = self.rfile.read(size) if post else None
        if host in cfg.role_hosts and not post and path == "/entrar":
            role = cfg.role_hosts[host]
            session = create_demo_session(role, cfg.base)
            dest = "http://" + host.split(":")[0] + ":" + str(cfg.odoo_port) + ROLES[role][1]
            return self.reply(303, Location=dest, **{"Set-Cookie": f"session_id={session}; HttpOnly; SameSite=Lax; Path=/"})
        if not cfg.mobile and host != cfg.menu:
            return self.send_error(404)
        if not cfg.mobile and not post and path == "/":
            links = [(ROLES[role][0], f"http://{alias}/entrar") for alias, role in cfg.role_hosts.items()]
            links.insert(1, ("Tablet", "/tablet"))
            return self.page("Horas extra", "<ul>" + "".join(f'<li><a href="{url}">{label}</a></li>' for label, url in links) + "</ul>")
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        name = cfg.cookie
        sid = cookie[name].value if name in cookie else ""
        if not cfg.mobile and not post and path in ("/tablet", "/niupack/overtime/tablet/code"):
            sid = create_demo_session("tablet", cfg.base)
            return self.reply(303, Location="/niupack/overtime/tablet", **{"Set-Cookie": f"{name}={sid}; HttpOnly; SameSite=Lax; Path=/"})
        if cfg.mobile and path == "/perfil" and post:
            form = parse_qs(data.decode())
            dest = form.get("dest", [""])[0]
            role = form.get("role", [""])[0]
            if not MARK.fullmatch(dest) or cfg.codes.get(dest, 0) < time.monotonic() or role not in ("jose", "ana"):
                return self.page("QR vencido", "Generá otro en la tablet.", 410)
            sid = create_demo_session(role, cfg.base)
            return self.reply(303, Location=dest, **{"Set-Cookie": f"{name}={sid}; HttpOnly; SameSite=Lax; Path=/"})
        if cfg.mobile and not sid and not post and MARK.fullmatch(path):
            if cfg.codes.get(path, 0) < time.monotonic():
                return self.page("QR vencido", "Generá otro en la tablet.", 410)
            return self.page("Perfil de prueba", f'<form action="/perfil" method="post"><input type="hidden" name="dest" '
                             f'value="{escape(path)}"><button name="role" value="jose">José</button> '
                             '<button name="role" value="ana">Ana</button></form>')
        asset = not post and PUBLIC.fullmatch(path)
        allowed = (MARK.fullmatch(path) or (not post and re.fullmatch(r"/my/overtime(?:/page/\d+)?", path))
                   or re.fullmatch(r"/my/overtime/correction/\d+", path)) if cfg.mobile else TABLET.fullmatch(path)
        if not asset and not (allowed and sid):
            if allowed and not cfg.mobile and not post:
                return self.reply(303, Location="/tablet")
            return self.send_error(403)
        headers = {"Host": cfg.phone if path.endswith("/tablet/code") else host,
                   "Content-Type": self.headers.get("Content-Type", ""), "Accept-Encoding": "identity"}
        if not asset:
            headers["Cookie"] = "session_id=" + sid
        with requests.Session() as upstream:
            upstream.trust_env = False
            result = upstream.request("POST" if post else "GET", cfg.base + self.path, headers=headers,
                                      data=data, allow_redirects=False, timeout=(5, 180))
        if not cfg.mobile and post and path.endswith("/tablet/code") and result.ok:
            image = BeautifulSoup(result.content, "html.parser").find("img", alt="Código QR de marcación")
            if image:
                code = zxingcpp.read_barcode(Image.open(io.BytesIO(base64.b64decode(image["src"].split(",", 1)[1]))))
                if not code or urlsplit(code.text).netloc != cfg.phone:
                    raise ValueError("Invalid demo QR")
                now = time.monotonic()
                for key, expiry in list(cfg.codes.items()):
                    if expiry < now:
                        cfg.codes.pop(key, None)
                cfg.codes[urlsplit(code.text).path] = now + 90
        extra = {}
        if "Location" in result.headers:
            loc = urlsplit(result.headers["Location"])
            if loc.path == "/web/login" and not cfg.mobile:
                return self.reply(303, Location="/tablet")
            extra["Location"] = loc.path + ("?" + loc.query if loc.query else "")
        self.reply(result.status_code, result.content, result.headers.get("Content-Type", "text/html"), **extra)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--odoo-port", type=int, required=True)
    parser.add_argument("--lan-ip", type=IPv4Address, required=True)
    args = parser.parse_args()
    if not args.lan_ip.is_private:
        parser.error("Use a private local IP")
    port = args.odoo_port
    codes = {}
    servers = []
    for mobile, ip, listen in [(False, "127.0.0.1", port + 3), (True, str(args.lan_ip), port + 2)]:
        server = ThreadingHTTPServer((ip, listen), Menu)
        server.mobile = mobile
        server.codes = codes
        server.odoo_port = port
        server.menu = f"127.0.0.1:{port + 3}"
        server.phone = f"{args.lan_ip}:{port + 2}"
        server.base = f"http://127.0.0.1:{port}"
        server.cookie = f"niupack_{'mobile' if mobile else 'tablet'}_{port}"
        server.role_hosts = {f"{role}.r{port}.localhost:{port + 3}": role for role in ROLES}
        servers.append(server)
    threading.Thread(target=servers[1].serve_forever, daemon=True).start()
    servers[0].serve_forever()
