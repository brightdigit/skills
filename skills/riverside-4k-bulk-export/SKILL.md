---
name: riverside-4k-bulk-export
description: Bulk-trigger 4K (2160p) exports for every clip in a Riverside.fm "Made For You" tab and download them to the Mac. Use whenever the user wants to export, download, or "pull the 4K clips" from a Riverside project / Made-For-You tab — Magic Clips, Magic Segments, and Hooks. Drives the user's Chrome via the Claude in Chrome extension. Triggers on mentions of Riverside, Riverside.fm, "made for you", magic clips/segments/hooks, "export the clips", "bulk export", or "download my clips".
---

# Riverside "Made For You" → bulk 4K export

Drive the user's Chrome (via the **Claude in Chrome** extension) to bulk-trigger 4K exports
for every clip in a Riverside.fm "Made For You" tab, then download them locally.

## How it talks to Chrome

This skill relies on the **Claude in Chrome extension** being installed and a browser connected.
It does NOT use passwords/tokens — it acts inside the user's already-authenticated Riverside session.

**Prefer DOM-driven control (`javascript_tool`) for everything, including the Download dialog.**
The dialog is fully addressable via ARIA roles (see below), and reading element state back is far more
reliable than zooming on pixels. Earlier versions of this skill used a pixel-coordinate table for the
dialog; that breaks because **the browser window resizes itself mid-run**, invalidating every hard-coded
coordinate. Use pixel clicks (`computer`) only as a fallback when a DOM action isn't possible.

**The one exception — downloading — requires a REAL click.** See "Bulk download" below: an in-page
`element.click()` is an *untrusted* gesture and Chrome **silently blocks** the resulting file download
(no prompt, no file, no error). The Download buttons must be clicked with the `computer` tool (a trusted
CDP input gesture). Everything else (Share, dialog config, pagination) works fine via `javascript_tool`.

If the extension isn't connected at run time, stop and ask the user to pair it first.

## Before you start

