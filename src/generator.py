# FILE: src/generator.py
# CHANNEL 1: USA AI TIPS & TECH HACKS ENGINE (Fixed AI Prompts + Tech Clips + Clean Audio Sync)

import os
import re
import json
import time
import random
import asyncio
import tempfile
import requests
import edge_tts
import numpy as np
import soundfile as sf
from google import genai
from moviepy.editor import (
    AudioFileClip,
    VideoFileClip,
    ImageClip,
    CompositeVideoClip,
    CompositeAudioClip,
    concatenate_videoclips,
    vfx,
)
from moviepy.config import change_settings
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
from pydub import AudioSegment
import imageio_ffmpeg

AudioSegment.converter = imageio_ffmpeg.get_ffmpeg_exe()

ASSETS_PATH = Path("assets")
FONT_FILE = ASSETS_PATH / "fonts/arial.ttf"
BACKGROUND_MUSIC_PATH = ASSETS_PATH / "music/bg_music.mp3"
CHANNEL_NAME = "AI & Tech Hacks USA"  # <-- Yahan apne AI channel ka naam likh lena
YOUR_NAME = "AI & Tech Hacks USA"

KOKORO_VOICE = "am_adam"
FALLBACK_VOICE_NAME = "en-US-AndrewMultilingualNeural"

_KOKORO_INSTANCE = None

if os.name == 'posix':
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})


def _get_kokoro():
    global _KOKORO_INSTANCE
    if _KOKORO_INSTANCE is not None:
        return _KOKORO_INSTANCE

    from kokoro_onnx import Kokoro

    model_dir = Path(tempfile.gettempdir()) / "kokoro_models"
    model_dir.mkdir(parents=True, exist_ok=True)
    model_path = model_dir / "kokoro-v1.0.onnx"
    voices_path = model_dir / "voices-v1.0.bin"

    base_url = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
    for fpath, fname in [(model_path, "kokoro-v1.0.onnx"), (voices_path, "voices-v1.0.bin")]:
        if not fpath.exists() or fpath.stat().st_size < 1024:
            print(f"Downloading {fname} (one-time setup)...")
            with requests.get(f"{base_url}/{fname}", stream=True, timeout=120) as r:
                r.raise_for_status()
                with open(fpath, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1048576):
                        f.write(chunk)

    _KOKORO_INSTANCE = Kokoro(str(model_path), str(voices_path))
    return _KOKORO_INSTANCE


def download_pixabay_video(visual_query, video_type, temp_dir, used_urls=None):
    """Downloads real, topic-matched HD AI/coding/tech clips from Pixabay without repeats."""
    pixabay_api_key = os.getenv("PIXABAY_API_KEY")
    if not pixabay_api_key:
        print("PIXABAY_API_KEY missing!")
        return None

    if used_urls is None:
        used_urls = set()

    cleaned = re.sub(r'[^a-zA-Z\s]', '', visual_query or "").strip()
    clean_words = [w for w in cleaned.split() if len(w) > 2][:2]
    short_query = " ".join(clean_words) if clean_words else ""

    banned_tags = {
        "child", "children", "kid", "kids", "baby", "toddler",
        "family", "daughter", "son", "wedding", "party", "nature", "flower"
    }

    search_terms = [short_query] if short_query else []
    search_terms.extend([
        "artificial intelligence",
        "coding programming",
        "laptop typing",
        "futuristic technology",
        "data network",
        "computer screen",
    ])

    for term in search_terms:
        try:
            params = {
                "key": pixabay_api_key,
                "q": term,
                "video_type": "film",
                "category": "computer",
                "safesearch": "true",
                "per_page": 15,
            }
            resp = requests.get("https://pixabay.com/api/videos/", params=params, timeout=15)
            resp.raise_for_status()
            hits = resp.json().get("hits", [])
            if not hits:
                params.pop("category", None)
                resp = requests.get("https://pixabay.com/api/videos/", params=params, timeout=15)
                hits = resp.json().get("hits", [])

            if not hits:
                continue

            random.shuffle(hits)
            for hit in hits:
                raw_tags = hit.get("tags", "")
                tag_set = {t.strip().lower() for t in raw_tags.split(",")}
                if tag_set.intersection(banned_tags):
                    continue

                videos = hit.get("videos", {})
                vid_info = videos.get("medium") or videos.get("large") or videos.get("small")
                if not vid_info or not vid_info.get("url"):
                    continue

                vid_url = vid_info["url"]
                if vid_url in used_urls:
                    continue

                used_urls.add(vid_url)
                local_path = Path(temp_dir) / f"ai_{random.randint(10000, 99999)}.mp4"
                with requests.get(vid_url, stream=True, timeout=25) as r:
                    r.raise_for_status()
                    with open(local_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=65536):
                            f.write(chunk)

                print(f"Downloaded AI/Tech clip for '{term}' (tags: {raw_tags})")
                return str(local_path)
        except Exception as e:
            print(f"Pixabay fetch failed for '{term}': {e}")
            continue

    return None


