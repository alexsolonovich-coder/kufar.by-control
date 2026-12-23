from __future__ import annotations

import base64
import json
import os
import socket
import ssl
import struct
import uuid
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from kufar_watch.client import KufarError, USER_AGENT

CONVERSATIONS_URL = "https://api.kufar.by/messaging-api/v4/conversations"
WS_HOST = "messaging-ws.kufar.by"


def load_token() -> str | None:
    token = os.environ.get("KUFAR_TOKEN", "").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    return token or None


def _auth_headers(token: str) -> dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
        "X-App-Name": "Web Kufar",
        "Origin": "https://www.kufar.by",
        "Referer": "https://www.kufar.by/",
    }


def _get_auth(url: str, token: str) -> dict[str, Any]:
    request = urllib.request.Request(url, headers=_auth_headers(token))
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            raise KufarError("Kufar не принял вход. Нужен свежий KUFAR_TOKEN.") from exc
        raise KufarError(f"Kufar ответил {exc.code} на {url}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise KufarError(f"Не удалось прочитать чат Kufar: {exc}") from exc
    if not isinstance(data, dict):
        raise KufarError("Неожиданный ответ чата Kufar")
    return data


def list_conversations(token: str, limit: int = 50) -> list[dict[str, Any]]:
    query = urllib.parse.urlencode({"limit": str(limit), "offset": "0"})
    data = _get_auth(f"{CONVERSATIONS_URL}?{query}", token)
    conversations = data.get("conversations") or []
    if not isinstance(conversations, list):
        raise KufarError("В ответе чата нет списка диалогов")
    return conversations


def conversation_messages(token: str, conversation_id: str, limit: int = 30) -> list[dict[str, Any]]:
    query = urllib.parse.urlencode({"limit": str(limit), "offset": "0"})
    data = _get_auth(f"{CONVERSATIONS_URL}/{conversation_id}/messages?{query}", token)
    messages = data.get("messages") or data.get("items") or []
    if not isinstance(messages, list):
        raise KufarError("В ответе чата нет списка сообщений")
    return messages


def conversation_for_ad(conversations: list[dict[str, Any]], ad_id: int) -> dict[str, Any] | None:
    for conversation in conversations:
        ad_info = conversation.get("ad_info") or conversation.get("ad") or {}
        raw_id = ad_info.get("ad_id") or ad_info.get("id") or conversation.get("ad_id")
        if raw_id is not None and int(raw_id) == ad_id:
            return conversation
    return None


def message_text(message: dict[str, Any]) -> str:
    for key in ("text", "preview", "body"):
        value = message.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    payload = message.get("payload")
    if isinstance(payload, dict):
        return message_text(payload)
    return ""


def message_is_mine(message: dict[str, Any]) -> bool:
    if "is_mine" in message:
        return bool(message["is_mine"])
    if "mine" in message:
        return bool(message["mine"])
    sender = str(message.get("sender") or message.get("author") or "")
    return sender in {"me", "self"}


def send_text(token: str, text: str, *, ad_id: int | None = None, conversation_id: str | None = None) -> dict[str, Any]:
    if (ad_id is None) == (conversation_id is None):
        raise KufarError("Для отправки нужен номер объявления или номер диалога")
    request_id = str(uuid.uuid4())
    if ad_id is not None:
        frame = {
            "payload": {
                "ad_id": int(ad_id),
                "client_conversation_id": str(uuid.uuid4()),
                "message": {"client_message_id": str(uuid.uuid4()), "text": text, "type": "text"},
            },
            "req_type": "create_conversation",
            "request_id": request_id,
        }
    else:
        frame = {
            "payload": {
                "conversation_id": conversation_id,
                "client_message_id": str(uuid.uuid4()),
                "text": text,
                "type": "text",
            },
            "req_type": "send_message",
            "request_id": request_id,
        }
    response = _websocket_request(token, frame)
    if response.get("status") != "success":
        raise KufarError("Kufar не принял сообщение")
    body = response.get("response") or {}
    return body if isinstance(body, dict) else {}


def _websocket_request(token: str, frame: dict[str, Any]) -> dict[str, Any]:
    query = urllib.parse.urlencode(
        {
            "token": token,
            "X-App-Name": "Web Kufar",
            "X-Device-ID": str(uuid.uuid4()),
        }
    )
    path = f"/v1/ws/?{query}"
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    request = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {WS_HOST}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "Origin: https://www.kufar.by\r\n"
        "\r\n"
    )
    context = ssl.create_default_context()
    try:
        with socket.create_connection((WS_HOST, 443), timeout=20) as raw:
            with context.wrap_socket(raw, server_hostname=WS_HOST) as sock:
                sock.sendall(request.encode("ascii"))
                header = _read_http_header(sock)
                if " 101 " not in header.split("\r\n", 1)[0]:
                    raise KufarError("Kufar не открыл чат для отправки")
                _send_ws_text(sock, json.dumps(frame, ensure_ascii=False))
                while True:
                    message = json.loads(_recv_ws_text(sock))
                    if message.get("request_id") == frame["request_id"]:
                        return message
    except KufarError:
        raise
    except OSError as exc:
        raise KufarError("Не удалось отправить сообщение в чат Kufar") from exc


def _read_http_header(sock: ssl.SSLSocket) -> str:
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
        if len(data) > 65536:
            break
    return data.decode("iso-8859-1", errors="replace")


def _send_ws_text(sock: ssl.SSLSocket, text: str) -> None:
    payload = text.encode("utf-8")
    header = bytearray([0x81])
    mask_bit = 0x80
    length = len(payload)
    if length < 126:
        header.append(mask_bit | length)
    elif length < 65536:
        header.append(mask_bit | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(mask_bit | 127)
        header.extend(struct.pack("!Q", length))
    mask = os.urandom(4)
    header.extend(mask)
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    sock.sendall(header + masked)


def _recv_ws_text(sock: ssl.SSLSocket) -> str:
    while True:
        first = _read_exact(sock, 2)
        opcode = first[0] & 0x0F
        masked = bool(first[1] & 0x80)
        length = first[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", _read_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", _read_exact(sock, 8))[0]
        mask = _read_exact(sock, 4) if masked else b""
        payload = _read_exact(sock, length)
        if masked:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        if opcode == 0x8:
            raise KufarError("Kufar закрыл чат до подтверждения отправки")
        if opcode == 0x9:
            continue
        if opcode == 0x1:
            return payload.decode("utf-8")


def _read_exact(sock: ssl.SSLSocket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise KufarError("Чат Kufar оборвал соединение")
        data += chunk
    return data
