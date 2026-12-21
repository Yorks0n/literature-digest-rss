#!/usr/bin/env python3
"""Build and optionally publish the daily literature digest RSS feed to GitHub Pages.

Strictly targets Yorks0n/literature-digest-rss (gh-pages branch) and explicitly refuses
to push to Yorks0n/zotwatch-feed.

Format verified against https://yorks0n.github.io/literature-digest-rss/feed.xml:
  - <item> per day:
    - <title>每日文献推荐 · YYYY-MM-DD</title>
    - <guid isPermaLink="false">urn:literature-digest:YYYY-MM-DD</guid>
    - <pubDate>DDD, DD MMM YYYY 08:31:00 +0800</pubDate>
    - <description> escaped full HTML digest page (digest-YYYYMMDD.html)
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

ALLOWED_REPO = "Yorks0n/literature-digest-rss"
FORBIDDEN_REPOS = {"yorks0n/zotwatch-feed"}
DEFAULT_BRANCH = "gh-pages"
FEED_URL = "https://yorks0n.github.io/literature-digest-rss/feed.xml"
PAGES_BASE_URL = "https://yorks0n.github.io/literature-digest-rss/"
DEFAULT_UA = (
    "Mozilla/5.0 (compatible; Google-Agent; "
    "+https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"
)
CST = dt.timezone(dt.timedelta(hours=8))
DIGEST_RE = re.compile(r"^digest-(\d{8})\.html$")


def _rfc2822_pubdate(d: dt.date) -> str:
    stamp = dt.datetime(d.year, d.month, d.day, 8, 31, 0, tzinfo=CST)
    return stamp.strftime("%a, %d %b %Y %H:%M:%S +0800")


def _extract_title(html_text: str, date_str: str) -> str:
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html_text, flags=re.IGNORECASE | re.DOTALL)
    if m:
        clean = re.sub(r"<[^>]+>", "", html.unescape(m.group(1))).strip()
        if clean:
            return clean
    return f"文献精选 {date_str}"


def build_artifacts(reports_dir: Path, max_items: int = 60) -> tuple[str, str, str]:
    """Return (feed_xml, index_html, readme_md)."""
    entries: list[tuple[dt.date, str, str, str]] = []
    if reports_dir.exists():
        for path in reports_dir.iterdir():
            m = DIGEST_RE.match(path.name)
            if not m or not path.is_file():
                continue
            ymd = m.group(1)
            d = dt.date(int(ymd[0:4]), int(ymd[4:6]), int(ymd[6:8]))
            date_iso = d.isoformat()
            content = path.read_text(encoding="utf-8")
            heading = _extract_title(content, date_iso)
            entries.append((d, date_iso, heading, content))

    entries.sort(key=lambda x: x[0], reverse=True)
    entries = entries[:max_items]

    last_build = _rfc2822_pubdate(entries[0][0]) if entries else _rfc2822_pubdate(dt.datetime.now(CST).date())

    xml_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0">',
        "<channel>",
        "<title>每日文献推荐</title>",
        f"<link>{FEED_URL}</link>",
        "<description>每日精选文献推荐：一天一篇汇总文章，正文为当日 curated digest HTML。由本地 digests 生成，不含虚构论文。</description>",
        "<language>zh-CN</language>",
        f"<lastBuildDate>{last_build}</lastBuildDate>",
    ]
    for d, date_iso, _heading, content in entries:
        item_title = f"每日文献推荐 · {date_iso}"
        xml_lines.extend(
            [
                "<item>",
                f"<title>{html.escape(item_title)}</title>",
                f"<link>{FEED_URL}#{date_iso}</link>",
                f'<guid isPermaLink="false">urn:literature-digest:{date_iso}</guid>',
                f"<pubDate>{_rfc2822_pubdate(d)}</pubDate>",
                f"<description>{html.escape(content)}</description>",
                "</item>",
            ]
        )
    xml_lines.extend(["</channel>", "</rss>", ""])
    feed_xml = "\n".join(xml_lines)

    list_items = "\n".join(
        f'<li><a href="{FEED_URL}#{date_iso}">{html.escape(date_iso)} — {html.escape(heading)}</a></li>'
        for _d, date_iso, heading, _content in entries
    ) or "<li>暂无已生成报告</li>"

    index_html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>每日文献推荐 RSS</title>
<style>body{{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Noto Sans CJK SC",sans-serif;max-width:720px;margin:0 auto;padding:1.5rem;line-height:1.6;color:#222}}a{{color:#1765a6}}</style>
</head>
<body>
<h1>每日文献推荐</h1>
<p>RSS 订阅地址：<a href="{FEED_URL}">{FEED_URL}</a></p>
<ul>
{list_items}
</ul>
</body>
</html>
"""

    readme_md = (
        "# 每日文献推荐 RSS\n\n"
        f"- Feed: {FEED_URL}\n"
        f"- Archive: {PAGES_BASE_URL}\n"
        f"- Entries: {len(entries)}\n"
    )
    return feed_xml, index_html, readme_md


