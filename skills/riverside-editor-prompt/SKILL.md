---
name: riverside-editor-prompt
description: Turn a Riverside.fm transcript export (.txt with speaker labels and/or .srt subtitles) into a single, ready-to-paste prompt for Riverside's built-in Editor AI agent — setting smart speaker-layout cuts and styled lower-third name tags with exact timecodes and spoken anchors, without touching subtitles or burning captions into the video. Use whenever the user wants Riverside's Editor agent to handle layout cuts and lower thirds instead of round-tripping through Final Cut Pro or another NLE.
---

# Riverside Editor Prompt (Layout + Lower Thirds)

Generate one self-contained prompt to paste into **Riverside's Editor AI agent** (works on Riverside Pro without MCP or an external NLE). It sets active-speaker vs. side-by-side layout cuts and places styled lower-third name tags at four consistent moments, while leaving transcript/caption correction to a separate local pass (see [`caption-correction`](../caption-correction/SKILL.md)).

## Inputs

- **Transcript** (required): Riverside's `.txt` export with speaker labels and timestamps, and/or `.srt` export for sub-second precision.
- **Host & guest details**: Host name + subtitle/URL (bottom-left), guest name + subtitle/URL (bottom-right).
- **Typography & style** (optional — ask or use user's brand defaults): font family (e.g. `Oxygen`, `Cardo`, `Open Sans`), bold/light weights and sizes (default: Bold size 64 for name, Light size 48 for subtitle/URL), white text, transparent background, drop shadow, 0.5 s fade in/out.

## Step 1: Map speakers and timecodes

- Identify the host vs. guest speaker labels in the transcript.
- Use `.srt` cues (when available) to pin exact start/end times to tenths of a second (`MM:SS.t`), especially for the opening cut, first solo turns, and the closing solo outro.

## Step 2: Build the layout plan

Show **only the active speaker** by default, except show **both speakers side-by-side** during:

1. **Opening**: from `00:00` until the guest begins their first substantial turn (not a brief "thanks for having me"). Cut to the guest alone at that timestamp.
2. **Quick back-and-forth**: runs of 3 or more consecutive short alternating turns (each ≤ ~8 s or ≤ ~25 words). Ignore single-word backchannels ("Yeah", "Right", "Um", "Okay") inside one speaker's longer turn.
3. **Closing wind-down**: from when the host starts thanking the guest / inviting their plug until the host begins their solo outro. Cut to the host alone from the solo outro to the end.

## Step 3: Place lower thirds (4 rules)

Derive up to four lower-third placements from the layout plan:

- Skip shots under 2 s.
- Start 0.5 s after the cut; hold 5 s (or until the layout changes).
- End 0.25 s before a speaker leaves the frame; **never show a speaker's tag while they are off screen**.
- Merge same-person tags that are less than 2.5 s apart.

| # | Moment | Who is tagged |
|---|---|---|
| 1 | Opening two-shot | Both (host bottom-left, guest bottom-right), 5 s |
| 2 | Guest's first solo shot | Guest only (bottom-right), 5 s |
| 3 | Host's first solo shot | Host only (bottom-left), 5 s |
| 4 | Closing two-shot | Both, from wind-down + 0.5 s until 0.25 s before host's solo outro |

Include **both** the exact timecode and a short quoted phrase from the transcript for each of the four moments so Riverside's Editor stays anchored even after minor trims.

## Step 4: Emit the prompt

Always specify the visual styling explicitly (transparent background, drop shadow, font + sizes) rather than relying on "use our Brand style" alone — Riverside's Editor agent can fail to read the Brand kit and fall back to a default dark strip behind the text.

```text
Do not modify the transcript, spelling, or subtitles, and do not burn captions into the video.

Apply smart layout cuts so only the active speaker is shown by default, EXCEPT show both speakers side-by-side during these ranges:
- 00:00–{{OPEN_END}} (opening intro; cut to {{GUEST_FIRST}} alone at {{OPEN_END}} when they start "{{GUEST_INTRO_QUOTE}}")
- {{EXCHANGE_RANGES}}
- {{CLOSE_START}}–{{OUTRO_START}} (closing wind-down from "{{CLOSE_QUOTE}}" until {{HOST_FIRST}}'s solo outro at {{OUTRO_START}}; cut to {{HOST_FIRST}} alone from {{OUTRO_START}} to the end)

Add lower thirds (name tags) with 0.5 s fade in and out (never show a speaker's tag while they are off screen):
- Host (bottom-left): "{{HOST_NAME}}" / "{{HOST_SUBTITLE}}"
- Guest (bottom-right): "{{GUEST_NAME}}" / "{{GUEST_SUBTITLE}}"

Style every lower-third text overlay with:
- Fully transparent background (no box or dark strip) and a standard drop shadow
- Font: {{FONT}} Bold size 64 for the speaker name, {{FONT}} Light size 48 for the subtitle/URL (white text)

Place them at these exact moments:
1. Opening two-shot (both): {{LT1_START}}–{{LT1_END}} ("{{LT1_QUOTE}}")
2. Guest's first solo shot ({{GUEST_FIRST}} only): {{LT2_START}}–{{LT2_END}} ("{{LT2_QUOTE}}")
3. Host's first solo shot ({{HOST_FIRST}} only): {{LT3_START}}–{{LT3_END}} ("{{LT3_QUOTE}}")
4. Closing two-shot (both): {{LT4_START}}–{{LT4_END}} ("{{LT4_QUOTE}}", ending 0.25 s before {{HOST_FIRST}}'s solo outro at {{OUTRO_START}})
```

## Operational gotchas (learned from live runs)

- **Edge-snap confirmation:** Riverside's Editor may pause mid-run and ask to snap a range boundary by a fraction of a second to an existing cut edge. Approving the recommended snap lets it continue to the lower thirds.
- **"Response was interrupted" after saving:** Sometimes the final chat reply drops even though **Progress details** shows both revisions saved (`Layout: done`, `Captions: done`). Check Progress details and the timeline before clicking **Try again** — retrying after a saved revision can duplicate overlays.
- **Restyling after the fact:** If the overlays land with a default dark background or wrong font, send a short follow-up targeting *all lower-third text overlays* (transparent background, drop shadow, font + sizes, timings/positions unchanged) — Riverside updates all overlays in one pass.
- **End-of-file flash:** Check the final ~0.2 s of the timeline; if one speaker's camera ends a few frames before the audio, Riverside can flash the other speaker after sign-off. Trim the tail by ~0.2 s if needed.
- **Keep captions off in Riverside:** Handle proper-noun and terminology fixes downstream on the exported `.srt`/`.txt` using [`caption-correction`](../caption-correction/SKILL.md).
