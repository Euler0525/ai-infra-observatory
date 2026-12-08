"""Collect public first-party feeds; preserve history and report per-source failures."""
import concurrent.futures
import hashlib
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TOPICS = {
    "推理与服务": r"inferen|serving|decod|kv.?cache|vllm|sglang|speculat|quantiz|pagedattention|moe|mixture.of.experts",
    "分布式训练": r"train|parallel|checkpoint|optimizer|megatron|deepspeed|shard|zero|all.?reduce|reinforcement",
    "编译器与算子": r"compil|kernel|triton|tvm|mlir|cuda|operator|flashattention|attention|fusion",
    "集群与网络": r"cluster|schedul|rdma|network|nccl|communicat|storage|nvme|distribut|collective|data.center",
    "硬件架构": r"gpu|tpu|accelerator|hardware|fpga|asic|microarch|rubin|blackwell|memory.bandwidth",
}
AI_TERMS = re.compile(r"\b(?:ai|ml|llm|gpu|tpu|dnn|moe)\b|neural|learning|transformer|inferen|language.model|deepseek|pytorch|vllm|sglang|tensor", re.I)
INFRA_TERMS = re.compile(r"\b(?:gpu|cpu|tpu|fpga|asic|cuda|rdma|nccl|hbm)\b|serving|parallel|distribut|compil|kernel|quantiz|cache|throughput|latency|accelerat|offload|speculat|pruning|sparsity|memory.efficient|memory.bandwidth|communication|data.center|hardware|low.precision|(?:efficient|fast|scalab|compress).{0,60}(?:train|infer|model|attention)|(?:train|infer|model|attention).{0,60}(?:efficien|speed|scalab|compress)", re.I)
USER_AGENT = "AIInfraObservatory/1.0 (+https://github.com/Euler0525/ai-infra-observatory)"


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fetch(url, token=False):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, application/atom+xml, application/rss+xml, text/html"}
    if token and os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    for attempt in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=25) as response:
                if response.status != 200:
                    raise ValueError(f"Unexpected HTTP {response.status}")
                return response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError):
            if attempt:
                raise
            time.sleep(2)


def clean(text):
    text = re.sub(r"<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>", "", str(text), flags=re.S | re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"[*#`]", "", text)).strip()


def canonical(url):
    u = urllib.parse.urlsplit(url)
    if u.scheme not in {"https", "http"}:
        raise ValueError("Source URL must be HTTP(S)")
    query = urllib.parse.urlencode([(k, v) for k, v in urllib.parse.parse_qsl(u.query) if not k.startswith("utm_")])
    path = u.path.rstrip("/")
    if "arxiv.org" in u.netloc:
        path = re.sub(r"v\d+$", "", path.replace("/pdf/", "/abs/"))
    return urllib.parse.urlunsplit(("https", u.netloc.lower().removeprefix("www."), path, query, ""))


def date_string(value):
    if not value:
        return None
    if re.fullmatch(r"\d{4}", value):
        return value
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        try:
            return parsedate_to_datetime(value).date().isoformat()
        except (ValueError, TypeError):
            return None


def classify(text):
    return [name for name, pattern in TOPICS.items() if re.search(pattern, text, re.I)]


def make_article(source, title, url, published, summary="", topics=None):
    title, summary = clean(title), clean(summary)
    tags = topics or classify(title + " " + summary)
    text = title + " " + summary
    if not tags or (not source.get("infraOnly") and (not AI_TERMS.search(text) or not INFRA_TERMS.search(text))):
        return None
    date = date_string(published)
    if not date or date[:10] > datetime.now(timezone.utc).date().isoformat():
        return None
    if int(date[:4]) < datetime.now(timezone.utc).year - 1:
        return None
    canonical_url = canonical(url)
    return {"id": hashlib.sha256(canonical_url.encode()).hexdigest()[:16], "title": title,
            "url": url, "publishedAt": date, "datePrecision": "year" if len(date) == 4 else "day",
            "discoveredAt": utc_now(), "source": source["name"], "sourceId": source["id"],
            "type": source.get("type", "paper"), "topics": tags[:3],
            "summary": summary[:450] if summary else "新收录的研究条目。请查看原始论文，了解方法、实验设置与适用条件。",
            "summaryOrigin": "source_excerpt" if summary else "metadata"}


