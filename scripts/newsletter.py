"""Brevo campaign delivery. Subscriber emails stay at Brevo, never in the repo."""
import argparse
import html
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CST = timezone(timedelta(hours=8))


def api(path, method="GET", payload=None):
    request = urllib.request.Request("https://api.brevo.com/v3/" + path, method=method,
                                   data=json.dumps(payload).encode() if payload is not None else None,
                                   headers={"api-key": os.environ["BREVO_API_KEY"], "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read()
        return json.loads(body) if body else {}


def select_articles(articles, date, observed_at=None):
    # Every edition covers the preceding 24 hours of discoveries, including delayed indexing.
    end = datetime.fromisoformat(observed_at) + timedelta(seconds=1) if observed_at else datetime.fromisoformat(date).replace(hour=9, tzinfo=CST)
    start = end - timedelta(days=1)
    return [a for a in articles if start <= datetime.fromisoformat(a["discoveredAt"].replace("Z", "+00:00")) < end][:25]


def render_email(articles, date, config):
    esc = html.escape
    body = "".join(f'<article style="padding:20px 0;border-bottom:1px solid #dce3de"><p style="font-size:12px;color:#61776a">{esc(a["source"])} · {esc(a["publishedAt"])} · {esc(" / ".join(a["topics"]))}</p><h2 style="font-size:18px"><a style="color:#205d48" href="{esc(a["url"], quote=True)}">{esc(a["title"])}</a></h2><p style="line-height:1.8">{esc(a["summary"])}</p></article>' for a in articles)
    if not body:
        body = '<p style="line-height:1.8">过去一个观测日没有新收录的相关动态。可以重读网站上长期置顶的里程碑研究。</p>'
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><body style="font-family:Arial,sans-serif;background:#f4f7f0;color:#193b2e;margin:0;padding:24px"><main style="max-width:640px;margin:auto;background:white;padding:32px"><p style="letter-spacing:2px;font-size:12px">INFRA OBSERVATORY</p><h1>AI Infra 日报 · {date}</h1><p>过去一个观测日新增 {len(articles)} 条 · 原始来源，持续积累</p>{body}<p style="margin-top:28px"><a href="{esc(config['siteUrl'], quote=True)}">浏览全部动态与里程碑研究</a></p><p style="font-size:12px;color:#758475;line-height:1.8">你收到这封邮件是因为你订阅了 AI Infra 观测站。<br><a href="{{{{ unsubscribe }}}}">取消订阅</a></p></main></body></html>'''


def deliver(date, content, list_id, sender):
    name = f"ai-infra-observatory-{date}"
    existing = None
    # Paginate so repeated runs stay idempotent even in a busy Brevo account.
    offset = 0
    while True:
        campaigns = api(f"emailCampaigns?limit=100&offset={offset}&sort=desc").get("campaigns", [])
        existing = next((c for c in campaigns if c.get("name") == name), None)
        if existing or len(campaigns) < 100:
            break
        offset += 100
    if existing and existing["status"] in {"sent", "queued", "scheduled"}:
        print(f"Edition {date} already submitted; not sending again.")
        return "duplicate"
    if existing and existing["status"] != "draft":
        raise ValueError("Existing campaign requires manual review; refusing duplicate delivery")
    campaign_id = existing["id"] if existing else api("emailCampaigns", "POST", {
        "name": name, "subject": f"AI Infra 日报 · {date}", "sender": {"email": sender, "name": "AI Infra 观测站"},
        "type": "classic", "htmlContent": content, "recipients": {"listIds": [int(list_id)]},
        "tag": "ai-infra-observatory", "mirrorActive": True})["id"]
    # Do not retry this POST blindly. A subsequent run checks Brevo's status first.
    api(f"emailCampaigns/{campaign_id}/sendNow", "POST")
    print(f"Edition {date} submitted to Brevo successfully.")
    return "sent"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--send", action="store_true", help="Send only when Brevo secrets are configured")
    parser.add_argument("--date", default=datetime.now(CST).date().isoformat())
    args = parser.parse_args()
    feed = json.loads((ROOT / "data/feed.json").read_text(encoding="utf-8"))
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    articles = select_articles(feed["articles"], args.date, feed["updatedAt"])
    content = render_email(articles, args.date, config)
    preview = ROOT / "work" / "newsletter.html"
    preview.parent.mkdir(exist_ok=True)
    preview.write_text(content, encoding="utf-8")
    print(f"Rendered edition {args.date}: {len(articles)} entries.")
    if not args.send:
        print("Preview only; no emails sent.")
        return
    missing = [k for k in ("BREVO_API_KEY", "BREVO_LIST_ID", "BREVO_SENDER_EMAIL") if not os.environ.get(k)]
    if missing:
        raise SystemExit("Missing GitHub Secrets: " + ", ".join(missing))
    deliver(args.date, content, os.environ["BREVO_LIST_ID"], os.environ["BREVO_SENDER_EMAIL"])


if __name__ == "__main__":
    main()
