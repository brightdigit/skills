#!/usr/bin/env python3
"""Config, state, cache, and cross-machine idempotency store for redupdit.

All paths default to XDG user directories (~/.config/redupdit, ~/.cache/redupdit)
so redupdit can be invoked from any working directory across multiple repos.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    "version": 1,
    "owners": [],
    "repo_activity_days": 90,
    "reddit_window_days": 90,
    "only_repos": [],
    "include_repos": [],
    "exclude_repos": [],
    "repo_hints": {},
    "reddit_source": "auto",
    "reddit_feed_url": "",
    "ignore_subreddits": [],
    "default_label": "",
    "unsave_after_issue": False,
    "state_gist_id": "",
}

SECRET_CONFIG_KEYS = {"reddit_feed_url"}
MARKER_RE = re.compile(r"<!--\s*redupdit:(t[13]_[a-z0-9]+)\s*-->", re.IGNORECASE)


def config_dir() -> Path:
    env = os.environ.get("REDUPDIT_CONFIG_DIR")
    if env:
        return Path(env).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "redupdit"


def cache_dir() -> Path:
    env = os.environ.get("REDUPDIT_CACHE_DIR")
    if env:
        return Path(env).expanduser()
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".cache"
    return base / "redupdit"


def config_path() -> Path:
    return config_dir() / "config.json"


def state_path() -> Path:
    return config_dir() / "state.json"


def sync_base_path() -> Path:
    """Last config synced with the Gist; the common ancestor for three-way merges."""
    return config_dir() / "sync-base.json"


def catalog_cache_path() -> Path:
    return cache_dir() / "repo-catalog.json"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_json_atomic(path: Path, data: Any) -> None:
    """Write JSON via a 0600 temp file and atomic replace.

    Readers never see partial JSON, and secrets are never briefly world-readable.
    """
    path = path.resolve()  # keep symlinked config files symlinked
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")  # created 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def normalize_subreddit(name: str) -> str:
    """Strip whitespace and an exact r/ or /r/ prefix ("r/rust" -> "rust")."""
    return re.sub(r"^/?r/", "", name.strip(), flags=re.IGNORECASE).strip("/ ")


def load_config() -> dict[str, Any]:
    path = config_path()
    cfg = dict(DEFAULT_CONFIG)
    if path.exists():
        with path.open("r", encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            cfg.update(loaded)
    return cfg


def save_config(cfg: dict[str, Any]) -> Path:
    path = config_path()
    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg)
    write_json_atomic(path, merged)
    return path


def load_state() -> dict[str, Any]:
    path = state_path()
    if not path.exists():
        return {"version": 1, "updated_at": "", "triaged": {}}
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        return {"version": 1, "updated_at": "", "triaged": {}}
    data.setdefault("version", 1)
    data.setdefault("updated_at", "")
    data.setdefault("triaged", {})
    return data


def save_state(state: dict[str, Any]) -> Path:
    path = state_path()
    state["version"] = 1
    state["updated_at"] = utc_now_iso()
    write_json_atomic(path, state)
    return path


def record_triage(
    reddit_id: str,
    status: str,
    *,
    repo: str = "",
    issue_url: str = "",
    title: str = "",
    subreddit: str = "",
    reason: str = "",
) -> dict[str, Any]:
    state = load_state()
    entry: dict[str, Any] = {
        "status": status,
        "triaged_at": utc_now_iso(),
    }
    if repo:
        entry["repo"] = repo
    if issue_url:
        entry["issue_url"] = issue_url
    if title:
        entry["title"] = title[:160]
    if subreddit:
        entry["subreddit"] = subreddit
    if reason:
        entry["reason"] = reason
    state["triaged"][reddit_id] = entry
    save_state(state)
    return entry


def strip_secrets(cfg: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in cfg.items() if k not in SECRET_CONFIG_KEYS}


class MarkerLookupError(RuntimeError):
    """The GitHub marker search failed, so absence of a marker is unknown."""


SEARCH_LIMIT = 1000  # GitHub search never returns more than 1000 results


def find_github_markers(
    owners: list[str], repo: str = "", reddit_id: str = ""
) -> tuple[dict[str, dict[str, Any]], bool]:
    """Search GitHub issues for <!-- redupdit:t3_... --> markers.

    Scope is `repo` if given, else `owners`, else everything (requires `reddit_id`).
    Pass `reddit_id` to check for one specific item. Only issues authored by the
    authenticated gh user count, so other people cannot suppress items by posting markers.

    Returns (mapping of reddit fullname -> {repo, number, url, state, title}, truncated).
    Raises MarkerLookupError if the search fails.
    """
    found: dict[str, dict[str, Any]] = {}
    if not (repo or owners or reddit_id):
        return found, False

    # "redupdit:t3_..." would be parsed as an unknown search qualifier and match nothing.
    # Pass "redupdit t3_..." as ONE argument so gh quotes it as a phrase; as separate words
    # GitHub finds nothing. MARKER_RE then confirms exact markers.
    cmd = [
        "gh",
        "search",
        "issues",
        f"redupdit {reddit_id}" if reddit_id else "redupdit",
        "--match",
        "body",
        "--author",
        "@me",
        "--limit",
        str(SEARCH_LIMIT),
        "--json",
        "number,url,state,title,body,repository",
    ]
    if repo:
        cmd.extend(["--repo", repo])
    else:
        for owner in owners:
            cmd.extend(["--owner", owner])

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise MarkerLookupError(f"gh search issues failed: {proc.stderr.strip()}")
    try:
        issues = json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise MarkerLookupError(f"gh search issues returned invalid JSON: {e}") from e

    for iss in issues:
        repo_obj = iss.get("repository") or {}
        for m in MARKER_RE.finditer(iss.get("body") or ""):
            rid = m.group(1).lower()
            if reddit_id and rid != reddit_id.lower():
                continue
            found[rid] = {
                "repo": repo_obj.get("nameWithOwner") or repo or "",
                "number": iss.get("number"),
                "url": iss.get("url", ""),
                "state": iss.get("state", ""),
                "title": iss.get("title", ""),
            }
    return found, len(issues) >= SEARCH_LIMIT


GIST_CONFIG_FILENAME = "redupdit-config.json"
GIST_STATE_FILENAME = "redupdit-state.json"


def find_state_gist() -> str:
    """Auto-discover an existing redupdit private Gist for the authenticated gh user.

    Returns "" only after every page was checked; raises RuntimeError if the search fails.
    """
    page = 1
    while True:
        proc = subprocess.run(
            ["gh", "api", f"gists?per_page=100&page={page}"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Gist discovery failed on page {page}: {proc.stderr.strip()}")
        gists = json.loads(proc.stdout)
        for g in gists:
            files = g.get("files") or {}
            if g.get("public") is False and (GIST_CONFIG_FILENAME in files or GIST_STATE_FILENAME in files):
                gid = (g.get("id") or "").strip()
                if gid:
                    return gid
        if len(gists) < 100:
            return ""
        page += 1


def fetch_private_gist(gist_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (config, state) from a Gist, refusing any Gist that is not private."""
    proc = subprocess.run(["gh", "api", f"gists/{gist_id}"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"gh api gists/{gist_id} failed: {proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    if data.get("public") is not False:
        raise RuntimeError(
            f"Gist {gist_id} is public; refusing to sync triage history with it. "
            "Clear it with `set-config --state-gist-id ''`, then run `sync-gist push --create`."
        )

    parts: list[dict[str, Any]] = []
    for name in (GIST_CONFIG_FILENAME, GIST_STATE_FILENAME):
        file = (data.get("files") or {}).get(name) or {}
        if file.get("truncated"):
            raise RuntimeError(f"{name} in Gist {gist_id} is too large for the GitHub API to return whole.")
        content = json.loads(file["content"]) if file.get("content") else {}
        parts.append(content if isinstance(content, dict) else {})
    return parts[0], parts[1]


def merge_triaged(local: dict[str, Any], remote: dict[str, Any]) -> dict[str, Any]:
    """Union of both histories. A filed issue beats a skip; otherwise the newest record wins."""

    def rank(entry: dict[str, Any]) -> tuple[bool, str]:
        return entry.get("status") == "created", entry.get("triaged_at") or ""

    merged = dict(remote)
    for rid, entry in local.items():
        if rid not in merged or rank(entry) >= rank(merged[rid]):
            merged[rid] = entry
    return merged


def merge_config(
    base: dict[str, Any], local: dict[str, Any], remote: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """Three-way merge. Returns (merged, keys changed differently on both sides; local wins)."""
    missing = object()
    merged: dict[str, Any] = {}
    conflicts: list[str] = []
    for key in dict.fromkeys([*local, *remote]):
        b, mine, theirs = (d.get(key, missing) for d in (base, local, remote))
        if mine == theirs or theirs == b:
            value = mine
        elif mine == b:
            value = theirs
        elif isinstance(mine, list) and isinstance(theirs, list):
            old = b if isinstance(b, list) else []
            value = [x for x in mine if x in theirs or x not in old]
            value += [x for x in theirs if x not in mine and x not in old]
        elif isinstance(mine, dict) and isinstance(theirs, dict):
            value, nested = merge_config(b if isinstance(b, dict) else {}, mine, theirs)
            conflicts.extend(f"{key}.{n}" for n in nested)
        else:
            value = mine
            conflicts.append(key)
        if value is not missing:
            merged[key] = value
    return merged, conflicts


def _merge_with_remote(
    gist_id: str, local_cfg: dict[str, Any], prefer_remote_without_base: bool
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Merge Gist contents into local config/state on disk. Returns (config, state, conflicts)."""
    remote_cfg, remote_state = fetch_private_gist(gist_id)
    mine = strip_secrets(local_cfg)
    conflicts: list[str] = []
    if not remote_cfg:
        merged_cfg = mine
    else:
        remote_cfg = {**DEFAULT_CONFIG, **remote_cfg}
        remote_cfg = strip_secrets(remote_cfg)
        base_file = sync_base_path()
        if base_file.exists():
            base = json.loads(base_file.read_text(encoding="utf-8"))
        else:
            # First sync on this machine: no common ancestor, so one side wins outright
            base = mine if prefer_remote_without_base else remote_cfg
        merged_cfg, conflicts = merge_config(base, mine, remote_cfg)
        write_json_atomic(base_file, remote_cfg)

    merged_cfg["state_gist_id"] = gist_id
    for key in SECRET_CONFIG_KEYS:
        merged_cfg[key] = local_cfg.get(key, "")
    save_config(merged_cfg)

    state = load_state()
    state["triaged"] = merge_triaged(state.get("triaged") or {}, remote_state.get("triaged") or {})
    save_state(state)
    return merged_cfg, state, conflicts


def sync_gist_push(cfg: dict[str, Any] | None = None, create_if_missing: bool = False) -> dict[str, Any]:
    """Merge remote changes into local files, then upload the result.

    The Gist API has no conditional update, so two machines pushing within the same
    second or so can still race. The next push from the overwritten machine restores its records.
    """
    cfg = cfg if cfg is not None else load_config()
    gist_id = (cfg.get("state_gist_id") or "").strip() or find_state_gist()
    conflicts: list[str] = []
    if gist_id:
        cfg, state, conflicts = _merge_with_remote(gist_id, cfg, prefer_remote_without_base=False)
    elif create_if_missing:
        state = load_state()
    else:
        return {"synced": False, "reason": "no state_gist_id configured"}

    contents = {
        GIST_CONFIG_FILENAME: json.dumps(strip_secrets(cfg), indent=2) + "\n",
        GIST_STATE_FILENAME: json.dumps(state, indent=2) + "\n",
    }

    if not gist_id:
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for name, content in contents.items():
                file = Path(tmp) / name
                file.write_text(content, encoding="utf-8")
                paths.append(str(file))
            proc = subprocess.run(
                [
                    "gh",
                    "gist",
                    "create",
                    *paths,
                    "--desc",
                    "redupdit config and triage state (secrets excluded)",
                ],
                capture_output=True,
                text=True,
            )
        if proc.returncode != 0:
            raise RuntimeError(f"gh gist create failed: {proc.stderr.strip()}")
        url = proc.stdout.strip().splitlines()[-1]
        gist_id = url.rstrip("/").split("/")[-1]
        cfg["state_gist_id"] = gist_id
        save_config(cfg)
        write_json_atomic(sync_base_path(), strip_secrets(cfg))
        return {"synced": True, "action": "created", "gist_id": gist_id, "url": url}

    # Update both files via GitHub Gist PATCH API in one request
    proc = subprocess.run(
        ["gh", "api", "--method", "PATCH", f"gists/{gist_id}", "--input", "-"],
        input=json.dumps({"files": {name: {"content": c} for name, c in contents.items()}}),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"gh api PATCH gists/{gist_id} failed: {proc.stderr.strip()}")
    write_json_atomic(sync_base_path(), strip_secrets(cfg))
    return {"synced": True, "action": "updated", "gist_id": gist_id, "config_conflicts": conflicts}


def sync_gist_pull(gist_id: str = "") -> dict[str, Any]:
    local_cfg = load_config()
    configured = (local_cfg.get("state_gist_id") or "").strip()
    gid = gist_id.strip() or configured
    discovered = False
    if not gid:
        gid = find_state_gist()
        discovered = bool(gid)
    if not gid:
        return {"synced": False, "reason": "no state_gist_id configured and no private redupdit Gist found"}
    if gid != configured:
        sync_base_path().unlink(missing_ok=True)  # the base belongs to a different Gist

    _, _, conflicts = _merge_with_remote(gid, local_cfg, prefer_remote_without_base=True)
    return {"synced": True, "gist_id": gid, "discovered": discovered, "config_conflicts": conflicts}


def _dedupe_ci(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for v in values:
        v = v.strip()
        if not v:
            continue
        k = v.lower()
        if k not in seen:
            seen.add(k)
            out.append(v)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage redupdit config, state, and sync.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("paths", help="Print config, state, and cache paths")
    sub.add_parser("show-config", help="Print current config (redacting secrets)")
    sub.add_parser("show-state", help="Print triage state summary")

    p_set = sub.add_parser("set-config", help="Update config values")
    p_set.add_argument("--owners", nargs="*", help="Replace owners list")
    p_set.add_argument("--repo-activity-days", type=int)
    p_set.add_argument("--reddit-window-days", type=int)
    p_set.add_argument("--reddit-source", choices=["auto", "feed", "chrome", "file", "oauth"])
    p_set.add_argument("--reddit-feed-url")
    p_set.add_argument("--default-label")
    p_set.add_argument("--unsave-after-issue", choices=["true", "false"])
    p_set.add_argument("--state-gist-id")
    p_set.add_argument("--add-only", nargs="*", default=[])
    p_set.add_argument("--remove-only", nargs="*", default=[])
    p_set.add_argument("--set-only", nargs="*", help="Replace only_repos allowlist (empty disables allowlist mode)")
    p_set.add_argument("--add-include", nargs="*", default=[])
    p_set.add_argument("--remove-include", nargs="*", default=[])
    p_set.add_argument("--add-exclude", nargs="*", default=[])
    p_set.add_argument("--remove-exclude", nargs="*", default=[])
    p_set.add_argument("--set-exclude", nargs="*", help="Replace exclude_repos list")
    p_set.add_argument("--set-include", nargs="*", help="Replace include_repos list")
    p_set.add_argument("--add-ignore-sub", nargs="*", default=[])
    p_set.add_argument("--remove-ignore-sub", nargs="*", default=[])
    p_set.add_argument("--set-hint", nargs=2, action="append", metavar=("REPO", "HINT"), default=[])
    p_set.add_argument("--remove-hint", action="append", default=[])

    p_rec = sub.add_parser("record", help="Record a triaged Reddit item")
    p_rec.add_argument("--id", required=True, dest="reddit_id")
    p_rec.add_argument("--status", required=True, choices=["created", "skipped"])
    p_rec.add_argument("--repo", default="")
    p_rec.add_argument("--issue-url", default="")
    p_rec.add_argument("--title", default="")
    p_rec.add_argument("--subreddit", default="")
    p_rec.add_argument("--reason", default="")

    p_mark = sub.add_parser("github-markers", help="Find existing redupdit markers in GitHub issues")
    p_mark.add_argument("--owners", nargs="*", default=None)
    p_mark.add_argument("--repo", default="")
    p_mark.add_argument("--backfill", action="store_true", help="Record found issues into local state")

    p_sync = sub.add_parser("sync-gist", help="Sync config (without secrets) and state with a private GitHub Gist")
    p_sync.add_argument("direction", choices=["push", "pull"])
    p_sync.add_argument("--create", action="store_true", help="Create a new private Gist if none is configured")
    p_sync.add_argument("--gist-id", default="", help="Override Gist ID on pull")

    args = parser.parse_args()

    if args.cmd == "paths":
        print(
            json.dumps(
                {
                    "config_exists": config_path().exists(),
                    "config": str(config_path()),
                    "state": str(state_path()),
                    "catalog_cache": str(catalog_cache_path()),
                },
                indent=2,
            )
        )
        return 0

    if args.cmd == "show-config":
        cfg = load_config()
        redacted = dict(cfg)
        if redacted.get("reddit_feed_url"):
            redacted["reddit_feed_url"] = "<configured>"
        redacted["_config_exists"] = config_path().exists()
        redacted["_config_path"] = str(config_path())
        print(json.dumps(redacted, indent=2))
        return 0

    if args.cmd == "show-state":
        st = load_state()
        triaged = st.get("triaged") or {}
        created = sum(1 for v in triaged.values() if v.get("status") == "created")
        skipped = sum(1 for v in triaged.values() if v.get("status") == "skipped")
        print(
            json.dumps(
                {
                    "state_path": str(state_path()),
                    "updated_at": st.get("updated_at", ""),
                    "total_triaged": len(triaged),
                    "created": created,
                    "skipped": skipped,
                },
                indent=2,
            )
        )
        return 0

    if args.cmd == "set-config":
        cfg = load_config()
        if args.owners is not None:
            cfg["owners"] = _dedupe_ci(args.owners)
        if args.repo_activity_days is not None:
            cfg["repo_activity_days"] = args.repo_activity_days
        if args.reddit_window_days is not None:
            cfg["reddit_window_days"] = args.reddit_window_days
        if args.reddit_source is not None:
            cfg["reddit_source"] = args.reddit_source
        if args.reddit_feed_url is not None:
            cfg["reddit_feed_url"] = args.reddit_feed_url.strip()
        if args.default_label is not None:
            cfg["default_label"] = args.default_label.strip()
        if args.unsave_after_issue is not None:
            cfg["unsave_after_issue"] = args.unsave_after_issue == "true"
        if args.state_gist_id is not None:
            cfg["state_gist_id"] = args.state_gist_id.strip()

        if args.set_only is not None:
            cfg["only_repos"] = _dedupe_ci(args.set_only)
        if args.add_only:
            cfg["only_repos"] = _dedupe_ci(list(cfg.get("only_repos") or []) + args.add_only)
        if args.remove_only:
            rem = {x.lower() for x in args.remove_only}
            cfg["only_repos"] = [x for x in (cfg.get("only_repos") or []) if x.lower() not in rem]

        if args.set_include is not None:
            cfg["include_repos"] = _dedupe_ci(args.set_include)
        if args.set_exclude is not None:
            cfg["exclude_repos"] = _dedupe_ci(args.set_exclude)

        if args.add_include:
            cfg["include_repos"] = _dedupe_ci(list(cfg.get("include_repos") or []) + args.add_include)
        if args.remove_include:
            rem = {x.lower() for x in args.remove_include}
            cfg["include_repos"] = [x for x in (cfg.get("include_repos") or []) if x.lower() not in rem]

        if args.add_exclude:
            cfg["exclude_repos"] = _dedupe_ci(list(cfg.get("exclude_repos") or []) + args.add_exclude)
        if args.remove_exclude:
            rem = {x.lower() for x in args.remove_exclude}
            cfg["exclude_repos"] = [x for x in (cfg.get("exclude_repos") or []) if x.lower() not in rem]

        if args.add_ignore_sub:
            clean_subs = [normalize_subreddit(s) for s in args.add_ignore_sub]
            cfg["ignore_subreddits"] = _dedupe_ci(list(cfg.get("ignore_subreddits") or []) + clean_subs)
        if args.remove_ignore_sub:
            rem = {normalize_subreddit(x).lower() for x in args.remove_ignore_sub}
            cfg["ignore_subreddits"] = [
                x for x in (cfg.get("ignore_subreddits") or []) if normalize_subreddit(x).lower() not in rem
            ]

        hints = dict(cfg.get("repo_hints") or {})
        for repo_key, hint_text in args.set_hint:
            hints[repo_key] = hint_text.strip()
        for repo_key in args.remove_hint:
            hints.pop(repo_key, None)
        cfg["repo_hints"] = hints

        saved_path = save_config(cfg)
        redacted = dict(cfg)
        if redacted.get("reddit_feed_url"):
            redacted["reddit_feed_url"] = "<configured>"
        print(json.dumps({"saved": str(saved_path), "config": redacted}, indent=2))
        return 0

    if args.cmd == "record":
        entry = record_triage(
            args.reddit_id,
            args.status,
            repo=args.repo,
            issue_url=args.issue_url,
            title=args.title,
            subreddit=args.subreddit,
            reason=args.reason,
        )
        print(json.dumps({"recorded": args.reddit_id, "entry": entry}, indent=2))
        return 0

    if args.cmd == "github-markers":
        cfg = load_config()
        owners = args.owners if args.owners is not None else list(cfg.get("owners") or [])
        try:
            found, truncated = find_github_markers(owners, repo=args.repo)
        except MarkerLookupError as e:
            print(json.dumps({"status": "lookup_failed", "error": str(e)}, indent=2))
            return 1
        if args.backfill and found:
            st = load_state()
            for rid, info in found.items():
                if rid not in st["triaged"]:
                    st["triaged"][rid] = {
                        "status": "created",
                        "repo": info["repo"],
                        "issue_url": info["url"],
                        "title": info["title"][:160],
                        "triaged_at": utc_now_iso(),
                        "source": "github_marker_backfill",
                    }
            save_state(st)
        print(json.dumps({"count": len(found), "truncated": truncated, "markers": found}, indent=2))
        return 0

    if args.cmd == "sync-gist":
        if args.direction == "push":
            res = sync_gist_push(create_if_missing=args.create)
        else:
            res = sync_gist_pull(gist_id=args.gist_id)
        print(json.dumps(res, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
