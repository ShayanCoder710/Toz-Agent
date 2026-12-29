import json
import os
from datetime import datetime, timezone
from pathlib import Path

import config
from extensions import db


def utcnow():
    return datetime.now(timezone.utc)


def iso(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def parse_attachments(raw):
    try:
        items = json.loads(raw or "[]")
    except ValueError:
        return []
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict) and item.get("file")]


def conversation_workspace(conv):
    path = (conv.workspace or "").strip() or config.DEFAULT_WORKSPACE
    path = os.path.abspath(os.path.expanduser(path))
    return path if os.path.isdir(path) else str(config.DATA_DIR)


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


class UserSettings(db.Model):
    __tablename__ = "user_settings"

    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    base_url = db.Column(db.String(500), nullable=False, default="")
    api_key = db.Column(db.String(500), nullable=False, default="")
    model = db.Column(db.String(200), nullable=False, default="")
    workspace = db.Column(db.String(1000), nullable=False, default="")
    effort = db.Column(db.String(16), nullable=False, default="medium")
    language = db.Column(db.String(8), nullable=False, default="en")
    email_address = db.Column(db.String(200), nullable=False, default="")
    email_password = db.Column(db.String(500), nullable=False, default="")
    imap_host = db.Column(db.String(200), nullable=False, default="")
    imap_port = db.Column(db.Integer, nullable=False, default=993)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)


class ModelProfile(db.Model):
    __tablename__ = "model_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = db.Column(db.String(120), nullable=False, default="")
    base_url = db.Column(db.String(500), nullable=False, default="")
    api_key = db.Column(db.String(500), nullable=False, default="")
    model = db.Column(db.String(200), nullable=False, default="")
    is_active = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)


def profile_to_dict(row):
    return {
        "id": row.id,
        "name": row.name,
        "base_url": row.base_url,
        "api_key": row.api_key,
        "model": row.model,
        "active": bool(row.is_active),
        "updated_at": iso(row.updated_at),
    }


class Conversation(db.Model):
    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(120), nullable=False, default="گفتگوی تازه")
    workspace = db.Column(db.String(1000), nullable=False, default="")
    todos = db.Column(db.Text, nullable=False, default="[]")
    summary = db.Column(db.Text, nullable=False, default="")
    summary_upto_id = db.Column(db.Integer, nullable=False, default=0)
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
            "workspace": conversation_workspace(self),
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
    prompt_tokens = db.Column(db.Integer, nullable=False, default=0)
    completion_tokens = db.Column(db.Integer, nullable=False, default=0)
    duration_ms = db.Column(db.Integer, nullable=False, default=0)
    attachments = db.Column(db.Text, nullable=False, default="[]")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    conversation = db.relationship("Conversation", back_populates="messages")

    def attachment_list(self):
        return parse_attachments(self.attachments)

    def to_dict(self):
        return {
            "id": self.id,
            "conversation_id": self.conversation_id,
            "role": self.role,
            "content": self.content,
            "prompt_tokens": self.prompt_tokens or 0,
            "completion_tokens": self.completion_tokens or 0,
            "duration_ms": self.duration_ms or 0,
            "attachments": [
                {**item, "url": "/api/" + item["file"]} for item in self.attachment_list()
            ],
            "created_at": iso(self.created_at),
        }


class Schedule(db.Model):
    __tablename__ = "schedules"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = db.Column(db.String(120), nullable=False, default="")
    trigger = db.Column(db.String(16), nullable=False, default="cron")
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    workspace = db.Column(db.String(1000), nullable=False, default="")
    prompt = db.Column(db.Text, nullable=False, default="")
    config = db.Column(db.Text, nullable=False, default="{}")
    state = db.Column(db.Text, nullable=False, default="{}")
    next_run_at = db.Column(db.DateTime(timezone=True), nullable=True)
    last_run_at = db.Column(db.DateTime(timezone=True), nullable=True)
    last_status = db.Column(db.String(16), nullable=False, default="")
    last_error = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)


def schedule_to_dict(row):
    try:
        config_data = json.loads(row.config or "{}")
    except ValueError:
        config_data = {}
    try:
        state_data = json.loads(row.state or "{}")
    except ValueError:
        state_data = {}
    if not isinstance(config_data, dict):
        config_data = {}
    if not isinstance(state_data, dict):
        state_data = {}
    return {
        "id": row.id,
        "name": row.name,
        "trigger": row.trigger,
        "enabled": bool(row.enabled),
        "workspace": row.workspace,
        "prompt": row.prompt,
        "config": config_data,
        "next_run_at": iso(row.next_run_at),
        "last_run_at": iso(row.last_run_at),
        "last_status": row.last_status or "",
        "last_error": row.last_error or "",
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
        "token": state_data.get("token", ""),
    }


class Job(db.Model):
    __tablename__ = "jobs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    schedule_id = db.Column(db.Integer, nullable=True, index=True)
    conversation_id = db.Column(db.Integer, nullable=True)
    name = db.Column(db.String(160), nullable=False, default="")
    source = db.Column(db.String(16), nullable=False, default="manual")
    prompt = db.Column(db.Text, nullable=False, default="")
    workspace = db.Column(db.String(1000), nullable=False, default="")
    language = db.Column(db.String(8), nullable=False, default="en")
    status = db.Column(db.String(16), nullable=False, default="queued")
    error = db.Column(db.Text, nullable=False, default="")
    result = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    started_at = db.Column(db.DateTime(timezone=True), nullable=True)
    finished_at = db.Column(db.DateTime(timezone=True), nullable=True)


def job_to_dict(row):
    return {
        "id": row.id,
        "schedule_id": row.schedule_id,
        "conversation_id": row.conversation_id,
        "name": row.name,
        "source": row.source,
        "prompt": row.prompt,
        "workspace": row.workspace,
        "status": row.status,
        "error": row.error or "",
        "result": row.result or "",
        "created_at": iso(row.created_at),
        "started_at": iso(row.started_at),
        "finished_at": iso(row.finished_at),
    }


class QueuedPrompt(db.Model):
    __tablename__ = "queued_prompts"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(
        db.Integer, db.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    content = db.Column(db.Text, nullable=False, default="")
    language = db.Column(db.String(8), nullable=False, default="en")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "conversation_id": self.conversation_id,
            "content": self.content,
            "created_at": iso(self.created_at),
        }