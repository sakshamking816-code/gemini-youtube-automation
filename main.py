import os
import re
import sys
import json
import datetime
import time
import traceback
from pathlib import Path
from src.generator import (
    generate_curriculum,
    generate_lesson_content,
    text_to_speech,
    generate_visuals,
    create_video,
    YOUR_NAME
)
from src.uploader import upload_to_youtube

CONTENT_PLAN_FILE = Path("content_plan.json")
OUTPUT_DIR = Path("output")
LESSONS_PER_RUN = 1


def get_content_plan():
    if not CONTENT_PLAN_FILE.exists():
        print("📄 content_plan.json not found. Generating new plan...")
        new_plan = generate_curriculum()
        with open(CONTENT_PLAN_FILE, 'w') as f:
            json.dump(new_plan, f, indent=2)
        print(f"✅ New curriculum saved to {CONTENT_PLAN_FILE}")
        return new_plan
    else:
        try:
            with open(CONTENT_PLAN_FILE, 'r') as f:
                plan = json.load(f)
            if not plan.get("lessons") or not isinstance(plan["lessons"], list):
                raise ValueError("⚠️ Invalid or empty lesson plan detected.")
            return plan
        except Exception as e:
            print(f"❌ ERROR loading existing plan: {e}. Regenerating...")
            new_plan = generate_curriculum()
            with open(CONTENT_PLAN_FILE, 'w') as f:
                json.dump(new_plan, f, indent=2)
            return new_plan


def update_content_plan(plan):
    with open(CONTENT_PLAN_FILE, 'w') as f:
        json.dump(plan, f, indent=2)


def build_three_parts(lesson, lesson_content):
    """
    Lesson content ko 3 connected Shorts parts mein divide karta hai.
    Agar generator.py se 'short_parts' (list of 3) aata hai toh use lega,
    warna slides/highlight se 3 parts automatically bana dega.
    """
    if isinstance(lesson_content.get("short_parts"), list) and len(lesson_content["short_parts"]) >= 3:
        raw_parts = lesson_content["short_parts"][:3]
    else:
        slides = lesson_content.get("long_form_slides", [])
        highlight = (lesson_content.get("short_form_highlight") or lesson["title"]).strip()
        if len(slides) >= 3:
            raw_parts = [
                f"{slides[0].get('title', '')}: {slides[0].get('content', '')}".strip(": "),
                f"{slides[1].get('title', '')}: {slides[1].get('content', '')}".strip(": "),
                f"{slides[2].get('title', '')}: {slides[2].get('content', '')}".strip(": "),
            ]
        else:
            raw_parts = [
                f"Part 1 of {lesson['title']}: {highlight}",
                f"Part 2 of {lesson['title']}: Here is how developers actually apply this in real projects.",
                f"Part 3 of {lesson['title']}: The biggest mistake to avoid and final pro tip."
            ]

    ctas = [
        "Subscribe and comment 'Part 2' below for the next part!",
        "Subscribe and comment 'Part 3' below for the final part!",
        "That's a wrap! Subscribe for more daily AI tips!"
    ]

    slide_footers = [
        "👉 Subscribe & Comment 'Part 2'!",
        "👉 Subscribe & Comment 'Part 3'!",
        "🔔 Subscribe for Daily AI Tips!"
    ]

    parts_data = []
    for idx in range(3):
        part_num = idx + 1
        body_text = raw_parts[idx].strip()
        parts_data.append({
            "part_num": part_num,
            "voice_script": f"{body_text}\n\n{ctas[idx]}",
            "slide_title": f"{lesson['title']} (Part {part_num}/3)",
            "slide_content": f"{body_text}\n\n{slide_footers[idx]}\n#AI for developers by {YOUR_NAME}",
            "cta_text": ctas[idx]
        })
    return parts_data


