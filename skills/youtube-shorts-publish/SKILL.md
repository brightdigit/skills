---
name: youtube-shorts-publish
description: Inventory, inspect, retitle, describe, schedule, and link Related Video for draft YouTube Shorts cut from a podcast episode using YouTube Studio in Chrome. Includes an 8-frame video montage verifier and reliable Studio DOM automation patterns.
---

# YouTube Shorts Publish (YouTube Studio via Chrome)

Automate inspecting, retitling, describing, scheduling, and linking draft YouTube Shorts in YouTube Studio from Chrome (via Chrome DevTools MCP or Claude in Chrome).

## Prerequisites & Inputs

- **Chrome** signed into YouTube Studio for the target channel.
- **Corrected episode transcript** (`.srt` or `.txt`) for exact terminology and quote verification.
- **Confirm up front:**
  - Episode number, guest name, and guest YouTube `@handle` + channel URL (if they have one)
  - Full-episode YouTube video ID and canonical episode URL
  - Premiere/release date, schedule cadence (e.g., weekdays 9:00 AM local time, spaced 2–3 days apart), and max clip count (default: keep it selective, e.g. 1–3 strongest clips rather than flooding the channel)
  - Channel-specific description template or hashtag policy

---

## Order of Work

1. Inventory draft Shorts in YouTube Studio
2. Verify what each clip actually says (never trust auto-generated titles)
3. Select the strongest non-redundant clips (prioritizing guest-taggable clips when the guest has a YouTube channel)
4. Draft titles + descriptions
5. **Present the shortlist and schedule table — wait for user approval before editing Studio**
6. Apply titles, descriptions, and schedules in YouTube Studio
7. Set Related Video (only after the full episode is **public**)
8. Run a reload verification sweep

---

## 1. Inventory Drafts

Open YouTube Studio → **Content → Shorts** filtered to drafts. Extract each draft's video ID (embedded in row thumbnail `src`) and current title:

```js
const rows = [...document.querySelectorAll('ytcp-video-row')];
rows.map(r => {
  const img = r.querySelector('img');
  const m = ((img && img.src) || '').match(/\/vi\/([\w-]{11})\//);
  const t = (r.querySelector('#video-title') || {}).textContent || '';
  return (m ? m[1] : '?') + '|' + t.trim();
}).join('\n');
```

Each draft's edit page is `https://studio.youtube.com/video/<ID>/edit`.

## 2. Inspect What Each Clip Actually Says

**Never trust auto-generated draft titles** — clip tools frequently mishear proper nouns or summarize the wrong point. If local clip transcripts aren't available, open the draft's edit page and render an 8-frame `<video>` canvas montage overlay, then take a screenshot to read burned-in captions and verify speakers:

```js
await (async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  let v = null;
  for (let i = 0; i < 40; i++) {
    v = [...document.querySelectorAll('video')].find(x => x.duration > 1);
    if (v && v.videoWidth > 0) break;
    await wait(500);
  }
  if (!v) return 'no video';
  v.pause();
  const d = v.duration, N = 8, W = v.videoWidth, H = v.videoHeight, cols = 4, rows = Math.ceil(N / cols);
  const OFFSET = 0.6;
  const c = document.createElement('canvas');
  c.width = W * cols; c.height = H * rows;
  const ctx = c.getContext('2d');
  const times = Array.from({ length: N }, (_, i) =>
    Math.max(0.2, Math.min(d - 0.2, OFFSET + i * (d - 1.2) / (N - 1)))
  );
  for (let i = 0; i < N; i++) {
    await new Promise(res => {
      let done = false;
      const h = () => { if (done) return; done = true; v.removeEventListener('seeked', h); res(); };
      v.addEventListener('seeked', h);
      v.currentTime = times[i];
      setTimeout(() => { if (!done) { done = true; res(); } }, 2500);
    });
    await wait(150);
    const cx = (i % cols) * W, cy = Math.floor(i / cols) * H;
    ctx.drawImage(v, cx, cy, W, H);
    ctx.strokeStyle = 'red'; ctx.lineWidth = 3; ctx.strokeRect(cx, cy, W, H);
    ctx.fillStyle = 'red'; ctx.font = 'bold 28px sans-serif';
    ctx.fillText(times[i].toFixed(1) + 's', cx + 8, cy + 30);
  }
  let ov = document.getElementById('__montov'); if (ov) ov.remove();
  ov = document.createElement('div'); ov.id = '__montov';
  ov.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:#111;display:flex;align-items:center;justify-content:center';
  c.style.cssText = 'max-width:100vw;max-height:100vh';
  ov.appendChild(c); document.body.appendChild(ov);
  return 'ok dur=' + d.toFixed(1);
})()
```

Dismiss the overlay afterward with `document.getElementById('__montov')?.remove()`.

## 3. Select Clips & Draft Metadata

**Selection & redundancy check**
- Drop duplicates, short fragments that are subsets of a stronger clip, and overlapping mashups.
- Prefer clips with a strong standalone hook in the first 3 seconds and clips featuring a guest who has an active YouTube channel to tag.
- Note once if any chosen Short has a visible typo in burned-in captions (burned-in captions cannot be edited in Studio).

