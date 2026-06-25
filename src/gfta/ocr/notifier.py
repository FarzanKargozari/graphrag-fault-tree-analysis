"""Minimal Telegram notifier for the OCR mass run.

Subscribers authenticate with /start <password>. Subscribed chat_ids are
persisted to disk so restarts and multi-device subscriptions work.

The notifier is fully optional: if env vars missing, all notify_*() are no-ops.

Required env (load via .env auto-loader):
  TELEGRAM_BOT_TOKEN  -- from @BotFather
  TELEGRAM_PASSWORD   -- shared secret for /start
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import httpx

from datetime import datetime as _dt
try:
    from zoneinfo import ZoneInfo as _ZI
except ImportError:
    _ZI = None


def _fmt_time_dual(when=None, *, with_date: bool = True) -> str:
    """Format a timestamp in NY (Canada flag) and Tehran (Iran flag) zones.

    Args:
        when: optional datetime/timestamp; defaults to now.
        with_date: include date prefix (set False for short summary lines).

    Returns:
        Formatted string. Tehran is +3:30 / +4:30 (DST), NY is -5/-4.
    """
    if _ZI is None:
        # Fallback for ancient Python — just UTC
        import time as _t
        return _t.strftime("%Y-%m-%d %H:%M:%S UTC",
                           _t.gmtime(when) if when else _t.gmtime())

    if when is None:
        now_utc = _dt.now(tz=_ZI("UTC"))
    elif isinstance(when, (int, float)):
        now_utc = _dt.fromtimestamp(when, tz=_ZI("UTC"))
    else:
        now_utc = when if when.tzinfo else when.replace(tzinfo=_ZI("UTC"))

    ny = now_utc.astimezone(_ZI("America/New_York"))
    tehran = now_utc.astimezone(_ZI("Asia/Tehran"))

    fmt = "%a %b %d, %H:%M:%S" if with_date else "%H:%M:%S"
    return (
        f"🇨🇦 {ny.strftime(fmt)} (NY)\n"
        f"🇮🇷 {tehran.strftime(fmt)} (Tehran)"
    )



def _load_dotenv_if_needed():
    """Load .env from project root if TELEGRAM_BOT_TOKEN not in env yet."""
    if os.environ.get("TELEGRAM_BOT_TOKEN"):
        return
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    here = Path(__file__).resolve()
    candidates = [
        Path.cwd() / ".env",
        here.parents[3] / ".env",
        here.parents[2] / ".env",
        here.parents[4] / ".env",
    ]
    for env_path in candidates:
        if env_path.is_file():
            load_dotenv(env_path, override=False)
            return


log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]
AUTH_FILE = ROOT / "data/processed/notifier_auth.json"
TG_API = "https://api.telegram.org/bot{token}/{method}"


@dataclass
class ChatPrefs:
    chat_id: int
    verbose: bool = True
    enrolled_at: float = field(default_factory=lambda: time.time())


def _esc(text) -> str:
    """Escape HTML special chars (Telegram's HTML parse mode is forgiving)."""
    if text is None:
        return ""
    s = str(text)
    return (s.replace("&", "&amp;")
              .replace("<", "&lt;")
              .replace(">", "&gt;"))


# Telegram's allowed reaction emojis (subset, picked for our use cases).
# See https://core.telegram.org/bots/api#reactiontype for the full list.
_SAFE_REACTION_MAP = {
    "✅": "👍", "🎉": "🎉", "❌": "👎", "❓": "🤔", "🤔": "🤔",
    "👋": "👋", "📊": "👀", "📈": "👀", "🔑": "��", "📚": "👀",
    "🔊": "🔥", "🔇": "🤔", "🔒": "🤔", "🤷": "🤷", "❤️": "❤",
    "👍": "👍", "👎": "👎", "🤝": "🤝", "🙏": "🙏", "🥳": "🎉",
    "👀": "👀", "🤩": "🤩", "🔥": "🔥",
}


def _safe_reaction(emoji: str) -> str:
    """Map any emoji to one Telegram accepts as a reaction."""
    return _SAFE_REACTION_MAP.get(emoji, "👍")


class TelegramNotifier:
    """Singleton notifier with background command poller."""

    _instance: Optional["TelegramNotifier"] = None
    _instance_lock = threading.Lock()

    def __new__(cls):
        with cls._instance_lock:
            if cls._instance is None:
                inst = super().__new__(cls)
                inst._init()
                cls._instance = inst
        return cls._instance

    def _init(self):
        _load_dotenv_if_needed()
        self.token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
        self.password = (os.environ.get("TELEGRAM_PASSWORD") or "").strip()
        self.enabled = bool(self.token and self.password)

        self._lock = threading.RLock()
        self._chats: dict[int, ChatPrefs] = {}
        self._send_throttle: dict[str, float] = {}
        self._last_update_id = 0
        self._poller_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        if self.enabled:
            self._load_auth()
            self._start_poller()
            log.info("TelegramNotifier enabled with %d subscribed chat(s)",
                     len(self._chats))
        else:
            missing = []
            if not self.token: missing.append("TELEGRAM_BOT_TOKEN")
            if not self.password: missing.append("TELEGRAM_PASSWORD")
            log.info("TelegramNotifier disabled (missing: %s)",
                     ", ".join(missing))

    # ----- persistence ------------------------------------------------

    def _load_auth(self):
        if not AUTH_FILE.exists():
            return
        try:
            data = json.loads(AUTH_FILE.read_text())
            for entry in data.get("chats", []):
                self._chats[entry["chat_id"]] = ChatPrefs(
                    chat_id=entry["chat_id"],
                    verbose=entry.get("verbose", True),
                    enrolled_at=entry.get("enrolled_at", time.time()),
                )
        except Exception as e:
            log.warning("Failed to load notifier auth: %s", e)

    def _save_auth(self):
        try:
            AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)
            AUTH_FILE.write_text(json.dumps({
                "chats": [
                    {"chat_id": c.chat_id, "verbose": c.verbose,
                     "enrolled_at": c.enrolled_at}
                    for c in self._chats.values()
                ]
            }, indent=2))
        except Exception as e:
            log.warning("Failed to save notifier auth: %s", e)

    # ----- HTTP -------------------------------------------------------

    def _http_post(self, method: str, payload: dict) -> Optional[dict]:
        if not self.enabled:
            return None
        try:
            with httpx.Client(timeout=35.0) as c:
                r = c.post(TG_API.format(token=self.token, method=method),
                           json=payload)
                if r.status_code != 200:
                    body = r.text[:300]
                    log.warning("Telegram %s -> HTTP %d: %s",
                                method, r.status_code, body)
                    # Visible in foreground listener too
                    print(f"  [TG ERROR] {method} -> {r.status_code}: {body}")
                    return {"ok": False, "error_code": r.status_code,
                            "description": body}
                return r.json()
        except Exception as e:
            log.warning("Telegram %s exception: %s", method, e)
            print(f"  [TG EXCEPTION] {method}: {e}")
            return None

    def _http_get(self, method: str, params: dict) -> Optional[dict]:
        if not self.enabled:
            return None
        try:
            with httpx.Client(timeout=35.0) as c:
                r = c.get(TG_API.format(token=self.token, method=method),
                          params=params)
                if r.status_code != 200:
                    return None
                return r.json()
        except Exception as e:
            log.debug("Telegram %s failed: %s", method, e)
            return None

    # ----- send / react -----------------------------------------------

    def _set_reaction(self, chat_id: int, message_id: int, emoji: str = "👍"):
        """Add an emoji reaction (Bot API 7.0+). Maps to Telegram's allowed set."""
        if not self.enabled or not message_id:
            return
        self._http_post("setMessageReaction", {
            "chat_id": chat_id,
            "message_id": message_id,
            "reaction": [{"type": "emoji", "emoji": _safe_reaction(emoji)}],
        })

    def _send_reply(self, chat_id: int, text: str,
                    reply_to: Optional[int] = None):
        if not self.enabled:
            return
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_to:
            payload["reply_parameters"] = {"message_id": reply_to}
        self._http_post("sendMessage", payload)

    def _send_to(self, chat_id: int, text: str):
        if not self.enabled:
            return
        self._http_post("sendMessage", {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        })

    def _broadcast(self, text: str, only_verbose: bool = False):
        with self._lock:
            chats = list(self._chats.values())
        for c in chats:
            if only_verbose and not c.verbose:
                continue
            self._send_to(c.chat_id, text)

    def _throttle_ok(self, key: str, min_interval: float) -> bool:
        now = time.time()
        with self._lock:
            last = self._send_throttle.get(key, 0.0)
            if now - last < min_interval:
                return False
            self._send_throttle[key] = now
        return True

    # ----- background poller ------------------------------------------

    def _start_poller(self):
        self._poller_thread = threading.Thread(
            target=self._poller_loop, daemon=True, name="tg-notifier-poller",
        )
        self._poller_thread.start()

    def _poller_loop(self):
        while not self._stop_event.is_set():
            try:
                resp = self._http_get("getUpdates", {
                    "offset": self._last_update_id + 1,
                    "timeout": 25,
                    "allowed_updates": json.dumps(["message"]),
                })
                if not resp or not resp.get("ok"):
                    time.sleep(2)
                    continue
                for update in resp.get("result", []):
                    self._last_update_id = max(
                        self._last_update_id, update.get("update_id", 0)
                    )
                    msg = update.get("message", {})
                    text = (msg.get("text") or "").strip()
                    chat = msg.get("chat", {})
                    chat_id = chat.get("id")
                    message_id = msg.get("message_id")
                    sender = (chat.get("first_name", "") or "").strip()
                    if not chat_id:
                        continue
                    self._handle_message(
                        chat_id=chat_id, message_id=message_id,
                        text=text, sender_name=sender, raw_msg=msg,
                    )
            except Exception as e:
                log.warning("Poller error: %s", e, exc_info=True)
                print(f"  [POLLER ERROR] {type(e).__name__}: {e}")
                time.sleep(3)

    def serve(self, max_seconds: Optional[int] = None,
              verbose: bool = True) -> None:
        """Foreground listener — blocks; useful for first-time subscribe.

        Stops the background poller so we don't race for messages. After
        serve() returns, the background poller stays stopped — for OCR
        runs, the runner re-enables it (or new TelegramNotifier() does).
        """
        if not self.enabled:
            print("Notifier disabled (missing TELEGRAM_BOT_TOKEN/PASSWORD)")
            return

        # Stop the racing background poller (started in _init)
        if self._poller_thread and self._poller_thread.is_alive():
            print("Stopping background poller so foreground owns polling...")
            self._stop_event.set()
            self._poller_thread.join(timeout=3)
            print(f"   background poller stopped")
        # Reset stop_event for our own loop
        self._stop_event = __import__("threading").Event()

        print("Polling Telegram for messages (every ~25s)...")
        try:
            r = self._http_get("getMe", {})
            if r and r.get("ok"):
                me = r["result"]
                print(f"   Bot: @{me['username']} ({me['first_name']})")
            else:
                print(f"   Token rejected: {r}")
                return
        except Exception as e:
            print(f"   Error: {e}")
            return

        print(f"   Subscribers so far: {len(self._chats)}")
        print()
        print("   Send '/start <password>' from Telegram now.")
        print("   Press Ctrl-C to stop.")
        print()

        start_t = time.time()
        try:
            while not self._stop_event.is_set():
                if max_seconds and (time.time() - start_t) > max_seconds:
                    break
                if verbose:
                    print(f"  [{time.strftime('%H:%M:%S')}] long-polling... "
                          f"(offset={self._last_update_id+1})", flush=True)
                resp = self._http_get("getUpdates", {
                    "offset": self._last_update_id + 1,
                    "timeout": 25,
                    "allowed_updates": json.dumps(["message"]),
                })
                if not resp:
                    time.sleep(2)
                    continue
                if not resp.get("ok"):
                    print(f"  API error: {resp}")
                    time.sleep(5)
                    continue
                results = resp.get("result", [])
                if verbose and results:
                    print(f"  [{time.strftime('%H:%M:%S')}] received "
                          f"{len(results)} update(s)")
                for update in results:
                    self._last_update_id = max(
                        self._last_update_id, update.get("update_id", 0)
                    )
                    msg = update.get("message", {})
                    text = (msg.get("text") or "").strip()
                    chat = msg.get("chat", {})
                    chat_id = chat.get("id")
                    message_id = msg.get("message_id")
                    sender = chat.get("first_name", "?")
                    if not chat_id:
                        continue
                    print(f"  >> from {sender} ({chat_id}): {text!r}")
                    self._handle_message(
                        chat_id=chat_id, message_id=message_id,
                        text=text, sender_name=sender, raw_msg=msg,
                    )
                    if chat_id in self._chats:
                        print(f"  ++ subscribed chat_id={chat_id} "
                              f"(total: {len(self._chats)})")
        except KeyboardInterrupt:
            print()
            print(f"Stopped. Subscribers: {len(self._chats)}")

    # ----- message routing --------------------------------------------

    def _handle_message(self, *, chat_id: int,
                        message_id: Optional[int],
                        text: str,
                        sender_name: str = "",
                        raw_msg: Optional[dict] = None):
        """Always reacts with SOMETHING so users get instant feedback."""
        raw_msg = raw_msg or {}

        # Non-text content
        if not text and any(k in raw_msg for k in
                            ("sticker", "photo", "voice", "video", "animation")):
            self._set_reaction(chat_id, message_id, "👀")
            self._send_reply(
                chat_id,
                _esc("I only understand text commands. Try /help"),
                reply_to=message_id,
            )
            return

        if not text:
            return

        # Slash commands
        if text.startswith("/"):
            self._handle_command(
                chat_id=chat_id, text=text,
                message_id=message_id, sender_name=sender_name,
            )
            return

        # Plain chat — react first
        self._set_reaction(chat_id, message_id, "👋")
        lower = text.lower().strip()
        is_authed = chat_id in self._chats

        greetings = ("hi", "hello", "hey", "yo", "salam", "salaam",
                     "hola", "hallo", "ciao", "konnichiwa",
                     "good morning", "good evening", "good afternoon",
                     "what's up", "whatsup", "sup")
        if any(lower == g or lower.startswith(g + " ") or
               lower.startswith(g + ",") or lower.startswith(g + "!")
               for g in greetings):
            who = (" " + sender_name) if sender_name else ""
            if is_authed:
                msg_text = (
                    f"Hi{who}! 👋 I'm watching the OCR mass run.\n\n"
                    f"Use /status for live progress, /help for all commands."
                )
            else:
                msg_text = (
                    f"Hi{who}! 👋 To get OCR notifications, send "
                    f"/start <password>"
                )
            self._send_reply(chat_id, _esc(msg_text), reply_to=message_id)
            return

        # Thanks
        if any(t in lower for t in ("thanks", "thank you", "thx", "ty",
                                    "merci", "danke", "gracias",
                                    "mamnoon", "tashakor")):
            self._set_reaction(chat_id, message_id, "❤️")
            self._send_reply(chat_id, _esc("You're welcome!"),
                             reply_to=message_id)
            return

        # Bot identity questions
        if any(q in lower for q in ("who are you", "what are you",
                                    "what is this", "what do you do",
                                    "what can you do")):
            bot_desc = (
                "I'm an OCR mass-run notifier 🤖\n\n"
                "I send updates while industrial manuals are processed:\n"
                "• per-page completions (verbose mode)\n"
                "• every-minute progress summaries\n"
                "• Cohere key pool state changes\n"
                "• run start/complete/halt notifications\n\n"
                "Send /help for commands."
            )
            self._send_reply(chat_id, _esc(bot_desc), reply_to=message_id)
            return

        # Status-like questions
        if any(t in lower for t in ("status", "progress", "how is it",
                                    "how's it", "where are we", "update")):
            if is_authed:
                self._send_reply(chat_id, self._render_status(),
                                 reply_to=message_id)
            else:
                self._send_reply(chat_id, _esc(
                    "Auth required. Send /start <password>"
                ), reply_to=message_id)
            return

        # Default fallback
        if not is_authed:
            self._send_reply(chat_id, _esc(
                "I didn't catch that. Send /start <password> to subscribe."
            ), reply_to=message_id)
        else:
            self._send_reply(chat_id, _esc(
                "I didn't catch that. Try /help for commands or /status for progress."
            ), reply_to=message_id)

    def _handle_command(self, *, chat_id: int, text: str,
                        message_id: Optional[int] = None,
                        sender_name: str = ""):
        parts = text.split(maxsplit=1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        # /start, /auth, /login
        if cmd in ("/start", "/auth", "/login"):
            if not arg:
                self._set_reaction(chat_id, message_id, "❓")
                who = (" " + sender_name) if sender_name else ""
                self._send_reply(chat_id, _esc(
                    f"Hi{who}! 🔐\n\n"
                    f"Send the password to subscribe:\n"
                    f"  /start <password>"
                ), reply_to=message_id)
                return
            if arg == self.password:
                with self._lock:
                    already = chat_id in self._chats
                    if not already:
                        self._chats[chat_id] = ChatPrefs(chat_id=chat_id)
                        self._save_auth()
                self._set_reaction(chat_id, message_id, "🎉" if not already else "✅")
                who = (" " + sender_name) if sender_name else ""
                if already:
                    self._send_reply(chat_id, _esc(
                        f"You're already subscribed{who}! ✅\n\n"
                        f"Use /status or /help."
                    ), reply_to=message_id)
                else:
                    self._send_reply(chat_id, _esc(
                        f"Welcome{who}! 🎉\n\n"
                        f"You're authenticated and subscribed.\n\n"
                        f"Commands:\n"
                        f"  /status — current OCR run state\n"
                        f"  /progress — quick progress\n"
                        f"  /keys — Cohere key pool\n"
                        f"  /verbose on|off — per-page details\n"
                        f"  /stop — unsubscribe\n"
                        f"  /help — full help"
                    ), reply_to=message_id)
            else:
                self._set_reaction(chat_id, message_id, "🤔")
                self._send_reply(chat_id,
                    _esc("❌ Wrong password.\n\nDouble-check and try again."),
                    reply_to=message_id,
                )
            return

        # All other commands require auth
        with self._lock:
            authed = chat_id in self._chats

        if not authed:
            self._set_reaction(chat_id, message_id, "🔒")
            self._send_reply(chat_id, _esc(
                "🔒 Not authenticated.\n\n"
                "Send /start <password> to subscribe."
            ), reply_to=message_id)
            return

        if cmd == "/status":
            self._set_reaction(chat_id, message_id, "��")
            self._send_reply(chat_id, self._render_status(), reply_to=message_id)

        elif cmd == "/progress":
            self._set_reaction(chat_id, message_id, "📈")
            try:
                stats = self._scan_disk()
                total_done = sum(s["done"] for s in stats)
                total = sum(s["total"] for s in stats)
                pct = total_done / max(1, total) * 100
                self._send_reply(chat_id, _esc(
                    f"📈 {total_done}/{total} pages done ({pct:.0f}%)"
                ), reply_to=message_id)
            except Exception as e:
                self._send_reply(chat_id, _esc(f"(scan error: {e})"),
                                 reply_to=message_id)

        elif cmd == "/keys":
            self._set_reaction(chat_id, message_id, "🔑")
            try:
                from gfta.ocr.cohere_pool import CohereKeyPool
                pool = CohereKeyPool()
                lines = ["<b>🔑 Cohere Key Pool</b>", ""]
                for k in pool.snapshot():
                    lines.append(_esc(
                        f"#{k['index']} {k['masked']} {k['emoji']} {k['state']}"
                        f"  ok={k['successes']} fail={k['failures']}"
                    ))
                self._send_reply(chat_id, "\n".join(lines), reply_to=message_id)
            except Exception as e:
                self._send_reply(chat_id, _esc(f"(error: {e})"),
                                 reply_to=message_id)

        elif cmd == "/verbose":
            v = arg.lower() in ("on", "true", "1", "yes", "y")
            off = arg.lower() in ("off", "false", "0", "no", "n")
            if not v and not off:
                with self._lock:
                    cur = self._chats[chat_id].verbose
                self._set_reaction(chat_id, message_id, "❓")
                self._send_reply(chat_id, _esc(
                    f"Verbose currently: {'ON' if cur else 'OFF'}\n\n"
                    f"Use /verbose on or /verbose off to change."
                ), reply_to=message_id)
                return
            with self._lock:
                self._chats[chat_id].verbose = v
                self._save_auth()
            self._set_reaction(chat_id, message_id, "🔊" if v else "🔇")
            tail = ("You'll see per-page completions." if v
                    else "You'll only see summaries + failures + key changes.")
            self._send_reply(chat_id, _esc(
                f"Verbose mode: {'ON' if v else 'OFF'}\n\n{tail}"
            ), reply_to=message_id)

        elif cmd == "/stop":
            with self._lock:
                self._chats.pop(chat_id, None)
                self._save_auth()
            self._set_reaction(chat_id, message_id, "👋")
            self._send_reply(chat_id, _esc(
                "👋 Unsubscribed.\n\nRe-subscribe anytime with /start <password>"
            ), reply_to=message_id)

        elif cmd in ("/help", "/?", "/commands"):
            self._set_reaction(chat_id, message_id, "📚")
            self._send_reply(chat_id, _esc(
                "<b>📚 Commands</b>\n\n"
                "/start <password> — subscribe\n"
                "/status — full status (run + keys)\n"
                "/progress — quick progress %\n"
                "/keys — Cohere key pool state\n"
                "/verbose on|off — toggle per-page details\n"
                "/stop — unsubscribe\n"
                "/help — this message"
            ), reply_to=message_id)

        else:
            self._set_reaction(chat_id, message_id, "🤷")
            self._send_reply(chat_id, _esc(
                f"Unknown command: {cmd}\n\nSend /help for the list."
            ), reply_to=message_id)

    # ----- status rendering -------------------------------------------

    def _render_status(self) -> str:
        from gfta.ocr.cohere_pool import CohereKeyPool
        pool = CohereKeyPool()
        snap = pool.snapshot()
        lines = ["<b>📊 OCR Mass Run Status</b>", ""]
        try:
            stats = self._scan_disk()
            for s in stats:
                lines.append(_esc(
                    f"{s['emoji']} {s['manual']}: "
                    f"{s['done']}/{s['total']} ({s['pct']:.0f}%)"
                ))
            lines.append("")
            lines.append(_esc(
                f"Total: {sum(s['done'] for s in stats)}/"
                f"{sum(s['total'] for s in stats)}"
            ))
        except Exception as e:
            lines.append(_esc(f"(disk scan error: {e})"))

        lines.append("")
        lines.append("<b>🔑 Cohere Keys</b>")
        for k in snap:
            lines.append(_esc(
                f"  #{k['index']} {k['masked']} {k['emoji']} {k['state']} "
                f"(ok={k['successes']}, fail={k['failures']})"
            ))
        lines.append("")
        lines.append(_esc(_fmt_time_dual(with_date=False)))
        return "\n".join(lines)

    def _scan_disk(self) -> list[dict]:
        manifest = json.loads((ROOT / "data/processed/manifest.json").read_text())
        out = []
        for doc in manifest["documents"]:
            mid = doc["clean_id"]
            total = doc["pages"]
            done_dir = ROOT / "data/processed/ocr_pages" / mid
            done = (len(list(done_dir.glob("page_*.json")))
                    if done_dir.exists() else 0)
            pct = (done / total * 100) if total else 0
            emoji = "✅" if done >= total else ("⚙️" if done > 0 else "⏳")
            out.append({"manual": mid, "total": total, "done": done,
                        "pct": pct, "emoji": emoji})
        return out

    # =================================================================
    # Public notify_* methods
    # =================================================================

    def notify_run_started(self, n_pages: int, n_manuals: int, concurrency: int):
        if not self.enabled:
            return
        msg = (
            "<b>🚀 Mass Run Started</b>\n\n"
            + _esc(f"Pages to process: {n_pages}\n")
            + _esc(f"Manuals: {n_manuals}\n")
            + _esc(f"Concurrency: {concurrency}\n")
            + _esc("Started:\n") + _esc(_fmt_time_dual())
        )
        self._broadcast(msg)

    def notify_page_started(self, manual_id: str, page: int):
        if not self.enabled:
            return
        if not self._throttle_ok(f"start:{manual_id}", 5.0):
            return
        msg = "▶️ " + _esc(f"{manual_id} — page {page} started")
        self._broadcast(msg, only_verbose=True)

    def notify_page_done(self, manual_id: str, page: int, *,
                         time_s: float, n_text: int, n_images: int,
                         n_tables: int, n_kvs: int, n_labels: int,
                         success: bool, error: str = ""):
        if not self.enabled:
            return
        if success:
            msg = (
                "✅ " + _esc(f"{manual_id} p{page}") + "\n"
                + _esc(f"   {time_s:.1f}s · {n_text} text · {n_images} img · "
                       f"{n_tables} tbl · {n_kvs} kvs · {n_labels} lbls")
            )
            if self._throttle_ok(f"verbose:{manual_id}:{page}", 0.5):
                self._broadcast(msg, only_verbose=True)
            if self._throttle_ok("summary-tick", 60.0):
                self._send_summary_tick()
        else:
            msg = (
                "❌ " + _esc(f"{manual_id} p{page} FAILED") + "\n"
                + _esc(f"   {time_s:.1f}s · {error[:200]}")
            )
            self._broadcast(msg)

    def _send_summary_tick(self):
        try:
            stats = self._scan_disk()
            total_done = sum(s["done"] for s in stats)
            total = sum(s["total"] for s in stats)
            lines = [_esc(f"📈 Progress: {total_done}/{total} "
                          f"({total_done/max(1,total)*100:.0f}%)"), ""]
            for s in stats:
                bar_w = 12
                filled = int(bar_w * s["done"] / max(1, s["total"]))
                bar = "█" * filled + "░" * (bar_w - filled)
                lines.append(_esc(
                    f"{s['emoji']} {s['manual'][:30]:<30} {bar} {s['done']}/{s['total']}"
                ))
            lines.append("")
            lines.append(_esc(_fmt_time_dual(with_date=False)))
            self._broadcast("\n".join(lines))
        except Exception as e:
            log.debug("summary tick failed: %s", e)

    def notify_key_state_change(self, key_index: int, masked: str,
                                old_state: str, new_state: str):
        if not self.enabled:
            return
        emoji = {"active": "🟢", "rate_limited": "🟡",
                 "budget_exhausted": "🔴", "invalid": "⛔"}.get(new_state, "⚪")
        msg = (
            "<b>🔑 Cohere Key Update</b>\n"
            + _esc(f"Key #{key_index} ({masked})\n"
                   f"  {old_state} → {new_state} {emoji}")
        )
        self._broadcast(msg)

    def notify_pool_exhausted(self, status_lines: list):
        if not self.enabled:
            return
        msg = (
            "🚨 *FATAL: All Cohere Keys Exhausted*\n\n"
            "Mass run halted to prevent corrupted output.\n\n"
            "Pool state:\n"
        )
        for line in status_lines:
            msg += _esc(line.strip()) + "\n"
        msg += "\n" + _esc("Action: top up keys, then \"make mass-run\"")
        self._broadcast(msg)

    def notify_run_complete(self, *, n_success: int, n_failed: int,
                            elapsed_s: float, halted: bool):
        if not self.enabled:
            return
        title = "<b>🛑 Mass Run HALTED</b>" if halted else "<b>🎉 Mass Run COMPLETE</b>"
        if elapsed_s >= 3600:
            elapsed_str = f"{int(elapsed_s // 3600)}h{int((elapsed_s % 3600) // 60)}m"
        else:
            elapsed_str = f"{int(elapsed_s // 60)}m{int(elapsed_s % 60):02d}s"
        msg = (
            title + "\n\n"
            + _esc(f"Successes: {n_success}\n")
            + _esc(f"Failures: {n_failed}\n")
            + _esc(f"Elapsed: {elapsed_str}\n\n")
            + _esc("Finished:\n") + _esc(_fmt_time_dual())
        )
        self._broadcast(msg)

    def shutdown(self):
        self._stop_event.set()


def notifier() -> TelegramNotifier:
    return TelegramNotifier()
