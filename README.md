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
| [redupdit](skills/redupdit/SKILL.md) | Triage saved Reddit posts into idempotent GitHub issues across your configured repos |
| [redupdit-setup](skills/redupdit-setup/SKILL.md) | Interactive setup for `redupdit` (owners, include/exclude repos, routing hints, 90-day window, Reddit source, optional Gist sync) |
| [riverside-fcpxml-fix](skills/riverside-fcpxml-fix/SKILL.md) | Fix Riverside.fm "Export timeline" FCPXML files for Final Cut Pro (green-screen compounds, blank frames, 4K formats, loudness, local video, name tags) |

## License

MIT. See [LICENSE](LICENSE).
