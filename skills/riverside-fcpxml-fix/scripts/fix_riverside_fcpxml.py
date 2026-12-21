#!/usr/bin/env python3
"""Fix a Riverside "Export timeline" FCPXML for Final Cut Pro.

Fixes applied (each can be disabled):
  1. Report media files referenced by the XML that are missing on disk.
  2. Declare each video asset at its real resolution (Riverside labels 4K
     media as 1080p) and set the project to the largest source resolution.
  3. Align every sync-clip's start with its inner clip. Riverside rounds it in
     the source's timebase, and for odd-rate media (e.g. ~23.998fps) this
     leaves a blank frame at the head or tail of the clip. Only the video moves:
     the nested audio is put back at Riverside's timing (else VFR speakers get
     overlaps and gaps at their cuts).
  4. Wrap each green-screen recording in a compound clip (background image
     under the video) and point every timeline cut at it, so Riverside's
     per-cut crop/position moves the background together with the person.
     The Keyer is NOT added: applied via XML it doesn't auto-sample the screen
     colour, so add it by hand once per compound in FCP.
  5. Add name-tag lower thirds (--lower-third). Riverside's export drops them.
     Each is a Basic Title (bold name, subtitle at 80% opacity) in its own
     connected storyline with a Cross Dissolve at the head and the tail.
  6. Swap a Riverside video for the participant's local recording
     (--local-video), shifting every cut so the edit is unchanged. Warns when
     the file has a video edit list: check the picture offset on the render.
  7. Master the speakers (--loudness): FCP plays Riverside's mono wavs at -6 dB
     per channel, so the mix lands around -19 LUFS. Writes one stereo master per
     speaker (the enhanced track, or Riverside's raw+enhanced blend, compressed)
     with one gain and one limiter shared by all speakers (on their summed,
     time-dilated peaks, so cross-talk can't clip) and repoints the clips.
  8. Turn slow volume fades into 2-frame steps. Riverside mutes with a 0 dB ->
     -96 dB keyframe pair but often omits the hold keyframe before it, so FCP
     fades the voice over seconds, mid-sentence (--keep-volume-ramps to skip).
  9. Close 1-frame holes in the layout and 1-frame flashes of another speaker
     by extending the preceding clip's video (--no-fix-holes, --no-fix-flash).

Usage:
  fix_riverside_fcpxml.py exportedTimeline.fcpxml [-o out.fcpxml]
      [--green NAME ...] [--no-green] [--background NAME]
      [--keep-formats] [--no-align] [--no-validate]
      [--lower-third "Name|subtitle|start|end|left|right" ...]
      [--local-video "ID=PATH@OFFSET"] [--loudness LUFS] [--master-dir DIR]
      [--no-fix-holes] [--no-fix-flash]
"""
import argparse, copy, glob, os, shutil, subprocess, sys, tempfile, wave
from pathlib import Path
import xml.etree.ElementTree as ET
from collections import Counter
from fractions import Fraction
from urllib.parse import unquote, urlparse


def t(s):
    return Fraction(s[:-1]) if s else Fraction(0)


def ts(x):
    """Fraction of seconds -> FCPXML time."""
    x = Fraction(x)
    return '0s' if x == 0 else f'{x.numerator}s' if x.denominator == 1 else f'{x.numerator}/{x.denominator}s'


def media_path(xml_dir, src):
    if src.startswith('file:'):
        src = unquote(urlparse(src).path)
    return src if os.path.isabs(src) else os.path.join(xml_dir, src)


def probe(path):
    """(width, height, frameDuration) of the first video stream, or None."""
    try:
        out = subprocess.run(
            ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
             'stream=width,height,r_frame_rate,avg_frame_rate', '-of', 'csv=p=0', path],
            capture_output=True, text=True, check=True).stdout.strip()
        w, h, rate, avg = out.split(',')[:4]
        num, den = rate.split('/')
        if int(num) >= 1000 * int(den):   # VFR reports the timebase (e.g. 90000/1); use the average
            num, den = avg.split('/')
        return int(w), int(h), f'{den}/{num}s' if den != '1' else f'1/{num}s'
    except Exception:
        return None


