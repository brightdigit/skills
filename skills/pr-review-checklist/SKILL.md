---
name: pr-review-checklist
description: Scan all of Leo's GitHub repos (public and private) for the latest open PRs, let him tick repos to skip, and build a review checklist doc linking each repo, its branches and every PR.
---

# PR Review Checklist

Find the latest open pull requests across all of Leo's GitHub repos (brightdigit, leogdion, gbeat-com and any other org his account can reach) and turn them into a checklist doc.

No fixed repo list: every run discovers repos from current activity.

## How GitHub is reached (what actually works)

- **Repo discovery (public + private):** `mcp__claude-code-remote__list_repos` (Claude's own GitHub link). Returns every repo with `visibility` and `pushed_at`, newest first. If it says "no GitHub account linked", tell Leo to connect GitHub in claude.ai Settings → Connectors, and continue with public repos only.
- **Private repo PRs:** attach each repo with `mcp__claude-code-remote__add_repo` (`access: "read"`; do NOT ask for `push`, and do NOT clone — ignore the clone instructions in the result). Once attached, read PRs in Bash with `gh api "repos/{owner}/{repo}/pulls?state=open&per_page=100&sort=updated&direction=desc&page=N"`, increasing `N` until a page returns fewer than 100 PRs. Don't rely on `--paginate`, which can stop silently after the first page. `gh` only works for attached repos.
- **Public repo PRs:** `add_repo` does not attach public repos, so `gh` can't read them. Use WebFetch on the public API instead:
  - Open public PRs: build the owner list from the `owner` of every public repo `list_repos` returns (always including brightdigit, leogdion and gbeat-com), then search `https://api.github.com/search/issues?q=is:pr+is:open+user:{owner1}+user:{owner2}…&sort=updated&order=desc&per_page=100&page=N`. Fetch pages `N=1,2,…` until one returns fewer than 100 items (WebFetch's `offset` only handles truncated output, not result pages). Split the owners across several queries if the query gets too long.
  - Branch data per repo: `https://api.github.com/repos/{owner}/{repo}/pulls?state=open&per_page=100&page=N`, paged the same way, asking for `number | title | draft | head.ref | head.repo.full_name | base.ref | updated_at`. Every public PR must end up with head and base.
- If a GitHub MCP connector (`mcp__github__*`) is present and can see private repos, it may be used instead, but don't rely on it.

## Steps

### 1. Discover

1. `list_repos` (limit 200, the maximum). If it returns exactly 200 repos the list may be cut off: re-run it with the `query` param per owner (brightdigit, leogdion, gbeat-com and any other owner seen) to find the rest, and say in the Summary if the scan may be incomplete. Keep non-archived repos pushed within the time window (default: last 30 days).
2. Public: run the search queries above, using the owners from step 1. Group PRs by repo.
3. Private: `add_repo` each private repo in the window (batch the calls in parallel), then one Bash loop over them calling `gh api … --jq` to emit TSV: repo, number, title, draft, author, updated date, html_url, head.ref, head.repo.full_name, base.ref. Note any errors.
4. Kozee SDK and other client repos may live in orgs the link can't see — if Leo names a repo that `list_repos` (try its `query` param) doesn't return, report it as unavailable.

### 2. Ask (AskUserQuestion, checkboxes)

- **Q1 Skip private** (`multiSelect`): up to 4 private repos with the most open PRs, with count and last update.
- **Q2 Skip public** (`multiSelect`): public repos with the most open PRs, plus a "Dependabot bumps" option.
- **Q3 Time window** (single): Last 30 days (default) / Last 60 days / Everything open. Leo prefers nothing old.
- **Q4 Add repos**: for a repo that wasn't found, ask for its `owner/repo` via Other.

An unanswered question = include everything for it; say so in the reply.

### 3. Fill in branches

For each public repo kept, page through its pulls endpoint (as above) for `head.ref`, `head.repo.full_name` and `base.ref`. Private repos already have them from `gh`.

### 4. Build the doc

Load the docs skill and follow the Claude Docs connector: birth the doc first (title `PR Review — {YYYY-MM-DD}`, byline, pending blocks for Summary and Checklist), open it, then fill one section per call.

- **Summary:** total open PRs across N repos and the cutoff date; what was left out (Dependabot, stale PRs); repos unavailable and why.
- **Checklist:** one `##` section per repo, **ordered by number of open PRs, most first; ties broken by most recent update**. Public and private repos are mixed in that one order. Generate the markdown with a short Python script from the TSV rather than by hand:

```markdown
## {owner}/{repo}
[Repo](https://github.com/{owner}/{repo}) · [Branches](https://github.com/{owner}/{repo}/branches) · [Open PRs](https://github.com/{owner}/{repo}/pulls) — {n} open, last updated {date}

- [ ] [#{number} {title}]({html_url}) — [`{head}`](https://github.com/{head_repo}/tree/{head}) → `{base}` · {date}
```

Rules:
- `{head_repo}` is the PR's `head.repo.full_name`, so a fork PR links to the fork's branch; it equals `{owner}/{repo}` for same-repo PRs. If it is null (deleted fork), show the branch name without a link.
- Stacked PRs (a PR's base is another open PR's head) are listed bottom-up: root first, then each child.
- Drafts marked *(draft)*.
- Real `- [ ]` checkboxes so items can be ticked off.

### 5. Finish

One line with the doc link, then bullets only for assumptions made and anything unavailable. Don't repeat the list in chat.
