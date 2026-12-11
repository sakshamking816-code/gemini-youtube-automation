# FILE: src/generator.py
# VIRAL RETENTION ENGINE: Real Moving Pixabay HD Video Clips + Word-by-Word Popping Subtitles + Fast Cuts.

import os
import json
import time
import random
import asyncio
import tempfile
import requests
import edge_tts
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

# --- Configuration ---
ASSETS_PATH = Path("assets")
FONT_FILE = ASSETS_PATH / "fonts/arial.ttf"
BACKGROUND_MUSIC_PATH = ASSETS_PATH / "music/bg_music.mp3"
YOUR_NAME = "Saksham"

# Energetic American YouTuber Voice
VOICE_NAME = "en-US-AndrewNeural"

if os.name == 'posix':
    change_settings({"IMAGEMAGICK_BINARY": "/usr/bin/convert"})


def download_pixabay_video(query, video_type, temp_dir):
    """Downloads a real moving HD stock video clip from Pixabay."""
    pixabay_api_key = os.getenv("PIXABAY_API_KEY")
    if not pixabay_api_key:
        print("⚠️ PIXABAY_API_KEY missing!")
        return None

    clean_words = [w for w in query.split() if len(w) > 2][:2]
    short_query = " ".join(clean_words) if clean_words else "technology"

    search_terms = [
        short_query,
        "artificial intelligence",
        "coding programming",
        "futuristic data",
        "cyber technology",
    ]

    for term in search_terms:
        try:
            params = {
                "key": pixabay_api_key,
                "q": term,
                "video_type": "film",
                "safesearch": "true",
                "per_page": 10,
            }
            resp = requests.get("https://pixabay.com/api/videos/", params=params, timeout=15)
            resp.raise_for_status()
            hits = resp.json().get("hits", [])
            if not hits:
                continue

            random.shuffle(hits)
            for hit in hits:
                videos = hit.get("videos", {})
                # Pick medium/large MP4 (fast download, crisp HD quality)
                vid_info = videos.get("medium") or videos.get("large") or videos.get("small")
                if not vid_info or not vid_info.get("url"):
                    continue

                vid_url = vid_info["url"]
                local_path = Path(temp_dir) / f"bg_{random.randint(10000, 99999)}.mp4"
                with requests.get(vid_url, stream=True, timeout=25) as r:
                    r.raise_for_status()
                    with open(local_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=65536):
                            f.write(chunk)

                print(f"🎥 Downloaded moving HD video clip for: '{term}'")
                return str(local_path)
        except Exception as e:
            print(f"⚠️ Pixabay video fetch failed for '{term}': {e}")
            continue

    return None


async def _tts_with_word_timings(text, mp3_path):
    """Generates speech AND captures exact start/end timestamps for every spoken phrase."""
    communicate = edge_tts.Communicate(text, VOICE_NAME, rate="+8%")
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
    """Creates WAV audio + saves word-level timing JSON sidecar for dynamic captions."""
    print("🎤 Generating energetic US voiceover with word-sync captions...")
    temp_mp3 = str(output_path).replace('.mp3', '_temp.mp3')
    wav_path = output_path.with_suffix('.wav')
    timing_path = output_path.with_suffix('.json')

    for attempt in range(1, 5):
        try:
            word_events = asyncio.run(_tts_with_word_timings(text, temp_mp3))
            if not os.path.exists(temp_mp3) or os.path.getsize(temp_mp3) < 1024:
                raise RuntimeError("Empty audio generated.")

            audio = AudioSegment.from_mp3(temp_mp3)
            audio.export(str(wav_path), format="wav", codec="pcm_s16le")
            os.remove(temp_mp3)

            with open(timing_path, "w", encoding="utf-8") as f:
                json.dump(word_events, f)

            return wav_path
        except Exception as e:
            if os.path.exists(temp_mp3):
                os.remove(temp_mp3)
            if attempt == 4:
                raise
            time.sleep(2 * attempt)


def text_to_speech(text, output_path):
    """Compatibility wrapper used by main.py."""
    return text_to_speech_with_captions(text, output_path)

def _extract_json(raw_text):
    """Safely extracts JSON object even if Gemini adds markdown or extra text."""
    text = raw_text.strip()
    if "```" in text:
        text = text.replace("```json", "").replace("```", "").strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1:
        text = text[start:end + 1]
    return json.loads(text)