def _estimate_word_timings(text, total_duration):
    words = text.split()
    if not words:
        return []

    weights = [max(len(w), 2) + (3 if w[-1] in ".!?—" else 0) for w in words]
    total_weight = sum(weights)
    usable_dur = max(total_duration - 0.15, 0.5)

    events = []
    curr_time = 0.05
    for w, wt in zip(words, weights):
        w_dur = (wt / total_weight) * usable_dur
        events.append({
            "word": w,
            "start": round(curr_time, 3),
            "end": round(curr_time + max(w_dur, 0.14), 3),
        })
        curr_time += w_dur
    return events


async def _tts_with_word_timings_fallback(text, mp3_path):
    communicate = edge_tts.Communicate(text, FALLBACK_VOICE_NAME, rate="+2%", pitch="+0Hz")
    word_events = []

    with open(mp3_path, "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_sec = chunk["offset"] / 10_000_000.0
                dur_sec = chunk["duration"] / 10_000_000.0
                word_events.append({
                    "word": chunk["text"],
                    "start": start_sec,
                    "end": start_sec + max(dur_sec, 0.15)
                })
    return word_events


def text_to_speech_with_captions(text, output_path):
    if isinstance(text, list):
        text = " ".join(str(item) for item in text)
    print(f"Generating Kokoro-TTS voiceover ({KOKORO_VOICE}, no API key)...")
    wav_path = output_path.with_suffix('.wav')
    timing_path = output_path.with_suffix('.json')

    try:
        kokoro = _get_kokoro()
        samples, sample_rate = kokoro.create(text, voice=KOKORO_VOICE, speed=1.04, lang="en-us")
        sf.write(str(wav_path), samples, sample_rate, subtype="PCM_16")

        dur_sec = len(samples) / float(sample_rate)
        word_events = _estimate_word_timings(text, dur_sec)
        with open(timing_path, "w", encoding="utf-8") as f:
            json.dump(word_events, f)

        print("Kokoro-TTS audio generated!")
        return wav_path
    except Exception as e:
        print(f"Kokoro-TTS failed ({e}), switching to Edge-TTS fallback...")

    temp_mp3 = str(output_path).replace('.mp3', '_temp.mp3')
    for attempt in range(1, 5):
        try:
            word_events = asyncio.run(_tts_with_word_timings_fallback(text, temp_mp3))
            if not os.path.exists(temp_mp3) or os.path.getsize(temp_mp3) < 1024:
                raise RuntimeError("Empty fallback audio.")

            audio = AudioSegment.from_mp3(temp_mp3)
            audio.export(str(wav_path), format="wav", codec="pcm_s16le")
            os.remove(temp_mp3)

            with open(timing_path, "w", encoding="utf-8") as f:
                json.dump(word_events, f)

            return wav_path
        except Exception:
            if os.path.exists(temp_mp3):
                os.remove(temp_mp3)
            if attempt == 4:
                raise
            time.sleep(2 * attempt)


def text_to_speech(text, output_path):
    return text_to_speech_with_captions(text, output_path)


def generate_curriculum(previous_titles=None):
    print("Generating new AI & Tech tips topics...")
    client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    history = ""
    if previous_titles:
        formatted = "\n".join([f"{i+1}. {t}" for i, t in enumerate(previous_titles)])
        history = f"Already covered:\n{formatted}\nGenerate fresh AI topics.\n"

    prompt = f"""
    You are a viral US AI & Tech creator (like Matt Wolfe or Fireship). Create 20 high-curiosity video topics for '{CHANNEL_NAME}'.
    {history}
    Focus on free AI tools, ChatGPT & Claude prompt hacks, Python/coding automation tricks, AI productivity secrets, and hidden browser/developer tools.
    Respond ONLY with valid JSON: {{"lessons": [{{"chapter": 1, "part": 1, "title": "...", "status": "pending", "youtube_id": null}}]}}
    """
    response = client.models.generate_content(model='gemini-3.1-flash-lite', contents=prompt)
    clean = response.text.strip().replace("```json", "").replace("```", "")
    return json.loads(clean)


def generate_lesson_content(lesson_title):
    print(f"Writing AI & Tech script for: '{lesson_title}'...")
    client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    prompt = f"""
    Write a fast-paced, spoken-word YouTube script on '{lesson_title}' as if an American AI engineer is sharing secret tech hacks with a friend.

    CRITICAL VOICE RULES (to sound human, NOT robotic):
- ALWAYS use casual contractions: "don't", "you're", "here's", "that's", "it's", "won't".
- Start sentences with high-retention hooks like "Stop doing this—", "Here's an AI secret:", "Most developers miss this:", "Watch what happens when...".
- Use dashes (—) and commas for natural pacing.
- Keep each slide punchy (22-30 words) with actionable AI tools, prompt frameworks, or developer shortcuts.
- Each slide "title" must be a 2-3 word display badge (e.g., "Secret AI Tool", "Prompt Hack #1", "10x Faster Code").
- Each slide MUST also have a "visual_query": a simple 2-word Pixabay stock video search term matching the tech scene (ONLY plain English words, NO numbers/symbols—e.g., "coding screen", "artificial intelligence", "laptop typing", "server room", "robot hand", "data network").

    Return ONLY valid JSON with:
1. "long_form_slides": 8 slide objects with "title", "content", and "visual_query".
2. "short_form_highlight": Complete, punchy 85-110 word spoken script (30-40 seconds) explaining the AI tool/trick with a hook, real example, and quick takeaway.
3. "hashtags": 6 trending AI & tech hashtags ("#AI #AITools #TechTips #ChatGPT #Coding #Shorts").
    """
    response = client.models.generate_content(model='gemini-3.1-flash-lite', contents=prompt)
    clean = response.text.strip().replace("```json", "").replace("```", "")
    return json.loads(clean)


def generate_visuals(output_dir, video_type, slide_content=None, thumbnail_title=None, slide_number=0, total_slides=0):
    output_dir.mkdir(exist_ok=True, parents=True)
    is_thumbnail = thumbnail_title is not None
    width, height = (1920, 1080) if video_type == 'long' else (1080, 1920)

    if is_thumbnail:
        img = Image.new("RGB", (width, height), (10, 16, 34))
        draw = ImageDraw.Draw(img)
        draw.rectangle([24, 24, width - 24, height - 24], outline=(56, 189, 248), width=12)
        try:
            font = ImageFont.truetype(str(FONT_FILE), 92 if video_type == 'long' else 102)
            badge_font = ImageFont.truetype(str(FONT_FILE), 42)
        except IOError:
            font = badge_font = ImageFont.load_default()

        draw.text((80, 75), f"AI & TECH  •  {CHANNEL_NAME.upper()}", font=badge_font, fill=(56, 189, 248))

        words = thumbnail_title.upper().split()
        lines, curr = [], ""
        for w in words:
            test = f"{curr} {w}".strip()
            if draw.textbbox((0, 0), test, font=font)[2] < width * 0.85:
                curr = test
            else:
                lines.append(curr)
                curr = w
        lines.append(curr)

        y = (height - len(lines) * 120) / 2 + 20
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=font)
            x = (width - (bbox[2] - bbox[0])) / 2
            draw.text((x, y), line, font=font, fill=(255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0))
            y += 120

        thumb_path = output_dir / "thumbnail.png"
        img.save(thumb_path)
        return str(thumb_path)

    meta_path = output_dir / f"slide_{slide_number:02d}.json"
    meta = {
        "title": slide_content.get("title", ""),
        "content": slide_content.get("content", ""),
        "visual_query": slide_content.get("visual_query", "artificial intelligence"),
        "slide_number": slide_number,
        "total_slides": total_slides,
    }
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f)
    return str(meta_path)


