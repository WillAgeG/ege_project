/* Ранняя инициализация темы до первого рендера без inline-скриптов (strict CSP). */
(function () {
  "use strict";
  if (typeof document === "undefined" || typeof localStorage === "undefined") return;
  try {
    var t = localStorage.getItem("vektor-ege:theme");
    if (t === "light" || t === "dark") {
      document.documentElement.dataset.theme = t;
    }
  } catch (e) { /* игнор */ }
})();
