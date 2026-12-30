import email
import imaplib
import os
import re
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from pathlib import Path

import config

CRON_FIELDS = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]
WATCH_SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", "instance", "model", "generated"}


def parse_cron_field(text, low, high):
    allowed = set()
    for chunk in str(text).split(","):
        chunk = chunk.strip()
        if not chunk:
            raise ValueError("empty cron field")
        step = 1
        if "/" in chunk:
            base, step_text = chunk.split("/", 1)
            if not step_text.isdigit() or int(step_text) <= 0:
                raise ValueError("invalid cron step")
            step = int(step_text)
        else:
            base = chunk
        if base == "*":
            start, end = low, high
        elif "-" in base:
            left, right = base.split("-", 1)
            if not left.isdigit() or not right.isdigit():
                raise ValueError("invalid cron range")
            start, end = int(left), int(right)
        elif base.isdigit():
            start = end = int(base)
        else:
            raise ValueError("invalid cron field: " + chunk)
        if start < low or end > high or start > end:
            raise ValueError("cron value out of range: " + chunk)
        allowed.update(range(start, end + 1, step))
    return sorted(allowed)


def parse_cron(expr):
    parts = str(expr or "").strip().split()
    if len(parts) != 5:
        raise ValueError("cron must have 5 fields: minute hour day month weekday")
    values = []
    for text, (low, high) in zip(parts, CRON_FIELDS):
        values.append(parse_cron_field(text, low, high))
    if 7 in values[4]:
        values[4] = sorted(set([value for value in values[4] if value != 7] + [0]))
    return values


def next_cron_time(expr, after=None):
    minutes, hours, dom, month, dow = parse_cron(expr)
    now = after.astimezone() if after is not None else datetime.now().astimezone()
    start = (now + timedelta(minutes=1)).replace(second=0, microsecond=0)
    day = start.date()
    for _ in range(367 * 2 + 1):
        if day.month in month:
            weekday = (day.weekday() + 1) % 7
            if day.day in dom and weekday in dow:
                base = datetime(day.year, day.month, day.day).astimezone()
                for hour in hours:
                    for minute in minutes:
                        candidate = base.replace(hour=hour, minute=minute)
                        if candidate >= start:
                            return candidate.astimezone(timezone.utc)
        day = day + timedelta(days=1)
    raise ValueError("cron has no next run in the next two years")


def file_snapshot(folder, max_files=None):
    limit = max_files or config.FILE_WATCH_MAX_FILES
    root = Path(folder)
    if not root.is_dir():
        raise ValueError("watch folder does not exist: " + str(folder))
    result = {}
    count = 0
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in WATCH_SKIP and not d.startswith("."))
        for name in sorted(files):
            path = Path(current) / name
            try:
                stat = path.stat()
            except OSError:
                continue
            if stat.st_size > 5 * 1024 * 1024:
                continue
            rel = path.relative_to(root).as_posix()
            result[rel] = [stat.st_mtime_ns, stat.st_size]
            count += 1
            if count >= limit:
                return result
    return result


def diff_snapshots(old, new):
    changes = []
    old = old or {}
    for path in sorted(set(old) | set(new)):
        if path not in old:
            changes.append("A " + path)
        elif path not in new:
            changes.append("D " + path)
        elif old.get(path) != new.get(path):
            changes.append("M " + path)
        if len(changes) >= 50:
            changes.append("... and more")
            break
    return changes


def render_template(prompt, values):
    text = str(prompt or "")
    for key, value in values.items():
        text = text.replace("{" + key + "}", str(value))
    return text


def email_config(settings):
    address = str(settings.get("email_address") or "").strip()
    password = str(settings.get("email_password") or "").strip()
    host = str(settings.get("imap_host") or "").strip()
    try:
        port = int(settings.get("imap_port") or 993)
    except (TypeError, ValueError):
        port = 993
    if not host and "@" in address:
        host = "imap." + address.split("@", 1)[1]
    if not address or not password:
        raise ValueError("email address and password are required in Settings")
    if not host:
        raise ValueError("IMAP host is required in Settings")
    return address, password, host, port


def connect_imap(settings, timeout=20):
    address, password, host, port = email_config(settings)
    conn = imaplib.IMAP4_SSL(host, port, timeout=timeout)
    conn.login(address, password)
    conn.select("INBOX", readonly=False)
    return conn


def decode_text(value):
    if not value:
        return ""
    parts = []
    for fragment, encoding in decode_header(value):
        if isinstance(fragment, bytes):
            try:
                parts.append(fragment.decode(encoding or "utf-8", "replace"))
            except (LookupError, UnicodeDecodeError):
                parts.append(fragment.decode("utf-8", "replace"))
        else:
            parts.append(str(fragment))
    return "".join(parts)


def message_body(msg, limit=None):
    plain = []
    html = []
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if part.is_multipart():
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html"):
            continue
        try:
            payload = part.get_payload(decode=True) or b""
        except Exception:
            continue
        charset = part.get_content_charset() or "utf-8"
        try:
            text = payload.decode(charset, "replace")
        except LookupError:
            text = payload.decode("utf-8", "replace")
        if ctype == "text/plain":
            plain.append(text)
        else:
            html.append(text)
    body = "\n".join(plain).strip()
    if not body and html:
        body = re.sub(r"<[^>]+>", " ", "\n".join(html))
        body = re.sub(r"\s+", " ", body).strip()
    return body[: limit or config.EMAIL_BODY_CHARS]


def email_status(settings):
    conn = connect_imap(settings)
    try:
        status, data = conn.select("INBOX")
        count = int(data[0]) if data and data[0] else 0
        return {"folder": "INBOX", "messages": count}
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def max_email_uid(settings):
    conn = connect_imap(settings)
    try:
        status, data = conn.uid("search", None, "ALL")
        if status != "OK" or not data or not data[0]:
            return 0
        uids = [int(item) for item in data[0].split() if item.isdigit()]
        return max(uids) if uids else 0
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def fetch_new_emails(settings, last_uid, limit=3):
    conn = connect_imap(settings)
    try:
        status, data = conn.uid("search", None, "ALL")
        if status != "OK" or not data or not data[0]:
            return [], int(last_uid or 0)
        uids = sorted(
            int(item)
            for item in data[0].split()
            if item.isdigit() and int(item) > int(last_uid or 0)
        )
        emails = []
        newest = int(last_uid or 0)
        for uid in uids[:limit]:
            status, parts = conn.uid("fetch", str(uid), "(RFC822)")
            if status != "OK":
                break
            raw = None
            for part in parts or []:
                if isinstance(part, tuple) and len(part) >= 2:
                    raw = part[1]
                    break
            if raw is None:
                newest = uid
                continue
            msg = email.message_from_bytes(raw)
            emails.append(
                {
                    "uid": uid,
                    "subject": decode_text(msg.get("Subject")),
                    "from": decode_text(msg.get("From")),
                    "date": decode_text(msg.get("Date")),
                    "body": message_body(msg),
                }
            )
            newest = uid
        return emails, newest
    finally:
        try:
            conn.logout()
        except Exception:
            pass
