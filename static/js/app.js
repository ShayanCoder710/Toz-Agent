import { Eggy } from "./eggy.js";
import { LANG, LOCALE, tr, num } from "./i18n.js";
import { renderMarkdown } from "./markdown.js?v=3";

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
    knight: $("#knight"),
    knightSprite: $("#knightSprite"),
    queuePanel: $("#queuePanel"),
    queueCount: $("#queueCount"),
    queueList: $("#queueList"),
    busyConfirm: $("#busyConfirm"),
    askDock: $("#askDock"),
    scrollBottom: $("#scrollBottom"),
    attachBtn: $("#attachBtn"),
    micBtn: $("#micBtn"),
    speakBtn: $("#speakBtn"),
    attachPreview: $("#attachPreview"),
    fileInput: $("#fileInput"),
    input: $("#input"),
    sendBtn: $("#sendBtn"),
    stopBtn: $("#stopBtn"),
    charCount: $("#charCount"),
    statsBtn: $("#statsBtn"),
    quitBtn: $("#quitBtn"),
    quitConfirm: $("#quitConfirm"),
    quitConfirmYes: $("#quitConfirmYes"),
    quitConfirmNo: $("#quitConfirmNo"),
    shutdownScreen: $("#shutdownScreen"),
    statsDrawer: $("#statsDrawer"),
    statsClose: $("#statsClose"),
    drawerScrim: $("#drawerScrim"),
    statConversations: $("#statConversations"),
    statMessages: $("#statMessages"),
    statReplies: $("#statReplies"),
    statTokens: $("#statTokens"),
    statAvgTokens: $("#statAvgTokens"),
    statLessons: $("#statLessons"),
    statTrend: $("#statTrend"),
    statsChart: $("#statsChart"),
    factsBtn: $("#factsBtn"),
    factsDrawer: $("#factsDrawer"),
    factsClose: $("#factsClose"),
    factsList: $("#factsList"),
    factsForm: $("#factsForm"),
    factContent: $("#factContent"),
    settingsBtn: $("#settingsBtn"),
    settingsDrawer: $("#settingsDrawer"),
    settingsClose: $("#settingsClose"),
    settingsForm: $("#settingsForm"),
    baseUrl: $("#baseUrl"),
    apiKey: $("#apiKey"),
    modelName: $("#modelName"),
    modelOptions: $("#modelOptions"),
    loadModelsBtn: $("#loadModelsBtn"),
    workspacePath: $("#workspacePath"),
    profileName: $("#profileName"),
    profileList: $("#profileList"),
    profileNewBtn: $("#profileNewBtn"),
    profileSaveBtn: $("#profileSaveBtn"),
    effortBtn: $("#effortBtn"),
    effortBtnLabel: $("#effortBtnLabel"),
    effortMenu: $("#effortMenu"),
    modelState: $("#modelState"),
    modelStateText: $("#modelStateText"),
    cmdMenu: $("#cmdMenu"),
    folderChip: $("#folderChip"),
    folderChipText: $("#folderChipText"),
    foldersDrawer: $("#foldersDrawer"),
    foldersClose: $("#foldersClose"),
    folderUp: $("#folderUp"),
    folderPathInput: $("#folderPathInput"),
    folderShortcuts: $("#folderShortcuts"),
    folderList: $("#folderList"),
    folderSelectBtn: $("#folderSelectBtn"),
    chooseFolderBtn: $("#chooseFolderBtn"),
};

const state = {
    conversations: [],
    activeId: null,
    sending: false,
    streaming: false,
    running: new Set(),
    queue: [],
    attachments: [],
    streamBody: null,
    streamText: "",
    chart: null,
    menuItems: [],
    menuIndex: -1,
    defaultWorkspace: "",
    pendingWorkspace: null,
    pendingAsks: new Map(),
    folderTarget: "conversation",
    folderCurrent: "",
    effort: "medium",
    profiles: [],
    editingProfileId: null,
    langAfterTurn: null,
};

let renderQueued = false;
let audioContext = null;

function playReplyChime() {
    try {
        const Ctor = window.AudioContext || window.webkitAudioContext;
        if (!Ctor) return;
        if (!audioContext) audioContext = new Ctor();
        if (audioContext.state === "suspended") audioContext.resume();
        const now = audioContext.currentTime;
        for (const [start, freq] of [[0, 880], [0.09, 1320]]) {
            const osc = audioContext.createOscillator();
            const gain = audioContext.createGain();
            osc.type = "sine";
            osc.frequency.value = freq;
            gain.gain.setValueAtTime(0.0001, now + start);
            gain.gain.exponentialRampToValueAtTime(0.05, now + start + 0.015);
            gain.gain.exponentialRampToValueAtTime(0.0001, now + start + 0.12);
            osc.connect(gain).connect(audioContext.destination);
            osc.start(now + start);
            osc.stop(now + start + 0.14);
        }
    } catch {
        return;
    }
}

const COMMANDS = [
    { name: "/help", key: "cmd_help" },
    { name: "/models", key: "cmd_models" },
    { name: "/model", key: "cmd_model" },
    { name: "/status", key: "cmd_status" },
    { name: "/tools", key: "cmd_tools" },
    { name: "/workspace", key: "cmd_workspace" },
    { name: "/clear", key: "cmd_clear" },
    { name: "/compact", key: "cmd_compact" },
    { name: "/memory", key: "cmd_memory" },
    { name: "/facts", key: "cmd_facts" },
    { name: "/stats", key: "cmd_stats" },
    { name: "/lang", key: "cmd_lang" },
    { name: "/export", key: "cmd_export" },
    { name: "/q", key: "cmd_q" },
];

const fa = (value) => num(value);
const timeFmt = new Intl.DateTimeFormat(LOCALE, { hour: "2-digit", minute: "2-digit" });
const dateFmt = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "short" });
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
        position: LANG === "fa" ? "top-left" : "top-right",
        duration: 2800,
        progressBar: false,
    });
}

function updateScrollButton() {
    const box = el.messages;
    el.scrollBottom.hidden = box.scrollHeight - box.scrollTop - box.clientHeight < 240;
}

function scrollToBottom(force = false) {
    const box = el.messages;
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 160;
    if (force || nearBottom) {
        box.scrollTop = box.scrollHeight;
    }
    updateScrollButton();
}

function refreshAskDock() {
    const card = state.activeId ? state.pendingAsks.get(state.activeId) : null;
    el.askDock.innerHTML = "";
    el.askDock.hidden = !card;
    if (card) el.askDock.append(card);
}

function settleAsk(conversationId, card) {
    if (state.pendingAsks.get(conversationId) === card) state.pendingAsks.delete(conversationId);
    const log = streamingLog();
    if (log) log.append(card);
    refreshAskDock();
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

function mediaKind(item) {
    const kind = String(item.kind || "").toLowerCase();
    if (kind === "image" || kind === "audio" || kind === "video" || kind === "file") return kind;
    const mime = String(item.mime || "").toLowerCase();
    if (mime === "application/pdf") return "file";
    if (mime.startsWith("audio/")) return "audio";
    if (mime.startsWith("video/")) return "video";
    return "image";
}

const IMAGE_BOX_MAX_W = 320;
const IMAGE_BOX_MAX_H = 260;

function fitImageBox(link, img) {
    const apply = () => {
        const width = img.naturalWidth;
        const height = img.naturalHeight;
        if (!width || !height) return;
        const scale = Math.min(IMAGE_BOX_MAX_W / width, IMAGE_BOX_MAX_H / height, 1);
        link.style.width = `${Math.max(48, Math.round(width * scale))}px`;
        link.style.aspectRatio = `${width} / ${height}`;
        link.classList.add("is-ready");
    };
    if (img.complete && img.naturalWidth) apply();
    else img.addEventListener("load", apply, { once: true });
}

function formatDuration(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
    const total = Math.round(seconds);
    return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

function createAudioNode(item) {
    const box = document.createElement("div");
    box.className = "msg-media-box is-audio";

    const player = document.createElement("div");
    player.className = "audio-player";

    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "audio-toggle";
    toggle.setAttribute("aria-label", tr("audio_play"));
    toggle.innerHTML = '<i class="bi bi-play-fill" aria-hidden="true"></i>';

    const body = document.createElement("div");
    body.className = "audio-body";
    const top = document.createElement("div");
    top.className = "audio-top";
    const name = document.createElement("a");
    name.className = "audio-name";
    name.href = item.url;
    name.target = "_blank";
    name.rel = "noopener";
    name.textContent = item.name || tr("audio_title");
    const time = document.createElement("span");
    time.className = "audio-time";
    time.textContent = "0:00";
    top.append(name, time);

    const track = document.createElement("div");
    track.className = "audio-track";
    track.setAttribute("role", "slider");
    track.setAttribute("tabindex", "0");
    track.setAttribute("aria-label", tr("audio_title"));
    track.setAttribute("aria-valuemin", "0");
    track.setAttribute("aria-valuemax", "100");
    track.setAttribute("aria-valuenow", "0");
    const fill = document.createElement("div");
    fill.className = "audio-fill";
    const dot = document.createElement("span");
    dot.className = "audio-dot";
    fill.append(dot);
    track.append(fill);
    body.append(top, track);

    const media = document.createElement("audio");
    media.preload = "metadata";
    media.src = item.url;

    const syncIcon = () => {
        const playing = !media.paused && !media.ended;
        toggle.innerHTML = playing
            ? '<i class="bi bi-pause-fill" aria-hidden="true"></i>'
            : '<i class="bi bi-play-fill" aria-hidden="true"></i>';
        toggle.setAttribute("aria-label", tr(playing ? "audio_pause" : "audio_play"));
        box.classList.toggle("is-playing", playing);
    };

    const renderProgress = () => {
        const total = media.duration;
        const percent = Number.isFinite(total) && total > 0 ? Math.min(100, (media.currentTime / total) * 100) : 0;
        fill.style.width = `${percent}%`;
        time.textContent = `${formatDuration(media.currentTime)} / ${formatDuration(total)}`;
        track.setAttribute("aria-valuenow", String(Math.round(percent)));
    };

    const seekTo = (clientX) => {
        const rect = track.getBoundingClientRect();
        if (!rect.width || !Number.isFinite(media.duration)) return;
        const rtl = document.documentElement.dir === "rtl";
        let ratio = (clientX - rect.left) / rect.width;
        if (rtl) ratio = 1 - ratio;
        const safe = Math.min(1, Math.max(0, ratio));
        media.currentTime = safe * media.duration;
        renderProgress();
    };

    toggle.addEventListener("click", () => {
        if (media.paused) media.play().catch(() => {});
        else media.pause();
    });
    track.addEventListener("click", (event) => seekTo(event.clientX));
    track.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        if (!Number.isFinite(media.duration)) return;
        const rtl = document.documentElement.dir === "rtl";
        const dir = (event.key === "ArrowRight" ? 1 : -1) * (rtl ? -1 : 1);
        media.currentTime = Math.min(media.duration, Math.max(0, media.currentTime + dir * 5));
        renderProgress();
    });
    media.addEventListener("play", syncIcon);
    media.addEventListener("pause", syncIcon);
    media.addEventListener("ended", () => {
        syncIcon();
        renderProgress();
    });
    media.addEventListener("timeupdate", renderProgress);
    media.addEventListener("loadedmetadata", renderProgress);

    player.append(toggle, body, media);
    box.append(player);
    return box;
}

