# myEnerwave API specification

This is the backend of the myEnerwave mobile app. The API is not public, and the provider can change it at any time. This document matches app version 2.9.0 (build 116) on 2026-12-09.

The example values in this document are invented.

## Base URL and constants

| Constant | Value | Use |
| --- | --- | --- |
| Base URL | `https://my.enerwave.gr/api` | Every path in this document comes after it. |
| App token | `ccy1C0VaH4WKYns4DTipdKXu45FN6Zc3iGlF334` | The header `X-app-token`. |
| App version | `2.9.0` | The header `X-version`. |
| Localization | `en` or `el` | The header `X-localization`. |

The app token and the app version belong to one app version. When the server rejects one of them (error code 620 or 229), use the values of the current app version.

Example of a full address: `https://my.enerwave.gr/api/login`.

## Requests

`login`, `meters/all` and `bills-per-year` take POST. `get-profiles` and `has-pin` take GET. The bill PDF is a GET to the address of the bill.

A POST body is form encoded. Send it with `Content-Type: application/x-www-form-urlencoded`. A GET body is empty.

Every response is JSON, except the bill PDF.

### Headers

Send these headers on every call that answers with JSON:

| Header | Value | Notes |
| --- | --- | --- |
| `X-app-token` | The app token | A missing or wrong app token gives error code 620. |
| `X-platform` | `android` | |
| `X-version` | `2.9.0` | A missing version gives error code 229. |
| `X-localization` | `en` or `el` | |
| `Accept` | `application/json` | |
| `Content-Type` | `application/x-www-form-urlencoded` | Send it on every call, also on a GET call with an empty body. |
| `Authorization` | `Bearer <token>` | On every call after the login. Do not send it on `login`. |

