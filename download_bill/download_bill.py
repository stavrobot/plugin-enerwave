#!/usr/bin/env -S uv run
# /// script
# dependencies = ["requests"]
# ///

"""Download a myEnerwave bill PDF into the Stavrobot output directory."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from enerwave import EnerwaveClient, bill_filename, check_bill_url  # noqa: E402


def main() -> None:
    params = json.load(sys.stdin)
    pdf_url = params["pdf_url"]
    # Check before logging in, so a mistyped URL does not send credentials.
    check_bill_url(pdf_url)
    client = EnerwaveClient()
    content, content_disposition = client.download_bill(pdf_url)
    filename = bill_filename(content_disposition)
    (Path(os.environ["STAVROBOT_OUTPUT_DIR"]) / filename).write_bytes(content)
    json.dump({"file": filename}, sys.stdout)


main()