def feed_articles(source):
    root = ET.fromstring(fetch(source["feed"]))
    if root.tag.split("}")[-1] not in {"rss", "feed", "RDF"}:
        raise ValueError("Response is not an RSS/Atom feed")
    items = root.findall(".//item") or root.findall("{http://www.w3.org/2005/Atom}entry") or root.findall(".//{http://purl.org/rss/1.0/}item")
    out = []
    for item in items:
        values = {c.tag.split("}")[-1]: c.text or "" for c in item}
        url = values.get("link", "")
        for link in item.findall("{http://www.w3.org/2005/Atom}link"):
            if link.get("rel", "alternate") == "alternate":
                url = link.get("href", "")
        published = values.get("published") or values.get("pubDate") or values.get("date") or values.get("updated")
        summary = values.get("summary") or values.get("description") or values.get("content", "")
        # arXiv's RSS announcements can carry HTML metadata before the abstract.
        summary = re.sub(r"arXiv:.*?Abstract:", "", clean(summary), flags=re.S)
        if url:
            article = make_article(source, values.get("title", ""), url, published, summary)
            if article:
                out.append(article)
    return out


def release_articles(source):
    releases = json.loads(fetch(f"https://api.github.com/repos/{source['repo']}/releases?per_page=15", token=True))
    if not isinstance(releases, list):
        raise ValueError("GitHub response is not a release list")
    return [a for r in releases if not r["draft"] and not r["prerelease"]
            if (a := make_article(source, f"{source['name']} · {r['name'] or r['tag_name']}", r["html_url"],
                                  r["published_at"], r.get("body", ""), topics=source.get("topics")))]


class PageMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta, self.links, self.anchors = {}, [], []
        self.current_link, self.link_text = None, []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            self.meta[attrs.get("property", attrs.get("name", ""))] = attrs.get("content", "")
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])
            self.current_link, self.link_text = attrs['href'], []

    def handle_data(self, data):
        if self.current_link is not None:
            self.link_text.append(data)

    def handle_endtag(self, tag):
        if tag == 'a' and self.current_link is not None:
            self.anchors.append((self.current_link, clean(' '.join(self.link_text))))
            self.current_link = None


def blog_articles(source):
    parser = PageMetadata()
    parser.feed(fetch(source["url"]))
    urls = sorted({urllib.parse.urljoin(source["url"], url) for url in parser.links
                   if re.search(source["linkPattern"], url)}, reverse=True)[:8]
    if not urls:
        raise ValueError("No dated blog links found; source layout may have changed")
    out = []
    for url in urls:
        p = PageMetadata()
        p.feed(fetch(url))
        date = p.meta.get("article:published_time") or re.search(r"\d{4}-\d{2}-\d{2}", url).group()
        a = make_article(source, p.meta.get("og:title", url.rsplit("/", 1)[-1]), url, date,
                         p.meta.get("description") or p.meta.get("og:description", ""))
        if a:
            out.append(a)
    return out


def crossref_articles(source):
    query = urllib.parse.urlencode({"query.container-title": source["crossref"], "rows": 100,
                                   "filter": f"from-pub-date:{datetime.now(timezone.utc).year - 1}-01-01,type:proceedings-article",
                                   })
    records = json.loads(fetch("https://api.crossref.org/works?" + query))["message"]["items"]
    out = []
    for record in records:
        container = " ".join(record.get("container-title", [])).lower()
        if not any(name.lower() in container for name in source["venueAliases"]):
            continue
        parts = (record.get("published") or record.get("issued", {})).get("date-parts", [[]])[0]
        if not parts:
            continue
        date = "-".join(str(p).zfill(2) for p in parts) if len(parts) == 3 else str(parts[0])
        a = make_article(source, " ".join(record.get("title", [])), record["URL"], date, record.get("abstract", ""))
        if a:
            out.append(a)
    return out


