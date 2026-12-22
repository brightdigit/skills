---
name: podcast-youtube-thumbnail
description: Design YouTube thumbnail options (1280x720) and matching textless square podcast album art (2000x2000) for a podcast episode from guest video frames/photos and the chosen episode title. Use when designing podcast video thumbnails, A/B Test & Compare finalists, or matching episode cover art.
---

# Podcast YouTube Thumbnails & Episode Album Art

Design two matching pieces of art for an episode:

1. **YouTube thumbnails**: 6–8 distinct 1280×720 options, narrowed with the host to **three finalists** for YouTube Test & Compare A/B testing (or a single direct pick).
2. **Podcast album art**: one square image (2000×2000; older feeds may use 1400×1400) for podcast apps — a tight, stylized portrait of the guest with **no text, logos, or episode number**.

The album art shares the color story of the **winning** thumbnail so both platforms read as the same episode. The thumbnail *options* themselves should not all share one palette (see "Vary the options").

## Inputs

- **Episode title** (ideally chosen first via `podcast-episode-title`) and **episode number**.
- **Guest name** and optional handle.
- **Guest image(s)**: video frames or photos. Pick sharp, well-lit frames with a natural smile and eyes open, looking at the camera or mid-sentence with energy. Avoid half-closed eyes and stiff surprised expressions unless the concept explicitly calls for it. (If an automated frame-extraction job writes a `DONE` sentinel file in the frames folder, wait for `DONE` before starting.)
- **Episode topic**: 1–2 visual themes from the transcript plus any featured project, framework, or product.
- **Show style reference** *(optional)*: if the show maintains its own thumbnail/album-art catalog or brand guidelines, load that reference first and layer it onto this workflow.

## Check recent channel art first

Before designing, view the 4–6 most recent thumbnails and album art from the show's playlist or RSS feed to match current house-style evolution and avoid repeating the exact palette of the previous episode.

- Automated fetchers and headless browsers are often blocked by `youtube.com` / `i.ytimg.com`, and podcast RSS feeds usually contain only square album art (`itunes:image`), not YouTube thumbnails.
- If recent thumbnails cannot be loaded in one try, **ask the user to paste screenshots of the latest thumbnails and album art** rather than designing blind.

## Vary the options

Give every episode its own visual pun and palette, and within a single episode's option set give each option a **different palette and concept** so the A/B finalists genuinely differ (for example: high-contrast black-and-white, a bright solid ground, a light OS/UI card theme, a dark IDE/code theme, or the guest's own graded room tones). Pair each album-art variant with one thumbnail palette, then match the final album art to the winning thumbnail.

## Thumbnail composition & typography

**Composition**
- Place the guest on the **right** third to half of the frame, head-and-shoulders, large, with the face as the focal point (flip left/right only when a frame's natural framing demands it).
- Stack the title text large on the **left** across 2–5 lines, filling the vertical height. It must remain legible at phone feed size (~320×180) and must never collide with or run under the guest's photo — break onto more lines or reduce size instead.
- **Never truncate the title** (no ellipses or cropped letters, even as a sight gag). Express visual jokes through typography scale, color, framing devices, or background motifs instead.
- Keep the **bottom-right corner** clear of key text or details (YouTube's duration badge covers it).
- Keep the episode number and guest name small and subordinate (e.g., an eyebrow label above the title or small badge top-right, plus a clean guest-name chip or footer line bottom-left).

**Reusable text & treatment styles** (offer more than one across options):
1. **Classic serif**: high-contrast serif in white with soft dark drop shadow and mixed word sizes for emphasis, over a darkened, blurred, or color-graded guest frame.
2. **Bold punch**: heavy condensed or extra-bold sans (often all-caps or italic), white plus one bright accent color on the hook word, strong outline/shadow/echo/glitch treatment, with a cutout guest outlined like a sticker or color-offset.
3. **Clean grotesk**: sentence-case geometric sans in white with the key phrase emphasized by scale, color, or a UI framing device, over a dark ground or clean topic illustration.
4. **Project-branded**: when the episode centers on a specific open-source project or product, borrow its site palette, typography feel, and recognizable visual language (e.g., dark code-window cards or cropped full-bleed logo bands behind a solid title panel).

**Backgrounds**
- Tie the background to the episode's topic with a recognizable visual pun or developer-familiar UI device drawn originally (e.g., code diff cards, speed lines, star trails, glitch scanlines, focus outlines, generic settings toggles, circuit traces).
- Otherwise use a dark, saturated gradient or a softly blurred, color-graded version of the guest's own frame.
- Photo cards (rounded or arch-topped with a crisp border or subtle glow) work well when a full cutout isn't needed.

## Album art formula

- **Crop**: tight square crop filling the frame with the guest's face — head near the top edge, shoulders running off the bottom, face roughly centered. Expression and sharpness matter most because podcast apps display cover art tiny.
- **No text or logos**: zero title text, episode numbers, or badges.
- **Color treatment**: gradient map, duotone, high-contrast monochrome, or glitch treatment matched to the winning thumbnail's palette. Subtle recurring textures (fine horizontal or vertical scanlines, a themed background pattern, or a minimal topic frame around the face) help episodes feel cohesive without looking identical.
- Present 2–3 album-art variants paired with distinct thumbnail palettes so the user picks the pair together.

## Logos & licensing

- When an episode focuses on a specific project, that project's **official logo file** from its own site may be used unmodified in thumbnails (scale, crop, or use its silhouette as a mask — never redraw, recolor, or distort it). Keep album art logo-free.
- Never use logos or wordmarks of unrelated companies, or copy another show's or film's title-card designs.
- Do not copy proprietary OS artwork (e.g., Apple SF Symbols, official Settings app icons, App Store badge designs) whose licenses restrict marketing use — draw original, look-alike-in-spirit shapes instead.

## Workflow

1. Confirm the chosen title and 1–2 strongest visual themes from the transcript.
2. Review the latest channel thumbnails/album art (asking for screenshots if blocked) and any featured project's branding. Plan a distinct palette per option.
3. Prepare guest cutouts when needed:
   - If `rembg` is unavailable, OpenCV GrabCut seeded with a head ellipse and torso rectangle — intersected with a head-ellipse + shoulder-trapezoid keep-mask to remove chairs/furniture, keeping the largest component, filling holes, and feathering lightly — works reliably. Inspect edges against light walls, chairs, and hair.
   - Alternatively use macOS Photos/Preview **Lift Subject**, or place the guest cleanly inside a bordered/glowing photo card.
4. Lay out all 6–8 thumbnail options (1280×720, labelled A, B, C… with concept name and palette) plus 2–3 paired album-art artboards (2000×2000) on a shared design canvas (or render PNGs + a contact sheet and phone-size ~320×180 preview with Pillow when exporting files directly).
5. Iterate with the host: drop weak options, swap faces or refine typography, and run a second round of fresh concepts if needed.
6. Narrow to **three finalists** for YouTube Test & Compare (or one final pick) and recommend a primary based on phone-size legibility and feed contrast. Confirm the album art matches the chosen thumbnail's palette.
7. After the episode ships, append the published thumbnail, finalists, and album art to the show's style catalog if it maintains one.

## Output

- Final thumbnails exported at **1280×720** (under 2 MB each, e.g. `ep-<NNN>-thumb-<A..C>.png`) and final album art at **2000×2000** (e.g. `ep-<NNN>-album-art.png`), plus a phone-size legibility preview when exporting image files directly.
