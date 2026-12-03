"""Check what a model extracts from the synthetic fixture TEXT against expected/*.json.

Why text and not PDF bytes: the shared Gateway (`AwsBedrockProvider`) currently rejects every
message block that is not plain text. PDF/image bytes need D's fixture provenance work first. This
script therefore sends the text of A's own synthetic documents (set `a_edge_cases`, whose text is
defined in build_synthetic_pdfs.py) through the Gateway with `synthetic=True`. It checks the prompt,
the JSON shape, and the extraction rules. It does not check PDF reading.

Safe by default: without BEDROCK_MODE=aws it only prints what it would send (dry run).

Real run (only inside a time slot agreed with D; one process owns the Gateway, team limit 1 RPS):

    $env:BEDROCK_MODE = "aws"
    $env:BEDROCK_SINGLE_GATEWAY_OWNER = "true"
    $env:AWS_PROFILE = "<your profile>"
    $env:AWS_REGION = "us-west-2"
    $env:BEDROCK_MODEL_ID = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    python fixtures/documents/check_extraction.py                 # one document (the smallest)
    python fixtures/documents/check_extraction.py --id demo-03-housing-invoice
    python fixtures/documents/check_extraction.py --all           # every a_edge_cases document, paced by the Gateway
    python fixtures/documents/check_extraction.py --demo          # the six a_demo documents
    python fixtures/documents/check_extraction.py --id demo-11-study-tour-statement

Credentials come only from the AWS SDK credential chain. Nothing here reads or prints them.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))

DEFAULT_ID = "demo-04-stipend-letter"


def _load_generator():
    spec = importlib.util.spec_from_file_location("build_synthetic_pdfs", HERE / "build_synthetic_pdfs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _amount(value: str) -> str:
    """Compare amounts by value: "1500.00" and "1500" are the same amount."""
    return format(Decimal(value).normalize(), "f")


def normalize(draft: dict) -> dict:
    """Fields that must match. Ids, wording of reasons and evidence quotes are ignored."""
    return {
        "obligations": Counter(
            (
                o["currency"], _amount(o["gross_amount"]), o["due_date"],
                tuple(sorted((o.get("recipient_details") or {}).items())),  # {} when not stated
            )
            for o in draft.get("proposed_obligations", [])
        ),
        "deductions": Counter(
            (d["currency"], _amount(d["amount"])) for d in draft.get("deductions", [])
        ),
        "incomes": Counter(
            (i["currency"], _amount(i["amount"])) for i in draft.get("incomes", [])
        ),
        "all_pending": all(d.get("effective_status", "pending_review") == "pending_review"
                           for d in draft.get("deductions", []))
        and all(i.get("status", "pending_review") == "pending_review" for i in draft.get("incomes", [])),
    }


def compare(expected: dict, actual: dict) -> list[str]:
    want, got = normalize(expected), normalize(actual)
    problems = []
    for key in ("obligations", "deductions", "incomes"):
        if want[key] != got[key]:
            problems.append(f"{key}: expected {sorted(want[key].elements())}, got {sorted(got[key].elements())}")
    if not got["all_pending"]:
        problems.append("a deduction or income was marked confirmed; the model must leave it pending_review")
    return problems


def _load_demo_generator():
    spec = importlib.util.spec_from_file_location("build_demo_pdfs", HERE / "build_demo_pdfs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Sets whose text this script can rebuild without reading the PDF.
TEXT_SETS = ("a_edge_cases", "a_demo")


def _document_text(generator, entry) -> str:
    if entry["set"] == "a_demo":
        return _load_demo_generator().document_text(entry["filename"])
    return "\n".join(generator.DOCUMENTS[entry["filename"]])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--id", help=f"manifest id (default {DEFAULT_ID})")
    parser.add_argument("--all", action="store_true", help="run every document in set a_edge_cases")
    parser.add_argument("--demo", action="store_true", help="run every document in set a_demo (6 requests)")
    parser.add_argument("--show", action="store_true", help="print the model's JSON")
    args = parser.parse_args()

    manifest = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
    entries = [e for e in manifest["documents"] if e["set"] in TEXT_SETS]
    if args.demo:
        entries = [e for e in entries if e["set"] == "a_demo"]
    elif args.all:
        entries = [e for e in entries if e["set"] == "a_edge_cases"]
    else:
        wanted = args.id or DEFAULT_ID
        entries = [e for e in entries if e["id"] == wanted]
        if not entries:
            print(f"Unknown or unsupported id: {wanted}. Only sets {', '.join(TEXT_SETS)} can be sent as text.")
            return 2

    from app.integrations.bedrock.client import get_bedrock_gateway
    from app.integrations.bedrock.schemas import BedrockGatewayError, BedrockRequest
    from app.modules.documents.extractor import (
        _PROMPT,
        DocumentExtractionOutputError,
        _clean_model_payload,
        _parse_json_payload,
    )
    from app.modules.documents.schemas import ImportDraft

    generator = _load_generator()
    prompt = _PROMPT.format(schema=json.dumps(ImportDraft.model_json_schema(), ensure_ascii=True))
    live = os.getenv("BEDROCK_MODE", "mock").strip().lower() == "aws"
    print(f"mode={'aws' if live else 'dry run (set BEDROCK_MODE=aws to call the model)'} "
          f"model={os.getenv('BEDROCK_MODEL_ID', '-')} region={os.getenv('AWS_REGION', '-')} "
          f"profile={os.getenv('AWS_PROFILE', '-')}")
    if live:
        # The Gateway reads AWS_REGION, but botocore (and the `aws login` credential refresh) only
        # reads AWS_DEFAULT_REGION or the profile. Without it: NoRegionError, reported as
        # "Bedrock transport unavailable".
        if os.getenv("AWS_REGION") and not os.getenv("AWS_DEFAULT_REGION"):
            os.environ["AWS_DEFAULT_REGION"] = os.environ["AWS_REGION"]
        # Local check only (no AWS request): the Gateway reports every missing-credential case as
        # the vague "Bedrock transport unavailable".
        import boto3

        try:
            found = boto3.Session(profile_name=os.getenv("AWS_PROFILE") or None).get_credentials()
        except Exception as error:  # noqa: BLE001 diagnostic only
            print(f"[STOP] Cannot load credentials: {type(error).__name__}: {str(error)[:200]}")
            return 2
        if found is None:
            print("[STOP] No AWS credentials found. Set $env:AWS_PROFILE to your profile name "
                  "(and run `aws login --profile <name>` if the login expired).")
            return 2

    failures = 0
    for entry in entries:
        text = _document_text(generator, entry)
        if not live:
            print(f"[dry] {entry['id']}: would send {len(prompt) + len(text)} characters as 2 text blocks")
            continue
        request = BedrockRequest(
            messages=[{"role": "user", "content": [{"text": prompt}, {"text": "Document text:\n" + text}]}],
            inference_config={"temperature": 0.0, "maxTokens": 4096},
            synthetic=True,
        )
        raw = ""
        try:
            response = get_bedrock_gateway().invoke(request, timeout=60)
            blocks = response.output["output"]["message"]["content"]
            raw = "\n".join(b["text"] for b in blocks if "text" in b)
            payload = _clean_model_payload(_parse_json_payload(raw))  # same steps as the real extractor
            ImportDraft.model_validate(payload)
        except (BedrockGatewayError, DocumentExtractionOutputError, KeyError, ValueError) as error:
            print(f"[FAIL] {entry['id']}: {type(error).__name__}: {error}")
            cause = error.__cause__ or error.__context__  # the Gateway hides it with `from None`
            if cause is not None:
                print(f"   underlying: {type(cause).__module__}.{type(cause).__name__}: {str(cause)[:200]}")
            if raw:  # synthetic document, safe to show; helps tell fences/prose/truncation apart
                print(f"   model output ({len(raw)} chars), first 400:\n   " + raw[:400].replace("\n", "\n   "))
                print("   ...last 150: " + raw[-150:].replace("\n", " "))
            failures += 1
            continue
        expected = json.loads((HERE / entry["expected"]).read_text(encoding="utf-8"))
        problems = compare(expected, payload)
        print(f"[{'PASS' if not problems else 'DIFF'}] {entry['id']}")
        for problem in problems:
            print("   - " + problem)
        failures += bool(problems)
        if args.show:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
