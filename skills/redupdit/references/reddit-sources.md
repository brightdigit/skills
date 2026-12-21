# Reddit Saved-Post Sources

`fetch_reddit.py` supports four pluggable sources via `--source auto|feed|chrome|file|oauth`. Choose the one that best fits your OS and workflow.

## 1. `feed` — Private Reddit JSON/RSS Feed (Best cross-platform default)

Works on macOS, Linux, Windows, and headless/remote sessions with zero OAuth setup.

1. Open `https://www.reddit.com/prefs/feeds/` while signed in.
2. Under **private listings → your saved links**, copy the **JSON** link (an RSS link also works; `fetch_reddit.py` automatically prefers `.json` and falls back to Atom XML).
3. Either export it in your shell profile (recommended so it stays out of config files):
   ```sh
   export REDDIT_SAVED_FEED_URL="https://www.reddit.com/saved.json?feed=...&user=..."
   ```
   Or store it locally in `~/.config/redupdit/config.json` (`0600` permissions; automatically stripped before any Gist sync):
   ```sh
   python3 scripts/redupdit_store.py set-config --reddit-source feed --reddit-feed-url "<url>"
   ```

**Trade-off:** Read-only (cannot unsave) and capped at recent saves (~25–100 items depending on Reddit's feed response).

## 2. `chrome` — Logged-in Google Chrome Tab (Best for macOS full history)

Uses macOS's built-in `osascript` to query Reddit's same-origin `/user/<you>/saved.json` from an already-logged-in Chrome tab. Requires no third-party CLI, no OAuth app, and no cookie scraping.

1. Open `https://www.reddit.com/saved/` in Google Chrome while logged in.
2. In Chrome's **macOS top menu bar** (not DevTools settings), enable:
   **View → Developer → Allow JavaScript from Apple Events**
3. Configure:
   ```sh
   python3 scripts/redupdit_store.py set-config --reddit-source chrome
   ```

**Pros:** Full pagination (up to Reddit's 1,000-item saved cap), works around public JSON rate limits for comment fetching, and supports optional `--unsave`.

## 3. `file` — Manual Export (Universal fallback)

Pass `--file /path/to/export.json` or `--file /path/to/saved_posts.csv`:

- **From any browser (DevTools Console on `https://www.reddit.com`):**
  ```js
  (async () => {
    const me = await fetch('/api/me.json').then(r => r.json());
    const base = me?.data?.name ? `/user/${me.data.name}/saved.json` : '/saved.json';
    let after = null, items = [];
    do {
      const url = `${base}?limit=100&raw_json=1${after ? '&after=' + after : ''}`;
      const res = await fetch(url).then(r => r.json());
      items.push(...(res?.data?.children || []));
      after = res?.data?.after;
      await new Promise(r => setTimeout(r, 350));
    } while (after);
    const blob = new Blob([JSON.stringify(items, null, 2)], {type: 'application/json'});
    Object.assign(document.createElement('a'), {href: URL.createObjectURL(blob), download: 'reddit-saved.json'}).click();
    console.log(`Downloaded ${items.length} saved items`);
  })();
  ```
- **From Reddit Data Request (GDPR):** Request your archive at `https://www.reddit.com/settings/data-request` and pass `saved_posts.csv` or `saved_comments.csv`.

## 4. `oauth` — Reddit OAuth API (Optional)

Set environment variables:
- `REDDIT_CLIENT_ID`
- `REDDIT_CLIENT_SECRET`
- `REDDIT_REFRESH_TOKEN` (or `REDDIT_USERNAME` + `REDDIT_PASSWORD` for script apps)

Then set `--reddit-source oauth`.

## Why a sliding date window instead of a strict cutoff?

Reddit's saved endpoint returns items in **newest-saved-first** order, but exposes only each post's `created_utc` (not when you saved it). If you saved a 2018 post yesterday, a strict `created_utc >= now - 90d` filter would drop it.

`fetch_reddit.py` therefore scans the whole list newest-saved-first and drops only runs of `--stale-streak` (default 5) or more consecutive posts older than `--days` (default 90). This keeps recently-saved older posts while cutting off legacy backlogs cleanly.
