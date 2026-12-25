import { Eggy } from "./eggy.js";
import { LANG, LOCALE, tr, num } from "./i18n.js";

const $ = (sel) => document.querySelector(sel);
const el = {
    app: $("#app"),
    sidebar: $("#sidebar"),
    scrim: $("#scrim"),
    menuBtn: $("#menuBtn"),
    sidebarClose: $("#sidebarClose"),
    newChatBtn: $("#newChatBtn"),
    convList: $("#convList"),
    convEmpty: $("#convEmpty"),
    convTitle: $("#convTitle"),
    renameBtn: $("#renameBtn"),
    thread: $("#thread"),
    messages: $("#messages"),
    emptyState: $("#emptyState"),
    composer: $("#composer"),
    input: $("#input"),
    sendBtn: $("#sendBtn"),
    charCount: $("#charCount"),
    statsBtn: $("#statsBtn"),
    statsDrawer: $("#statsDrawer"),
    statsClose: $("#statsClose"),
    drawerScrim: $("#drawerScrim"),
    statConversations: $("#statConversations"),
    statMessages: $("#statMessages"),
    statReplies: $("#statReplies"),
    statsChart: $("#statsChart"),
};

const state = {
    conversations: [],
    activeId: null,
    sending: false,
    streaming: false,
    streamBody: null,
    streamText: "",
    chart: null,
};

const fa = (value) => num(value);
const timeFmt = new Intl.DateTimeFormat(LOCALE, { hour: "2-digit", minute: "2-digit" });
const dateFmt = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "long" });
const weekdayFmt = new Intl.DateTimeFormat(LOCALE, { weekday: "short" });

function parseDate(value) {
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? new Date() : d;
}

function relativeTime(value) {
    const date = parseDate(value);
    const diff = Math.max(0, Date.now() - date.getTime());
    const minutes = Math.floor(diff / 60000);
    if (minutes < 1) return tr("just_now");
    if (minutes < 60) return tr("minutes_ago", { count: fa(minutes) });
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return tr("hours_ago", { count: fa(hours) });
    const days = Math.floor(hours / 24);
    if (days === 1) return tr("yesterday");
    if (days < 7) return tr("days_ago", { count: fa(days) });
    return dateFmt.format(date);
}

function clockTime(value) {
    return timeFmt.format(parseDate(value));
}

async function api(url, options = {}) {
    const res = await fetch(url, {
        headers: { "Content-Type": "application/json" },
        ...options,
    });
    let data = null;
    try {
        data = await res.json();
    } catch {
        data = null;
    }
    if (!res.ok) {
        throw new Error((data && data.error) || tr("request_failed"));
    }
    return data;
}

function toast(message, type = "info", title) {
    const titles = {
        success: tr("toast_done"),
        info: tr("toast_info"),
        warning: tr("toast_warning"),
        error: tr("toast_error"),
    };
    Eggy({
        title: title || titles[type] || titles.info,
        message,
        type,
        position: "bottom-right",
        duration: 2800,
        progressBar: false,
    });
}

function scrollToBottom(force = false) {
    const box = el.messages;
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 160;
    if (force || nearBottom) {
        box.scrollTop = box.scrollHeight;
    }
}

function setSidebar(open) {
    el.sidebar.classList.toggle("is-open", open);
    el.scrim.hidden = !open;
    el.menuBtn.setAttribute("aria-expanded", String(open));
}

const isDesktop = () => window.matchMedia("(min-width: 961px)").matches;

function setCollapsed(collapsed) {
    el.app.classList.toggle("is-collapsed", collapsed);
    el.menuBtn.setAttribute("aria-expanded", String(!collapsed));
    el.menuBtn.setAttribute("aria-label", collapsed ? tr("open_conversations") : tr("hide_conversations"));
    try {
        localStorage.setItem("toz_sidebar_collapsed", collapsed ? "1" : "0");
    } catch {
        
    }
}

function renderConversations() {
    el.convList.innerHTML = "";
    el.convEmpty.hidden = state.conversations.length > 0;

    for (const conv of state.conversations) {
        const li = document.createElement("li");
        li.className = "conv-item" + (conv.id === state.activeId ? " is-active" : "");

        const openBtn = document.createElement("button");
        openBtn.type = "button";
        openBtn.className = "conv-open";
        openBtn.setAttribute("aria-current", conv.id === state.activeId ? "true" : "false");

        const title = document.createElement("span");
        title.className = "conv-title";
        title.textContent = conv.title;

        const meta = document.createElement("span");
        meta.className = "conv-meta";
        const count = conv.message_count
            ? `${tr("message_count_meta", { count: fa(conv.message_count) })} · `
            : "";
        meta.textContent = count + relativeTime(conv.updated_at);

        openBtn.append(title, meta);
        openBtn.addEventListener("click", () => {
            openConversation(conv.id);
            setSidebar(false);
        });

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "conv-delete";
        delBtn.setAttribute("aria-label", tr("delete_conv_aria", { title: conv.title }));
        delBtn.innerHTML = '<i class="bi bi-trash3" aria-hidden="true"></i>';
        delBtn.addEventListener("click", () => removeConversation(conv.id, conv.title));

        li.append(openBtn, delBtn);
        el.convList.append(li);
    }
}

