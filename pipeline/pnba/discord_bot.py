"""Discord bot での配信（任意）。記事を1本ずつ投稿し、付いた 👍/👎 を次の実行のときに取り込む。

常時起動のサーバーは使わず、GitHub Actions の実行中に REST API を呼ぶだけ。
"""
import time
import urllib.parse

import requests

from . import config, db
from .log import log

API = "https://discord.com/api/v10"
UP, DOWN = "👍", "👎"
MAX_PAGES = 5  # 👍/👎 を探しにさかのぼる範囲（1ページ100件）


class DiscordError(RuntimeError):
    pass


def enabled() -> bool:
    return bool(config.DISCORD_BOT_TOKEN and config.DISCORD_CHANNEL_ID)


def _call(method, path, retries=5, **kw):
    for attempt in range(retries + 1):
        r = requests.request(method, API + path, timeout=15,
                             headers={"Authorization": f"Bot {config.DISCORD_BOT_TOKEN}"}, **kw)
        if r.status_code == 429 and attempt < retries:
            time.sleep(min(float(r.json().get("retry_after", 1)), 60) + 0.1)
            continue
        if not r.ok:
            raise DiscordError(f"Discord API エラー {r.status_code}: {r.text[:200]}")
        return r.json() if r.content else None


def _messages(path=""):
    return f"/channels/{config.DISCORD_CHANNEL_ID}/messages{path}"


def build_embed(a):
    parts = [a.get("facts") or ""]
    if a.get("why_me"):
        parts.append(f"**あなたへの関係** {a['why_me']}")
    if a.get("action"):
        parts.append(f"**できること** {a['action']}")
    if a.get("deadline"):
        parts.append(f"**期限** {a['deadline']}")
    source = a.get("publisher") or a.get("source")
    embed = {
        "title": (("⭐ " if a.get("top") else "") + (a.get("headline") or a["title"]))[:256],
        "description": "\n\n".join(p for p in parts if p)[:4000],
        "footer": {"text": " / ".join(x for x in (a.get("category"), source) if x)[:2000]},
    }
    if a["url"].startswith(("http://", "https://")):
        embed["url"] = a["url"]
    return embed


def post_pending(day) -> int:
    """その日の記事のうち、まだ Discord に出していないものを投稿する。失敗しても配信全体は止めない。"""
    if not enabled():
        return 0
    sent = 0
    try:
        for a in db.discord_pending(day):
            m = _call("POST", _messages(), json={"embeds": [build_embed(a)], "allowed_mentions": {"parse": []}})
            db.set_discord_message(a["id"], m["id"])
            sent += 1
            for emoji in (UP, DOWN):
                _call("PUT", _messages(f"/{m['id']}/reactions/{urllib.parse.quote(emoji)}/@me"))
    except (requests.RequestException, DiscordError) as e:
        log(f"[discord] 投稿失敗（{sent}本は投稿済み。残りは同じ日の次の実行で送る）: {str(e)[:300]}")
    else:
        log(f"[discord] {sent}本を投稿")
    return sent


def read_reaction(message) -> str:
    """bot 自身の分を除いた 👍/👎。両方付いているときは判断できないので空。"""
    n = {UP: 0, DOWN: 0}
    for r in message.get("reactions") or []:
        name = r["emoji"].get("name") or ""
        for e in n:
            if name.startswith(e):  # 肌の色つきの絵文字も数える
                n[e] += r["count"] - (1 if r.get("me") else 0)
    if bool(n[UP]) == bool(n[DOWN]):
        return ""
    return "up" if n[UP] else "down"


def sync_feedback() -> int:
    """投稿に付いた 👍/👎 を DB に入れる。前回から変わったものだけ反映し、Web で付けた分を上書きしない。"""
    if not enabled():
        return 0
    changed = 0
    try:
        waiting = {a["discord_message_id"]: a for a in db.discord_posted()}
        before = None
        for _ in range(MAX_PAGES):
            if not waiting:
                break
            page = _call("GET", _messages(), params={"limit": 100, **({"before": before} if before else {})})
            for m in page:
                a = waiting.pop(m["id"], None)
                value = read_reaction(m) if a else ""
                if a and value != a["discord_feedback"]:
                    db.set_discord_feedback(a["id"], value)
                    changed += 1
            if len(page) < 100:
                break
            before = page[-1]["id"]
    except (requests.RequestException, DiscordError) as e:
        log(f"[discord] 👍/👎 の取り込み失敗: {str(e)[:300]}")
    else:
        log(f"[discord] 👍/👎 を{changed}件取り込み")
    return changed
