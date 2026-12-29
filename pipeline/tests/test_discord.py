import datetime
import json
import re
from urllib.parse import unquote

import pytest

from test_core import _fake_pipeline


class Resp:
    def __init__(self, status, data):
        self.status_code, self.data, self.ok = status, data, status < 400
        self.text = json.dumps(data)
        self.content = b"" if data is None else self.text.encode()

    def json(self):
        return self.data


class FakeDiscord:
    """Discord の REST API の代わり。メッセージとリアクションを覚える。"""

    def __init__(self):
        self.messages, self.fail_after, self.rate_limit_once = [], None, False

    def request(self, method, url, headers=None, json=None, params=None, timeout=None):
        assert headers["Authorization"] == "Bot tok"
        if url.endswith("/users/@me"):
            return Resp(200, {"id": "7"})
        assert "/channels/42/messages" in url
        if self.rate_limit_once:
            self.rate_limit_once = False
            return Resp(429, {"retry_after": 0})
        if method == "POST":
            if self.fail_after is not None and len(self.messages) >= self.fail_after:
                return Resp(500, {"message": "down"})
            self.messages.append({"id": str(1000 + len(self.messages)), "embeds": json["embeds"], "reactions": [],
                                  "author": {"id": "7"},
                                  "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat()})
            return Resp(200, self.messages[-1])
        if method == "PUT":
            mid, emoji = re.search(r"/messages/(\d+)/reactions/([^/]+)/@me", url).groups()
            m = next(m for m in self.messages if m["id"] == mid)
            m["reactions"].append({"emoji": {"name": unquote(emoji)}, "count": 1, "me": True})
            return Resp(204, None)
        ms = [m for m in reversed(self.messages) if int(m["id"]) < int(params.get("before", 10 ** 9))]
        return Resp(200, ms[:params["limit"]])

    def press(self, i, emoji):
        next(r for r in self.messages[i]["reactions"] if r["emoji"]["name"] == emoji)["count"] += 1

    def titles(self):
        return [m["embeds"][0]["title"] for m in self.messages]


@pytest.fixture()
def fake(env, monkeypatch):
    from pnba import config, discord_bot
    monkeypatch.setattr(config, "DISCORD_BOT_TOKEN", "tok")
    monkeypatch.setattr(config, "DISCORD_CHANNEL_ID", "42")
    f = FakeDiscord()
    monkeypatch.setattr(discord_bot.requests, "request", f.request)
    return f


def test_embed(env):
    from pnba.discord_bot import build_embed
    e = build_embed({"url": "https://e.com/1", "title": "t", "headline": "h", "facts": "f", "why_me": "w",
                     "action": "", "deadline": "2026-12-31", "category": "AI", "publisher": "p", "top": True})
    assert e["title"] == "⭐ h" and e["url"] == "https://e.com/1" and e["footer"]["text"] == "AI" and e["author"] == {"name": "p"}
    assert "w" in e["description"] and "2026-12-31" in e["description"] and "できること" not in e["description"]
    assert "url" not in build_embed({"url": "javascript:x", "title": "t"})


def test_read_reaction(env):
    from pnba.discord_bot import read_reaction

    def msg(up, down):
        return {"reactions": [{"emoji": {"name": "👍"}, "count": up, "me": True},
                              {"emoji": {"name": "👎"}, "count": down, "me": True}]}
    assert [read_reaction(m) for m in (msg(1, 1), msg(2, 1), msg(1, 2), msg(2, 2), {})] == ["", "up", "down", "", ""]


def test_disabled_without_token(env):
    from pnba import discord_bot
    assert not discord_bot.enabled()
    assert discord_bot.post_pending("2026-12-01") == 0 and discord_bot.sync_feedback() == 0


def test_post_and_feedback_roundtrip(dbenv, fake, monkeypatch):
    from pnba import db, discord_bot, pipeline
    calls = _fake_pipeline(monkeypatch, ["https://e.com/0", "https://e.com/3"])
    fake.rate_limit_once = True
    pipeline.run()
    assert fake.titles() == ["⭐ H0", "H3"]
    fake.press(0, "👍")
    fake.press(1, "👎")
    pipeline.run()
    ups, downs = calls[-1].split("過去に 👍 した記事")[1].split("過去に 👎 した記事")
    assert "H0" in ups and "H3" not in ups and "H3" in downs.split("候補記事")[0]
    # Web で変えた値は、Discord 側が変わらない限りそのまま
    aid = next(a["id"] for a in db.articles_for_day(db.today()) if a["headline"] == "H0")
    db.set_feedback(aid, "down")
    discord_bot.sync_feedback()
    assert next(a for a in db.articles_for_day(db.today()) if a["id"] == aid)["feedback"] == "down"


def test_unsent_articles_are_sent_by_second_schedule(dbenv, fake, monkeypatch):
    from pnba import db, pipeline
    _fake_pipeline(monkeypatch, ["https://e.com/0", "https://e.com/3"])
    fake.fail_after = 1
    pipeline.run(trigger="schedule")
    assert len(fake.messages) == 1 and db.succeeded_on(db.today())
    fake.fail_after = None
    assert pipeline.run(trigger="schedule") is None
    assert fake.titles() == ["⭐ H0", "H3"]


def test_interests_env_wins(dbenv, monkeypatch):
    from pnba import config, pipeline
    calls = _fake_pipeline(monkeypatch, ["https://e.com/0"])
    monkeypatch.setattr(config, "INTERESTS", "盆栽の話")
    pipeline.run()
    assert "盆栽の話" in calls[0]


# ---------- DB なし（Discord 専用） ----------

@pytest.fixture()
def nodb(fake, monkeypatch):
    from pnba import config, db
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(db.psycopg, "connect", lambda *a, **k: pytest.fail("DB に接続した"))
    return fake


def test_nodb_run_dedupes_and_learns(nodb, monkeypatch):
    from pnba import pipeline
    calls = _fake_pipeline(monkeypatch, ["https://e.com/0", "https://e.com/3"])
    pipeline.run(trigger="schedule")
    assert nodb.titles() == ["⭐ H0", "H3"]
    assert pipeline.run(trigger="schedule") is None  # 今日の分は済んでいる
    nodb.press(0, "👍")
    nodb.press(1, "👎")
    nodb.messages.append({"id": "5000", "author": {"id": "99"}, "embeds": [], "reactions": [],
                          "timestamp": "2026-01-01T00:00:00+00:00"})  # 人の投稿は無視する
    pipeline.run()
    assert "https://e.com/0" not in calls[-2] and "https://e.com/1" in calls[-2]
    ups, downs = calls[-1].split("過去に 👍 した記事")[1].split("過去に 👎 した記事")
    assert "H0" in ups and "⭐" not in ups and "H3" in downs.split("候補記事")[0]


def test_nodb_yesterday_does_not_block_schedule(nodb, monkeypatch):
    from pnba import pipeline
    _fake_pipeline(monkeypatch, ["https://e.com/0"])
    pipeline.run()
    nodb.messages[0]["timestamp"] = "2026-01-01T00:00:00+00:00"
    assert pipeline.run(trigger="schedule") is not None


def test_nodb_google_news_dedupe(nodb, monkeypatch):
    from pnba import pipeline
    calls = _fake_pipeline(monkeypatch, ["https://real.example/0"])
    real = {"https://e.com/0": "https://real.example/0", "https://e.com/1": "https://real.example/0"}
    monkeypatch.setattr(pipeline, "fetch_body", lambda a: {
        **a, "body": "本文", **({"url": real[a["url"]], "gnews_url": a["url"]} if a["url"] in real else {})})
    pipeline.run()
    assert len(nodb.messages) == 1
    pipeline.run()
    sent = nodb.messages[0]["embeds"][0]["author"]["url"]
    assert f'"{sent}"' not in calls[-2]           # Google ニュースの URL で除く
    assert "real.example" not in calls[-1]        # 別リンクでも、元記事が同じなら除く


def test_nodb_history_reads_older_pages(nodb):
    from pnba import discord_bot
    for i in range(150):
        discord_bot._post({"url": f"https://e.com/{i}", "title": f"t{i}"})
    assert len(discord_bot.history()) == 150


def test_nodb_post_failure_is_error(nodb, monkeypatch):
    from pnba import discord_bot, pipeline
    _fake_pipeline(monkeypatch, ["https://e.com/0"])
    nodb.fail_after = 0
    with pytest.raises(discord_bot.DiscordError):
        pipeline.run()


def test_nodb_per_day(nodb, monkeypatch):
    from pnba import config, pipeline
    _fake_pipeline(monkeypatch, ["https://e.com/0", "https://e.com/3"])
    monkeypatch.setattr(config, "PER_DAY", 1)
    assert len(pipeline.run()) == 1


def test_nodb_second_schedule_sends_the_rest(nodb, monkeypatch):
    from pnba import discord_bot, pipeline
    _fake_pipeline(monkeypatch, ["https://e.com/0", "https://e.com/3"])
    nodb.fail_after = 1
    with pytest.raises(discord_bot.DiscordError):
        pipeline.run(trigger="schedule")
    assert nodb.titles() == ["⭐ H0"]
    nodb.fail_after = None
    assert len(pipeline.run(trigger="schedule")) == 1
    assert nodb.titles() == ["⭐ H0", "H3"]
    assert pipeline.run(trigger="schedule") is None


def test_nodb_reaction_failure_does_not_stop_posts(nodb, monkeypatch):
    from pnba import discord_bot, pipeline
    _fake_pipeline(monkeypatch, ["https://e.com/0", "https://e.com/3"])
    ok = nodb.request
    monkeypatch.setattr(discord_bot.requests, "request", lambda method, *a, **k: (
        Resp(403, {"message": "Missing Permissions"}) if method == "PUT" else ok(method, *a, **k)))
    pipeline.run()
    assert nodb.titles() == ["⭐ H0", "H3"]


def test_missing_one_discord_setting_is_named(env, monkeypatch):
    from pnba import config, db
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "DISCORD_BOT_TOKEN", "tok")
    with pytest.raises(db.DBError, match="PNBA_DISCORD_CHANNEL_ID"):
        db.init()


@pytest.mark.parametrize("charset", ["utf-8", "shift_jis"])
def test_body_without_charset_header(env, monkeypatch, charset):
    from pnba import fetch
    text = "新幹線の運賃が来年四月から改定される。対象は東京と新大阪の間で、値上げ幅は平均で三パーセントになる。" * 5
    html = f'<html><head><meta charset="{charset}"></head><body><article><p>{text}</p></article></body></html>'
    r = fetch.requests.Response()
    r.status_code, r._content, r.encoding = 200, html.encode(charset), "ISO-8859-1"
    r.headers["Content-Type"] = "text/html"
    monkeypatch.setattr(fetch.requests, "get", lambda *a, **k: r)
    assert "新幹線の運賃" in fetch.fetch_body({"url": "https://e.com/1"})["body"]
