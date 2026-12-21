#!/usr/bin/env python3
"""Discover active GitHub repositories + README excerpts via GraphQL.

Fetches repository metadata and README snippets in batched GraphQL queries so
repos with blank GitHub descriptions can still be classified accurately.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from redupdit_store import catalog_cache_path, load_config, utc_now_iso  # noqa: E402

GRAPHQL_QUERY = """
query($login: String!, $after: String) {
  repositoryOwner(login: $login) {
    login
    repositories(
      first: 50
      after: $after
      orderBy: {field: PUSHED_AT, direction: DESC}
      ownerAffiliations: OWNER
    ) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        nameWithOwner
        name
        description
        url
        isArchived
        isFork
        isPrivate
        pushedAt
        primaryLanguage { name }
        repositoryTopics(first: 10) {
          nodes { topic { name } }
        }
        readmeUpper: object(expression: "HEAD:README.md") {
          ... on Blob { text }
        }
        readmeLower: object(expression: "HEAD:readme.md") {
          ... on Blob { text }
        }
      }
    }
  }
}
"""

HTML_TAG_RE = re.compile(r"<[^>]+>")
MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
MD_BADGE_LINK_RE = re.compile(r"\[!\[[^\]]*\]\([^)]*\)\]\([^)]*\)")
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


def list_gh_owners() -> dict[str, Any]:
    user_proc = subprocess.run(
        ["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True
    )
    if user_proc.returncode != 0:
        raise RuntimeError(f"gh api user failed: {user_proc.stderr.strip()}")
    user = user_proc.stdout.strip()

    orgs_proc = subprocess.run(
        ["gh", "api", "user/orgs", "--paginate", "--jq", ".[].login"],
        capture_output=True,
        text=True,
    )
    orgs = (
        [line.strip() for line in orgs_proc.stdout.splitlines() if line.strip()]
        if orgs_proc.returncode == 0
        else []
    )
    return {"user": user, "orgs": orgs, "all": [user] + [o for o in orgs if o != user]}


def clean_readme(text: str | None, max_chars: int = 360) -> str:
    if not text:
        return ""
    text = COMMENT_RE.sub(" ", text)
    text = MD_BADGE_LINK_RE.sub(" ", text)
    text = MD_IMAGE_RE.sub(" ", text)
    lines: list[str] = []
    for raw in text.splitlines():
        line = HTML_TAG_RE.sub(" ", raw)
        line = MD_LINK_RE.sub(r"\1", line)
        line = line.strip()
        if not line:
            continue
        if line in ("---", "***", "==="):
            continue
        if line.lower().startswith("## table of contents"):
            break
        # Strip leading markdown heading hashes for compactness
        line = re.sub(r"^#+\s*", "", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            lines.append(line)
        if sum(len(x) for x in lines) >= max_chars:
            break
    joined = " | ".join(lines)
    if len(joined) > max_chars:
        joined = joined[: max_chars - 1].rstrip() + "…"
    return joined


def fetch_owner_repos(
    login: str,
    cutoff_iso: str | None,
    always_keep_set: set[str],
    stop_when_found: set[str] | None = None,
) -> list[dict[str, Any]]:
    """List an owner's repos, newest push first, paging until the cutoff and all explicit targets are reached."""
    repos: list[dict[str, Any]] = []
    remaining_targets = set(stop_when_found) if stop_when_found else set()
    owner_prefix = f"{login.lower()}/"
    remaining_keep = {x for x in always_keep_set if x.startswith(owner_prefix) or "/" not in x}
    cursor: str | None = None

    while True:
        cmd = [
            "gh",
            "api",
            "graphql",
            "-f",
            f"query={GRAPHQL_QUERY}",
            "-f",
            f"login={login}",
        ]
        if cursor:
            cmd.extend(["-f", f"after={cursor}"])

        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"GraphQL query failed for {login}: {proc.stderr.strip()}")
        payload = json.loads(proc.stdout)
        owner_data = (payload.get("data") or {}).get("repositoryOwner")
        if not owner_data:
            break
        conn = owner_data.get("repositories") or {}
        nodes = conn.get("nodes") or []
        if not nodes:
            break

        reached_cutoff = False
        for node in nodes:
            if not node:
                continue
            full_name = node["nameWithOwner"]
            name = node["name"]
            pushed = node.get("pushedAt") or ""
            is_included = full_name.lower() in always_keep_set or name.lower() in always_keep_set

            if cutoff_iso and pushed and pushed < cutoff_iso and not is_included:
                # Results are sorted by PUSHED_AT DESC; if no explicit includes remain, we can stop
                if not remaining_keep:
                    reached_cutoff = True
                    break
                continue

            readme_blob = node.get("readmeUpper") or node.get("readmeLower") or {}
            readme_summary = clean_readme(readme_blob.get("text"))
            topics = [
                t["topic"]["name"]
                for t in ((node.get("repositoryTopics") or {}).get("nodes") or [])
                if t and t.get("topic")
            ]
            lang = (node.get("primaryLanguage") or {}).get("name") or ""
            repos.append(
                {
                    "nameWithOwner": full_name,
                    "name": name,
                    "owner": login,
                    "description": (node.get("description") or "").strip(),
                    "readme_summary": readme_summary,
                    "topics": topics,
                    "language": lang,
                    "isArchived": bool(node.get("isArchived")),
                    "isFork": bool(node.get("isFork")),
                    "isPrivate": bool(node.get("isPrivate")),
                    "pushedAt": pushed,
                    "url": node.get("url", ""),
                }
            )
            remaining_keep -= {full_name.lower(), name.lower()}
            if remaining_targets:
                remaining_targets.discard(full_name.lower())
                remaining_targets.discard(name.lower())
                if not remaining_targets:
                    reached_cutoff = True
                    break

        page_info = conn.get("pageInfo") or {}
        if reached_cutoff or not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")

    return repos


