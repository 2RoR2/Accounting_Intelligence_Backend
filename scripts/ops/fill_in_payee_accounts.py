"""Store the bank account of bills approved before FIXES-18E (docs/specs/FIXES-18E.md).

    python scripts/ops/fill_in_payee_accounts.py                    # the plan, per company: writes nothing
    python scripts/ops/fill_in_payee_accounts.py --apply            # writes, on this machine's database
    ... --allow-remote --database <its name>                        # any other database: Jonathan approves each run

Run it where the OCR files are (the API server), or only the accounts held in saved fields are found. It prints counts,
never an account. A second run writes nothing.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write the rows; without it nothing is written")
    parser.add_argument("--allow-remote", action="store_true", help="a database not on this machine (also --database)")
    parser.add_argument("--database", help="the name of that database, as in DATABASE_URL")
    args = parser.parse_args(argv)

    from database.connection import connect
    from services.admin.demo_company import SeedError
    from services.admin.world_seed import require_target
    from services.controls import payee_fill_in
    try:
        where = require_target(args.allow_remote, args.database)
    except SeedError:
        print("Refused: this is not a development database on this machine. Any other database needs Jonathan's "
              "approval, then both --allow-remote and --database <its name>. Nothing was done.", file=sys.stderr)
        return 2
    with connect() as db:
        companies = db.execute("SELECT id FROM tenants ORDER BY created_at, id").fetchall()
    print(f"{'WRITING' if args.apply else 'DRY RUN, nothing is written'} ({where} database, {len(companies)} companies)")
    for company in companies:  # one transaction each: a company that fails leaves the others as they are
        with connect() as db:
            print(company["id"], payee_fill_in.run(db, company["id"], apply=args.apply))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
