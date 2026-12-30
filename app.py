#!/usr/bin/env python3
import base64
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, g, jsonify, redirect, render_template, request, send_file, session, url_for
from flask_socketio import SocketIO, emit, join_room, leave_room
from extensions import db
from sqlalchemy import inspect as sa_inspect, text

import config
from blueprints import main_bp, conversations_bp, settings_bp
from services.agent import run_agent, CancelledError
from models import (
    User,
    UserSettings,
    ModelProfile,
    profile_to_dict,
    Conversation,
    Message,
    QueuedPrompt,
    Schedule,
    Job,
    schedule_to_dict,
    job_to_dict,
    utcnow,
    iso,
    parse_attachments,
    conversation_workspace,
)
from services import automation, experience, facts, learning, memory
from services.commands import parse_command, run_command
from services.i18n import TRANSLATIONS, get_lang, t, translate
from services.llm import ModelClient, ModelError, normalize_base_url
from services.tools import TOOL_SPECS, ToolError

DATA_DIR = str(config.DATA_DIR)
os.makedirs(os.path.join(DATA_DIR, "instance"), exist_ok=True)

app = Flask(__name__)
app.config.from_object(config)
db.init_app(app)
socketio = SocketIO(app, async_mode="threading")

LOCAL_USER_ID = 1
DEFAULT_TITLES = {"گفتگوی تازه", "New conversation"}
PENDING = {}
PENDING_LOCK = threading.Lock()
INBOX = {}
INBOX_LOCK = threading.Lock()
RUNNING = set()
CANCEL_EVENTS = {}
CANCEL_LOCK = threading.Lock()
LIVE_STREAMS = {}
LIVE_LOCK = threading.Lock()
CONV_LOCKS = {}
CONV_LOCKS_LOCK = threading.Lock()


def utcnow():
    return datetime.now(timezone.utc)


MIME_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}
MIME_BY_EXT = {ext: mime for mime, ext in MIME_EXT.items()}
SERVED_MIME = {
    **MIME_BY_EXT,
    ".svg": "image/svg+xml",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".pdf": "application/pdf",
}


def parse_attachments(raw):
    try:
        items = json.loads(raw or "[]")
    except ValueError:
        return []
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict) and item.get("file")]


def attachment_path(rel):
    parts = str(rel or "").split("/")
    if len(parts) < 2 or parts[0] != "uploads":
        return None
    base = Path(config.UPLOAD_DIR).resolve()
    target = (base / Path(*parts[1:])).resolve()
    if base not in target.parents:
        return None
    return target


def save_chat_attachments(conversation_id, raw_items):
    if not isinstance(raw_items, list):
        return []
    folder = Path(config.UPLOAD_DIR) / f"conv-{conversation_id}"
    saved = []
    for item in raw_items[: config.MAX_CHAT_IMAGES]:
        if not isinstance(item, dict):
            continue
        mime = str(item.get("mime") or "").lower()
        ext = MIME_EXT.get(mime)
        if ext is None:
            continue
        data_raw = str(item.get("data") or "")
        if data_raw.startswith("data:") and "," in data_raw:
            data_raw = data_raw.split(",", 1)[1]
        try:
            data = base64.b64decode(data_raw, validate=True)
        except (base64.binascii.Error, ValueError):
            continue
        if not data or len(data) > config.MAX_IMAGE_BYTES:
            continue
        folder.mkdir(parents=True, exist_ok=True)
        name = uuid.uuid4().hex + ext
        (folder / name).write_bytes(data)
        saved.append(
            {
                "name": str(item.get("name") or name)[:120],
                "mime": mime,
                "file": f"uploads/conv-{conversation_id}/{name}",
                "size": len(data),
            }
        )
    return saved


def save_generated_media(conversation_id, path, kind="image"):
    source = Path(path)
    if not source.is_file():
        return None
    ext = source.suffix.lower()
    mime = SERVED_MIME.get(ext)
    if mime is None:
        return None
    media_kind = kind if kind in ("image", "audio", "video", "file") else mime.split("/", 1)[0]
    folder = Path(config.UPLOAD_DIR) / f"conv-{conversation_id}"
    folder.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + ext
    target = folder / name
    shutil.copyfile(source, target)
    return {
        "name": source.name,
        "mime": mime,
        "file": f"uploads/conv-{conversation_id}/{name}",
        "size": target.stat().st_size,
        "kind": media_kind,
    }


def conversation_workspace(conv):
    path = (conv.workspace or "").strip() or config.DEFAULT_WORKSPACE
    path = os.path.abspath(os.path.expanduser(path))
    return path if os.path.isdir(path) else DATA_DIR


