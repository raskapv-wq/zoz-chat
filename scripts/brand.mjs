// PVR: наложение бренда «ЗОЗ Чат» на исходники Element Desktop перед сборкой.
// Запуск: node zoz/scripts/brand.mjs <папка element-desktop> <папка zoz-chat>
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const [ed, zoz] = process.argv.slice(2).map((p) => path.resolve(p));
const req = createRequire(path.join(ed, "package.json"));
const asar = req("@electron/asar");

function must(cond, msg) {
    if (!cond) {
        console.error("ОШИБКА: " + msg);
        process.exit(1);
    }
}

// 1. Иконки программы, трея и установщика
for (const f of ["icon.ico", "icon.png"]) {
    fs.copyFileSync(path.join(zoz, "brand", f), path.join(ed, "build", f));
    console.log("иконка:", f);
}

// 2. Веб-часть: оформление завода, заголовок окна, своя CSS
const deploys = path.join(ed, "deploys");
const web = fs.readdirSync(deploys).map((d) => path.join(deploys, d)).find((d) => fs.statSync(d).isDirectory());
must(web, "не найдена распакованная веб-часть в deploys/");
fs.cpSync(path.join(zoz, "brand", "web"), web, { recursive: true });
const idx = path.join(web, "index.html");
let html = fs.readFileSync(idx, "utf8");
html = html.replace(/<title>[^<]*<\/title>/, "<title>ЗОЗ Чат</title>");
if (!html.includes("themes/zoz/notify.js")) {
    html = html.replace("</head>", '<script src="themes/zoz/notify.js"></script></head>');
}
if (!html.includes("themes/zoz/autologin.js")) {
    html = html.replace("</head>", '<script src="themes/zoz/autologin.js"></script></head>');
}
if (!html.includes("themes/zoz/extra.css")) {
    html = html.replace("</head>", '<link rel="stylesheet" href="themes/zoz/extra.css"></head>');
}
fs.writeFileSync(idx, html);
must(html.includes("themes/zoz/extra.css"), "не удалось подключить extra.css");
must(html.includes("themes/zoz/notify.js"), "не удалось подключить notify.js");
console.log("веб-часть:", web);

// 2а. Русские строки интерфейса: никаких Element/Matrix, переводим то, что осталось по-английски
const MANUAL = {
    "No chats yet": "Пока нет чатов",
    "Get started by messaging someone or by creating a room": "Напишите коллеге или создайте группу",
    "Get started by messaging someone": "Напишите коллеге",
    "Start chat": "Начать чат",
    "New room": "Новая группа",
};
function brandStr(v) {
    return v
        .replace(/, а не на matrix\.org/g, "")
        .replace(/matrix\.org/g, "сервер завода")
        .replace(/Element( Web| Desktop)?/g, "ЗОЗ Чат")
        .replace(/\bMatrix\b/g, "ЗОЗ Чат");
}
function walk(ru, en) {
    for (const k of Object.keys(en)) {
        const ev = en[k];
        if (ev && typeof ev === "object") {
            if (!ru[k] || typeof ru[k] !== "object") ru[k] = Array.isArray(ev) ? [] : {};
            walk(ru[k], ev);
        } else if (typeof ev === "string" && ru[k] === undefined && MANUAL[ev]) {
            ru[k] = MANUAL[ev];
        }
    }
    for (const k of Object.keys(ru)) {
        if (typeof ru[k] === "string") ru[k] = brandStr(ru[k]);
        else if (ru[k] && typeof ru[k] === "object" && !(k in en)) walk(ru[k], {});
    }
}
const i18n = path.join(web, "i18n");
if (fs.existsSync(i18n)) {
    const files = fs.readdirSync(i18n);
    const enF = files.find((f) => /^en_EN.*\.json$/.test(f)) || files.find((f) => /^en.*\.json$/.test(f));
    const en = enF ? JSON.parse(fs.readFileSync(path.join(i18n, enF), "utf8")) : {};
    for (const f of files.filter((f) => /^ru.*\.json$/.test(f))) {
        const ru = JSON.parse(fs.readFileSync(path.join(i18n, f), "utf8"));
        walk(ru, en);
        fs.writeFileSync(path.join(i18n, f), JSON.stringify(ru));
        console.log("русские строки обработаны:", f);
    }
}

