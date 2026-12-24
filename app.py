#!/usr/bin/env python3
import os
from datetime import datetime, timedelta, timezone

from flask import Flask, jsonify, render_template, request
from flask_socketio import SocketIO, emit, join_room
from flask_sqlalchemy import SQLAlchemy

import config

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.makedirs(os.path.join(BASE_DIR, "instance"), exist_ok=True)

app = Flask(__name__)
app.config.from_object(config)
db = SQLAlchemy(app)
socketio = SocketIO(app, async_mode="threading")


def utcnow():
    return datetime.now(timezone.utc)


class Conversation(db.Model):
    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False, default="گفتگوی تازه")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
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


def model_status():
    return {
        "connected": bool(config.MODEL_BASE_URL),
        "name": config.MODEL_NAME or "",
    }


@app.get("/")
def index():
    return render_template("index.html", model=model_status())


@app.get("/api/conversations")
def list_conversations():
    rows = Conversation.query.order_by(Conversation.updated_at.desc()).all()
    return jsonify([c.to_dict(with_count=True) for c in rows])


@app.post("/api/conversations")
def create_conversation():
    payload = request.get_json(silent=True) or {}
    title = (payload.get("title") or "").strip()[:120] or "گفتگوی تازه"
    conv = Conversation(title=title)
    db.session.add(conv)
    db.session.commit()
    return jsonify(conv.to_dict(with_count=True)), 201


@app.get("/api/conversations/<int:conversation_id>")
def get_conversation(conversation_id):
    conv = db.session.get(Conversation, conversation_id)
    if conv is None:
        return jsonify({"error": "گفتگو پیدا نشد."}), 404
    return jsonify(
        {
            "conversation": conv.to_dict(with_count=True),
            "messages": [m.to_dict() for m in conv.messages],
        }
    )


@app.patch("/api/conversations/<int:conversation_id>")
def rename_conversation(conversation_id):
    conv = db.session.get(Conversation, conversation_id)
    if conv is None:
        return jsonify({"error": "گفتگو پیدا نشد."}), 404
    payload = request.get_json(silent=True) or {}
    title = (payload.get("title") or "").strip()[:120]
    if not title:
        return jsonify({"error": "عنوان نمی‌تواند خالی باشد."}), 400
    conv.title = title
    db.session.commit()
    return jsonify(conv.to_dict(with_count=True))


@app.delete("/api/conversations/<int:conversation_id>")
def delete_conversation(conversation_id):
    conv = db.session.get(Conversation, conversation_id)
    if conv is None:
        return jsonify({"error": "گفتگو پیدا نشد."}), 404
    db.session.delete(conv)
    db.session.commit()
    return jsonify({"deleted": conversation_id})


@app.get("/api/stats")
def stats():
    today = utcnow().date()
    days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    start = datetime.combine(days[0], datetime.min.time(), tzinfo=timezone.utc)
    messages = Message.query.filter(Message.created_at >= start).all()
    buckets = {day.isoformat(): 0 for day in days}
    for msg in messages:
        created = msg.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        key = created.date().isoformat()
        if key in buckets:
            buckets[key] += 1
    assistant_count = Message.query.filter_by(role="assistant").count()
    return jsonify(
        {
            "conversations": Conversation.query.count(),
            "messages": Message.query.count(),
            "assistant_messages": assistant_count,
            "days": [
                {"date": day.isoformat(), "count": buckets[day.isoformat()]} for day in days
            ],
        }
    )


def generate_title(text):
    clean = " ".join(text.split())
    if len(clean) <= 42:
        return clean or "گفتگوی تازه"
    return clean[:42].rstrip() + "…"


# ⬇⬇ نقطهٔ اتصال مدل — نفرِ سازندهٔ مدل این تابع را با پاسخ واقعی مدل جایگزین می‌کند
def stream_reply(conversation_id, history):
    room = f"conv-{conversation_id}"
    socketio.emit("stream_start", {"conversation_id": conversation_id}, to=room)
    text = (
        "مدل هوش مصنوعی هنوز به تُز وصل نشده است. "
        "این پاسخ آزمایشی است تا مسیر پیام‌ها و نمایش زنده درست کار کند. "
        "پس از اتصال مدل، پاسخ واقعی از همین مسیر نمایش داده می‌شود."
    )
    parts = []
    for index, word in enumerate(text.split(" ")):
        piece = word if index == 0 else " " + word
        parts.append(piece)
        socketio.emit(
            "stream_chunk",
            {"conversation_id": conversation_id, "delta": piece},
            to=room,
        )
        socketio.sleep(0.04)
    full = "".join(parts)
    # متن بالا و حلقهٔ پخش آن را جایگزین کن؛ متن نهایی مدل را در full بریز
    # و در صورت نیاز، history را به مدل بده (فهرست پیام‌های گفتگو با role و content)
    # ⬆⬆ پایان نقطهٔ اتصال مدل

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
    emit("server_ready", {"model": model_status()})


@socketio.on("join")
def handle_join(data):
    conversation_id = (data or {}).get("conversation_id")
    if conversation_id:
        join_room(f"conv-{conversation_id}")


@socketio.on("leave")
def handle_leave(data):
    from flask_socketio import leave_room

    conversation_id = (data or {}).get("conversation_id")
    if conversation_id:
        leave_room(f"conv-{conversation_id}")


@socketio.on("send_message")
def handle_send_message(data):
    data = data or {}
    content = (data.get("content") or "").strip()
    if not content:
        emit("error_message", {"message": "پیام خالی است."})
        return

    conversation_id = data.get("conversation_id")
    with app.app_context():
        conv = db.session.get(Conversation, conversation_id) if conversation_id else None
        if conv is None:
            conv = Conversation(title=generate_title(content))
            db.session.add(conv)
            db.session.flush()
        elif conv.title == "گفتگوی تازه":
            conv.title = generate_title(content)

        conv.updated_at = utcnow()
        user_message = Message(conversation_id=conv.id, role="user", content=content)
        db.session.add(user_message)
        db.session.commit()

        conversation_payload = conv.to_dict(with_count=True)
        user_payload = user_message.to_dict()
        history = [
            {"role": m.role, "content": m.content}
            for m in conv.messages
            if m.id != user_message.id
        ]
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
    socketio.start_background_task(stream_reply, conv_id, history)


with app.app_context():
    db.create_all()


if __name__ == "__main__":
    socketio.run(app, host="127.0.0.1", port=5000, debug=False, allow_unsafe_werkzeug=True)
