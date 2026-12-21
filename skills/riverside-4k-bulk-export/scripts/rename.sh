#!/usr/bin/env bash
set -euo pipefail

# Usage: ./rename.sh "EP-042" [--studio <slug>] [--apply]
# Dry-run by default; pass --apply to actually rename files in the current directory.
#
# Renames Riverside.fm "Made For You" 4K exports to:
#     <PREFIX>. <Full Title> - <Type> - <V|H|S>.mp4
#   e.g. "EP-042. Grill with Docs - Ask Everything - Clip - V.mp4"
#
# - <Full Title>: the real clip title. Riverside truncates filenames (e.g.
#   "...chaotic app refac"), so when a clips.json inventory is present (dumped from
#   window.__clips during the export flow) we substitute the FULL title matched by
#   prefix. Without clips.json we fall back to the (possibly truncated) filename.
# - <Type>: Clip (carousel Magic Clip) | Seg (Magic Segment) | Hook. Derived from
#   the inventory's magicType when clips.json is present; otherwise omitted.
# - <V|H|S>: orientation from the video stream (ffprobe). Vertical=V, Horizontal=H,
#   Square=S. This also disambiguates a Clip and a Segment that share a title
#   (different edits that land as "name.mp4" and "name (1).mp4").
# - Colons in titles become " -" (colons are invalid in filenames).
#
# clips.json format (array of objects), as produced from window.__clips.clips:
#   [{"title":"Grill with Docs: Ask Everything","type":"Clip"}, ...]
#   type is one of: Clip | Seg | Hook   (map magicType: Segment->Seg, Hook->Hook,
#   carousel/Magic Clip->Clip; skip isMagicEpisode entries)

ep=""
studio=""
apply=0
while (( $# > 0 )); do
  case "$1" in
    --apply) apply=1; shift ;;
    --studio)
      if (( $# < 2 )); then
        echo "ABORT: --studio requires a value." >&2
        exit 1
      fi
      studio="$2"; shift 2 ;;
    *) ep="$1"; shift ;;
  esac
done

if [[ -z "$ep" ]]; then
  echo "Usage: $0 \"EP-042\" [--studio <slug>] [--apply]" >&2
  exit 1
fi
prefix="${ep}. "

if ! command -v ffprobe >/dev/null 2>&1; then
  echo "ABORT: ffprobe not found (needed to detect orientation)." >&2
  exit 1
fi

# Prefer a Python-based rename when clips.json is available (full titles + type).
if [[ -f clips.json ]] && command -v python3 >/dev/null 2>&1; then
  PREFIX="$prefix" STUDIO="$studio" APPLY="$apply" python3 - <<'PY'
import glob, re, json, os, subprocess, sys

PREFIX = os.environ["PREFIX"]
STUDIO = os.environ["STUDIO"]
APPLY = os.environ["APPLY"] == "1"

inv = json.load(open("clips.json"))
def canon(s): return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9]+', ' ', s.lower())).strip()
TITLE = {canon(c["title"]): c["title"] for c in inv}
TYPE = {canon(c["title"]): c.get("type", "") for c in inv}

def orient(f):
    out = subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0',
        '-show_entries', 'stream=width,height', '-of', 'csv=s=x:p=0', f
    ]).decode().strip()
    w, h = map(int, out.split('x')[:2])
    if w == h:
        return 'S'
    return 'V' if h > w else 'H'

def fname(t): return t.replace(":", " -").replace("/", " ")

pat = f"riverside_*{STUDIO}*.mp4" if STUDIO else "riverside_*.mp4"
files = sorted(f for f in glob.glob(pat) if "raw-" not in f)
plan = []; skipped = []
for f in files:
    base = re.sub(r'\s*\(\d+\)\.mp4$', '', f)
    base = re.sub(r'\.mp4$', '', base)
    base = re.sub(r'^riverside_', '', base)
    if STUDIO:
        base = re.sub(r'_' + re.escape(STUDIO) + r'$', '', base)
    base = base.replace("_", " ")
    key = canon(base); match = None
    for tk, tv in TITLE.items():
        if tk.startswith(key[:34]) or key.startswith(tk[:34]):
            match = tv; break
    if not match:
        skipped.append(f); continue
    typ = TYPE.get(canon(match), "")
    tail = f" - {typ}" if typ else ""
    new = f"{PREFIX}{fname(match)}{tail} - {orient(f)}.mp4"
    plan.append((f, new))

tgt = [n for _, n in plan]
dup = set(n for n in tgt if tgt.count(n) > 1)
if dup:
    print("ABORT: target name collisions:", *sorted(dup), sep="\n  ", file=sys.stderr)
    sys.exit(1)

for f in skipped:
    print("SKIP (no title match):", f, file=sys.stderr)

done = 0
for old, new in plan:
    if old == new: continue
    if os.path.exists(new):
        print("ABORT: target exists:", new, file=sys.stderr)
        sys.exit(1)
    if APPLY:
        os.rename(old, new)
        print(f"renamed: {old} -> {new}")
        done += 1
    else:
        print(f"{old} -> {new}")

if not APPLY:
    print("\n(dry-run — re-run with --apply to rename)")
else:
    print(f"\nrenamed {done} files")
PY
  exit 0
fi

# Fallback: no clips.json — filename-only, title-cased, no type, V/H/S orientation.
echo "note: clips.json not found — using truncated filenames and omitting type." >&2
shopt -s nullglob
if [[ -n "$studio" ]]; then
  candidates=(riverside_*"_${studio}".mp4 riverside_*"_${studio}"\ \(*\).mp4)
else
  candidates=(riverside_*.mp4)
fi

for f in "${candidates[@]}"; do
  [[ "$f" == *"raw-"* ]] && continue
  base="${f%.mp4}"; base="${base#riverside_}"
  base=$(printf '%s' "$base" | sed -E 's/ \([0-9]+\)$//')
  if [[ -n "$studio" ]]; then
    base="${base%_${studio}}"
  fi
  base="${base//_/ }"
  title=$(printf '%s' "$base" | awk '{for(i=1;i<=NF;i++){$i=toupper(substr($i,1,1)) substr($i,2)}}1')
  title=$(printf '%s' "$title" | sed -E -e 's/\bAi\b/AI/g' -e 's/\bIos\b/iOS/g' -e 's/\bApi\b/API/g' -e 's/\bSwiftui\b/SwiftUI/g' -e 's/\bPr\b/PR/g' -e 's/\bPrs\b/PRs/g' -e 's/\bYoutube\b/YouTube/g')
  dims=$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "$f")
  w="${dims%%,*}"; h="${dims##*,}"
  if (( w == h )); then orient="S"; elif (( h > w )); then orient="V"; else orient="H"; fi
  new="${prefix}${title} - ${orient}.mp4"
  [[ "$f" == "$new" ]] && continue
  if [[ -e "$new" ]]; then echo "ABORT: target exists: $new (from $f)" >&2; exit 1; fi
  if (( apply )); then mv -- "$f" "$new"; echo "renamed: $f -> $new"; else printf '%s -> %s\n' "$f" "$new"; fi
done
(( apply )) || { echo; echo "(dry-run — re-run with --apply to rename)"; }
