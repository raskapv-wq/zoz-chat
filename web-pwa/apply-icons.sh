#!/usr/bin/env bash
# ЗОЗ Чат (веб/PWA на базе Cinny): чёткие значки приложения.
# Запуск на сервере чата под root, из папки web-pwa:   bash apply-icons.sh [/путь/к/веб-корню]
# Делает:
#  1) кладёт значки в <корень>/zoz-icons/ (новые имена — телефоны и офлайн-кэш не подсунут старые);
#  2) переписывает icons в manifest.json (обычные 192/512 + отдельные maskable 192/512);
#  3) добавляет в index.html favicon, apple-touch-icon и ссылку на манифест, если их нет;
#  4) ищет в собранном JS/HTML/CSS пути к картинкам значка/логотипа, которых нет на диске
#     (из-за этого в окне «ЗОЗ Чат на телефоне» битая картинка), и кладёт по ним значок;
#  5) меняет байты sw.js (если есть) — телефоны обновят офлайн-кэш.
# Перед правкой всё старое копируется в <корень>/.backup-icons-<дата>/.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="${1:-}"

if [ -z "$ROOT" ]; then
  for base in /var/www /srv /opt /usr/share/nginx; do
    [ -d "$base" ] || continue
    while IFS= read -r m; do
      if grep -q 'ЗОЗ Чат' "$m" 2>/dev/null && [ -f "$(dirname "$m")/index.html" ]; then ROOT="$(dirname "$m")"; break 2; fi
    done < <(find "$base" -maxdepth 5 -name manifest.json -not -path '*/node_modules/*' -not -path '*/dist/update/*' 2>/dev/null)
  done
fi
[ -n "$ROOT" ] && [ -f "$ROOT/manifest.json" ] || { echo "Не нашёл веб-корень чата (manifest.json с «ЗОЗ Чат»). Укажите путь: bash apply-icons.sh /путь"; exit 1; }
echo "Веб-корень: $ROOT"

TS="$(date +%Y%m%d-%H%M%S)"
BK="$ROOT/.backup-icons-$TS"
mkdir -p "$BK"
cp -a "$ROOT/manifest.json" "$ROOT/index.html" "$BK/"
[ -f "$ROOT/sw.js" ] && cp -a "$ROOT/sw.js" "$BK/"
[ -d "$ROOT/zoz-icons" ] && cp -a "$ROOT/zoz-icons" "$BK/"

# 1) значки
install -d "$ROOT/zoz-icons"
install -m 644 "$HERE"/icons/* "$ROOT/zoz-icons/"
install -m 644 "$HERE/icons/favicon.ico" "$ROOT/favicon.ico"

# 2) манифест, 3) index.html, 4) недостающие картинки
python3 - "$ROOT" "$BK" <<'PY'
import json, os, re, shutil, sys
root, bk = sys.argv[1], sys.argv[2]
V = "2"
mf = os.path.join(root, "manifest.json")
m = json.load(open(mf, encoding="utf-8"))
m["icons"] = [
    {"src": f"/zoz-icons/icon-192.png?v={V}", "sizes": "192x192", "type": "image/png", "purpose": "any"},
    {"src": f"/zoz-icons/icon-512.png?v={V}", "sizes": "512x512", "type": "image/png", "purpose": "any"},
    {"src": f"/zoz-icons/icon-maskable-192.png?v={V}", "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
    {"src": f"/zoz-icons/icon-maskable-512.png?v={V}", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
]
m.setdefault("background_color", "#ffffff")
m.setdefault("theme_color", "#1f4e8c")
json.dump(m, open(mf, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("manifest.json: значки обновлены")

ix = os.path.join(root, "index.html")
h = open(ix, encoding="utf-8").read()
h = re.sub(r'\s*<link[^>]+rel="(?:shortcut )?icon"[^>]*>', "", h)
h = re.sub(r'\s*<link[^>]+rel="apple-touch-icon"[^>]*>', "", h)
add = (f'<link rel="icon" href="/favicon.ico?v={V}" sizes="any">'
       f'<link rel="icon" type="image/png" sizes="96x96" href="/zoz-icons/favicon-96.png?v={V}">'
       f'<link rel="apple-touch-icon" href="/zoz-icons/apple-touch-icon.png?v={V}">')
if 'rel="manifest"' not in h:
    add += '<link rel="manifest" href="/manifest.json">'
h = h.replace("</head>", add + "</head>", 1)
open(ix, "w", encoding="utf-8").write(h)
print("index.html: favicon / apple-touch-icon / manifest прописаны")

# пути к картинкам значка/логотипа в сборке, которых нет на диске
pat = re.compile(r'["\'(`]((?:\.{0,2}/)?[A-Za-z0-9_./-]*(?:icon|logo|favicon|zoz|shield)[A-Za-z0-9_./-]*\.(?:png|svg|webp|jpg))')
missing = set()
for d, _, files in os.walk(root):
    if ".backup-icons" in d or "/dist/" in d + "/": continue
    for f in files:
        if not f.endswith((".js", ".html", ".css", ".json")): continue
        try: t = open(os.path.join(d, f), encoding="utf-8", errors="ignore").read()
        except Exception: continue
        for p in pat.findall(t):
            if p.startswith(("http", "//")): continue
            rel = p.lstrip("./") if not p.startswith("/") else p[1:]
            full = os.path.join(root, rel)
            if not os.path.exists(full): missing.add(rel)
src = os.path.join(root, "zoz-icons")
for rel in sorted(missing):
    full = os.path.join(root, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    if rel.endswith(".svg"): shutil.copy(os.path.join(src, "zoz-shield.svg"), full)
    elif "512" in rel: shutil.copy(os.path.join(src, "icon-512.png"), full)
    else: shutil.copy(os.path.join(src, "icon-192.png"), full)
    print("не хватало картинки, положил значок:", "/" + rel)
if not missing: print("битых путей к значкам в сборке не найдено")

# значки по старым путям манифеста (/vector-icons/...) тоже меняем на новые — на случай кэша
old = json.load(open(os.path.join(bk, "manifest.json"), encoding="utf-8")).get("icons", [])
for ic in old:
    rel = ic.get("src", "").split("?")[0].lstrip("/")
    full = os.path.join(root, rel)
    if rel and os.path.exists(full) and rel.endswith(".png"):
        big = "512" in ic.get("sizes", "")
        mask = "maskable" in ic.get("purpose", "")
        name = ("icon-maskable-" if mask else "icon-") + ("512" if big else "192") + ".png"
        shutil.copy(full, os.path.join(bk, rel.replace("/", "_")))
        shutil.copy(os.path.join(src, name), full)
        print("старый значок заменён:", "/" + rel)
PY

# 5) офлайн-кэш
if [ -f "$ROOT/sw.js" ]; then
  printf '\n// zoz-icons v2 %s\n' "$TS" >> "$ROOT/sw.js"
  echo "sw.js: версия изменена — телефоны обновят кэш"
fi

chown -R --reference="$ROOT/index.html" "$ROOT/zoz-icons" "$ROOT/favicon.ico" 2>/dev/null || true
echo
echo "Готово. Резервная копия: $BK"
echo "Проверка: https://chat.zoz.pvrit.ru/zoz-icons/icon-512.png"
echo "На телефоне: удалить «ЗОЗ Чат» с экрана, открыть ссылку в Chrome, установить заново."
