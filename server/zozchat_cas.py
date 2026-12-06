#!/usr/bin/python3
"""PVR: вход в ЗОЗ Чат без пароля — мини-CAS за nginx с Kerberos (SPNEGO).

Браузер на /cas/login отдаёт билет Windows (Negotiate/Kerberos), служба проверяет его
по keytab (HTTP/chat.zoz.pvrit.ru и HTTP/chat.zoz.local) и получает принципал
(ЗайковАС@ZOZ.PVRIT.RU или ...@ZOZ.LOCAL). Ищем такого же активного сотрудника
в zoz.local (OU=ZOZ), выдаём одноразовый билет (60 с) и отправляем браузер обратно
в Synapse. Synapse проверяет билет через /cas/proxyValidate (только с 127.0.0.1).
Слушает 127.0.0.1:8090.
"""
import base64
import html
import json
import secrets
import sys
import threading
import time
import urllib.parse
import urllib.request
import gssapi
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, "/opt/venvs/matrix-synapse/lib/python3.11/site-packages")
from pvr_zoz_auth import ZozAuth, localpart  # noqa: E402

CFG = json.load(open("/root/pvr/sync.json"))
REALMS = {"ZOZ.PVRIT.RU", "ZOZ.LOCAL"}
TTL = 60
TICKETS = {}
LOCK = threading.Lock()
LOG = "/var/log/zozchat-cas.log"
KEYTAB = "/root/pvr/chat.keytab"
SECRET = open("/root/pvr/winlogin.secret").read().strip()
SYNAPSE_WINLOGIN = "http://127.0.0.1:8008/_synapse/client/pvr/winlogin"
ALLOWED_ORIGINS = {"vector://vector", "https://chat.zoz.pvrit.ru", "https://chat.zoz.local"}


class _Api:  # ZozAuth ждёт api — для поиска он не нужен
    def register_password_auth_provider_callbacks(self, **kw):
        pass


AUTH = ZozAuth(CFG, _Api())