def iso(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def safe_next_path(target):
    if not target or not isinstance(target, str):
        return None
    if not target.startswith("/") or target.startswith("//"):
        return None
    if "\\" in target or any(ord(ch) < 32 for ch in target):
        return None
    return target


def load_settings(user_id):
    row = db.session.get(UserSettings, user_id)
    workspace = (row.workspace if row else "") or config.DEFAULT_WORKSPACE
    workspace = os.path.abspath(os.path.expanduser(workspace))
    if not os.path.isdir(workspace):
        workspace = DATA_DIR
    effort = ((getattr(row, "effort", "") if row else "") or config.DEFAULT_EFFORT).strip().lower()
    if effort not in config.EFFORT_LEVELS:
        effort = config.DEFAULT_EFFORT
    return {
        "base_url": (row.base_url if row else "") or config.DEFAULT_BASE_URL,
        "api_key": (row.api_key if row else "") or config.DEFAULT_API_KEY,
        "model": (row.model if row else "") or config.DEFAULT_MODEL,
        "workspace": workspace,
        "effort": effort,
        "email_address": (getattr(row, "email_address", "") if row else "") or "",
        "email_password": (getattr(row, "email_password", "") if row else "") or "",
        "imap_host": (getattr(row, "imap_host", "") if row else "") or "",
        "imap_port": int((getattr(row, "imap_port", 0) if row else 0) or 993),
    }


def save_settings(user_id, values):
    row = db.session.get(UserSettings, user_id)
    if row is None:
        row = UserSettings(user_id=user_id)
        db.session.add(row)
    for field in (
        "base_url",
        "api_key",
        "model",
        "workspace",
        "effort",
        "email_address",
        "email_password",
        "imap_host",
        "imap_port",
    ):
        if field in values:
            setattr(row, field, values[field])
    row.updated_at = utcnow()
    db.session.commit()
    return load_settings(user_id)


def active_profile(user_id):
    return ModelProfile.query.filter_by(user_id=user_id, is_active=True).first()


def set_active_profile(row):
    ModelProfile.query.filter_by(user_id=row.user_id, is_active=True).update(
        {"is_active": False}
    )
    row.is_active = True
    row.updated_at = utcnow()
    save_settings(
        row.user_id,
        {"base_url": row.base_url, "api_key": row.api_key, "model": row.model},
    )


def profile_values(payload, current=None):
    current = current or {}
    name = str(payload.get("name", current.get("name", "")) or "").strip()[:120]
    base_url = normalize_base_url(payload.get("base_url", current.get("base_url", "")))
    api_key = str(payload.get("api_key", current.get("api_key", "")) or "").strip()[:500]
    model = str(payload.get("model", current.get("model", "")) or "").strip()[:200]
    return name, base_url, api_key, model


def profile_error(name, base_url, model):
    if not name:
        return t("profile_need_name")
    if not base_url.startswith(("http://", "https://")):
        return t("url_invalid")
    if not model:
        return t("profile_incomplete")
    return None


def model_status(user_id):
    settings = load_settings(user_id)
    return {
        "connected": bool(settings["base_url"] and settings["model"]),
        "name": settings["model"] or "",
    }


def ensure_local_user():
    user = db.session.get(User, LOCAL_USER_ID)
    if user is None:
        user = User(
            id=LOCAL_USER_ID,
            first_name="Local",
            last_name="User",
            username="local",
            password_hash="",
        )
        db.session.add(user)
        db.session.commit()
    return user



@main_bp.get("/lang/<code>")
def set_language(code):
    if code in TRANSLATIONS:
        session["lang"] = code
    target = safe_next_path(request.args.get("next")) or url_for("main.index")
    response = redirect(target)
    if code in TRANSLATIONS:
        response.set_cookie("toz_lang", code, max_age=60 * 60 * 24 * 365, samesite="Lax")
    return response


@main_bp.get("/")
def index():
    return render_template(
        "index.html",
        model=model_status(LOCAL_USER_ID),
        js_i18n=TRANSLATIONS[g.lang],
    )


@app.before_request
def load_context():
    g.user = ensure_local_user()
    if "lang" not in session and "toz_lang" not in request.cookies:
        row = db.session.get(UserSettings, LOCAL_USER_ID)
        if row is not None and row.language in TRANSLATIONS:
            session["lang"] = row.language
    g.lang = get_lang()


@app.context_processor
def inject_helpers():
    lang = get_lang()
    return {
        "t": t,
        "lang": lang,
        "switch_lang": "en" if lang == "fa" else "fa",
        "switch_label": TRANSLATIONS[lang]["switch_language"],
        "next_path": request.full_path.rstrip("?"),
    }


@settings_bp.get("/api/settings")
def get_settings():
    return jsonify(load_settings(LOCAL_USER_ID))


@settings_bp.put("/api/settings")
def update_settings():
    payload = request.get_json(silent=True) or {}
    current = load_settings(LOCAL_USER_ID)
    base_url = normalize_base_url(payload.get("base_url", current["base_url"]))
    api_key = str(payload.get("api_key", current["api_key"]) or "").strip()
    model = str(payload.get("model", current["model"]) or "").strip()[:200]
    raw_workspace = str(payload.get("workspace", current["workspace"]) or "").strip()
    effort = str(payload.get("effort", current.get("effort", config.DEFAULT_EFFORT)) or "").strip().lower()
    if effort not in config.EFFORT_LEVELS:
        return jsonify({"error": t("effort_invalid")}), 400
    if base_url and not base_url.startswith(("http://", "https://")):
        return jsonify({"error": t("url_invalid")}), 400
    workspace = os.path.abspath(os.path.expanduser(raw_workspace)) if raw_workspace else DATA_DIR
    if not os.path.isdir(workspace):
        return jsonify({"error": t("workspace_invalid")}), 400
    email_address = str(payload.get("email_address", current.get("email_address", "")) or "").strip()[:200]
    email_password = str(payload.get("email_password", current.get("email_password", "")) or "").strip()[:500]
    imap_host = str(payload.get("imap_host", current.get("imap_host", "")) or "").strip()[:200]
    try:
        imap_port = int(payload.get("imap_port", current.get("imap_port", 993)) or 993)
    except (TypeError, ValueError):
        return jsonify({"error": t("email_port_invalid")}), 400
    if imap_port < 1 or imap_port > 65535:
        return jsonify({"error": t("email_port_invalid")}), 400
    saved = save_settings(
        LOCAL_USER_ID,
        {
            "base_url": base_url,
            "api_key": api_key,
            "model": model,
            "workspace": workspace,
            "effort": effort,
            "email_address": email_address,
            "email_password": email_password,
            "imap_host": imap_host,
            "imap_port": imap_port,
        },
    )
    return jsonify(saved)


@settings_bp.get("/api/profiles")
def list_profiles():
    rows = (
        ModelProfile.query.filter_by(user_id=LOCAL_USER_ID)
        .order_by(ModelProfile.id.asc())
        .all()
    )
    return jsonify([profile_to_dict(row) for row in rows])


@settings_bp.post("/api/profiles")
def create_profile():
    payload = request.get_json(silent=True) or {}
    name, base_url, api_key, model = profile_values(payload)
    error = profile_error(name, base_url, model)
    if error:
        return jsonify({"error": error}), 400
    row = ModelProfile(
        user_id=LOCAL_USER_ID,
        name=name,
        base_url=base_url,
        api_key=api_key,
        model=model,
    )
    db.session.add(row)
    db.session.flush()
    if payload.get("activate") or active_profile(LOCAL_USER_ID) is None:
        set_active_profile(row)
    else:
        db.session.commit()
    return jsonify(profile_to_dict(row)), 201


@settings_bp.put("/api/profiles/<int:profile_id>")
def update_profile(profile_id):
    row = ModelProfile.query.filter_by(id=profile_id, user_id=LOCAL_USER_ID).first()
    if row is None:
        return jsonify({"error": t("profile_not_found")}), 404
    payload = request.get_json(silent=True) or {}
    name, base_url, api_key, model = profile_values(payload, profile_to_dict(row))
    error = profile_error(name, base_url, model)
    if error:
        return jsonify({"error": error}), 400
    row.name = name
    row.base_url = base_url
    row.api_key = api_key
    row.model = model
    row.updated_at = utcnow()
    if row.is_active:
        save_settings(
            LOCAL_USER_ID,
            {"base_url": base_url, "api_key": api_key, "model": model},
        )
    else:
        db.session.commit()
    return jsonify(profile_to_dict(row))


@settings_bp.delete("/api/profiles/<int:profile_id>")
def delete_profile(profile_id):
    row = ModelProfile.query.filter_by(id=profile_id, user_id=LOCAL_USER_ID).first()
    if row is None:
        return jsonify({"error": t("profile_not_found")}), 404
    db.session.delete(row)
    db.session.commit()
    return jsonify({"ok": True})


@settings_bp.post("/api/profiles/<int:profile_id>/activate")
def activate_profile(profile_id):
    row = ModelProfile.query.filter_by(id=profile_id, user_id=LOCAL_USER_ID).first()
    if row is None:
        return jsonify({"error": t("profile_not_found")}), 404
    set_active_profile(row)
    return jsonify(
        {
            "profile": profile_to_dict(row),
            "settings": load_settings(LOCAL_USER_ID),
        }
    )


@settings_bp.post("/api/models")
def list_models():
    payload = request.get_json(silent=True) or {}
    current = load_settings(LOCAL_USER_ID)
    base_url = normalize_base_url(payload.get("base_url") or current["base_url"])
    api_key = payload.get("api_key")
    if api_key is None or api_key == "":
        api_key = current["api_key"]
    if not base_url:
        return jsonify({"error": t("models_need_url")}), 400
    if not base_url.startswith(("http://", "https://")):
        return jsonify({"error": t("url_invalid")}), 400
    try:
        models = ModelClient(base_url, api_key, "").list_models()
    except ModelError as exc:
        return jsonify({"error": str(exc)}), 502
    return jsonify({"models": models})


@conversations_bp.get("/api/conversations")
def list_conversations():
    rows = (
        Conversation.query.filter_by(user_id=LOCAL_USER_ID)
        .order_by(Conversation.updated_at.desc())
        .all()
    )
    return jsonify([c.to_dict(with_count=True) for c in rows])


@conversations_bp.post("/api/conversations")
def create_conversation():
    payload = request.get_json(silent=True) or {}
    title = (payload.get("title") or "").strip()[:120] or t("new_conversation")
    raw_workspace = str(payload.get("workspace") or "").strip()
    if raw_workspace:
        workspace = os.path.abspath(os.path.expanduser(raw_workspace))
        if not os.path.isdir(workspace):
            return jsonify({"error": t("workspace_invalid")}), 400
    else:
        workspace = load_settings(LOCAL_USER_ID)["workspace"]
    conv = Conversation(user_id=LOCAL_USER_ID, title=title, workspace=workspace)
    db.session.add(conv)
    db.session.commit()
    return jsonify(conv.to_dict(with_count=True)), 201


@conversations_bp.get("/api/folders")
def browse_folders():
    home = os.path.expanduser("~")
    raw = (request.args.get("path") or "").strip()
    target = os.path.abspath(os.path.expanduser(raw)) if raw else home
    if not os.path.isdir(target):
        target = home if os.path.isdir(home) else DATA_DIR
    dirs = []
    try:
        entries = sorted(
            Path(target).iterdir(), key=lambda item: item.name.lower()
        )
    except OSError:
        entries = []
    for entry in entries:
        if entry.name.startswith("."):
            continue
        try:
            if not entry.is_dir():
                continue
        except OSError:
            continue
        dirs.append({"name": entry.name, "path": str(entry)})
        if len(dirs) >= 300:
            break
    shortcuts = []
    for name in ("Desktop", "Documents", "Downloads", "Projects"):
        path = os.path.join(home, name)
        if os.path.isdir(path):
            shortcuts.append({"name": name, "path": path})
    shortcuts.insert(0, {"name": "Home", "path": home})
    parent = os.path.dirname(target) if target != "/" else None
    return jsonify(
        {
            "path": target,
            "parent": parent,
            "shortcuts": shortcuts,
            "dirs": dirs,
        }
    )


@conversations_bp.get("/api/uploads/<path:relpath>")
def serve_upload(relpath):
    parts = relpath.split("/")
    conversation_id = None
    if parts and parts[0].startswith("conv-"):
        try:
            conversation_id = int(parts[0][5:])
        except ValueError:
            conversation_id = None
    if conversation_id is None or owned_conversation(conversation_id) is None:
        return jsonify({"error": t("conv_not_found")}), 404
    target = attachment_path("uploads/" + relpath)
    if target is None or not target.is_file():
        return jsonify({"error": t("conv_not_found")}), 404
    mime = SERVED_MIME.get(target.suffix.lower(), "application/octet-stream")
    response = send_file(target, mimetype=mime)
    if mime == "image/svg+xml":
        response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
    return response


def owned_conversation(conversation_id):
    return Conversation.query.filter_by(id=conversation_id, user_id=LOCAL_USER_ID).first()


@conversations_bp.get("/api/conversations/<int:conversation_id>")
def get_conversation(conversation_id):
    conv = owned_conversation(conversation_id)
    if conv is None:
        return jsonify({"error": t("conv_not_found")}), 404
    return jsonify(
        {
            "conversation": conv.to_dict(with_count=True),
            "messages": [m.to_dict() for m in conv.messages],
            "queue": [row.to_dict() for row in queue_rows(conv.id)],
        }
    )


@conversations_bp.patch("/api/conversations/<int:conversation_id>")
def rename_conversation(conversation_id):
    conv = owned_conversation(conversation_id)
    if conv is None:
        return jsonify({"error": t("conv_not_found")}), 404
    payload = request.get_json(silent=True) or {}
    if "title" in payload:
        title = (payload.get("title") or "").strip()[:120]
        if not title:
            return jsonify({"error": t("title_empty")}), 400
        conv.title = title
    if "workspace" in payload:
        raw = str(payload.get("workspace") or "").strip()
        if raw:
            workspace = os.path.abspath(os.path.expanduser(raw))
            if not os.path.isdir(workspace):
                return jsonify({"error": t("workspace_invalid")}), 400
            conv.workspace = workspace
    db.session.commit()
    return jsonify(conv.to_dict(with_count=True))


@conversations_bp.delete("/api/conversations/<int:conversation_id>")
def delete_conversation(conversation_id):
    conv = owned_conversation(conversation_id)
    if conv is None:
        return jsonify({"error": t("conv_not_found")}), 404
    QueuedPrompt.query.filter_by(conversation_id=conversation_id).delete(synchronize_session=False)
    db.session.delete(conv)
    db.session.commit()
    live_clear(conversation_id)
    folder = Path(config.UPLOAD_DIR) / f"conv-{conversation_id}"
    if folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)
    return jsonify({"deleted": conversation_id})


@conversations_bp.patch("/api/queue/<int:item_id>")
def update_queue_item(item_id):
    item = db.session.get(QueuedPrompt, item_id)
    if item is None or owned_conversation(item.conversation_id) is None:
        return jsonify({"error": t("queue_item_missing")}), 404
    payload = request.get_json(silent=True) or {}
    content = str(payload.get("content") or "").strip()
    if not content:
        return jsonify({"error": t("queue_empty")}), 400
    item.content = content[:8000]
    db.session.commit()
    emit_queue(item.conversation_id)
    return jsonify(item.to_dict())


@conversations_bp.delete("/api/queue/<int:item_id>")
def delete_queue_item(item_id):
    item = db.session.get(QueuedPrompt, item_id)
    if item is None or owned_conversation(item.conversation_id) is None:
        return jsonify({"error": t("queue_item_missing")}), 404
    conversation_id = item.conversation_id
    db.session.delete(item)
    db.session.commit()
    emit_queue(conversation_id)
    return jsonify({"deleted": item_id})


