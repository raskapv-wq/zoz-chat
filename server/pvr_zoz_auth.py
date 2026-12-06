"""PVR: вход в ЗОЗ Чат по учётке домена zoz.local.

Логины домена кириллические (ЗайковАС), а адрес Matrix допускает только латиницу.
Модуль проверяет пароль в домене (LDAPS bind пользователя) и сопоставляет
сотруднику латинский адрес: ЗайковАС -> @zaykovas:zoz.local.
Принимает логин как в Windows (ЗайковАС, ZAVOD\\ЗайковАС, ЗайковАС@zoz.local)
и латинский вариант (zaykovas). Отключённые в домене не входят.
"""
import logging
import ssl

import ldap3
from twisted.internet import threads

LOG = logging.getLogger("pvr_zoz_auth")
# Ответ контроллера «нужно сменить пароль» (data 773) приходит только при ВЕРНОМ пароле —
# сотрудники перенесены с временным паролем, поэтому такой ответ считаем успешной проверкой.
MUST_CHANGE = ("data 773", "PASSWORD_MUST_CHANGE", "must change")

TR = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
      "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
      "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
      "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
      "я": "ya"}
OK = set("abcdefghijklmnopqrstuvwxyz0123456789._-")
ACTIVE = "(&(objectClass=user)(!(userAccountControl:1.2.840.113556.1.4.803:=2)))"


def localpart(sam: str) -> str:
    s = "".join(TR.get(ch, ch) for ch in sam.lower())
    return "".join(ch for ch in s if ch in OK) or "user"


def clean_login(u: str) -> str:
    u = (u or "").strip()
    if u.startswith("@"):
        u = u[1:].split(":", 1)[0]
    if "\\" in u:
        u = u.split("\\", 1)[1]
    if "@" in u:
        u = u.split("@", 1)[0]
    return u


class WinLogin(object):
    """2026-12-07: внутренний адрес /_synapse/client/pvr/winlogin — одноразовый пропуск (m.login.token)
    для сотрудника, которого служба входа (zozchat-cas) уже узнала по билету Windows.
    Только с общим секретом; nginx снаружи этот адрес не пропускает."""

    def __new__(cls, auth):
        from synapse.http.server import DirectServeJsonResource
        from synapse.http.servlet import parse_json_object_from_request

        class _R(DirectServeJsonResource):
            async def _async_render_POST(self, request):
                body = parse_json_object_from_request(request)
                if not auth.c.get("winlogin_secret") or body.get("secret") != auth.c["winlogin_secret"]:
                    return 403, {"error": "forbidden"}
                sam = str(body.get("login") or "")
                if not sam:
                    return 400, {"error": "no login"}
                uid = await auth.ensure_user(sam, str(body.get("name") or sam))
                token = await auth.api.create_login_token(uid, 2 * 60 * 1000)
                return 200, {"loginToken": token, "user_id": uid}

        return _R()


class ZozAuth:
    def __init__(self, config, api):
        self.api = api
        self.c = config
        api.register_password_auth_provider_callbacks(
            auth_checkers={("m.login.password", ("password",)): self.check_pass})
        if config.get("winlogin_secret"):
            api.register_web_resource("/_synapse/client/pvr/winlogin", WinLogin(self))

    @staticmethod
    def parse_config(config):
        return config

    def _server(self):
        tls = ldap3.Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=self.c["ca"])
        return ldap3.Server(self.c["uri"], use_ssl=True, tls=tls, connect_timeout=5)

    def _find(self, login):
        """Найти активного сотрудника по логину (кириллица или латиница). -> (dn, sam, name) | None"""
        srv = self._server()
        c = ldap3.Connection(srv, self.c["bind_dn"], self.c["bind_password"],
                             auto_bind=True, receive_timeout=10)
        try:
            c.search(self.c["base"], ACTIVE, attributes=["sAMAccountName", "displayName"])
            want = login.lower()
            for e in c.entries:
                sam = str(e.sAMAccountName)
                if sam.lower() == want or localpart(sam) == want:
                    name = str(e.displayName) if e.displayName else sam
                    return e.entry_dn, sam, name
            return None
        finally:
            c.unbind()

    def _check(self, login, password):
        if not login or not password:
            return None
        found = self._find(login)
        if not found:
            return None
        dn, sam, name = found
        c = ldap3.Connection(self._server(), dn, password, receive_timeout=10)
        try:
            if not c.bind():
                msg = str((c.result or {}).get("message", ""))
                if any(m.lower() in msg.lower() for m in MUST_CHANGE):
                    LOG.info("вход с временным паролем (нужно сменить): %s", sam)
                    return sam, name
                return None
        finally:
            c.unbind()
        return sam, name

    async def check_pass(self, username, login_type, login_dict):
        login = clean_login(username)
        res = await threads.deferToThread(self._check, login, login_dict.get("password"))
        if not res:
            return None
        sam, name = res
        return await self.ensure_user(sam, name), None

    async def ensure_user(self, sam, name):
        lp = localpart(sam)
        uid = self.api.get_qualified_user_id(lp)
        if not await self.api.check_user_exists(uid):
            uid = await self.api.register_user(localpart=lp, displayname=name)
        # вход без пароля (CAS) должен попадать в ту же учётку: привязка внешнего ID (если уже есть — не страшно)
        try:
            await self.api.record_user_external_id("cas", lp, uid)
        except Exception:  # noqa: BLE001
            pass
        return uid
