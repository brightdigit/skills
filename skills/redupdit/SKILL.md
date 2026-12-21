---
name: redupdit
description: Triage saved Reddit posts and comments into GitHub issues across your configured repositories. Discovers active repos and READMEs via GitHub GraphQL, pulls recent untriaged Reddit saves (default 90-day window), proposes repo assignments for approval, enriches discussion threads with top comments, and creates idempotent GitHub issues. Use when asked to triage saved Reddit posts, turn Reddit bookmarks into GitHub issues, or run redupdit.
---

# redupdit

Turn saved Reddit posts into actionable GitHub issues across multiple repositories—without hardcoding repos or duplicating issues across runs or machines.

**Run from anywhere.** All config, triage state, and repo caches live in user-level XDG paths (`~/.config/redupdit/` and `~/.cache/redupdit/`), never in the current working directory. Every created issue also embeds an invisible `<!-- redupdit:<fullname> -->` marker checked on GitHub before filing.

Resolve script paths below relative to this skill's directory (`<skill-dir>`).

## Prerequisites

- Authenticated `gh` CLI (`gh auth status`)
- Python 3 (stdlib only—no `pip install`)
- Configuration initialized via [redupdit-setup](../redupdit-setup/SKILL.md)

## Steps

### 1. Check config and sync state

```sh
python3 <skill-dir>/scripts/redupdit_store.py show-config
```

- If `_config_exists` is `false`, first try pulling an existing private Gist from this GitHub account (auto-discovers any Gist containing `redupdit-config.json` / `redupdit-state.json` via `gh`, so a second machine needs zero manual Gist IDs):

```sh
python3 <skill-dir>/scripts/redupdit_store.py sync-gist pull
```

- If config still does not exist or `owners` is empty, stop and run the [redupdit-setup](../redupdit-setup/SKILL.md) workflow first.
- If `state_gist_id` is configured and you did not just pull above, pull remote state so skips and settings from other machines are merged.

### 2. Load active repo catalog

```sh
python3 <skill-dir>/scripts/discover_repos.py --format compact
```

- Fetches active non-archived repos (default: pushed within `repo_activity_days`, 90d) plus README summaries via GraphQL and caches them for 24 hours. Pass `--refresh` if the user recently added or changed repos.
- Respects `only_repos` (allowlist mode when non-empty), `include_repos`, `exclude_repos`, and `repo_hints` from `~/.config/redupdit/config.json`.

### 3. Fetch untriaged saved Reddit items

```sh
python3 <skill-dir>/scripts/fetch_reddit.py --format compact
```

- If `reddit_source` is `file`, ask the user for the export path and add `--file <path>` (the path is not stored in config).
- Uses the configured source (`feed`, `chrome`, `file`, or `oauth`; see [reddit-sources.md](./references/reddit-sources.md) if the source fails or needs setup).
- Applies a **90-day sliding window** (`reddit_window_days`) that scans every fetched item, keeps short runs of older posts (likely saved recently), and drops runs of 5 or more consecutive old posts. Override with `--days N` or `--days 0` (all) or `--limit N` when requested.
- Automatically checks local `state.json` **and** GitHub `<!-- redupdit:... -->` markers on your own issues across configured owners, filters `ignore_subreddits`, and collapses crosspost duplicates.
- Relay any `WARNING:` lines to the user, and note the `Reddit account:` line; unsaving needs it.

If 0 items are ready to triage, report the summary counts (already triaged, ignored subreddits, outside window) and stop.

### 4. Classify and propose a triage plan

Read the compact repo catalog and untriaged Reddit items, then classify every item into one of three groups:

1. **Matched by repo** — clear fit for a specific `owner/repo`. Provide:
   - Item number, subreddit, and short title
   - Proposed issue title and type (`research`, `feature-idea`, `content-idea`, `bug/pain-point`, `docs/standards`)
   - 1-line rationale explaining *why* it belongs in that repo
   - Note `(enrich comments)` if it is a Q&A or discussion thread where the real value lives in the comments
2. **Ambiguous / multi-repo** — plausible fit for 2+ repos (list the top options and why).
3. **Skip / personal** — not relevant to any repo. Group recurring personal subreddits and suggest adding them to `ignore_subreddits`.

**Never create GitHub issues without user approval.** Present the grouped table and ask which items to create, reassign, or skip (and whether to add suggested personal subreddits to `ignore_subreddits`).

### 5. Enrich, create issues, and record state

For each **approved** item:

1. If it is a Q&A or discussion thread (or has `num_comments >= 5` and thin post text), pull the full post and top comments first:

   ```sh
   python3 <skill-dir>/scripts/fetch_thread.py "<reddit_url>" --comments 8 --format compact
   ```

2. Draft a concise, high-signal issue following [issue-format.md](./references/issue-format.md), then file it idempotently via stdin:

   ```sh
   python3 <skill-dir>/scripts/create_issue.py \
     --repo owner/repo \
     --reddit-id t3_abc123 \
     --subreddit swift \
     --title "Concise actionable title" \
     --body-file - <<'EOF'
   ...issue body...
   EOF
   ```

   Pass `--duplicate-ids t3_...` with the IDs from the item's `[duplicate-ids: ...]` note if crossposts were merged into it. Pass `--dry-run` first if the user asks for a preview.

   If the result is not `created`:
   - `already_exists_local` / `already_exists_github`: report the existing issue link.
   - `lookup_failed`: nothing was filed because GitHub could not be checked for duplicates. Retry later; do not file by hand.
   - `repo_not_eligible`: `only_repos` / `exclude_repos` rule the repo out. Pass `--allow-excluded` only if the user explicitly confirms that repo.

   File items one at a time, and don't run redupdit on two machines at once: the duplicate check and the create are separate steps, so overlapping runs can file the same item twice.

3. For every **skipped** item the user confirmed, record it so future runs won't re-surface it:

   ```sh
   python3 <skill-dir>/scripts/redupdit_store.py record \
     --id t3_abc123 --status skipped --subreddit lansing --title "..." --reason "personal"
   ```

4. If the user approved adding subreddits to `ignore_subreddits`:

   ```sh
   python3 <skill-dir>/scripts/redupdit_store.py set-config --add-ignore-sub lansing bluey
   ```

5. If `unsave_after_issue` is `true` (or the user asks to unsave created items):

   ```sh
   python3 <skill-dir>/scripts/fetch_reddit.py --unsave t3_abc123 --account <reddit-username>
   ```

   Use the `Reddit account` reported in step 3. If none was reported (`file` source), ask the user which account the export came from. The command refuses to act if Chrome is logged into a different account, and exits non-zero if any item fails. Filed items don't reappear in later runs, so list any `failed` IDs in the final report with the command to retry them.

6. If `state_gist_id` is configured, push updated state/config (secrets are automatically stripped). Changes from other machines are merged in first; if `config_conflicts` is not empty, tell the user which settings kept this machine's value:

   ```sh
   python3 <skill-dir>/scripts/redupdit_store.py sync-gist push
   ```

### 6. Finish

Report a compact summary:
- Created issues (clickable links grouped by repo)
- Counts of skipped items, newly ignored subreddits, and any duplicates caught
- Any saves that could not be unsaved, with the retry command
- Remind the user they can rerun [redupdit-setup](../redupdit-setup/SKILL.md) anytime to exclude winding-down repos, add routing hints, or adjust the date window.