def user_stats(user_id):
    today = datetime.now().date()
    days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    start = datetime.combine(days[0], datetime.min.time()).astimezone(timezone.utc)
    messages = (
        Message.query.join(Conversation)
        .filter(Conversation.user_id == user_id, Message.created_at >= start)
        .all()
    )
    buckets = {day.isoformat(): 0 for day in days}
    token_buckets = {day.isoformat(): 0 for day in days}
    for msg in messages:
        created = msg.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        key = created.astimezone().date().isoformat()
        if key in buckets:
            buckets[key] += 1
            token_buckets[key] += (msg.prompt_tokens or 0) + (msg.completion_tokens or 0)
    assistant_count = (
        Message.query.join(Conversation)
        .filter(Conversation.user_id == user_id, Message.role == "assistant")
        .count()
    )
    def window_avg(begin, end):
        rows = (
            Message.query.join(Conversation)
            .filter(
                Conversation.user_id == user_id,
                Message.role == "assistant",
                Message.created_at >= begin,
                Message.created_at < end,
            )
            .all()
        )
        totals = []
        for row in rows:
            try:
                tokens = (row.prompt_tokens or 0) + (row.completion_tokens or 0)
                if tokens > 0 and tokens < 2**31:  # Reasonable upper bound
                    totals.append(tokens)
            except (TypeError, OverflowError):
                continue
        totals = [value for value in totals if value > 0]
        if not totals:
            return None
        return round(sum(totals) / len(totals))

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    avg_week = window_avg(now - timedelta(days=7), now + timedelta(days=1))
    avg_prev = window_avg(now - timedelta(days=14), now - timedelta(days=7))
    today_key = today.isoformat()
    return {
        "conversations": Conversation.query.filter_by(user_id=user_id).count(),
        "messages": Message.query.join(Conversation)
        .filter(Conversation.user_id == user_id)
        .count(),
        "assistant_messages": assistant_count,
        "tokens_today": token_buckets.get(today_key, 0),
        "avg_tokens_reply_week": avg_week,
        "avg_tokens_reply_prev": avg_prev,
        "lessons": len(experience.list_lessons()),
        "days": [
            {
                "date": day.isoformat(),
                "count": buckets[day.isoformat()],
                "tokens": token_buckets[day.isoformat()],
            }
            for day in days
        ],
    }


@settings_bp.get("/api/stats")
def stats():
    return jsonify(user_stats(LOCAL_USER_ID))


@settings_bp.get("/api/facts")
def list_facts():
    return jsonify({"facts": facts.list_facts()})


@settings_bp.post("/api/facts")
def add_fact():
    payload = request.get_json(silent=True) or {}
    try:
        fact_id = facts.add_fact(
            payload.get("kind") or "memory",
            payload.get("content") or "",
            payload.get("title") or "",
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"fact": facts.get_fact(fact_id)}), 201


@settings_bp.put("/api/facts/<int:fact_id>")
def update_fact(fact_id):
    payload = request.get_json(silent=True) or {}
    title = payload.get("title") if "title" in payload else None
    content = payload.get("content") if "content" in payload else None
    try:
        facts.update_fact(fact_id, content=content, title=title)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"fact": facts.get_fact(fact_id)})


@settings_bp.delete("/api/facts/<int:fact_id>")
def delete_fact(fact_id):
    try:
        facts.delete_fact(fact_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404
    return jsonify({"deleted": fact_id})


@settings_bp.get("/api/running")
def running():
    return jsonify({"running": sorted(RUNNING)})


def shutdown_process():
    time.sleep(0.4)
    os.kill(os.getpid(), signal.SIGTERM)


@settings_bp.post("/api/shutdown")
def shutdown_app():
    with CANCEL_LOCK:
        events = list(CANCEL_EVENTS.values())
    for event in events:
        event.set()
    threading.Thread(target=shutdown_process, daemon=True).start()
    return jsonify({"ok": True})



def generate_title(text, fallback):
    clean = " ".join(text.split())
    if len(clean) <= 42:
        return clean or fallback
    return clean[:42].rstrip() + "…"


def clean_dialogue(rows):
    dialogue = []
    for index, message in enumerate(rows):
        if message.role == "command":
            continue
        if message.role == "user" and parse_command(message.content) is not None:
            following = rows[index + 1] if index + 1 < len(rows) else None
            if following is not None and following.role == "command":
                continue
        if message.role not in ("user", "assistant"):
            continue
        dialogue.append(message)
    return dialogue


def build_history_from_dialogue(dialogue):
    if len(dialogue) > config.MAX_HISTORY_MESSAGES:
        dialogue = dialogue[-config.MAX_HISTORY_MESSAGES :]
        while dialogue and dialogue[0].role != "user":
            dialogue.pop(0)
    last = dialogue[-1] if dialogue else None
    history = []
    for message in dialogue:
        items = message.attachment_list()
        if not items:
            history.append({"role": message.role, "content": message.content})
            continue
        if message is last and message.role == "user":
            parts = []
            if (message.content or "").strip():
                parts.append({"type": "text", "text": message.content})
            for item in items:
                target = attachment_path(item.get("file"))
                if target is None or not target.is_file():
                    continue
                encoded = base64.b64encode(target.read_bytes()).decode("ascii")
                mime = item.get("mime") or "image/png"
                parts.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{encoded}"},
                    }
                )
            if any(part.get("type") == "image_url" for part in parts):
                history.append({"role": "user", "content": parts})
                continue
        paths = ", ".join(str(item.get("file")) for item in items)
        note = (
            f"[{len(items)} image(s) attached earlier. "
            f"Use view_image with this path to look again: {paths}]"
        )
        body = (message.content or "").strip()
        history.append({"role": "user", "content": (body + "\n" + note).strip()})
    return history


def build_history(rows):
    return build_history_from_dialogue(clean_dialogue(rows))


def summarize_history(settings, text, lang, usage):
    client = ModelClient(
        settings["base_url"], settings["api_key"], settings["model"], effort=settings.get("effort") or ""
    )
    language = "Persian (Farsi)" if lang == "fa" else "English"
    messages = [
        {
            "role": "system",
            "content": (
                "You summarize chat history for an agent. "
                "Reply with the summary only, no preamble."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Summarize the conversation below in {language}.\n"
                "Keep facts, decisions, file paths, commands, open tasks and user preferences. "
                "Use at most 8 short bullet points. Do not invent facts.\n\n"
                + text[:16000]
            ),
        },
    ]
    summary = client.complete(messages, usage)
    if not summary:
        raise ModelError("empty summary")
    return summary


def compact_conversation(conversation_id, settings, lang, usage=None):
    conv = db.session.get(Conversation, conversation_id)
    if conv is None:
        return 0
    dialogue = clean_dialogue(conv.messages)
    summary = (conv.summary or "").strip()
    upto = conv.summary_upto_id or 0
    active = [m for m in dialogue if m.id > upto]
    if len(active) <= config.KEEP_RECENT_MESSAGES:
        return 0
    recent = active[-config.KEEP_RECENT_MESSAGES :]
    cutoff = recent[0].id
    old = [m for m in active if m.id < cutoff]
    if not old:
        return 0
    lines = []
    if summary:
        lines.append("Earlier summary:\n" + summary)
    for message in old:
        who = "User" if message.role == "user" else "Assistant"
        body = (message.content or "").strip()
        if len(body) > 1500:
            body = body[:1500] + " ..."
        lines.append(f"{who}: {body}")
    try:
        new_summary = summarize_history(
            settings, "\n\n".join(lines), lang, usage or {}
        )
        conv.summary = new_summary[: config.SUMMARY_MAX_CHARS]
        conv.summary_upto_id = old[-1].id
        db.session.commit()
    except Exception:
        db.session.rollback()
        return 0
    return len(old)


def notify_compaction(conversation_id, lang, count):
    with app.app_context():
        message = store_reply(
            conversation_id,
            "command",
            translate(lang, "history_compacted", count=count),
        )
        conv = db.session.get(Conversation, conversation_id)
        payload = conv.to_dict(with_count=True) if conv is not None else None
    if payload is not None:
        socketio.emit(
            "message_created",
            {
                "conversation": payload,
                "message": message,
                "is_new_conversation": False,
            },
            to=f"conv-{conversation_id}",
        )


def prepare_history(conversation_id, settings, lang, usage):
    compacted = 0
    with app.app_context():
        conv = db.session.get(Conversation, conversation_id)
        if conv is None:
            return [], ""
        dialogue = clean_dialogue(conv.messages)
        upto = conv.summary_upto_id or 0
        active = [m for m in dialogue if m.id > upto]
        active_chars = sum(len(m.content or "") for m in active)
        if (
            len(active) > config.COMPACT_AFTER_MESSAGES
            or active_chars > config.COMPACT_AFTER_CHARS
        ):
            compacted = compact_conversation(conversation_id, settings, lang, usage)
        conv = db.session.get(Conversation, conversation_id)
        summary = (conv.summary or "").strip()
        upto = conv.summary_upto_id or 0
        history = build_history_from_dialogue(
            [message for message in dialogue if message.id > upto]
        )
    if compacted:
        notify_compaction(conversation_id, lang, compacted)
    return history, summary


def live_init(conversation_id):
    with LIVE_LOCK:
        LIVE_STREAMS[conversation_id] = {"text": "", "tools": [], "pending": None}


def live_clear(conversation_id):
    with LIVE_LOCK:
        LIVE_STREAMS.pop(conversation_id, None)


def live_snapshot(conversation_id):
    with LIVE_LOCK:
        item = LIVE_STREAMS.get(conversation_id)
        if item is None:
            return None
        pending = item.get("pending")
        return {
            "text": item["text"],
            "tools": [dict(tool) for tool in item["tools"]],
            "pending": dict(pending) if pending else None,
        }


def live_update(conversation_id, kind, data):
    with LIVE_LOCK:
        item = LIVE_STREAMS.get(conversation_id)
        if item is None:
            return
        if kind == "text":
            item["text"] += data
        elif kind == "tool_start":
            item["tools"].append(
                {**data, "ok": None, "content": "", "diff": "", "media": []}
            )
        elif kind == "tool_end":
            for tool in item["tools"]:
                if tool.get("id") == data.get("id"):
                    tool.update(
                        {
                            "ok": data.get("ok"),
                            "content": data.get("content") or "",
                            "diff": data.get("diff") or "",
                            "media": data.get("media") or [],
                        }
                    )
                    break
        elif kind == "pending":
            item["pending"] = data


