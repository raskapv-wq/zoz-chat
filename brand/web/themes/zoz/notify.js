/* PVR «ЗОЗ Чат» 1.0.4: всплывающие уведомления Windows о новых сообщениях включены всегда —
   с текстом сообщения и звуком, без плашки «Включить уведомления». Выполняется до запуска чата:
   Element хранит эти настройки устройства в localStorage. */
(function () {
  try {
    localStorage.setItem("notifications_enabled", "true");
    localStorage.setItem("notifications_body_enabled", "true");
    localStorage.setItem("audio_notifications_enabled", "true");
  } catch (e) {}
})();
