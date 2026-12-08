"""Build the GitHub Pages artifact and an RSS feed without dependencies."""
import json
import hashlib
import os
import shutil
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    dist = ROOT / "dist"
    if dist.exists():
        shutil.rmtree(dist)
    shutil.copytree(ROOT / "site", dist)
    shutil.copytree(ROOT / "data", dist / "data")
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    config["brevoFormUrl"] = os.environ.get("BREVO_FORM_URL") or config.get("brevoFormUrl", "")
    config["siteUrl"] = (os.environ.get("PUBLIC_SITE_URL") or config["siteUrl"]).rstrip("/") + "/"
    (dist / "config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    # Version both assets and JSON URLs so each daily deployment has fresh data,
    # even when a browser/CDN still has yesterday's asset cache.
    fingerprint = hashlib.sha256(b''.join((dist / p).read_bytes() for p in ['app.js', 'style.css', 'data/feed.json', 'config.json'])).hexdigest()[:12]
    app = dist / 'app.js'
    app.write_text(app.read_text(encoding='utf-8').replace('fetch(url)', f'fetch(url + "?v={fingerprint}", {{cache:"no-cache"}})'), encoding='utf-8')
    app.rename(dist / f'app.{fingerprint}.js')
    (dist / 'style.css').rename(dist / f'style.{fingerprint}.css')
    index = dist / 'index.html'
    index.write_text(index.read_text(encoding='utf-8').replace('src="app.js"', f'src="app.{fingerprint}.js"').replace('href="style.css"', f'href="style.{fingerprint}.css"'), encoding='utf-8')
    (dist / ".nojekyll").touch()
    data = json.loads((ROOT / "data/feed.json").read_text(encoding="utf-8"))
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    for key, value in {"title": "AI Infra 观测站", "link": config["siteUrl"], "description": "AI 基础设施研究与工程动态", "language": "zh-cn"}.items():
        ET.SubElement(channel, key).text = value
    for article in data["articles"][:100]:
        item = ET.SubElement(channel, "item")
        for key, value in {"title": article["title"], "link": article["url"], "description": article["summary"]}.items():
            ET.SubElement(item, key).text = value
        ET.SubElement(item, "guid", isPermaLink="false").text = article["id"]
        if len(article["publishedAt"]) >= 10:
            dt = datetime.fromisoformat(article["publishedAt"][:10]).replace(tzinfo=timezone.utc)
            ET.SubElement(item, "pubDate").text = format_datetime(dt)
        for topic in article["topics"]:
            ET.SubElement(item, "category").text = topic
    ET.ElementTree(rss).write(dist / "feed.xml", encoding="utf-8", xml_declaration=True)
    print(f"Built {len(data['articles'])} articles, static site and RSS → dist/")


if __name__ == "__main__":
    build()
