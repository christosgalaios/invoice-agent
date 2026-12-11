"""Step 2: Azure OpenAI copies fields out of the text. Step 3: Python grounds them.

The model only reads and copies. The schema allows strings and nulls only, so
there is no field the model could put a computed number or a parsed date into.
"""
import json
import os
import re

from openai import AzureOpenAI, OpenAI

PROMPT_VERSION = "2026-12-11.1"
SCHEMA_VERSION = "1"

SYSTEM_PROMPT = """You copy fields out of a promotion invoice. You never calculate, total, convert, round, reformat, infer or correct anything.

Rules:
- Every value is a string copied character for character from the invoice text you are given, or null.
- If you are not sure, return null. Never guess.
- Amounts, units and rates: copy the number exactly as printed, with its thousands separators, and without the currency word or symbol.
- currency: the currency word or symbol printed on the invoice (for example "GBP" or "£"), or null if none is printed.
- issuer: the name of the business that issued the invoice, as printed at the top.
- invoice_number: the document's own number or reference, whatever label it is printed under.
- rate: the price per unit, only when the invoice prints it as a separate value next to the units and the amount. If a line shows only one money value, that value is the amount and rate is null. Never copy the same printed value into both rate and amount.
- One entry in lines per product line. Each line carries its own promotion name and start and end dates. If the invoice prints them once for a block of lines, copy the same printed strings onto every line in that block.
- When a period is printed as one string such as "A-B" or "running A to B", copy A into start and B into end, exactly as printed.
- vat_label: the label printed next to the VAT amount, exactly as printed (for example "VAT 20%").
- source_quote: the shortest exact piece of the invoice text that contains the line's product and amount.
- Do not add lines that are not on the invoice. Do not skip lines that are."""

_S = {"type": ["string", "null"]}
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["issuer", "invoice_number", "invoice_date", "currency", "net_total", "vat_label", "vat", "gross_total", "lines"],
    "properties": {
        "issuer": _S, "invoice_number": _S, "invoice_date": _S, "currency": _S,
        "net_total": _S, "vat_label": _S, "vat": _S, "gross_total": _S,
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["promotion", "start", "end", "product", "units", "rate", "amount", "source_quote"],
                "properties": {k: _S for k in ["promotion", "start", "end", "product", "units", "rate", "amount", "source_quote"]},
            },
        },
    },
}

HEADER_FIELDS = ["issuer", "invoice_number", "invoice_date", "currency", "net_total", "vat_label", "vat", "gross_total"]
LINE_FIELDS = ["promotion", "start", "end", "product", "units", "rate", "amount", "source_quote"]


# Pinned for a non-v1 endpoint when AZURE_OPENAI_API_VERSION is not set. It supports strict json_schema.
DEFAULT_API_VERSION = "2024-12-01-preview"


def deployment_name() -> str:
    """The root .env names it AZURE_OPENAI_DEPLOYMENT; the toolkit's generated .env names it
    AZURE_OPENAI_DEPLOYMENT_NAME. Accept either, prefer the first."""
    name = os.environ.get("AZURE_OPENAI_DEPLOYMENT") or os.environ.get("AZURE_OPENAI_DEPLOYMENT_NAME")
    if not name:
        raise KeyError("AZURE_OPENAI_DEPLOYMENT (or AZURE_OPENAI_DEPLOYMENT_NAME) is not set")
    return name


def make_client():
    """Reads AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY and, for a non-v1 endpoint,
    AZURE_OPENAI_API_VERSION (default DEFAULT_API_VERSION). Values are never logged.
    Returns (client, api_version)."""
    endpoint = os.environ["AZURE_OPENAI_ENDPOINT"]
    key = os.environ["AZURE_OPENAI_API_KEY"]
    if "/openai/v1" in endpoint:
        return OpenAI(base_url=endpoint, api_key=key), "v1"
    version = os.environ.get("AZURE_OPENAI_API_VERSION") or DEFAULT_API_VERSION
    return AzureOpenAI(azure_endpoint=endpoint, api_key=key, api_version=version), version


def call_model(client, deployment: str, text: str) -> tuple[dict, str]:
    """Return (parsed JSON, raw response text). Raises on API error or invalid JSON."""
    response = client.chat.completions.create(
        model=deployment,
        temperature=0,
        seed=0,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "Invoice text:\n<<<\n" + text + "\n>>>"},
        ],
        response_format={"type": "json_schema", "json_schema": {"name": "invoice", "strict": True, "schema": SCHEMA}},
    )
    choice = response.choices[0]
    raw = choice.message.content or ""
    if choice.finish_reason != "stop":
        raise ValueError(f"model output incomplete (finish_reason={choice.finish_reason})")
    return json.loads(raw), raw


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def ground(data: dict, text: str) -> list[str]:
    """Null every string that is not in the extraction artifact. Returns the failures.
    Only whitespace is normalised before comparing."""
    flat = squash(text)
    failures = []
    for field in HEADER_FIELDS:
        value = data.get(field)
        if value is not None and squash(value) not in flat:
            failures.append(f"{field} '{value}' is not in the PDF text; set to null")
            data[field] = None
    for index, line in enumerate(data.get("lines", []), start=1):
        for field in LINE_FIELDS:
            value = line.get(field)
            if value is not None and squash(value) not in flat:
                failures.append(f"line {index} {field} '{value}' is not in the PDF text; set to null")
                line[field] = None
    return failures