function createMediaNode(item) {
    const kind = mediaKind(item);
    if (kind === "image") {
        const link = document.createElement("a");
        link.className = "msg-image-link";
        link.href = item.url;
        link.target = "_blank";
        link.rel = "noopener";
        const img = document.createElement("img");
        img.src = item.url;
        img.alt = item.name || tr("image_title");
        img.loading = "lazy";
        link.append(img);
        fitImageBox(link, img);
        return link;
    }
    if (kind === "audio") return createAudioNode(item);
    if (kind === "file") {
        const link = document.createElement("a");
        link.className = "msg-file-card";
        link.href = item.url;
        link.target = "_blank";
        link.rel = "noopener";
        link.download = item.name || "file";
        const icon = document.createElement("i");
        icon.className = "bi bi-file-earmark-pdf";
        icon.setAttribute("aria-hidden", "true");
        const info = document.createElement("span");
        info.className = "msg-file-info";
        const name = document.createElement("strong");
        name.textContent = item.name || tr("pdf_file");
        const action = document.createElement("span");
        action.textContent = tr("download_pdf");
        info.append(name, action);
        link.append(icon, info);
        return link;
    }
    const box = document.createElement("div");
    box.className = `msg-media-box is-${kind}`;
    const media = document.createElement("video");
    media.controls = true;
    media.preload = "metadata";
    media.src = item.url;
    media.playsInline = true;
    box.append(media);
    const link = document.createElement("a");
    link.href = item.url;
    link.target = "_blank";
    link.rel = "noopener";
    link.className = "msg-media-link";
    link.textContent = item.name || tr("video_title");
    box.append(link);
    return box;
}

function renderMediaGallery(files) {
    const gallery = document.createElement("div");
    gallery.className = "msg-images msg-media";
    for (const item of files) {
        if (!item || !item.url) continue;
        gallery.append(createMediaNode(item));
    }
    return gallery;
}

