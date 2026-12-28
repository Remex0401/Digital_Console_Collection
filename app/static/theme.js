"use strict";

(() => {
    const key = "gamevault.theme";
    const system = matchMedia("(prefers-color-scheme: dark)");
    let preference = "system";
    try {
        const saved = localStorage.getItem(key);
        if (saved === "light" || saved === "dark") preference = saved;
    } catch { /* The theme can still be changed for this visit. */ }

    function applyTheme() {
        const dark = preference === "dark" || (preference === "system" && system.matches);
        document.documentElement.dataset.theme = dark ? "dark" : "light";
        document.querySelector('meta[name="theme-color"]').content = dark ? "#0e151d" : "#18212d";
    }

    applyTheme();
    system.addEventListener("change", applyTheme);
    document.addEventListener("DOMContentLoaded", () => {
        const select = document.getElementById("theme-select");
        select.value = preference;
        select.addEventListener("change", () => {
            preference = select.value;
            applyTheme();
            try {
                if (preference === "system") localStorage.removeItem(key);
                else localStorage.setItem(key, preference);
            } catch { /* The current theme is already applied. */ }
        });
    });
})();
