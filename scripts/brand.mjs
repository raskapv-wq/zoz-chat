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
if (!html.includes("themes/zoz/extra.css")) {
    html = html.replace("</head>", '<link rel="stylesheet" href="themes/zoz/extra.css"></head>');
}
fs.writeFileSync(idx, html);
must(html.includes("themes/zoz/extra.css"), "не удалось подключить extra.css");
console.log("веб-часть:", web);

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
