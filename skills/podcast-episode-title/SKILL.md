---
name: podcast-episode-title
description: Generate podcast episode title candidates from a transcript — pulling ~10 short, funny or punchy spoken quotes (<= 6 words, hinting at the main topic), evaluating funniest vs. best topic fit, verifying exact wording against audio, and formatting the final title and URL slug. Use whenever asked for episode title ideas or choosing a title before thumbnail and album art design.
---

# Podcast Episode Title Selection

Pick an episode title by mining short, memorable lines actually spoken during the episode—ideally funny or provocative while still signaling the main topic—before designing the thumbnail and album art (which build directly on the chosen words).

## Title rules

- **Source:** a punchy or funny line someone actually says in the episode (host or guest). A light trim is fine.
- **Topic fit:** the line should hint at what the episode is actually about. The funniest quote loses if it only refers to a tangent.
- **Length:** ideally under 5 words, and no more than 6 (excluding `with <Guest Name>`). Go longer only when a spoken line genuinely earns every word.
- **Format:** Title Case + `with <Guest Full Name>` for interviews; no `with` for solo episodes.
- **Keep it uncluttered:** omit episode numbers and topic-colon subtitles (`"Quote: Topic Subtitle with Guest"` dilutes the punch). Put search keywords in the description and tags instead.
- **Accuracy:** never bend or misstate the guest's actual point just to squeeze in a search term.
- **Fallback:** a plain, specific topic title (e.g. *Swift on Windows with Guest*) is an accepted fallback when clarity beats a joke.

## Workflow

1. **Read the full transcript** (`.srt` or `.txt` with speaker labels and timestamps).
2. **Pull about 10 candidate quotes**, each **6 words or fewer** (excluding guest name). Include for each:
   - Candidate title (Title Case, without guest)
   - Word count
   - Speaker and timestamp
   - Full surrounding line / context
3. **Recommend one or two:** explicitly note which candidate(s) are **funniest**, which **best capture the main topic**, and whether any candidate risks misstating the guest's thesis.
4. **Present to the host for selection.** Expect requests to inspect the full exchange around a line, test a slightly longer trim, or run a second pass.
5. **Verify exact wording against the audio.** If the title lightly trims what was said, never present the trimmed title elsewhere as a verbatim quote.
6. **Emit the final package** once chosen:
   - Full title (`<Title> with <Guest Full Name>`)
   - URL slug (`<NNN>-<title-and-guest-lowercase-hyphenated>`, converting apostrophes to hyphens and stripping accents)
   - Downstream reminder: thumbnails display the title alone in large type; album art carries no text; Shorts get their own standalone hook titles (< 100 chars, hook in first ~40) rather than reusing the episode title.
