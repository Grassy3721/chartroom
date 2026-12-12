"""Parse transcripts without normalizing message bodies."""

import hashlib
import json
import re
from datetime import datetime, timezone


def required(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")
    value.encode("utf-8")
    return value


def instant(value, *, end_of_day=False):
    """Store fixed-width UTC strings for lexical comparisons. Naive input is UTC."""
    value = required(value, "timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if end_of_day and re.fullmatch(r"\d{4}-\d\d-\d\d", value):
            parsed = parsed.replace(hour=23, minute=59, second=59, microsecond=999999)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except (ValueError, OverflowError):
        raise ValueError("Expected an ISO 8601 date or timestamp") from None


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _plain(text):
    messages = []
    # A header consumes one optional separator space. Preserve internal line endings.
    headers = list(re.finditer(r"(?m)^([^:\r\n]+):(?:[ \t]|(?=\r?$))", text))
    if not headers or headers[0].start() != 0:
        raise ValueError("Expected Speaker: text lines")
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(text)
        body = text[header.end():end]
        body = body.removesuffix("\r\n") if body.endswith("\r\n") else body.removesuffix("\n")
        messages.append({"speaker": header[1].strip(), "text": body})
    return messages


def parse(transcript, session_id):
    required(session_id, "session_id")
    if isinstance(transcript, str):
        if transcript.lstrip().startswith("["):
            transcript = json.loads(transcript)
        else:
            transcript = _plain(transcript)
    if not isinstance(transcript, list) or not transcript:
        raise ValueError("Expected a nonempty message array or Speaker: text lines")
    for position, message in enumerate(transcript):
        if not isinstance(message, dict):
            raise ValueError("Expected a message object")
        speaker = required(message.get("speaker", message.get("role")), "speaker")
        if speaker.lower() in ("user", "assistant"):
            speaker = speaker.lower()
        body = required(message.get("text", message.get("content")), "text")
        timestamp = instant(message["timestamp"]) if "timestamp" in message else None
        # Exclude the import clock. Position distinguishes repeated utterances.
        if "message_id" in message:
            identity = [session_id, required(message["message_id"], "message_id")]
        else:
            identity = [session_id, position, speaker, timestamp, body]
        raw = json.dumps(identity, ensure_ascii=False, separators=(",", ":")).encode()
        yield "ep_" + hashlib.sha256(raw).hexdigest(), session_id, speaker, timestamp, body