def generate_curriculum(previous_titles=None):
    """Generates viral, curiosity-gap tech video topics with auto-retry."""
    print("🤖 Generating viral curriculum topics...")
    client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    history = ""
    if previous_titles:
        formatted = "\n".join([f"{i+1}. {t}" for i, t in enumerate(previous_titles)])
        history = f"Already covered:\n{formatted}\nGenerate brand new topics.\n"

    prompt = f"""
    You are a viral US tech YouTuber (like Fireship). Create 20 high-curiosity video topics for 'AI for Developers by {YOUR_NAME}'.
    {history}
    Make titles punchy, intriguing, and modern (e.g., 'How AI Agents Actually Think', 'Why Vector Databases Changed Everything', 'Build Local AI Without Cloud APIs').
    Respond ONLY with valid JSON: {{"lessons": [{{"chapter": 1, "part": 1, "title": "...", "status": "pending", "youtube_id": null}}]}}
    """
    for attempt in range(1, 5):
        try:
            response = client.models.generate_content(model='gemini-3.1-flash-lite', contents=prompt)
            return _extract_json(response.text)
        except Exception as e:
            print(f"⚠️ Curriculum attempt {attempt}/4 failed: {e}")
            if attempt == 4:
                raise
            time.sleep(5 * attempt)


def generate_lesson_content(lesson_title):
    """Generates fast-paced, punchy YouTube script with strong hooks and auto-retry."""
    print(f"🤖 Writing high-retention script for: '{lesson_title}'...")
    client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    prompt = f"""
    You are Fireship creating a fast-paced, high-energy tech video on '{lesson_title}' for 'AI for Developers by {YOUR_NAME}'.

    Rules:
    - NO boring intros like "Welcome back to another video". Start Slide 1 with a shocking fact or bold hook!
    - Short, punchy spoken sentences (20-32 words per slide) so the pacing feels super fast.
    - Each slide title should be a 2-4 word visual keyword/headline (e.g., "The Hidden Bottleneck", "How Tokens Work", "Real World Demo").

    Return ONLY valid JSON with:
    1. "long_form_slides": 8 slide objects with "title" and "content".
    2. "short_form_highlight": Punchy 25-word viral hook for a YouTube Short.
    3. "hashtags": 6 trending space-separated hashtags.
    """
    for attempt in range(1, 5):
        try:
            response = client.models.generate_content(model='gemini-3.1-flash-lite', contents=prompt)
            data = _extract_json(response.text)
            print("✅ Lesson script generated successfully!")
            return data
        except Exception as e:
            print(f"⚠️ Script attempt {attempt}/4 failed: {e}")
            if attempt == 4:
                raise
            time.sleep(5 * attempt)


def generate_visuals(output_dir, video_type, slide_content=None, thumbnail_title=None, slide_number=0, total_slides=0):
    """Generates bold, clickable thumbnails and stores slide metadata for video rendering."""
    output_dir.mkdir(exist_ok=True, parents=True)
    is_thumbnail = thumbnail_title is not None
    width, height = (1920, 1080) if video_type == 'long' else (1080, 1920)

    if is_thumbnail:
        # High-contrast clickable thumbnail
        img = Image.new("RGB", (width, height), (10, 14, 26))
        draw = ImageDraw.Draw(img)
        # Glowing cyan/purple accent border
        draw.rectangle([24, 24, width - 24, height - 24], outline=(56, 189, 248), width=12)
        try:
            font = ImageFont.truetype(str(FONT_FILE), 95 if video_type == 'long' else 105)
            badge_font = ImageFont.truetype(str(FONT_FILE), 42)
        except IOError:
            font = badge_font = ImageFont.load_default()

        draw.text((80, 75), f"AI FOR DEVELOPERS • {YOUR_NAME.upper()}", font=badge_font, fill=(56, 189, 248))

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

    # Save slide metadata JSON so create_video builds a real moving video scene for this slide
    meta_path = output_dir / f"slide_{slide_number:02d}.json"
    meta = {
        "title": slide_content.get("title", ""),
        "content": slide_content.get("content", ""),
        "slide_number": slide_number,
        "total_slides": total_slides,
    }
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f)
    return str(meta_path)


def _render_caption_banner(text, width, height, highlight=True):
    """Renders crisp, viral-style bold popping caption PNG with black outline & drop shadow."""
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
        # Dark pill behind caption for 100% readability over any bright video
        pad_x, pad_y = 28, 12
        draw.rounded_rectangle(
            [x - pad_x, y - pad_y, x + (bbox[2] - bbox[0]) + pad_x, y + (bbox[3] - bbox[1]) + pad_y],
            radius=18,
            fill=(10, 14, 24, 210)
        )
        text_color = (250, 204, 21) if highlight else (255, 255, 255)  # Vibrant Yellow pop
        draw.text((x, y), line, font=font, fill=text_color, stroke_width=4, stroke_fill=(0, 0, 0))
        y += line_h

    return img