def produce_three_shorts(lesson):
    print(f"\n▶️ Starting 3-Part Shorts production for Lesson: '{lesson['title']}'")
    chapter_safe = re.sub(r'[^\w]', '_', str(lesson['chapter'])).strip('_')
    part_safe = re.sub(r'[^\w]', '_', str(lesson['part'])).strip('_')
    unique_id = f"{datetime.datetime.now().strftime('%Y%m%d')}_{chapter_safe}_{part_safe}"

    lesson_content = generate_lesson_content(lesson['title'])
    parts = build_three_parts(lesson, lesson_content)

    hashtags = lesson_content.get("hashtags", "#AI #Developer #LearnAI #Shorts")
    if "#shorts" not in hashtags.lower():
        hashtags = f"{hashtags} #Shorts"

    uploaded_ids = []

    for p in parts:
        part_num = p["part_num"]
        print(f"\n--- Producing Short Part {part_num}/3 ---")

        audio_mp3_path = OUTPUT_DIR / f"short_p{part_num}_{unique_id}.mp3"
        audio_path = text_to_speech(p["voice_script"], audio_mp3_path)

        slide_dir = OUTPUT_DIR / f"slides_short_p{part_num}_{unique_id}"
        slide_content = {
            "title": p["slide_title"],
            "content": p["slide_content"]
        }
        slide_path = generate_visuals(
            output_dir=slide_dir,
            video_type='short',
            slide_content=slide_content,
            slide_number=part_num,
            total_slides=3
        )

        video_path = OUTPUT_DIR / f"short_p{part_num}_{unique_id}.mp4"
        print(f"🎥 Creating Short Part {part_num} at: {video_path}")
        create_video([slide_path], [audio_path], video_path, 'short')

        thumb_path = generate_visuals(
            output_dir=OUTPUT_DIR,
            video_type='short',
            thumbnail_title=f"Part {part_num}/3: {lesson['title']}"
        )

        short_title = f"{lesson['title'][:75].rstrip()} - Part {part_num}/3 #Shorts"
        short_desc = (
            f"{p['voice_script']}\n\n"
            f"Series: AI for Developers by {YOUR_NAME} (Part {part_num} of 3)\n\n"
            f"{hashtags}"
        )

        print(f"📤 Uploading Short Part {part_num}/3 to YouTube...")
        video_id = upload_to_youtube(
            video_path,
            short_title.strip(),
            short_desc,
            f"AI,Shorts,TechTip,Part{part_num},Developer",
            thumb_path
        )

        if video_id:
            uploaded_ids.append(video_id)
            print(f"✅ Uploaded Part {part_num}/3 (ID: {video_id})")
        else:
            print(f"❌ Failed uploading Part {part_num}/3")

        # Har upload ke beech 30 sec gap taaki YouTube API rate-limit ya spam flag na kare
        if part_num < 3 and video_id:
            print("⏳ Waiting 30 seconds before uploading next part...")
            time.sleep(30)

    return uploaded_ids


def main():
    print("🚀 Starting Autonomous 3-Part AI Shorts Generator")
    print(f"📁 Current working dir: {os.getcwd()}")
    print(f"📁 OUTPUT_DIR: {OUTPUT_DIR.resolve()}")

    try:
        OUTPUT_DIR.mkdir(exist_ok=True)
        plan = get_content_plan()
        pending = [(i, lesson) for i, lesson in enumerate(plan['lessons']) if lesson['status'] == 'pending']

        if not pending:
            print("🎉 All lessons produced! Generating new content plan to restart from scratch...")
            previous_titles = [lesson['title'] for lesson in plan['lessons']]
            new_plan = generate_curriculum(previous_titles=previous_titles)
            update_content_plan(new_plan)
            plan = new_plan
            pending = [(i, lesson) for i, lesson in enumerate(new_plan['lessons']) if lesson['status'] == 'pending']
            if not pending:
                print("⚠️ Curriculum generated but no valid lessons found.")
                return

        failed_lessons = []
        for lesson_index, lesson in pending[:LESSONS_PER_RUN]:
            try:
                video_ids = produce_three_shorts(lesson)
                if len(video_ids) == 3:
                    for original_lesson in plan['lessons']:
                        if original_lesson['title'].strip().lower() == lesson['title'].strip().lower():
                            original_lesson['status'] = 'complete'
                            original_lesson['youtube_ids'] = video_ids
                            print(f"✅ Completed all 3 Shorts for: {lesson['title']}")
                            break
                else:
                    print(f"❌ Incomplete upload ({len(video_ids)}/3 uploaded): {lesson['title']}")
                    failed_lessons.append(lesson['title'])
            except Exception as e:
                print(f"❌ Failed producing Shorts: {lesson['title']}")
                traceback.print_exc()
                failed_lessons.append(lesson['title'])
            finally:
                update_content_plan(plan)
                print("📦 Content plan saved.")

        if failed_lessons:
            print(f"\n❌ PIPELINE FAILED — {len(failed_lessons)} lesson(s) did not complete:")
            for title in failed_lessons:
                print(f"   - {title}")
            sys.exit(1)

    except Exception as e:
        print("❌ Critical error in main()")
        traceback.print_exc()
        sys.exit(1)

    try:
        for file in OUTPUT_DIR.glob("*.wav"):
            file.unlink()
            print(f"🧹 Deleted: {file}")
    except Exception as e:
        print(f"⚠️ Could not clean up .wav files: {e}")


if __name__ == "__main__":
    main()
