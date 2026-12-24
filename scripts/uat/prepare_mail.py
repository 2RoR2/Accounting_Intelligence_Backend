"""UAT-01: the five email scenarios' messages, addressed to the companies of this database.

    python -m ai.synthetic.world.mail --size uat
    python scripts/uat/prepare_mail.py --out <folder outside the repository> \\
        --address co1=<co1 intake address> --address co2=<...> --address co4=<...> --address co5=<...>

The synthetic mail set is addressed to codes worked out from the world's seed; a loaded company has its own code.
This copies the messages of each email scenario into ``<folder>/E1`` to ``<folder>/E5``, puts the company's own code
in the address, and writes the label the folder reader needs beside each file. Then, for one scenario:

    python scripts/mail/ingest_folder.py <folder>/E1 --apply

Nothing is sent. An intake address is handed over outside the repository, so keep the output folder outside it too.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MAIL = ROOT / "ai" / "synthetic" / "output" / "world_mail" / "uat"
TRUTH = "world_mail_truth.json"
# Scenario -> the labelled messages it sends, by the start of the file's path (docs/uat/scenarios/email.md).
SCENARIOS = {
    "E1": ("co1/002-",),                  # a bill forwarded by the company's accountant is filed
    "E2": ("co2/003-", "co5/001-"),       # a supplier's own email: held when staff only, filed with known suppliers
    "E3": ("co4/002-",),                  # a stranger is held, then released by a person
    "E4": ("co4/004-",),                  # a .zip is refused
    "E5": ("co4/001-",),                  # the same message twice is filed once
}
CODE = re.compile(r"[0-9a-f]{16}")


class PrepareError(ValueError):
    pass


def parse_addresses(values) -> dict[str, str]:
    """``co2=<address or code>`` -> {"co2": code}. The code is the 16 characters after the plus sign."""
    found = {}
    for value in values:
        company, _, address = value.partition("=")
        code = address.split("@")[0].rsplit("+", 1)[-1].strip().lower()
        if not company or not CODE.fullmatch(code):
            raise PrepareError(f"Give each address as company=address, for example co2=intake+<code>@...: {company!r}")
        found[company.strip().lower()] = code
    return found


def prepare(mail: Path, out: Path, codes: dict[str, str]) -> dict[str, list[str]]:
    """Write the scenario folders. Returns scenario -> the files written."""
    truth_file = mail / TRUTH
    if not truth_file.is_file():
        raise PrepareError(f"No mail set in {mail}. Build it with: python -m ai.synthetic.world.mail --size uat")
    if out.resolve().is_relative_to(ROOT.resolve()):
        raise PrepareError("Keep the output folder outside the repository: it holds intake addresses.")
    truth = json.loads(truth_file.read_text(encoding="utf-8"))
    world_codes = {row["company"]: row["intake_code"] for row in truth["intake"]}
    plan = {name: [m for m in truth["messages"] if m["file"].startswith(prefixes)]
            for name, prefixes in SCENARIOS.items()}
    empty = sorted(name for name, messages in plan.items() if not messages)
    if empty:
        raise PrepareError(f"The mail set has no message for {', '.join(empty)}. Use the UAT size and default seed.")
    needed = {message["company"] for messages in plan.values() for message in messages}
    missing = sorted(needed - set(codes))
    if missing:
        raise PrepareError(f"No address given for {', '.join(missing)}.")
    written: dict[str, list[str]] = {}
    for name, messages in plan.items():
        folder = out / name
        folder.mkdir(parents=True, exist_ok=True)
        for message in messages:
            company = message["company"]
            old = f"intake+{world_codes[company]}@".encode()
            raw = (mail / message["file"]).read_bytes()
            if old not in raw:
                raise PrepareError(f"{message['file']} is not addressed to {company}'s code in the label.")
            target = folder / f"{company}-{Path(message['file']).name}"
            target.write_bytes(raw.replace(old, f"intake+{codes[company]}@".encode()))
            label = {"sender_checks": message["sender_checks"], "received_at": message["received_at"]}
            target.with_name(target.name + ".json").write_text(json.dumps(label) + "\n", encoding="utf-8")
            written.setdefault(name, []).append(target.name)
    return written


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--mail", type=Path, default=DEFAULT_MAIL, help="the generated mail set")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--address", action="append", default=[], metavar="COMPANY=ADDRESS")
    args = parser.parse_args(argv)
    try:
        written = prepare(args.mail, args.out, parse_addresses(args.address))
    except PrepareError as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 2
    for name, files in written.items():
        print(f"{name}: {len(files)} message(s) in {args.out / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