**Titles**
- Do **not** reuse the full episode title.
- Keep under 100 characters with the main hook inside the **first ~40 characters** (mobile truncation cutoff).
- Lead with the surprising claim or concrete tension rather than a generic topic label.
- Weave 1–2 topic hashtags naturally only if they fit — never append a spammy tag wall to the title.
- Check every proper noun and technical term against the corrected episode transcript.

**Descriptions**
- When the guest has a YouTube channel, tag them (`<Guest Name> (@handle)`) and include their channel URL above the episode link.
- Link to the canonical episode page (or full video URL per show policy).

```text
<One concrete sentence summarizing what the clip argues, crediting <Guest Name> (@guestHandle).>

<Guest Name> on YouTube: <guest YouTube URL>
Full episode: <canonical episode URL>
#TopicTag1 #TopicTag2 #ShowTag
```

*(Omit `(@guestHandle)` and the `on YouTube:` line if the guest has no YouTube channel.)*

## 4. Approval Gate

Present a compact table for the selected drafts: `Video ID | Current draft title | Proposed title | Transcript timecode | Scheduled slot`. **Wait for user approval before modifying anything in YouTube Studio.**

## 5. Apply Title, Description, and Schedule

Navigate to `https://studio.youtube.com/video/<ID>/edit`, wait for the editor to load, and populate fields via DOM (avoid raw keyboard typing tools, which can double-fire in Studio's Polymer inputs):

```js
const set = (i, t) => {
  const e = [...document.querySelectorAll('#textbox[contenteditable="true"]')][i];
  e.focus();
  document.execCommand('selectAll', false, null);
  document.execCommand('insertText', false, t);
};
// index 0 = title, index 1 = description

const btn = txt => {
  const b = [...document.querySelectorAll('ytcp-button')]
    .find(x => x.offsetParent && (x.innerText || '').trim() === txt);
  if (!b) return false;
  (b.querySelector('button, div#button') || b).click();
  return true;
};
```

Save metadata (`btn('Save')`, wait ~5s), then open draft scheduling (`btn('Edit draft')`, wait ~6s) and jump to the **Visibility** step:

```js
const el = [...document.querySelectorAll('*')].filter(e =>
  e.children.length === 0 && (e.textContent || '').trim() === 'Visibility' && e.offsetParent
);
el[el.length - 1].click();
await wait(2500);
const sc = document.querySelector('#second-container');
(sc.querySelector('ytcp-icon-button, tp-yt-paper-icon-button') || sc.querySelector('.early-access-header')).click();
await wait(1500);
const t = sc.querySelector('ytcp-dropdown-trigger');
(t.querySelector('.left-container, div') || t).click();
```

- **Date:** click the calendar day cell directly (typing into the date text box does not commit in Studio).
- **Time:** set via `Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set` followed by dispatching `input`, `change`, and `blur` events (e.g. `'9:00 AM'`).
- Click `btn('Schedule')` and confirm the "Video scheduled" toast/dialog.

## 6. Link Related Video (After Full Episode Is Public)

**YouTube Studio's Related Video picker only lists PUBLIC videos.** If the full episode is still unlisted or scheduled, finish step 5 first and run this pass once the full episode goes public:

```js
await (async () => {
  const QUERY = 'GUEST_OR_TITLE_KEYWORD'; // short unique substring (picker truncates long titles)
  const wait = ms => new Promise(r => setTimeout(r, ms));
  let t = null;
  for (let k = 0; k < 40; k++) {
    t = document.querySelector('#linked-video-editor-link');
    if (t && t.offsetParent) break;
    await wait(500);
  }
  if (!t) return 'FAIL: no related-video card';
  if (new RegExp(QUERY, 'i').test(t.innerText)) return 'ALREADY SET';
  const trig = t.querySelector('ytcp-dropdown-trigger');
  (trig.querySelector('.left-container, div') || trig).click();
  await wait(3000);
  const inp = document.querySelector('#search-yours');
  if (!inp) return 'FAIL: no search input';
  inp.focus();
  const S = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  S.call(inp, QUERY);
  inp.dispatchEvent(new Event('input', { bubbles: true }));
  let cards = [];
  for (let k = 0; k < 14; k++) {
    await wait(1000);
    cards = [...document.querySelectorAll('ytcp-entity-card')]
      .filter(e => e.offsetParent && new RegExp(QUERY, 'i').test(e.innerText));
    if (cards.length) break;
  }
  if (!cards.length) return 'FAIL: no picker result (confirm full episode is PUBLIC)';
  (cards[0].querySelector('#thumbnail, img, div') || cards[0]).click();
  await wait(2500);
  const lbl = document.querySelector('#linked-video-editor-link');
  if (!new RegExp(QUERY, 'i').test(lbl.innerText)) return 'FAIL: selection did not apply';
  const b = [...document.querySelectorAll('ytcp-button')]
    .find(x => x.offsetParent && (x.innerText || '').trim() === 'Save');
  (b.querySelector('button, div#button') || b).click();
  await wait(5000);
  return 'OK';
})()
```

## 7. Verification Sweep & Gotchas

- Reload each edited Short fresh and confirm title, description, publish date/time, and Related Video persisted (a disabled `Save` button indicates no unsaved edits).
- Prefer clicking the inner `button` / `div#button` of a `ytcp-button`; reserve coordinate clicks for calendar day cells and step labels.
- Keep any single JS evaluation's total waits under ~45 s to stay inside browser-automation timeouts; if a call times out, inspect current page state before retrying.