function createMessageNode(message, { streaming = false } = {}) {
    const isUser = message.role === "user";
    const article = document.createElement("article");
    article.className = `msg msg-${isUser ? "user" : "assistant"} msg-${message.role}`;
    if (streaming) article.classList.add("is-streaming");

    const head = document.createElement("div");
    head.className = "msg-head";

    if (!isUser) {
        const mark = document.createElement("span");
        mark.className = "msg-mark";
        mark.innerHTML = `<img src="/static/images/icon-wb.jpg" alt="" width="22" height="22">`;
        head.append(mark);
    }

    const who = document.createElement("span");
    who.className = "msg-who";
    who.textContent = isUser ? tr("you") : tr("assistant_name");
    head.append(who);

    const time = document.createElement("time");
    time.className = "msg-time";
    time.dateTime = message.created_at || new Date().toISOString();
    time.textContent = clockTime(message.created_at);
    head.append(time);

    if (!isUser && !streaming && Number(message.duration_ms) > 0) {
        const duration = document.createElement("span");
        duration.className = "msg-duration";
        duration.textContent = tr("reply_duration", {
            seconds: fa((Number(message.duration_ms) / 1000).toFixed(1)),
        });
        head.append(duration);
    }

    if (!isUser && !streaming) {
        const promptTokens = Number(message.prompt_tokens || 0);
        const completionTokens = Number(message.completion_tokens || 0);
        const totalTokens = promptTokens + completionTokens;
        if (totalTokens > 0) {
            const tokens = document.createElement("span");
            tokens.className = "msg-tokens";
            tokens.textContent = tr("reply_tokens", { count: fa(totalTokens) });
            tokens.title = tr("reply_tokens_detail", {
                prompt: fa(promptTokens),
                completion: fa(completionTokens),
            });
            head.append(tokens);
        }
    }

    if (!isUser && !streaming) {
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
    if (message.role === "assistant") {
        body.classList.add("md");
        body.innerHTML = renderMarkdown(message.content || "");
    } else {
        body.textContent = message.content || "";
    }

    article.append(head);
    const files = Array.isArray(message.attachments) ? message.attachments : [];
    if (files.length) {
        const gallery = renderMediaGallery(files);
        if (gallery.childElementCount) article.append(gallery);
    }
    article.append(body);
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
    const streaming = el.thread.querySelector(".is-streaming");
    if (streaming) streaming.before(article);
    else el.thread.append(article);
    scrollToBottom(true);
}

function rememberActiveConversation(id) {
    try {
        if (id) localStorage.setItem("toz_active_conversation", String(id));
        else localStorage.removeItem("toz_active_conversation");
    } catch {
        return;
    }
}

function savedActiveConversation() {
    try {
        const value = Number(localStorage.getItem("toz_active_conversation"));
        return Number.isFinite(value) && value > 0 ? value : null;
    } catch {
        return null;
    }
}

async function loadConversations() {
    try {
        state.conversations = await api("/api/conversations");
        renderConversations();
    } catch (err) {
        toast(err.message, "error");
    }
}

function reloadActiveConversation() {
    const id = state.activeId;
    if (!id) return;
    state.streaming = false;
    openConversation(id);
}

async function openConversation(id) {
    if (state.streaming) {
        toast(tr("wait_stream"), "warning");
        return;
    }
    try {
        const data = await api(`/api/conversations/${id}`);
        const previousId = state.activeId;
        state.activeId = data.conversation.id;
        rememberActiveConversation(state.activeId);
        state.streaming = state.running.has(state.activeId);
        const known = state.conversations.find((c) => c.id === state.activeId);
        if (known) known.workspace = data.conversation.workspace;
        refreshFolderChip();
        setActiveHeader(data.conversation.title, true);
        state.queue = data.queue || [];
        renderQueue();
        refreshAskDock();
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
        if (previousId && previousId !== state.activeId) {
            socket.emit("leave", { conversation_id: previousId });
        }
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
    rememberActiveConversation(null);
    state.pendingWorkspace = localStorage.getItem("toz_last_folder") || state.defaultWorkspace || null;
    state.streaming = false;
    state.queue = [];
    renderQueue();
    el.busyConfirm.hidden = true;
    refreshAskDock();
    el.thread.innerHTML = "";
    el.emptyState.hidden = false;
    refreshFolderChip();
    setActiveHeader("", false);
    renderConversations();
    setSidebar(false);
    el.input.focus();
}

function openQuitConfirm() {
    if (!el.quitConfirm) return;
    el.quitConfirm.hidden = false;
    if (el.quitConfirmNo) el.quitConfirmNo.focus();
}

function closeQuitConfirm() {
    if (!el.quitConfirm) return;
    el.quitConfirm.hidden = true;
    if (el.quitBtn) el.quitBtn.focus();
}

async function confirmQuit() {
    if (!el.quitBtn) return;
    el.quitBtn.disabled = true;
    if (el.quitConfirmYes) el.quitConfirmYes.disabled = true;
    try {
        await api("/api/shutdown", { method: "POST", body: "{}" });
        if (socket) socket.disconnect();
        if (el.quitConfirm) el.quitConfirm.hidden = true;
        el.shutdownScreen.hidden = false;
        document.title = tr("quit_done_title");
    } catch (err) {
        el.quitBtn.disabled = false;
        if (el.quitConfirmYes) el.quitConfirmYes.disabled = false;
        closeQuitConfirm();
        toast(err.message, "error");
    }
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

function updateStopButton() {
    if (!el.stopBtn) return;
    const running = state.activeId && state.running.has(state.activeId);
    el.stopBtn.hidden = !running;
}

function updateSendState() {
    const hasText = el.input.value.trim().length > 0 || state.attachments.length > 0;
    el.sendBtn.disabled = !hasText;
    const len = el.input.value.length;
    el.charCount.textContent = len > 3200 ? `${fa(len)} / ${fa(4000)}` : "";
}

function autoGrow() {
    el.input.style.height = "auto";
    el.input.style.height = Math.min(el.input.scrollHeight, 190) + "px";
}

const KNIGHT_RUN = { count: 8, step: 0.09 };
const KNIGHT_WORK = { count: 8, step: 0.1 };
const KNIGHT_SPEED = 46;
const KNIGHT_FLIP = 0.18;
const KNIGHT_HALF = 28;
const KNIGHT_FRAMES = ["idle", "idle-left"];
for (let i = 0; i < KNIGHT_RUN.count; i += 1) KNIGHT_FRAMES.push(`run-${i}`);
for (let i = 0; i < KNIGHT_WORK.count; i += 1) KNIGHT_FRAMES.push(`work-${i}`);
const knight = {
    root: null,
    img: null,
    box: null,
    frames: {},
    frame: "",
    mode: "",
    x: KNIGHT_HALF,
    dir: 1,
    pause: 1.2,
    runClock: 0,
    runStep: 0,
    workClock: 0,
    workStep: 0,
    flip: 0,
    last: 0,
};

function setKnightFrame(name) {
    if (knight.frame === name || !knight.img) return;
    knight.frame = name;
    knight.img.src = knight.frames[name] || knight.frames.idle || "";
}

function setKnightMode(mode) {
    if (knight.mode === mode || !knight.root) return;
    knight.mode = mode;
    knight.root.classList.toggle("is-idle", mode === "idle");
    knight.root.classList.toggle("is-walk", mode === "walk");
    knight.root.classList.toggle("is-turn", mode === "turn");
    knight.root.classList.toggle("is-work", mode === "work");
    if (mode === "idle") {
        setKnightFrame(knight.dir > 0 ? "idle" : "idle-left");
        if (knight.img) knight.img.style.transform = "";
    } else if (mode === "work") {
        setKnightFrame(`work-${knight.workStep}`);
        if (knight.img) knight.img.style.transform = "";
    }
}

function knightPose(x, y, rot, sx, sy) {
    if (!knight.img) return;
    knight.img.style.transform = `translate(-50%, ${y.toFixed(2)}px) rotate(${rot.toFixed(2)}deg) scale(${sx.toFixed(3)}, ${sy.toFixed(3)})`;
}

function knightTick(now) {
    if (!knight.root) return;
    const dt = Math.min(0.05, Math.max(0, (now - knight.last) / 1000));
    knight.last = now;
    const max = Math.max(KNIGHT_HALF + 4, (knight.box ? knight.box.clientWidth : 0) - KNIGHT_HALF - 4);
    if (state.activeId && state.running.has(state.activeId)) {
        setKnightMode("work");
        setKnightFrame(`work-${knight.workStep}`);
        knight.workClock += dt;
        if (knight.workClock >= KNIGHT_WORK.step) {
            knight.workClock -= KNIGHT_WORK.step;
            knight.workStep = (knight.workStep + 1) % KNIGHT_WORK.count;
        }
    } else if (knight.flip > 0) {
        knight.flip = Math.max(0, knight.flip - dt);
        const p = 1 - knight.flip / KNIGHT_FLIP;
        setKnightMode("turn");
        setKnightFrame(knight.dir > 0 ? "idle-left" : "idle");
        knightPose(knight.x, 0, 0, -knight.dir * Math.cos(Math.PI * p), 1);
        if (knight.flip === 0) knight.pause = 1 + Math.random() * 2.6;
    } else if (knight.pause > 0) {
        knight.pause -= dt;
        setKnightMode("idle");
    } else {
        knight.x += knight.dir * KNIGHT_SPEED * dt;
        if (knight.x >= max || knight.x <= KNIGHT_HALF) {
            knight.x = Math.min(max, Math.max(KNIGHT_HALF, knight.x));
            knight.dir *= -1;
            knight.flip = KNIGHT_FLIP;
            knight.runClock = 0;
        } else {
            setKnightMode("walk");
            setKnightFrame(`run-${knight.runStep}`);
            knight.runClock += dt;
            if (knight.runClock >= KNIGHT_RUN.step) {
                knight.runClock -= KNIGHT_RUN.step;
                knight.runStep = (knight.runStep + 1) % KNIGHT_RUN.count;
            }
            knightPose(knight.x, 0, knight.dir * 2.2, knight.dir, 1);
        }
    }
    knight.root.style.left = knight.x.toFixed(1) + "px";
    requestAnimationFrame(knightTick);
}

function initKnight() {
    knight.root = el.knight;
    knight.img = el.knightSprite;
    knight.box = el.composer.querySelector(".composer-box");
    if (!knight.root || !knight.img) return;
    for (const name of KNIGHT_FRAMES) {
        const img = new Image();
        img.src = new URL(`../images/knight/${name}.png`, import.meta.url).href;
        knight.frames[name] = img.src;
    }
    knight.frame = "idle";
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    setKnightMode("idle");
    knight.root.style.left = knight.x + "px";
    if (reduced) return;
    requestAnimationFrame((now) => {
        knight.last = now;
        requestAnimationFrame(knightTick);
    });
}

const MAX_ATTACHMENTS = 4;
const MAX_IMAGE_DIM = 1280;

function compressImage(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(new Error("read"));
        reader.onload = () => {
            const img = new Image();
            img.onerror = () => reject(new Error("image"));
            img.onload = () => {
                const scale = Math.min(1, MAX_IMAGE_DIM / Math.max(img.width, img.height));
                const width = Math.max(1, Math.round(img.width * scale));
                const height = Math.max(1, Math.round(img.height * scale));
                const canvas = document.createElement("canvas");
                canvas.width = width;
                canvas.height = height;
                canvas.getContext("2d").drawImage(img, 0, 0, width, height);
                const mime = file.type === "image/png" ? "image/png" : "image/jpeg";
                const dataUrl = canvas.toDataURL(mime, 0.85);
                resolve({ mime, data: dataUrl.split(",")[1] || "" });
            };
            img.src = reader.result;
        };
        reader.readAsDataURL(file);
    });
}

async function addImageFiles(files) {
    for (const file of Array.from(files || [])) {
        if (!file.type || !file.type.startsWith("image/")) {
            toast(tr("attach_bad"), "warning");
            continue;
        }
        if (state.attachments.length >= MAX_ATTACHMENTS) {
            toast(tr("attach_limit", { count: fa(MAX_ATTACHMENTS) }), "warning");
            break;
        }
        if (file.size > 20 * 1024 * 1024) {
            toast(tr("attach_big"), "warning");
            continue;
        }
        try {
            const { mime, data } = await compressImage(file);
            state.attachments.push({
                name: file.name || `image-${Date.now()}.png`,
                mime,
                data,
            });
        } catch {
            toast(tr("attach_bad"), "warning");
        }
    }
    renderAttachments();
    updateSendState();
}

function renderAttachments() {
    const items = state.attachments;
    el.attachPreview.hidden = items.length === 0;
    el.attachPreview.innerHTML = "";
    items.forEach((item, index) => {
        const box = document.createElement("div");
        box.className = "attach-item";
        const img = document.createElement("img");
        img.src = `data:${item.mime};base64,${item.data}`;
        img.alt = item.name;
        const name = document.createElement("span");
        name.className = "attach-name";
        name.textContent = item.name;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "attach-remove";
        remove.setAttribute("aria-label", tr("attach_remove"));
        remove.innerHTML = '<i class="bi bi-x-lg" aria-hidden="true"></i>';
        remove.addEventListener("click", () => {
            state.attachments.splice(index, 1);
            renderAttachments();
            updateSendState();
        });
        box.append(img, name, remove);
        el.attachPreview.append(box);
    });
}

function clearAttachments() {
    state.attachments = [];
    renderAttachments();
    updateSendState();
}

function sendMessage(fromVoice = false) {
    const content = el.input.value.trim();
    const attachments = state.attachments.map((item) => ({
        name: item.name,
        mime: item.mime,
        data: item.data,
    }));
    if (!content && !attachments.length) return;
    voice.voiceTurn = Boolean(fromVoice);
    stopSpeaking();
    const isQueue = content.startsWith("/q ") || content.startsWith("/q\n");
    const langCommand = isQueue ? null : content.match(/^\/lang\s+(fa|en)\s*$/i);
    state.langAfterTurn = langCommand ? langCommand[1].toLowerCase() : null;
    if (isQueue && attachments.length) {
        toast(tr("queue_text_only"), "warning");
        return;
    }
    if (state.running.has(state.activeId) && !isQueue) {
        el.input.value = "";
        hideCommandMenu();
        autoGrow();
        updateSendState();
        showBusyConfirm(content, attachments);
        return;
    }
    const otherRunning = [...state.running].filter((id) => id !== state.activeId);
    if (otherRunning.length && !isQueue) {
        showStopOtherConfirm(content, attachments, otherRunning[0]);
        return;
    }
    el.input.value = "";
    hideCommandMenu();
    autoGrow();
    el.emptyState.hidden = true;
    const payload = { conversation_id: state.activeId, content };
    if (attachments.length) payload.attachments = attachments;
    if (!state.activeId && state.pendingWorkspace) payload.workspace = state.pendingWorkspace;
    clearAttachments();
    updateSendState();
    socket.emit("send_message", payload);
}

const voice = {
    recognition: null,
    listening: false,
    speaking: false,
    voiceTurn: false,
    alwaysSpeak: false,
    serverStt: false,
    serverTts: false,
    canInstall: false,
    size: 0,
    capture: null,
    audio: null,
    source: null,
};

function speechLang() {
    return LANG === "fa" ? "fa-IR" : "en-US";
}

function setListening(on) {
    voice.listening = on;
    if (!el.micBtn) return;
    el.micBtn.classList.toggle("is-active", on);
    el.micBtn.setAttribute("aria-pressed", String(on));
    const label = tr(on ? "mic_listening" : "mic_button");
    el.micBtn.title = label;
    el.micBtn.setAttribute("aria-label", label);
}

function initVoice() {
    const Ctor = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (Ctor) {
        const rec = new Ctor();
        rec.continuous = false;
        rec.interimResults = true;
        rec.maxAlternatives = 1;
        rec.lang = speechLang();
        rec.onresult = (event) => {
            let text = "";
            for (let i = 0; i < event.results.length; i += 1) {
                text += event.results[i][0].transcript;
            }
            el.input.value = text.trim();
            autoGrow();
            updateSendState();
            const last = event.results[event.results.length - 1];
            if (last && last.isFinal && el.input.value.trim()) {
                if (voice.listening) rec.stop();
                sendMessage(true);
            }
        };
        rec.onerror = (event) => {
            if (event.error === "aborted") return;
            const blocked = event.error === "not-allowed" || event.error === "service-not-allowed";
            toast(tr(blocked ? "mic_denied" : "mic_error"), "error");
        };
        rec.onend = () => setListening(false);
        voice.recognition = rec;
    }
    let saved = false;
    try {
        saved = localStorage.getItem("toz_voice_replies") === "1";
    } catch {
        saved = false;
    }
    voice.alwaysSpeak = saved && Boolean(window.speechSynthesis);
    renderVoiceButtons();
    loadVoiceStatus();
}

async function loadVoiceStatus() {
    try {
        const data = await api("/api/voice/status");
        voice.serverStt = Boolean(data.stt && data.stt[LANG]);
        voice.serverTts = Boolean(data.tts && data.tts[LANG]);
        voice.canInstall = Boolean(data.can_install);
        voice.size = Number((data.sizes && data.sizes[LANG]) || 0);
    } catch {
        voice.serverStt = false;
        voice.serverTts = false;
        voice.canInstall = false;
    }
    renderVoiceButtons();
}

function renderVoiceButtons() {
    const micAvailable = voice.serverStt || Boolean(voice.recognition) || voice.canInstall;
    if (el.micBtn) el.micBtn.hidden = !micAvailable;
    if (el.speakBtn) el.speakBtn.hidden = !(voice.serverTts || window.speechSynthesis);
    renderSpeakButton();
}

function startRecognition() {
    const rec = voice.recognition;
    if (!rec) return false;
    try {
        rec.start();
        setListening(true);
        return true;
    } catch {
        setListening(false);
        return false;
    }
}

function stopRecognition() {
    try {
        voice.recognition.stop();
    } catch {
        setListening(false);
    }
}

async function startCapture() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        toast(tr("mic_not_supported"), "error");
        return;
    }
    let stream;
    try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
        toast(tr("mic_denied"), "error");
        return;
    }
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) {
        stream.getTracks().forEach((track) => track.stop());
        toast(tr("mic_not_supported"), "error");
        return;
    }
    const context = new Ctx();
    const source = context.createMediaStreamSource(stream);
    const processor = context.createScriptProcessor(4096, 1, 1);
    const mute = context.createGain();
    mute.gain.value = 0;
    const capture = {
        stream,
        context,
        source,
        processor,
        mute,
        rate: context.sampleRate,
        chunks: [],
        heard: false,
        quiet: 0,
        started: Date.now(),
    };
    processor.onaudioprocess = (event) => {
        if (voice.capture !== capture) return;
        const input = event.inputBuffer.getChannelData(0);
        const copy = new Float32Array(input.length);
        copy.set(input);
        capture.chunks.push(copy);
        let sum = 0;
        for (let i = 0; i < copy.length; i += 1) sum += copy[i] * copy[i];
        const rms = Math.sqrt(sum / copy.length);
        if (rms > 0.02) {
            capture.heard = true;
            capture.quiet = 0;
        } else if (capture.heard) {
            capture.quiet += copy.length / capture.rate;
            if (capture.quiet > 1.1) finishCapture();
        }
        if ((Date.now() - capture.started) / 1000 > 20) finishCapture();
    };
    source.connect(processor);
    processor.connect(mute);
    mute.connect(context.destination);
    voice.capture = capture;
    setListening(true);
}

function stopCapture() {
    const capture = voice.capture;
    voice.capture = null;
    if (!capture) return;
    setListening(false);
    try {
        capture.processor.disconnect();
        capture.source.disconnect();
        capture.mute.disconnect();
    } catch {
        // already disconnected
    }
    capture.stream.getTracks().forEach((track) => track.stop());
    capture.context.close().catch(() => {});
}

function finishCapture() {
    const capture = voice.capture;
    if (!capture) return;
    stopCapture();
    const pcm = buildPcm(capture.chunks, capture.rate);
    if (!pcm) {
        toast(tr("mic_empty"), "warning");
        return;
    }
    transcribeAudio(pcm);
}

function buildPcm(chunks, rate) {
    let total = 0;
    for (const chunk of chunks) total += chunk.length;
    if (!total) return null;
    const merged = new Float32Array(total);
    let offset = 0;
    for (const chunk of chunks) {
        merged.set(chunk, offset);
        offset += chunk.length;
    }
    const ratio = rate / 16000;
    const length = Math.floor(merged.length / ratio);
    if (length < 1600) return null;
    const pcm = new Int16Array(length);
    for (let i = 0; i < length; i += 1) {
        const start = Math.floor(i * ratio);
        const end = Math.min(merged.length, Math.floor((i + 1) * ratio));
        let sum = 0;
        for (let j = start; j < end; j += 1) sum += merged[j];
        const value = Math.max(-1, Math.min(1, sum / Math.max(1, end - start)));
        pcm[i] = Math.round(value < 0 ? value * 32768 : value * 32767);
    }
    return pcm;
}

