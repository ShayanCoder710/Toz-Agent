import { tr } from "./i18n.js";

const PLACEHOLDER = "\u0000";

function escapeHtml(value) {
    return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;");
}

function safeUrl(url) {
    const value = String(url || "").trim();
    return /^https?:\/\//i.test(value) ? value : null;
}

function inline(source) {
    const codes = [];
    let text = String(source).replace(/`([^`\n]+)`/g, (_, code) => {
        codes.push(code);
        return `${PLACEHOLDER}C${codes.length - 1}${PLACEHOLDER}`;
    });
    text = escapeHtml(text);
    text = text.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (match, label, url) => {
        const safe = safeUrl(url);
        if (!safe) return match;
        return `<a href="${safe}" target="_blank" rel="noopener noreferrer">${label}</a>`;
    });
    text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    text = text.replace(/__([^_]+)__/g, "<strong>$1</strong>");
    text = text.replace(/~~([^~]+)~~/g, "<del>$1</del>");
    text = text.replace(/(^|[^*\w])\*([^*\n]+)\*/g, "$1<em>$2</em>");
    return text.replace(new RegExp(`${PLACEHOLDER}C(\\d+)${PLACEHOLDER}`, "g"), (_, index) => {
        const code = escapeHtml(codes[Number(index)]);
        return `<code dir="ltr">${code}</code>`;
    });
}

function codeBlockHtml(block) {
    const lang = escapeHtml(block.lang || "code");
    const label = tr("copy_code");
    return (
        `<div class="md-code">` +
        `<div class="md-code-head"><span class="md-lang">${lang}</span>` +
        `<button type="button" class="md-copy" aria-label="${label}" title="${label}">` +
        `<i class="bi bi-copy" aria-hidden="true"></i></button></div>` +
        `<pre><code dir="ltr">${escapeHtml(block.code)}</code></pre></div>`
    );
}

function renderList(items) {
    let html = "";
    const stack = [];
    for (const item of items) {
        const tag = item.ordered ? "ol" : "ul";
        while (stack.length && item.indent < stack[stack.length - 1].indent) {
            html += `</${stack.pop().tag}>`;
        }
        if (!stack.length || item.indent > stack[stack.length - 1].indent) {
            html += `<${tag}>`;
            stack.push({ indent: item.indent, tag });
        } else if (stack[stack.length - 1].tag !== tag) {
            html += `</${stack.pop().tag}><${tag}>`;
            stack.push({ indent: item.indent, tag });
        }
        html += `<li>${inline(item.text)}</li>`;
    }
    while (stack.length) {
        html += `</${stack.pop().tag}>`;
    }
    return html;
}

function splitRow(line) {
    return line
        .trim()
        .replace(/^\|/, "")
        .replace(/\|$/, "")
        .split("|")
        .map((cell) => cell.trim());
}

function isTableDivider(line) {
    return /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$/.test(line);
}

function isListLine(line) {
    return /^(\s*)([-*+]|\d+[.)])\s+/.test(line);
}

function parseListLine(line) {
    const match = line.match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
    return {
        indent: match[1].replaceAll("\t", "    ").length,
        ordered: /\d/.test(match[2]),
        text: match[3],
    };
}

export function renderMarkdown(source) {
    const codeBlocks = [];
    let text = String(source || "").replace(/\r\n?/g, "\n");
    text = text.replace(/```([^\n`]*)\n?([\s\S]*?)(```|$)/g, (_, lang, code) => {
        codeBlocks.push({ lang: lang.trim(), code: code.replace(/\n$/, "") });
        return `\n\n${PLACEHOLDER}B${codeBlocks.length - 1}${PLACEHOLDER}\n\n`;
    });
    const lines = text.split("\n");
    const out = [];
    let index = 0;

    while (index < lines.length) {
        const line = lines[index];

        if (!line.trim()) {
            index += 1;
            continue;
        }

        const blockMatch = line.trim().match(new RegExp(`^${PLACEHOLDER}B(\\d+)${PLACEHOLDER}$`));
        if (blockMatch) {
            out.push(codeBlockHtml(codeBlocks[Number(blockMatch[1])]));
            index += 1;
            continue;
        }

        const heading = line.match(/^(#{1,6})\s+(.+?)\s*#*\s*$/);
        if (heading) {
            const level = Math.min(heading[1].length, 4);
            out.push(`<h${level}>${inline(heading[2])}</h${level}>`);
            index += 1;
            continue;
        }

        if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
            out.push("<hr>");
            index += 1;
            continue;
        }

        if (line.includes("|") && index + 1 < lines.length && isTableDivider(lines[index + 1])) {
            const header = splitRow(line);
            const rows = [];
            index += 2;
            while (index < lines.length && lines[index].includes("|") && lines[index].trim()) {
                rows.push(splitRow(lines[index]));
                index += 1;
            }
            let table = "<table><thead><tr>";
            for (const cell of header) table += `<th>${inline(cell)}</th>`;
            table += "</tr></thead><tbody>";
            for (const row of rows) {
                table += "<tr>";
                for (let col = 0; col < header.length; col += 1) {
                    table += `<td>${inline(row[col] || "")}</td>`;
                }
                table += "</tr>";
            }
            table += "</tbody></table>";
            out.push(table);
            continue;
        }

        if (/^\s*>/.test(line)) {
            const parts = [];
            while (index < lines.length && /^\s*>/.test(lines[index])) {
                parts.push(lines[index].replace(/^\s*>\s?/, ""));
                index += 1;
            }
            out.push(`<blockquote>${inline(parts.join("\n")).replaceAll("\n", "<br>")}</blockquote>`);
            continue;
        }

        if (isListLine(line)) {
            const items = [];
            while (index < lines.length) {
                const current = lines[index];
                if (isListLine(current)) {
                    const item = parseListLine(current);
                    index += 1;
                    while (
                        index < lines.length &&
                        lines[index].trim() &&
                        !isListLine(lines[index]) &&
                        /^\s+/.test(lines[index]) &&
                        !lines[index].trim().startsWith("```")
                    ) {
                        item.text += " " + lines[index].trim();
                        index += 1;
                    }
                    items.push(item);
                } else if (!current.trim()) {
                    break;
                } else {
                    break;
                }
            }
            out.push(renderList(items));
            continue;
        }

        const paragraph = [];
        while (index < lines.length) {
            const current = lines[index];
            if (
                !current.trim() ||
                current.trim().startsWith(PLACEHOLDER) ||
                /^(#{1,6})\s+/.test(current) ||
                isListLine(current) ||
                /^\s*>/.test(current) ||
                /^\s*([-*_])(\s*\1){2,}\s*$/.test(current) ||
                (current.includes("|") && index + 1 < lines.length && isTableDivider(lines[index + 1]))
            ) {
                break;
            }
            paragraph.push(inline(current));
            index += 1;
        }
        if (paragraph.length) {
            out.push(`<p>${paragraph.join("<br>")}</p>`);
        }
    }

    return out.join("");
}
