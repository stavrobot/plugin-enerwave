#!/usr/bin/env -S uv run
# /// script
# dependencies = ["requests"]
# ///

"""List every myEnerwave profile and its meters."""

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from enerwave import (  # noqa: E402
    EnerwaveClient,
    format_date,
    load_profiles_with_meters,
)


def summarise_meter(meter: dict[str, Any]) -> dict[str, Any]:
    """Return the meter fields worth showing and drop the ~90 raw keys."""
    latest = meter["LastInvoiceInfo"]
    latest_bill = (
        {
            "due_date": format_date(latest["due_date"]),
            "balance": latest["balance_float"],
        }
        if latest and latest["due_date"]
        else None
    )
    return {
        "id": meter["ID"],
        "nickname": meter["Nickname"],
        "address": meter["FormattedPhysicalAddress"],
        "latest_bill": latest_bill,
    }


def main() -> None:
    client = EnerwaveClient()
    profiles = [
        {
            "id": profile["profile"],
            "name": profile["fullname"],
            "meters": [summarise_meter(meter) for meter in meters],
        }
        for profile, meters in load_profiles_with_meters(client)
    ]
    json.dump({"profiles": profiles}, sys.stdout)


main()
