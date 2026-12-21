# skills

BrightDigit's agent skills. Install them with the [skills](https://github.com/vercel-labs/skills) CLI, which records them in `skills-lock.json`:

```sh
npx skills add brightdigit/skills
```

| Skill | Use it for |
| --- | --- |
| [agent-memory](skills/agent-memory/SKILL.md) | Versioned, in-repo agent memory (`.claude/agent-notes.md` and `.claude/memory/`) |
| [mac-app-screenshots](skills/mac-app-screenshots/SKILL.md) | Automated website and App Store screenshots for macOS apps with [GrabKit](https://github.com/brightdigit/GrabKit) |
| [pr-review-checklist](skills/pr-review-checklist/SKILL.md) | A review checklist doc of the latest open PRs across all BrightDigit repos, public and private |
| [where-i-left-off](skills/where-i-left-off/SKILL.md) | A `WHERE-I-LEFT-OFF.md` checklist of every open Claude Code session, checked against GitHub |
| [swift-testing](skills/swift-testing/SKILL.md) | Organizing and migrating tests with Swift Testing |
| [riverside-fcpxml-fix](skills/riverside-fcpxml-fix/SKILL.md) | Fix Riverside.fm FCPXML timeline exports for Final Cut Pro (blank frames, 4K formats, green-screen compounds, loudness, local video swaps, name tags) |
| [riverside-4k-bulk-export](skills/riverside-4k-bulk-export/SKILL.md) | Bulk-trigger and download 4K clip exports from a Riverside.fm "Made For You" tab via Chrome |
| [caption-correction](skills/caption-correction/SKILL.md) | Correct terminology and proper nouns in `.itt`/`.vtt`/`.srt` video captions against a ground-truth audio transcript |
| [chapter-timecodes](skills/chapter-timecodes/SKILL.md) | Verify real podcast/video chapter start timecodes against `.srt`/`.txt` topic pivots |

## License

MIT. See [LICENSE](LICENSE).
