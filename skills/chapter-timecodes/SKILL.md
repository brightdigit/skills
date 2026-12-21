---
name: chapter-timecodes
description: Calculate the real chapter/section timecodes for a podcast or video episode by finding where each topic actually starts in the audio subtitle (.srt) or transcript (.txt), instead of trusting approximate timestamps from an episode description or AI markers. Use whenever the user asks to "fix the chapters", "calculate chapter timecodes", "find where each chapter starts", "align chapters to the transcript", or "the chapter times are off", and a transcript and/or SRT is available. Outputs plain `MM:SS - Title` lines with the verified timecodes.
---

# Chapter Timecode Verification

Chapter timestamps in an episode description or AI-generated outline are often approximate placeholders and can drift several minutes from where a topic genuinely begins. This skill finds the **actual** topic-pivot timestamps from the audio subtitles (`.srt`, which carry precise timecodes) and/or the transcript (`.txt`).

## Inputs

- **Chapter titles**: from an episode description's Chapters section, or a list the user provides. These give the ordered set of section names to locate.
- **`.srt`** (preferred for timing): audio subtitles with real `HH:MM:SS,mmm` timecodes.
- **`.txt`** (helps locate pivots): the transcript; may contain `[HH:MM:SS]` markers and section headers delimited by `---` lines, which indicate roughly where each section sits but **not** the precise start.

## Why the transcript section split isn't enough

A `.txt` transcript is often split into sections at somewhat arbitrary points — frequently mid-sentence, before the topic actually pivots. Treat section headers in `.txt` as a hint for *where to look*, not the answer. The real chapter start is the line where the conversation genuinely turns to the new topic (often a host cue like "Let's get into…", "what's your opinion on…", "We can start getting into…", "What's the likelihood that…").

## Workflow

For each chapter after the first:

1. **Find the section neighborhood** in the `.txt` (e.g. the `---`-delimited header, or `grep` the title) to know roughly where the topic begins.
2. **Identify the pivot line** — the sentence where the host/guest actually transitions into that topic. Prefer an explicit verbal cue introducing the subject over the first incidental mention.
3. **Locate that pivot phrase in the `.srt`** (`grep -n` a distinctive few words from it).
4. **Read the cue's timecode** — take the `begin` time of the SRT cue containing the pivot phrase, in `HH:MM:SS` (drop milliseconds; floor to the second).
5. The first chapter is always `00:00`.

Search by distinctive content words from the pivot, not filler. If a phrase appears multiple times, use surrounding context to pick the right occurrence (the one that introduces the section, usually the later/topical one, not an earlier passing reference).

## Output

Plain text, one chapter per line, in order:

```
00:00 - What's New in Swift & SwiftUI
09:56 - SwiftData
14:45 - Foundation Models
33:32 - Xcode Tooling
43:01 - AI Costs & Trade-offs
51:29 - Looking Ahead
```

No parentheses, no anchor links — bare `MM:SS` (or `HH:MM:SS` past an hour).

Briefly report, per chapter, the pivot phrase you anchored to and its timecode, so the user can sanity-check — especially any chapter that moved significantly from the original estimate.

## Example anchoring

| Chapter | Pivot phrase located in SRT | Timecode |
|---|---|---|
| SwiftData | "what's your opinion on SwiftData?" | 09:56 |
| Foundation Models | "Let's get into AI" | 14:45 |
| Xcode Tooling | "We can start getting into Xcode if you want to" | 33:32 |
| AI Costs & Trade-offs | "what happens when the pricing changes?" | 43:01 |

(Illustrative — pivots differ per episode.)