def emit_stream(room, conversation_id, event):
    kind = event.get("type")
    if kind == "text":
        live_update(conversation_id, "text", event["delta"])
        socketio.emit(
            "stream_chunk",
            {"conversation_id": conversation_id, "delta": event["delta"]},
            to=room,
        )
    elif kind == "tool_start":
        payload = {
            "conversation_id": conversation_id,
            "id": event["id"],
            "name": event["name"],
            "arguments": event["arguments"],
        }
        live_update(conversation_id, "tool_start", payload)
        socketio.emit("tool_start", payload, to=room)
    elif kind == "tool_end":
        payload = {
            "conversation_id": conversation_id,
            "id": event["id"],
            "name": event["name"],
            "ok": event["ok"],
            "content": event["content"],
            "diff": event.get("diff") or "",
            "media": event.get("media") or [],
        }
        live_update(conversation_id, "tool_end", payload)
        socketio.emit("tool_end", payload, to=room)


def store_reply(
    conversation_id, role, content, prompt_tokens=0, completion_tokens=0, attachments=None, duration_ms=0
):
    with app.app_context():
        message = Message(
            conversation_id=conversation_id,
            role=role,
            content=content,
            prompt_tokens=max(0, int(prompt_tokens or 0)),
            completion_tokens=max(0, int(completion_tokens or 0)),
            duration_ms=max(0, int(duration_ms or 0)),
            attachments=json.dumps(attachments or [], ensure_ascii=False),
        )
        db.session.add(message)
        conversation = db.session.get(Conversation, conversation_id)
        if conversation is not None:
            conversation.updated_at = utcnow()
        db.session.commit()
        return message.to_dict()


def wait_for_user(room, conversation_id, event_name, payload, timeout, cancel_event=None):
    token = uuid.uuid4().hex
    item = {"event": threading.Event(), "result": None}
    with PENDING_LOCK:
        PENDING[token] = item
    request_payload = {"conversation_id": conversation_id, "token": token, **payload}
    live_update(conversation_id, "pending", {"event": event_name, "payload": request_payload})
    socketio.emit(event_name, request_payload, to=room)
    cancelled = False
    if cancel_event is None:
        finished = item["event"].wait(timeout)
    else:
        deadline = time.time() + timeout
        while True:
            if item["event"].wait(0.2):
                break
            if cancel_event.is_set():
                cancelled = True
                break
            if time.time() >= deadline:
                break
        finished = item["event"].is_set()
    with PENDING_LOCK:
        PENDING.pop(token, None)
    live_update(conversation_id, "pending", None)
    if cancelled:
        return {"cancelled": True}
    return item["result"] if finished else None


def conv_lock(conversation_id):
    with CONV_LOCKS_LOCK:
        return CONV_LOCKS.setdefault(conversation_id, threading.Lock())


def queue_rows(conversation_id):
    return (
        QueuedPrompt.query.filter_by(conversation_id=conversation_id)
        .order_by(QueuedPrompt.id.asc())
        .all()
    )


def emit_queue(conversation_id, conversation=None, is_new=False, items=None):
    payload = {
        "conversation_id": conversation_id,
        "items": [row.to_dict() for row in queue_rows(conversation_id)] if items is None else items,
    }
    if conversation is not None:
        payload["conversation"] = conversation
        payload["is_new_conversation"] = is_new
    socketio.emit("queue_updated", payload, to=f"conv-{conversation_id}")


def launch_turn(conversation_id, lang, runner):
    def job():
        try:
            runner()
        finally:
            finish_turn(conversation_id, lang)
    socketio.start_background_task(job)


def finish_turn(conversation_id, lang):
    live_clear(conversation_id)
    with INBOX_LOCK:
        leftover = INBOX.pop(conversation_id, [])
    with app.app_context():
        room = f"conv-{conversation_id}"
        claim = False
        next_item = None
        with conv_lock(conversation_id):
            RUNNING.discard(conversation_id)
            with CANCEL_LOCK:
                CANCEL_EVENTS.pop(conversation_id, None)
            conv = db.session.get(Conversation, conversation_id)
            if conv is None:
                return
            item = (
                QueuedPrompt.query.filter_by(conversation_id=conversation_id)
                .order_by(QueuedPrompt.id.asc())
                .first()
            )
            if item is not None:
                next_item = {
                    "content": item.content,
                    "language": item.language or lang,
                }
                db.session.delete(item)
                db.session.commit()
                claim = True
            elif leftover:
                claim = True
            if claim:
                RUNNING.add(conversation_id)
            user_id = conv.user_id
        if not claim:
            emit_queue(conversation_id, items=[])
            return
        if next_item is not None:
            conv = db.session.get(Conversation, conversation_id)
            message = Message(
                conversation_id=conversation_id, role="user", content=next_item["content"]
            )
            db.session.add(message)
            conv.updated_at = utcnow()
            if conv.title in DEFAULT_TITLES:
                conv.title = generate_title(next_item["content"], t("new_conversation"))
            db.session.commit()
            history = build_history(conv.messages)
            turn_lang = next_item["language"]
            emit_queue(conversation_id)
            socketio.emit(
                "message_created",
                {
                    "conversation": conv.to_dict(with_count=True),
                    "message": message.to_dict(),
                    "is_new_conversation": False,
                },
                to=room,
            )
            launch_turn(
                conversation_id,
                turn_lang,
                lambda: stream_reply(conversation_id, history, turn_lang, user_id),
            )
            return
        conv = db.session.get(Conversation, conversation_id)
        history = build_history(conv.messages)
        emit_queue(conversation_id)
        launch_turn(
            conversation_id,
            lang,
            lambda: stream_reply(conversation_id, history, lang, user_id),
        )


def history_user_text(history):
    for item in reversed(history):
        if item.get("role") != "user":
            continue
        content = item.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = [
                str(part.get("text") or "")
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            ]
            return " ".join(parts)
    return ""


def learn_from_turn(conversation_id, settings, lang, user_text, reply_text, tools):
    try:
        result = learning.review_turn(settings, user_text, reply_text, tools)
    except Exception:
        return
    if not any((result.get("user"), result.get("memory"), result.get("lessons"))):
        return
    with app.app_context():
        parts = []
        if result.get("user"):
            parts.append(translate(lang, "learned_user"))
        if result.get("memory"):
            parts.append(translate(lang, "learned_memory"))
        for name in result.get("lessons") or []:
            parts.append(translate(lang, "learned_lesson", name=name))
        if not parts:
            return
        separator = "، " if lang == "fa" else ", "
        note = translate(lang, "learned_note", parts=separator.join(parts))
        message = store_reply(conversation_id, "command", note)
        conv = db.session.get(Conversation, conversation_id)
        if conv is None:
            return
        socketio.emit(
            "message_created",
            {
                "conversation": conv.to_dict(with_count=True),
                "message": message,
                "is_new_conversation": False,
            },
            to=f"conv-{conversation_id}",
        )


def stream_reply(conversation_id, history, lang, user_id):
    room = f"conv-{conversation_id}"
    started_at = time.monotonic()
    fallback_history = history
    with CANCEL_LOCK:
        cancel_event = CANCEL_EVENTS.setdefault(conversation_id, threading.Event())
    live_init(conversation_id)
    socketio.emit("stream_start", {"conversation_id": conversation_id}, to=room)
    pieces = []
    tools_used = []
    failed = False
    usage = {"prompt_tokens": 0, "completion_tokens": 0}

    def emit_event(event):
        if event.get("type") == "text":
            pieces.append(event["delta"])
        elif event.get("type") == "tool_start":
            tools_used.append(str(event.get("name") or ""))
        emit_stream(room, conversation_id, event)

    with app.app_context():
        settings = load_settings(user_id)
        conv = db.session.get(Conversation, conversation_id)
        if conv is not None:
            settings = {**settings, "workspace": conversation_workspace(conv)}

    def load_todos():
        with app.app_context():
            conv = db.session.get(Conversation, conversation_id)
            if conv is None:
                return []
            try:
                items = json.loads(conv.todos or "[]")
            except ValueError:
                return []
            return items if isinstance(items, list) else []

    def save_todos(items):
        with app.app_context():
            conv = db.session.get(Conversation, conversation_id)
            if conv is not None:
                conv.todos = json.dumps(items, ensure_ascii=False)
                db.session.commit()

    def approve(payload):
        result = wait_for_user(
            room,
            conversation_id,
            "approval_request",
            payload,
            config.APPROVAL_TIMEOUT,
            cancel_event,
        )
        if cancel_event.is_set():
            raise CancelledError
        return bool(result and result.get("approved"))

    def ask(question, options):
        result = wait_for_user(
            room,
            conversation_id,
            "clarify_request",
            {"question": question, "options": options or []},
            config.CLARIFY_TIMEOUT,
            cancel_event,
        )
        if cancel_event.is_set():
            raise CancelledError
        if result and result.get("answer"):
            return str(result["answer"])[:2000]
        return "[no answer from user]"

    def drain_inbox():
        with INBOX_LOCK:
            entry = INBOX.get(conversation_id)
            if not entry:
                return []
            items = list(entry)
            entry.clear()
            return items

    generated_media = []

    def save_media(path, kind):
        item = save_generated_media(conversation_id, path, kind)
        if item is None:
            return None
        generated_media.append(item)
        return {**item, "url": "/api/" + item["file"]}

    hooks = {
        "approve": approve,
        "ask": ask,
        "load_todos": load_todos,
        "save_todos": save_todos,
        "drain_inbox": drain_inbox,
        "save_media": save_media,
        "is_cancelled": cancel_event.is_set,
        "schedule": schedule_tool,
    }
    try:
        if not settings["base_url"] or not settings["model"]:
            failed = True
            emit_event({"type": "text", "delta": translate(lang, "model_not_configured")})
        else:
            try:
                history, summary = prepare_history(conversation_id, settings, lang, usage)
            except Exception:
                history, summary = fallback_history, ""
            settings = {**settings, "summary": summary}
            try:
                run_agent(settings, history, lang, emit_event, usage, hooks)
            except CancelledError:
                separator = "\n\n" if pieces else ""
                emit_event({"type": "text", "delta": separator + translate(lang, "stopped")})
    except ModelError as exc:
        failed = True
        separator = "\n\n" if pieces else ""
        emit_event(
            {
                "type": "text",
                "delta": separator + translate(lang, "model_error_detail", error=str(exc)),
            }
        )
    except Exception:
        failed = True
        separator = "\n\n" if pieces else ""
        emit_event({"type": "text", "delta": separator + translate(lang, "model_error")})

    with CANCEL_LOCK:
        CANCEL_EVENTS.pop(conversation_id, None)
    full = "".join(pieces)
    if not full.strip():
        full = translate(lang, "model_error")
        failed = True
        emit_event({"type": "text", "delta": full})

    duration_ms = int((time.monotonic() - started_at) * 1000)
    payload = store_reply(
        conversation_id,
        "assistant",
        full,
        usage["prompt_tokens"],
        usage["completion_tokens"],
        attachments=generated_media,
        duration_ms=duration_ms,
    )
    socketio.emit(
        "stream_end",
        {"conversation_id": conversation_id, "message": payload},
        to=room,
    )
    if config.LEARN_ENABLED and not failed and not cancel_event.is_set():
        user_turns = sum(1 for item in history if item.get("role") == "user")
        if tools_used or user_turns % config.LEARN_EVERY == 0:
            user_text = history_user_text(history)
            if user_text.strip():
                threading.Thread(
                    target=learn_from_turn,
                    args=(conversation_id, dict(settings), lang, user_text, full, tools_used),
                    daemon=True,
                ).start()


