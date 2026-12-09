#!/usr/bin/env -S uv run
# /// script
# dependencies = ["requests"]
# ///

"""List one year of myEnerwave bills for one meter."""

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from enerwave import (  # noqa: E402
    EnerwaveClient,
    format_date,
    load_profiles_with_meters,
    parse_amount,
)


def describe_meters(
    meters: list[tuple[dict[str, Any], dict[str, Any]]],
) -> str:
    return ", ".join(f"{meter['ID']} ({meter['Nickname']})" for _, meter in meters)


def choose_meter(
    meters: list[tuple[dict[str, Any], dict[str, Any]]], meter_id: str | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Find the meter to use, or explain which meter ids the caller may pass."""
    if meter_id is None:
        if len(meters) != 1:
            raise ValueError(
                f"The account has {len(meters)} meters, so meter_id is required. "
                f"Choose one of: {describe_meters(meters)}"
            )
        return meters[0]
    matching = [entry for entry in meters if entry[1]["ID"] == meter_id]
    if not matching:
        raise ValueError(
            f"Unknown meter_id {meter_id!r}. Choose one of: {describe_meters(meters)}"
        )
    return matching[0]


def summarise_invoice(invoice: dict[str, Any], profile_id: int) -> dict[str, Any]:
    return {
        "invoice_number": invoice["InvoiceNumber"],
        "type": invoice["InvoiceType"],
        "period_from": format_date(invoice["FromDate"]),
        "period_to": format_date(invoice["ToDate"]),
        "processing_date": format_date(invoice["ProcDate"]),
        "due_date": format_date(invoice["DueDate"]),
        "amount": parse_amount(invoice["InvoiceAmnt"]),
        "total_amount": parse_amount(invoice["TotalAmnt"]),
        "pdf_url": f"{invoice['Url']}?profile={profile_id}",
    }


def main() -> None:
    params = json.load(sys.stdin)
    year = params.get("year")
    if year is None:
        year = date.today().year
    if not 1000 <= year <= 9999:
        raise ValueError(f"year must be between 1000 and 9999, got {year}")

    client = EnerwaveClient()
    all_meters = [
        (profile, meter)
        for profile, meters in load_profiles_with_meters(client)
        for meter in meters
    ]
    profile, meter = choose_meter(all_meters, params.get("meter_id"))
    profile_id = profile["profile"]
    data = client.bills(profile_id, meter["ID"], meter["MeterType"], year)
    invoices = data.get("invoices") or []
    json.dump(
        {
            "balance": data["balance"],
            "invoices": [
                summarise_invoice(invoice, profile_id) for invoice in invoices
            ],
        },
        sys.stdout,
    )


main()
