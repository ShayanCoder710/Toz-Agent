#!/usr/bin/env node
const fs = require("fs");
const path = require("path");

function loadPlaywright() {
    const candidates = [
        "playwright",
        "/usr/share/nodejs/playwright",
        "/usr/lib/node_modules/playwright",
        process.env.APPDATA ? path.join(process.env.APPDATA, "npm", "node_modules", "playwright") : null,
        process.env.HOME ? path.join(process.env.HOME, ".npm-global", "lib", "node_modules", "playwright") : null,
        "/usr/local/lib/node_modules/playwright",
        "/opt/homebrew/lib/node_modules/playwright",
        path.join(__dirname, "node_modules", "playwright"),
    ].filter(Boolean);
    for (const name of candidates) {
        try {
            return require(name);
        } catch {
        }
    }
    throw new Error("playwright is not installed for node");
}

function findBrowser() {
    const candidates = [
        process.env.TOZ_BROWSER_PATH,
        "/opt/helium/chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        process.env.PROGRAMFILES
            ? path.join(process.env.PROGRAMFILES, "Google", "Chrome", "Application", "chrome.exe")
            : null,
        process.env["PROGRAMFILES(X86)"]
            ? path.join(process.env["PROGRAMFILES(X86)"], "Google", "Chrome", "Application", "chrome.exe")
            : null,
        process.env.LOCALAPPDATA
            ? path.join(process.env.LOCALAPPDATA, "Google", "Chrome", "Application", "chrome.exe")
            : null,
        process.env["PROGRAMFILES(X86)"]
            ? path.join(process.env["PROGRAMFILES(X86)"], "Microsoft", "Edge", "Application", "msedge.exe")
            : null,
        process.env.PROGRAMFILES
            ? path.join(process.env.PROGRAMFILES, "Microsoft", "Edge", "Application", "msedge.exe")
            : null,
    ].filter(Boolean);
    for (const item of candidates) {
        if (fs.existsSync(item)) return item;
    }
    return null;
}

async function main() {
    const raw = process.argv[2] || "";
    const input = raw ? JSON.parse(raw) : {};
    const timeout = Math.max(5, Number(input.timeout) || 60) * 1000;
    const { chromium } = loadPlaywright();
    const executablePath = findBrowser();
    const browser = await chromium.launch({
        executablePath: executablePath || undefined,
        args: ["--no-sandbox", "--disable-dev-shm-usage"],
    });
    try {
        const context = await browser.newContext({
            viewport: { width: 1280, height: 900 },
            userAgent:
                "Mozilla/5.0 (" +
                (process.platform === "win32"
                    ? "Windows NT 10.0; Win64; x64"
                    : process.platform === "darwin"
                    ? "Macintosh; Intel Mac OS X 10_15_7"
                    : "X11; Linux x86_64") +
                ") AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        });
        const page = await context.newPage();
        page.setDefaultTimeout(timeout);
        if (input.url) {
            await page.goto(input.url, { waitUntil: "domcontentloaded", timeout });
            await page.waitForTimeout(600);
        }
        const log = [];
        const results = [];
        for (const step of input.steps || []) {
            const action = String(step.action || "").toLowerCase();
            if (action === "goto") {
                await page.goto(step.value || step.selector, { waitUntil: "domcontentloaded", timeout });
                log.push("goto " + (step.value || step.selector));
            } else if (action === "click") {
                await page.click(step.selector, { timeout });
                log.push("click " + step.selector);
            } else if (action === "fill") {
                await page.fill(step.selector, String(step.value ?? ""), { timeout });
                log.push("fill " + step.selector);
            } else if (action === "press") {
                await page.press(step.selector || "body", String(step.value || "Enter"), { timeout });
                log.push("press " + (step.value || "Enter"));
            } else if (action === "wait") {
                if (step.selector) await page.waitForSelector(step.selector, { timeout });
                else await page.waitForTimeout(Math.min(Number(step.value) || 500, 10000));
                log.push("wait " + (step.selector || step.value || 500));
            } else if (action === "text") {
                const text = step.selector
                    ? await page.locator(step.selector).first().innerText({ timeout })
                    : await page.locator("body").innerText();
                results.push(String(text).slice(0, 4000));
            } else {
                throw new Error("unknown step action: " + action);
            }
            await page.waitForTimeout(300);
        }
        const title = await page.title().catch(() => "");
        const finalUrl = page.url();
        let text = "";
        try {
            text = await page.locator("body").innerText({ timeout: 5000 });
        } catch {
            text = "";
        }
        let screenshot = "";
        if (input.screenshot) {
            fs.mkdirSync(path.dirname(input.screenshot), { recursive: true });
            await page.screenshot({ path: input.screenshot, fullPage: true });
            screenshot = input.screenshot;
        }
        process.stdout.write(JSON.stringify({
            title,
            url: finalUrl,
            text: text.slice(0, 12000),
            results,
            log,
            screenshot,
        }));
    } finally {
        await browser.close();
    }
}

main().catch((err) => {
    process.stderr.write(String(err && err.message ? err.message : err));
    process.exit(1);
});
