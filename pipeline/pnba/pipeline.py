"""収集 → 選定 → 保存 → 通知 の1回分。"""
from concurrent.futures import ThreadPoolExecutor

from . import config, curate, db, discord_bot, notify, settings
from .collect import collect
from .fetch import fetch_body
from .log import log


def select(arts, ctx, sources, per_day, seen=()):
    """収集した記事から配信する記事を選ぶ。seen は、元記事の URL に戻したあとでもう一度配信済みを除くため。"""
    cands = curate.shortlist(arts, ctx, sources)
    log(f"[run] 候補 {len(cands)}本")
    if not cands:
        return []
    with ThreadPoolExecutor(8) as pool:
        cands = [a for a in pool.map(fetch_body, cands) if a["url"] not in seen]
    log(f"[run] 本文あり {sum(bool(a.get('body')) for a in cands)}本")
    return curate.finalize(cands, ctx, sources, per_day) if cands else []


def run_without_db(trigger="manual", dry_run=False):
    """DB なし（Discord 専用）の1回分。配信履歴と 👍/👎 はチャンネルの投稿から読む。"""
    past = discord_bot.history() if discord_bot.enabled() else []
    s = settings.defaults()
    per_day = config.PER_DAY or s["per_day"]
    latest = next((p for p in past if p["day"] == db.today()), None)
    if trigger == "schedule" and latest:
        if not latest["remaining"]:
            log("[run] 今日の分は配信済み")
            return None
        per_day = latest["remaining"]  # 前の実行が途中で止まったので、残りの本数だけ送る
        log(f"[run] 前の実行で送れなかった {per_day}本を選び直す")
    seen = {u for p in past for u in p["urls"]}
    arts = [a for a in collect(s["sources"]) if a["url"] not in seen]
    log(f"[run] 収集 {len(arts)}件（配信済みを除く）")
    if not arts:
        return []
    ups, downs = ([p["headline"] for p in past if p["feedback"] == v][:15] for v in ("up", "down"))
    ctx = curate.user_context(config.INTERESTS or s["interests"], (ups, downs))
    picks = select(arts, ctx, s["sources"], per_day, seen)
    if not dry_run:
        discord_bot.post_all(picks)
    log(f"[run] 配信 {len(picks)}本")
    return picks


def run(trigger="manual", dry_run=False):
    """1回実行して、選んだ記事のリストを返す。

    trigger="schedule" のときは、自動配信が止められている日・今日の分がもう成功している日は何もせず None を返す。
    dry_run は保存も通知もしない。
    """
    if not config.DATABASE_URL and (discord_bot.enabled() or dry_run):
        return run_without_db(trigger, dry_run)
    day = db.today()
    if not dry_run:
        db.init()
        settings.seed()
        db.mark_stale_runs()
        if trigger == "schedule":
            if not settings.get("schedule_enabled"):
                log("[run] 自動配信は止められています")
                return None
            if db.succeeded_on(day):
                log("[run] 今日の分は配信済み")
                discord_bot.post_pending(day)  # 前の実行で送れなかった分だけ
                return None
    run_id = None if dry_run else db.start_run(day, trigger)
    collected = 0
    try:
        s = settings.load()
        seen = db.seen_urls()
        arts = [a for a in collect(s["sources"]) if a["url"] not in seen]
        collected = len(arts)
        log(f"[run] 収集 {collected}件（配信済みを除く）")
        if not arts:
            if run_id:
                db.finish_run(run_id, "empty", 0, 0, "新しい記事がありません")
            return []
        if not dry_run:
            discord_bot.sync_feedback()
        ctx = curate.user_context(config.INTERESTS or s["interests"])
        picks = select(arts, ctx, s["sources"], config.PER_DAY or int(s["per_day"]), seen)
        if dry_run:
            return picks
        db.save_articles(picks, day)
        db.mark_seen(u for p in picks for u in (p["url"], p.get("gnews_url")))
        if discord_bot.enabled():
            discord_bot.post_pending(day)
        else:
            notify.send(picks, day, s["discord_webhook"])
        db.finish_run(run_id, "ok" if picks else "empty", collected, len(picks))
        log(f"[run] 配信 {len(picks)}本")
        return picks
    except Exception as e:
        log(f"[run] 失敗: {e}")
        if run_id:
            db.finish_run(run_id, "error", collected, 0, str(e))
        raise
