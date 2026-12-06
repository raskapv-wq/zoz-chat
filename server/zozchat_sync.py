#!/opt/venvs/matrix-synapse/bin/python
"""PVR: синхронизация групп ЗОЗ Чата с доменом zoz.local (раз в 2 минуты, systemd timer).

- пространство «ЗОЗ» и комната «Весь завод» — для всех активных сотрудников;
- комната на каждую группу домена «Отдел …» (OU=ZOZ) — состав по членству в группе;
- перевели в другой отдел — переносится в другую комнату;
- отключили в домене — убирается из комнат отделов и «Весь завод», сеансы закрываются.
Свои группы сотрудников не трогает. Работает только с теми, кто уже входил в чат.
"""
import json
import os
import ssl
import sys
import time
import urllib.parse
import urllib.request

import ldap3

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pvr_zoz_auth import localpart  # noqa: E402

HS = "http://127.0.0.1:8008"
DOMAIN = "zoz.local"
STATE = "/var/lib/zozchat/state.json"
TOKEN = "/root/pvr/admin.token"
CFG = "/root/pvr/sync.json"
BASE = "OU=ZOZ,DC=zoz,DC=local"
DISABLED = 2
LOG = "/var/log/zozchat-sync.log"


def log(msg):
    with open(LOG, "a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def api(method, path, body=None, token=None, _try=0):
    req = urllib.request.Request(HS + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + (token or TOK)})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        if e.code == 429 and _try < 5:
            time.sleep(3)
            return api(method, path, body, token, _try + 1)
        raise RuntimeError(f"{method} {path}: {e.code} {e.read()[:200]!r}")


def q(s):
    return urllib.parse.quote(s, safe="")


def ldap_state(cfg):
    tls = ldap3.Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=cfg["ca"])
    srv = ldap3.Server(cfg["uri"], use_ssl=True, tls=tls, connect_timeout=5)
    c = ldap3.Connection(srv, cfg["bind_dn"], cfg["bind_password"], auto_bind=True)
    c.search(BASE, "(objectClass=group)", attributes=["cn", "objectGUID"])
    depts = {str(e.objectGUID): {"name": str(e.cn)[len("Отдел "):].strip() or str(e.cn),
                                  "dn": e.entry_dn}
             for e in c.entries if str(e.cn).startswith("Отдел ")}
    c.search(BASE, "(objectClass=user)",
             attributes=["sAMAccountName", "displayName", "userAccountControl", "memberOf"])
    users = {}
    for e in c.entries:
        sam = str(e.sAMAccountName)
        member_of = set(e.memberOf.values) if e.memberOf else set()
        users[localpart(sam)] = {
            "sam": sam, "name": str(e.displayName) if e.displayName else sam,
            "active": not (int(e.userAccountControl.value or 0) & DISABLED),
            "depts": {g for g, d in depts.items() if d["dn"] in member_of}}
    c.unbind()
    return depts, users


def make_room(name, topic, space=None, is_space=False, avatar=None):
    body = {"name": name, "topic": topic, "preset": "private_chat", "visibility": "private",
            "power_level_content_override": {"users_default": 0, "invite": 100, "kick": 100,
                                             "state_default": 100, "events_default": 0},
            "initial_state": []}
    if is_space:
        body["creation_content"] = {"type": "m.space"}
    if avatar:
        body["initial_state"].append({"type": "m.room.avatar", "state_key": "", "content": {"url": avatar}})
    rid = api("POST", "/_matrix/client/v3/createRoom", body)["room_id"]
    if space:
        api("PUT", f"/_matrix/client/v3/rooms/{q(space)}/state/m.space.child/{q(rid)}",
            {"via": [DOMAIN], "suggested": True})
        api("PUT", f"/_matrix/client/v3/rooms/{q(rid)}/state/m.space.parent/{q(space)}",
            {"via": [DOMAIN], "canonical": True})
    log(f"создана комната {name} {rid}")
    return rid


def save(st):
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w"), ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def members(rid):
    r = api("GET", f"/_synapse/admin/v1/rooms/{q(rid)}/members")
    return set(r.get("members", []))


def join(uid, rid):
    api("POST", f"/_synapse/admin/v1/join/{q(rid)}", {"user_id": uid})


def kick(uid, rid, why):
    api("POST", f"/_matrix/client/v3/rooms/{q(rid)}/kick", {"user_id": uid, "reason": why})


def main():
    global TOK
    TOK = open(TOKEN).read().strip()
    cfg = json.load(open(CFG))
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    admin = api("GET", "/_matrix/client/v3/account/whoami")["user_id"]
    depts, users = ldap_state(cfg)
    av = st.get("avatar")

    if not st.get("space"):
        st["space"] = make_room("ЗОЗ", "Златоустовский оружейный завод", is_space=True, avatar=av)
        save(st)
    if not st.get("all"):
        st["all"] = make_room("Весь завод", "Общий чат всех сотрудников", st["space"], avatar=av)
        save(st)
    rooms = st.setdefault("depts", {})
    for g, d in depts.items():
        if g not in rooms:
            rooms[g] = {"rid": make_room(d["name"], "Группа отдела, состав — по домену",
                                         st["space"]), "name": d["name"]}
            save(st)
        elif rooms[g]["name"] != d["name"]:
            api("PUT", f"/_matrix/client/v3/rooms/{q(rooms[g]['rid'])}/state/m.room.name/",
                {"name": d["name"]})
            rooms[g]["name"] = d["name"]
    save(st)

    mx = api("GET", "/_synapse/admin/v2/users?guests=false&deactivated=false&limit=1000")["users"]
    local = {u["name"]: u for u in mx if u["name"] != admin}
    cache = {}

    def mem(rid):
        if rid not in cache:
            cache[rid] = members(rid)
        return cache[rid]

    for uid in local:
        lp = uid[1:].split(":")[0]
        u = users.get(lp)
        if u is None:
            continue  # локальная учётка, не из домена
        want = set()
        if u["active"]:
            want = {st["space"], st["all"]} | {rooms[g]["rid"] for g in u["depts"] if g in rooms}
        managed = {st["space"], st["all"]} | {r["rid"] for r in rooms.values()}
        for rid in want:
            if uid not in mem(rid):
                join(uid, rid)
                log(f"{u['sam']} -> {rid}")
        for rid in managed - want:
            if uid in mem(rid):
                kick(uid, rid, "Изменился отдел или учётка отключена в домене")
                log(f"{u['sam']} убран из {rid}")
        if not u["active"]:
            devs = api("GET", f"/_synapse/admin/v2/users/{q(uid)}/devices").get("devices", [])
            if devs:
                api("POST", f"/_synapse/admin/v2/users/{q(uid)}/delete_devices",
                    {"devices": [d["device_id"] for d in devs]})
                log(f"{u['sam']} отключён в домене: сеансы закрыты")
        cur = local[uid].get("displayname")
        if u["name"] and cur != u["name"]:
            api("PUT", f"/_synapse/admin/v2/users/{q(uid)}", {"displayname": u["name"]})


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        log(f"ОШИБКА: {e}")
        raise
