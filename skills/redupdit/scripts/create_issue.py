#!/usr/bin/env python3
"""Create a GitHub issue from a saved Reddit post with built-in idempotency.

Avoids duplicate issues across sequential runs, including from other machines, by:
  1. Checking local ~/.config/redupdit/state.json
  2. Searching your GitHub issues for <!-- redupdit:<fullname> -->, stopping if the search fails
  3. Embedding a marker for the item and each merged crosspost in the created issue body

The check and the create are not atomic, and GitHub search can lag behind new issues, so
overlapping runs for the same item on two machines can still both file it.

Also enforces only_repos / exclude_repos, and only passes labels that exist in the target repo.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from redupdit_store import (  # noqa: E402
    MarkerLookupError,
    find_github_markers,
    load_config,
    load_state,
    record_triage,
    sync_gist_push,
)


def repo_has_label(repo: str, label: str) -> bool:
    if not label:
        return False
    proc = subprocess.run(
        ["gh", "label", "list", "--repo", repo, "--search", label, "--json", "name"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return False
    try:
        labels = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return False
    return any((lb.get("name") or "").lower() == label.lower() for lb in labels)


def repo_ineligible_reason(repo: str, cfg: dict) -> str:
    """Apply the same only_repos / exclude_repos rules as the repo catalog."""
    names = {repo.lower(), repo.lower().split("/")[-1]}
    only = {x.lower() for x in (cfg.get("only_repos") or [])}
    if only and not names & only:
        return "not in only_repos"
    if names & {x.lower() for x in (cfg.get("exclude_repos") or [])}:
        return "listed in exclude_repos"
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="Idempotently create a GitHub issue from a Reddit post.")
    parser.add_argument("--repo", required=True, help="Target repository (owner/repo)")
    parser.add_argument("--reddit-id", required=True, help="Reddit fullname (e.g. t3_1abc2de)")
    parser.add_argument("--title", required=True, help="GitHub issue title")
    parser.add_argument("--body", default="", help="GitHub issue body (markdown)")
    parser.add_argument("--body-file", default="", help="Read body from file (or '-' for stdin)")
    parser.add_argument("--subreddit", default="", help="Source subreddit for state record")
    parser.add_argument("--label", action="append", default=[], help="Label(s) to apply if present on repo")
    parser.add_argument("--duplicate-ids", nargs="*", default=[], help="Crosspost duplicate fullnames to also mark triaged")
    parser.add_argument("--force", action="store_true", help="Skip local state check (still checks the target repo on GitHub)")
    parser.add_argument(
        "--allow-excluded", action="store_true", help="File even if only_repos/exclude_repos rule out the repo"
    )
    parser.add_argument("--dry-run", action="store_true", help="Print what would be created without calling gh")
    args = parser.parse_args()

    cfg = load_config()
    body = args.body
    if args.body_file:
        if args.body_file == "-":
            body = sys.stdin.read()
        else:
            body = Path(args.body_file).read_text(encoding="utf-8")

    duplicate_ids = [d for d in dict.fromkeys(args.duplicate_ids) if d and d != args.reddit_id]
    markers = [f"<!-- redupdit:{fid} -->" for fid in [args.reddit_id, *duplicate_ids]]
    missing = [m for m in markers if m not in body]
    if missing:
        body = f"{body.rstrip()}\n\n" + "\n".join(missing) + "\n"

    def record_duplicates(repo: str, issue_url: str) -> None:
        if args.dry_run:
            return
        triaged = load_state().get("triaged") or {}
        for dup_id in duplicate_ids:
            if (triaged.get(dup_id) or {}).get("status") == "created":
                continue
            record_triage(
                dup_id,
                "created",
                repo=repo,
                issue_url=issue_url,
                title=args.title,
                subreddit=args.subreddit,
                reason=f"crosspost duplicate of {args.reddit_id}",
            )

    # 1. Local state check
    if not args.force:
        st = load_state()
        existing = (st.get("triaged") or {}).get(args.reddit_id)
        if existing and existing.get("status") == "created":
            # A previous run may have stopped before recording the crossposts
            record_duplicates(existing.get("repo", ""), existing.get("issue_url", ""))
            print(
                json.dumps(
                    {
                        "status": "already_exists_local",
                        "reddit_id": args.reddit_id,
                        "repo": existing.get("repo", ""),
                        "issue_url": existing.get("issue_url", ""),
                    },
                    indent=2,
                )
            )
            return 0

    # 2. GitHub marker check (cross-machine safety net). Looks in every repo, because another
    # machine may have filed the item elsewhere; --force narrows it to the target repo.
    try:
        found, _ = find_github_markers([], repo=args.repo if args.force else "", reddit_id=args.reddit_id)
    except MarkerLookupError as e:
        print(json.dumps({"status": "lookup_failed", "reddit_id": args.reddit_id, "error": str(e)}, indent=2))
        return 1
    info = found.get(args.reddit_id.lower())
    if info:
        if not args.dry_run:
            record_triage(
                args.reddit_id,
                "created",
                repo=info["repo"] or args.repo,
                issue_url=info["url"],
                title=args.title,
                subreddit=args.subreddit,
            )
        record_duplicates(info["repo"] or args.repo, info["url"])
        print(
            json.dumps(
                {
                    "status": "already_exists_github",
                    "reddit_id": args.reddit_id,
                    "repo": info["repo"] or args.repo,
                    "issue_url": info["url"],
                },
                indent=2,
            )
        )
        return 0

    # 3. Enforce current routing policy (the approved plan may come from a stale catalog)
    ineligible = repo_ineligible_reason(args.repo, cfg)
    if ineligible and not args.allow_excluded:
        print(json.dumps({"status": "repo_not_eligible", "repo": args.repo, "reason": ineligible}, indent=2))
        return 1

    # 4. Resolve labels safely
    requested_labels = list(args.label)
    if not requested_labels and cfg.get("default_label"):
        requested_labels.append(cfg["default_label"])
    applied_labels = [lb for lb in requested_labels if repo_has_label(args.repo, lb)]

    if args.dry_run:
        print(
            json.dumps(
                {
                    "status": "dry_run",
                    "repo": args.repo,
                    "reddit_id": args.reddit_id,
                    "title": args.title,
                    "labels": applied_labels,
                    "body": body,
                },
                indent=2,
            )
        )
        return 0

    # 5. Create GitHub issue
    cmd = ["gh", "issue", "create", "--repo", args.repo, "--title", args.title, "--body", body]
    for lb in applied_labels:
        cmd.extend(["--label", lb])

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"gh issue create failed: {proc.stderr.strip()}")
    issue_url = proc.stdout.strip().splitlines()[-1]

    # 6. Record in local state (plus any crosspost duplicate IDs)
    record_triage(
        args.reddit_id,
        "created",
        repo=args.repo,
        issue_url=issue_url,
        title=args.title,
        subreddit=args.subreddit,
    )
    record_duplicates(args.repo, issue_url)

    gist_synced = False
    if cfg.get("state_gist_id"):
        try:
            sync_gist_push(cfg)
            gist_synced = True
        except RuntimeError:
            gist_synced = False

    print(
        json.dumps(
            {
                "status": "created",
                "repo": args.repo,
                "reddit_id": args.reddit_id,
                "issue_url": issue_url,
                "labels": applied_labels,
                "gist_synced": gist_synced,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
