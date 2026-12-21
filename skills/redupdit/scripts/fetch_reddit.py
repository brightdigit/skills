#!/usr/bin/env python3
"""Fetch saved Reddit posts/comments from multiple sources, deduplicate, and filter.

Supported sources:
  - feed:   Private Reddit JSON/RSS feed URL (REDDIT_SAVED_FEED_URL or config.reddit_feed_url)
  - chrome: Logged-in Google Chrome tab on macOS via built-in osascript (no extra tools needed)
  - file:   Local JSON export or Reddit GDPR CSV (saved_posts.csv / saved_comments.csv)
  - oauth:  Reddit OAuth API (REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_REFRESH_TOKEN)
"""

from __future__ import annotations

import argparse
import base64
import csv
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from redupdit_store import (  # noqa: E402
    MarkerLookupError,
    find_github_markers,
    load_config,
    load_state,
    normalize_subreddit,
    save_state,
    utc_now_iso,
)

USER_AGENT = "redupdit/1.0 (agent skill; +https://github.com/brightdigit/skills)"


def _http_json(url: str, headers: dict[str, str] | None = None, data: bytes | None = None) -> Any:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_text(url: str, headers: dict[str, str] | None = None) -> str:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def normalize_reddit_child(child: dict[str, Any]) -> dict[str, Any]:
    kind = child.get("kind", "t3")
    d = child.get("data") if "data" in child else child
    fullname = d.get("name") or (f"{kind}_{d.get('id', '')}" if d.get("id") else "")
    created_utc = float(d.get("created_utc") or 0)
    created_date = (
        datetime.fromtimestamp(created_utc, tz=timezone.utc).strftime("%Y-%m-%d")
        if created_utc
        else ""
    )
    permalink = d.get("permalink") or ""
    if permalink and not permalink.startswith("http"):
        reddit_url = f"https://www.reddit.com{permalink}"
    else:
        reddit_url = permalink or d.get("url", "")

    if kind == "t1":
        title = (d.get("link_title") or "(saved comment)").replace("\n", " ").strip()
        body = (d.get("body") or "").strip()
        external_url = ""
        is_self = True
        num_comments = int(d.get("num_comments") or 0)
    else:
        title = (d.get("title") or "").replace("\n", " ").strip()
        body = (d.get("selftext") or "").strip()
        is_self = bool(d.get("is_self", False))
        external_url = "" if is_self else (d.get("url") or "")
        num_comments = int(d.get("num_comments") or 0)

    return {
        "fullname": fullname,
        "id": d.get("id", ""),
        "kind": "comment" if kind == "t1" else "post",
        "subreddit": d.get("subreddit", ""),
        "title": html.unescape(title),
        "body": html.unescape(body),
        "author": d.get("author", ""),
        "created_utc": created_utc,
        "created_date": created_date,
        "reddit_url": reddit_url,
        "permalink": permalink,
        "external_url": external_url,
        "domain": d.get("domain", ""),
        "score": int(d.get("score") or 0),
        "num_comments": num_comments,
        "crosspost_parent": d.get("crosspost_parent") or "",
    }