def _render_caption_banner(text, width, height, highlight=True):
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(str(FONT_FILE), 76 if width > height else 86)
    except IOError:
        font = ImageFont.load_default()

    words = text.upper().split()
    lines, curr = [], ""
    for w in words:
        test = f"{curr} {w}".strip()
        if draw.textbbox((0, 0), test, font=font)[2] < width * 0.84:
            curr = test
        else:
            lines.append(curr)
            curr = w
    lines.append(curr)

    line_h = font.getbbox("A")[3] + 22
    total_h = len(lines) * line_h
    y = int(height * 0.68) - (total_h // 2)

    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        x = (width - (bbox[2] - bbox[0])) // 2
        pad_x, pad_y = 28, 12
        draw.rounded_rectangle(
            [x - pad_x, y - pad_y, x + (bbox[2] - bbox[0]) + pad_x, y + (bbox[3] - bbox[1]) + pad_y],
            radius=18,
            fill=(8, 14, 28, 220)
        )
        text_color = (56, 189, 248) if highlight else (255, 255, 255)
        draw.text((x, y), line, font=font, fill=text_color, stroke_width=4, stroke_fill=(0, 0, 0))
        y += line_h

    return np.array(img)


def _render_top_hud(title, slide_num, total_slides, width, height):
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        title_font = ImageFont.truetype(str(FONT_FILE), 44 if width > height else 52)
        tag_font = ImageFont.truetype(str(FONT_FILE), 28 if width > height else 34)
    except IOError:
        title_font = tag_font = ImageFont.load_default()

    if total_slides > 0:
        progress_w = int(width * (slide_num / total_slides))
        draw.rectangle([0, 0, width, 10], fill=(20, 30, 52, 200))
        draw.rectangle([0, 0, progress_w, 10], fill=(56, 189, 248, 255))

    label = f"  {title.upper()}  "
    bbox = draw.textbbox((0, 0), label, font=title_font)
    pill_w = (bbox[2] - bbox[0]) + 40
    pill_h = (bbox[3] - bbox[1]) + 28
    draw.rounded_rectangle([50, 45, 50 + pill_w, 45 + pill_h], radius=16, fill=(10, 18, 36, 210), outline=(56, 189, 248, 255), width=3)
    draw.text((70, 57), label, font=title_font, fill=(255, 255, 255))

    wbbox = draw.textbbox((0, 0), CHANNEL_NAME, font=tag_font)
    draw.text((width - (wbbox[2] - wbbox[0]) - 50, height - 65), CHANNEL_NAME, font=tag_font, fill=(226, 232, 240, 210))
    return np.array(img)


def create_video(slide_paths, audio_paths, output_path, video_type):
    print(f"Rendering {video_type} AI & Tech video with topic-matched clips & clean audio...")
    w, h = (1920, 1080) if video_type == 'long' else (1080, 1920)
    temp_dir = tempfile.mkdtemp(prefix="ai_clips_")
    scene_clips = []
    open_resources = []
    used_urls = set()

    try:
        for idx, (slide_meta_path, audio_path) in enumerate(zip(slide_paths, audio_paths)):
            audio_clip = AudioFileClip(str(audio_path))
            open_resources.append(audio_clip)
            duration = audio_clip.duration + 0.30

            if str(slide_meta_path).endswith(".json") and os.path.exists(slide_meta_path):
                with open(slide_meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            else:
                meta = {"title": CHANNEL_NAME, "content": "", "visual_query": "artificial intelligence", "slide_number": idx + 1, "total_slides": len(slide_paths)}

            title = meta.get("title", "AI Hacks")
            content_text = meta.get("content", "")
            visual_query = meta.get("visual_query", title)

            bg_segments = []
            remaining = duration
            while remaining > 0.1:
                seg_dur = min(4.5, remaining)
                vid_file = download_pixabay_video(visual_query, video_type, temp_dir, used_urls=used_urls)
                if vid_file and os.path.exists(vid_file):
                    vclip = VideoFileClip(vid_file).without_audio()
                    open_resources.append(vclip)
                    if vclip.duration < seg_dur:
                        vclip = vclip.fx(vfx.loop, duration=seg_dur)
                    else:
                        max_start = max(0, vclip.duration - seg_dur)
                        start_t = random.uniform(0, max_start)
                        vclip = vclip.subclip(start_t, start_t + seg_dur)

                    v_ratio = vclip.w / vclip.h
                    t_ratio = w / h
                    if v_ratio > t_ratio:
                        vclip = vclip.resize(height=h)
                    else:
                        vclip = vclip.resize(width=w)
                    vclip = vclip.crop(x_center=vclip.w / 2, y_center=vclip.h / 2, width=w, height=h)
                    bg_segments.append(vclip)
                else:
                    fallback_arr = np.array(Image.new("RGB", (w, h), (10, 16, 34)))
                    bg_segments.append(ImageClip(fallback_arr).set_duration(seg_dur))
                remaining -= seg_dur

            bg_track = concatenate_videoclips(bg_segments, method="compose").set_duration(duration)
            tint_arr = np.array(Image.new("RGBA", (w, h), (6, 12, 24, 85)))
            tint = ImageClip(tint_arr).set_duration(duration)
            hud_arr = _render_top_hud(title, meta.get("slide_number", idx + 1), meta.get("total_slides", len(slide_paths)), w, h)
            hud_clip = ImageClip(hud_arr).set_duration(duration)

            layers = [bg_track, tint, hud_clip]

            timing_file = Path(audio_path).with_suffix(".json")
            word_events = []
            if timing_file.exists():
                with open(timing_file, "r", encoding="utf-8") as f:
                    word_events = json.load(f)

            if word_events:
                chunk_size = 3
                for i in range(0, len(word_events), chunk_size):
                    group = word_events[i:i + chunk_size]
                    phrase = " ".join(item["word"] for item in group)
                    c_start = group[0]["start"]
                    c_end = group[-1]["end"] + 0.12
                    if i + chunk_size < len(word_events):
                        c_end = min(c_end, word_events[i + chunk_size]["start"])
                    c_dur = max(0.2, min(c_end - c_start, duration - c_start))
                    if c_start < duration:
                        cap_arr = _render_caption_banner(phrase, w, h, highlight=(i // chunk_size) % 2 == 0)
                        cap_clip = ImageClip(cap_arr).set_start(c_start).set_duration(c_dur)
                        layers.append(cap_clip)
            elif content_text:
                cap_arr = _render_caption_banner(content_text[:80], w, h, highlight=True)
                layers.append(ImageClip(cap_arr).set_duration(duration))

            scene = CompositeVideoClip(layers, size=(w, h)).set_duration(duration).set_audio(audio_clip)
            scene_clips.append(scene)

        final_video = concatenate_videoclips(scene_clips, method="compose")

        if BACKGROUND_MUSIC_PATH.exists():
            bg_music = AudioFileClip(str(BACKGROUND_MUSIC_PATH)).volumex(0.08)
            open_resources.append(bg_music)
            if bg_music.duration < final_video.duration:
                bg_music = bg_music.fx(vfx.loop, duration=final_video.duration)
            else:
                bg_music = bg_music.subclip(0, final_video.duration)

            final_video = final_video.set_audio(
                CompositeAudioClip([final_video.audio.volumex(1.2), bg_music])
            )

        final_video.write_videofile(
            str(output_path),
            fps=24,
            codec="libx264",
            audio_codec="aac",
            audio_bitrate="192k",
            preset="fast",
            threads=4,
        )
        print(f"AI & Tech {video_type} video rendered successfully!")

    finally:
        for res in open_resources:
            try:
                res.close()
            except Exception:
                pass
