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
if (!html.includes("themes/zoz/autologin.js")) {
    html = html.replace("</head>", '<script src="themes/zoz/autologin.js"></script></head>');
}
if (!html.includes("themes/zoz/extra.css")) {
    html = html.replace("</head>", '<link rel="stylesheet" href="themes/zoz/extra.css"></head>');
}
fs.writeFileSync(idx, html);
must(html.includes("themes/zoz/extra.css"), "не удалось подключить extra.css");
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

const emPath = path.join(ed, "src", "electron-main.ts");
let em = fs.readFileSync(emPath, "utf8");
const emAnchor = 'app.commandLine.appendSwitch("--enable-usermedia-screen-capturing");';
must(em.includes(emAnchor), "не найдено место вставки в electron-main.ts");
if (!em.includes("auth-server-allowlist")) {
    em = em.replace(emAnchor, emAnchor + '\napp.commandLine.appendSwitch("auth-server-allowlist", "chat.zoz.pvrit.ru,chat.zoz.local"); // PVR: вход по учётке Windows');
}
fs.writeFileSync(emPath, em);
console.log("electron-main.ts: auth-server-allowlist");