def is_green_screen(path, duration):
    """Sample a frame and check whether the frame border is mostly green."""
    W, H = 64, 36
    ss = float(duration) * 0.25 if duration else 10
    try:
        raw = subprocess.run(
            ['ffmpeg', '-v', 'error', '-ss', f'{ss:.2f}', '-i', path, '-frames:v', '1',
             '-vf', f'scale={W}:{H}', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
            capture_output=True, check=True).stdout
    except Exception:
        return False
    if len(raw) < W * H * 3:
        return False
    border = [(x, y) for y in range(H) for x in range(W)
              if y < H // 4 or x < W // 8 or x >= W - W // 8]
    green = 0
    for x, y in border:
        r, g, b = raw[(y * W + x) * 3:(y * W + x) * 3 + 3]
        if g > 60 and g > r * 1.25 and g > b * 1.25:
            green += 1
    return green / len(border) > 0.6


def format_name(w, h, frame_duration):
    fps = 1 / t(frame_duration)
    tag = {Fraction(24000, 1001): '2398', Fraction(30000, 1001): '2997',
           Fraction(60000, 1001): '5994'}.get(fps, str(round(float(fps))))
    # FCP's names: 1080p/720p by height, 4K by full size. "FFVideoFormat2160p24" (Riverside's
    # style) on the project sequence imports with "Encountered an unexpected value"
    size = f'{h}p' if (w, h) in ((1920, 1080), (1280, 720)) else f'{w}x{h}p'
    return f'FFVideoFormat{size}{tag}'


def find_dtd(version):
    for app in glob.glob('/Applications/Final Cut Pro*.app'):
        p = os.path.join(app, 'Contents/Frameworks/Interchange.framework/Versions/A/'
                              f'Resources/FCPXMLv{version.replace(".", "_")}.dtd')
        if os.path.exists(p):
            return p
    return None


BASIC_TITLE = '.../Titles.localized/Bumper:Opener.localized/Basic Title.localized/Basic Title.moti'
CROSS_DISSOLVE = 'FxPlug:4731E73A-8DAC-4113-9A30-AE85B1761265'


def add_lower_thirds(root, res, seq, formats, new_id, specs, fade='1/2', font='SF Pro Display'):
    """Riverside-style name tags: Basic Title in a connected storyline with
    Cross Dissolves, so the fade is an ordinary FCP transition."""
    fmt = formats[seq.get('format')]
    fd = t(fmt.get('frameDuration', '1/24s'))
    w, h = int(fmt.get('width')), int(fmt.get('height'))
    frames = lambda secs: round(Fraction(secs) / fd)            # snap to the sequence's frames
    ts = lambda n: f'{n * fd.numerator}/{fd.denominator}s' if n else '0s'
    gap = seq.find('spine/gap')
    base = max((int(c.get('lane', 0)) for c in gap), default=0) + 1
    busy = {}   # lane -> [(a, b)], so overlapping tags get their own lane
    title_id, dissolve_id = new_id(), new_id()
    ET.SubElement(res, 'effect', id=title_id, name='Basic Title', uid=BASIC_TITLE)
    ET.SubElement(res, 'effect', id=dissolve_id, name='Cross Dissolve', uid=CROSS_DISSOLVE)
    # Matched to the Riverside render (EAS-214, checked in a 4K FCP render): name
    # 3.2% of frame height, subtitle 2.1%, block centre ~89% down, outer edge 3.4% in.
    # adjust-transform position is in percent of frame height, origin at centre.
    x = 50 * w / h - 3.4 * w / h
    y = -37.8
    fade_n = frames(fade)
    for k, spec in enumerate(specs):
        name, sub, start, end, side = spec.split('|')
        a, b = frames(start), frames(end)
        lane = next(l for l in range(base, base + len(specs))
                    if all(b <= x or a >= y for x, y in busy.get(l, [])))
        busy.setdefault(lane, []).append((a, b))
        local = a - frames(t(gap.get('offset', '0s')) - t(gap.get('start', '0s')))
        # Anchored items must precede the gap's markers (DTD)
        at = next((i for i, c in enumerate(gap) if 'marker' in c.tag or c.tag in ('rating', 'keyword', 'metadata')), len(gap))
        sp = ET.Element('spine', lane=str(lane), offset=ts(local), name=f'Lower Third: {name}')
        gap.insert(at, sp)
        tr = ET.SubElement(sp, 'transition', name='Cross Dissolve', offset='0s', duration=ts(fade_n))
        ET.SubElement(tr, 'filter-video', ref=dissolve_id, name='Cross Dissolve')
        ti = ET.SubElement(sp, 'title', ref=title_id, offset='0s', name=f'{name} - Lower Third',
                           start='3600s', duration=ts(b - a))
        text = ET.SubElement(ti, 'text')
        ET.SubElement(text, 'text-style', ref=f'lt{k}n').text = name
        ET.SubElement(text, 'text-style', ref=f'lt{k}s').text = '\n' + sub
        common = dict(font=font, alignment=side, shadowColor='0 0 0 0.6',
                      shadowOffset='4 315', shadowBlurRadius='6')
        ET.SubElement(ET.SubElement(ti, 'text-style-def', id=f'lt{k}n'), 'text-style',
                      fontSize=str(round(h * 0.032)), fontFace='Bold', fontColor='1 1 1 1', **common)
        ET.SubElement(ET.SubElement(ti, 'text-style-def', id=f'lt{k}s'), 'text-style',
                      fontSize=str(round(h * 0.021)), fontFace='Regular', fontColor='1 1 1 0.8', **common)
        ET.SubElement(ti, 'adjust-transform', position=f'{-x if side == "left" else x:.4f} {y}')
        tr = ET.SubElement(sp, 'transition', name='Cross Dissolve', offset=ts(b - a - fade_n),
                           duration=ts(fade_n))
        ET.SubElement(tr, 'filter-video', ref=dissolve_id, name='Cross Dissolve')
        print(f'lower third: {name} ({side}) {float(a * fd):.3f}-{float(b * fd):.3f}s, lane {lane}')


def auto_lower_thirds(seq, host, guests, delay=Fraction(1, 2), hold=5, min_len=2, merge_gap=Fraction(5, 2),
                      min_tag=Fraction(3, 2)):
    """EAS name-tag rules, from the cuts: the host's first solo shot, each guest's
    first solo shot, the first shot with everyone, and the last shot with everyone
    through to the end. Host bottom-left, guests bottom-right.
    A tag never shows while its person is off screen: it ends 1/4 s before they
    leave the shot, tags are only merged across time they are on screen, and a
    tag cut shorter than min_tag is dropped.
    host / guests: (name, subtitle, recording-id substring)."""
    gap = seq.find('spine/gap')
    people = [host] + guests
    who = lambda sc: next((p for p in people if p[2] in (sc.get('name') or '')), None)
    clips = [(t(sc.get('offset')), t(sc.get('offset')) + t(sc.get('duration')), who(sc))
             for sc in gap.findall('sync-clip')]
    unknown = {sc.get('name') for sc in gap.findall('sync-clip') if who(sc) is None}
    if unknown:
        sys.exit(f'auto lower thirds: no --host/--guest id matches {sorted(unknown)}')
    end = t(gap.get('duration'))
    cuts = sorted({0, end} | {x for a, b, _ in clips for x in (a, b)})
    segs = []                                   # (start, end, frozenset of people on screen)
    for a, b in zip(cuts, cuts[1:]):
        on = frozenset(p for x, y, p in clips if x <= a < y)
        if segs and segs[-1][2] == on:
            segs[-1] = (segs[-1][0], b, on)
        else:
            segs.append((a, b, on))
    everyone = frozenset(people)
    long_enough = [sg for sg in segs if sg[1] - sg[0] >= min_len]
    tags = []                                   # (person, start, end)

    def first(cond, label):
        sg = next((sg for sg in long_enough if cond(sg[2])), None)
        if sg is None:
            print(f'  auto lower thirds: no shot for "{label}"')
        return sg

    def leaves(person, a):
        """When the person is next off screen at or after a (end of the timeline if never)."""
        return next((sg[0] for sg in segs if sg[1] > a and person not in sg[2]), end)

    def tag(person, sg, to_end=False):
        a = sg[0] + delay
        b = min(end if to_end else min(a + hold, sg[1] - Fraction(1, 4)),
                leaves(person, a) - Fraction(1, 4))
        if b - a < min_tag:
            print(f'  auto lower thirds: {person[0]} leaves the shot at {float(b + Fraction(1, 4)):.3f}s; '
                  f'tag at {float(a):.3f}s dropped')
            return
        tags.append((person, a, b))

    for p in people:
        sg = first(lambda on, p=p: on == {p}, f'{p[0]} solo')
        if sg:
            tag(p, sg)
    sg = first(lambda on: on == everyone, 'everyone')
    if sg:
        for p in people:
            tag(p, sg)
    last = next((sg for sg in reversed(long_enough) if sg[2] == everyone), None)
    if last:
        for p in people:
            tag(p, last, to_end=True)
    # Merge a person's tags that (nearly) touch, e.g. host solo straight into the first two-shot
    tags.sort(key=lambda x: (people.index(x[0]), x[1]))
    merged = []
    for p, a, b in tags:
        if (merged and merged[-1][0] == p and a - merged[-1][2] <= merge_gap
                and leaves(p, merged[-1][2]) >= a):
            merged[-1] = (p, merged[-1][1], max(b, merged[-1][2]))
        else:
            merged.append((p, a, b))
    return [f'{p[0]}|{p[1]}|{a}|{b}|{"left" if p is host else "right"}' for p, a, b in merged]


def ffprobe_value(path, stream, entry):
    return subprocess.run(['ffprobe', '-v', 'error', '-select_streams', stream, '-show_entries', entry,
                           '-of', 'csv=p=0', path], capture_output=True, text=True).stdout.strip()


def video_edit_list(path):
    """Media times of the first video stream's edit list entries (-1 = empty edit), from
    the mov demuxer's debug log; [] when there is no edit list."""
    log = subprocess.run(['ffprobe', '-v', 'debug', '-select_streams', 'v:0', '-show_entries',
                          'stream=index', '-of', 'csv=p=0', path], capture_output=True, text=True).stderr
    vidx = ffprobe_value(path, 'v:0', 'stream=index') or '0'
    out = []
    for line in log.splitlines():
        if f'Processing st: {vidx}, edit list' in line and 'media time:' in line:
            out.append(int(line.split('media time:')[1].split(',')[0]))
    return out


def use_local_video(root, res, asset, path, shift, format_for, new_id):
    """Show the participant's local recording instead of a Riverside video, where
    local time = Riverside time + shift. Riverside's clip stays as the parent of the
    nested wavs (video off); the local file is anchored above it with the clip's
    crop/transform, so each cut shows the same moment and the audio is untouched.
    Re-pointing the parent at the local file silenced the wavs: FCP reads anchored
    offsets in the parent's timebase, and the local file's VFR rate put them off grid."""
    info = probe(path)
    if not info:
        sys.exit(f'--local-video: cannot read {path}')
    dur = Fraction(ffprobe_value(path, 'v:0', 'format=duration'))
    clips = [c for c in root.iter('asset-clip') if c.get('ref') == asset.get('id')]
    used = max((t(c.get('start')) + t(c.get('duration')) for c in clips), default=0)
    if used + shift > dur:
        sys.exit(f'--local-video: the cuts need {float(used + shift):.2f}s of {path} but it is {float(dur):.2f}s')
    local = ET.Element('asset', id=new_id(), name=os.path.basename(path), start='0s', duration=ts(dur),
                       hasVideo='1', format=format_for(*info), videoSources='1', hasAudio='0')
    # Declare the file's real audio so it can be switched off: declared as silent, FCP
    # still played it (Opal's camera mic, ~0.9 s off the Riverside voice: an echo)
    channels = ffprobe_value(path, 'a:0', 'stream=channels')
    if channels:
        local.set('hasAudio', '1')
        local.set('audioSources', '1')
        local.set('audioChannels', channels)
        local.set('audioRate', ffprobe_value(path, 'a:0', 'stream=sample_rate'))
    ET.SubElement(local, 'media-rep', kind='original-media', src=Path(path).resolve().as_uri())
    res.insert(list(res).index(asset) + 1, local)
    # FCP starts the file's time at its latest-starting stream, while ffmpeg (and the
    # frame match that measured shift) uses the video pts. EAS-215's Opal .mov: audio
    # starts at 0.3086s and the export showed the picture 0.32-0.34s early until this.
    starts = [Fraction(s) for s in subprocess.run(
        ['ffprobe', '-v', 'error', '-show_entries', 'stream=start_time', '-of', 'csv=p=0', path],
        capture_output=True, text=True).stdout.split() if s not in ('', 'N/A')]
    video_start = Fraction(ffprobe_value(path, 'v:0', 'stream=start_time') or 0)
    lead = max(starts, default=0) - video_start
    edits = video_edit_list(path)
    if video_start or any(m != 0 for m in edits) or len(edits) > 1:
        print(f'  WARNING: {os.path.basename(path)} has a video edit list {edits or ""} / video start_time '
              f'{float(video_start):.4f}s. FCP maps such files differently from ffmpeg (EAS-218: picture '
              f'2.13 s late, fixed with +2.133 s; EAS-217: 0.12 s early). Verify the picture offset on the '
              f'FCP render against Riverside\'s video (solo shots) and correct OFFSET by what you measure.')
    if lead:
        print(f'local video: streams start {float(lead):.4f}s after the video; FCP time = video pts - that')
        shift -= lead
    for clip in clips:
        start = t(clip.get('start'))
        top = ET.Element('asset-clip', ref=local.get('id'), lane='1', offset=clip.get('start'),
                         name=local.get('name'), start=ts(start + shift), duration=clip.get('duration'),
                         srcEnable='video')
        # Copy the crop/transform rather than move it: FCP ignores srcEnable on clips in a
        # sync-clip, so Riverside's video still shows; same framing keeps it hidden underneath
        for child in list(clip):
            if child.tag.startswith('adjust-') and child.tag not in ('adjust-volume', 'adjust-panner'):
                child = copy.deepcopy(child)
                for kf in child.iter('keyframe'):
                    kf.set('time', ts(t(kf.get('time')) + shift))
                top.append(child)
        if channels:   # silenced three ways: srcEnable, -96 dB and every channel inactive
            ET.SubElement(top, 'adjust-volume', amount='-96dB')
            ET.SubElement(top, 'audio-channel-source', role='dialogue', active='0',
                          srcCh=', '.join(str(i) for i in range(1, int(channels) + 1)))
        # anchored items follow the clip's intrinsic params
        first = next((i for i, c in enumerate(clip) if c.get('lane') is not None
                      or 'marker' in c.tag or c.tag == 'audio-channel-source'), len(clip))
        clip.insert(first, top)
        clip.set('srcEnable', 'audio')
    print(f'local video: {path} shown over {asset.get("name")} in {len(clips)} clips (shift {float(shift):+.4f}s)')
    return local


def db_of(v):
    return float(v.replace('dB', '')) if v else 0.0


def volume_of(el):
    """(static dB, [(local time, dB)]) of an audio clip's adjust-volume."""
    av = el.find('adjust-volume')
    if av is None:
        return 0.0, []
    ks = [(t(k.get('time')), db_of(k.get('value'))) for k in av.iter('keyframe')]
    return db_of(av.get('amount', '0dB')), ks


def audio_segments(gap, assets):
    """Every enabled audio clip in the project gap (connected, or nested in a sync-clip's
    inner clip) as dict(el, ref, a, b, src) in timeline seconds (a, b) and source seconds."""
    is_audio = lambda el: (el.tag in ('asset-clip', 'audio') and el.get('ref') in assets
                           and assets[el.get('ref')].get('hasVideo') != '1' and el.get('enabled') != '0')
    gs, go = t(gap.get('start', '0s')), t(gap.get('offset', '0s'))
    out = []

    def add(el, base):          # base: timeline time of the parent's local zero
        o, s, d = t(el.get('offset')), t(el.get('start')), t(el.get('duration'))
        out.append(dict(el=el, ref=el.get('ref'), a=base + o, b=base + o + d, src=s))

    for c in gap:
        if is_audio(c):
            add(c, go - gs)
        elif c.tag == 'sync-clip':
            so, sst = t(c.get('offset')), t(c.get('start'))
            for ic in c:
                if is_audio(ic):
                    add(ic, go + so - gs - sst)
                elif ic.tag in ('asset-clip', 'ref-clip'):
                    io, ist = t(ic.get('offset')), t(ic.get('start'))
                    for au in ic:
                        if is_audio(au):
                            add(au, go + so - gs + io - sst - ist)
    return out


def speaker_of(name):
    """Recording id of a Riverside wav: '<id>-audio.wav' / '<id>-enhanced.wav'."""
    for suffix in ('-audio', '-enhanced'):
        if suffix in name:
            return name.split(suffix)[0]
    return None


def read_mono16(path):
    import numpy as np
    with wave.open(path) as w:
        if w.getsampwidth() != 2:
            sys.exit(f'loudness: {path} is not 16-bit')
        sr, nch = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    return (x.reshape(-1, nch).mean(1) if nch > 1 else x), sr


def master_audio(root, project_seq, assets, xml_dir, out_dir, master_dir, src_of, target,
                 ceiling_db=-2.0, block=240, reach=12, dilation=Fraction(8, 100),
                 compressor='acompressor=threshold=0.05:ratio=3:attack=5:release=120:knee=4:makeup=1'):
    """Loudness-master the speakers' audio for FCP: one stereo 24-bit master per speaker,
    played at 0 dB with Riverside's mutes, one gain and one limiter shared by all speakers.

    Riverside either plays only the enhanced track (raw at -96 dB), or blends raw and
    enhanced (both audible, same keyframes; EAS-217 v2: -6 dB each, its "lighter Magic
    Audio"). For a blend, each speaker's master is that blend with a gentle compressor
    (the raw mics clip, crest factor ~12 dB) and the raw clips are disabled.

    The limiter works on each speaker's block peaks dilated by +-`dilation` and summed,
    after moving the speakers to a common clock by their most common offset: Riverside's
    per-cut offsets vary by tens of ms (EAS-216/218: a constant-offset sum let cross-talk
    clip at 0 to +1 dBTP). Loudness is measured on the timeline as FCP plays it."""
    import numpy as np
    gap = project_seq.find('spine/gap')
    segs = audio_segments(gap, assets)
    kind = lambda r: ('enh' if (assets[r].get('name') or '').endswith('-enhanced.wav') else
                      'raw' if (assets[r].get('name') or '').endswith('-audio.wav') else None)
    speakers = sorted({speaker_of(assets[s['ref']].get('name')) for s in segs if kind(s['ref'])})
    if not speakers:
        print('loudness: no Riverside audio tracks found'); return
    ref_of = {(speaker_of(a.get('name')), kind(i)): i for i, a in assets.items() if kind(i)}
    missing = [sp for sp in speakers if not os.path.exists(src_of(assets[ref_of[(sp, 'enh')]]) or '')
               ] if all((sp, 'enh') in ref_of for sp in speakers) else speakers
    if missing:
        print(f'loudness: enhanced track missing for {missing}; skipped'); return

    # Blend or enhanced only? Compare raw and enhanced clips of the same cut
    def levels(el):
        st, ks = volume_of(el)
        return tuple(v for _, v in ks) if ks else (st,)
    audible = lambda lv: max(lv) > -90
    pairs = Counter()
    raw_on, enh_on = Counter(), Counter()
    by_parent = {}
    for s in segs:
        by_parent.setdefault((s['a'], s['b'], speaker_of(assets[s['ref']].get('name'))), {})[kind(s['ref'])] = s['el']
    for d in by_parent.values():
        if 'raw' in d and 'enh' in d:
            lr, le = levels(d['raw']), levels(d['enh'])
            if audible(lr) and audible(le):
                pairs['both'] += 1
                raw_on[max(lr)] += 1; enh_on[max(le)] += 1
                pairs['same'] += lr == le
            elif audible(le):
                pairs['enh'] += 1
    blend = pairs['both'] > 0.5 * (pairs['both'] + pairs['enh'])
    if blend:
        lr, le = raw_on.most_common(1)[0][0], enh_on.most_common(1)[0][0]
        if pairs['same'] < 0.9 * pairs['both']:
            print('  warning: raw and enhanced volume keyframes differ in '
                  f'{pairs["both"] - pairs["same"]} of {pairs["both"]} cuts; blending at the most common levels')
        missing = [sp for sp in speakers if (sp, 'raw') not in ref_of
                   or not os.path.exists(src_of(assets[ref_of[(sp, 'raw')]]) or '')]
        if missing:
            sys.exit(f'loudness: raw track missing for {missing} (needed for the blend)')
        print(f'loudness: Riverside blends raw ({lr:+.1f} dB) and enhanced ({le:+.1f} dB) in '
              f'{pairs["both"]} cuts; mastering the blend')
    else:
        le = 0.0
        print('loudness: Riverside plays the enhanced tracks only')

    # Each speaker's signal (source time)
    tracks = {}
    sr = None
    for sp in speakers:
        e, sr = read_mono16(src_of(assets[ref_of[(sp, 'enh')]]))
        if blend:
            r, _ = read_mono16(src_of(assets[ref_of[(sp, 'raw')]]))
            x = np.zeros(max(len(r), len(e)), np.float32)
            x[:len(r)] += r * np.float32(10 ** (lr / 20)); x[:len(e)] += e * np.float32(10 ** (le / 20))
            del r, e
            p = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'f32le', '-ar', str(sr), '-ac', '1', '-i', '-',
                                '-af', compressor, '-f', 'f32le', '-ar', str(sr), '-ac', '1', '-'],
                               input=x.tobytes(), capture_output=True)
            if p.returncode:
                sys.exit('loudness: compressor failed: ' + p.stderr.decode(errors='replace')[-500:])
            y = np.frombuffer(p.stdout, np.float32)
            x[:min(len(x), len(y))] = y[:len(x)]
            del y
        else:
            x = e
        tracks[sp] = x

    # Rewrite the clip gains: masters play at 0 dB (Riverside's blend share removed), raw off
    def set_static(el, amount):
        av = el.find('adjust-volume')
        if av is None:
            av = ET.Element('adjust-volume'); el.insert(0, av)
        for ch in list(av):
            av.remove(ch)
        av.attrib.clear(); av.set('amount', amount)
    fmt_db = lambda v: '0dB' if abs(v) < 0.05 else f'{v:.1f}dB'
    for s in audio_segments(gap, assets) + [dict(el=e) for e in root.iter() if e.tag in ('asset-clip', 'audio')
                                            and e.get('enabled') == '0']:
        el = s['el']
        k = kind(el.get('ref')) if el.get('ref') in assets else None
        if k == 'raw' and blend:
            el.set('enabled', '0'); set_static(el, '-96dB')
        elif k == 'enh' and le:
            av = el.find('adjust-volume')
            if av is not None:
                kfs = list(av.iter('keyframe'))
                if not kfs and db_of(av.get('amount', '0dB')) > -90:   # with keyframes, they set the level
                    av.set('amount', fmt_db(db_of(av.get('amount', '0dB')) - le))
                for kf in kfs:
                    if db_of(kf.get('value')) > -90:
                        kf.set('value', fmt_db(db_of(kf.get('value')) - le))

    # Enhanced segments as FCP will play them (source -> timeline, gains)
    segs = [s for s in audio_segments(gap, assets) if kind(s['ref']) == 'enh']
    for s in segs:
        s['sp'] = speaker_of(assets[s['ref']].get('name'))
        s['vol'] = volume_of(s['el'])
    dur = t(gap.get('duration'))

    # Common clock: each speaker's most common source offset vs the first speaker, read
    # where both play at the same timeline moment (all share one recording clock)
    def overlaps(sp, ref):
        votes = Counter()
        A = sorted((s for s in segs if s['sp'] == sp), key=lambda s: s['a'])
        B = sorted((s for s in segs if s['sp'] == ref), key=lambda s: s['a'])
        j = 0
        for s in A:
            while j < len(B) and B[j]['b'] <= s['a']:
                j += 1
            k = j
            while k < len(B) and B[k]['a'] < s['b']:
                o = min(s['b'], B[k]['b']) - max(s['a'], B[k]['a'])
                if o > 0:
                    votes[(s['src'] - s['a']) - (B[k]['src'] - B[k]['a'])] += o
                k += 1
        return votes
    delta = {speakers[0]: Fraction(0)}
    for sp in speakers[1:]:
        votes = overlaps(sp, speakers[0])
        if votes:
            dd, w = votes.most_common(1)[0]
            near = sum(v for k, v in votes.items() if abs(k - dd) <= dilation)
            print(f'loudness: {sp} plays {float(dd) * 1000:+.1f} ms vs {speakers[0]} '
                  f'({float(w / sum(votes.values())):.0%} of overlapping time; '
                  f'{float(near / sum(votes.values())):.0%} within the limiter\'s +-{float(dilation) * 1000:.0f} ms)')
            if near < Fraction(99, 100) * sum(votes.values()):
                print('  warning: some cross-talk is further off; check the true peak on the export')
        else:
            dd = Fraction(0)
        delta[sp] = dd
    d_of = {sp: round(delta[sp] * sr) for sp in speakers}
    lo = min(-d for d in d_of.values())
    n = max(len(tracks[sp]) - d_of[sp] for sp in speakers) - lo
    nb = -(-n // block)
    K = max(1, round(dilation * sr / block))

    def dilate(p):
        m = p.copy()
        for s in range(1, K + 1):
            m[s:] = np.maximum(m[s:], p[:-s]); m[:-s] = np.maximum(m[:-s], p[s:])
        return m
    peak = np.zeros(nb, np.float32)
    dsum = np.zeros(nb, np.float32)
    for sp in speakers:
        y = np.zeros(nb * block, np.float32)
        y[-d_of[sp] - lo:-d_of[sp] - lo + len(tracks[sp])] = tracks[sp]
        pk = np.abs(y).reshape(nb, block).max(1)
        del y
        peak = np.maximum(peak, pk)
        dsum += dilate(pk)
    peak = np.maximum(peak, dsum)
    ceiling = 10 ** (ceiling_db / 20)
    centers = np.arange(nb) * block + block / 2

    def envelope(gain):
        r = np.minimum(1, ceiling / np.maximum(peak * gain, 1e-9))
        m = r.copy()                           # sliding minimum over +-(reach+1) blocks, then a
        for s in range(1, reach + 2):          # moving average over +-reach: never above r
            m[s:] = np.minimum(m[s:], r[:-s]); m[:-s] = np.minimum(m[:-s], r[s:])
        c = np.concatenate([[0], np.cumsum(m, dtype=np.float64)])
        i = np.arange(nb)
        g = (c[np.minimum(i + reach + 1, nb)] - c[np.maximum(i - reach, 0)]) / (
            np.minimum(i + reach + 1, nb) - np.maximum(i - reach, 0))
        return g.astype(np.float32)

    def processed(sp, gain, g, a, b):
        """Samples a..b of a speaker's master (mono)."""
        a, b = max(a, 0), min(b, len(tracks[sp]))
        if b <= a:
            return np.zeros(0, np.float32)
        u = np.arange(a, b) - d_of[sp] - lo
        return tracks[sp][a:b] * np.float32(gain) * np.interp(u, centers, g).astype(np.float32)

    def timeline(gain, g):
        out = np.zeros(int(round(dur * sr)), np.float32)
        for s in segs:
            a, b = int(round(s['a'] * sr)), int(round(s['b'] * sr))
            a0 = max(a, 0); b = min(b, len(out))
            if b <= a0:
                continue
            s0 = int(round(s['src'] * sr)) + (a0 - a)
            x = processed(s['sp'], gain, g, s0, s0 + (b - a0))
            st, ks = s['vol']
            if ks:
                tt = float(s['src']) + (a0 - a + np.arange(len(x))) / sr
                lvl = 10 ** (np.interp(tt, [float(k) for k, _ in ks], [v for _, v in ks]) / 20)
                x = x * lvl.astype(np.float32)
            else:
                x = x * np.float32(10 ** (st / 20))
            out[a0:a0 + len(x)] += x
        return out

    def measure(x):
        proc = subprocess.Popen(['ffmpeg', '-hide_banner', '-nostats', '-f', 'f32le', '-ar', str(sr), '-ac', '1',
                                 '-i', '-', '-af', 'ebur128=peak=true:framelog=verbose', '-f', 'null', '-'],
                                stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        step = sr * 600
        import threading
        err = []
        th = threading.Thread(target=lambda: err.append(proc.stderr.read().decode(errors='replace')))
        th.start()
        for a in range(0, len(x), step):
            proc.stdin.write(x[a:a + step].tobytes())
        proc.stdin.close(); th.join(); proc.wait()
        lines = err[0].splitlines()
        i = float([l.split()[1] for l in lines if l.strip().startswith('I:')][-1]) + 3.01   # dual mono
        tp = float([l.split()[1] for l in lines if l.strip().startswith('Peak:')][-1])
        return i, tp

    gain = 1.0
    for _ in range(6):
        g = envelope(gain)
        integrated, tp = measure(timeline(gain, g))
        if abs(integrated - target) < 0.15:
            break
        gain *= 10 ** ((target - integrated) / 20)
    g = envelope(gain)
    print(f'loudness: gain {20 * np.log10(gain):+.1f} dB, limiter on {np.mean(g < 0.999):.1%} of the time '
          f'(max {-20 * np.log10(g.min()):.1f} dB), ceiling {ceiling_db} dBFS')

    suffix = '-blend-master.wav' if blend else '-enhanced-master.wav'
    stale = '-enhanced-master.wav' if blend else '-blend-master.wav'
    os.makedirs(master_dir, exist_ok=True)
    for sp in speakers:
        out = os.path.join(master_dir, sp + suffix)
        with wave.open(out, 'wb') as w:
            w.setnchannels(2); w.setsampwidth(3); w.setframerate(sr)
            step = sr * 600
            for s0 in range(0, len(tracks[sp]), step):
                y = processed(sp, gain, g, s0, s0 + step)
                q = np.clip(np.round(y * 8388607), -8388608, 8388607).astype('<i4')
                w.writeframes(np.repeat(q.view(np.uint8).reshape(-1, 4)[:, :3], 2, axis=0).tobytes())
        a = assets[ref_of[(sp, 'enh')]]
        a.set('name', os.path.basename(out))
        a.set('audioChannels', '2')
        rep = a.find('media-rep')
        rep.set('src', os.path.relpath(out, out_dir) if not os.path.isabs(rep.get('src')) and
                not rep.get('src').startswith('file:') else Path(out).resolve().as_uri())
        print(f'loudness: wrote {out}')
        old = os.path.join(master_dir, sp + stale)
        if os.path.exists(old):                 # this script's own earlier output, now unreferenced
            os.remove(old)
            print(f'loudness: removed stale {old}')
    print(f'loudness: expected mix {integrated:.1f} LUFS, true peak {tp:.1f} dBTP (verify on the export)')


def hold_volume_steps(root, ramp=Fraction(2, 24), min_step=40):
    """Riverside mutes with a 2-frame 0 dB -> -96 dB ramp, but often leaves out the hold
    keyframe before it, so FCP interpolates across the whole gap and the voice fades out
    (or in) over seconds, mid-sentence. Hold the earlier value until `ramp` before the
    later keyframe. Returns (steps fixed, total seconds that were fading)."""
    fixed, fading = 0, Fraction(0)
    for av in root.iter('adjust-volume'):
        for anim in av.iter('keyframeAnimation'):
            kfs = list(anim)
            for i in range(len(kfs) - 1, 0, -1):
                a, b = kfs[i - 1], kfs[i]
                ta, tb = t(a.get('time')), t(b.get('time'))
                va, vb = (float(k.get('value').replace('dB', '')) for k in (a, b))
                if abs(vb - va) >= min_step and tb - ta > ramp:
                    hold = ET.Element('keyframe', time=ts(tb - ramp), value=a.get('value'))
                    anim.insert(i, hold)
                    fixed += 1
                    fading += tb - ta
    return fixed, fading


def close_holes(seq, assets, formats, fix_flash=True):
    """Riverside's layout sometimes leaves a frame with no clip on screen (black in FCP;
    EAS-218 at 06:14.083) or a single frame of the other speaker between two clips of the
    same speaker, left over from a cut (EAS-218 at 55:41.08). Both are closed by extending
    the preceding clip's video by that frame; its audio is untouched. A flash is only
    removed when its own audio is muted."""
    gap = seq.find('spine/gap')
    fd = t(formats[seq.get('format')].get('frameDuration', '1/24s'))
    is_audio = lambda el: (el.tag in ('asset-clip', 'audio') and el.get('ref') in assets
                           and assets[el.get('ref')].get('hasVideo') != '1')
    span = lambda sc: (t(sc.get('offset')), t(sc.get('offset')) + t(sc.get('duration')))

    def extend(sc, by):
        sc.set('duration', ts(t(sc.get('duration')) + by))
        inner = next(c for c in sc if c.tag in ('asset-clip', 'ref-clip'))
        inner.set('duration', ts(t(inner.get('duration')) + by))
        for c in inner:                       # the local-video overlay (--local-video)
            if c.tag == 'asset-clip' and c.get('lane') and int(c.get('lane')) > 0 and not is_audio(c):
                c.set('duration', ts(t(c.get('duration')) + by))

    def muted(sc):
        for el in sc.iter():
            if is_audio(el) and el.get('enabled') != '0':
                st, ks = volume_of(el)
                if max([v for _, v in ks] or [st]) > -90:
                    return False
        return True

    def at(x, clips, cond):
        return [c for c in clips if cond(span(c), x)]

    gs = t(gap.get('start', '0s'))
    fmt_t = lambda x: f'{int((x - gs) // 60)}:{float((x - gs) % 60):06.3f}'
    if fix_flash:
        clips = gap.findall('sync-clip')
        for x in clips:
            a, b = span(x)
            if b - a > fd:
                continue
            before = at(a, clips, lambda s, p: s[1] == p)
            after = at(b, clips, lambda s, p: s[0] == p)
            others = [c for c in clips if c is not x and span(c)[0] < b and span(c)[1] > a]
            names = {c.get('name') for c in before} & {c.get('name') for c in after}
            if (others or len(before) != 1 or len(after) != 1 or x.get('name') in names or not names
                    or not muted(x)):
                continue
            gap.remove(x)
            extend(before[0], b - a)
            clips = gap.findall('sync-clip')
            print(f'flash: removed a {int((b - a) / fd)}-frame clip of {x.get("name")} at {fmt_t(a)} '
                  f'between two clips of {before[0].get("name")}; extended the first one\'s video')
    clips = sorted(gap.findall('sync-clip'), key=lambda c: span(c))
    end = gs + t(gap.get('duration'))
    cur, holes = gs, []
    for c in clips:
        a, b = span(c)
        if a > cur:
            holes.append((cur, a))
        cur = max(cur, b)
    if cur < end:
        holes.append((cur, end))
    for a, b in holes:
        prev = [c for c in clips if span(c)[1] == a]
        if b - a <= fd and prev:
            extend(prev[0], b - a)
            print(f'hole: nothing on screen at {fmt_t(a)} ({int((b - a) / fd)} frame); '
                  f'extended {prev[0].get("name")}\'s video')
        else:
            print(f'  warning: nothing on screen {fmt_t(a)}-{fmt_t(b)}; not fixed')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input')
    ap.add_argument('-o', '--output', help='default: <input>-fixed.fcpxml')
    ap.add_argument('--green', action='append', metavar='NAME',
                    help='asset name substring of a green-screen video (repeatable; default: auto-detect)')
    ap.add_argument('--no-green', action='store_true', help='skip the background compounds')
    ap.add_argument('--background', metavar='NAME', help='asset name substring of the background image')
    ap.add_argument('--keep-formats', action='store_true', help="don't correct resolutions / project format")
    ap.add_argument('--no-align', action='store_true', help="don't align sync-clip starts")
    ap.add_argument('--no-validate', action='store_true', help="don't validate against FCP's DTD")
    ap.add_argument('--no-fix-holes', action='store_true',
                    help="don't close 1-frame holes in the layout (nothing on screen)")
    ap.add_argument('--no-fix-flash', action='store_true',
                    help="don't remove 1-frame clips of another speaker between two clips of the same "
                         "speaker (their audio muted); default: replace each with the preceding clip's video")
    ap.add_argument('--master-dir', metavar='DIR',
                    help='where --loudness writes the master wavs (default: next to the input XML)')
    ap.add_argument('--keep-volume-ramps', action='store_true',
                    help="don't turn Riverside's slow 0/-96 dB volume fades into 2-frame steps")
    ap.add_argument('--lower-third', action='append', default=[], metavar='SPEC',
                    help='"Name|subtitle|start|end|left|right": a name tag from start to end '
                         '(seconds on the timeline), bottom-left or bottom-right (repeatable)')
    ap.add_argument('--host', metavar='"Name|subtitle|ID"',
                    help='with --guest: add name tags by the EAS rules (see auto_lower_thirds); '
                         'ID is a substring of the recording id (check a frame to know who is who)')
    ap.add_argument('--guest', action='append', default=[], metavar='"Name|subtitle[|ID]"',
                    help='guest name tag; ID optional with one guest (the other recording)')
    ap.add_argument('--local-video', action='append', default=[], metavar='"ID=PATH@OFFSET"',
                    help='use a local recording for the video asset whose name contains ID; '
                         'OFFSET (seconds, e.g. 11.6 or 280/24) = local time - Riverside time, '
                         'measured by matching frames (see SKILL.md)')
    ap.add_argument('--loudness', type=float, metavar='LUFS',
                    help='master the speakers to this integrated loudness (e.g. -14): writes '
                         '<id>-enhanced-master.wav, or <id>-blend-master.wav when Riverside blends the raw '
                         'and enhanced tracks, and repoints the enhanced clips to them')
    args = ap.parse_args()

    src = args.input
    dst = args.output or os.path.splitext(src)[0] + '-fixed.fcpxml'
    xml_dir = os.path.dirname(os.path.abspath(src))
    tree = ET.parse(src)
    root = tree.getroot()
    res = root.find('resources')
    assets = {a.get('id'): a for a in res.iter('asset')}
    formats = {f.get('id'): f for f in res.iter('format')}
    used = {e.get('id') for e in res}
    project_seq = root.find('.//project/sequence')

    def new_id():
        i = next(i for i in range(len(used), 100000) if f'r{i}' not in used)
        used.add(f'r{i}')
        return f'r{i}'

    def src_of(a):
        rep = a.find('media-rep')
        return media_path(xml_dir, rep.get('src')) if rep is not None else None

    # 1. Missing media
    missing = [a.get('name') for a in assets.values() if not os.path.exists(src_of(a) or '')]
    print(f'missing media: {len(missing)}')
    for name in missing:
        print(f'  MISSING  {name}')

    def format_for(w, h, fd):
        for f in formats.values():
            if (f.get('width'), f.get('height'), f.get('frameDuration')) == (str(w), str(h), fd):
                return f.get('id')
        fid = new_id()
        f = ET.Element('format', id=fid, name=format_name(w, h, fd), frameDuration=fd,
                       width=str(w), height=str(h))
        res.insert(0, f)
        formats[fid] = f
        return fid

    # 6. Local recordings in place of Riverside's video
    replaced = {}
    for spec in args.local_video:
        key, rest = spec.split('=', 1)
        path, shift = rest.rsplit('@', 1)
        match = [a for a in assets.values() if key in (a.get('name') or '') and a.get('hasVideo') == '1'
                 and a.get('duration') not in (None, '0s')]
        if len(match) != 1:
            sys.exit(f'--local-video: "{key}" matches {len(match)} video assets')
        replaced[match[0].get('id')] = use_local_video(root, res, match[0], path, Fraction(shift),
                                                       format_for, new_id)

    assets.update({a.get('id'): a for a in replaced.values()})
    videos = [a for a in assets.values()
              if a.get('id') not in replaced and a.get('hasVideo') == '1' and a.get('duration') not in (None, '0s')
              and os.path.exists(src_of(a))]
    real = {a.get('id'): probe(src_of(a)) for a in videos}

    # 2. Real resolutions + project format
    if not args.keep_formats:
        for a in videos:
            info = real[a.get('id')]
            if not info:
                continue
            w, h, fd = info
            cur = formats.get(a.get('format'))
            if cur is not None and (cur.get('width'), cur.get('height')) == (str(w), str(h)):
                continue
            a.set('format', format_for(w, h, fd))
            print(f'format: {a.get("name")} declared {cur.get("width") if cur is not None else "?"}'
                  f'x{cur.get("height") if cur is not None else "?"} -> actual {w}x{h}')
        biggest = max((i for i in real.values() if i), key=lambda i: i[0] * i[1], default=None)
        pf = formats.get(project_seq.get('format'))
        if biggest and pf is not None and int(pf.get('width', 0)) < biggest[0]:
            project_seq.set('format', format_for(biggest[0], biggest[1], pf.get('frameDuration')))
            print(f'project: {pf.get("width")}x{pf.get("height")} -> {biggest[0]}x{biggest[1]}')

    # 4. Green-screen compounds
    if not args.no_green:
        if args.green:
            sources = [a.get('id') for a in videos if any(g in a.get('name') for g in args.green)]
        else:
            sources = [a.get('id') for a in videos
                       if is_green_screen(src_of(a), float(t(a.get('duration'))))]
        stills = Counter(v.get('ref') for v in root.iter('video')
                         if assets.get(v.get('ref')) is not None
                         and assets[v.get('ref')].get('duration') == '0s')
        if args.background:
            bg_ref = next((i for i, a in assets.items() if args.background in a.get('name')), None)
        else:
            bg_ref = stills.most_common(1)[0][0] if stills else None
        print('green-screen videos: ' + (', '.join(assets[s].get('name') for s in sources) or 'none'))
        if sources and not bg_ref:
            print('  no background image found; skipping compounds (use --background)')
            sources = []
        if sources:
            print(f'background: {assets[bg_ref].get("name")}')

        # A person's name comes from the enhanced audio Riverside nests in their clips
        person = {}
        for clip in root.iter('asset-clip'):
            if clip.get('ref') in sources and clip.get('ref') not in person:
                for child in clip.iter('asset-clip'):
                    n = child.get('name', '')
                    if n.endswith('-enhanced.wav'):
                        person[clip.get('ref')] = n.split('-')[0].replace('_', ' ').title()

        media_for = {ref: new_id() for ref in sources}
        n = kept_audio = 0
        for parent in root.iter():
            for i, clip in enumerate(list(parent)):
                if clip.tag != 'asset-clip' or clip.get('ref') not in media_for:
                    continue
                # ref-clip can't carry audio-channel-source; Riverside mutes the video's
                # own audio (active="0") and uses the nested wavs, so video-only is right.
                if any(c.get('active', '1') != '0' for c in clip.findall('audio-channel-source')):
                    kept_audio += 1
                rc = ET.Element('ref-clip', ref=media_for[clip.get('ref')], srcEnable='video',
                                **{k: clip.get(k) for k in ('offset', 'name', 'start', 'duration')
                                   if clip.get(k) is not None})
                for child in clip:
                    if child.tag != 'audio-channel-source':
                        rc.append(child)
                parent.remove(clip)
                parent.insert(i, rc)
                n += 1
        if kept_audio:
            print(f'  warning: {kept_audio} clips had the video file audio enabled; it is now dropped')

        event = root.find('library/event')
        for k, ref in enumerate(sources):
            a = assets[ref]
            dur = a.get('duration')
            name = f'{person.get(ref, "Speaker")} + Background ({a.get("name")[:8]})'
            m = ET.SubElement(res, 'media', id=media_for[ref], name=name)
            seq = ET.SubElement(m, 'sequence', format=a.get('format'), duration=dur, tcStart='0s',
                                tcFormat='NDF', audioLayout='stereo', audioRate='48k')
            bg = ET.SubElement(ET.SubElement(seq, 'spine'), 'video', ref=bg_ref, offset='0s',
                               name='Background', duration=dur)
            ET.SubElement(bg, 'asset-clip', ref=ref, lane='1', offset='0s', name=a.get('name'),
                          start='0s', duration=dur, srcEnable='video')
            # Browser entry so the compound shows up in the event
            event.insert(k, ET.Element('ref-clip', ref=media_for[ref], name=name, duration=dur))
        if sources:
            print(f'compounds: {len(sources)}; timeline clips repointed: {n}')

    # 3. Sync-clip alignment (video only: the nested audio keeps Riverside's timing)
    if not args.no_align:
        fixed = off = moved = 0
        is_audio = lambda el: (el.tag in ('asset-clip', 'audio') and el.get('ref') in assets
                               and assets[el.get('ref')].get('hasVideo') != '1')
        for sc in root.iter('sync-clip'):
            inner = next((c for c in sc if c.tag in ('asset-clip', 'ref-clip')), None)
            if inner is not None and sc.get('start') != inner.get('offset'):
                d = t(inner.get('offset')) - t(sc.get('start'))
                if abs(d) * 24 >= Fraction(1, 2):
                    off += 1
                sc.set('start', inner.get('offset'))
                fixed += 1
                # Moving the sync-clip's window by d moves everything in it on the timeline by
                # -d. Put the audio back: on VFR speakers the shift is up to a frame, and with
                # the next cut's audio unmoved it left overlaps (doubled voice, EAS-217: 102,
                # up to 66 ms) and gaps (103) at their cuts.
                for el in [c for c in sc if is_audio(c)] + [c for c in inner if is_audio(c)]:
                    el.set('offset', ts(t(el.get('offset')) + d))
                    moved += 1
        print(f'sync-clips aligned: {fixed} ({off} were showing a blank frame); '
              f'{moved} nested audio clips kept at Riverside\'s timing')

    # 9. One-frame coverage holes and one-frame flashes of the other speaker
    if not args.no_fix_holes:
        close_holes(project_seq, assets, formats, fix_flash=not args.no_fix_flash)

    # 8. Volume mutes as 2-frame steps, not slow fades
    if not args.keep_volume_ramps:
        n, secs = hold_volume_steps(root)
        print(f'volume: {n} slow mute fades turned into 2-frame steps ({float(secs):.0f} s of fading)')

    # 7. Loudness (after alignment: it reads each speaker's offset from the final cuts)
    if args.loudness is not None:
        master_audio(root, project_seq, assets, xml_dir, os.path.dirname(os.path.abspath(dst)),
                     os.path.abspath(args.master_dir or xml_dir), src_of, args.loudness)

    # 5. Lower thirds
    specs = list(args.lower_third)
    if args.host:
        host = tuple(args.host.split('|'))
        guests = [tuple(g.split('|')) for g in args.guest]
        if len(guests) == 1 and len(guests[0]) == 2:
            ids = {sc.get('name') for sc in root.iter('sync-clip')} - {n for n in
                   (sc.get('name') for sc in root.iter('sync-clip')) if host[2] in (n or '')}
            if len(ids) != 1:
                sys.exit(f'--guest needs an ID; recordings: {sorted(ids)}')
            guests = [guests[0] + (ids.pop(),)]
        specs += auto_lower_thirds(project_seq, host, guests)
    if specs:
        add_lower_thirds(root, res, project_seq, formats, new_id, specs)

    ET.indent(tree, space='  ')
    tree.write(dst, encoding='UTF-8', xml_declaration=True)
    print(f'wrote {dst}')

    if not args.no_validate:
        dtd = find_dtd(root.get('version', '1.10'))
        if not dtd or not shutil.which('xmllint'):
            print('validation skipped (Final Cut Pro DTD or xmllint not found)')
        else:
            with tempfile.TemporaryDirectory() as tmp:   # xmllint chokes on spaces in the app path
                local = os.path.join(tmp, 'fcpxml.dtd')
                shutil.copy(dtd, local)
                r = subprocess.run(['xmllint', '--noout', '--dtdvalid', local, dst],
                                   capture_output=True, text=True)
            print('DTD validation: ' + ('OK' if r.returncode == 0 else 'FAILED\n' + r.stderr[-2000:]))
            if r.returncode:
                sys.exit(1)


if __name__ == '__main__':
    main()