def dblp_articles(source):
    year = datetime.now(timezone.utc).year
    if source.get('proceedingsTemplate'):
        try:
            url = source['proceedingsTemplate'].format(year=year, yy=str(year)[-2:])
            page = PageMetadata()
            page.feed(fetch(url))
            out = []
            for href, title in page.anchors:
                if re.search(source['paperPattern'], href) and len(title) > 15:
                    article = make_article(source, title, urllib.parse.urljoin(url, href), str(year))
                    if article:
                        out.append(article)
            if out:
                return out, 'Official proceedings'
        except (ValueError, urllib.error.URLError, TimeoutError):
            pass
    q = urllib.parse.urlencode({"q": f"stream:streams/conf/{source['key']}: year:{year}:", "h": 1000, "format": "json"})
    try:
        response = json.loads(fetch("https://dblp.org/search/publ/api?" + q))
        hits = response["result"]["hits"].get("hit", [])
        out = []
        for hit in hits:
            info = hit["info"]
            if info.get("type") != "Conference and Workshop Papers":
                continue
            ee = info.get("ee", info["url"])
            if isinstance(ee, list):
                ee = ee[0]
            a = make_article(source, info["title"], ee, info["year"])
            if a:
                a["indexUrl"] = info["url"]
                out.append(a)
        if out:
            return out, "DBLP"
        return crossref_articles(source), "Crossref fallback"
    except (ValueError, KeyError, urllib.error.URLError, TimeoutError):
        return crossref_articles(source), "Crossref fallback"


def collect_source(source):
    try:
        method = source["kind"]
        if method == "dblp":
            articles, method = dblp_articles(source)
        else:
            articles = {"feed": feed_articles, "release": release_articles, "blog": blog_articles}[method](source)
        return articles, {"id": source["id"], "status": "ok", "count": len(articles), "method": method, "checkedAt": utc_now()}
    except (ValueError, KeyError, urllib.error.URLError, TimeoutError, ET.ParseError, OSError) as error:
        # Do not log response bodies or request headers, which may carry secrets.
        return [], {"id": source["id"], "status": "error", "count": 0, "error": type(error).__name__, "checkedAt": utc_now()}


def merge_articles(existing, incoming):
    merged = {canonical(a["url"]): a for a in existing}
    for article in incoming:
        key = canonical(article["url"])
        old = merged.get(key)
        if old:
            article["id"], article["discoveredAt"] = old["id"], old["discoveredAt"]
            # Human-checked Chinese summaries take precedence over future raw excerpts.
            if old.get("curated"):
                continue
        merged[key] = article
    return sorted(merged.values(), key=lambda a: (a["publishedAt"], a["discoveredAt"]), reverse=True)


def main():
    sources = read_json(DATA / "sources.json", [])
    old = read_json(DATA / "feed.json", {"articles": []})
    incoming, health = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for articles, status in pool.map(collect_source, sources):
            incoming.extend(articles)
            health.append(status)
            print(f"{status['id']}: {status['status']} ({status['count']})", flush=True)
    success = sum(s["status"] == "ok" for s in health)
    result = {"updatedAt": utc_now() if success else old.get("updatedAt"), "attemptedAt": utc_now(), "lastSuccessfulAt": utc_now() if success else old.get("lastSuccessfulAt"),
              "health": health, "articles": merge_articles(old["articles"], incoming)}
    write_json(DATA / "feed.json", result)
    print(f"Collected {len(incoming)} entries; {success}/{len(sources)} sources available; {len(result['articles'])} total.")
    if not success:
        raise SystemExit("No sources available; historical records preserved. Check the source health report.")


if __name__ == "__main__":
    main()