async function transcribeAudio(pcm) {
    try {
        const res = await fetch(`/api/voice/transcribe?lang=${LANG}`, {
            method: "POST",
            headers: { "Content-Type": "application/octet-stream" },
            body: pcm.buffer,
        });
        const data = await res.json().catch(() => null);
        if (!res.ok || !data) throw new Error((data && data.error) || tr("mic_error"));
        const text = String(data.text || "").trim();
        if (!text) {
            toast(tr("mic_empty"), "warning");
            return;
        }
        el.input.value = text;
        autoGrow();
        updateSendState();
        sendMessage(true);
    } catch (err) {
        toast(err.message || tr("mic_error"), "error");
    }
}

function askVoiceInstall() {
    showConfirmDialog({
        titleKey: "voice_install_title",
        content: tr("voice_install_body", { size: fa(voice.size) }),
        noteKey: "voice_install_note",
        buttons: [
            { label: "voice_install_yes", primary: true, action: installVoice },
            { label: "voice_install_no", action: () => {} },
        ],
        onCancel: () => {},
    });
}

async function installVoice() {
    toast(tr("voice_installing"), "info");
    try {
        await api("/api/voice/install", {
            method: "POST",
            body: JSON.stringify({ lang: LANG }),
        });
        await loadVoiceStatus();
        toast(tr("voice_installed"), "success");
    } catch (err) {
        toast(err.message, "error");
    }
}

async function toggleMic() {
    if (voice.capture) {
        finishCapture();
        return;
    }
    if (voice.listening) {
        stopRecognition();
        return;
    }
    stopSpeaking();
    if (voice.serverStt) {
        await startCapture();
        return;
    }
    if (startRecognition()) return;
    if (voice.canInstall) {
        askVoiceInstall();
        return;
    }
    toast(tr("mic_not_supported"), "error");
}

function renderSpeakButton() {
    if (!el.speakBtn) return;
    const on = voice.alwaysSpeak;
    el.speakBtn.classList.toggle("is-active", on);
    el.speakBtn.setAttribute("aria-pressed", String(on));
    const label = tr(on ? "tts_on" : "tts_off");
    el.speakBtn.title = label;
    el.speakBtn.setAttribute("aria-label", label);
}

function toggleReplies() {
    if (!voice.serverTts && !window.speechSynthesis) return;
    if (voice.speaking) {
        stopSpeaking();
        return;
    }
    voice.alwaysSpeak = !voice.alwaysSpeak;
    try {
        localStorage.setItem("toz_voice_replies", voice.alwaysSpeak ? "1" : "0");
    } catch {
        return;
    }
    renderSpeakButton();
}

