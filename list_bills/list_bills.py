#!/usr/bin/env -S uv run
# /// script
# dependencies = ["requests"]
# ///

"""List one year of myEnerwave bills for one meter."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from enerwave import EnerwaveClient, fetch_invoices, resolve_year  # noqa: E402


def main() -> None:
    params = json.load(sys.stdin)
    year = resolve_year(params.get("year"))
    client = EnerwaveClient()
    balance, invoices = fetch_invoices(client, year, params.get("meter_id"))
    # Amounts are exact Decimal values; JSON needs them as numbers.
    json.dump({"balance": balance, "invoices": invoices}, sys.stdout, default=float)


main()
