"""Replace the images of the AI and close demo cases in a database where they are already seeded.

    .venv\\Scripts\\python scripts\\reimage_demo_cases.py            # dry run: lists what it would replace
    .venv\\Scripts\\python scripts\\reimage_demo_cases.py --apply    # replaces the files in the local database

Each case (AIDEMO-... and CLOSEDEMO-... documents of the KNT demo company) is drawn again with the realistic layouts in
services/insights/demo_documents.py. Only the stored file and that row's file_size_bytes and file_hash_sha256 change;
the read values, line items, reviews, records and bank lines stay exactly as they are. A case that is already up to date
is left alone, so a second run does nothing. The file goes to object storage when the row points there (S3_BUCKET
must name the same bucket), otherwise to the local document store.

UAT (a hosted database and its object storage) needs Jonathan's approval first. Then set AI_DEMO_REMOTE_HOST to the
database host name in the environment and pass --allow-remote (dry run first, then --apply). The script never prints
the database URL or any secret.

See services/insights/demo_reimage.py.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Replace the images of the seeded AI and close demo cases.')
    parser.add_argument('--apply', action='store_true', help='replace the files; without it only the plan is printed')
    parser.add_argument('--allow-remote', action='store_true',
                        help='permit a database that is not on this machine (also needs AI_DEMO_REMOTE_HOST)')
    args = parser.parse_args(argv)
    from services.insights import demo_cases, demo_reimage

    try:
        connect = demo_cases.require_target(args.allow_remote)
        demo_reimage.run(connect, apply_changes=args.apply)
    except demo_cases.DemoError as error:
        parser.exit(2, str(error).replace('to seed it', 'to re-image its demo cases') + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
