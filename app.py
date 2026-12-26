#!/usr/bin/env python3
import os
import re
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Flask, g, jsonify, redirect, render_template, request, session, url_for
from flask_socketio import SocketIO, emit, join_room, leave_room
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

import config
from i18n import TRANSLATIONS, get_lang, t

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.makedirs(os.path.join(BASE_DIR, "instance"), exist_ok=True)

app = Flask(__name__)
app.config.from_object(config)
db = SQLAlchemy(app)
socketio = SocketIO(app, async_mode="threading")

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,32}$")
DEFAULT_TITLES = {"گفتگوی تازه", "New conversation"}


def utcnow():
    return datetime.now(timezone.utc)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.String(60), nullable=False)
    last_name = db.Column(db.String(60), nullable=False)
    username = db.Column(db.String(32), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    conversations = db.relationship(
        "Conversation", back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"


class Conversation(db.Model):
    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(120), nullable=False, default="گفتگوی تازه")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    user = db.relationship("User", back_populates="conversations")
    messages = db.relationship(
        "Message",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Message.id",
    )

    def to_dict(self, with_count=False):
        data = {
            "id": self.id,
            "title": self.title,
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }
        if with_count:
            data["message_count"] = len(self.messages)
        return data


class Message(db.Model):
    __tablename__ = "messages"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(
        db.Integer, db.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role = db.Column(db.String(16), nullable=False)
    content = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    conversation = db.relationship("Conversation", back_populates="messages")

    def to_dict(self):
        return {
            "id": self.id,
            "conversation_id": self.conversation_id,
            "role": self.role,
            "content": self.content,
            "created_at": iso(self.created_at),
        }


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


def model_status():
    return {
        "connected": config.MODEL_DIR.is_dir(),
        "name": config.MODEL_NAME or "",
    }


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def api_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return jsonify({"error": t("err_login_required")}), 401
        return view(*args, **kwargs)

    return wrapped


@app.before_request
def load_context():
    g.lang = get_lang()
    uid = session.get("user_id")
    g.user = db.session.get(User, uid) if uid else None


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


@app.get("/lang/<code>")
def set_language(code):
    if code in TRANSLATIONS:
        session["lang"] = code
    target = safe_next_path(request.args.get("next")) or url_for("index")
    response = redirect(target)
    if code in TRANSLATIONS:
        response.set_cookie("toz_lang", code, max_age=60 * 60 * 24 * 365, samesite="Lax")
    return response


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user is not None:
        return redirect(url_for("index"))
    error = None
    values = {"first_name": "", "last_name": "", "username": ""}
    if request.method == "POST":
        first_name = (request.form.get("first_name") or "").strip()
        last_name = (request.form.get("last_name") or "").strip()
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm_password") or ""
        values = {"first_name": first_name, "last_name": last_name, "username": username}
        existing = (
            User.query.filter(db.func.lower(User.username) == username.lower()).first()
            if username
            else None
        )
        if not first_name or not last_name or not username or not password or not confirm:
            error = t("err_fill_all")
        elif not USERNAME_RE.match(username):
            error = t("err_invalid_username")
        elif len(password) < 6:
            error = t("err_password_short")
        elif password != confirm:
            error = t("err_password_mismatch")
        elif existing is not None:
            error = t("err_username_taken")
        else:
            user = User(
                first_name=first_name[:60],
                last_name=last_name[:60],
                username=username,
                password_hash=generate_password_hash(password),
            )
            db.session.add(user)
            db.session.commit()
            lang = g.lang
            session.clear()
            session["user_id"] = user.id
            session["lang"] = lang
            return redirect(url_for("index"))
    return render_template("auth.html", mode="register", error=error, values=values)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(url_for("index"))
    error = None
    username_value = ""
    if request.method == "POST":
        username_value = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = (
            User.query.filter(db.func.lower(User.username) == username_value.lower()).first()
            if username_value
            else None
        )
        if not username_value or not password:
            error = t("err_fill_all")
        elif user is None or not check_password_hash(user.password_hash, password):
            error = t("err_invalid_credentials")
        else:
            lang = g.lang
            session.clear()
            session["user_id"] = user.id
            session["lang"] = lang
            target = safe_next_path(request.args.get("next")) or url_for("index")
            return redirect(target)
    return render_template("auth.html", mode="login", error=error, values={"username": username_value})


@app.post("/logout")
def logout():
    lang = g.lang
    session.clear()
    session["lang"] = lang
    return redirect(url_for("login"))


@app.get("/")
@login_required
def index():
    return render_template(
        "index.html",
        model=model_status(),
        user=g.user,
        js_i18n=TRANSLATIONS[g.lang],
    )


@app.get("/api/conversations")
@api_login_required
def list_conversations():
    rows = (
        Conversation.query.filter_by(user_id=g.user.id)
        .order_by(Conversation.updated_at.desc())
        .all()
    )
    return jsonify([c.to_dict(with_count=True) for c in rows])


@app.post("/api/conversations")
@api_login_required
def create_conversation():
    payload = request.get_json(silent=True) or {}
    title = (payload.get("title") or "").strip()[:120] or t("new_conversation")
    conv = Conversation(user_id=g.user.id, title=title)
    db.session.add(conv)
    db.session.commit()
    return jsonify(conv.to_dict(with_count=True)), 201


def owned_conversation(conversation_id):
    return Conversation.query.filter_by(id=conversation_id, user_id=g.user.id).first()


@app.get("/api/conversations/<int:conversation_id>")
@api_login_required
def get_conversation(conversation_id):
    conv = owned_conversation(conversation_id)
    if conv is None:
        return jsonify({"error": t("conv_not_found")}), 404
    return jsonify(
        {
            "conversation": conv.to_dict(with_count=True),
            "messages": [m.to_dict() for m in conv.messages],
        }
    )


@app.patch("/api/conversations/<int:conversation_id>")
@api_login_required
def rename_conversation(conversation_id):
    conv = owned_conversation(conversation_id)
    if conv is None:
        return jsonify({"error": t("conv_not_found")}), 404
    payload = request.get_json(silent=True) or {}
    title = (payload.get("title") or "").strip()[:120]
    if not title:
        return jsonify({"error": t("title_empty")}), 400
    conv.title = title
    db.session.commit()
    return jsonify(conv.to_dict(with_count=True))


@app.delete("/api/conversations/<int:conversation_id>")
@api_login_required
def delete_conversation(conversation_id):
    conv = owned_conversation(conversation_id)
    if conv is None:
        return jsonify({"error": t("conv_not_found")}), 404
    db.session.delete(conv)
    db.session.commit()
    return jsonify({"deleted": conversation_id})


@app.get("/api/stats")
@api_login_required
def stats():
    today = utcnow().date()
    days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    start = datetime.combine(days[0], datetime.min.time(), tzinfo=timezone.utc)
    messages = (
        Message.query.join(Conversation)
        .filter(Conversation.user_id == g.user.id, Message.created_at >= start)
        .all()
    )
    buckets = {day.isoformat(): 0 for day in days}
    for msg in messages:
        created = msg.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        key = created.date().isoformat()
        if key in buckets:
            buckets[key] += 1
    assistant_count = (
        Message.query.join(Conversation)
        .filter(Conversation.user_id == g.user.id, Message.role == "assistant")
        .count()
    )
    return jsonify(
        {
            "conversations": Conversation.query.filter_by(user_id=g.user.id).count(),
            "messages": Message.query.join(Conversation)
            .filter(Conversation.user_id == g.user.id)
            .count(),
            "assistant_messages": assistant_count,
            "days": [
                {"date": day.isoformat(), "count": buckets[day.isoformat()]} for day in days
            ],
        }
    )


def generate_title(text, fallback):
    clean = " ".join(text.split())
    if len(clean) <= 42:
        return clean or fallback
    return clean[:42].rstrip() + "…"


# ⬇⬇ نقطهٔ اتصال مدل — نفرِ سازندهٔ مدل این تابع را با مدل خودش پر می‌کند
# history فهرست پیام‌های گفتگو به ترتیب قدیم به جدید است ({role, content})؛ آخرین عضو پیام تازهٔ کاربر است.
# emit_delta(piece) هر تکهٔ پاسخ را زنده به کاربر نشان می‌دهد؛ در پایان متن کامل پاسخ را برگردان.
def generate_reply(history, lang, emit_delta):
    text = TRANSLATIONS.get(lang, TRANSLATIONS["en"])["stub_reply"]
    for index, word in enumerate(text.split(" ")):
        emit_delta(word if index == 0 else " " + word)
        socketio.sleep(0.04)
    return text
# ⬆⬆ پایان نقطهٔ اتصال مدل


def stream_reply(conversation_id, history, lang="en"):
    room = f"conv-{conversation_id}"
    socketio.emit("stream_start", {"conversation_id": conversation_id}, to=room)

    def emit_delta(piece):
        socketio.emit(
            "stream_chunk",
            {"conversation_id": conversation_id, "delta": piece},
            to=room,
        )

    try:
        full = generate_reply(history, lang, emit_delta)
    except Exception:
        full = ""
    if not isinstance(full, str) or not full.strip():
        full = TRANSLATIONS.get(lang, TRANSLATIONS["en"])["model_error"]
        emit_delta(full)

    with app.app_context():
        message = Message(conversation_id=conversation_id, role="assistant", content=full)
        db.session.add(message)
        db.session.commit()
        payload = message.to_dict()

    socketio.emit(
        "stream_end",
        {"conversation_id": conversation_id, "message": payload},
        to=room,
    )


@socketio.on("connect")
def handle_connect():
    if not session.get("user_id"):
        return False
    emit("server_ready", {"model": model_status()})


@socketio.on("join")
def handle_join(data):
    uid = session.get("user_id")
    if not uid:
        return
    try:
        conversation_id = int((data or {}).get("conversation_id"))
    except (TypeError, ValueError):
        return
    with app.app_context():
        owned = Conversation.query.filter_by(id=conversation_id, user_id=uid).first()
    if owned is not None:
        join_room(f"conv-{conversation_id}")


@socketio.on("leave")
def handle_leave(data):
    conversation_id = (data or {}).get("conversation_id")
    if conversation_id:
        leave_room(f"conv-{conversation_id}")


@socketio.on("send_message")
def handle_send_message(data):
    data = data if isinstance(data, dict) else {}
    raw_content = data.get("content")
    content = raw_content.strip() if isinstance(raw_content, str) else ""
    uid = session.get("user_id")
    if not uid:
        emit("error_message", {"message": t("err_login_required")})
        return
    if not content:
        emit("error_message", {"message": t("empty_message")})
        return

    lang = get_lang()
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
        if conv is None:
            conv = Conversation(
                user_id=uid, title=generate_title(content, t("new_conversation"))
            )
            db.session.add(conv)
            db.session.flush()
        elif conv.title in DEFAULT_TITLES:
            conv.title = generate_title(content, t("new_conversation"))

        conv.updated_at = utcnow()
        user_message = Message(conversation_id=conv.id, role="user", content=content)
        db.session.add(user_message)
        db.session.commit()

        conversation_payload = conv.to_dict(with_count=True)
        user_payload = user_message.to_dict()
        history = [{"role": m.role, "content": m.content} for m in conv.messages]
        conv_id = conv.id

    join_room(f"conv-{conv_id}")
    emit(
        "message_created",
        {
            "conversation": conversation_payload,
            "message": user_payload,
            "is_new_conversation": conv_id != conversation_id,
        },
        to=f"conv-{conv_id}",
    )
    socketio.start_background_task(stream_reply, conv_id, history, lang)


with app.app_context():
    db.create_all()


if __name__ == "__main__":
    socketio.run(app, host="127.0.0.1", port=5000, debug=False, allow_unsafe_werkzeug=True)
