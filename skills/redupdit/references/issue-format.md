# GitHub Issue Format & Cross-Repo Idempotency

## Issue Body Template

Keep issues scannable, grounded in the target repository's goals, and self-contained even if the Reddit post is later deleted.

```markdown
## Why this matters for <repo>
1–2 sentences connecting this saved Reddit thread to the repository (feature idea, user pain point, content topic, niche signal, or standard).

## Source
- **Reddit:** [<post title>](<reddit_url>) (`r/<subreddit>`, saved <YYYY-MM-DD>)
- **External link:** <external_url> *(omit if self-post)*

## Key Takeaways
- Bullet points summarizing the original post and (for discussion/Q&A threads) the most useful insights from top comments.

## Suggested Next Step
- Concrete action, experiment, or question to investigate in this repo.

<!-- redupdit:<fullname> -->
```

## Guidelines

- **Rewrite the title for the repo.** Don't copy vague Reddit titles like *"Quick question"* or *"What do you think?"* verbatim—turn them into clear issue titles (e.g., *"Research: Long-term CloudKit pain points reported by Swift developers"*).
- **Synthesize comments on Q&A threads.** If the OP only asked a question, run `fetch_thread.py` and distill the top concrete answers into **Key Takeaways**.
- **Include crossposts.** If `fetch_reddit.py` merged crosspost duplicates, list the alternate subreddit(s) in **Source** and pass `--duplicate-ids` to `create_issue.py` so every duplicate fullname is recorded as triaged.
- **Labels are opt-in and safe.** `create_issue.py` verifies each label exists on the target repo before applying it, so missing labels never cause failures.

## Cross-Repo, Cross-Machine Idempotency

Because `redupdit` files issues across many repositories and can be run from any working directory:

1. **Working-directory independent:** Config (`config.json`) and triage history (`state.json`) live in `~/.config/redupdit/` (or `$REDUPDIT_CONFIG_DIR`), and the repo catalog cache lives in `~/.cache/redupdit/`.
2. **GitHub as source of truth:** `create_issue.py` always appends `<!-- redupdit:<fullname> -->` (e.g., `<!-- redupdit:t3_1abc2de -->`) plus one marker per `--duplicate-ids` entry, and searches your issues before creating one. If that search fails, it files nothing. Only issues authored by your `gh` account count. The check and the create are not atomic and GitHub search can lag, so avoid overlapping runs on two machines. `fetch_reddit.py` also searches across configured owners and backfills any issues created from another machine into local `state.json`.
3. **Optional private Gist sync:** If enabled via `redupdit-setup`, `redupdit_store.py sync-gist pull/push` syncs non-secret config (owners, allowlist/excludes, hints, ignored subreddits) and skipped-item history across machines via a private GitHub Gist (`redupdit-config.json` + `redupdit-state.json`). Nothing personal is ever committed to the skill repo—on a new machine with `gh` authenticated, `sync-gist pull` automatically discovers your private Gist by its canonical filenames via `gh api gists`. Secret fields (`reddit_feed_url`) are stripped before upload. Public Gists are refused. Each push first merges remote changes, using `sync-base.json` (the last synced config) as the common ancestor.
