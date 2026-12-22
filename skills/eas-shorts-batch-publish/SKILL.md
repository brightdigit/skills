---
name: eas-shorts-batch-publish
description: EmpowerApps Show policy, channel ID, Shorts cap (0-3 Shorts per episode), guest YouTube tagging, and brightdigit.com description template for publishing YouTube Shorts. Pairs with `youtube-shorts-publish`.
---

# EmpowerApps Show — YouTube Shorts Policy & Template

Use the YouTube Studio Chrome automation workflow in **`youtube-shorts-publish`** with the EmpowerApps Show settings below.

## Channel & cadence rules

- **YouTube channel:** BrightDigit / EmpowerApps Show (`UCnl3jF6GHAvlj1MZyb6Ka9g`)
- **Clip cap:** **up to 3 Shorts per episode; none is fine.** Do not batch-schedule 12–19 Shorts.
- **Selection priority:** prioritize Shorts that tag a guest's YouTube channel (guests share them). Leave remaining auto-cut drafts unscheduled or delete them.
- **Default schedule:** weekdays at **9:00 AM ET**, starting the morning after episode release, spaced 2–3 days apart.
- **Related Video:** wait until the full episode is **public** before running the Related Video pass (YouTube Studio's picker only lists public videos).

## Description template & links

- When the guest has a YouTube channel, tag them as `<Guest Name> (@handle)` and include `<Guest Name> on YouTube: <channel URL>` above the episode link.
- Always link to **`https://brightdigit.com/episodes/<NNN>-<slug>`** (never `youtu.be`), even if the page 404s before release.
- Do not include Patreon links.

```text
<One concrete sentence on what the clip argues, crediting <Guest Name> (@guestHandle).>

<Guest Name> on YouTube: <guest YouTube URL>
Full episode: https://brightdigit.com/episodes/<NNN>-<slug>
#Swift #iOSDev #EmpowerApps
```

*(Omit `(@guestHandle)` and the `on YouTube:` line when the guest has no YouTube channel.)*