function setActiveHeader(title, hasConversation) {
    el.convTitle.textContent = title || tr("new_conversation");
    el.renameBtn.hidden = !hasConversation;
    document.title = hasConversation ? `${title} — ${tr("app_name")}` : tr("app_title");
}

function createMessageNode(message, { streaming = false } = {}) {
    const article = document.createElement("article");
    article.className = `msg msg-${message.role}`;
    if (streaming) article.classList.add("is-streaming");

    const head = document.createElement("div");
    head.className = "msg-head";

    if (message.role === "assistant") {
        const mark = document.createElement("span");
        mark.className = "msg-mark";
        mark.innerHTML = `<img src="/static/images/icon-wb.jpg" alt="" width="22" height="22">`;
        head.append(mark);
    }

    const who = document.createElement("span");
    who.className = "msg-who";
    who.textContent = message.role === "user" ? tr("you") : tr("assistant_name");
    head.append(who);

    const time = document.createElement("time");
    time.className = "msg-time";
    time.dateTime = message.created_at || new Date().toISOString();
    time.textContent = clockTime(message.created_at);
    head.append(time);

    if (message.role === "assistant" && !streaming) {
        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "msg-copy";
        copyBtn.setAttribute("aria-label", tr("copy_reply"));
        copyBtn.innerHTML = '<i class="bi bi-copy" aria-hidden="true"></i>';
        copyBtn.addEventListener("click", () => copyText(message.content));
        head.append(copyBtn);
    }

    const body = document.createElement("div");
    body.className = "msg-body";
    body.dir = "auto";
    body.textContent = message.content || "";

    article.append(head, body);
    return { article, body };
}

function createTypingNode() {
    const article = document.createElement("article");
    article.className = "msg msg-assistant is-typing";
    article.innerHTML = `
        <div class="msg-head">
            <span class="msg-mark"><img src="/static/images/icon-wb.jpg" alt="" width="22" height="22"></span>
            <span class="msg-who">${tr("assistant_name")}</span>
        </div>
        <div class="msg-body"><span class="typing" aria-label="${tr("typing")}"><span></span><span></span><span></span></span></div>
    `;
    return article;
}

async function copyText(text) {
    try {
        await navigator.clipboard.writeText(text);
        toast(tr("copied"), "success");
    } catch {
        toast(tr("copy_failed"), "warning");
    }
}

function appendUserMessage(message) {
    el.emptyState.hidden = true;
    const { article } = createMessageNode(message);
    el.thread.append(article);
    scrollToBottom(true);
}

async function loadConversations() {
    try {
        state.conversations = await api("/api/conversations");
        renderConversations();
    } catch (err) {
        toast(err.message, "error");
    }
}

async function openConversation(id) {
    if (state.streaming) {
        toast(tr("wait_stream"), "warning");
        return;
    }
    try {
        const data = await api(`/api/conversations/${id}`);
        state.activeId = data.conversation.id;
        setActiveHeader(data.conversation.title, true);
        el.thread.innerHTML = "";
        if (data.messages.length === 0) {
            el.emptyState.hidden = false;
        } else {
            el.emptyState.hidden = true;
            for (const msg of data.messages) {
                const { article } = createMessageNode(msg);
                el.thread.append(article);
            }
        }
        renderConversations();
        socket.emit("leave", { conversation_id: state.activeId });
        socket.emit("join", { conversation_id: state.activeId });
        scrollToBottom(true);
        updateSendState();
    } catch (err) {
        toast(err.message, "error");
        loadConversations();
    }
}

function startNewConversation() {
    if (state.streaming) {
        toast(tr("wait_stream"), "warning");
        return;
    }
    state.activeId = null;
    el.thread.innerHTML = "";
    el.emptyState.hidden = false;
    setActiveHeader("", false);
    renderConversations();
    setSidebar(false);
    el.input.focus();
}

async function removeConversation(id, title) {
    if (!window.confirm(tr("delete_confirm", { title }))) return;
    try {
        await api(`/api/conversations/${id}`, { method: "DELETE" });
        if (state.activeId === id) startNewConversation();
        state.conversations = state.conversations.filter((c) => c.id !== id);
        renderConversations();
        toast(tr("conv_deleted"), "success");
    } catch (err) {
        toast(err.message, "error");
    }
}

