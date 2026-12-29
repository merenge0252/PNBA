"""Discord bot での配信（任意）。記事を1本ずつ投稿し、付いた 👍/👎 を次の実行のときに取り込む。

常時起動のサーバーは使わず、GitHub Actions の実行中に REST API を呼ぶだけ。
DB が無いときは、チャンネルの投稿そのものを配信履歴と 👍/👎 の記録として使う（history）。
"""
import datetime
import re
import time
import urllib.parse

import requests

from . import config, db
from .log import log

STAR = "⭐ "
API = "https://discord.com/api/v10"
UP, DOWN = "👍", "👎"
MAX_PAGES = 5  # 👍/👎 を探しにさかのぼる範囲（1ページ100件）


class DiscordError(RuntimeError):
    pass


def enabled() -> bool:
    return bool(config.DISCORD_BOT_TOKEN and config.DISCORD_CHANNEL_ID)


def _call(method, path, retries=5, **kw):
    for attempt in range(retries + 1):
        try:
            r = requests.request(method, API + path, timeout=15,
                                 headers={"Authorization": f"Bot {config.DISCORD_BOT_TOKEN}"}, **kw)
        except requests.RequestException as e:
            raise DiscordError(f"Discord に接続できません: {e}")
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
        "title": ((STAR if a.get("top") else "") + (a.get("headline") or a["title"]))[:256],
        "description": "\n\n".join(p for p in parts if p)[:4000],
        "footer": {"text": (a.get("category") or "ニュース")[:2000] + (f" · {a['position']}" if a.get("position") else "")},
    }
    if source:
        embed["author"] = {"name": source[:256]}
        if a.get("gnews_url"):  # 元の Google ニュースのリンク。DB なしのとき配信済みの判定にも使う
            embed["author"]["url"] = a["gnews_url"]
    if a["url"].startswith(("http://", "https://")):
        embed["url"] = a["url"]
    return embed


def _post(a) -> str:
    m = _call("POST", _messages(), json={"embeds": [build_embed(a)], "allowed_mentions": {"parse": []}})
    return m["id"]


def _add_buttons(message_id) -> None:
    """👍/👎 を付ける。付けられなくても記事は届いているので、配信は続ける。"""
    try:
        for emoji in (UP, DOWN):
            _call("PUT", _messages(f"/{message_id}/reactions/{urllib.parse.quote(emoji)}/@me"))
    except DiscordError as e:
        log(f"[discord] 👍/👎 を付けられません（配信は続ける）: {str(e)[:300]}")


def post_all(picks) -> None:
    """全部投稿する。失敗したら例外（DB なしのとき用）。何本目かをフッターに残し、途中で止まったことを次の実行で分かるようにする。"""
    for i, a in enumerate(picks, 1):
        _add_buttons(_post({**a, "position": f"{i}/{len(picks)}"}))
    log(f"[discord] {len(picks)}本を投稿")


def _pages():
    """チャンネルの投稿を新しい順に1ページずつ返す。"""
    before = None
    for _ in range(MAX_PAGES):
        page = _call("GET", _messages(), params={"limit": 100, **({"before": before} if before else {})})
        yield page
        if len(page) < 100:
            return
        before = page[-1]["id"]


def _remaining(embed) -> int:
    """フッターの「何本目/全体」から、この投稿のあとに残っていた本数。書いていなければ 0。"""
    m = re.search(r" · (\d+)/(\d+)$", (embed.get("footer") or {}).get("text") or "")
    return max(0, int(m.group(2)) - int(m.group(1))) if m else 0


def history():
    """この bot が過去に投稿した記事を新しい順に返す: {day, urls, headline, feedback, remaining}。"""
    me = _call("GET", "/users/@me")["id"]
    out = []
    for page in _pages():
        for m in page:
            if m["author"]["id"] != me or not m.get("embeds"):
                continue
            e = m["embeds"][0]
            urls = {u for u in (e.get("url"), (e.get("author") or {}).get("url")) if u}
            day = datetime.datetime.fromisoformat(m["timestamp"]).astimezone(config.TZ).date().isoformat()
            out.append({"day": day, "urls": urls, "headline": (e.get("title") or "").removeprefix(STAR),
                        "feedback": read_reaction(m), "remaining": _remaining(e)})
    return out


def post_pending(day) -> int:
    """その日の記事のうち、まだ Discord に出していないものを投稿する。失敗しても配信全体は止めない。"""
    if not enabled():
        return 0
    sent = 0
    try:
        for a in db.discord_pending(day):
            mid = _post(a)
            db.set_discord_message(a["id"], mid)
            sent += 1
            _add_buttons(mid)
    except DiscordError as e:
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
        for page in _pages() if waiting else ():
            for m in page:
                a = waiting.pop(m["id"], None)
                value = read_reaction(m) if a else ""
                if a and value != a["discord_feedback"]:
                    db.set_discord_feedback(a["id"], value)
                    changed += 1
            if not waiting:
                break
    except DiscordError as e:
        log(f"[discord] 👍/👎 の取り込み失敗: {str(e)[:300]}")
    else:
        log(f"[discord] 👍/👎 を{changed}件取り込み")
    return changed