function speechText(value) {
    const text = String(value || "")
        .replace(/```[\s\S]*?```/g, " ")
        .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
        .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
        .replace(/`([^`]*)`/g, "$1")
        .replace(/^\s{0,3}(?:#{1,6}|>|[-*+]|\d+[.)])\s*/gm, " ")
        .replace(/[*_~|]/g, " ")
        .replace(/\s+/g, " ")
        .trim();
    return text.length > 900 ? `${text.slice(0, 900)}…` : text;
}

function stopSpeaking() {
    if (voice.audio) {
        try {
            voice.audio.pause();
        } catch {
            // already stopped
        }
        voice.audio = null;
    }
    if (window.speechSynthesis) window.speechSynthesis.cancel();
    voice.speaking = false;
}

function browserSpeak(text, lang) {
    if (!window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = speechLang();
    utter.rate = 1.02;
    utter.onstart = () => {
        voice.speaking = true;
    };
    utter.onend = () => {
        voice.speaking = false;
    };
    utter.onerror = () => {
        voice.speaking = false;
    };
    window.speechSynthesis.speak(utter);
}

async function speak(value) {
    const text = speechText(value);
    if (!text) return;
    stopSpeaking();
    if (voice.serverTts) {
        try {
            const res = await fetch("/api/voice/speak", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ text, lang: LANG }),
            });
            if (!res.ok) throw new Error("tts");
            const url = URL.createObjectURL(await res.blob());
            const audio = new Audio(url);
            voice.audio = audio;
            voice.speaking = true;
            const done = () => {
                URL.revokeObjectURL(url);
                if (voice.audio === audio) voice.audio = null;
                voice.speaking = false;
            };
            audio.onended = done;
            audio.onerror = done;
            await audio.play();
            return;
        } catch {
            voice.speaking = false;
        }
    }
    browserSpeak(text);
}

function showConfirmDialog(opts) {
    const { titleKey, content, noteKey, buttons, onCancel } = opts;
    el.busyConfirm.innerHTML = "";
    const title = document.createElement("div");
    title.className = "ask-title";
    title.innerHTML = '<i class="bi bi-hourglass-split" aria-hidden="true"></i>';
    const label = document.createElement("span");
    label.textContent = tr(titleKey);
    title.append(label);
    const text = document.createElement("p");
    text.className = "ask-text";
    text.dir = "auto";
    text.textContent = content;
    const note = document.createElement("p");
    note.className = "ask-text";
    note.textContent = tr(noteKey);
    const actions = document.createElement("div");
    actions.className = "ask-actions";
    const hide = () => {
        el.busyConfirm.hidden = true;
        el.busyConfirm.innerHTML = "";
    };
    for (const btn of buttons) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "ask-btn" + (btn.primary ? " is-ok" : btn.secondary ? " is-no" : "");
        button.textContent = tr(btn.label);
        if (btn.hidden) button.hidden = true;
        button.addEventListener("click", () => {
            hide();
            btn.action();
        });
        actions.append(button);
    }
    if (onCancel) {
        const cancel = document.createElement("button");
        cancel.type = "button";
        cancel.className = "ask-btn is-no";
        cancel.textContent = tr("busy_cancel");
        cancel.addEventListener("click", () => {
            hide();
            if (!el.input.value.trim()) {
                el.input.value = content;
                autoGrow();
                updateSendState();
            }
            el.input.focus();
            onCancel();
        });
        actions.append(cancel);
    }
    el.busyConfirm.append(title, text, note, actions);
    el.busyConfirm.hidden = false;
}

function showBusyConfirm(content, attachments = []) {
    const hasAttach = attachments.length;
    showConfirmDialog({
        titleKey: "busy_confirm_title",
        content,
        noteKey: "busy_confirm_text",
        buttons: [
            {
                label: "busy_send_now",
                primary: true,
                action: () => {
                    el.emptyState.hidden = true;
                    const payload = { conversation_id: state.activeId, content, urgent: true };
                    if (hasAttach) payload.attachments = attachments;
                    clearAttachments();
                    socket.emit("send_message", payload);
                    toast(tr("queue_sent_now"), "success");
                },
            },
            {
                label: "busy_queue",
                action: () => {
                    el.emptyState.hidden = true;
                    const payload = { conversation_id: state.activeId, content };
                    if (hasAttach) payload.attachments = attachments;
                    clearAttachments();
                    socket.emit("send_message", payload);
                    toast(tr("queue_queued"), "info");
                },
                hidden: hasAttach,
            },
        ],
        onCancel: () => {},
    });
}

function showStopOtherConfirm(content, attachments = [], otherId) {
    const hasAttach = attachments.length;
    showConfirmDialog({
        titleKey: "busy_other_title",
        content,
        noteKey: "busy_other_text",
        buttons: [
            {
                label: "busy_stop_and_send",
                primary: true,
                action: async () => {
                    socket.emit("stop_agent", { conversation_id: otherId });
                    await new Promise((resolve) => setTimeout(resolve, 300));
                    state.running.delete(otherId);
                    updateStopButton();
                    el.emptyState.hidden = true;
                    const payload = { conversation_id: state.activeId, content };
                    if (hasAttach) payload.attachments = attachments;
                    if (!state.activeId && state.pendingWorkspace) payload.workspace = state.pendingWorkspace;
                    clearAttachments();
                    el.input.value = "";
                    hideCommandMenu();
                    autoGrow();
                    updateSendState();
                    socket.emit("send_message", payload);
                    toast(tr("queue_sent_now"), "success");
                },
            },
            {
                label: "busy_send_anyway",
                action: () => {
                    el.emptyState.hidden = true;
                    const payload = { conversation_id: state.activeId, content };
                    if (hasAttach) payload.attachments = attachments;
                    if (!state.activeId && state.pendingWorkspace) payload.workspace = state.pendingWorkspace;
                    clearAttachments();
                    el.input.value = "";
                    hideCommandMenu();
                    autoGrow();
                    updateSendState();
                    socket.emit("send_message", payload);
                },
            },
        ],
        onCancel: () => {},
    });
}

function renderQueue() {
    const items = state.queue || [];
    el.queuePanel.hidden = items.length === 0;
    el.queueCount.textContent = tr("queue_count", { count: fa(items.length) });
    el.queueList.innerHTML = "";
    for (const item of items) {
        const li = document.createElement("li");
        li.className = "queue-item";
        li.dataset.id = item.id;
        const text = document.createElement("div");
        text.className = "queue-text";
        text.dir = "auto";
        text.textContent = item.content;
        const actions = document.createElement("div");
        actions.className = "queue-actions";
        const edit = document.createElement("button");
        edit.type = "button";
        edit.className = "queue-action";
        edit.setAttribute("aria-label", tr("queue_edit"));
        edit.innerHTML = `<i class="bi bi-pencil" aria-hidden="true"></i><span>${tr("queue_edit")}</span>`;
        edit.addEventListener("click", () => editQueueItem(li, item));
        const del = document.createElement("button");
        del.type = "button";
        del.className = "queue-action is-danger";
        del.setAttribute("aria-label", tr("queue_delete"));
        del.innerHTML = `<i class="bi bi-trash3" aria-hidden="true"></i><span>${tr("queue_delete")}</span>`;
        del.addEventListener("click", () => deleteQueueItem(item.id));
        actions.append(edit, del);
        li.append(text, actions);
        el.queueList.append(li);
    }
}

function editQueueItem(li, item) {
    li.innerHTML = "";
    const area = document.createElement("textarea");
    area.className = "queue-edit";
    area.dir = "auto";
    area.rows = 2;
    area.maxLength = 4000;
    area.value = item.content;
    const actions = document.createElement("div");
    actions.className = "queue-actions";
    const save = document.createElement("button");
    save.type = "button";
    save.className = "queue-action is-save";
    save.textContent = tr("queue_save");
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "queue-action";
    cancel.textContent = tr("queue_cancel");
    const submit = async () => {
        const content = area.value.trim();
        if (!content) return;
        save.disabled = true;
        try {
            const updated = await api(`/api/queue/${item.id}`, {
                method: "PATCH",
                body: JSON.stringify({ content }),
            });
            const entry = state.queue.find((q) => q.id === item.id);
            if (entry) entry.content = updated.content;
            renderQueue();
            toast(tr("queue_saved"), "success");
        } catch (err) {
            save.disabled = false;
            toast(err.message, "error");
        }
    };
    const abort = () => renderQueue();
    save.addEventListener("click", submit);
    cancel.addEventListener("click", abort);
    area.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !event.isComposing) {
            event.preventDefault();
            submit();
        } else if (event.key === "Escape") {
            abort();
        }
    });
    actions.append(save, cancel);
    li.append(area, actions);
    area.focus();
}

async function deleteQueueItem(id) {
    try {
        await api(`/api/queue/${id}`, { method: "DELETE" });
        state.queue = state.queue.filter((q) => q.id !== id);
        renderQueue();
        toast(tr("queue_deleted"), "success");
    } catch (err) {
        toast(err.message, "error");
    }
}

function handleQueueUpdated({ conversation_id, items, conversation, is_new_conversation }) {
    if (is_new_conversation && conversation) {
        if (state.activeId) socket.emit("leave", { conversation_id: state.activeId });
        state.activeId = conversation.id;
        rememberActiveConversation(state.activeId);
        state.pendingWorkspace = null;
        socket.emit("join", { conversation_id: conversation.id });
        const existing = state.conversations.find((c) => c.id === conversation.id);
        if (existing) Object.assign(existing, conversation);
        else state.conversations.unshift(conversation);
        state.conversations.sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at));
        setActiveHeader(conversation.title, true);
        refreshFolderChip();
        renderConversations();
    } else if (conversation_id !== state.activeId) {
        return;
    }
    state.queue = items || [];
    renderQueue();
}

function commandMatches() {
    const value = el.input.value;
    if (!value.startsWith("/") || value.includes(" ") || value.includes("\n")) return [];
    const prefix = value.toLowerCase();
    return COMMANDS.filter((cmd) => cmd.name.startsWith(prefix));
}

function hideCommandMenu() {
    el.cmdMenu.hidden = true;
    el.cmdMenu.innerHTML = "";
    state.menuItems = [];
    state.menuIndex = -1;
}

function highlightCommand(index) {
    state.menuIndex = index;
    [...el.cmdMenu.children].forEach((node, i) => {
        node.classList.toggle("is-active", i === index);
    });
}

function chooseCommand(index) {
    const cmd = state.menuItems[index];
    if (!cmd) return;
    el.input.value = `${cmd.name} `;
    hideCommandMenu();
    autoGrow();
    updateSendState();
    el.input.focus();
}

function updateCommandMenu() {
    const matches = state.streaming
        ? commandMatches().filter((cmd) => cmd.name === "/q")
        : commandMatches();
    if (!matches.length) {
        hideCommandMenu();
        return;
    }
    el.cmdMenu.innerHTML = "";
    state.menuItems = matches;
    state.menuIndex = -1;
    matches.forEach((cmd, index) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "cmd-item";
        button.setAttribute("role", "option");
        const name = document.createElement("span");
        name.className = "cmd-name";
        name.textContent = cmd.name;
        const desc = document.createElement("span");
        desc.className = "cmd-desc";
        desc.textContent = tr(cmd.key).replace(`${cmd.name} — `, "");
        button.append(name, desc);
        button.addEventListener("mousedown", (event) => {
            event.preventDefault();
            chooseCommand(index);
        });
        el.cmdMenu.append(button);
    });
    el.cmdMenu.hidden = false;
}

function shortArguments(raw) {
    let text = raw || "";
    try {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") {
            if (typeof parsed.command === "string") text = parsed.command;
            else if (typeof parsed.path === "string") text = parsed.path;
            else if (typeof parsed.url === "string") text = parsed.url;
            else if (typeof parsed.pattern === "string") text = parsed.pattern;
            else if (typeof parsed.prompt === "string") text = parsed.prompt;
            else if (typeof parsed.text === "string") text = parsed.text;
            else if (typeof parsed.question === "string") text = parsed.question;
            else text = JSON.stringify(parsed);
        }
    } catch {
        text = raw || "";
    }
    text = text.replace(/\s+/g, " ").trim();
    return text.length > 70 ? `${text.slice(0, 70)}…` : text;
}

function toolIcon(name) {
    const icons = {
        run_command: "bi-terminal",
        read_file: "bi-file-earmark-text",
        write_file: "bi-file-earmark-plus",
        edit_file: "bi-pencil-square",
        list_directory: "bi-folder2-open",
        find_files: "bi-file-earmark-search",
        search_files: "bi-search",
        fetch_url: "bi-globe",
        web_search: "bi-search",
        view_image: "bi-image",
        todo: "bi-check2-square",
        clarify: "bi-question-circle",
        memory: "bi-journal-bookmark",
        lesson: "bi-lightbulb",
        recall: "bi-clock-history",
        skill: "bi-lightbulb",
        browser: "bi-window",
        generate_image: "bi-image",
        edit_image: "bi-magic",
        generate_speech: "bi-volume-up",
        generate_video: "bi-camera-video",
    };
    return icons[name] || "bi-gear";
}

function appendToolCard(log, { id, name, arguments: rawArgs }) {
    const card = document.createElement("details");
    card.className = "tool-call";
    card.dataset.id = id;
    const summary = document.createElement("summary");
    const icon = document.createElement("i");
    icon.className = `bi ${toolIcon(name)}`;
    icon.setAttribute("aria-hidden", "true");
    const label = document.createElement("span");
    label.className = "tool-name";
    label.textContent = name;
    const args = document.createElement("code");
    args.className = "tool-args";
    args.textContent = shortArguments(rawArgs);
    const status = document.createElement("span");
    status.className = "tool-status";
    status.textContent = tr("tool_running");
    summary.append(icon, label, args, status);
    const pre = document.createElement("pre");
    pre.className = "tool-result";
    pre.textContent = rawArgs || "";
    card.append(summary, pre);
    log.append(card);
    return card;
}

function handleToolStart({ conversation_id, id, name, arguments: rawArgs }) {
    if (conversation_id !== state.activeId) return;
    const log = streamingLog();
    if (!log) return;
    appendToolCard(log, { id, name, arguments: rawArgs });
    scrollToBottom();
}

function diffLineClass(line) {
    if (line.startsWith("+++") || line.startsWith("---")) return "diff-meta";
    if (line.startsWith("@@")) return "diff-hunk";
    if (line.startsWith("+")) return "diff-add";
    if (line.startsWith("-")) return "diff-del";
    return "diff-ctx";
}

function renderToolResult(pre, content, diff) {
    pre.textContent = "";
    if (content) pre.append(document.createTextNode(content));
    if (!diff) return;
    if (content) pre.append(document.createTextNode("\n\n"));
    for (const line of diff.split("\n")) {
        const span = document.createElement("span");
        span.className = `diff-line ${diffLineClass(line)}`;
        span.textContent = line + "\n";
        pre.append(span);
    }
}

function handleToolEnd({ conversation_id, id, ok, content, diff, media }) {
    if (conversation_id !== state.activeId) return;
    const card = el.thread.querySelector(`.tool-call[data-id="${CSS.escape(id)}"]`);
    if (!card) return;
    card.classList.add(ok ? "is-ok" : "is-error");
    const status = card.querySelector(".tool-status");
    if (status) status.textContent = ok ? tr("tool_done") : tr("tool_failed");
    const pre = card.querySelector(".tool-result");
    if (pre) renderToolResult(pre, content, diff);
    if (!ok || diff) card.open = true;
    if (Array.isArray(media) && media.length) {
        const gallery = renderMediaGallery(media);
        gallery.classList.add("tool-media");
        if (gallery.childElementCount) card.after(gallery);
    }
    scrollToBottom();
}

function streamingLog() {
    const article = el.thread.querySelector(".is-streaming");
    if (!article) return null;
    let log = article.querySelector(".tool-log");
    if (!log) {
        log = document.createElement("div");
        log.className = "tool-log";
        article.insertBefore(log, article.querySelector(".msg-body"));
    }
    return log;
}

function approvalCommandText(raw) {
    let text = raw || "";
    try {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed.command === "string") text = parsed.command;
    } catch {
        text = raw || "";
    }
    return text.length > 500 ? `${text.slice(0, 500)}…` : text;
}

function handleApprovalRequest({ conversation_id, token, reason, arguments: rawArgs }) {
    const card = document.createElement("div");
    card.className = "ask-card ask-approval";
    card.dataset.token = token || "";
    const title = document.createElement("div");
    title.className = "ask-title";
    title.innerHTML = '<i class="bi bi-exclamation-triangle" aria-hidden="true"></i>';
    const label = document.createElement("span");
    label.textContent = tr("approval_title");
    title.append(label);
    const desc = document.createElement("p");
    desc.className = "ask-text";
    desc.textContent = tr("approval_reason", { reason });
    const code = document.createElement("code");
    code.className = "ask-code";
    code.dir = "ltr";
    code.textContent = approvalCommandText(rawArgs);
    const actions = document.createElement("div");
    actions.className = "ask-actions";
    const ok = document.createElement("button");
    ok.type = "button";
    ok.className = "ask-btn is-ok";
    ok.textContent = tr("approval_approve");
    const no = document.createElement("button");
    no.type = "button";
    no.className = "ask-btn is-no";
    no.textContent = tr("approval_deny");
    const finish = (approved) => {
        if (!ok.isConnected) return;
        actions.innerHTML = "";
        const note = document.createElement("span");
        note.className = "ask-note";
        note.textContent = approved ? tr("approval_approved") : tr("approval_denied");
        actions.append(note);
        card.classList.add(approved ? "is-approved" : "is-denied");
        settleAsk(conversation_id, card);
        socket.emit("tool_approval", { token, approved });
    };
    ok.addEventListener("click", () => finish(true));
    no.addEventListener("click", () => finish(false));
    actions.append(ok, no);
    card.append(title, desc, code, actions);
    state.pendingAsks.set(conversation_id, card);
    refreshAskDock();
}

function handleClarifyRequest({ conversation_id, token, question, options }) {
    const card = document.createElement("div");
    card.className = "ask-card ask-clarify";
    card.dataset.token = token || "";
    const title = document.createElement("div");
    title.className = "ask-title";
    title.innerHTML = '<i class="bi bi-question-circle" aria-hidden="true"></i>';
    const label = document.createElement("span");
    label.textContent = tr("clarify_title");
    title.append(label);
    const text = document.createElement("p");
    text.className = "ask-text";
    text.dir = "auto";
    text.textContent = question || "";
    const actions = document.createElement("div");
    actions.className = "ask-actions";
    let settled = false;
    const finish = (answer) => {
        if (settled) return;
        settled = true;
        actions.innerHTML = "";
        const note = document.createElement("span");
        note.className = "ask-note";
        note.textContent = answer ? `${tr("clarify_answered")}: ${answer}` : tr("approval_denied");
        actions.append(note);
        card.classList.add(answer ? "is-approved" : "is-denied");
        settleAsk(conversation_id, card);
        socket.emit("clarify_answer", { token, answer });
    };
    card.append(title, text);
    for (const option of options || []) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "ask-btn";
        button.textContent = option;
        button.addEventListener("click", () => finish(option));
        actions.append(button);
    }
    const row = document.createElement("div");
    row.className = "ask-input-row";
    const input = document.createElement("input");
    input.type = "text";
    input.className = "ask-input";
    input.placeholder = tr("clarify_reply_placeholder");
    input.dir = "auto";
    const send = document.createElement("button");
    send.type = "button";
    send.className = "ask-btn is-ok";
    send.textContent = tr("clarify_send");
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "ask-btn is-no";
    cancel.textContent = tr("clarify_cancel");
    const submit = () => {
        const value = input.value.trim();
        if (value) finish(value);
    };
    send.addEventListener("click", submit);
    input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.isComposing) {
            e.preventDefault();
            submit();
        }
    });
    cancel.addEventListener("click", () => finish(""));
    row.append(input, send, cancel);
    card.append(actions, row);
    state.pendingAsks.set(conversation_id, card);
    refreshAskDock();
    if (conversation_id === state.activeId) input.focus();
}

function handleStreamStart({ conversation_id }) {
    state.running.add(conversation_id);
    if (conversation_id !== state.activeId) return;
    state.streaming = true;
    state.streamText = "";
    updateSendState();
    const typing = el.thread.querySelector(".is-typing");
    if (typing) typing.remove();
    let article = el.thread.querySelector(".is-streaming");
    if (!article) {
        const created = createMessageNode(
            { role: "assistant", content: "", created_at: new Date().toISOString() },
            { streaming: true }
        );
        el.thread.append(created.article);
        article = created.article;
    }
    state.streamBody = article.querySelector(".msg-body");
    updateStopButton();
    scrollToBottom(true);
}

function renderToolSnapshot(card, tool) {
    if (tool.ok === null || tool.ok === undefined) return;
    card.classList.add(tool.ok ? "is-ok" : "is-error");
    const status = card.querySelector(".tool-status");
    if (status) status.textContent = tool.ok ? tr("tool_done") : tr("tool_failed");
    const pre = card.querySelector(".tool-result");
    if (pre) renderToolResult(pre, tool.content || "", tool.diff || "");
    if (!tool.ok || tool.diff) card.open = true;
    if (Array.isArray(tool.media) && tool.media.length) {
        const gallery = renderMediaGallery(tool.media);
        gallery.classList.add("tool-media");
        if (gallery.childElementCount) card.after(gallery);
    }
}

function handleStreamSnapshot({ conversation_id, active, text, tools, pending }) {
    if (conversation_id !== state.activeId) return;
    const typing = el.thread.querySelector(".is-typing");
    if (!active) {
        if (typing) typing.remove();
        const wasStreaming = state.streaming;
        state.running.delete(conversation_id);
        state.streaming = false;
        state.streamBody = null;
        state.streamText = "";
        state.pendingAsks.delete(conversation_id);
        refreshAskDock();
        updateSendState();
        updateStopButton();
        if (wasStreaming) reloadActiveConversation();
        return;
    }
    state.running.add(conversation_id);
    state.streaming = true;
    updateSendState();
    updateStopButton();
    if (typing) typing.remove();
    let article = el.thread.querySelector(".is-streaming");
    if (!article) {
        const created = createMessageNode(
            { role: "assistant", content: "", created_at: new Date().toISOString() },
            { streaming: true }
        );
        el.thread.append(created.article);
        article = created.article;
    }
    state.streamBody = article.querySelector(".msg-body");
    const log = streamingLog();
    if (log) {
        log.innerHTML = "";
        for (const tool of tools || []) {
            const card = appendToolCard(log, tool);
            renderToolSnapshot(card, tool);
        }
    }
    state.streamText = text || "";
    paintStream();
    if (pending && pending.event && pending.payload) {
        const current = state.pendingAsks.get(conversation_id);
        if (!current || current.dataset.token !== String(pending.payload.token || "")) {
            if (pending.event === "approval_request") handleApprovalRequest(pending.payload);
            else if (pending.event === "clarify_request") handleClarifyRequest(pending.payload);
        }
    }
    scrollToBottom(true);
}

function paintStream() {
    if (!state.streamText || !state.streamBody) return;
    state.streamBody.innerHTML = renderMarkdown(state.streamText);
    scrollToBottom();
}

function handleStreamChunk({ conversation_id, delta }) {
    if (conversation_id !== state.activeId || !state.streamBody) return;
    state.streamText += delta;
    if (renderQueued) return;
    renderQueued = true;
    requestAnimationFrame(() => {
        renderQueued = false;
        paintStream();
    });
}

function handleStreamEnd({ conversation_id, message }) {
    state.running.delete(conversation_id);
    state.pendingAsks.delete(conversation_id);
    refreshAskDock();
    if (conversation_id !== state.activeId) return;
    state.streaming = false;
    state.streamBody = null;
    const streaming = el.thread.querySelector(".is-streaming");
    if (streaming) {
        const toolLog = streaming.querySelector(".tool-log");
        const { article } = createMessageNode(message);
        if (toolLog) {
            toolLog.querySelectorAll(".tool-media").forEach((node) => node.remove());
        }
        if (toolLog && toolLog.childElementCount) {
            article.querySelector(".msg-body").before(toolLog);
        }
        streaming.replaceWith(article);
    }
    updateSendState();
    updateStopButton();
    refreshConversationMeta(message.conversation_id);
    scrollToBottom();
    if (state.langAfterTurn && message && message.role === "command") {
        const code = state.langAfterTurn;
        state.langAfterTurn = null;
        const next = window.location.pathname + window.location.search;
        window.location.href = `/lang/${code}?next=${encodeURIComponent(next)}`;
        return;
    }
    if (message && message.role === "assistant" && String(message.content || "").trim()) {
        playReplyChime();
        if (voice.alwaysSpeak || voice.voiceTurn) speak(message.content);
    }
    voice.voiceTurn = false;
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
        refreshFolderChip();
    }
}

function folderName(path) {
    if (!path) return "-";
    const parts = String(path).split("/").filter(Boolean);
    return parts.length ? parts[parts.length - 1] : "/";
}

function activeConversation() {
    return state.conversations.find((c) => c.id === state.activeId) || null;
}

function refreshFolderChip() {
    const conv = activeConversation();
    const path = conv ? conv.workspace : state.pendingWorkspace || state.defaultWorkspace;
    el.folderChipText.textContent = folderName(path || "");
    el.folderChip.title = path || tr("folder_chip_title");
}

async function loadFolderDefaults() {
    try {
        const data = await api("/api/settings");
        state.defaultWorkspace = data.workspace || "";
        state.effort = data.effort || "medium";
        syncUltra();
        refreshFolderChip();
    } catch {
        return;
    }
}

function renderFolderShortcuts(shortcuts) {
    el.folderShortcuts.innerHTML = "";
    for (const item of shortcuts || []) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "folder-shortcut";
        button.title = item.path;
        const icon = document.createElement("i");
        icon.className = "bi bi-folder2";
        icon.setAttribute("aria-hidden", "true");
        const label = document.createElement("span");
        label.textContent = item.name;
        button.append(icon, label);
        button.addEventListener("click", () => loadFolders(item.path));
        el.folderShortcuts.append(button);
    }
}

function renderFolderList(dirs) {
    el.folderList.innerHTML = "";
    if (!dirs.length) {
        const empty = document.createElement("p");
        empty.className = "folder-empty";
        empty.textContent = tr("folder_empty");
        el.folderList.append(empty);
        return;
    }
    for (const dir of dirs) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "folder-item";
        const icon = document.createElement("i");
        icon.className = "bi bi-folder";
        icon.setAttribute("aria-hidden", "true");
        const name = document.createElement("span");
        name.dir = "ltr";
        name.textContent = dir.name;
        button.append(icon, name);
        button.addEventListener("click", () => loadFolders(dir.path));
        el.folderList.append(button);
    }
}

async function loadFolders(path) {
    el.folderList.innerHTML = `<p class="folder-empty">${tr("folder_loading")}</p>`;
    try {
        const data = await api(`/api/folders?path=${encodeURIComponent(path || "")}`);
        state.folderCurrent = data.path;
        el.folderPathInput.value = data.path;
        el.folderUp.disabled = !data.parent;
        el.folderUp.dataset.parent = data.parent || "";
        el.folderSelectBtn.disabled = false;
        renderFolderShortcuts(data.shortcuts);
        renderFolderList(data.dirs);
    } catch (err) {
        el.folderList.innerHTML = "";
        toast(err.message, "error");
    }
}

function openFolderPicker(target) {
    state.folderTarget = target;
    const conv = activeConversation();
    let start = "";
    if (target === "settings") start = el.workspacePath.value.trim();
    else if (conv) start = conv.workspace || "";
    else start = state.pendingWorkspace || state.defaultWorkspace || "";
    showDrawer(el.foldersDrawer, el.foldersClose);
    loadFolders(start);
}

async function selectFolder() {
    const path = state.folderCurrent;
    if (!path) return;
    if (state.folderTarget === "settings") {
        el.workspacePath.value = path;
        closeDrawers();
        toast(path, "success", tr("workspace"));
        return;
    }
    if (state.activeId) {
        try {
            const updated = await api(`/api/conversations/${state.activeId}`, {
                method: "PATCH",
                body: JSON.stringify({ workspace: path }),
            });
            const conv = state.conversations.find((c) => c.id === updated.id);
            if (conv) conv.workspace = updated.workspace;
            try {
                localStorage.setItem("toz_last_folder", path);
            } catch {
                
            }
            refreshFolderChip();
            closeDrawers();
            toast(tr("folder_changed"), "success");
        } catch (err) {
            toast(err.message, "error");
        }
        return;
    }
    state.pendingWorkspace = path;
    try {
        localStorage.setItem("toz_last_folder", path);
    } catch {
        
    }
    refreshFolderChip();
    closeDrawers();
    toast(tr("folder_next", { path }), "success");
}

function showDrawer(drawer, focusTarget) {
    for (const item of [el.statsDrawer, el.factsDrawer, el.settingsDrawer, el.foldersDrawer]) {
        if (item === drawer) continue;
        item.classList.remove("is-open");
        item.setAttribute("aria-hidden", "true");
    }
    drawer.classList.add("is-open");
    drawer.setAttribute("aria-hidden", "false");
    el.drawerScrim.hidden = false;
    if (focusTarget) focusTarget.focus();
}

function closeDrawers() {
    for (const item of [el.statsDrawer, el.factsDrawer, el.settingsDrawer, el.foldersDrawer]) {
        item.classList.remove("is-open");
        item.setAttribute("aria-hidden", "true");
    }
    el.drawerScrim.hidden = true;
}

async function openStats() {
    showDrawer(el.statsDrawer, el.statsClose);
    try {
        const data = await api("/api/stats");
        el.statConversations.textContent = fa(data.conversations);
        el.statMessages.textContent = fa(data.messages);
        el.statReplies.textContent = fa(data.assistant_messages);
        el.statTokens.textContent = fa(data.tokens_today);
        const avg = data.avg_tokens_reply_week;
        const prev = data.avg_tokens_reply_prev;
        el.statAvgTokens.textContent = avg ? fa(avg) : "—";
        el.statLessons.textContent = fa(data.lessons || 0);
        if (!avg) {
            el.statTrend.hidden = true;
        } else {
            el.statTrend.hidden = false;
            if (!prev) {
                el.statTrend.textContent = tr("stat_trend_none");
            } else {
                const change = Math.round(((avg - prev) / prev) * 100);
                if (change < 0) el.statTrend.textContent = tr("stat_trend_down", { percent: fa(Math.abs(change)) });
                else if (change > 0) el.statTrend.textContent = tr("stat_trend_up", { percent: fa(change) });
                else el.statTrend.textContent = tr("stat_trend_same");
            }
        }
        renderChart(data.days);
    } catch (err) {
        toast(err.message, "error");
    }
}

function closeStats() {
    closeDrawers();
    el.statsBtn.focus();
}

async function openFacts() {
    showDrawer(el.factsDrawer, el.factsClose);
    await loadFacts();
}

function closeFacts() {
    closeDrawers();
    el.factsBtn.focus();
}

function renderFacts(rows) {
    el.factsList.innerHTML = "";
    if (!rows.length) {
        const empty = document.createElement("p");
        empty.className = "drawer-note";
        empty.textContent = tr("facts_empty");
        el.factsList.append(empty);
        return;
    }
    for (const fact of rows) {
        const card = document.createElement("div");
        card.className = "fact-card";
        card.dataset.id = String(fact.id);
        const body = document.createElement("p");
        body.className = "fact-content";
        body.textContent = fact.content;
        const actions = document.createElement("div");
        actions.className = "fact-actions";
        for (const [action, label] of [["edit", "facts_edit"], ["delete", "facts_delete"]]) {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "ghost-btn";
            button.dataset.action = action;
            button.textContent = tr(label);
            actions.append(button);
        }
        card.append(body, actions);
        el.factsList.append(card);
    }
}

async function loadFacts() {
    try {
        const data = await api("/api/facts");
        renderFacts(data.facts || []);
    } catch (err) {
        toast(err.message, "error");
    }
}

function startEditFact(card) {
    if (card.querySelector(".fact-edit")) return;
    const body = card.querySelector(".fact-content");
    const actions = card.querySelector(".fact-actions");
    const editor = document.createElement("textarea");
    editor.className = "fact-edit";
    editor.rows = 3;
    editor.maxLength = 1500;
    editor.value = body.textContent;
    body.replaceWith(editor);
    actions.innerHTML = "";
    for (const [action, label] of [["save", "facts_save"], ["cancel", "facts_cancel"]]) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "ghost-btn";
        button.dataset.action = action;
        button.textContent = tr(label);
        actions.append(button);
    }
    editor.focus();
}

async function saveFact(card) {
    const id = card.dataset.id;
    const content = card.querySelector(".fact-edit")?.value.trim() || "";
    if (!content) {
        toast(tr("facts_need_content"), "warning");
        return;
    }
    try {
        await api(`/api/facts/${id}`, {
            method: "PUT",
            body: JSON.stringify({ content }),
        });
        toast(tr("facts_saved"), "success");
        await loadFacts();
    } catch (err) {
        toast(err.message, "error");
    }
}

async function deleteFact(card) {
    if (!window.confirm(tr("facts_delete_confirm"))) return;
    try {
        await api(`/api/facts/${card.dataset.id}`, { method: "DELETE" });
        toast(tr("facts_deleted"), "success");
        await loadFacts();
    } catch (err) {
        toast(err.message, "error");
    }
}

async function addFact(event) {
    event.preventDefault();
    const content = el.factContent.value.trim();
    if (!content) {
        toast(tr("facts_need_content"), "warning");
        return;
    }
    try {
        await api("/api/facts", {
            method: "POST",
            body: JSON.stringify({ content }),
        });
        el.factContent.value = "";
        toast(tr("facts_added"), "success");
        await loadFacts();
    } catch (err) {
        toast(err.message, "error");
    }
}

function syncUltra() {
    const ultra = state.effort === "ultra";
    document.body.classList.toggle("is-ultra", ultra);
    if (el.effortBtnLabel) el.effortBtnLabel.textContent = tr(`effort_${state.effort}`);
    if (el.effortBtn) el.effortBtn.classList.toggle("is-ultra", ultra);
    if (el.effortMenu) {
        for (const option of el.effortMenu.querySelectorAll(".effort-opt")) {
            const active = option.dataset.effort === state.effort;
            option.classList.toggle("is-active", active);
            option.setAttribute("aria-selected", active ? "true" : "false");
        }
    }
}

function playUltraEffect() {
    const burst = document.createElement("div");
    burst.className = "ultra-burst";
    burst.setAttribute("aria-hidden", "true");
    burst.innerHTML = '<span class="ultra-ring"></span><span class="ultra-ring is-2"></span><span class="ultra-label" data-text="ULTRA">ULTRA</span>';
    document.body.append(burst);
    window.setTimeout(() => burst.remove(), 2000);
}

function toggleEffortMenu(open) {
    if (!el.effortMenu || !el.effortBtn) return;
    const next = typeof open === "boolean" ? open : el.effortMenu.hidden;
    el.effortMenu.hidden = !next;
    el.effortBtn.setAttribute("aria-expanded", next ? "true" : "false");
}

async function setEffort(value) {
    if (!["low", "medium", "high", "max", "ultra"].includes(value)) return;
    const changed = state.effort !== value;
    state.effort = value;
    syncUltra();
    toggleEffortMenu(false);
    if (changed && value === "ultra") playUltraEffect();
    if (!changed) return;
    try {
        const saved = await api("/api/settings", {
            method: "PUT",
            body: JSON.stringify({ effort: value }),
        });
        state.effort = saved.effort || value;
        syncUltra();
    } catch (err) {
        toast(err.message, "error");
    }
}

function profileById(id) {
    return state.profiles.find((item) => item.id === id) || null;
}

function fillProfileForm(profile) {
    el.profileName.value = profile ? profile.name || "" : "";
    el.baseUrl.value = profile ? profile.base_url || "" : "";
    el.apiKey.value = profile ? profile.api_key || "" : "";
    el.modelName.value = profile ? profile.model || "" : "";
}

function renderProfiles() {
    if (!el.profileList) return;
    el.profileList.innerHTML = "";
    if (!state.profiles.length) {
        const empty = document.createElement("p");
        empty.className = "profile-empty";
        empty.textContent = tr("profile_empty");
        el.profileList.append(empty);
        return;
    }
    for (const profile of state.profiles) {
        const row = document.createElement("div");
        row.className = "profile-row";
        if (profile.active) row.classList.add("is-active");
        if (profile.id === state.editingProfileId) row.classList.add("is-editing");

        const pick = document.createElement("button");
        pick.type = "button";
        pick.className = "profile-pick";
        pick.title = tr("profile_activate");
        pick.setAttribute("aria-label", `${tr("profile_activate")}: ${profile.name}`);
        const dot = document.createElement("span");
        dot.className = "profile-dot";
        if (profile.active) dot.innerHTML = '<i class="bi bi-check-lg" aria-hidden="true"></i>';
        const info = document.createElement("span");
        info.className = "profile-info";
        const name = document.createElement("span");
        name.className = "profile-name";
        name.textContent = profile.name;
        const meta = document.createElement("span");
        meta.className = "profile-meta";
        meta.dir = "ltr";
        meta.textContent = [profile.model, profile.base_url].filter(Boolean).join(" · ");
        info.append(name, meta);
        pick.append(dot, info);
        pick.addEventListener("click", () => activateProfile(profile.id));

        const actions = document.createElement("div");
        actions.className = "profile-actions";
        const edit = document.createElement("button");
        edit.type = "button";
        edit.className = "profile-action";
        edit.title = tr("profile_edit");
        edit.setAttribute("aria-label", tr("profile_edit"));
        edit.innerHTML = '<i class="bi bi-pencil" aria-hidden="true"></i>';
        edit.addEventListener("click", () => editProfile(profile.id));
        const del = document.createElement("button");
        del.type = "button";
        del.className = "profile-action";
        del.title = tr("profile_delete");
        del.setAttribute("aria-label", tr("profile_delete"));
        del.innerHTML = '<i class="bi bi-trash3" aria-hidden="true"></i>';
        del.addEventListener("click", () => removeProfile(profile));
        actions.append(edit, del);

        row.append(pick, actions);
        el.profileList.append(row);
    }
}

async function loadProfiles() {
    try {
        state.profiles = await api("/api/profiles");
    } catch (err) {
        state.profiles = [];
        toast(err.message, "error");
    }
    renderProfiles();
}

async function activateProfile(id) {
    const profile = profileById(id);
    if (!profile) return;
    if (profile.active) {
        fillProfileForm(profile);
        return;
    }
    try {
        const data = await api(`/api/profiles/${id}/activate`, { method: "POST", body: "{}" });
        state.profiles = state.profiles.map((item) => ({ ...item, active: item.id === id }));
        state.editingProfileId = null;
        fillProfileForm(data.profile);
        if (data.settings && data.settings.workspace) {
            el.workspacePath.value = data.settings.workspace;
        }
        renderProfiles();
        updateModelState(profile.base_url && profile.model ? profile.model : "");
        toast(tr("profile_activated", { name: profile.name }), "success");
    } catch (err) {
        toast(err.message, "error");
    }
}

function editProfile(id) {
    const profile = profileById(id);
    if (!profile) return;
    state.editingProfileId = id;
    fillProfileForm(profile);
    renderProfiles();
    el.profileName.focus();
}

function startNewProfile() {
    state.editingProfileId = null;
    fillProfileForm(null);
    renderProfiles();
    el.profileName.focus();
}

async function removeProfile(profile) {
    if (!window.confirm(tr("profile_delete_confirm", { name: profile.name }))) return;
    try {
        await api(`/api/profiles/${profile.id}`, { method: "DELETE" });
        if (state.editingProfileId === profile.id) state.editingProfileId = null;
        await loadProfiles();
        if (profile.active) el.profileName.value = "";
        toast(tr("profile_deleted"), "success");
    } catch (err) {
        toast(err.message, "error");
    }
}

async function saveProfileAsNew() {
    const name = el.profileName.value.trim();
    if (!name) {
        toast(tr("profile_need_name"), "warning");
        el.profileName.focus();
        return;
    }
    el.profileSaveBtn.disabled = true;
    try {
        const created = await api("/api/profiles", {
            method: "POST",
            body: JSON.stringify({
                name,
                base_url: el.baseUrl.value.trim(),
                api_key: el.apiKey.value.trim(),
                model: el.modelName.value.trim(),
                activate: true,
            }),
        });
        state.editingProfileId = null;
        await loadProfiles();
        updateModelState(created.base_url && created.model ? created.model : "");
        toast(tr("profile_saved"), "success");
    } catch (err) {
        toast(err.message, "error");
    } finally {
        el.profileSaveBtn.disabled = false;
    }
}

async function openSettings() {
    showDrawer(el.settingsDrawer, el.settingsClose);
    state.editingProfileId = null;
    try {
        const data = await api("/api/settings");
        el.baseUrl.value = data.base_url || "";
        el.apiKey.value = data.api_key || "";
        el.modelName.value = data.model || "";
        el.workspacePath.value = data.workspace || "";
        await loadProfiles();
        const active = state.profiles.find((item) => item.active);
        el.profileName.value = active ? active.name : "";
    } catch (err) {
        toast(err.message, "error");
    }
}

function closeSettings() {
    closeDrawers();
    el.settingsBtn.focus();
}

function updateModelState(name) {
    const connected = Boolean(name);
    el.modelState.classList.toggle("is-live", connected);
    el.modelStateText.textContent = connected
        ? tr("model_connected", { name })
        : tr("model_waiting");
}

async function saveSettings(event) {
    event.preventDefault();
    const active = state.profiles.find((item) => item.active) || null;
    const target = profileById(state.editingProfileId) || active;
    const name = el.profileName.value.trim();
    if (target && !name) {
        toast(tr("profile_need_name"), "warning");
        el.profileName.focus();
        return;
    }
    try {
        const saved = await api("/api/settings", {
            method: "PUT",
            body: JSON.stringify({
                base_url: el.baseUrl.value.trim(),
                api_key: el.apiKey.value.trim(),
                model: el.modelName.value.trim(),
                workspace: el.workspacePath.value.trim(),
            }),
        });
        el.baseUrl.value = saved.base_url || "";
        el.apiKey.value = saved.api_key || "";
        el.modelName.value = saved.model || "";
        el.workspacePath.value = saved.workspace || "";
        if (saved.effort) state.effort = saved.effort;
        syncUltra();
        state.defaultWorkspace = saved.workspace || "";
        refreshFolderChip();
        updateModelState(saved.base_url && saved.model ? saved.model : "");
        if (target && saved.base_url && saved.model) {
            await api(`/api/profiles/${target.id}`, {
                method: "PUT",
                body: JSON.stringify({
                    name,
                    base_url: saved.base_url,
                    api_key: saved.api_key,
                    model: saved.model,
                }),
            });
            state.editingProfileId = null;
            await loadProfiles();
        }
        toast(tr("settings_saved"), "success");
    } catch (err) {
        toast(err.message, "error");
    }
}

async function loadModels() {
    const baseUrl = el.baseUrl.value.trim();
    if (!baseUrl) {
        toast(tr("models_need_url"), "warning");
        return;
    }
    el.loadModelsBtn.disabled = true;
    try {
        const data = await api("/api/models", {
            method: "POST",
            body: JSON.stringify({ base_url: baseUrl, api_key: el.apiKey.value.trim() }),
        });
        el.modelOptions.innerHTML = "";
        for (const name of data.models) {
            const option = document.createElement("option");
            option.value = name;
            el.modelOptions.append(option);
        }
        if (data.models.length) {
            toast(tr("models_loaded", { count: fa(data.models.length) }), "success");
            if (!el.modelName.value.trim()) el.modelName.value = data.models[0];
        } else {
            toast(tr("models_empty"), "warning");
        }
    } catch (err) {
        toast(err.message, "error");
    } finally {
        el.loadModelsBtn.disabled = false;
    }
}

function renderChart(days) {
    if (typeof Chart === "undefined") return;
    const now = new Date();
    const todayLocal = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const labels = days.map((d) => {
        const date = new Date(d.date + "T00:00:00");
        const isToday = d.date === todayLocal;
        return isToday ? tr("today") : dateFmt.format(date);
    });
    const values = days.map((d) => d.count);

    const chartFont = LANG === "fa" ? "Vazirmatn" : '"JetBrains Mono", Vazirmatn';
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
                        afterLabel: (ctx) =>
                            tr("chart_tooltip_tokens", {
                                count: fa(days[ctx.dataIndex]?.tokens || 0),
                            }),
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
            rememberActiveConversation(state.activeId);
            state.pendingWorkspace = null;
            socket.emit("join", { conversation_id: conversation.id });
        }
        refreshFolderChip();
        setActiveHeader(conversation.title, true);
        appendUserMessage(message);
        if (!state.streaming) {
            const typing = createTypingNode();
            el.thread.append(typing);
        }
        scrollToBottom(true);

        const existing = state.conversations.find((c) => c.id === conversation.id);
        if (existing) Object.assign(existing, conversation);
        else state.conversations.unshift(conversation);
        state.conversations.sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at));
        renderConversations();
    });

    socket.on("conversation_created", ({ conversation }) => {
        if (!conversation) return;
        const existing = state.conversations.find((c) => c.id === conversation.id);
        if (existing) Object.assign(existing, conversation);
        else state.conversations.unshift(conversation);
        state.conversations.sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at));
        renderConversations();
    });

    socket.on("stream_snapshot", handleStreamSnapshot);
    socket.on("stream_start", handleStreamStart);
    socket.on("stream_chunk", handleStreamChunk);
    socket.on("stream_end", handleStreamEnd);
    socket.on("tool_start", handleToolStart);
    socket.on("tool_end", handleToolEnd);
    socket.on("approval_request", handleApprovalRequest);
    socket.on("clarify_request", handleClarifyRequest);
    socket.on("queue_updated", handleQueueUpdated);
    socket.on("running_conversations", ({ running }) => {
        state.running = new Set(running || []);
        if (state.activeId) state.streaming = state.running.has(state.activeId);
        updateSendState();
        updateStopButton();
    });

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
        updateCommandMenu();
    });

    el.attachBtn.addEventListener("click", () => el.fileInput.click());
    el.micBtn.addEventListener("click", toggleMic);
    el.speakBtn.addEventListener("click", toggleReplies);
    el.fileInput.addEventListener("change", () => {
        if (el.fileInput.files && el.fileInput.files.length) addImageFiles(el.fileInput.files);
        el.fileInput.value = "";
    });
    el.input.addEventListener("paste", (event) => {
        const items = event.clipboardData ? event.clipboardData.items || [] : [];
        const files = [];
        for (const item of items) {
            if (item.kind === "file" && item.type.startsWith("image/")) {
                const file = item.getAsFile();
                if (file) files.push(file);
            }
        }
        if (files.length) {
            event.preventDefault();
            addImageFiles(files);
        }
    });
    el.composer.addEventListener("dragover", (event) => event.preventDefault());
    el.composer.addEventListener("drop", (event) => {
        event.preventDefault();
        if (event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files.length) {
            addImageFiles(event.dataTransfer.files);
        }
    });

    el.input.addEventListener("keydown", (e) => {
        if (!el.cmdMenu.hidden) {
            if (e.key === "ArrowDown") {
                e.preventDefault();
                highlightCommand((state.menuIndex + 1) % state.menuItems.length);
                return;
            }
            if (e.key === "ArrowUp") {
                e.preventDefault();
                const next = state.menuIndex <= 0 ? state.menuItems.length - 1 : state.menuIndex - 1;
                highlightCommand(next);
                return;
            }
            if (e.key === "Tab" || (e.key === "Enter" && state.menuIndex >= 0)) {
                e.preventDefault();
                chooseCommand(state.menuIndex >= 0 ? state.menuIndex : 0);
                return;
            }
            if (e.key === "Escape") {
                hideCommandMenu();
                return;
            }
        }
        if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
            e.preventDefault();
            sendMessage();
        }
    });

    el.settingsBtn.addEventListener("click", openSettings);
    el.settingsClose.addEventListener("click", closeSettings);
    el.settingsForm.addEventListener("submit", saveSettings);
    if (el.effortBtn && el.effortMenu) {
        el.effortBtn.addEventListener("click", (event) => {
            event.stopPropagation();
            toggleEffortMenu();
        });
        el.effortMenu.addEventListener("click", (event) => {
            const option = event.target.closest(".effort-opt");
            if (option) setEffort(option.dataset.effort);
        });
        document.addEventListener("click", (event) => {
            if (el.effortMenu.hidden) return;
            if (!el.effortMenu.contains(event.target) && !el.effortBtn.contains(event.target)) {
                toggleEffortMenu(false);
            }
        });
    }
    el.loadModelsBtn.addEventListener("click", loadModels);
    if (el.profileNewBtn) el.profileNewBtn.addEventListener("click", startNewProfile);
    if (el.profileSaveBtn) el.profileSaveBtn.addEventListener("click", saveProfileAsNew);
    el.chooseFolderBtn.addEventListener("click", () => openFolderPicker("settings"));
    el.folderChip.addEventListener("click", () => {
        openFolderPicker("conversation");
    });
    el.foldersClose.addEventListener("click", closeDrawers);
    el.folderSelectBtn.addEventListener("click", selectFolder);
    el.folderUp.addEventListener("click", () => {
        if (el.folderUp.dataset.parent) loadFolders(el.folderUp.dataset.parent);
    });
    el.folderPathInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
            e.preventDefault();
            loadFolders(el.folderPathInput.value.trim());
        }
    });
    el.messages.addEventListener("scroll", updateScrollButton, { passive: true });
    el.scrollBottom.addEventListener("click", () => {
        el.messages.scrollTo({ top: el.messages.scrollHeight, behavior: "smooth" });
    });

    el.thread.addEventListener("click", (event) => {
        const button = event.target.closest(".md-copy");
        if (!button) return;
        const code = button.closest(".md-code")?.querySelector("code");
        if (!code) return;
        navigator.clipboard.writeText(code.textContent).then(
            () => toast(tr("copy_code_done"), "success"),
            () => toast(tr("copy_failed"), "warning")
        );
    });

    el.newChatBtn.addEventListener("click", startNewConversation);
    if (el.stopBtn) {
        el.stopBtn.addEventListener("click", () => {
            if (!state.activeId) return;
            socket.emit("stop_agent", { conversation_id: state.activeId });
            toast(tr("stopped"), "info");
        });
    }
    el.renameBtn.addEventListener("click", startRename);

    el.menuBtn.addEventListener("click", () => {
        if (isDesktop()) setCollapsed(!el.app.classList.contains("is-collapsed"));
        else setSidebar(true);
    });
    el.sidebarClose.addEventListener("click", () => setSidebar(false));
    el.scrim.addEventListener("click", () => setSidebar(false));

    el.statsBtn.addEventListener("click", openStats);
    el.statsClose.addEventListener("click", closeStats);
    if (el.factsBtn) el.factsBtn.addEventListener("click", openFacts);
    if (el.factsClose) el.factsClose.addEventListener("click", closeFacts);
    if (el.factsForm) el.factsForm.addEventListener("submit", addFact);
    if (el.factsList) {
        el.factsList.addEventListener("click", (event) => {
            const button = event.target.closest("button[data-action]");
            if (!button) return;
            const card = button.closest(".fact-card");
            if (!card) return;
            if (button.dataset.action === "edit") startEditFact(card);
            else if (button.dataset.action === "delete") deleteFact(card);
            else if (button.dataset.action === "save") saveFact(card);
            else if (button.dataset.action === "cancel") loadFacts();
        });
    }
    if (el.quitBtn) el.quitBtn.addEventListener("click", openQuitConfirm);
    if (el.quitConfirmYes) el.quitConfirmYes.addEventListener("click", confirmQuit);
    if (el.quitConfirmNo) el.quitConfirmNo.addEventListener("click", closeQuitConfirm);
    if (el.quitConfirm) {
        el.quitConfirm.addEventListener("click", (event) => {
            if (event.target === el.quitConfirm) closeQuitConfirm();
        });
    }
    el.drawerScrim.addEventListener("click", closeDrawers);

    document.addEventListener("keydown", (e) => {
        const tag = (e.target.tagName || "").toLowerCase();
        const typing = tag === "input" || tag === "textarea" || e.target.isContentEditable;
        if (e.key === "Escape") {
            if (el.quitConfirm && !el.quitConfirm.hidden) {
                closeQuitConfirm();
                return;
            }
            if (el.effortMenu && !el.effortMenu.hidden) toggleEffortMenu(false);
            if (
                el.statsDrawer.classList.contains("is-open") ||
                el.factsDrawer.classList.contains("is-open") ||
                el.settingsDrawer.classList.contains("is-open") ||
                el.foldersDrawer.classList.contains("is-open")
            ) closeDrawers();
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
    initVoice();
    syncUltra();
    initKnight();
    connectSocket();
    loadConversations().then(() => {
        const saved = savedActiveConversation();
        if (saved) openConversation(saved);
    });
    loadFolderDefaults();
    fetch("/api/running")
        .then((res) => res.json())
        .then((data) => {
            state.running = new Set(data.running || []);
            if (state.activeId) state.streaming = state.running.has(state.activeId);
            updateSendState();
            updateStopButton();
        })
        .catch(() => {});
    updateSendState();
    autoGrow();
    updateScrollButton();
}

init();