1. `list_connected_browsers` → ask the user which to use, then `select_browser`.
2. Confirm settings (these are the defaults — confirm or change):
   - **Video quality:** 2160p 4K
   - **Remove watermark:** ON *(this is the dialog's DEFAULT — usually no action needed)*
   - **Normalize audio levels:** ON *(defaults OFF — must toggle)*
   - **Remove background noise:** ON *(defaults OFF — must toggle)*
   - **Skip the full-length Magic Episode:** yes (the user may choose to grab it manually)
   - **Skip Snapshots / Posts:** yes (images / text)
3. Get the project URL. Ensure it ends with `?activeTab=made-for-you` (append if missing). Navigate to it.
   If the extension asks for permission on `riverside.com`, wait for the user to approve.
4. **(Recommended) Confirm folder access to the user's Downloads folder.** Disk-level verification is the
   only trustworthy way to confirm what actually landed (see "Verify on disk").

## Engineering notes (read once — these shape every step below)

- **One clip per tool call.** A long async JS loop that processes several clips in one `javascript_tool`
  call hits a 45-second CDP `Runtime.evaluate` timeout ("renderer may be frozen"). Keep each
  `javascript_tool` invocation short; drive the loop from the agent side, one clip at a time.
- **`async` IIFEs return `{}`.** `javascript_tool` does not await a Promise you *return*, so
  `(async()=>{...})()` yields `{}`. Instead use **top-level await** — `await window.doThing(); JSON.stringify(window.__result)` —
  which the tool *does* await, or stash the result on `window.__x` and read it in the next call.
- **Verify by reading DOM state, not screenshots.** `aria-checked` on the toggles and the combobox text
  are ground truth and immune to window resizing.

## Inventory check (do this first)

Extract the project ID (segment after `/projects/`) and run in the page console via `javascript_tool`:

```js
(async () => {
  const r = await fetch('/api/v4/projects/{PROJECT_ID}/clips/made-for-you?offset=0&limit=200', {credentials:'include'});
  const d = await r.json(); window.__clips = d;
  return 'total=' + d.total + ', len=' + d.clips.length;
})()
```

Then read **only** safe fields (do NOT dump raw clip IDs/titles — the response carries auth tokens that trip a filter):

```js
JSON.stringify({
  total: window.__clips.total,
  byType: window.__clips.clips.reduce((a,c) => {
    const k = c.isMagicEpisode ? 'episode' : (c.magicType || 'unknown');
    a[k] = (a[k]||0)+1; return a; }, {}),
  durations: window.__clips.clips.map(c => Math.round(c.duration/1000)).sort((a,b)=>a-b)
})
```

**This API only returns Magic Segments + Hooks + the Episode.** The short Magic Clips carousel is a
*different* source — count it from the DOM. Expected exports = (Segments + Hooks from API) + (carousel count) − episode.

> ⚠️ **The carousel lazy-loads, and JS scroll does NOT trigger the load.** Assigning
> `carousel.scrollLeft = carousel.scrollWidth` snaps back to 0 without loading more cards. You must use a
> real wheel scroll (`computer` `scroll` action, `direction:right`, repeated) hovering over the carousel to
> page it to the end. Then count and verify `atEnd:true`:

```js
(() => {
  const car = [...document.querySelectorAll('div')].find(e => e.scrollWidth > e.clientWidth + 50 && e.clientWidth > 400);
  const cards = [...car.children].filter(k => (k.innerText||'').trim().length);
  return JSON.stringify({atEnd: car.scrollLeft + car.clientWidth >= car.scrollWidth - 5, count: cards.length,
    clips: cards.map(c => { const L=c.innerText.split('\n').map(s=>s.trim()).filter(Boolean);
      return { title: L.find(s=>s.length>6 && !/^\d{2}:\d{2}$/.test(s) && !['Ask AI','Edit','Share','Great','Not great'].includes(s) && !s.startsWith('Today,') && !s.startsWith('Edited') && !/^\d+$/.test(s)),
               dur: L.find(s=>/^\d{2}:\d{2}$/.test(s)) }; }) });
})()
```

## Page structure (Made For You)

- **Magic Episode** (top, single, full-length) — **SKIP.**
- **Magic Clips** — horizontal carousel of ~1-min vertical clips. **Lazy-loads; wheel-scroll to end before counting.**
- **Magic Segments** — **paginated** grid of 3–5 min clips (aspect varies by project — 16:9 or 1:1 square). **Re-sorts by edit time after each export.**
- **Hooks** — grid of 10–60s clips (aspect varies). Never assume orientation from type; read it from the file.
- **Snapshots / Posts** — images/text. **SKIP.**

Carousel clips and segments **routinely share titles** but are **different edits** (different durations) —
export and download **both**. Use **title + duration** as the identity key, never title alone.

## Per-clip export workflow (DOM-driven — the reliable path)

Define these helpers once (paste in a single `javascript_tool` call):

```js
window.sleep = ms => new Promise(r=>setTimeout(r,ms));
window.waitFor = async (fn, timeout=4000, interval=200) => {
  const start=Date.now();
  while(Date.now()-start<timeout){ const v=fn(); if(v) return v; await window.sleep(interval); }
  return null;
};
// Match a card by title (+optional duration) and click its Share button.
// IMPORTANT: walk UP from the Share button to the SMALLEST card (text has a mm:ss and <260 chars).
// Walking too far hits a container holding every title and you'll click the wrong (first) clip.
window.clickShare = (title, dur) => {
  const shares = [...document.querySelectorAll('button')].filter(b => /^\s*share\s*$/i.test(b.innerText));
  for (const b of shares) {
    let el=b, card=null;
    for (let i=0;i<9&&el;i++){ el=el.parentElement; if(!el) break;
      const t=el.innerText||''; if(/\d{1,2}:\d{2}/.test(t) && t.length<260){ card=el; break; } }
    if(!card) continue;
    const txt=card.innerText||'', lines=txt.split('\n').map(s=>s.trim());
    if(txt.includes(title) && (!dur || lines.includes(dur))){ b.scrollIntoView({block:'center'}); b.click(); return 'clicked: '+title+(dur?' ['+dur+']':''); }
  }
  return 'NOT FOUND: '+title+(dur?' ['+dur+']':'');
};
// Configure the open Download dialog entirely via ARIA and trigger the export.
window.exportClip = async (title, dur) => {
  const r={title,dur,steps:[]};
  const ok = window.clickShare(title, dur); r.steps.push(ok);
  if(ok.startsWith('NOT')){ window.__result=r; return r; }
  // Share modal → "Download" option (icon button whose text is exactly "Download" and has an svg)
  const dl = await window.waitFor(()=>[...document.querySelectorAll('button,[role=button],div')]
    .find(e=>{const t=(e.innerText||'').trim(); return t==='Download' && e.querySelector('svg');}));
  if(!dl){ r.steps.push('no download option'); window.__result=r; return r; }
  dl.click();
  const combo = await window.waitFor(()=>[...document.querySelectorAll('[role=combobox]')].find(e=>/1080p|720p|2160p/.test(e.innerText)));
  if(!combo){ r.steps.push('no dialog'); window.__result=r; return r; }
  const sw = ()=>[...document.querySelectorAll('[role=switch][aria-label]')];
  const norm = sw().find(s=>/Normalize/i.test(s.getAttribute('aria-label')));
  const noise= sw().find(s=>/background noise/i.test(s.getAttribute('aria-label')));
  if(norm && norm.getAttribute('aria-checked')!=='true') norm.click();
  if(noise&& noise.getAttribute('aria-checked')!=='true') noise.click();
  await window.sleep(300);
  combo.click();   // open quality dropdown
  const opt = await window.waitFor(()=>[...document.querySelectorAll('[role=option],li,div,span')].find(e=>(e.innerText||'').trim()==='2160p 4K'));
  if(opt) opt.click(); else r.steps.push('2160p NOT FOUND');
  await window.sleep(400);
  const state={}; sw().forEach(s=>state[s.getAttribute('aria-label')]=s.getAttribute('aria-checked'));
  const c2=[...document.querySelectorAll('[role=combobox]')].find(e=>/1080p|720p|2160p/.test(e.innerText));
  state.quality=c2?c2.innerText.trim():'?'; r.state=state;
  r.good = state['Remove watermark']==='true' && state['Normalize audio levels']==='true'
        && state['Remove background noise']==='true' && /2160p/.test(state.quality);
  if(r.good){
    const btn=[...document.querySelectorAll('button')].find(b=>/^\s*Download video\s*$/i.test(b.innerText));
    if(btn){ btn.click(); r.steps.push('clicked download video'); } else r.steps.push('no download-video btn');
  } else r.steps.push('SETTINGS BAD - not clicking');
  window.__result=r; return r;
};
'helpers ready';
```

Then export **one clip per tool call** and read the verified result inline:

```js
await window.exportClip("Clip Title Here", "00:48");   // dur optional but REQUIRED for colliding titles
JSON.stringify(window.__result);
```

A good result looks like: `{good:true, state:{quality:"2160p 4K","Normalize audio levels":"true",...}, steps:[...,"clicked download video"]}`.
If `good` is false, recover (re-open dropdown / re-toggle) before moving on. Note: triggering the **export**
(this step) works via JS `.click()` — it's only the file **download** later that needs a real click.

### Why not pixel coordinates?

The Download dialog opens centered, but the window keeps resizing, so its absolute coordinates drift run to
run. The ARIA selectors above are stable. Pixel/zoom is a fallback only.

## Critical gotchas (learned the hard way)

- **DOWNLOAD CLICKS MUST BE REAL CLICKS.** In-page `dl.click()` on an Exports "Download" button is an
  untrusted gesture; Chrome treats the file save as an "automatic download" and **silently drops it** — often
  with **no "Download multiple files?" prompt at all**. Use the `computer` tool to click Download buttons.
- **Riverside auto-downloads each clip when it finishes rendering** ("Video export ready! Your download has
  started" toast). If you *also* click Download for that clip you get a **duplicate file** (`name (1).mp4`).
  Dedupe must account for auto-downloads, not just your own clicks — and the only way to know what truly
  landed is to read the Downloads folder.
- **The 2160p selection silently misfires** if you click it before the dropdown menu has rendered. Confirm
  the dropdown is open first (the `waitFor` for the option handles this). A too-fast select also leaves the
  menu open and "eats" the next toggle click — so select 2160p as its own step, separate from the toggles.
- **Both audio toggles reset to OFF on every clip** — re-toggle every time, then verify via `aria-checked`.
- **"Export failed. Please try again." is usually a FALSE ALARM** — the clip is almost always in Exports.
  Verify there; only re-trigger with the user's OK.
- **Don't double-click "Download video."** If it shows "Exporting…" and the modal hasn't closed, the export
  is still processing — wait up to ~10s. Re-clicking queues a duplicate export.
- **Segments are paginated AND re-sort by edit time** after each export (just-exported clips jump to front,
  pushing un-done ones to later pages). Match by title+duration and re-inventory between pages rather than
  trusting a fixed page list.
- **Window resizes itself mid-run**, breaking fixed coordinates. Prefer DOM; if you must click pixels,
  re-screenshot immediately before each click.
- **Riverside may quota-cap** if you queue ~30+ very fast. On repeated real failures, pause and check in.

## At the end — Exports tab

1. Go to the **Exports** tab (paginated, newest-first).
2. Walk **every page**; report ready (Download enabled) vs still rendering ("Exporting…" / Download greyed).
   Long (3–5 min) segment exports finish **much** later than the short clips — expect to wait and re-poll.
   Quick count per page:

```js
(() => { const b=[...document.querySelectorAll('button')].filter(x=>/^\s*Download\s*$/.test(x.innerText));
  const d=b.filter(x=>x.disabled||x.getAttribute('aria-disabled')==='true').length;
  const pages=[...new Set([...document.querySelectorAll('button')].filter(x=>/^\d+$/.test(x.innerText.trim())).map(x=>x.innerText.trim()))];
  return JSON.stringify({cards:b.length, ready:b.length-d, rendering:d, pages}); })()
```

3. **Beware re-sorting while paging.** The same clip can appear on multiple pages as the list reorders, so
   "all pages show ready" can be the *same* handful of clips repeating. Trust the disk count, not the UI.
4. **Watch for a pre-existing Magic Episode** already in Exports — don't download it (`HH:MM:SS` duration).

## Bulk download (only after the user confirms readiness)

Download with **real `computer` clicks**, **one clip at a time**, **verifying each file on disk** before the
next. Use the helper below to *locate and scroll* each Download button (by title+duration), then click it
with the `computer` tool at the returned coordinates. Do NOT call `dl.click()` in JS — Chrome will drop it.

```js
// returns the on-screen center of a ready Download button for title (+optional dur), after scrolling it into view
window.locateDownload = (title, dur) => {
  const dls=[...document.querySelectorAll('button')].filter(b=>/^\s*Download\s*$/.test(b.innerText));
  for(const dl of dls){
    let el=dl, card=null;
    for(let i=0;i<8&&el;i++){ el=el.parentElement; if(!el)break; const t=el.innerText||''; if(/\d{1,2}:\d{2}/.test(t)&&t.length<200){card=el;break;} }
    if(!card) continue;
    const lines=(card.innerText||'').split('\n').map(s=>s.trim());
    if(card.innerText.includes(title) && (!dur || lines.includes(dur))){
      if(dl.disabled||dl.getAttribute('aria-disabled')==='true') return JSON.stringify({status:'NOT_READY'});
      dl.scrollIntoView({block:'center'});
      const r=dl.getBoundingClientRect();
      return JSON.stringify({status:'OK', x:Math.round(r.x+r.width/2), y:Math.round(r.y+r.height/2)});
    }
  }
  return JSON.stringify({status:'NOT_ON_PAGE'});
};
window.gotoPage = n => { const b=[...document.querySelectorAll('button')].filter(x=>x.innerText.trim()===String(n)); if(b.length){b[b.length-1].click(); return 'page '+n;} return 'no page '+n; };
```

Per clip:
1. `window.locateDownload(title, dur)`. If `NOT_ON_PAGE`, `window.gotoPage(2/3/…)` and retry; if `NOT_READY`, leave for later.
2. `computer` **left_click** at the returned `{x,y}` (real, trusted click).
3. Wait, then **verify on disk** before the next (see below). Large segments download slowly — watch for a
   growing `*.crdownload` and let it finish.

Trigger the episode only if the user explicitly wants it (they often grab it manually).

## Verify on disk (the source of truth)

If you have access to the Downloads folder, confirm reality with the filesystem — never trust click counts.

```bash
cd <Downloads>
# in-progress downloads:
ls *.crdownload 2>/dev/null
# clip files (exclude raw recordings), grouped to flag same-size duplicates vs legit versions:
python3 - <<'PY'
import os, glob, re
from collections import defaultdict
studio = os.environ.get("STUDIO", "")  # optional studio slug filter
pat = f"riverside_*{studio}*.mp4" if studio else "riverside_*.mp4"
files = [f for f in glob.glob(pat) if "raw-" not in f]
g = defaultdict(list)
for f in files: g[re.sub(r" \(\d+\)\.mp4$", ".mp4", f)].append((os.path.getsize(f), f))
uniq = 0; dups = []
for base, lst in sorted(g.items()):
    by = defaultdict(list)
    for s, f in lst: by[s].append(f)
    for s, fl in by.items():
        uniq += 1
        for extra in fl[1:]: dups.append(extra)   # same-size = true duplicate
    if len({s for s, _ in lst}) > 1: print("VERSIONS (legit, keep both):", base, [round(s/1048576) for s, _ in lst])
print("unique clips:", uniq, "| duplicate files:", len(dups))
for d in dups: print("  dup:", d)
PY
```

Cross-check `unique clips` against your expected total (Magic Clips + Segments + Hooks). For any that are
missing, return to the Exports tab and real-click them again (one at a time). For same-size duplicate files,
**don't hard-delete** — move them into a `_duplicates/` subfolder and let the user review/trash them.
Report the final unique count, the duplicates moved aside, and anything still rendering.

## Rename (post-download)

Riverside names every file by title only (and truncates long ones, e.g.
`...chaotic app refac`), so a vertical Magic Clip and a horizontal Magic Segment that
share a title land as `name.mp4` and `name (1).mp4`. The bundled [`scripts/rename.sh`](scripts/rename.sh)
cleans this up to a stable scheme:

```
<PREFIX>. <Full Title> - <Type> - <V|H|S>.mp4
```
e.g. `EP-042. Grill with Docs - Ask Everything - Clip - V.mp4`

- **Full title:** substituted from the export inventory (not the truncated filename).
- **Type:** `Clip` (carousel Magic Clip) | `Seg` (Magic Segment) | `Hook`.
- **Orientation:** `V` (h>w), `H` (w>h) or `S` (square, w==h) from `ffprobe` dimensions (also disambiguates the
  Clip-vs-Segment same-title pairs).
- **Colons** in titles become ` -` (invalid in filenames).

### Provide the inventory (so titles are full, not truncated)

The script reads a **`clips.json`** in the download folder — dump it from the
`window.__clips` inventory you already fetched during the export flow, keeping only
exportable clips (skip `isMagicEpisode`) and mapping `magicType` -> `Clip`/`Seg`/`Hook`
(carousel items are `Clip`; API `Segment` -> `Seg`; API `Hook` -> `Hook`). Run in the
page console via `javascript_tool`, then save the output as `clips.json` in the folder:

```js
JSON.stringify(window.__clips.clips
  .filter(c => !c.isMagicEpisode)
  .map(c => ({ title: c.title,
    type: c.magicType==='Segment' ? 'Seg' : (c.magicType==='Hook' ? 'Hook' : 'Clip') })))
```

(Carousel Magic Clips aren't in that API — append them as `{title, type:'Clip'}` from the
carousel DOM scan you did during inventory.) If `clips.json` is absent the script falls
back to filename-only (titles may stay truncated, type omitted).

### Run it

From the folder holding the `riverside_*.mp4` files. **Ask the user for the
episode prefix** (e.g. `EP-042`) and optionally the Riverside studio slug (`--studio my-studio`).
Dry-run first, then `--apply`:

```bash
bash scripts/rename.sh "EP-042"                        # dry-run: prints "old -> new" for every file
bash scripts/rename.sh "EP-042" --studio my-studio     # filter/strip a specific studio suffix
bash scripts/rename.sh "EP-042" --apply                # actually renames
```

- First arg is the **episode prefix** (e.g. `EP-042`); the script forms the `EP-042. ` prefix.
- The script **aborts** (no changes) if two files would map to the same name, or if a
  target already exists — resolve and re-run.
- If `ffprobe` isn't installed, install ffmpeg or skip renaming.

Files that download later (e.g. a clip whose render was stuck) keep their raw
`riverside_...` name — just re-run `scripts/rename.sh` to fold them in.
