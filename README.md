# enerwave

Look up your myEnerwave profiles, meters and energy bills, and download the invoice PDFs.

## Before you install

You need a myEnerwave account at [my.enerwave.gr](https://my.enerwave.gr). The plugin logs in with the same username and password that the myEnerwave app uses.

## Install

Tell Stavrobot to install https://github.com/stavrobot/plugin-enerwave

## Configuration

| Key | What it is for |
| --- | --- |
| `username` | Your myEnerwave account username. Required. |
| `password` | Your myEnerwave account password. Required. |
| `app_version` | The myEnerwave mobile app version to report. The default is `2.9.0`. Leave it unless the service says the app is out of date. |

The plugin saves its login token in `token.json` in the plugin directory and reuses it between runs. Delete that file to force a fresh login.

## Tools

- `list_meters` lists every profile on the account and each profile's meters, with the meter's nickname, formatted address and latest bill summary.
- `list_bills` lists one meter's bills for a year, with ISO dates, amounts in EUR and a PDF link for each invoice. Pass `meter_id` when the account has more than one meter.
- `download_bill` downloads the PDF of an invoice from a `pdf_url` returned by `list_bills` and saves it to the conversation's output directory.
