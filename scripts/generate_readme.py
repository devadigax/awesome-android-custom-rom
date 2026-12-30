"""Validate data.csv and logo/ assets, and generate README.md."""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT_DIR / "data.csv"
README_PATH = ROOT_DIR / "README.md"
LOGO_DIR = ROOT_DIR / "logo"

EXPECTED_FIELDS = [
    "**id**",
    "**Icon**",
    "**Name**",
    "**Description**",
    "**Origin**",
    "**Links**",
    "**Status**",
]
CATEGORY_ORDER = ["AOSP", "GSI", "XIAOMI", "PROPRIETARY", "RECOVERY", "ROOT"]
VALID_STATUSES = ("Active", "Discontinued", "Unknown")

ICON_RE = re.compile(r"^!\[([^\]]+)\]\((logo/[^)]+)\)$")
CAT_RE = re.compile(r"^\[([A-Z]+)\]\s+(.+)$")
LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def load_csv(csv_path: Path) -> list[dict[str, str]]:
    """Load rows from data.csv and verify its header structure."""
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != EXPECTED_FIELDS:
            raise ValueError(f"Unexpected CSV header: {reader.fieldnames!r}")
        return list(reader)


def validate_links(links: str, row_label: str, errors: list[str]) -> None:
    """Validate Markdown link formatting and uniqueness for a row."""
    if not links:
        return
    matches = list(LINK_RE.finditer(links))
    reconstructed = " ".join(m.group(0) for m in matches)
    if reconstructed != links:
        errors.append(f"{row_label}: malformed or extra-spaced links: {links!r}")

    seen_urls: set[str] = set()
    for match in matches:
        label, url = match.group(1), match.group(2)
        if label in ("Github", "Sourceforge", "sourceforge", "Gitlab", "pling"):
            errors.append(f"{row_label}: non-normalized link label {label!r}")
        norm = url.rstrip("/").lower()
        if norm in seen_urls:
            errors.append(f"{row_label}: duplicate URL {url!r}")
        seen_urls.add(norm)


def validate_rows(rows: list[dict[str, str]], logo_dir: Path) -> tuple[list[str], Counter, Counter]:
    """Validate all CSV rows and asset references; return (errors, cat_counts, status_counts)."""
    errors: list[str] = []
    cat_counts: Counter = Counter()
    status_counts: Counter = Counter()
    seen_names: set[str] = set()
    referenced_logos: set[str] = set()
    last_sort_key: tuple[int, str] | None = None
    cat_rank = {cat: idx for idx, cat in enumerate(CATEGORY_ORDER)}

    for idx, row in enumerate(rows, start=1):
        name = row["**Name**"].strip()
        row_label = f"Row {idx} ({name or 'UNNAMED'})"

        if row["**id**"].strip() != str(idx):
            errors.append(f"{row_label}: expected id {idx}, got {row['**id**']!r}")

        if not name:
            errors.append(f"Row {idx}: empty Name")
        elif name.lower() in seen_names:
            errors.append(f"{row_label}: duplicate Name")
        else:
            seen_names.add(name.lower())

        for col in EXPECTED_FIELDS[1:]:
            val = row[col]
            if "|" in val or "\n" in val or "\r" in val:
                errors.append(f"{row_label}: invalid pipe or newline in {col}")
            if '""' in val:
                errors.append(f"{row_label}: doubled quotes artifact in {col}: {val!r}")

        icon_match = ICON_RE.match(row["**Icon**"].strip())
        if not icon_match:
            errors.append(f"{row_label}: invalid Icon markdown {row['**Icon**']!r}")
        else:
            logo_file = icon_match.group(2).split("/", 1)[1]
            referenced_logos.add(logo_file)
            if not (logo_dir / logo_file).is_file():
                errors.append(f"{row_label}: missing logo file {icon_match.group(2)!r}")

        desc = row["**Description**"].strip()
        cat_match = CAT_RE.match(desc)
        if not cat_match or cat_match.group(1) not in CATEGORY_ORDER:
            errors.append(f"{row_label}: invalid or empty Description {desc!r}")
        else:
            cat = cat_match.group(1)
            cat_counts[cat] += 1
            sort_key = (cat_rank[cat], name.lower())
            if last_sort_key is not None and sort_key < last_sort_key:
                errors.append(f"{row_label}: out of category/alphabetical sort order")
            last_sort_key = sort_key

        status = row["**Status**"].strip()
        if status not in VALID_STATUSES:
            errors.append(f"{row_label}: invalid Status {status!r}")
        else:
            status_counts[status] += 1

        validate_links(row["**Links**"].strip(), row_label, errors)

    logos_on_disk = {p.name for p in logo_dir.iterdir() if p.is_file()}
    orphaned = sorted(logos_on_disk - referenced_logos)
    if orphaned:
        errors.append(f"Unused files in logo/: {orphaned}")

    return errors, cat_counts, status_counts


def render_readme(rows: list[dict[str, str]], cat_counts: Counter, status_counts: Counter) -> str:
    """Render the complete README.md markdown content from validated CSV rows."""
    lines: list[str] = [
        "# Awesome Android Custom ROMs",
        "",
        "A curated directory of Android custom ROMs, Generic System Images (GSIs), Xiaomi/HyperOS mods, proprietary/OEM Android distributions, custom recoveries, and root solutions.",
        "",
        f"Total entries: **{len(rows)}** — "
        + " · ".join(f"`{cat}`: **{cat_counts[cat]}**" for cat in CATEGORY_ORDER),
        "",
        f"Maintenance summary: **Active**: {status_counts['Active']} · "
        f"**Discontinued**: {status_counts['Discontinued']} · "
        f"**Unknown**: {status_counts['Unknown']}",
        "",
        "Status legend:",
        "- **Active**: Confirmed releases, source commits, or official maintenance in 2025–2026.",
        "- **Discontinued**: Officially announced discontinued / EOL, archived repositories, or superseded by a successor.",
        "- **Unknown**: Current maintenance status has not been verified (or project appears dormant without an official discontinuation notice).",
        "",
        "> **Note:** [`data.csv`](data.csv) is the canonical data source. Regenerate this table with `python scripts/generate_readme.py` and validate changes with `python scripts/generate_readme.py --check`.",
        "",
        "| **Icon** | **Name** | **Description** | **Origin** | **Links** | **Status** |",
        "| --- | --- | --- | --- | --- | --- |",
    ]

    for row in rows:
        cells = [
            row["**Icon**"].strip(),
            row["**Name**"].strip(),
            row["**Description**"].strip(),
            row["**Origin**"].strip(),
            row["**Links**"].strip(),
            row["**Status**"].strip(),
        ]
        lines.append("| " + " | ".join(cells) + " |")

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate data.csv and generate README.md.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate data.csv/logos and verify README.md is up to date without modifying files.",
    )
    args = parser.parse_args()

    rows = load_csv(CSV_PATH)
    errors, cat_counts, status_counts = validate_rows(rows, LOGO_DIR)
    if errors:
        print("Validation failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    rendered = render_readme(rows, cat_counts, status_counts)

    if args.check:
        if not README_PATH.is_file():
            print("README.md is missing.", file=sys.stderr)
            return 1
        current = README_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
        if current != rendered:
            print("README.md is out of sync with data.csv. Run: python scripts/generate_readme.py", file=sys.stderr)
            return 1
        print(f"OK: {len(rows)} entries validated and README.md is in sync.")
        return 0

    with README_PATH.open("w", encoding="utf-8", newline="\r\n") as f:
        f.write(rendered)
    print(f"Generated {README_PATH.name} with {len(rows)} entries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
