"""Shared client for the myEnerwave mobile app API.

Every tool imports this module from the plugin root. The config lives next to this
file, so the path is resolved from `__file__` rather than the process working
directory, which is the tool's own subdirectory.
"""

import json
import os
import re
import tempfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

API_BASE_URL = "https://my.enerwave.gr/api"
# Both values belong to one myEnerwave app release (2.9.0). When the server rejects
# them (error 620 or 229), update both together from the current app release.
APP_TOKEN = "ccy1C0VaH4WKYns4DTipdKXu45FN6Zc3iGlF334"
APP_VERSION = "2.9.0"
DOWNLOAD_HOST = "my.enerwave.gr"
DOWNLOAD_PATH_PATTERN = re.compile(r"/api/download/[A-Za-z0-9-]+(?:/[A-Za-z0-9-]+)*")
REQUEST_TIMEOUT_SECONDS = 25
# The token is cached with no expiry because the server rejects a second login within
# 30 seconds (error 206), so logging in on every tool run breaks the usual flow of
# list_bills followed by download_bill. The token lifetime is unknown, so the client
# logs in again only when the server rejects the cached token.
TOKEN_PATH = Path(__file__).resolve().parent / "token.json"


class EnerwaveError(Exception):
    """An error reported by the myEnerwave API or by the bill download."""


def load_config() -> dict[str, Any]:
    """Read the plugin configuration from config.json next to this module."""
    config_path = Path(__file__).resolve().parent / "config.json"
    return json.loads(config_path.read_text())


def load_token(username: str) -> str | None:
    """Return the cached token for this username, or None when unusable.

    A token file without a username predates the username check, so it is ignored
    and the caller logs in again.
    """
    if not TOKEN_PATH.exists():
        return None
    data = json.loads(TOKEN_PATH.read_text())
    if data.get("username") != username:
        return None
    return data["token"]


def save_token(username: str, token: str) -> None:
    """Write the username and token atomically to token.json with mode 0600."""
    descriptor, temporary_path = tempfile.mkstemp(dir=TOKEN_PATH.parent)
    with os.fdopen(descriptor, "w") as temporary_file:
        json.dump({"username": username, "token": token}, temporary_file)
    os.replace(temporary_path, TOKEN_PATH)


def build_headers(app_token: str, app_version: str) -> dict[str, str]:
    """Build the headers that every JSON API call uses, except Authorization."""
    return {
        "X-app-token": app_token,
        "X-platform": "android",
        "X-version": app_version,
        "X-localization": "en",
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
    }


def check_success(payload: dict[str, Any]) -> Any:
    """Return the `data` field of a response, or raise the server's error."""
    if not payload["success"]:
        errors = payload["errors"]
        raise EnerwaveError(f"myEnerwave error {errors['code']}: {errors['message']}")
    return payload["data"]


def check_not_redirect(response: requests.Response, url: str) -> None:
    """Refuse redirects instead of following them with the token attached.

    The API answers with JSON even on errors, so a redirect means something is
    wrong with the route or the host and following it could leak credentials.
    """
    if 300 <= response.status_code < 400:
        raise EnerwaveError(
            f"myEnerwave answered HTTP {response.status_code} redirect for {url}"
        )


def format_date(value: str) -> str:
    """Turn the API's DD/MM/YYYY dates into ISO YYYY-MM-DD."""
    return datetime.strptime(value, "%d/%m/%Y").date().isoformat()


def parse_decimal(value: str) -> Decimal:
    """Turn an API or PDF amount such as "84,20 €" into exact euros.

    The API and the PDFs use a comma as the decimal separator and may use dots for
    thousands, so dots are removed before the comma becomes the decimal point.
    Signed values such as "-1,30 €" are accepted.
    """
    cleaned = value.replace("€", "").replace("\xa0", "").replace(" ", "")
    return Decimal(cleaned.replace(".", "").replace(",", "."))


def check_bill_url(pdf_url: str) -> None:
    """Refuse any URL that could send the token anywhere but a bill download."""
    parsed = urlparse(pdf_url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != DOWNLOAD_HOST
        or parsed.port is not None
        or parsed.username is not None
        or parsed.password is not None
        or DOWNLOAD_PATH_PATTERN.fullmatch(parsed.path) is None
    ):
        raise EnerwaveError(
            f"Refusing to download {pdf_url!r}: the URL must be https on "
            f"{DOWNLOAD_HOST} with an /api/download/ path and no userinfo or port"
        )


def bill_filename(content_disposition: str | None) -> str:
    """Pick a safe output filename from a Content-Disposition header.

    The header names the invoice, while the download URL ends in a UUID that is the
    same for every bill of the account. Anything that is not a bare .pdf name falls
    back to bill.pdf, so a header can never steer the write outside the output
    directory.
    """
    if content_disposition is None:
        return "bill.pdf"
    match = re.search(r'filename\s*=\s*"([^"]+)"', content_disposition, re.IGNORECASE)
    if match is None:
        match = re.search(r"filename\s*=\s*([^;]+)", content_disposition, re.IGNORECASE)
    if match is None:
        return "bill.pdf"
    filename = Path(match.group(1).strip()).name
    if not filename.lower().endswith(".pdf"):
        return "bill.pdf"
    return filename


