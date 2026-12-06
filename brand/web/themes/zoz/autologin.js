/* PVR «ЗОЗ Чат»: вход по учётке Windows без браузера.
   Если сотрудник ещё не вошёл — спрашиваем у сервера одноразовый пропуск (Kerberos делает сам движок программы)
   и входим им. Не получилось (ПК не в домене) — остаётся обычный экран входа. */
(function () {
  try {
    var HS = "https://chat.zoz.pvrit.ru";
    if (localStorage.getItem("mx_user_id") || localStorage.getItem("mx_has_access_token")) return;
    if (location.search.indexOf("loginToken=") >= 0) return;
    if (sessionStorage.getItem("zoz_autologin")) return;
    sessionStorage.setItem("zoz_autologin", "1");
    fetch(HS + "/cas/token", { credentials: "include" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        if (!j || !j.loginToken) return;
        localStorage.setItem("mx_sso_hs_url", HS);
        location.replace(location.pathname + "?loginToken=" + encodeURIComponent(j.loginToken) + "#/home");
      })
      .catch(function () {});
  } catch (e) {}
})();