The bill PDF call takes only two headers. See [Bill PDF](#bill-pdf).

## Responses

### Success

A successful call answers with HTTP 200 and this JSON object:

```json
{
  "success": true,
  "data": {}
}
```

`data` holds an object or an array. The type depends on the endpoint.

### Errors

Check the `success` field of every JSON response before you read `data`. The error codes 211, 229 and 620 come with HTTP 200.

```json
{
  "success": false,
  "errors": {
    "code": 229,
    "message": "Example message"
  }
}
```

An error response has no `data` field. The code and the message are in the `errors` object.

| Code | HTTP status | Trigger |
| --- | --- | --- |
| 211 | 200 | Validation error. Example: `login` without the `username` field. |
| 229 | 200 | `X-version` is missing. The message says that the app must be updated. |
| 505 | 500 | Unknown route or server error. `get-profiles` and `has-pin` also answer 505 without the login token. |
| 620 | 200 | The app token is missing or wrong. |

## Authentication

### Login

Send POST to `/login`, with the headers above and without `Authorization`. The body holds two form fields:

| Field | Content |
| --- | --- |
| `username` | The user name of the account. |
| `password` | The password of the account. |

Do not retry a failed login in a loop. The reaction of the server to repeated failed logins is not known.

The response holds `data` with four fields:

| Field | Type | Content |
| --- | --- | --- |
| `token` | string | The token for the `Authorization` header. |
| `username` | string | The user name of the account. |
| `otpPeriod` | integer | The number of days between two one time password prompts. |
| `mfaΕnabled` | boolean | A flag that controls the one time password step in the app. With `false`, the app decides from its state on the device. With `true`, the app goes on without the step. |

Example:

```json
{
  "success": true,
  "data": {
    "token": "EW_TOKEN",
    "username": "example.person@example.com",
    "otpPeriod": 90,
    "mfaΕnabled": false
  }
}
```

The fourth character of the key `mfaΕnabled` is the Greek capital epsilon (Unicode U+0395). A key with the Latin capital E does not match it. Copy the key character by character. Do not depend on this field.

The same endpoint has two more forms: `username` with `pin`, for the personal identification number of the account, and `username` with `pin=social`, for a social account. These two forms are not documented here.

### Token

Send `data.token` on every call after the login as `Authorization: Bearer <token>`.

The lifetime of the token is not known. Log in again at the start of each run. Do not store the token for later days.

The app can show a one time password step after the login. The other endpoints accept the token from the login without that step. Whether the server enforces the step on other accounts or at other times is not known.

### PIN status

Send GET to `/has-pin`, with `Authorization`. The body is empty.

`data` holds one field:

| Field | Type | Content |
| --- | --- | --- |
| `hasPin` | boolean | Whether the account has a personal identification number set. |

Example:

```json
{
  "success": true,
  "data": {
    "hasPin": false
  }
}
```

## Profiles

Send GET to `/get-profiles`, with `Authorization`. The body is empty.

`data` holds an array with one object per profile:

| Field | Type | Content |
| --- | --- | --- |
| `tin` | string | The tax number of the profile. It holds digits. |
| `profile` | integer | The profile id. |
| `fullname` | string | The full name of the profile. |
| `email` | string | The email address of the profile. |
| `meters_count` | integer | The number of meters of the profile. |
| `master` | integer | The meaning is not documented. |
| `image` | string | The address of the profile picture. |

The default profile is the first element of the array. Its id is `data[0].profile`.

Example:

```json
{
  "success": true,
  "data": [
    {
      "tin": "000000000",
      "profile": 400001,
      "fullname": "Example Person",
      "email": "example.person@example.com",
      "meters_count": 1,
      "master": 1,
      "image": "https://my.enerwave.gr/images/icons/profile-example.png"
    }
  ]
}
```

## Meters

Send POST to `/meters/all`. The body holds one form field:

| Field | Content |
| --- | --- |
| `profile` | The profile id. |

`data` holds an array with one object per meter. Each meter object has about 95 keys. These keys matter for the bills:

| Field | Type | Content |
| --- | --- | --- |
| `ID` | string | The id of the meter. It is the `meter_id` for `/bills-per-year`. |
| `MeterType` | string | The type of the meter. It is the `meter_type` for `/bills-per-year`. |
| `Nickname` | string | The name of the meter. The key `HasNickname` says whether the user set a name. |
| `FormattedPhysicalAddress` | string | The address of the meter, ready to show. |
| `BillingAddress` | object | The billing address, with the keys `Country`, `ID`, `PostalCode`, `Street`, `StreetNumber`, `Region` and `Prefecture`. |
| `PhysicalAddress` | object | The address of the meter, with the same keys as `BillingAddress`. |
| `LastInvoiceInfo` | object | A summary of the latest bill, with the keys `due_date`, `balance`, `balance_float`, `balance_color` and `api_balance`. |

The other keys of a meter object are `MeterFullCode`, `CustomerID`, `IsNight`, `Telemetering`, `PackSubCatCode` and `AdditionalMeterSerial`. Their meaning is not documented.

The default meter is the first element of the array. Use `data[0].ID` as `meter_id` and `data[0].MeterType` as `meter_type`.

Example, with fewer keys than a real answer holds:

```json
{
  "success": true,
  "data": [
    {
      "ID": "00000000-0000-0000-0000-000000000001",
      "MeterType": "EW_METER_TYPE",
      "MeterFullCode": "00000000000",
      "Nickname": "Example home",
      "CustomerID": "00000000-0000-0000-0000-000000000002",
      "IsNight": 0,
      "Telemetering": false,
      "PackSubCatCode": "00",
      "AdditionalMeterSerial": "",
      "FormattedPhysicalAddress": "Example Street 1, 00000 Example City",
      "BillingAddress": {
        "Country": "",
        "ID": "EXAMPLE000000000000",
        "PostalCode": "00000",
        "Street": "Example Street",
        "StreetNumber": "1",
        "Region": "Example City",
        "Prefecture": "Example Prefecture"
      },
      "PhysicalAddress": {
        "Country": "Example Country",
        "ID": "EXAMPLE000000000000",
        "PostalCode": "00000",
        "Street": "Example Street",
        "StreetNumber": "1",
        "Region": "Example City",
        "Prefecture": "Example Prefecture"
      },
      "LastInvoiceInfo": {
        "due_date": "26/02/2024",
        "balance": "84,20",
        "balance_float": 84.2,
        "balance_color": "#000000",
        "api_balance": "84,20 €"
      }
    }
  ]
}
```

## Bills

Send POST to `/bills-per-year`. The body holds four form fields:

| Field | Content |
| --- | --- |
| `profile` | The profile id. |
| `meter_id` | The id of the meter. |
| `meter_type` | The type of the meter. |
| `year` | The year as four digits, for example `2024`. |

`data` holds an object with two keys:

| Field | Type | Content |
| --- | --- | --- |
| `balance` | number | The balance, as a JSON number with a dot as the decimal separator. |
| `invoices` | array | One object per bill. |

Each object in `invoices` holds these fields:

| Field | Type | Content |
| --- | --- | --- |
| `InvoiceNumber` | string | The number of the bill. It holds letters and digits. |
| `InvoiceType` | string | The type of the bill. A known value is `Clearing`. |
| `FromDate` | string | The first day of the billing period. |
| `ToDate` | string | The last day of the billing period. |
| `ProcDate` | string | A date of the bill. Its meaning is not documented. |
| `DueDate` | string | The payment due date. |
| `InvoiceAmnt` | string | The amount of the bill. |
| `TotalAmnt` | string | The total amount. |
| `Url` | string | The address of the bill PDF. |

Dates have the form `DD/MM/YYYY` with leading zeros. Example: `04/01/2024` is 4 January 2024.

Amounts are strings with a comma as the decimal separator. They end with the currency symbol, with a space before it. Example: `84,20 €`.

Handle an empty `invoices` array and a missing `invoices` key as a year without bills.

Example:

```json
{
  "success": true,
  "data": {
    "balance": 84.2,
    "invoices": [
      {
        "InvoiceNumber": "EX00000000001",
        "InvoiceType": "Clearing",
        "FromDate": "04/01/2024",
        "ToDate": "02/02/2024",
        "ProcDate": "05/02/2024",
        "DueDate": "26/02/2024",
        "InvoiceAmnt": "84,20 €",
        "TotalAmnt": "84,20 €",
        "Url": "https://my.enerwave.gr/api/download/000000000/00000000/00000000-0000-0000-0000-000000000003"
      }
    ]
  }
}
```

## Bill PDF

Send GET to the `Url` of a bill, with the query parameter `profile`:

```text
<Url>?profile=<profile id>
```

`Url` is an absolute address under `https://my.enerwave.gr/api/download/`. Use the address from the response unchanged.

Send only these two headers on this call:

| Header | Value |
| --- | --- |
| `Authorization` | `Bearer <token>` |
| `X-app-token` | The app token |

Standard headers that an HTTP client adds on its own, such as `User-Agent`, cause no problem.

A successful call answers with HTTP 200 and `Content-Type: application/pdf`. The body is the PDF file. Without `Authorization`, the server answers with HTTP 404 and an HTML page.

Send the token only to addresses that start with `https://my.enerwave.gr/api/download/`.

## Call order

1. `POST /login` gives the token.
2. `GET /get-profiles` gives the profile id.
3. `POST /meters/all` gives the meter id and the meter type.
4. `POST /bills-per-year` gives the bills, with the `Url` of each bill PDF.
5. `GET <Url>?profile=<profile id>` gives the PDF.

## Not covered

Payments, consumption data, the one time password endpoints and the web portal are not part of this document.
