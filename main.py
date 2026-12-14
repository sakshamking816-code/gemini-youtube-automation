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
    """Builds 3 connected Shorts parts with cliffhangers and Subscribe + Comment CTAs."""
    if isinstance(lesson_content, list) and len(lesson_content) > 0:
        lesson_content = lesson_content[0] if isinstance(lesson_content[0], dict) else {}
    elif not isinstance(lesson_content, dict):
        lesson_content = {}

    raw_parts = lesson_content.get("short_parts", [])
    if not isinstance(raw_parts, list) or len(raw_parts) < 3:
        fallback_text = (lesson_content.get("short_form_highlight") or lesson["title"])
        if isinstance(fallback_text, list):
            fallback_text = " ".join(str(x) for x in fallback_text)
        fallback_text = str(fallback_text).strip()
        raw_parts = [
            {"title": lesson["title"], "script": f"Part 1: {fallback_text}"},
            {"title": "How It Works", "script": f"Part 2 of {lesson['title']}: Here is how developers actually use this in production."},
            {"title": "The Pro Tip", "script": f"Part 3 of {lesson['title']}: Avoid this common mistake and boost your AI workflow."}
        ]

    ctas = [
        "Subscribe and comment 'Part 2' below for the next part!",
        "Subscribe and comment 'Part 3' below for the final part!",
        "That's a wrap! Subscribe for more daily AI tips!"
    ]

    parts_data = []
    for idx in range(3):
        part_num = idx + 1
        item = raw_parts[idx] if isinstance(raw_parts[idx], dict) else {}
        part_keyword = item.get("title") or lesson["title"]
        if isinstance(part_keyword, list):
            part_keyword = " ".join(str(x) for x in part_keyword)
        part_keyword = str(part_keyword).strip()

        body_script = item.get("script") or ""
        if isinstance(body_script, list):
            body_script = " ".join(str(x) for x in body_script)
        body_script = str(body_script).strip()

        parts_data.append({
            "part_num": part_num,
            "hud_title": f"Part {part_num}/3 • {part_keyword}",
            "voice_script": f"{body_script} {ctas[idx]}",
            "body_script": body_script,
            "cta_text": ctas[idx]
        })
    return parts_data


def produce_three_shorts(lesson):
    print(f"\n▶️ Starting 3-Part Shorts production for Lesson: '{lesson['title']}'")
    chapter_safe = re.sub(r'[^\w]', '_', str(lesson['chapter'])).strip('_')
    part_safe = re.sub(r'[^\w]', '_', str(lesson['part'])).strip('_')
    unique_id = f"{datetime.datetime.now().strftime('%Y%m%d')}_{chapter_safe}_{part_safe}"

    lesson_content = generate_lesson_content(lesson['title'])
    if isinstance(lesson_content, list) and len(lesson_content) > 0:
        lesson_content = lesson_content[0] if isinstance(lesson_content[0], dict) else {}
    elif not isinstance(lesson_content, dict):
        lesson_content = {}

    parts = build_three_parts(lesson, lesson_content)

    raw_hashtags = lesson_content.get("hashtags", "#AI #Developer #LearnAI #Shorts")
    if isinstance(raw_hashtags, list):
        hashtags = " ".join(
            tag if str(tag).startswith("#") else f"#{tag}"
            for tag in raw_hashtags
        ).strip()
    else:
        hashtags = str(raw_hashtags).strip()

    if not hashtags:
        hashtags = "#AI #Developer #LearnAI #Shorts"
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
            "title": p["hud_title"],
            "content": p["voice_script"]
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
            f"{p['body_script']}\n\n"
            f"👉 {p['cta_text']}\n\n"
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
