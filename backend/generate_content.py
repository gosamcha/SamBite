"""Run from backend: python generate_content.py topics|lesson --brief ... --output ..."""
import argparse
import json
from pathlib import Path
from dotenv import load_dotenv
from pydantic import ValidationError
from content_models import Brief, Topic
from content_generation import propose_topics, generate_lesson, GenerationError
from content_prompts import PROMPT_VERSION


def main():
    parser = argparse.ArgumentParser(description='SamBite editorial drafts; never publishes or writes to the DB.')
    parser.add_argument('action', choices=['topics', 'lesson'])
    parser.add_argument('--brief', type=Path, required=True)
    parser.add_argument('--topic-file', type=Path, help='A single selected Topic JSON, required for lesson')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output already exists; choose a new filename')
    if args.action == 'lesson' and args.topic_file is None:
        parser.error('--topic-file is required for lesson')
    load_dotenv(Path(__file__).with_name('.env'))
    try:
        brief = Brief.model_validate_json(args.brief.read_text(encoding='utf-8-sig'))
        if args.action == 'topics':
            batch, usage = propose_topics(brief)
            result = {'prompt_version': PROMPT_VERSION, 'status': 'needs_editorial_review',
                      **batch.model_dump(), 'usage': usage}
        else:
            topic = Topic.model_validate_json(args.topic_file.read_text(encoding='utf-8-sig'))
            result = generate_lesson(brief, topic)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        # Never overwrite a previous review or publish a rejected response.
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
        print(json.dumps({'saved': str(args.output), 'status': result['status'], 'usage': result['usage']}, ensure_ascii=False))
    except (ValidationError, OSError, ValueError) as exc:
        print(f'Input/output validation failed ({type(exc).__name__}). No content was published.')
        return 1
    except GenerationError as exc:
        print(str(exc))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