def log(msg):
    with open(LOG, "a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def principal_to_sam(p):
    p = (p or "").strip()
    if "@" not in p:
        return None
    sam, realm = p.rsplit("@", 1)
    if realm.upper() not in REALMS or not sam or "/" in sam:
        return None
    return sam


PAGE = """<!doctype html><meta charset="utf-8"><title>ЗОЗ Чат</title>
<body style="font-family:Segoe UI,Arial;background:#27446E;color:#fff;display:flex;
align-items:center;justify-content:center;height:90vh"><div style="background:#fff;color:#1B2533;
padding:32px 40px;border-radius:16px;max-width:460px"><h2 style="color:#27446E;margin-top:0">{t}</h2>
<p>{m}</p></div>"""


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/html; charset=utf-8", loc=None, hdrs=None):
        b = body.encode()
        self.send_response(code)
        for k, v in (hdrs or {}).items():
            self.send_header(k, v)
        if loc:
            self.send_header("Location", loc)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        qs = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/cas/login":
            return self.login(qs)
        if u.path == "/cas/token":
            return self.token()
        if u.path in ("/cas/proxyValidate", "/cas/serviceValidate"):
            return self.validate(qs)
        self._send(404, "not found", "text/plain")

    def login(self, qs):
        service = qs.get("service", "")
        if not service.startswith("https://") or "/_matrix/client/" not in service:
            return self._send(400, PAGE.format(t="Ошибка", m="Неверный адрес возврата."))
        a = self.headers.get("Authorization", "")
        if not a.startswith("Negotiate "):
            return self._send(401, PAGE.format(
                t="Не получилось войти автоматически",
                m="Windows не передала учётку. Закройте это окно и войдите в ЗОЗ Чат по логину и паролю."),
                hdrs={"WWW-Authenticate": "Negotiate"})
        try:
            creds = gssapi.Credentials(usage="accept", store={"keytab": KEYTAB})
            ctx = gssapi.SecurityContext(creds=creds, usage="accept")
            ctx.step(base64.b64decode(a.split(" ", 1)[1]))
            p = str(ctx.initiator_name) if ctx.complete else ""
        except Exception as e:  # noqa: BLE001
            log(f"Kerberos ошибка: {e}")
            p = ""
        sam = principal_to_sam(p)
        found = None
        if sam:
            try:
                found = AUTH._find(sam)
            except Exception as e:  # noqa: BLE001
                log(f"LDAP ошибка: {e}")
        if not found:
            log(f"отказ: {p!r}")
            return self._send(403, PAGE.format(
                t="Не получилось войти автоматически",
                m="Учётка <b>" + html.escape(p or "—") + "</b> не найдена среди сотрудников "
                  "завода или отключена. Закройте это окно и войдите в ЗОЗ Чат по логину и паролю."))
        _, sam, name = found
        t = "ST-" + secrets.token_urlsafe(24)
        with LOCK:
            now = time.time()
            for k in [k for k, v in TICKETS.items() if v[3] < now]:
                TICKETS.pop(k, None)
            TICKETS[t] = (localpart(sam), name, service, now + TTL)
        log(f"вход без пароля: {p} -> {localpart(sam)}")
        sep = "&" if "?" in service else "?"
        self._send(302, "", loc=service + sep + "ticket=" + urllib.parse.quote(t))

    def _whoami(self):
        """Билет Windows из Authorization: Negotiate -> (dn, sam, name) | None; None + 401, если билета нет."""
        a = self.headers.get("Authorization", "")
        if not a.startswith("Negotiate "):
            return None, False
        try:
            creds = gssapi.Credentials(usage="accept", store={"keytab": KEYTAB})
            ctx = gssapi.SecurityContext(creds=creds, usage="accept")
            ctx.step(base64.b64decode(a.split(" ", 1)[1]))
            p = str(ctx.initiator_name) if ctx.complete else ""
        except Exception as e:  # noqa: BLE001
            log(f"Kerberos ошибка: {e}")
            return None, True
        sam = principal_to_sam(p)
        found = None
        if sam:
            try:
                found = AUTH._find(sam)
            except Exception as e:  # noqa: BLE001
                log(f"LDAP ошибка: {e}")
        if not found:
            log(f"отказ (программа): {p!r}")
        return found, True

    def token(self):
        """Для программы «ЗОЗ Чат»: билет Windows -> одноразовый пропуск Matrix (вход без браузера)."""
        origin = self.headers.get("Origin", "")
        cors = {"Access-Control-Allow-Credentials": "true", "Vary": "Origin"}
        if origin in ALLOWED_ORIGINS:
            cors["Access-Control-Allow-Origin"] = origin
        found, tried = self._whoami()
        if not tried:
            return self._send(401, "{}", "application/json", hdrs=dict(cors, **{"WWW-Authenticate": "Negotiate"}))
        if not found:
            return self._send(403, '{"error":"unknown"}', "application/json", hdrs=cors)
        _, sam, name = found
        try:
            req = urllib.request.Request(SYNAPSE_WINLOGIN, method="POST", headers={"Content-Type": "application/json"},
                                         data=json.dumps({"secret": SECRET, "login": sam, "name": name}).encode())
            with urllib.request.urlopen(req, timeout=10) as r:
                tok = json.loads(r.read())["loginToken"]
        except Exception as e:  # noqa: BLE001
            log(f"Synapse не выдал пропуск для {sam}: {e}")
            return self._send(502, '{"error":"synapse"}', "application/json", hdrs=cors)
        log(f"вход без браузера: {sam} -> {localpart(sam)}")
        self._send(200, json.dumps({"loginToken": tok}), "application/json", hdrs=cors)

    def validate(self, qs):
        if self.headers.get("X-Real-IP", "127.0.0.1") != "127.0.0.1":  # nginx тоже пускает только локальных
            return self._send(403, "forbidden", "text/plain")
        with LOCK:
            rec = TICKETS.pop(qs.get("ticket", ""), None)
        ok = rec and rec[3] >= time.time() and rec[2] == qs.get("service", "")
        if not ok:
            body = ('<cas:serviceResponse xmlns:cas="http://www.yale.edu/tp/cas">'
                    '<cas:authenticationFailure code="INVALID_TICKET">bad ticket</cas:authenticationFailure>'
                    '</cas:serviceResponse>')
            return self._send(200, body, "text/xml; charset=utf-8")
        lp, name, _, _ = rec
        body = ('<cas:serviceResponse xmlns:cas="http://www.yale.edu/tp/cas"><cas:authenticationSuccess>'
                f'<cas:user>{html.escape(lp)}</cas:user><cas:attributes>'
                f'<cas:displayName>{html.escape(name)}</cas:displayName>'
                '</cas:attributes></cas:authenticationSuccess></cas:serviceResponse>')
        self._send(200, body, "text/xml; charset=utf-8")


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8090), H).serve_forever()
