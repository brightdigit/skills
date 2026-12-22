---
name: eas-episode-title
description: EmpowerApps Show episode-title rules, past-episode catalog (Ep. 207-219), precedents, and brightdigit.com slug format. Pairs with `podcast-episode-title`. Use whenever choosing a title for an EmpowerApps Show episode.
---

# EmpowerApps Show — Episode Title Rules

Use the general workflow in **`podcast-episode-title`** with the EmpowerApps Show conventions and catalog below.

## Show rules

- **Format:** Title Case + `with <Guest Full Name>` (solo episodes omit `with`, e.g. *Independence Update*).
- **Omit:** episode number and `: Topic Subtitle` (turned down *"You're Better Than AI: Foundation Models with Daniel Steinberg"*).
- **Length:** ideally under 5 words, max 6 words (excluding guest name); go longer only if a spoken line earns it.
- **Topic & humor:** must be both funny/wry **and** relevant to the episode's core topic/project. Never misstate the guest's point to force a search term. Plain topic title (*Swift on Windows*) or clarity over joke (*Not Accessible by Default*) is an accepted fallback.
- **Order:** pick the title **first** — `eas-youtube-thumbnail` builds around its words and matches album art to the winning thumbnail.

## Past episodes catalog (word counts exclude guest)

| Ep. | Title | Guest | Words |
| --- | --- | --- | --- |
| 219 | A Linter on Steroids | Matthaus Woolard | 4 |
| 218 | Not Accessible by Default | Rob Whitaker | 4 |
| 217 | You're Better Than AI | Daniel Steinberg | 4 |
| 216 | Do the Wrong Thing Much Faster | Graham Lee | 6 |
| 215 | Then 20 Years Later | Georg Tuparev | 4 |
| 214 | We Don't Have Any Futures or Promises Anymore | Tim Condon | 8 |
| 213 | The More You Know | Stewart Lynch | 4 |
| 212 | Skynet Came and Automated Everything | Jared Sorge | 5 |
| 211 | Swift on Windows | Saleem Abdulrasool | 3 |
| 210 | Practical Agents | Donny Wals | 2 |
| 209 | Independence Update | Leo solo | 2 |
| 208 | Everyone Thinks They're Good at Prompting | Joe Fabisevich | 6 |
| 207 | 120% Likely | Cihat Gündüz | 2 |

Append each newly shipped episode to this table.

### Precedents

- **Ep. 214:** Trimmed *"we don't have any concept of futures or promises anymore"* to 8 words, keeping *"Any"* so it still sounds like speech.
- **Ep. 218:** Dropped *"SwiftUI"* from the title because *"SwiftUI Is Not Accessible by Default"* would misstate Rob's point — put search terms in the description and tags instead.

## Where the title goes

| Destination | Format |
| --- | --- |
| Transistor (`feeds.transistor.fm/empowerapps-show`) | Full title with guest; number in the episode-number field |
| YouTube video | Full title with guest |
| `brightdigit.com/episodes/` slug | `<NNN>-<title-and-guest-lowercase-hyphenated>` (apostrophes → hyphens, e.g. `217-you-re-better-than-ai-with-daniel-steinberg`; accents dropped, e.g. `gunduz`) |
| Thumbnail (`eas-youtube-thumbnail`) | Title alone in large type; guest name and `ep. NNN` small |
| Album art | No text at all |
| YouTube Shorts (`eas-shorts-batch-publish`) | Never reuse the episode title; write a standalone hook (< 100 chars, hook in first ~40) |