function startRename() {
    if (!state.activeId) return;
    const current = el.convTitle.textContent;
    const input = document.createElement("input");
    input.type = "text";
    input.className = "rename-input";
    input.value = current;
    input.maxLength = 120;
    input.setAttribute("aria-label", tr("rename_aria"));
    el.convTitle.replaceWith(input);
    input.focus();
    input.select();

    let done = false;
    const finish = async (save) => {
        if (done) return;
        done = true;
        const value = input.value.trim();
        input.replaceWith(el.convTitle);
        if (!save || !value || value === current) return;
        try {
            const updated = await api(`/api/conversations/${state.activeId}`, {
                method: "PATCH",
                body: JSON.stringify({ title: value }),
            });
            const conv = state.conversations.find((c) => c.id === updated.id);
            if (conv) conv.title = updated.title;
            state.conversations.sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at));
            setActiveHeader(updated.title, true);
            renderConversations();
            toast(tr("conv_renamed"), "success");
        } catch (err) {
            toast(err.message, "error");
        }
    };

    input.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
            e.preventDefault();
            finish(true);
        } else if (e.key === "Escape") {
            finish(false);
        }
    });
    input.addEventListener("blur", () => finish(true));
}

function updateSendState() {
    const hasText = el.input.value.trim().length > 0;
    el.sendBtn.disabled = !hasText || state.streaming;
    const len = el.input.value.length;
    el.charCount.textContent = len > 3200 ? `${fa(len)} / ${fa(4000)}` : "";
}

function autoGrow() {
    el.input.style.height = "auto";
    el.input.style.height = Math.min(el.input.scrollHeight, 190) + "px";
}

function sendMessage() {
    const content = el.input.value.trim();
    if (!content || state.streaming) return;
    el.input.value = "";
    autoGrow();
    updateSendState();
    el.emptyState.hidden = true;
    socket.emit("send_message", { conversation_id: state.activeId, content });
}

function handleStreamStart({ conversation_id }) {
    if (conversation_id !== state.activeId) return;
    state.streaming = true;
    state.streamText = "";
    updateSendState();
    const typing = el.thread.querySelector(".is-typing");
    if (typing) typing.remove();
    const { article, body } = createMessageNode(
        { role: "assistant", content: "", created_at: new Date().toISOString() },
        { streaming: true }
    );
    el.thread.append(article);
    state.streamBody = body;
    scrollToBottom(true);
}

function handleStreamChunk({ conversation_id, delta }) {
    if (conversation_id !== state.activeId || !state.streamBody) return;
    state.streamText += delta;
    state.streamBody.textContent = state.streamText;
    scrollToBottom();
}

function handleStreamEnd({ conversation_id, message }) {
    if (conversation_id !== state.activeId) return;
    state.streaming = false;
    state.streamBody = null;
    const streaming = el.thread.querySelector(".is-streaming");
    if (streaming) {
        const { article } = createMessageNode(message);
        streaming.replaceWith(article);
    }
    updateSendState();
    refreshConversationMeta(message.conversation_id);
    scrollToBottom();
}

async function refreshConversationMeta(conversationId) {
    try {
        state.conversations = await api("/api/conversations");
        renderConversations();
    } catch {
        return;
    }
    if (conversationId === state.activeId) {
        const conv = state.conversations.find((c) => c.id === conversationId);
        if (conv) setActiveHeader(conv.title, true);
    }
}

async function openStats() {
    el.statsDrawer.classList.add("is-open");
    el.statsDrawer.setAttribute("aria-hidden", "false");
    el.drawerScrim.hidden = false;
    el.statsClose.focus();
    try {
        const data = await api("/api/stats");
        el.statConversations.textContent = fa(data.conversations);
        el.statMessages.textContent = fa(data.messages);
        el.statReplies.textContent = fa(data.assistant_messages);
        renderChart(data.days);
    } catch (err) {
        toast(err.message, "error");
    }
}

function closeStats() {
    el.statsDrawer.classList.remove("is-open");
    el.statsDrawer.setAttribute("aria-hidden", "true");
    el.drawerScrim.hidden = true;
    el.statsBtn.focus();
}

