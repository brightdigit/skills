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
| [riverside-4k-bulk-export](skills/riverside-4k-bulk-export/SKILL.md) | Bulk-trigger and download 4K clip exports from a Riverside.fm "Made For You" tab via Chrome |
| [riverside-editor-prompt](skills/riverside-editor-prompt/SKILL.md) | Generate a Riverside Editor AI prompt for smart speaker-layout cuts and styled lower thirds from a transcript |
| [caption-correction](skills/caption-correction/SKILL.md) | Correct terminology and proper nouns in `.itt`/`.vtt`/`.srt` video captions against a ground-truth audio transcript |
| [chapter-timecodes](skills/chapter-timecodes/SKILL.md) | Verify real podcast/video chapter start timecodes against `.srt`/`.txt` topic pivots |
| [podcast-episode-title](skills/podcast-episode-title/SKILL.md) | Mine short spoken quotes from a podcast transcript to choose an episode title, verify against audio, and generate the URL slug |
| [podcast-youtube-thumbnail](skills/podcast-youtube-thumbnail/SKILL.md) | Design 1280×720 YouTube thumbnail A/B options and matching textless 2000×2000 podcast album art |
| [youtube-shorts-publish](skills/youtube-shorts-publish/SKILL.md) | Inspect, retitle, describe, schedule, and link Related Video for draft YouTube Shorts in YouTube Studio via Chrome |

## License

MIT. See [LICENSE](LICENSE).
