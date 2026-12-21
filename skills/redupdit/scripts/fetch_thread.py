#!/usr/bin/env python3
"""Fetch a Reddit thread's full post body and top comments.

Used to enrich Q&A / discussion threads before drafting GitHub issues so the
issue captures actual insights rather than just a bare question link.
Falls back to the logged-in macOS Chrome tab if Reddit rate-limits public JSON.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from fetch_reddit import (  # noqa: E402
    USER_AGENT,
    _chrome_exec_js,
    _find_chrome_reddit_tab,
)

SKIP_AUTHORS = {"AutoModerator", "[deleted]", "[removed]"}


def _normalize_thread_url(url_or_permalink: str) -> tuple[str, str]:
    s = url_or_permalink.strip()
    if s.startswith("http"):
        parsed = urllib.parse.urlparse(s)
        path = parsed.path
    else:
        path = s if s.startswith("/") else f"/{s}"
    path = re.sub(r"\.json$", "", path).rstrip("/")
    return f"https://www.reddit.com{path}.json", f"{path}.json"


def _fetch_public(json_url: str, limit: int, sort: str) -> Any:
    url = f"{json_url}?limit={limit}&sort={sort}&raw_json=1"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _fetch_via_chrome(rel_path: str, limit: int, sort: str) -> Any:
    win_idx, tab_idx = _find_chrome_reddit_tab(open_if_missing=False)
    url = f"{rel_path}?limit={limit}&sort={sort}&raw_json=1"
    js_start = f"""
    (() => {{
      window.__redupdit_thread = {{ done: false, data: null, error: null }};
      (async () => {{
        try {{
          const r = await fetch({json.dumps(url)});
          if (!r.ok) throw new Error(`HTTP ${{r.status}}`);
          window.__redupdit_thread.data = await r.json();
          window.__redupdit_thread.done = true;
        }} catch (e) {{
          window.__redupdit_thread.error = String(e);
          window.__redupdit_thread.done = true;
        }}
      }})();
      return 'started';
    }})()
    """
    _chrome_exec_js(win_idx, tab_idx, js_start)
    for _ in range(40):
        time.sleep(0.4)
        st_raw = _chrome_exec_js(
            win_idx,
            tab_idx,
            "JSON.stringify({done: window.__redupdit_thread?.done, error: window.__redupdit_thread?.error})",
        )
        if not st_raw or st_raw == "missing value":
            continue
        st = json.loads(st_raw)
        if st.get("done"):
            if st.get("error"):
                _chrome_exec_js(win_idx, tab_idx, "delete window.__redupdit_thread; 'ok'")
                raise RuntimeError(st["error"])
            raw = _chrome_exec_js(
                win_idx,
                tab_idx,
                """(() => {
                  const d = window.__redupdit_thread.data;
                  const post = d?.[0]?.data?.children?.[0]?.data || {};
                  const comments = (d?.[1]?.data?.children || [])
                    .filter(c => c.kind === 't1')
                    .slice(0, 20)
                    .map(c => ({
                      author: c.data.author,
                      score: c.data.score,
                      body: (c.data.body || '').slice(0, 1200)
                    }));
                  return JSON.stringify({
                    post: {
                      name: post.name,
                      subreddit: post.subreddit,
                      title: post.title,
                      author: post.author,
                      score: post.score,
                      num_comments: post.num_comments,
                      url: post.url,
                      permalink: post.permalink,
                      selftext: (post.selftext || '').slice(0, 4000)
                    },
                    comments
                  });
                })()""",
            )
            _chrome_exec_js(win_idx, tab_idx, "delete window.__redupdit_thread; 'ok'")
            return json.loads(raw)
    raise RuntimeError("Timed out fetching thread via Chrome.")


def extract_thread(payload: Any, max_comments: int) -> dict[str, Any]:
    if isinstance(payload, dict) and "post" in payload and "comments" in payload:
        post = payload["post"]
        raw_comments = payload["comments"]
    else:
        post = (payload[0]["data"]["children"][0]["data"]) if payload else {}
        raw_comments = [
            c["data"]
            for c in (payload[1]["data"]["children"] if len(payload) > 1 else [])
            if c.get("kind") == "t1"
        ]

    comments: list[dict[str, Any]] = []
    for c in raw_comments:
        author = c.get("author") or ""
        body = html.unescape((c.get("body") or "").strip())
        if author in SKIP_AUTHORS or not body or body in ("[deleted]", "[removed]"):
            continue
        comments.append(
            {
                "author": author,
                "score": int(c.get("score") or 0),
                "body": body[:1000],
            }
        )
        if len(comments) >= max_comments:
            break

    permalink = post.get("permalink") or ""
    return {
        "fullname": post.get("name", ""),
        "subreddit": post.get("subreddit", ""),
        "title": html.unescape(post.get("title") or ""),
        "author": post.get("author", ""),
        "score": int(post.get("score") or 0),
        "num_comments": int(post.get("num_comments") or 0),
        "reddit_url": f"https://www.reddit.com{permalink}" if permalink else (post.get("url") or ""),
        "external_url": "" if post.get("is_self") else (post.get("url") or ""),
        "selftext": html.unescape((post.get("selftext") or "").strip())[:3000],
        "comments": comments,
    }


def format_compact(thread: dict[str, Any]) -> str:
    lines = [
        f"# r/{thread['subreddit']}: {thread['title']}",
        f"URL: {thread['reddit_url']} | Score: {thread['score']} | Comments: {thread['num_comments']}",
    ]
    if thread.get("external_url") and thread["external_url"] != thread["reddit_url"]:
        lines.append(f"Link: {thread['external_url']}")
    if thread.get("selftext"):
        lines.extend(["", "## Post", thread["selftext"]])
    if thread.get("comments"):
        lines.extend(["", f"## Top {len(thread['comments'])} Comments"])
        for idx, c in enumerate(thread["comments"], 1):
            body = re.sub(r"\n{3,}", "\n\n", c["body"])
            lines.append(f"\n### {idx}. u/{c['author']} (score {c['score']})\n{body}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch a Reddit post and its top comments.")
    parser.add_argument("url", help="Reddit post URL or permalink")
    parser.add_argument("--comments", type=int, default=8, help="Max top-level comments to return")
    parser.add_argument("--sort", choices=["top", "best", "new"], default="top")
    parser.add_argument("--via-chrome", action="store_true", help="Force fetching via macOS Chrome tab")
    parser.add_argument("--format", choices=["json", "compact"], default="compact")
    args = parser.parse_args()

    json_url, rel_path = _normalize_thread_url(args.url)
    payload: Any = None
    if args.via_chrome:
        payload = _fetch_via_chrome(rel_path, limit=max(args.comments * 3, 20), sort=args.sort)
    else:
        try:
            payload = _fetch_public(json_url, limit=max(args.comments * 3, 20), sort=args.sort)
        except (urllib.error.HTTPError, urllib.error.URLError):
            if sys.platform == "darwin":
                payload = _fetch_via_chrome(rel_path, limit=max(args.comments * 3, 20), sort=args.sort)
            else:
                raise

    thread = extract_thread(payload, max_comments=args.comments)
    if args.format == "json":
        print(json.dumps(thread, indent=2))
    else:
        print(format_compact(thread))
    return 0


if __name__ == "__main__":
    sys.exit(main())
