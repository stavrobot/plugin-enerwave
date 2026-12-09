#!/usr/bin/env -S uv run
# /// script
# dependencies = ["requests", "pypdf"]
# ///

"""Return one bill's API data merged with the charges parsed from its PDF."""

import io
import json
import re
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pypdf import PdfReader  # noqa: E402

from enerwave import (  # noqa: E402
    EnerwaveClient,
    find_invoice,
    parse_decimal,
    resolve_year,
)

# A whole numeric token: optional minus, digits with optional '.' thousands groups
# of three, then optional decimals after a comma. The lookarounds stop a malformed
# token such as "1.23,45" from being read as a valid part of itself.
NUMBER = r"-?(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]+)?"
TOKEN = rf"(?<![0-9.,])({NUMBER})(?![0-9.,])"
AMOUNT_AT_END = re.compile(rf"{TOKEN}\s*€\s*$")
ROW_PATTERN = re.compile(
    rf"^(?P<description>\S(?:.*?\S)?)\s{{2,}}.*?=\s*(?P<amount>{NUMBER})\s*€$"
)
FIXED_FEE_PATTERN = re.compile(
    rf"^(?P<description>Πάγιο Τέλος)\s{{2,}}.*?(?P<amount>{NUMBER})\s*€$"
)
HEADER_PATTERN = re.compile(r"^.*Τιμή.*Ποσό\s*$")
CENT = Decimal("0.01")

SUPPLY_HEADING = "ΑΝΑΛΥΣΗ ΧΡΕΩΣΕΩΝ ΠΡΟΜΗΘΕΙΑΣ ΡΕΥΜΑΤΟΣ"
REGULATED_HEADING = "ΑΝΑΛΥΣΗ ΡΥΘΜΙΖΟΜΕΝΩΝ ΧΡΕΩΣΕΩΝ"
SUMMARY_MARKER = "Σύνολο Τρέχοντος Λογαριασμού"


def extract_pages(pdf_bytes: bytes) -> list[str]:
    """Extract every PDF page as layout-preserved text."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return [page.extract_text(extraction_mode="layout") or "" for page in reader.pages]


def single_page(pages: list[str], marker: str) -> int:
    """Return the only page index containing the marker."""
    indexes = [index for index, text in enumerate(pages) if marker in text]
    if not indexes:
        raise ValueError(f"Could not find a bill page containing {marker!r}")
    if len(indexes) > 1:
        raise ValueError(f"Found {marker!r} on more than one page")
    return indexes[0]


def index_of_line(lines: list[str], heading: str) -> int:
    for index, line in enumerate(lines):
        if heading in line:
            return index
    raise ValueError(f"Could not find {heading!r} in the bill PDF")


def end_of_table(lines: list[str]) -> list[str]:
    """Cut a table off at the blank line after its last row."""
    block = []
    seen_row = False
    for line in lines:
        if not line.strip():
            if seen_row:
                break
            continue
        block.append(line)
        if AMOUNT_AT_END.search(line):
            seen_row = True
    return block


def table_sections(page: str) -> tuple[list[str], list[str]]:
    """Bound the supply and regulated tables by their headings and block ends."""
    lines = page.splitlines()
    supply_start = index_of_line(lines, SUPPLY_HEADING)
    regulated_start = index_of_line(lines, REGULATED_HEADING)
    if regulated_start < supply_start:
        raise ValueError("The regulated charge table starts before the supply table")
    supply_lines = end_of_table(lines[supply_start + 1 : regulated_start])
    regulated_lines = end_of_table(lines[regulated_start + 1 :])
    return supply_lines, regulated_lines


def within_one_cent(left: Decimal, right: Decimal) -> bool:
    """Allow the cents that independent rounding of printed lines can move."""
    return abs(left - right) <= CENT


def labelled_amount(text: str, label: str) -> Decimal:
    """Read the signed amount that follows a summary label."""
    match = re.search(re.escape(label) + rf"\s*:\s*({NUMBER})\s*€", text)
    if match is None:
        raise ValueError(f"Could not find {label!r} in the bill PDF")
    return parse_decimal(match.group(1))


def parse_summary(text: str) -> dict[str, Any]:
    """Read the labelled charge summary and check that its parts add up."""
    supply = labelled_amount(text, "Χρέωση Προμήθειας Ρεύματος (A)")
    regulated = labelled_amount(text, "Ρυθμιζόμενες Χρεώσεις (Β)")
    other = labelled_amount(text, "Λοιπές Χρεώσεις/Διορθώσεις (Γ)")
    levy = labelled_amount(text, "Ειδ. Τέλος 5‰ Ν.2093/92")
    municipal = labelled_amount(text, "Χρεώσεις Δήμου & ΕΡΤ")
    total = labelled_amount(text, "Σύνολο Τρέχοντος Λογαριασμού")

    vat_match = re.search(
        rf"ΦΠΑ\s*\(({NUMBER})\s*%\)\s*:\s*({NUMBER})\s*x\s*({NUMBER})%"
        rf"\s*=\s*({NUMBER})\s*€",
        text,
    )
    if vat_match is None:
        raise ValueError("Could not find the VAT line in the bill PDF")
    vat_rate = parse_decimal(vat_match.group(1))
    vat_base = parse_decimal(vat_match.group(2))
    vat = parse_decimal(vat_match.group(4))

    components = supply + regulated + other + vat + levy + municipal
    if not within_one_cent(components, total):
        raise ValueError(
            f"Bill components add up to {components}, but the bill total is {total}"
        )

    return {
        "supply_charges": supply,
        "regulated_charges": regulated,
        "other_charges": other,
        "vat": {"rate_percent": vat_rate, "base": vat_base, "amount": vat},
        "special_levy_5_per_mille": levy,
        "municipal_and_ert_fees": municipal,
        "bill_total": total,
    }


def extract_unit(
    line: str, unit: str, row_number: int, table_name: str, field: str
) -> Decimal | None:
    """Read a signed whole-token value that is printed before a unit."""
    if unit not in line:
        return None
    match = re.search(TOKEN + r"\s*" + re.escape(unit), line)
    if match is None:
        raise ValueError(
            f"Row {row_number} of the {table_name} charge table has a malformed {field}"
        )
    return parse_decimal(match.group(1))


def parse_rows(
    lines: list[str], table_name: str, allow_fixed_fee: bool
) -> tuple[Decimal | None, list[dict[str, Any]]]:
    """Parse charge rows, refusing every non-header line that is not a valid row."""
    fixed_fee: Decimal | None = None
    rows: list[dict[str, Any]] = []
    row_number = 0
    for line in lines:
        if not line.strip():
            continue
        row_number += 1
        fixed_match = FIXED_FEE_PATTERN.match(line)
        if fixed_match is not None:
            if not allow_fixed_fee:
                raise ValueError(
                    f"Row {row_number} of the {table_name} charge table is a fixed fee"
                )
            if fixed_fee is not None:
                raise ValueError(
                    f"Row {row_number} of the {table_name} charge table repeats the "
                    "fixed fee"
                )
            fixed_fee = parse_decimal(fixed_match.group("amount"))
            continue
        row_match = ROW_PATTERN.match(line)
        if row_match is None:
            if HEADER_PATTERN.match(line.strip()):
                continue
            raise ValueError(
                f"Unrecognised row {row_number} in the {table_name} charge table"
            )
        entry: dict[str, Any] = {
            "description": row_match.group("description"),
            "amount": parse_decimal(row_match.group("amount")),
        }
        kwh = extract_unit(line, "kWh", row_number, table_name, "kWh value")
        if kwh is not None:
            entry["kwh"] = kwh
        price = extract_unit(line, "€/kWh", row_number, table_name, "unit price")
        if price is not None:
            entry["unit_price"] = price
        rows.append(entry)
    return fixed_fee, rows


def reconcile(
    summary: dict[str, Any],
    fixed_fee: Decimal,
    energy_lines: list[dict[str, Any]],
    regulated_lines: list[dict[str, Any]],
) -> None:
    """Check that the detail tables add up to the summary's A and B amounts."""
    supply_total = fixed_fee + sum(
        (line["amount"] for line in energy_lines), Decimal(0)
    )
    regulated_total = sum((line["amount"] for line in regulated_lines), Decimal(0))
    if not within_one_cent(supply_total, summary["supply_charges"]):
        raise ValueError(
            f"Supply detail lines add up to {supply_total}, but the summary says "
            f"{summary['supply_charges']}"
        )
    if not within_one_cent(regulated_total, summary["regulated_charges"]):
        raise ValueError(
            f"Regulated detail lines add up to {regulated_total}, but the summary "
            f"says {summary['regulated_charges']}"
        )