function renderChart(days) {
    if (typeof Chart === "undefined") return;
    const labels = days.map((d) => {
        const date = new Date(d.date + "T00:00:00");
        const today = new Date();
        const isToday = date.toDateString() === today.toDateString();
        return isToday ? tr("today") : weekdayFmt.format(date);
    });
    const values = days.map((d) => d.count);

    const chartFont = LANG === "fa" ? "Vazirmatn" : "JetBrains Mono";
    if (state.chart) state.chart.destroy();
    state.chart = new Chart(el.statsChart, {
        type: "bar",
        data: {
            labels,
            datasets: [
                {
                    label: tr("chart_dataset"),
                    data: values,
                    backgroundColor: "#f2f2f2",
                    hoverBackgroundColor: "#ffffff",
                    borderRadius: 3,
                    borderSkipped: false,
                    maxBarThickness: 26,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? false : { duration: 500 },
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: "#202020",
                    borderColor: "rgba(255,255,255,.22)",
                    borderWidth: 1,
                    titleFont: { family: chartFont },
                    bodyFont: { family: chartFont },
                    callbacks: {
                        label: (ctx) => tr("message_unit", { count: fa(ctx.parsed.y) }),
                    },
                },
            },
            scales: {
                x: {
                    grid: { display: false },
                    border: { display: false },
                    ticks: {
                        color: "#a0a0a0",
                        font: { family: chartFont, size: 11 },
                    },
                },
                y: {
                    beginAtZero: true,
                    grace: "10%",
                    grid: { color: "rgba(255,255,255,.08)" },
                    border: { display: false },
                    ticks: {
                        precision: 0,
                        color: "#6e6e6e",
                        font: { family: "JetBrains Mono", size: 10 },
                        callback: (v) => fa(v),
                    },
                },
            },
        },
    });
}

let socket = null;

function connectSocket() {
    if (typeof io === "undefined") {
        toast(tr("err_socket_lib"), "error");
        return;
    }
    socket = io({ transports: ["websocket", "polling"] });

    socket.on("connect", () => {
        if (state.activeId) socket.emit("join", { conversation_id: state.activeId });
    });

    socket.on("connect_error", () => {
        toast(tr("err_socket_connect"), "error");
    });

    socket.on("message_created", ({ conversation, message, is_new_conversation }) => {
        if (is_new_conversation) {
            if (state.activeId) socket.emit("leave", { conversation_id: state.activeId });
            state.activeId = conversation.id;
            socket.emit("join", { conversation_id: conversation.id });
        }
        setActiveHeader(conversation.title, true);
        appendUserMessage(message);
        const typing = createTypingNode();
        el.thread.append(typing);
        scrollToBottom(true);

        const existing = state.conversations.find((c) => c.id === conversation.id);
        if (existing) Object.assign(existing, conversation);
        else state.conversations.unshift(conversation);
        state.conversations.sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at));
        renderConversations();
    });

    socket.on("stream_start", handleStreamStart);
    socket.on("stream_chunk", handleStreamChunk);
    socket.on("stream_end", handleStreamEnd);

    socket.on("error_message", ({ message }) => {
        const typing = el.thread.querySelector(".is-typing");
        if (typing) typing.remove();
        state.streaming = false;
        updateSendState();
        toast(message || tr("send_failed"), "error");
    });
}

function bindEvents() {
    el.composer.addEventListener("submit", (e) => {
        e.preventDefault();
        sendMessage();
    });

    el.input.addEventListener("input", () => {
        autoGrow();
        updateSendState();
    });

    el.input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
            e.preventDefault();
            sendMessage();
        }
    });

    el.newChatBtn.addEventListener("click", startNewConversation);
    el.renameBtn.addEventListener("click", startRename);

    el.menuBtn.addEventListener("click", () => {
        if (isDesktop()) setCollapsed(!el.app.classList.contains("is-collapsed"));
        else setSidebar(true);
    });
    el.sidebarClose.addEventListener("click", () => setSidebar(false));
    el.scrim.addEventListener("click", () => setSidebar(false));

    el.statsBtn.addEventListener("click", openStats);
    el.statsClose.addEventListener("click", closeStats);
    el.drawerScrim.addEventListener("click", closeStats);

    document.querySelectorAll(".suggestion").forEach((btn) => {
        btn.addEventListener("click", () => {
            el.input.value = btn.dataset.prompt || "";
            autoGrow();
            updateSendState();
            el.input.focus();
            el.input.setSelectionRange(el.input.value.length, el.input.value.length);
        });
    });

    document.addEventListener("keydown", (e) => {
        const tag = (e.target.tagName || "").toLowerCase();
        const typing = tag === "input" || tag === "textarea" || e.target.isContentEditable;
        if (e.key === "Escape") {
            if (el.statsDrawer.classList.contains("is-open")) closeStats();
            else if (el.sidebar.classList.contains("is-open")) setSidebar(false);
        }
        if ((e.key === "n" || e.key === "N") && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
            e.preventDefault();
            startNewConversation();
        }
    });
}

function init() {
    let collapsed = false;
    try {
        collapsed = localStorage.getItem("toz_sidebar_collapsed") === "1";
    } catch {
        collapsed = false;
    }
    if (isDesktop()) {
        if (collapsed) setCollapsed(true);
    } else {
        el.menuBtn.setAttribute("aria-expanded", "false");
        el.menuBtn.setAttribute("aria-label", tr("open_conversations"));
    }
    bindEvents();
    connectSocket();
    loadConversations();
    updateSendState();
    autoGrow();
}

init();