def build_catalog(
    owners: list[str],
    days: int | None,
    only_repos: list[str],
    include_repos: list[str],
    exclude_repos: list[str],
    repo_hints: dict[str, str],
    include_forks: bool = False,
    include_archived: bool = False,
    apply_filters: bool = True,
) -> dict[str, Any]:
    cutoff_iso = None
    if days is not None and days > 0:
        cutoff_dt = datetime.now(timezone.utc) - timedelta(days=days)
        cutoff_iso = cutoff_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    only_set = {x.lower() for x in only_repos}
    include_set = {x.lower() for x in include_repos}
    exclude_set = {x.lower() for x in exclude_repos}
    always_keep = only_set | include_set
    hints_ci = {k.lower(): v for k, v in repo_hints.items()}

    all_repos: list[dict[str, Any]] = []
    excluded_repos: list[str] = []

    for owner in owners:
        owner_targets = None
        if apply_filters and only_set:
            owner_prefix = f"{owner.lower()}/"
            owner_targets = {
                x for x in only_set if x.startswith(owner_prefix) or "/" not in x
            }
            if not owner_targets:
                continue
        fetched = fetch_owner_repos(owner, cutoff_iso, always_keep, stop_when_found=owner_targets)
        for r in fetched:
            full_l = r["nameWithOwner"].lower()
            name_l = r["name"].lower()
            in_only = full_l in only_set or name_l in only_set
            explicitly_included = in_only or full_l in include_set or name_l in include_set

            if r["isArchived"] and not include_archived and not explicitly_included:
                continue
            if r["isFork"] and not include_forks and not explicitly_included:
                continue
            if cutoff_iso and r["pushedAt"] and r["pushedAt"] < cutoff_iso and not explicitly_included:
                continue

            is_excluded = full_l in exclude_set or name_l in exclude_set
            if apply_filters and only_set and not in_only:
                excluded_repos.append(r["nameWithOwner"])
                continue
            if apply_filters and is_excluded:
                excluded_repos.append(r["nameWithOwner"])
                continue

            hint = hints_ci.get(full_l) or hints_ci.get(name_l) or ""
            if hint:
                r["hint"] = hint
            r["excluded"] = is_excluded or (bool(only_set) and not in_only)
            all_repos.append(r)

    all_repos.sort(key=lambda x: x.get("pushedAt") or "", reverse=True)
    return {
        "generated_at": utc_now_iso(),
        "owners": owners,
        "days": days,
        "mode": "allowlist" if only_set else "active-window",
        "only_repos": only_repos,
        "count": len(all_repos),
        "excluded_count": len(excluded_repos),
        "excluded": excluded_repos,
        "repos": all_repos,
    }