def summarise_consumption(energy_lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Add up the energy charge lines and report their price when it is uniform."""
    if not energy_lines:
        raise ValueError("Could not find any energy charge lines in the bill PDF")
    prices = set()
    kwh = Decimal(0)
    for line in energy_lines:
        if "kwh" not in line or "unit_price" not in line:
            raise ValueError("An energy charge line has no kWh or unit price")
        kwh += line["kwh"]
        prices.add(line["unit_price"])
    return {"kwh": kwh, "price_per_kwh": prices.pop() if len(prices) == 1 else None}


def main() -> None:
    params = json.load(sys.stdin)
    year = resolve_year(params.get("year"))
    client = EnerwaveClient()
    invoice = find_invoice(
        client, params["invoice_number"], year, params.get("meter_id")
    )
    pdf_bytes, _ = client.download_bill(invoice["pdf_url"])
    pages = extract_pages(pdf_bytes)

    summary = parse_summary(pages[single_page(pages, SUMMARY_MARKER)])

    supply_page = single_page(pages, SUPPLY_HEADING)
    regulated_page = single_page(pages, REGULATED_HEADING)
    if supply_page != regulated_page:
        raise ValueError("The supply and regulated tables are not on the same page")
    supply_lines, regulated_lines = table_sections(pages[supply_page])
    fixed_fee, energy_lines = parse_rows(supply_lines, "supply", allow_fixed_fee=True)
    if fixed_fee is None:
        raise ValueError("Could not find the fixed fee in the bill PDF")
    _, regulated_entries = parse_rows(
        regulated_lines, "regulated", allow_fixed_fee=False
    )
    if not regulated_entries:
        raise ValueError("The regulated charge table is empty")
    reconcile(summary, fixed_fee, energy_lines, regulated_entries)

    json.dump(
        {
            "invoice_number": invoice["invoice_number"],
            "type": invoice["type"],
            "period_from": invoice["period_from"],
            "period_to": invoice["period_to"],
            "issue_date": invoice["processing_date"],
            "due_date": invoice["due_date"],
            "amount": invoice["amount"],
            "total_amount": invoice["total_amount"],
            "charges": summary,
            "supply": {"fixed_fee": fixed_fee, "energy_lines": energy_lines},
            "regulated_lines": regulated_entries,
            "consumption": summarise_consumption(energy_lines),
        },
        sys.stdout,
        default=float,
    )


main()
