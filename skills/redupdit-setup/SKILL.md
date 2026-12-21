---
name: redupdit-setup
description: Interactively configure or update redupdit across your GitHub organizations and repositories. Discovers active repos and READMEs, lets you include or exclude specific repos (such as winding-down or client projects), sets routing hints, configures the default date window (90 days), connects your Reddit saved-posts source, and optionally enables private GitHub Gist sync for cross-machine idempotency. Use when setting up redupdit for the first time or changing which repos or subreddits it targets.
---

# redupdit Setup

Configure or update `~/.config/redupdit/config.json` interactively. Requires the companion [redupdit](../redupdit/SKILL.md) skill (both live together in `skills/`).

Resolve script paths below relative to `../redupdit/scripts/` from this skill's directory (`<scripts-dir>`).

## Steps

### 1. Inspect current config and available GitHub owners

```sh
python3 <scripts-dir>/redupdit_store.py show-config
python3 <scripts-dir>/discover_repos.py --list-owners
```

If `_config_exists` is `false`, first check whether this GitHub account already has a private `redupdit` Gist on another machine (`python3 <scripts-dir>/redupdit_store.py sync-gist pull`). If found, offer to reuse or update it. If `_config_exists` is `true`, summarize the current settings briefly and ask whether the user wants a full reconfiguration or only to tweak specific settings (e.g., excluding a repo, adding a hint, changing the date window, or switching Reddit source).

### 2. Choose GitHub owners and activity window

Ask the user:
1. **GitHub owners/orgs** to include (present the discovered `user` + `orgs` as checkboxes).
2. **Activity window** for both repo discovery and Reddit triage:
   - **Last 90 days (Recommended)**
   - Last 30 days
   - Last 180 days
   - Custom / all

### 3. Scan repos and pick includes / excludes

Fetch all non-archived repos for the chosen owners within the window (showing any currently excluded repos too):

```sh
python3 <scripts-dir>/discover_repos.py \
  --owners <owner1> <owner2> \
  --days <days> \
  --show-excluded \
  --refresh \
  --format compact
```

Present the discovered repos concisely (grouped by category if there are many) and ask the user:
1. **Allowlist vs. denylist mode:**
   - **Allowlist (`only_repos`) — recommended when targeting a small subset of many repos:** pick the exact repos where Reddit items are allowed to go (e.g., specific product/app repos, content ops, research, standards).
   - **Denylist (`exclude_repos`) — recommended when most active repos are fair game:** keep all active repos in the window and exclude winding-down projects, archived-in-spirit repos, client docs, private data repos, or meta repos (e.g., `.github`, `homebrew-tap`).
2. **Older repos to include** (optional): ask if any repo pushed *earlier* than the window should be included (added to `only_repos` in allowlist mode, or `include_repos` in denylist mode).
3. **Routing hints** (optional): highlight target repos with blank/vague READMEs or broad scope (e.g., content ops, app-idea research, private apps) and offer to save 1-line `repo_hints` describing *what kinds of Reddit saves* belong there.

### 4. Configure Reddit source and verify it works

Present the Reddit source options from [reddit-sources.md](../redupdit/references/reddit-sources.md):
- **`feed` (Recommended cross-platform):** Private Reddit JSON/RSS feed URL from `https://www.reddit.com/prefs/feeds/` ("your saved links"). Recommend setting `REDDIT_SAVED_FEED_URL` in the shell environment (or saving it locally in `~/.config/redupdit/config.json`, chmod 600, never synced to Gists).
- **`chrome` (macOS, full history up to 1,000 items):** Reads directly from a logged-in `reddit.com` tab in Google Chrome via built-in `osascript` (requires Chrome menu **View → Developer → Allow JavaScript from Apple Events**).
- **`file`:** Local JSON export or Reddit GDPR `saved_posts.csv`.
- **`oauth`:** Reddit OAuth env vars (`REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_REFRESH_TOKEN`).

Save the configuration:

```sh
python3 <scripts-dir>/redupdit_store.py set-config \
  --owners <owner1> ... \
  --repo-activity-days <days> \
  --reddit-window-days <days> \
  --set-only <repo1> <repo2> ... \
  --set-exclude <excluded1> ... \
  --set-include <extra1> ... \
  --set-hint <owner/repo> "<routing hint>" \
  --reddit-source <source>
```

Then run a read-only smoke test to confirm both GitHub discovery and Reddit fetching work:

```sh
python3 <scripts-dir>/discover_repos.py --refresh --format compact | head -n 20
python3 <scripts-dir>/fetch_reddit.py --limit 5 --no-github-check --format compact
```

If the source is `file`, ask for the export path and add `--file <path>` to the `fetch_reddit.py` command.

### 5. Optional defaults: labels, unsaving, ignored subreddits, and cross-machine sync

Ask briefly about four optional defaults (keep recommended defaults fast to accept):
1. **Ignore subreddits:** Show any obviously personal subreddits seen in the smoke test and offer to add them (`--add-ignore-sub`).
2. **Default issue label:** None by default, or e.g. `from-reddit` (only applied on repos where that label already exists).
3. **Unsave on Reddit after filing:** Default `false` (safer; relies on local state + GitHub markers).
4. **Cross-machine sync (private GitHub Gist):** Explain in plain English that every created issue already contains a hidden HTML comment (`<!-- redupdit:t3_... -->`) checked before filing so later runs, even from another machine, don't file it again, while enabling a private Gist also syncs your `config.json` (excluding secret feed URLs) and skipped-post history across machines:

   ```sh
   python3 <scripts-dir>/redupdit_store.py sync-gist push --create
   ```

### 6. Finish

Print the saved config summary (`redupdit_store.py show-config`) and tell the user they can now run `redupdit` from **any folder** to triage their saved posts.
