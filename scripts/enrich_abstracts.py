#!/usr/bin/env python3
"""Enrich missing or short paper abstracts in order:
OpenAlex -> Europe PMC -> Semantic Scholar -> Crossref -> publisher landing page.

Supports:
  --doi DOI [DOI ...]   Enrich specific DOI(s) and print JSON results
  --from-cache          Read candidates from workspace data/cache JSON files
  --limit N             Max number of papers to enrich when using --from-cache
  --update-cache        Write enriched abstracts back into matching cache file(s)
  --min-len N           Threshold below which an abstract is treated as missing/short (default: 40)
  --workspace PATH      Workspace root (default: parent of scripts/)
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

DEFAULT_UA = (
    "Mozilla/5.0 (compatible; Google-Agent; "
    "+https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"
)
TIMEOUT = 15


def _clean_text(text: str | None) -> str:
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _normalize_doi(doi: str | None) -> str:
    if not doi:
        return ""
    d = doi.strip()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d, flags=re.IGNORECASE)
    return d.strip()


def _reconstruct_openalex_abstract(inv_index: dict[str, list[int]] | None) -> str:
    if not isinstance(inv_index, dict) or not inv_index:
        return ""
    positions: dict[int, str] = {}
    for word, idxs in inv_index.items():
        if isinstance(idxs, list):
            for idx in idxs:
                positions[int(idx)] = str(word)
    if not positions:
        return ""
    return _clean_text(" ".join(positions[i] for i in sorted(positions)))


def _headers(mailto: str | None = None) -> dict[str, str]:
    ua = DEFAULT_UA
    if mailto:
        ua = f"{DEFAULT_UA} (mailto:{mailto})"
    return {"User-Agent": ua, "Accept": "application/json,text/html;q=0.9,*/*;q=0.8"}


def fetch_openalex(doi: str, session: requests.Session, mailto: str | None) -> str:
    encoded = urllib.parse.quote(doi, safe="")
    url = f"https://api.openalex.org/works/https://doi.org/{encoded}"
    params = {"mailto": mailto} if mailto else {}
    r = session.get(url, params=params, headers=_headers(mailto), timeout=TIMEOUT)
    if r.status_code != 200:
        return ""
    data = r.json()
    return _reconstruct_openalex_abstract(data.get("abstract_inverted_index"))


def fetch_europepmc(doi: str, session: requests.Session, mailto: str | None) -> str:
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
    params = {"query": f'DOI:"{doi}"', "format": "json", "resultType": "core", "pageSize": 1}
    r = session.get(url, params=params, headers=_headers(mailto), timeout=TIMEOUT)
    if r.status_code != 200:
        return ""
    results = r.json().get("resultList", {}).get("result", [])
    if not results:
        return ""
    return _clean_text(results[0].get("abstractText"))


def fetch_semantic_scholar(doi: str, session: requests.Session, mailto: str | None) -> str:
    encoded = urllib.parse.quote(doi, safe="")
    url = f"https://api.semanticscholar.org/graph/v1/paper/DOI:{encoded}"
    params = {"fields": "abstract"}
    r = session.get(url, params=params, headers=_headers(mailto), timeout=TIMEOUT)
    if r.status_code != 200:
        return ""
    return _clean_text(r.json().get("abstract"))


def fetch_crossref(doi: str, session: requests.Session, mailto: str | None) -> str:
    encoded = urllib.parse.quote(doi, safe="")
    url = f"https://api.crossref.org/works/{encoded}"
    params = {"mailto": mailto} if mailto else {}
    r = session.get(url, params=params, headers=_headers(mailto), timeout=TIMEOUT)
    if r.status_code != 200:
        return ""
    return _clean_text(r.json().get("message", {}).get("abstract"))


def fetch_publisher_landing(doi: str, session: requests.Session, mailto: str | None) -> str:
    url = f"https://doi.org/{doi}"
    r = session.get(url, headers=_headers(mailto), timeout=TIMEOUT, allow_redirects=True)
    if r.status_code != 200 or "html" not in r.headers.get("Content-Type", "").lower():
        return ""
    soup = BeautifulSoup(r.text, "html.parser")
    meta_names = [
        ("name", "citation_abstract"),
        ("name", "dc.description"),
        ("name", "DC.description"),
        ("name", "description"),
        ("property", "og:description"),
    ]
    for attr, val in meta_names:
        tag = soup.find("meta", attrs={attr: val})
        if tag and tag.get("content"):
            text = _clean_text(str(tag["content"]))
            if len(text) >= 40:
                return text
    return ""


SOURCES = [
    ("openalex", fetch_openalex),
    ("europepmc", fetch_europepmc),
    ("semantic_scholar", fetch_semantic_scholar),
    ("crossref", fetch_crossref),
    ("publisher", fetch_publisher_landing),
]


def enrich_doi(
    doi: str,
    session: requests.Session,
    mailto: str | None = None,
    min_len: int = 40,
) -> dict[str, Any]:
    norm = _normalize_doi(doi)
    if not norm:
        return {"doi": doi, "source": None, "abstract": ""}
    best_source = None
    best_abstract = ""
    for source_name, fetcher in SOURCES:
        try:
            text = fetcher(norm, session, mailto)
        except Exception:
            text = ""
        if len(text) > len(best_abstract):
            best_abstract = text
            best_source = source_name
        if len(best_abstract) >= min_len:
            return {"doi": norm, "source": best_source, "abstract": best_abstract}
    return {"doi": norm, "source": best_source if best_abstract else None, "abstract": best_abstract}


def _iter_cache_files(workspace: Path) -> list[Path]:
    data_dir = workspace / "data"
    if not data_dir.exists():
        return []
    candidates = [
        data_dir / "ranked_candidates.json",
        data_dir / "candidates.json",
        data_dir / "recommendations.json",
    ]
    found = [p for p in candidates if p.exists()]
    if found:
        return found
    return sorted(
        p for p in data_dir.glob("*.json")
        if p.name != "delivered_digest_state.json" and not p.name.startswith("delivered_digest_state.")
    )


def _extract_items(obj: Any) -> list[dict[str, Any]]:
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, dict):
        for key in ("items", "papers", "results", "candidates", "recommendations"):
            if isinstance(obj.get(key), list):
                return [x for x in obj[key] if isinstance(x, dict)]
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enrich missing or short paper abstracts.")
    parser.add_argument("--doi", nargs="+", help="One or more DOIs to enrich")
    parser.add_argument("--from-cache", action="store_true", help="Scan workspace data/*.json cache files")
    parser.add_argument("--limit", type=int, default=20, help="Max papers to enrich from cache")
    parser.add_argument("--update-cache", action="store_true", help="Write enriched abstracts back to cache JSON")
    parser.add_argument("--min-len", type=int, default=40, help="Minimum abstract length (default: 40)")
    parser.add_argument(
        "--workspace",
        default=str(Path(__file__).resolve().parent.parent),
        help="Path to zotwatch-workspace",
    )
    args = parser.parse_args(argv)

    mailto = os.environ.get("CROSSREF_MAILTO") or None
    session = requests.Session()
    results: list[dict[str, Any]] = []

    if args.doi:
        for doi in args.doi:
            results.append(enrich_doi(doi, session, mailto=mailto, min_len=args.min_len))
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0

    if args.from_cache:
        workspace = Path(args.workspace).resolve()
        cache_files = _iter_cache_files(workspace)
        remaining = max(0, args.limit)
        for path in cache_files:
            if remaining <= 0:
                break
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                print(f"Skipping unreadable cache {path.name}: {exc}", file=sys.stderr)
                continue
            items = _extract_items(raw)
            updated = False
            for item in items:
                if remaining <= 0:
                    break
                abstract = _clean_text(str(item.get("abstract") or item.get("summary") or ""))
                if len(abstract) >= args.min_len:
                    continue
                doi = _normalize_doi(str(item.get("doi") or item.get("DOI") or ""))
                if not doi:
                    continue
                res = enrich_doi(doi, session, mailto=mailto, min_len=args.min_len)
                results.append({"file": path.name, **res})
                remaining -= 1
                if args.update_cache and len(res["abstract"]) >= args.min_len:
                    item["abstract"] = res["abstract"]
                    item["abstract_source"] = res["source"]
                    updated = True
            if args.update_cache and updated:
                path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0

    parser.error("Specify --doi or --from-cache")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