def build_command_context(user, conversation_id, keep_message_id, lang, settings):
    lang_box = {"value": lang}
    conv_row = db.session.get(Conversation, conversation_id)
    if conv_row is not None:
        settings = {**settings, "workspace": conversation_workspace(conv_row)}
    settings_box = {"value": settings}

    def tr(key, **params):
        return translate(lang_box["value"], key, **params)

    def set_lang(code):
        lang_box["value"] = code
        row = db.session.get(UserSettings, user.id)
        if row is None:
            row = UserSettings(user_id=user.id)
            db.session.add(row)
        row.language = code
        row.updated_at = utcnow()
        db.session.commit()

    def save(updates):
        settings_box["value"] = save_settings(user.id, updates)
        return settings_box["value"]

    def set_workspace(path):
        workspace = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(workspace):
            raise ToolError(tr("workspace_invalid"))
        conv = db.session.get(Conversation, conversation_id)
        if conv is not None:
            conv.workspace = workspace
            conv.updated_at = utcnow()
            db.session.commit()
            settings_box["value"] = {**settings_box["value"], "workspace": workspace}
            return settings_box["value"]
        return save({"workspace": workspace})

    def message_count():
        return Message.query.filter(
            Message.conversation_id == conversation_id,
            Message.role != "command",
            Message.id != keep_message_id,
        ).count()

    def clear_messages():
        deleted = Message.query.filter(
            Message.conversation_id == conversation_id,
            Message.id != keep_message_id,
        ).delete(synchronize_session=False)
        db.session.commit()
        return deleted

    def compact():
        return compact_conversation(
            conversation_id, settings_box["value"], lang_box["value"]
        )

    def conversation_tokens():
        rows = Message.query.filter_by(conversation_id=conversation_id).all()
        return sum((row.prompt_tokens or 0) + (row.completion_tokens or 0) for row in rows)

    def is_compacted():
        conv = db.session.get(Conversation, conversation_id)
        return bool(conv is not None and (conv.summary or "").strip())

    def memory_info():
        return {
            "user": memory.read_memory("user").strip(),
            "memory": memory.read_memory("memory").strip(),
            "lessons": experience.lesson_titles(),
        }

    def export():
        conv = db.session.get(Conversation, conversation_id)
        if conv is None:
            return ""
        lines = [f"# {conv.title}", ""]
        has_content = False
        for message in conv.messages:
            if message.role == "command":
                continue
            who = "You" if message.role == "user" else settings_box["value"]["model"] or "Toz"
            lines.append(f"## {who}")
            lines.append(message.content)
            lines.append("")
            has_content = True
        if not has_content:
            return ""
        filename = f"toz-{conv.id}-{utcnow():%Y%m%d-%H%M%S}.md"
        target = Path(settings_box["value"]["workspace"]) / filename
        target.write_text("\n".join(lines), encoding="utf-8")
        return str(target)

    return {
        "t": tr,
        "settings": settings_box["value"],
        "save": save,
        "set_workspace": set_workspace,
        "message_count": message_count,
        "clear_messages": clear_messages,
        "compact": compact,
        "conversation_tokens": conversation_tokens,
        "is_compacted": is_compacted,
        "memory_info": memory_info,
        "clear_memory": memory.clear_memory,
        "stats": lambda: user_stats(user.id),
        "set_lang": set_lang,
        "current_lang": lambda: lang_box["value"],
        "export": export,
    }


def stream_command(conversation_id, name, arg, lang, user_id, keep_message_id):
    room = f"conv-{conversation_id}"
    live_init(conversation_id)
    socketio.emit("stream_start", {"conversation_id": conversation_id}, to=room)
    with app.app_context():
        user = db.session.get(User, user_id)
        settings = load_settings(user_id)
        context = build_command_context(user, conversation_id, keep_message_id, lang, settings)
        try:
            text = run_command(name, arg, context)
        except (ModelError, ToolError) as exc:
            text = translate(context["current_lang"](), "command_failed", error=str(exc))
        except Exception as exc:
            text = translate(context["current_lang"](), "command_failed", error=str(exc))
        if text is None:
            text = translate(lang, "command_failed", error=name)
    socketio.emit(
        "stream_chunk",
        {"conversation_id": conversation_id, "delta": text},
        to=room,
    )
    payload = store_reply(conversation_id, "command", text)
    socketio.emit(
        "stream_end",
        {"conversation_id": conversation_id, "message": payload},
        to=room,
    )


@socketio.on("connect")
def handle_connect():
    with app.app_context():
        emit("server_ready", {"model": model_status(LOCAL_USER_ID)})
        emit("running_conversations", {"running": sorted(RUNNING)})


@socketio.on("join")
def handle_join(data):
    uid = LOCAL_USER_ID
    try:
        conversation_id = int((data or {}).get("conversation_id"))
    except (TypeError, ValueError):
        return
    with app.app_context():
        owned = Conversation.query.filter_by(id=conversation_id, user_id=uid).first()
    if owned is not None:
        join_room(f"conv-{conversation_id}")
        snapshot = live_snapshot(conversation_id)
        if snapshot is not None:
            socketio.emit(
                "stream_snapshot",
                {"conversation_id": conversation_id, "active": True, **snapshot},
                to=request.sid,
            )
        else:
            socketio.emit(
                "stream_snapshot",
                {"conversation_id": conversation_id, "active": False, "text": "", "tools": [], "pending": None},
                to=request.sid,
            )


@socketio.on("leave")
def handle_leave(data):
    conversation_id = (data or {}).get("conversation_id")
    if conversation_id:
        leave_room(f"conv-{conversation_id}")


@socketio.on("tool_approval")
def handle_tool_approval(data):
    data = data if isinstance(data, dict) else {}
    with PENDING_LOCK:
        item = PENDING.get(str(data.get("token") or ""))
    if item is not None:
        item["result"] = {"approved": bool(data.get("approved"))}
        item["event"].set()


@socketio.on("clarify_answer")
def handle_clarify_answer(data):
    data = data if isinstance(data, dict) else {}
    with PENDING_LOCK:
        item = PENDING.get(str(data.get("token") or ""))
    if item is not None:
        item["result"] = {"answer": str(data.get("answer") or "")}
        item["event"].set()


@socketio.on("stop_agent")
def handle_stop_agent(data):
    data = data if isinstance(data, dict) else {}
    try:
        conversation_id = int(data.get("conversation_id"))
    except (TypeError, ValueError):
        return
    with app.app_context():
        if owned_conversation(conversation_id) is None:
            return
    with CANCEL_LOCK:
        event = CANCEL_EVENTS.get(conversation_id)
    if event is not None:
        event.set()


@socketio.on("send_message")
def handle_send_message(data):
    data = data if isinstance(data, dict) else {}
    raw_content = data.get("content")
    content = raw_content.strip() if isinstance(raw_content, str) else ""
    raw_attachments = data.get("attachments") if isinstance(data.get("attachments"), list) else []
    uid = LOCAL_USER_ID
    if not content and not raw_attachments:
        emit("error_message", {"message": t("empty_message")})
        return

    lang = get_lang()
    queue_text = None
    if content.startswith("/q ") or content.startswith("/q\n"):
        queue_text = content[2:].strip()
        if not queue_text:
            emit("error_message", {"message": t("queue_empty")})
            return
    command = None if queue_text is not None else parse_command(content)
    urgent = bool(data.get("urgent"))
    try:
        conversation_id = int(data.get("conversation_id"))
    except (TypeError, ValueError):
        conversation_id = None

    with app.app_context():
        conv = (
            Conversation.query.filter_by(id=conversation_id, user_id=uid).first()
            if conversation_id
            else None
        )
        is_new = conv is None
        title_source = queue_text if queue_text is not None else content or t("image_title")
        if is_new:
            raw_workspace = data.get("workspace")
            raw_workspace = raw_workspace.strip() if isinstance(raw_workspace, str) else ""
            workspace = ""
            if raw_workspace:
                candidate = os.path.abspath(os.path.expanduser(raw_workspace))
                if os.path.isdir(candidate):
                    workspace = candidate
            if not workspace:
                workspace = load_settings(uid)["workspace"]
            conv = Conversation(
                user_id=uid,
                title=generate_title(title_source, t("new_conversation")),
                workspace=workspace,
            )
            db.session.add(conv)
            db.session.flush()
        elif conv.title in DEFAULT_TITLES:
            conv.title = generate_title(title_source, t("new_conversation"))
        conv.updated_at = utcnow()
        conv_id = conv.id
        room = f"conv-{conv_id}"
        outcome = "sent"
        start = None
        user_payload = None
        history = None
        with conv_lock(conv_id):
            busy = conv_id in RUNNING
            if queue_text is not None:
                db.session.add(
                    QueuedPrompt(conversation_id=conv_id, content=queue_text, language=lang)
                )
                db.session.commit()
                outcome = "queued"
                if not busy:
                    RUNNING.add(conv_id)
                    with CANCEL_LOCK:
                        CANCEL_EVENTS.setdefault(conv_id, threading.Event())
                    start = "queue"
            elif busy and urgent:
                saved = save_chat_attachments(conv_id, raw_attachments)
                user_message = Message(
                    conversation_id=conv_id,
                    role="user",
                    content=content,
                    attachments=json.dumps(saved, ensure_ascii=False),
                )
                db.session.add(user_message)
                db.session.commit()
                user_payload = user_message.to_dict()
                with INBOX_LOCK:
                    INBOX.setdefault(conv_id, []).append(content or t("image_title"))
                outcome = "urgent"
            elif busy:
                db.session.add(
                    QueuedPrompt(conversation_id=conv_id, content=content, language=lang)
                )
                db.session.commit()
                outcome = "queued"
            else:
                saved = save_chat_attachments(conv_id, raw_attachments)
                user_message = Message(
                    conversation_id=conv_id,
                    role="user",
                    content=content,
                    attachments=json.dumps(saved, ensure_ascii=False),
                )
                db.session.add(user_message)
                db.session.commit()
                user_payload = user_message.to_dict()
                history = build_history(conv.messages)
                RUNNING.add(conv_id)
                with CANCEL_LOCK:
                    CANCEL_EVENTS.setdefault(conv_id, threading.Event())
                start = "command" if command is not None else "reply"
        conversation_payload = conv.to_dict(with_count=True)
        queue_items = [row.to_dict() for row in queue_rows(conv_id)] if outcome == "queued" else None

    join_room(room)
    if outcome == "queued":
        socketio.emit(
            "queue_updated",
            {
                "conversation_id": conv_id,
                "items": queue_items,
                "conversation": conversation_payload,
                "is_new_conversation": is_new,
            },
            to=room,
        )
    else:
        socketio.emit(
            "message_created",
            {
                "conversation": conversation_payload,
                "message": user_payload,
                "is_new_conversation": is_new,
            },
            to=room,
        )
    if start == "queue":
        finish_turn(conv_id, lang)
    elif start == "command":
        launch_turn(
            conv_id,
            lang,
            lambda: stream_command(conv_id, command[0], command[1], lang, uid, user_payload["id"]),
        )
    elif start == "reply":
        launch_turn(
            conv_id,
            lang,
            lambda: stream_reply(conv_id, history, lang, uid),
        )