class EnerwaveClient:
    """A client that reuses a cached token and logs in again only when rejected."""

    def __init__(self) -> None:
        config = load_config()
        self._username = config["username"]
        self._password = config["password"]
        self._headers = build_headers(APP_TOKEN, APP_VERSION)
        self._session = requests.Session()
        token = load_token(self._username)
        if token is not None:
            self._headers["Authorization"] = f"Bearer {token}"

    def login(self) -> None:
        """Log in only when there is no token to reuse."""
        if "Authorization" not in self._headers:
            self._authenticate()

    def _authenticate(self) -> None:
        """Log in and persist the token for later runs."""
        url = f"{API_BASE_URL}/login"
        headers = {
            key: value for key, value in self._headers.items() if key != "Authorization"
        }
        response = self._session.post(
            url,
            headers=headers,
            data={"username": self._username, "password": self._password},
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        check_not_redirect(response, url)
        token = check_success(response.json())["token"]
        self._headers["Authorization"] = f"Bearer {token}"
        save_token(self._username, token)

    def _send(
        self, method: str, path: str, data: dict[str, Any] | None
    ) -> requests.Response:
        url = f"{API_BASE_URL}{path}"
        request = self._session.post if method == "POST" else self._session.get
        response = request(
            url,
            headers=self._headers,
            data=data,
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        check_not_redirect(response, url)
        return response

    def _request_json(
        self, method: str, path: str, data: dict[str, Any] | None = None
    ) -> Any:
        self.login()
        response = self._send(method, path, data)
        if response.status_code == 500:
            self._authenticate()
            response = self._send(method, path, data)
            return check_success(response.json())
        payload = response.json()
        if not payload["success"] and payload["errors"]["code"] == 505:
            self._authenticate()
            response = self._send(method, path, data)
            return check_success(response.json())
        return check_success(payload)

    def _post(self, path: str, data: dict[str, Any]) -> Any:
        return self._request_json("POST", path, data)

    def _get(self, path: str) -> Any:
        return self._request_json("GET", path)

    def profiles(self) -> list[dict[str, Any]]:
        """Return every profile of the account."""
        return self._get("/get-profiles")

    def meters(self, profile_id: int) -> list[dict[str, Any]]:
        """Return every meter of one profile."""
        return self._post("/meters/all", {"profile": profile_id})

    def bills(
        self, profile_id: int, meter_id: str, meter_type: str, year: int
    ) -> dict[str, Any]:
        """Return one year of bills for one meter."""
        return self._post(
            "/bills-per-year",
            {
                "profile": profile_id,
                "meter_id": meter_id,
                "meter_type": meter_type,
                "year": year,
            },
        )

    def _download(self, pdf_url: str) -> requests.Response:
        return requests.get(
            pdf_url,
            headers={
                "Authorization": self._headers["Authorization"],
                "X-app-token": APP_TOKEN,
            },
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )

    def download_bill(self, pdf_url: str) -> tuple[bytes, str | None]:
        """Download a bill PDF, logging in again when the server answers 404."""
        check_bill_url(pdf_url)
        self.login()
        response = self._download(pdf_url)
        if response.status_code == 404:
            self._authenticate()
            response = self._download(pdf_url)
        check_not_redirect(response, pdf_url)
        if response.status_code != 200:
            raise EnerwaveError(
                f"Bill download failed with HTTP {response.status_code}"
            )
        content_type = response.headers["Content-Type"].split(";")[0].strip()
        if content_type != "application/pdf":
            raise EnerwaveError(
                f"Bill download returned Content-Type {content_type!r}, not application/pdf"
            )
        return response.content, response.headers.get("Content-Disposition")


def load_profiles_with_meters(
    client: EnerwaveClient,
) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """Return every profile paired with its meters."""
    return [
        (profile, client.meters(profile["profile"])) for profile in client.profiles()
    ]


def resolve_year(year: int | None) -> int:
    """Return the requested year, defaulting to the current year."""
    if year is None:
        year = date.today().year
    if not 1000 <= year <= 9999:
        raise ValueError(f"year must be between 1000 and 9999, got {year}")
    return year


def describe_meters(meters: list[tuple[int, dict[str, Any]]]) -> str:
    return ", ".join(f"{meter['ID']} ({meter['Nickname']})" for _, meter in meters)


def choose_meter(
    client: EnerwaveClient, meter_id: str | None
) -> tuple[int, dict[str, Any]]:
    """Find the meter to use, or explain which meter ids the caller may pass."""
    meters = [
        (profile["profile"], meter)
        for profile, profile_meters in load_profiles_with_meters(client)
        for meter in profile_meters
    ]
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
    """Normalise one API invoice, including the PDF address with the profile."""
    return {
        "invoice_number": invoice["InvoiceNumber"],
        "type": invoice["InvoiceType"],
        "period_from": format_date(invoice["FromDate"]),
        "period_to": format_date(invoice["ToDate"]),
        "processing_date": format_date(invoice["ProcDate"]),
        "due_date": format_date(invoice["DueDate"]),
        "amount": parse_decimal(invoice["InvoiceAmnt"]),
        "total_amount": parse_decimal(invoice["TotalAmnt"]),
        "pdf_url": f"{invoice['Url']}?profile={profile_id}",
    }


def fetch_invoices(
    client: EnerwaveClient, year: int, meter_id: str | None
) -> tuple[float, list[dict[str, Any]]]:
    """Return the year balance and every normalised invoice for one meter."""
    profile_id, meter = choose_meter(client, meter_id)
    data = client.bills(profile_id, meter["ID"], meter["MeterType"], year)
    return data["balance"], [
        summarise_invoice(invoice, profile_id) for invoice in data.get("invoices") or []
    ]


def find_invoice(
    client: EnerwaveClient, invoice_number: str, year: int, meter_id: str | None
) -> dict[str, Any]:
    """Return one normalised invoice, or fail when it is not in that year."""
    _, invoices = fetch_invoices(client, year, meter_id)
    for invoice in invoices:
        if invoice["invoice_number"] == invoice_number:
            return invoice
    raise ValueError(f"Invoice {invoice_number!r} not found for {year}")
