"""Add the month-end close demo cases to the KNT demo company (local database only).

    .venv\\Scripts\\python scripts\\seed_close_demo_cases.py            # dry run: prints what it would add
    .venv\\Scripts\\python scripts\\seed_close_demo_cases.py --apply    # writes to the local database

Run it after `seed-knt` (and, if you want the Fraud Shield cases too, `scripts/seed_ai_demo_cases.py --apply`).
It refuses a database that is not on this machine; there is no remote option. See services/close/demo_cases.py.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description='Add the month-end close demo cases to KNT (local only).')
    parser.add_argument('--apply', action='store_true', help='write the cases; without it only the plan is printed')
    args = parser.parse_args()
    from services.close import demo_cases
    from services.insights.demo_cases import DemoError

    try:
        demo_cases.seed(demo_cases.require_target(), apply=args.apply)
    except DemoError as error:
        parser.exit(2, f'{error}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