SCHEDULE_TRIGGERS = ("cron", "file", "email", "webhook")
JOB_CANCEL_EVENTS = {}
JOB_CANCEL_LOCK = threading.Lock()
AUTOMATION_STOP = threading.Event()
AUTOMATION_LOCK = threading.Lock()
AUTOMATION_STARTED = False


def parse_json_field(text):
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def parse_bool(value, default=False):
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default


def recent_jobs(limit=30):
    return (
        Job.query.filter_by(user_id=LOCAL_USER_ID)
        .order_by(Job.id.desc())
        .limit(limit)
        .all()
    )


def emit_jobs_updated():
    try:
        socketio.emit("jobs_updated", {"jobs": [job_to_dict(row) for row in recent_jobs(30)]})
    except Exception:
        pass


def resolve_workspace(row):
    raw = (row.workspace or "").strip()
    if raw:
        expanded = os.path.abspath(os.path.expanduser(raw))
        if os.path.isdir(expanded):
            return expanded
    settings = load_settings(row.user_id)
    if os.path.isdir(settings["workspace"]):
        return settings["workspace"]
    return DATA_DIR


def build_trigger_config(trigger, payload, current=None):
    current = current if isinstance(current, dict) else {}
    if trigger == "cron":
        cron = str(payload.get("cron", current.get("cron", "")) or "").strip()
        try:
            automation.parse_cron(cron)
        except ValueError as exc:
            raise ValueError(str(exc))
        return {"cron": " ".join(cron.split())}
    if trigger == "file":
        path = str(payload.get("path", current.get("path", "")) or "").strip()[:1000]
        return {"path": path, "debounce": 5}
    if trigger == "email":
        return {"filter": str(payload.get("filter", current.get("filter", "")) or "").strip()[:200]}
    if trigger == "webhook":
        return {}
    raise ValueError(t("schedule_bad_trigger"))


def watch_folder_for(workspace, config_data, user_id=None):
    base = (workspace or "").strip()
    if not base:
        base = load_settings(user_id or LOCAL_USER_ID)["workspace"]
    raw = str(config_data.get("path") or "").strip()
    if raw:
        expanded = os.path.expanduser(raw)
        target = expanded if os.path.isabs(expanded) else os.path.join(base, expanded)
    else:
        target = base
    target = os.path.abspath(target)
    if not os.path.isdir(target):
        raise ValueError(t("schedule_path_missing"))
    return target


def watch_folder(row):
    return watch_folder_for(row.workspace, parse_json_field(row.config), row.user_id)


def init_file_schedule(row):
    try:
        snapshot = automation.file_snapshot(watch_folder(row))
    except ValueError as exc:
        row.last_status = "error"
        row.last_error = str(exc)[:500]
        row.updated_at = utcnow()
        db.session.commit()
        return
    state = parse_json_field(row.state)
    state.update({"files": snapshot, "pending": [], "last_change": None})
    row.state = json.dumps(state, ensure_ascii=False)
    row.last_error = ""
    row.updated_at = utcnow()
    db.session.commit()


def default_schedule_name(prompt):
    words = str(prompt or "").split()
    name = " ".join(words[:6]).strip()[:120]
    return name or t("schedule_default_name")


def create_schedule(payload):
    trigger = str(payload.get("trigger") or "cron").strip().lower()
    if trigger not in SCHEDULE_TRIGGERS:
        raise ValueError(t("schedule_bad_trigger"))
    name = str(payload.get("name") or "").strip()[:120]
    prompt = str(payload.get("prompt") or "").strip()
    if not prompt:
        raise ValueError(t("schedule_need_prompt"))
    if not name:
        name = default_schedule_name(prompt)
    workspace = str(payload.get("workspace") or "").strip()[:1000]
    if workspace:
        workspace = os.path.abspath(os.path.expanduser(workspace))
        if not os.path.isdir(workspace):
            raise ValueError(t("workspace_invalid"))
    config_data = build_trigger_config(trigger, payload)
    if trigger == "file":
        watch_folder_for(workspace, config_data, LOCAL_USER_ID)
    if trigger == "email":
        try:
            automation.email_config(load_settings(LOCAL_USER_ID))
        except ValueError as exc:
            raise ValueError(t("email_needed", error=str(exc)))
    row = Schedule(
        user_id=LOCAL_USER_ID,
        name=name,
        trigger=trigger,
        enabled=parse_bool(payload.get("enabled", True), True),
        workspace=workspace,
        prompt=prompt,
        config=json.dumps(config_data, ensure_ascii=False),
        state="{}",
    )
    db.session.add(row)
    db.session.flush()
    state = {}
    if trigger == "webhook":
        state["token"] = secrets.token_urlsafe(16)
    row.state = json.dumps(state, ensure_ascii=False)
    if trigger == "cron" and row.enabled:
        row.next_run_at = automation.next_cron_time(config_data["cron"])
    db.session.commit()
    if trigger == "file":
        init_file_schedule(row)
    return row


def update_schedule(row, payload):
    trigger = str(payload.get("trigger") or row.trigger).strip().lower()
    if trigger not in SCHEDULE_TRIGGERS:
        raise ValueError(t("schedule_bad_trigger"))
    trigger_changed = trigger != row.trigger
    old_config = parse_json_field(row.config)
    old_workspace = row.workspace
    name = str(payload.get("name", row.name) or "").strip()[:120] or row.name
    prompt = str(payload.get("prompt", row.prompt) or "").strip()
    if not prompt:
        raise ValueError(t("schedule_need_prompt"))
    workspace = str(payload.get("workspace", row.workspace) or "").strip()[:1000]
    if workspace:
        workspace = os.path.abspath(os.path.expanduser(workspace))
        if not os.path.isdir(workspace):
            raise ValueError(t("workspace_invalid"))
    config_data = build_trigger_config(trigger, payload, old_config)
    if trigger == "file":
        watch_folder_for(workspace, config_data, row.user_id)
    if trigger == "email":
        try:
            automation.email_config(load_settings(row.user_id))
        except ValueError as exc:
            raise ValueError(t("email_needed", error=str(exc)))
    enabled = parse_bool(payload.get("enabled", row.enabled), row.enabled)
    row.name = name
    row.trigger = trigger
    row.enabled = enabled
    row.workspace = workspace
    row.prompt = prompt
    row.config = json.dumps(config_data, ensure_ascii=False)
    state = parse_json_field(row.state)
    if trigger_changed:
        state = {}
        if trigger == "webhook":
            state["token"] = secrets.token_urlsafe(16)
    if trigger == "cron":
        row.next_run_at = automation.next_cron_time(config_data["cron"]) if enabled else None
    else:
        row.next_run_at = None
    row.state = json.dumps(state, ensure_ascii=False)
    row.last_error = ""
    row.updated_at = utcnow()
    db.session.commit()
    if trigger == "file" and (trigger_changed or old_config.get("path") != config_data.get("path") or old_workspace != workspace):
        init_file_schedule(row)
    return row


def enqueue_job(schedule, prompt_text=None, source=None):
    row_settings = db.session.get(UserSettings, schedule.user_id)
    language = "en"
    if row_settings is not None and row_settings.language in ("fa", "en"):
        language = row_settings.language
    job = Job(
        user_id=schedule.user_id,
        schedule_id=schedule.id,
        name=schedule.name,
        source=source or schedule.trigger,
        prompt=prompt_text if prompt_text is not None else schedule.prompt,
        workspace=resolve_workspace(schedule),
        language=language,
        status="queued",
    )
    db.session.add(job)
    schedule.last_run_at = utcnow()
    schedule.last_status = "queued"
    schedule.last_error = ""
    schedule.updated_at = utcnow()
    db.session.commit()
    emit_jobs_updated()
    return job


def schedule_active_job(schedule_id):
    return Job.query.filter(
        Job.schedule_id == schedule_id, Job.status.in_(("queued", "running"))
    ).first()


def poll_cron(row, now):
    config_data = parse_json_field(row.config)
    expr = config_data.get("cron") or ""
    try:
        if row.next_run_at is None:
            row.next_run_at = automation.next_cron_time(expr)
            db.session.commit()
            return
        due = row.next_run_at
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        if due > now:
            return
        row.next_run_at = automation.next_cron_time(expr, after=now)
        if schedule_active_job(row.id) is None:
            enqueue_job(row, source="cron")
        else:
            row.last_status = "skipped"
            row.updated_at = utcnow()
            db.session.commit()
    except Exception as exc:
        row.last_status = "failed"
        row.last_error = str(exc)[:500]
        row.next_run_at = None
        db.session.commit()