def fetch_from_feed(feed_url: str, max_pages: int = 5) -> list[dict[str, Any]]:
    url = feed_url.strip()
    if not url:
        raise RuntimeError("No Reddit feed URL provided (set REDDIT_SAVED_FEED_URL or config.reddit_feed_url).")

    # Prefer JSON endpoint if user pasted the .rss feed URL
    json_url = re.sub(r"/saved\.rss(\?|$)", r"/saved.json\1", url)
    parsed = urllib.parse.urlparse(json_url)
    qs = urllib.parse.parse_qs(parsed.query)
    qs["limit"] = ["100"]
    qs["raw_json"] = ["1"]

    items: list[dict[str, Any]] = []
    after: str | None = None
    try:
        for _ in range(max_pages):
            page_qs = dict(qs)
            if after:
                page_qs["after"] = [after]
            new_query = urllib.parse.urlencode(page_qs, doseq=True)
            page_url = urllib.parse.urlunparse(parsed._replace(query=new_query))
            data = _http_json(page_url)
            children = (data.get("data") or {}).get("children") or []
            items.extend(normalize_reddit_child(c) for c in children)
            after = (data.get("data") or {}).get("after")
            if not after:
                break
            time.sleep(0.35)
        return items
    except urllib.error.HTTPError:
        if json_url == url:
            raise

    # Fallback: parse Atom RSS XML. Drop partial JSON pages so items aren't returned twice.
    items = []
    xml_text = _http_text(url)
    root = ET.fromstring(xml_text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("atom:entry", ns):
        entry_id = (entry.findtext("atom:id", "", ns) or "").strip()
        title = (entry.findtext("atom:title", "", ns) or "").strip()
        link_el = entry.find("atom:link", ns)
        href = link_el.attrib.get("href", "") if link_el is not None else ""
        cat_el = entry.find("atom:category", ns)
        subreddit = cat_el.attrib.get("term", "") if cat_el is not None else ""
        updated = entry.findtext("atom:updated", "", ns) or ""
        created_utc = 0.0
        created_date = ""
        if updated:
            try:
                dt = datetime.fromisoformat(updated.replace("Z", "+00:00"))
                created_utc = dt.timestamp()
                created_date = dt.strftime("%Y-%m-%d")
            except ValueError:
                pass
        content_html = entry.findtext("atom:content", "", ns) or ""
        body_text = re.sub(r"<[^>]+>", " ", content_html)
        body_text = html.unescape(re.sub(r"\s+", " ", body_text)).strip()
        m = re.search(r"/comments/([a-z0-9]+)/", href)
        rid = m.group(1) if m else entry_id
        fullname = entry_id if re.match(r"^t[13]_", entry_id) else (f"t3_{rid}" if rid else "")
        items.append(
            {
                "fullname": fullname,
                "id": rid,
                "kind": "comment" if fullname.startswith("t1_") else "post",
                "subreddit": subreddit,
                "title": html.unescape(title),
                "body": body_text[:1000],
                "author": "",
                "created_utc": created_utc,
                "created_date": created_date,
                "reddit_url": href,
                "permalink": urllib.parse.urlparse(href).path if href else "",
                "external_url": "",
                "domain": "",
                "score": 0,
                "num_comments": 0,
                "crosspost_parent": "",
            }
        )
    return items


def _osascript(script: str, *args: str) -> str:
    proc = subprocess.run(["osascript", "-", *args], input=script, capture_output=True, text=True)
    if proc.returncode != 0:
        err = proc.stderr.strip()
        if "Allow JavaScript from Apple Events" in err or "Executing JavaScript through AppleScript is turned off" in err:
            raise RuntimeError(
                "Chrome is blocking AppleScript JavaScript. In Chrome's macOS menu bar, enable: "
                "View -> Developer -> Allow JavaScript from Apple Events"
            )
        raise RuntimeError(f"osascript failed: {err}")
    return proc.stdout.strip()


# Exact origins only: a substring match would accept https://attacker.example/?next=reddit.com
REDDIT_ORIGINS = (
    "https://www.reddit.com/",
    "https://old.reddit.com/",
    "https://new.reddit.com/",
    "https://reddit.com/",
)
_IS_REDDIT_URL = "(" + " or ".join(f'u starts with "{o}"' for o in REDDIT_ORIGINS) + ")"


def _find_chrome_reddit_tab(open_if_missing: bool = False) -> tuple[int, int]:
    find_script = f"""
    tell application "Google Chrome"
      if not running then error "Google Chrome is not running"
      repeat with wIdx from 1 to (count of windows)
        set w to window wIdx
        repeat with tIdx from 1 to (count of tabs of w)
          set u to (URL of tab tIdx of w) as text
          if {_IS_REDDIT_URL} then
            return (wIdx as text) & "," & (tIdx as text)
          end if
        end repeat
      end repeat
      return ""
    end tell
    """
    res = _osascript(find_script)
    if res:
        w_str, t_str = res.split(",")
        return int(w_str), int(t_str)

    if not open_if_missing:
        raise RuntimeError(
            "No open reddit.com tab found in Google Chrome. Open https://www.reddit.com/saved/ "
            "while logged in (or pass --open-tab)."
        )

    open_script = """
    tell application "Google Chrome"
      if (count of windows) = 0 then make new window
      set newTab to make new tab at end of tabs of front window with properties {URL:"https://www.reddit.com/saved/"}
      return "1," & ((count of tabs of front window) as text)
    end tell
    """
    res = _osascript(open_script)
    time.sleep(3.0)
    w_str, t_str = res.split(",")
    return int(w_str), int(t_str)


def _chrome_exec_js(win_idx: int, tab_idx: int, js_code: str) -> str:
    # Re-check the origin on every call: tabs can move or navigate after the lookup
    script = f"""
    on run argv
      set wIdx to (item 1 of argv) as integer
      set tIdx to (item 2 of argv) as integer
      set jsCode to item 3 of argv
      tell application "Google Chrome"
        set u to (URL of tab tIdx of window wIdx) as text
        if not {_IS_REDDIT_URL} then error "Chrome tab is no longer on reddit.com"
        return execute tab tIdx of window wIdx javascript jsCode
      end tell
    end run
    """
    return _osascript(script, str(win_idx), str(tab_idx), js_code)


def fetch_from_chrome(max_pages: int = 12, open_if_missing: bool = False) -> tuple[list[dict[str, Any]], str]:
    """Return (items, Reddit username)."""
    if sys.platform != "darwin":
        raise RuntimeError("Chrome AppleScript source is only supported on macOS.")
    win_idx, tab_idx = _find_chrome_reddit_tab(open_if_missing=open_if_missing)

    js_start = f"""
    (() => {{
      window.__redupdit = {{ done: false, pages: 0, items: [], error: null, user: null }};
      (async () => {{
        try {{
          const me = await fetch('/api/me.json').then(r => r.json());
          const user = me?.data?.name;
          if (!user) throw new Error('Not logged into Reddit in this Chrome tab');
          const base = `/user/${{user}}/saved.json`;
          let after = null;
          do {{
            const url = `${{base}}?limit=100&raw_json=1${{after ? '&after=' + after : ''}}`;
            const r = await fetch(url);
            if (!r.ok) throw new Error(`HTTP ${{r.status}}`);
            const data = await r.json();
            const children = data?.data?.children || [];
            window.__redupdit.items.push(...children);
            window.__redupdit.pages += 1;
            after = data?.data?.after || null;
            if (after) await new Promise(res => setTimeout(res, 350));
          }} while (after && window.__redupdit.pages < {max_pages});
          window.__redupdit.user = user;
          window.__redupdit.done = true;
        }} catch (e) {{
          window.__redupdit.error = String(e);
          window.__redupdit.done = true;
        }}
      }})();
      return 'started';
    }})()
    """
    _chrome_exec_js(win_idx, tab_idx, js_start)

    status: dict[str, Any] = {}
    for _ in range(90):
        time.sleep(0.5)
        raw = _chrome_exec_js(
            win_idx,
            tab_idx,
            "JSON.stringify({done: window.__redupdit?.done, pages: window.__redupdit?.pages, "
            "count: window.__redupdit?.items?.length, error: window.__redupdit?.error, "
            "user: window.__redupdit?.user})",
        )
        if not raw or raw == "missing value":
            continue
        status = json.loads(raw)
        if status.get("done"):
            break
    else:
        raise RuntimeError("Timed out waiting for Reddit saved fetch in Chrome.")

    if status.get("error"):
        _chrome_exec_js(win_idx, tab_idx, "delete window.__redupdit; 'ok'")
        raise RuntimeError(f"Chrome Reddit fetch error: {status['error']}")

    total = int(status.get("count") or 0)
    raw_items: list[dict[str, Any]] = []
    for i in range(0, total, 50):
        chunk = _chrome_exec_js(
            win_idx,
            tab_idx,
            f"JSON.stringify(window.__redupdit.items.slice({i}, {i + 50}))",
        )
        raw_items.extend(json.loads(chunk))

    _chrome_exec_js(win_idx, tab_idx, "delete window.__redupdit; 'ok'")
    return [normalize_reddit_child(c) for c in raw_items], status.get("user") or ""


def unsave_via_chrome(fullnames: list[str], account: str) -> list[dict[str, Any]]:
    """Unsave items, refusing to act unless Chrome is logged in as `account`."""
    if sys.platform != "darwin":
        raise RuntimeError("Chrome unsave is only supported on macOS.")
    win_idx, tab_idx = _find_chrome_reddit_tab(open_if_missing=False)
    ids_json = json.dumps(fullnames)
    js_start = f"""
    (() => {{
      window.__redupdit_unsave = {{ done: false, results: [], error: null }};
      (async () => {{
        try {{
          const me = await fetch('/api/me.json').then(r => r.json());
          const user = me?.data?.name || '';
          if (user.toLowerCase() !== {json.dumps(account.lower())})
            throw new Error(`Chrome is logged into Reddit as "${{user}}", not the account these items came from`);
          const modhash = me?.data?.modhash;
          if (!modhash) throw new Error('Could not obtain Reddit modhash (are you logged in?)');
          for (const id of {ids_json}) {{
            const r = await fetch('/api/unsave', {{
              method: 'POST',
              headers: {{ 'Content-Type': 'application/x-www-form-urlencoded', 'X-Modhash': modhash }},
              body: 'id=' + encodeURIComponent(id)
            }});
            window.__redupdit_unsave.results.push({{ id, ok: r.ok, status: r.status }});
            await new Promise(res => setTimeout(res, 300));
          }}
          window.__redupdit_unsave.done = true;
        }} catch (e) {{
          window.__redupdit_unsave.error = String(e);
          window.__redupdit_unsave.done = true;
        }}
      }})();
      return 'started';
    }})()
    """
    _chrome_exec_js(win_idx, tab_idx, js_start)
    for _ in range(60):
        time.sleep(0.5)
        raw = _chrome_exec_js(win_idx, tab_idx, "JSON.stringify(window.__redupdit_unsave)")
        if not raw or raw == "missing value":
            continue
        st = json.loads(raw)
        if st.get("done"):
            _chrome_exec_js(win_idx, tab_idx, "delete window.__redupdit_unsave; 'ok'")
            results = st.get("results") or []
            if st.get("error"):
                if not results:
                    raise RuntimeError(st["error"])
                # Stopped partway: report what was not confirmed instead of losing the results
                confirmed = {r["id"] for r in results}
                results += [{"id": i, "ok": False, "error": st["error"]} for i in fullnames if i not in confirmed]
            return results
    raise RuntimeError("Timed out unsaving items via Chrome.")


def fetch_from_file(path_str: str) -> list[dict[str, Any]]:
    p = Path(path_str).expanduser()
    if not p.exists():
        raise RuntimeError(f"File not found: {p}")

    if p.suffix.lower() == ".csv":
        items: list[dict[str, Any]] = []
        is_comment_csv = "comment" in p.name.lower()
        with p.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                rid = (row.get("id") or "").strip()
                permalink = (row.get("permalink") or "").strip()
                kind = "comment" if is_comment_csv else "post"
                fullname = rid if re.match(r"^t[13]_", rid) else f"{'t1' if is_comment_csv else 't3'}_{rid}"
                sub = ""
                m = re.search(r"/r/([^/]+)/", permalink)
                if m:
                    sub = m.group(1)
                items.append(
                    {
                        "fullname": fullname,
                        "id": rid,
                        "kind": kind,
                        "subreddit": sub,
                        "title": permalink,
                        "body": "",
                        "author": "",
                        "created_utc": 0.0,
                        "created_date": "",
                        "reddit_url": permalink if permalink.startswith("http") else f"https://www.reddit.com{permalink}",
                        "permalink": urllib.parse.urlparse(permalink).path if permalink else "",
                        "external_url": "",
                        "domain": "",
                        "score": 0,
                        "num_comments": 0,
                        "crosspost_parent": "",
                    }
                )
        return items

    raw = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "data" in raw and "children" in raw["data"]:
        children = raw["data"]["children"]
    elif isinstance(raw, list):
        children = raw
    else:
        raise RuntimeError(f"Unrecognized JSON structure in {p}")
    return [normalize_reddit_child(c) for c in children]


def fetch_from_oauth(max_pages: int = 10) -> tuple[list[dict[str, Any]], str]:
    """Return (items, Reddit username)."""
    client_id = os.environ.get("REDDIT_CLIENT_ID", "").strip()
    client_secret = os.environ.get("REDDIT_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("REDDIT_REFRESH_TOKEN", "").strip()
    username = os.environ.get("REDDIT_USERNAME", "").strip()
    password = os.environ.get("REDDIT_PASSWORD", "").strip()

    if not client_id or not client_secret:
        raise RuntimeError("Missing REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET for oauth source.")

    basic = base64.b64encode(f"{client_id}:{client_secret}".encode("utf-8")).decode("ascii")
    if refresh_token:
        body = urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": refresh_token}).encode()
    elif username and password:
        body = urllib.parse.urlencode(
            {"grant_type": "password", "username": username, "password": password}
        ).encode()
    else:
        raise RuntimeError("Set REDDIT_REFRESH_TOKEN or REDDIT_USERNAME+REDDIT_PASSWORD for oauth source.")

    tok = _http_json(
        "https://www.reddit.com/api/v1/access_token",
        headers={"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"},
        data=body,
    )
    access_token = tok.get("access_token")
    if not access_token:
        raise RuntimeError(f"Reddit OAuth failed: {tok}")

    auth_headers = {"Authorization": f"Bearer {access_token}"}
    me = _http_json("https://oauth.reddit.com/api/v1/me", headers=auth_headers)
    user = me.get("name") or username
    if not user:
        raise RuntimeError("Could not resolve Reddit username from OAuth token.")

    items: list[dict[str, Any]] = []
    after: str | None = None
    for _ in range(max_pages):
        qs = f"limit=100&raw_json=1{f'&after={after}' if after else ''}"
        data = _http_json(f"https://oauth.reddit.com/user/{user}/saved?{qs}", headers=auth_headers)
        children = (data.get("data") or {}).get("children") or []
        items.extend(normalize_reddit_child(c) for c in children)
        after = (data.get("data") or {}).get("after")
        if not after:
            break
        time.sleep(0.35)
    return items, user


def apply_sliding_date_window(
    items: list[dict[str, Any]], days: int, stale_streak: int = 5
) -> tuple[list[dict[str, Any]], int]:
    """Filter newest-saved-first items using a sliding cutoff.

    Reddit's saved endpoint does not expose saved_at—only the post's created_utc—
    so an older post saved yesterday sits among recent posts. Runs of fewer than
    `stale_streak` old posts are kept; longer runs are dropped as backlog. The whole
    list is scanned, so recent posts after a long run of old ones are never lost.
    """
    if days <= 0:
        return items, 0

    cutoff_ts = (datetime.now(timezone.utc) - timedelta(days=days)).timestamp()
    kept: list[dict[str, Any]] = []
    streak: list[dict[str, Any]] = []

    for item in items:
        ts = float(item.get("created_utc") or 0)
        if ts == 0 or ts >= cutoff_ts:
            if len(streak) < stale_streak:
                kept.extend(streak)
            streak.clear()
            kept.append(item)
        else:
            streak.append(item)

    if len(streak) < stale_streak:
        kept.extend(streak)

    dropped = len(items) - len(kept)
    return kept, dropped


def deduplicate_items(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Collapse crossposts and duplicate external links."""
    by_key: dict[str, dict[str, Any]] = {}
    kept: list[dict[str, Any]] = []
    dupes: list[dict[str, Any]] = []

    def norm_url(u: str) -> str:
        # Only scheme, www, and host case are interchangeable; paths and queries are case-sensitive
        m = re.match(r"(?:https?://)?(?:www\.)?([^/?#]*)(.*)", u.strip(), flags=re.IGNORECASE | re.DOTALL)
        host, rest = m.groups()
        return host.lower() + ("" if rest == "/" else rest)

    def norm_text(s: str) -> str:
        return re.sub(r"\W+", " ", s.lower()).strip()

    for it in items:
        keys: list[str] = []
        if it.get("fullname"):
            keys.append(f"parent:{it['fullname']}")  # matches a crosspost seen before its original
        if it.get("crosspost_parent"):
            keys.append(f"parent:{it['crosspost_parent']}")
        if it.get("external_url"):
            keys.append(f"url:{norm_url(it['external_url'])}")
        title_k = norm_text(it.get("title") or "")
        body_k = norm_text((it.get("body") or "")[:120])
        if title_k and len(title_k) >= 16:
            keys.append(f"title:{title_k}|{body_k[:60]}")

        match = None
        for k in keys:
            if k in by_key:
                match = by_key[k]
                break

        if match is not None:
            also = match.setdefault("duplicate_subreddits", [])
            sub = it.get("subreddit")
            if sub and sub not in also and sub != match.get("subreddit"):
                also.append(sub)
            dup_ids = match.setdefault("duplicate_fullnames", [])
            if it.get("fullname"):
                dup_ids.append(it["fullname"])
            dupes.append({"fullname": it.get("fullname"), "subreddit": sub, "duplicate_of": match.get("fullname")})
        else:
            for k in keys:
                by_key[k] = it
            kept.append(it)

    return kept, dupes


def resolve_source(requested: str, cfg: dict[str, Any], file_arg: str) -> str:
    if file_arg:
        return "file"
    if requested != "auto":
        return requested
    cfg_src = cfg.get("reddit_source") or "auto"
    if cfg_src != "auto":
        return cfg_src
    if os.environ.get("REDDIT_SAVED_FEED_URL") or cfg.get("reddit_feed_url"):
        return "feed"
    if os.environ.get("REDDIT_CLIENT_ID") and os.environ.get("REDDIT_CLIENT_SECRET"):
        return "oauth"
    if sys.platform == "darwin":
        return "chrome"
    raise RuntimeError(
        "No Reddit source configured. Pass --file, set REDDIT_SAVED_FEED_URL, "
        "or run redupdit-setup to choose a source."
    )


def format_compact(result: dict[str, Any]) -> str:
    s = result["summary"]
    lines = [
        f"# Saved Reddit Items (source: {s['source']}, window: {s['days']}d)",
        f"Fetched: {s['fetched']} | In window: {s['in_window']} | Already triaged: {s['already_triaged']} | "
        f"Ignored subs: {s['ignored_subreddits_count']} | Crosspost dupes merged: {s['duplicates_merged']} | "
        f"Ready to triage: {s['ready']}",
        "",
    ]
    if s.get("account"):
        lines.insert(1, f"Reddit account: {s['account']}")
    for warning in result.get("warnings") or []:
        lines.append(f"WARNING: {warning}")
        lines.append("")
    if result.get("ignored_subreddit_breakdown"):
        parts = [f"r/{k} ({v})" for k, v in sorted(result["ignored_subreddit_breakdown"].items())]
        lines.append(f"Filtered by ignore_subreddits: {', '.join(parts)}")
        lines.append("")

    for idx, it in enumerate(result["items"], 1):
        kind_tag = "COMMENT" if it["kind"] == "comment" else "POST"
        meta = f"[{it['created_date'] or '?'}] [{kind_tag}] r/{it['subreddit']} ({it['fullname']})"
        stats = f"score={it['score']}, comments={it['num_comments']}"
        dup_note = ""
        if it.get("duplicate_subreddits"):
            dup_note = f" [also in: {', '.join('r/' + x for x in it['duplicate_subreddits'])}]"
        if it.get("duplicate_fullnames"):
            dup_note += f" [duplicate-ids: {' '.join(it['duplicate_fullnames'])}]"
        ext_note = f" | link: {it['external_url']}" if it.get("external_url") else ""
        body_excerpt = re.sub(r"\s+", " ", it.get("body") or "").strip()[:220]
        body_note = f"\n   > {body_excerpt}" if body_excerpt else ""
        lines.append(f"{idx:02d}. {meta} — **{it['title']}** ({stats}){dup_note}{ext_note}")
        lines.append(f"   {it['reddit_url']}{body_note}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch, filter, and deduplicate saved Reddit items.")
    parser.add_argument("--source", choices=["auto", "feed", "chrome", "file", "oauth"], default="auto")
    parser.add_argument("--file", default="", help="Path to saved JSON or Reddit GDPR CSV")
    parser.add_argument("--feed-url", default="", help="Override private Reddit feed URL")
    parser.add_argument("--days", type=int, default=None, help="Sliding window in days (0 = all)")
    parser.add_argument("--stale-streak", type=int, default=5, help="Drop runs of at least this many consecutive old posts")
    parser.add_argument("--limit", type=int, default=0, help="Max untriaged items to return (0 = no cap)")
    parser.add_argument("--include-triaged", action="store_true", help="Include items already in local state/GitHub")
    parser.add_argument("--no-github-check", action="store_true", help="Skip GitHub marker search")
    parser.add_argument("--include-ignored-subs", action="store_true", help="Do not filter ignore_subreddits")
    parser.add_argument("--open-tab", action="store_true", help="Open reddit.com/saved/ in Chrome if missing")
    parser.add_argument("--unsave", nargs="+", metavar="FULLNAME", help="Unsave specified Reddit fullnames")
    parser.add_argument("--account", default="", help="Reddit account the --unsave items came from (required)")
    parser.add_argument("--format", choices=["json", "compact"], default="compact")
    args = parser.parse_args()

    cfg = load_config()

    if args.unsave:
        if not args.account:
            parser.error("--unsave requires --account (the Reddit account the items were fetched from)")
        results = unsave_via_chrome(args.unsave, args.account)
        failed = [r["id"] for r in results if not r.get("ok")]
        print(json.dumps({"unsaved": results, "failed": failed}, indent=2))
        return 1 if failed else 0

    source = resolve_source(args.source, cfg, args.file)
    account = ""
    if source == "feed":
        url = args.feed_url or os.environ.get("REDDIT_SAVED_FEED_URL", "") or cfg.get("reddit_feed_url", "")
        raw_items = fetch_from_feed(url)
        account = (urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("user") or [""])[0]
    elif source == "chrome":
        raw_items, account = fetch_from_chrome(open_if_missing=args.open_tab)
    elif source == "file":
        if not args.file:
            raise RuntimeError("The file source needs an export path: pass --file <path>.")
        raw_items = fetch_from_file(args.file)
    elif source == "oauth":
        raw_items, account = fetch_from_oauth()
    else:
        raise RuntimeError(f"Unsupported source: {source}")

    days = args.days if args.days is not None else int(cfg.get("reddit_window_days", 90))
    windowed, dropped_old = apply_sliding_date_window(raw_items, days=days, stale_streak=args.stale_streak)

    # Check local state + GitHub markers
    state = load_state()
    triaged_map = dict(state.get("triaged") or {})
    warnings: list[str] = []

    if not args.include_triaged and not args.no_github_check:
        owners = list(cfg.get("owners") or [])
        if owners:
            gh_markers: dict[str, dict[str, Any]] = {}
            try:
                gh_markers, truncated = find_github_markers(owners)
                if truncated:
                    warnings.append("GitHub marker search hit its 1000-result cap; some filed items may reappear.")
            except MarkerLookupError as e:
                warnings.append(f"GitHub marker check failed; items filed elsewhere may reappear. {e}")
            backfilled = False
            for rid, info in gh_markers.items():
                if rid not in triaged_map:
                    triaged_map[rid] = {
                        "status": "created",
                        "repo": info["repo"],
                        "issue_url": info["url"],
                        "title": info["title"][:160],
                        "triaged_at": utc_now_iso(),
                        "source": "github_marker_backfill",
                    }
                    backfilled = True
            if backfilled:
                state["triaged"] = triaged_map
                save_state(state)

    untriaged: list[dict[str, Any]] = []
    already_triaged = 0
    for it in windowed:
        if not args.include_triaged and it.get("fullname") in triaged_map:
            already_triaged += 1
            continue
        untriaged.append(it)

    ignore_set = {normalize_subreddit(s).lower() for s in (cfg.get("ignore_subreddits") or [])}
    ignored_breakdown: dict[str, int] = {}
    after_ignore: list[dict[str, Any]] = []
    for it in untriaged:
        sub = (it.get("subreddit") or "").strip()
        if not args.include_ignored_subs and sub.lower() in ignore_set:
            ignored_breakdown[sub] = ignored_breakdown.get(sub, 0) + 1
            continue
        after_ignore.append(it)

    deduped, dupes = deduplicate_items(after_ignore)
    if args.limit and args.limit > 0:
        deduped = deduped[: args.limit]

    result = {
        "summary": {
            "source": source,
            "account": account,
            "days": days,
            "fetched": len(raw_items),
            "dropped_outside_window": dropped_old,
            "in_window": len(windowed),
            "already_triaged": already_triaged,
            "ignored_subreddits_count": sum(ignored_breakdown.values()),
            "duplicates_merged": len(dupes),
            "ready": len(deduped),
        },
        "warnings": warnings,
        "ignored_subreddit_breakdown": ignored_breakdown,
        "duplicates": dupes,
        "items": deduped,
    }

    if args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(format_compact(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
