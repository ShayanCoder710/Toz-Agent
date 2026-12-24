const lang = window.TOZ_LANG || "fa";
const dict = window.TOZ_I18N || {};

export const LANG = lang;
export const LOCALE = lang === "fa" ? "fa-IR" : "en-US";

export function tr(key, params = {}) {
    let text = dict[key] ?? key;
    for (const [name, value] of Object.entries(params)) {
        text = text.replaceAll(`{${name}}`, String(value));
    }
    return text;
}

export function num(value) {
    return Number(value).toLocaleString(LOCALE);
}