def poll_file(row, now):
    config_data = parse_json_field(row.config)
    state = parse_json_field(row.state)
    try:
        folder = watch_folder_for(row.workspace, config_data, row.user_id)
        current = automation.file_snapshot(folder)
    except ValueError as exc:
        row.last_status = "error"
        row.last_error = str(exc)[:500]
        db.session.commit()
        return
    old = state.get("files")
    if not isinstance(old, dict):
        state.update({"files": current, "pending": [], "last_change": None})
        row.state = json.dumps(state, ensure_ascii=False)
        db.session.commit()
        return
    changes = automation.diff_snapshots(old, current)
    pending = state.get("pending") if isinstance(state.get("pending"), list) else []
    if changes:
        for item in changes:
            if item not in pending:
                pending.append(item)
        pending = pending[-100:]
        state["files"] = current
        state["pending"] = pending
        state["last_change"] = now.isoformat()
        row.state = json.dumps(state, ensure_ascii=False)
        db.session.commit()
    last_change = state.get("last_change")
    if pending and last_change:
        try:
            changed_at = datetime.fromisoformat(last_change)
            if changed_at.tzinfo is None:
                changed_at = changed_at.replace(tzinfo=timezone.utc)
        except ValueError:
            changed_at = now
        debounce = int(config_data.get("debounce") or 5)
        if (now - changed_at).total_seconds() >= debounce:
            changes_text = "\n".join(pending)
            prompt_text = automation.render_template(row.prompt, {"changes": changes_text})
            if "{changes}" not in row.prompt:
                prompt_text = row.prompt + "\n\nChanged files:\n" + changes_text
            state["pending"] = []
            state["last_change"] = None
            row.state = json.dumps(state, ensure_ascii=False)
            if schedule_active_job(row.id) is None:
                enqueue_job(row, prompt_text=prompt_text, source="file")
            else:
                row.last_status = "skipped"
                row.updated_at = utcnow()
                db.session.commit()


def poll_email(row, now):
    config_data = parse_json_field(row.config)
    state = parse_json_field(row.state)
    next_poll = state.get("next_poll")
    if next_poll:
        try:
            when = datetime.fromisoformat(next_poll)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            if when > now:
                return
        except ValueError:
            pass
    settings = load_settings(row.user_id)
    try:
        if state.get("last_uid") is None:
            baseline = automation.max_email_uid(settings)
            state["last_uid"] = baseline
            state["next_poll"] = (now + timedelta(seconds=config.EMAIL_POLL_SECONDS)).isoformat()
            row.state = json.dumps(state, ensure_ascii=False)
            db.session.commit()
            return
        emails, newest = automation.fetch_new_emails(
            settings, int(state.get("last_uid") or 0), limit=3
        )
        state["last_uid"] = newest
        state["next_poll"] = (now + timedelta(seconds=config.EMAIL_POLL_SECONDS)).isoformat()
        row.state = json.dumps(state, ensure_ascii=False)
        db.session.commit()
        needle = str(config_data.get("filter") or "").strip().lower()
        for mail in emails:
            haystack = (mail["subject"] + " " + mail["from"] + " " + mail["body"]).lower()
            if needle and needle not in haystack:
                continue
            values = {
                "subject": mail["subject"],
                "from": mail["from"],
                "date": mail["date"],
                "body": mail["body"],
            }
            prompt_text = automation.render_template(row.prompt, values)
            if "{body}" not in row.prompt and "{subject}" not in row.prompt:
                prompt_text += "\n\nFrom: {from}\nSubject: {subject}\n\n{body}".format(**values)
            if schedule_active_job(row.id) is None:
                enqueue_job(row, prompt_text=prompt_text, source="email")
            else:
                row.last_status = "skipped"
                db.session.commit()
    except Exception as exc:
        state["next_poll"] = (now + timedelta(seconds=120)).isoformat()
        row.state = json.dumps(state, ensure_ascii=False)
        row.last_status = "error"
        row.last_error = str(exc)[:500]
        row.updated_at = utcnow()
        db.session.commit()


def automation_poll_once():
    now = utcnow()
    with app.app_context():
        rows = Schedule.query.filter_by(user_id=LOCAL_USER_ID, enabled=True).all()
        for row in rows:
            if row.trigger == "cron":
                poll_cron(row, now)
            elif row.trigger == "file":
                poll_file(row, now)
            elif row.trigger == "email":
                poll_email(row, now)


def run_job(job_id):
    with app.app_context():
        job = db.session.get(Job, job_id)
        if job is None or job.status != "queued":
            return
        job.status = "running"
        job.started_at = utcnow()
        schedule = db.session.get(Schedule, job.schedule_id) if job.schedule_id else None
        if schedule is not None:
            schedule.last_run_at = job.started_at
            schedule.last_status = "running"
            schedule.last_error = ""
            schedule.updated_at = utcnow()
        db.session.commit()
        user_id = job.user_id
        language = job.language if job.language in ("fa", "en") else "en"
        workspace = job.workspace
        prompt_text = job.prompt
        name = job.name
        emit_jobs_updated()
    with JOB_CANCEL_LOCK:
        cancel_event = JOB_CANCEL_EVENTS.setdefault(job_id, threading.Event())
    started_at = time.monotonic()
    pieces = []
    media = []
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    status = "done"
    error_text = ""
    conversation_id = None
    full = ""
    try:
        with app.app_context():
            settings = load_settings(user_id)
            if not workspace or not os.path.isdir(workspace):
                workspace = settings["workspace"]
            if not os.path.isdir(workspace):
                workspace = DATA_DIR
            settings = {**settings, "workspace": workspace}
            conv = Conversation(
                user_id=user_id,
                title=generate_title(name or prompt_text, t("schedule_default_name")),
                workspace=workspace,
            )
            db.session.add(conv)
            db.session.flush()
            conversation_id = conv.id
            user_message = Message(conversation_id=conv.id, role="user", content=prompt_text)
            db.session.add(user_message)
            conv.updated_at = utcnow()
            db.session.commit()
            conv_payload = conv.to_dict(with_count=True)
            todo_box = {"items": []}
            try:
                items = json.loads(conv.todos or "[]")
                if isinstance(items, list):
                    todo_box["items"] = items
            except ValueError:
                pass
            row = db.session.get(Job, job_id)
            if row is not None:
                row.conversation_id = conv.id
                db.session.commit()
        socketio.emit("conversation_created", {"conversation": conv_payload})

        def emit_noop(event):
            if event.get("type") == "text":
                pieces.append(event["delta"])

        def approve(payload):
            return False

        def ask(question, options):
            return "[no answer from user]"

        def load_todos():
            return list(todo_box["items"])

        def save_todos(items):
            with app.app_context():
                conv_row = db.session.get(Conversation, conversation_id)
                if conv_row is not None:
                    conv_row.todos = json.dumps(items, ensure_ascii=False)
                    db.session.commit()

        def save_media(path, kind):
            item = save_generated_media(conversation_id, path, kind)
            if item is None:
                return None
            media.append(item)
            return {**item, "url": "/api/" + item["file"]}

        hooks = {
            "approve": approve,
            "ask": ask,
            "load_todos": load_todos,
            "save_todos": save_todos,
            "save_media": save_media,
            "is_cancelled": cancel_event.is_set,
            "schedule": schedule_tool,
        }
        run_agent(settings, [{"role": "user", "content": prompt_text}], language, emit_noop, usage, hooks)
        full = "".join(pieces).strip() or translate(language, "model_error")
    except CancelledError:
        status = "cancelled"
        full = "".join(pieces).strip() or translate(language, "stopped")
    except Exception as exc:
        status = "failed"
        error_text = str(exc)[:1000]
        full = "".join(pieces).strip() or translate(language, "job_failed_note", error=error_text)
    with JOB_CANCEL_LOCK:
        JOB_CANCEL_EVENTS.pop(job_id, None)
    duration_ms = int((time.monotonic() - started_at) * 1000)
    with app.app_context():
        job = db.session.get(Job, job_id)
        if job is None:
            return
        if conversation_id is not None:
            store_reply(
                conversation_id,
                "assistant",
                full,
                usage["prompt_tokens"],
                usage["completion_tokens"],
                attachments=media,
                duration_ms=duration_ms,
            )
        job.status = status
        job.error = error_text
        job.result = full[:2000]
        job.finished_at = utcnow()
        if job.schedule_id:
            schedule = db.session.get(Schedule, job.schedule_id)
            if schedule is not None:
                schedule.last_status = status
                schedule.last_error = error_text
                schedule.updated_at = utcnow()
        db.session.commit()
    emit_jobs_updated()


def automation_poller_loop():
    while not AUTOMATION_STOP.is_set():
        try:
            automation_poll_once()
        except Exception:
            pass
        AUTOMATION_STOP.wait(config.AUTOMATION_POLL_SECONDS)


def automation_runner_loop():
    while not AUTOMATION_STOP.is_set():
        job_id = None
        try:
            with app.app_context():
                row = (
                    Job.query.filter_by(user_id=LOCAL_USER_ID, status="queued")
                    .order_by(Job.id.asc())
                    .first()
                )
                if row is not None:
                    job_id = row.id
        except Exception:
            job_id = None
        if job_id is None:
            AUTOMATION_STOP.wait(1)
            continue
        try:
            run_job(job_id)
        except Exception:
            pass


def start_automation():
    global AUTOMATION_STARTED
    with AUTOMATION_LOCK:
        if AUTOMATION_STARTED:
            return
        AUTOMATION_STARTED = True
        AUTOMATION_STOP.clear()
    threading.Thread(target=automation_poller_loop, daemon=True, name="toz-poller").start()
    threading.Thread(target=automation_runner_loop, daemon=True, name="toz-runner").start()