def format_compact(catalog: dict[str, Any]) -> str:
    mode = catalog.get("mode", "active-window")
    lines = [
        f"# Active Repositories ({catalog['count']} repos; mode: {mode}; owners: {', '.join(catalog['owners'])}; window: {catalog.get('days') or 'all'}d)",
    ]
    if catalog.get("excluded") and mode != "allowlist":
        lines.append(f"Excluded ({len(catalog['excluded'])}): {', '.join(catalog['excluded'])}")
    lines.append("")
    for r in catalog["repos"]:
        vis = "private" if r["isPrivate"] else "public"
        lang = r["language"] or "-"
        pushed = (r["pushedAt"] or "")[:10]
        parts: list[str] = []
        if r.get("hint"):
            parts.append(f"HINT: {r['hint']}")
        if r.get("description"):
            parts.append(r["description"])
        if r.get("readme_summary") and (not r.get("description") or len(r["description"]) < 80):
            parts.append(f"README: {r['readme_summary']}")
        if r.get("topics"):
            parts.append(f"[{', '.join(r['topics'][:6])}]")
        summary = " — ".join(parts) if parts else "(no description or README)"
        flag = " [EXCLUDED]" if r.get("excluded") else ""
        lines.append(f"- **{r['nameWithOwner']}** ({vis}, {lang}, pushed {pushed}){flag}: {summary}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Discover GitHub repos and README summaries via GraphQL.")
    parser.add_argument("--list-owners", action="store_true", help="List authenticated GitHub user and orgs")
    parser.add_argument("--owners", nargs="*", help="Override GitHub owners/orgs")
    parser.add_argument("--days", type=int, default=None, help="Activity window in days (0 = all)")
    parser.add_argument("--include-forks", action="store_true")
    parser.add_argument("--include-archived", action="store_true")
    parser.add_argument("--show-excluded", action="store_true", help="Keep excluded repos in output (for setup)")
    parser.add_argument("--refresh", action="store_true", help="Bypass 24h local cache")
    parser.add_argument("--cache-ttl-hours", type=float, default=24.0)
    parser.add_argument("--format", choices=["json", "compact"], default="compact")
    args = parser.parse_args()

    if args.list_owners:
        print(json.dumps(list_gh_owners(), indent=2))
        return 0

    cfg = load_config()
    owners = args.owners if args.owners else list(cfg.get("owners") or [])
    if not owners:
        owners_info = list_gh_owners()
        owners = [owners_info["user"]]

    days = args.days if args.days is not None else int(cfg.get("repo_activity_days", 90))
    cache_file = catalog_cache_path()
    # Everything that shapes the catalog; a cache built from different inputs is not reused
    inputs = {
        "owners": owners,
        "days": days,
        "only_repos": list(cfg.get("only_repos") or []),
        "include_repos": list(cfg.get("include_repos") or []),
        "exclude_repos": list(cfg.get("exclude_repos") or []),
        "repo_hints": dict(cfg.get("repo_hints") or {}),
        "include_forks": args.include_forks,
        "include_archived": args.include_archived,
    }

    use_cache = (
        not args.refresh
        and not args.owners
        and args.days is None
        and not args.show_excluded
        and cache_file.exists()
    )
    catalog: dict[str, Any] | None = None
    if use_cache:
        age_sec = time.time() - cache_file.stat().st_mtime
        if age_sec < args.cache_ttl_hours * 3600:
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if cached.get("inputs") == inputs:
                    catalog = cached
            except json.JSONDecodeError:
                catalog = None

    if catalog is None:
        catalog = build_catalog(
            owners=owners,
            days=days if days > 0 else None,
            only_repos=inputs["only_repos"],
            include_repos=inputs["include_repos"],
            exclude_repos=inputs["exclude_repos"],
            repo_hints=inputs["repo_hints"],
            include_forks=args.include_forks,
            include_archived=args.include_archived,
            apply_filters=not args.show_excluded,
        )
        catalog["inputs"] = inputs
        if not args.show_excluded and not args.owners and args.days is None:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")

    if args.format == "json":
        print(json.dumps(catalog, indent=2))
    else:
        print(format_compact(catalog))
    return 0


if __name__ == "__main__":
    sys.exit(main())