def _verify_repo(repo: str) -> str:
    cleaned = repo.strip()
    if cleaned.lower() in FORBIDDEN_REPOS:
        raise ValueError(f"Refusing to publish to forbidden repo: {cleaned}")
    if cleaned != ALLOWED_REPO:
        raise ValueError(f"Only {ALLOWED_REPO} is allowed for publishing (got {cleaned!r}).")
    return cleaned


def _github_put_file(
    session: requests.Session,
    token: str,
    repo: str,
    branch: str,
    path: str,
    content_text: str,
    message: str,
) -> None:
    api_url = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": DEFAULT_UA,
    }
    sha = None
    get_resp = session.get(api_url, params={"ref": branch}, headers=headers, timeout=20)
    if get_resp.status_code == 200:
        sha = get_resp.json().get("sha")
    elif get_resp.status_code != 404:
        raise RuntimeError(f"GitHub GET {path} failed ({get_resp.status_code}): {get_resp.text[:300]}")

    payload: dict[str, str] = {
        "message": message,
        "content": base64.b64encode(content_text.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha
    put_resp = session.put(api_url, headers=headers, json=payload, timeout=30)
    if put_resp.status_code not in (200, 201):
        raise RuntimeError(f"GitHub PUT {path} failed ({put_resp.status_code}): {put_resp.text[:300]}")


def _gh_cli_put_file(
    repo: str,
    branch: str,
    path: str,
    content_text: str,
    message: str,
) -> None:
    import subprocess

    sha = None
    get_proc = subprocess.run(
        ["gh", "api", f"repos/{repo}/contents/{path}?ref={branch}"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if get_proc.returncode == 0:
        sha = json.loads(get_proc.stdout).get("sha")
    elif "404" not in (get_proc.stderr or "") and "Not Found" not in (get_proc.stdout or ""):
        raise RuntimeError(f"gh api GET {path} failed: {(get_proc.stderr or get_proc.stdout)[:300]}")

    payload: dict[str, str] = {
        "message": message,
        "content": base64.b64encode(content_text.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha
    put_proc = subprocess.run(
        ["gh", "api", "-X", "PUT", f"repos/{repo}/contents/{path}", "--input", "-"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=60,
    )
    if put_proc.returncode != 0:
        raise RuntimeError(f"gh api PUT {path} failed: {(put_proc.stderr or put_proc.stdout)[:300]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and publish daily digest RSS to GitHub Pages.")
    parser.add_argument(
        "--workspace",
        default=str(Path(__file__).resolve().parent.parent),
        help="Path to zotwatch-workspace",
    )
    parser.add_argument("--repo", default=ALLOWED_REPO, help=f"Target repo (locked to {ALLOWED_REPO})")
    parser.add_argument("--branch", default=DEFAULT_BRANCH, help=f"Target branch (default: {DEFAULT_BRANCH})")
    parser.add_argument("--local-only", action="store_true", help="Write artifacts locally without pushing to GitHub")
    parser.add_argument("--skip-pages", action="store_true", help="Only build/publish feed.xml (skip index.html/README.md)")
    parser.add_argument("--max-items", type=int, default=60, help="Max daily items kept in feed.xml")
    parser.add_argument("--out-dir", help="Output dir for local artifacts (default: <workspace>/data/rss_build)")
    args = parser.parse_args(argv)

    repo = _verify_repo(args.repo)
    workspace = Path(args.workspace).resolve()
    reports_dir = workspace / "reports"
    out_dir = Path(args.out_dir).resolve() if args.out_dir else workspace / "data" / "rss_build"
    out_dir.mkdir(parents=True, exist_ok=True)

    feed_xml, index_html, readme_md = build_artifacts(reports_dir, max_items=args.max_items)
    # Validate generated XML strictly before writing/publishing
    ET.fromstring(feed_xml)

    (out_dir / "feed.xml").write_text(feed_xml, encoding="utf-8")
    if not args.skip_pages:
        (out_dir / "index.html").write_text(index_html, encoding="utf-8")
        (out_dir / "README.md").write_text(readme_md, encoding="utf-8")

    item_count = feed_xml.count("<item>")
    print(json.dumps({"local_dir": str(out_dir), "items": item_count, "skip_pages": args.skip_pages}, ensure_ascii=False))

    if args.local_only:
        return 0

    import shutil

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    today_str = dt.datetime.now(CST).date().isoformat()
    msg = f"Update literature digest RSS ({today_str})"
    if token:
        session = requests.Session()
        _github_put_file(session, token, repo, args.branch, "feed.xml", feed_xml, msg)
        if not args.skip_pages:
            _github_put_file(session, token, repo, args.branch, "index.html", index_html, msg)
            _github_put_file(session, token, repo, args.branch, "README.md", readme_md, msg)
    elif shutil.which("gh"):
        _gh_cli_put_file(repo, args.branch, "feed.xml", feed_xml, msg)
        if not args.skip_pages:
            _gh_cli_put_file(repo, args.branch, "index.html", index_html, msg)
            _gh_cli_put_file(repo, args.branch, "README.md", readme_md, msg)
    else:
        print("Missing GITHUB_TOKEN/GH_TOKEN and gh CLI is not available.", file=sys.stderr)
        return 2
    print(f"Published {item_count} item(s) to {repo}@{args.branch}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