def schedule_tool(args):
    action = str(args.get("action") or "list").strip().lower()
    with app.app_context():
        if action in ("add", "create"):
            payload = {
                "name": args.get("name") or default_schedule_name(args.get("prompt") or ""),
                "trigger": args.get("trigger") or "cron",
                "prompt": args.get("prompt") or "",
                "workspace": args.get("workspace") or "",
                "cron": args.get("cron") or "",
                "path": args.get("path") or "",
                "filter": args.get("filter") or "",
            }
            row = create_schedule(payload)
            if row.trigger == "webhook":
                token = parse_json_field(row.state).get("token", "")
                return f"schedule #{row.id} saved (webhook). POST to http://{config.HOST}:{config.PORT}/api/triggers/{token} to trigger it."
            if row.trigger == "cron":
                return f"schedule #{row.id} saved: cron '{parse_json_field(row.config).get('cron')}', next run {iso(row.next_run_at)} (local time)."
            return f"schedule #{row.id} saved ({row.trigger})."
        if action == "list":
            rows = Schedule.query.filter_by(user_id=LOCAL_USER_ID).order_by(Schedule.id.asc()).all()
            if not rows:
                return "no schedules yet"
            lines = []
            for row in rows:
                config_data = parse_json_field(row.config)
                detail = config_data.get("cron") or config_data.get("path") or config_data.get("filter") or ""
                if row.trigger == "webhook":
                    token = parse_json_field(row.state).get("token", "")
                    detail = f"http://{config.HOST}:{config.PORT}/api/triggers/{token}"
                state = "on" if row.enabled else "off"
                lines.append(
                    f"#{row.id} [{state}] {row.trigger} {row.name} {detail} | last: {row.last_status or '-'} | prompt: {row.prompt[:120]}"
                )
            return "\n".join(lines)
        if action in ("remove", "delete"):
            try:
                schedule_id = int(args.get("id"))
            except (TypeError, ValueError):
                raise ValueError("id is required")
            row = Schedule.query.filter_by(id=schedule_id, user_id=LOCAL_USER_ID).first()
            if row is None:
                raise ValueError("schedule not found")
            Job.query.filter_by(schedule_id=row.id).update({"schedule_id": None})
            db.session.delete(row)
            db.session.commit()
            emit_jobs_updated()
            return f"schedule #{schedule_id} removed."
        if action in ("toggle", "enable", "disable"):
            try:
                schedule_id = int(args.get("id"))
            except (TypeError, ValueError):
                raise ValueError("id is required")
            row = Schedule.query.filter_by(id=schedule_id, user_id=LOCAL_USER_ID).first()
            if row is None:
                raise ValueError("schedule not found")
            if "enabled" in args and args.get("enabled") is not None:
                enabled = parse_bool(args.get("enabled"), not row.enabled)
            else:
                enabled = action != "disable" if action in ("enable", "disable") else not row.enabled
            row.enabled = enabled
            if row.trigger == "cron":
                config_data = parse_json_field(row.config)
                row.next_run_at = automation.next_cron_time(config_data["cron"]) if enabled else None
            row.updated_at = utcnow()
            db.session.commit()
            return f"schedule #{schedule_id} is now {'on' if enabled else 'off'}."
        if action in ("run", "run_now"):
            try:
                schedule_id = int(args.get("id"))
            except (TypeError, ValueError):
                raise ValueError("id is required")
            row = Schedule.query.filter_by(id=schedule_id, user_id=LOCAL_USER_ID).first()
            if row is None:
                raise ValueError("schedule not found")
            job = enqueue_job(row, source="manual")
            return f"job #{job.id} queued for schedule #{schedule_id}."
        raise ValueError("action must be add, list, remove, toggle or run")


@settings_bp.get("/api/schedules")
def list_schedules():
    rows = Schedule.query.filter_by(user_id=LOCAL_USER_ID).order_by(Schedule.id.asc()).all()
    return jsonify({"schedules": [schedule_to_dict(row) for row in rows]})


@settings_bp.post("/api/schedules")
def api_create_schedule():
    payload = request.get_json(silent=True) or {}
    try:
        row = create_schedule(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"schedule": schedule_to_dict(row)}), 201


@settings_bp.put("/api/schedules/<int:schedule_id>")
def api_update_schedule(schedule_id):
    row = Schedule.query.filter_by(id=schedule_id, user_id=LOCAL_USER_ID).first()
    if row is None:
        return jsonify({"error": t("schedule_not_found")}), 404
    payload = request.get_json(silent=True) or {}
    try:
        updated = update_schedule(row, payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"schedule": schedule_to_dict(updated)})


@settings_bp.delete("/api/schedules/<int:schedule_id>")
def api_delete_schedule(schedule_id):
    row = Schedule.query.filter_by(id=schedule_id, user_id=LOCAL_USER_ID).first()
    if row is None:
        return jsonify({"error": t("schedule_not_found")}), 404
    Job.query.filter_by(schedule_id=row.id).update({"schedule_id": None})
    db.session.delete(row)
    db.session.commit()
    emit_jobs_updated()
    return jsonify({"deleted": schedule_id})


@settings_bp.post("/api/schedules/<int:schedule_id>/run")
def api_run_schedule(schedule_id):
    row = Schedule.query.filter_by(id=schedule_id, user_id=LOCAL_USER_ID).first()
    if row is None:
        return jsonify({"error": t("schedule_not_found")}), 404
    job = enqueue_job(row, source="manual")
    return jsonify({"job": job_to_dict(job)}), 202


@settings_bp.post("/api/triggers/<token>")
def webhook_trigger(token):
    rows = Schedule.query.filter_by(
        user_id=LOCAL_USER_ID, trigger="webhook", enabled=True
    ).all()
    row = next((item for item in rows if parse_json_field(item.state).get("token") == token), None)
    if row is None:
        return jsonify({"error": t("schedule_not_found")}), 404
    payload = request.get_json(silent=True)
    if isinstance(payload, dict):
        message = json.dumps(payload, ensure_ascii=False)[: config.WEBHOOK_BODY_CHARS]
    else:
        message = (request.get_data(as_text=True) or "").strip()[: config.WEBHOOK_BODY_CHARS]
    if not message:
        message = "(empty message)"
    prompt_text = automation.render_template(row.prompt, {"message": message})
    if "{message}" not in row.prompt:
        prompt_text = row.prompt + "\n\nMessage:\n" + message
    job = enqueue_job(row, prompt_text=prompt_text, source="webhook")
    return jsonify({"job": job_to_dict(job)}), 202


@settings_bp.get("/api/jobs")
def list_jobs():
    return jsonify({"jobs": [job_to_dict(row) for row in recent_jobs(50)]})


@settings_bp.post("/api/jobs/<int:job_id>/cancel")
def cancel_job(job_id):
    row = Job.query.filter_by(id=job_id, user_id=LOCAL_USER_ID).first()
    if row is None:
        return jsonify({"error": t("job_not_found")}), 404
    if row.status == "queued":
        row.status = "cancelled"
        row.finished_at = utcnow()
        if row.schedule_id:
            schedule = db.session.get(Schedule, row.schedule_id)
            if schedule is not None:
                schedule.last_status = "cancelled"
        db.session.commit()
    elif row.status == "running":
        with JOB_CANCEL_LOCK:
            JOB_CANCEL_EVENTS.setdefault(job_id, threading.Event()).set()
    emit_jobs_updated()
    return jsonify({"job": job_to_dict(row)})


@settings_bp.delete("/api/jobs/<int:job_id>")
def delete_job(job_id):
    row = Job.query.filter_by(id=job_id, user_id=LOCAL_USER_ID).first()
    if row is None:
        return jsonify({"error": t("job_not_found")}), 404
    if row.status in ("queued", "running"):
        return jsonify({"error": t("job_active")}), 400
    db.session.delete(row)
    db.session.commit()
    emit_jobs_updated()
    return jsonify({"deleted": job_id})


@settings_bp.post("/api/email/test")
def test_email():
    payload = request.get_json(silent=True) or {}
    current = load_settings(LOCAL_USER_ID)
    settings = {
        **current,
        "email_address": payload.get("email_address", current["email_address"]),
        "email_password": payload.get("email_password", current["email_password"]),
        "imap_host": payload.get("imap_host", current["imap_host"]),
        "imap_port": payload.get("imap_port", current["imap_port"]),
    }
    try:
        info = automation.email_status(settings)
    except Exception as exc:
        return jsonify({"error": t("email_test_failed", error=str(exc))}), 400
    return jsonify({"ok": True, **info})


def ensure_schema():
    inspector = sa_inspect(db.engine)
    settings_columns = {col["name"] for col in inspector.get_columns("user_settings")}
    if "effort" not in settings_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE user_settings ADD COLUMN effort VARCHAR(16) NOT NULL DEFAULT 'medium'")
            )
    with db.engine.begin() as connection:
        if "email_address" not in settings_columns:
            connection.execute(
                text("ALTER TABLE user_settings ADD COLUMN email_address VARCHAR(200) NOT NULL DEFAULT ''")
            )
        if "email_password" not in settings_columns:
            connection.execute(
                text("ALTER TABLE user_settings ADD COLUMN email_password VARCHAR(500) NOT NULL DEFAULT ''")
            )
        if "imap_host" not in settings_columns:
            connection.execute(
                text("ALTER TABLE user_settings ADD COLUMN imap_host VARCHAR(200) NOT NULL DEFAULT ''")
            )
        if "imap_port" not in settings_columns:
            connection.execute(
                text("ALTER TABLE user_settings ADD COLUMN imap_port INTEGER NOT NULL DEFAULT 993")
            )
    conversation_columns = {col["name"] for col in inspector.get_columns("conversations")}
    if "workspace" not in conversation_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE conversations ADD COLUMN workspace VARCHAR(1000) NOT NULL DEFAULT ''")
            )
    if "todos" not in conversation_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE conversations ADD COLUMN todos TEXT NOT NULL DEFAULT '[]'")
            )
    if "summary" not in conversation_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE conversations ADD COLUMN summary TEXT NOT NULL DEFAULT ''")
            )
    if "summary_upto_id" not in conversation_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE conversations ADD COLUMN summary_upto_id INTEGER NOT NULL DEFAULT 0")
            )
    message_columns = {col["name"] for col in inspector.get_columns("messages")}
    with db.engine.begin() as connection:
        if "attachments" not in message_columns:
            connection.execute(
                text("ALTER TABLE messages ADD COLUMN attachments TEXT NOT NULL DEFAULT '[]'")
            )
        if "prompt_tokens" not in message_columns:
            connection.execute(
                text("ALTER TABLE messages ADD COLUMN prompt_tokens INTEGER NOT NULL DEFAULT 0")
            )
        if "completion_tokens" not in message_columns:
            connection.execute(
                text("ALTER TABLE messages ADD COLUMN completion_tokens INTEGER NOT NULL DEFAULT 0")
            )
        if "duration_ms" not in message_columns:
            connection.execute(
                text("ALTER TABLE messages ADD COLUMN duration_ms INTEGER NOT NULL DEFAULT 0")
            )


app.register_blueprint(main_bp)
app.register_blueprint(conversations_bp)
app.register_blueprint(settings_bp)

with app.app_context():
    db.create_all()
    ensure_schema()
    ensure_local_user()
    facts.migrate_files()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    start_automation()
    socketio.run(
        app,
        host=config.HOST,
        port=config.PORT,
        debug=False,
        allow_unsafe_werkzeug=True,
    )