const asarPath = path.join(ed, "webapp.asar");
fs.rmSync(asarPath, { force: true });
await asar.createPackage(web, asarPath);
console.log("webapp.asar пересобран");

// 3. electron-builder: латинское имя exe и значок в «Программы и компоненты»
const ebPath = path.join(ed, "electron-builder.ts");
let eb = fs.readFileSync(ebPath, "utf8");
const anchor = /^( *)appId: variant\.appId,(\r?\n)/m;
const m = eb.match(anchor);
must(m, "не найдено место вставки в electron-builder.ts");
if (!eb.includes('executableName: "ZOZChat"')) {
    const [ind, nl] = [m[1], m[2]];
    eb = eb.replace(
        anchor,
        m[0] +
            ind + 'executableName: "ZOZChat",' + nl +
            ind + 'squirrelWindows: { iconUrl: "https://chat.zoz.pvrit.ru/dist/zozchat.ico", artifactName: "ZOZChat-Setup-${version}.${ext}" },' + nl,
    );
}
fs.writeFileSync(ebPath, eb);
console.log("electron-builder.ts: executableName=ZOZChat");

// --- PVR: правки главного процесса (CRLF-безопасно: переводы строк в шаблонах — \r?\n)
function patch(file, pairs) {
    const fp = path.join(ed, "src", file);
    let src = fs.readFileSync(fp, "utf8");
    for (const [name, re, rep] of pairs) {
        if (src.includes("PVR:" + name)) continue;
        must(re.test(src), `${file}: не найдено место для «${name}»`);
        src = src.replace(re, rep);
    }
    fs.writeFileSync(fp, src);
    console.log(`${file}: ${pairs.map((p) => p[0]).join(", ")}`);
}
const HOSTS = "chat.zoz.pvrit.ru,chat.zoz.local";
patch("electron-main.ts", [
    // вход по учётке Windows: Electron понимает только auth-server-whitelist (+ API сессии ниже)
    ["auth", /app\.commandLine\.appendSwitch\("--enable-usermedia-screen-capturing"\);/,
        `$&\napp.commandLine.appendSwitch("auth-server-whitelist", "${HOSTS}"); // PVR:auth\napp.commandLine.appendSwitch("auth-negotiate-delegate-whitelist", "${HOSTS}");`],
    ["ntlm", /setupMediaAuth\(global\.mainWindow\);/,
        `session.defaultSession.allowNTLMCredentialsForDomains("${HOSTS}"); // PVR:ntlm\n    $&`],
    // значок у часов — всегда
    ["tray", /if \(store\.get\("minimizeToTray"\)\) tray\.create/, "if (true /* PVR:tray */) tray.create"],
    // крестик — всегда прятать к часам (выход только при выключении ПК / обновлении)
    ["close", /if \(!global\.appQuitting && \(tray\.hasTray\(\) \|\| process\.platform === "darwin"\)\)/,
        "if (!global.appQuitting /* PVR:close */)"],
    // «Свернуть» — тоже к часам; при показе из трея — развернуть обратно
    ["minimize", /global\.mainWindow\.on\("closed", \(\) => \{/,
        'global.mainWindow.on("minimize", () => { global.mainWindow?.hide(); }); // PVR:minimize\n    global.mainWindow.on("show", () => { if (global.mainWindow?.isMinimized()) global.mainWindow.restore(); });\n    $&'],
    // Alt+F4 / Ctrl+Q — только спрятать окно
    ["keys", /if \(!exitShortcutPressed \|\| !global\.mainWindow\) return;/,
        "$&\n        if (process.platform !== \"darwin\") { event.preventDefault(); global.mainWindow.hide(); return; } // PVR:keys"],
]);
patch("tray.ts", [
    ["trayquit", /\{\s*label: _t\("action\|quit"\),\s*click: function \(\): void \{\s*app\.quit\(\);\s*\},\s*\},/,
        '{ label: _t("action|quit"), visible: false, enabled: false }, // PVR:trayquit'],
]);
patch("vectormenu.ts", [
    ["menuquit", /role: "quit",(\s*)label: _t\("action\|quit"\),/g, 'visible: false, enabled: false,$1label: _t("action|quit"), // PVR:menuquit'],
]);
patch("settings.ts", [
    // настройку «сворачивать в трей» выключить нельзя
    ["notraydestroy", /tray\.destroy\(\);/, "/* PVR:notraydestroy */"],
]);