def _render_top_hud(title, slide_num, total_slides, width, height):
    """Renders a sleek top topic badge + progress bar overlay."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        title_font = ImageFont.truetype(str(FONT_FILE), 44 if width > height else 52)
        tag_font = ImageFont.truetype(str(FONT_FILE), 28 if width > height else 34)
    except IOError:
        title_font = tag_font = ImageFont.load_default()

    # Top progress bar
    if total_slides > 0:
        progress_w = int(width * (slide_num / total_slides))
        draw.rectangle([0, 0, width, 10], fill=(30, 41, 59, 200))
        draw.rectangle([0, 0, progress_w, 10], fill=(56, 189, 248, 255))

    # Top-left topic pill
    label = f"  {title.upper()}  "
    bbox = draw.textbbox((0, 0), label, font=title_font)
    pill_w = (bbox[2] - bbox[0]) + 40
    pill_h = (bbox[3] - bbox[1]) + 28
    draw.rounded_rectangle([50, 45, 50 + pill_w, 45 + pill_h], radius=16, fill=(10, 15, 28, 205), outline=(56, 189, 248, 255), width=3)
    draw.text((70, 57), label, font=title_font, fill=(255, 255, 255))

    # Watermark tag bottom-right
    wm = f"AI for Developers • {YOUR_NAME}"
    wbbox = draw.textbbox((0, 0), wm, font=tag_font)
    draw.text((width - (wbbox[2] - wbbox[0]) - 50, height - 65), wm, font=tag_font, fill=(226, 232, 240, 210))
    return img


def create_video(slide_paths, audio_paths, output_path, video_type):
    """Builds a high-retention video with real moving Pixabay HD clips & popping word captions."""
    print(f"🎬 Rendering dynamic {video_type} video with moving clips & animated captions...")
    w, h = (1920, 1080) if video_type == 'long' else (1080, 1920)
    temp_dir = tempfile.mkdtemp(prefix="yt_clips_")
    scene_clips = []
    open_resources = []

    try:
        for idx, (slide_meta_path, audio_path) in enumerate(zip(slide_paths, audio_paths)):
            audio_clip = AudioFileClip(str(audio_path))
            open_resources.append(audio_clip)
            duration = audio_clip.duration + 0.25

            # Load slide metadata
            if str(slide_meta_path).endswith(".json") and os.path.exists(slide_meta_path):
                with open(slide_meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            else:
                meta = {"title": "AI for Developers", "content": "", "slide_number": idx + 1, "total_slides": len(slide_paths)}

            title = meta.get("title", "AI Technology")
            content_text = meta.get("content", "")

            # 1. Build fast-cut moving video background (changes clip every ~4.5 seconds!)
            bg_segments = []
            remaining = duration
            while remaining > 0.1:
                seg_dur = min(4.5, remaining)
                vid_file = download_pixabay_video(title, video_type, temp_dir)
                if vid_file and os.path.exists(vid_file):
                    vclip = VideoFileClip(vid_file).without_audio()
                    open_resources.append(vclip)
                    if vclip.duration < seg_dur:
                        vclip = vclip.fx(vfx.loop, duration=seg_dur)
                    else:
                        max_start = max(0, vclip.duration - seg_dur)
                        start_t = random.uniform(0, max_start)
                        vclip = vclip.subclip(start_t, start_t + seg_dur)

                    # Center-crop & resize to exact target resolution
                    v_ratio = vclip.w / vclip.h
                    t_ratio = w / h
                    if v_ratio > t_ratio:
                        vclip = vclip.resize(height=h)
                    else:
                        vclip = vclip.resize(width=w)
                    vclip = vclip.crop(x_center=vclip.w / 2, y_center=vclip.h / 2, width=w, height=h)
                    bg_segments.append(vclip)
                else:
                    # Fallback dark tech frame if network fails
                    fallback = ImageClip(Image.new("RGB", (w, h), (12, 18, 32))).set_duration(seg_dur)
                    bg_segments.append(fallback)
                remaining -= seg_dur

            bg_track = concatenate_videoclips(bg_segments, method="compose").set_duration(duration)

            # Subtle dark cinema tint (35% opacity so moving HD video stays super bright & visible)
            tint = ImageClip(Image.new("RGBA", (w, h), (5, 8, 18, 90))).set_duration(duration)

            # Top HUD overlay
            hud_img = _render_top_hud(title, meta.get("slide_number", idx + 1), meta.get("total_slides", len(slide_paths)), w, h)
            hud_clip = ImageClip(hud_img).set_duration(duration)

            layers = [bg_track, tint, hud_clip]

            # 2. Add word-synced popping captions (3 words at a time!)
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
                        cap_img = _render_caption_banner(phrase, w, h, highlight=(i // chunk_size) % 2 == 0)
                        cap_clip = ImageClip(cap_img).set_start(c_start).set_duration(c_dur)
                        layers.append(cap_clip)
            elif content_text:
                cap_img = _render_caption_banner(content_text[:80], w, h, highlight=True)
                layers.append(ImageClip(cap_img).set_duration(duration))

            scene = CompositeVideoClip(layers, size=(w, h)).set_duration(duration).set_audio(audio_clip)
            scene_clips.append(scene)

        final_video = concatenate_videoclips(scene_clips, method="compose")

        if BACKGROUND_MUSIC_PATH.exists():
            print("🎵 Mixing background beat...")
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
        print(f"✅ High-retention {video_type} video rendered successfully!")

    finally:
        for res in open_resources:
            try:
                res.close()
            except Exception:
                pass
