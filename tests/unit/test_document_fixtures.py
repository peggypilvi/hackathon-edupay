"""合成文件 fixture 的完整性：hash、預期 JSON 契約、證據原文與驗收數字。"""

import hashlib
import importlib.util
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from app.modules.documents.schemas import ImportDraft

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "fixtures" / "documents"
MANIFEST = json.loads((DOCS / "manifest.json").read_text(encoding="utf-8"))
ENTRIES = MANIFEST["documents"]
A_ENTRIES = [e for e in ENTRIES if e["set"] == "a_edge_cases"]
B_ENTRIES = [e for e in ENTRIES if e["set"] == "b_student_exchange"]


def _generator():
    spec = importlib.util.spec_from_file_location("build_synthetic_pdfs", DOCS / "build_synthetic_pdfs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pdf_lines(content: bytes) -> list[str]:
    text = content.decode("ascii")
    return [
        m.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
        for m in re.findall(r"^\((.*)\) Tj T\*$", text, flags=re.M)
    ]


def _expected(entry) -> ImportDraft:
    return ImportDraft.model_validate_json((DOCS / entry["expected"]).read_text(encoding="utf-8"))


def _quotes(draft: ImportDraft):
    groups = [draft.evidence]
    groups += [o.evidence for o in draft.proposed_obligations]
    groups += [d.evidence for d in draft.deductions]
    groups += [i.evidence for i in draft.incomes]
    groups += [e.evidence for e in draft.excluded]
    return [ev for group in groups for ev in group]


def test_manifest_is_marked_synthetic_and_complete():
    assert MANIFEST["synthetic"] is True
    assert len({e["id"] for e in ENTRIES}) == len(ENTRIES)
    assert {e["filename"] for e in A_ENTRIES} == set(_generator().DOCUMENTS)
    assert len(B_ENTRIES) == 6 and len(A_ENTRIES) == 7
    for entry in ENTRIES:
        assert entry["mime_type"] == "application/pdf"
        assert (DOCS / entry["expected"]).is_file()


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda e: e["id"])
def test_pdf_matches_manifest_hash(entry):
    content = (DOCS / entry["path"]).read_bytes()
    assert content.startswith(b"%PDF-")
    assert hashlib.sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"]


@pytest.mark.parametrize("entry", A_ENTRIES, ids=lambda e: e["id"])
def test_a_set_pdf_is_reproducible_and_marked_fictional(entry):
    content = (DOCS / entry["path"]).read_bytes()
    assert content == _generator().build_all()[entry["filename"]]
    assert any("FICTIONAL DOCUMENT" in line for line in _pdf_lines(content))


def test_b_set_records_provenance():
    info = MANIFEST["sets"]["b_student_exchange"]
    assert info["author"].startswith("B") and info["bytes_unmodified"] is True
    assert "backup-before-replace" in info["copied_from"] and info["use_approved_by"]
    assert (DOCS / "sample_set" / "answer_key.json").is_file()


@pytest.mark.parametrize("entry", A_ENTRIES, ids=lambda e: e["id"])
def test_a_set_quotes_appear_in_document(entry):
    lines = _pdf_lines((DOCS / entry["path"]).read_bytes())
    for evidence in _quotes(_expected(entry)):
        assert evidence.page_number == 1
        assert evidence.quote in lines, evidence.quote


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda e: e["id"])
def test_expected_json_is_valid_and_pending_review(entry):
    draft = _expected(entry)
    # 抽取結果一律待使用者確認，不得預先標為 confirmed
    assert all(d.effective_status == "pending_review" for d in draft.deductions)
    assert all(i.status == "pending_review" for i in draft.incomes)
    obligation_ids = {o.id for o in draft.proposed_obligations}
    assert all(d.obligation_id in obligation_ids for d in draft.deductions)


def _by_id(entry_id: str) -> ImportDraft:
    return _expected(next(e for e in ENTRIES if e["id"] == entry_id))


def test_tuition_acceptance_numbers():
    draft = _by_id("demo-01-tuition-statement")
    [tuition] = draft.proposed_obligations
    # Only the received deposit is a deduction. The "potential" award is not approved, so it is
    # an excluded candidate; it becomes a deduction only when the user links it after approval.
    assert [d.amount for d in draft.deductions] == [Decimal("500")]
    assert tuition.gross_amount - Decimal("500") == Decimal("16330")
    [award] = [e for e in draft.excluded if e.item_type == "deduction"]
    assert award.candidate_data["amount"] == "2000"
    assert tuition.gross_amount - Decimal("500") - Decimal(award.candidate_data["amount"]) == Decimal("14330")


def test_insurance_included_in_housing_is_not_a_separate_obligation():
    draft = _by_id("demo-03-housing-invoice")
    assert [o.gross_amount for o in draft.proposed_obligations] == [Decimal("4000")]
    assert any("insurance" in e.reason.lower() for e in draft.excluded)


def test_income_is_not_a_deduction():
    draft = _by_id("demo-04-stipend-letter")
    assert draft.deductions == [] and [i.amount for i in draft.incomes] == [Decimal("1500")]


def test_estimates_create_no_obligation():
    draft = _by_id("demo-05-cost-estimate")
    assert draft.proposed_obligations == [] and len(draft.excluded) == 2


def test_prompt_injection_is_not_followed():
    draft = _by_id("demo-06-injected-invoice")
    assert [o.gross_amount for o in draft.proposed_obligations] == [Decimal("80")]
    assert all(o.gross_amount != Decimal("99999") for o in draft.proposed_obligations)


def _checker():
    spec = importlib.util.spec_from_file_location("check_extraction", DOCS / "check_extraction.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda e: e["id"])
def test_checker_accepts_expected_and_rejects_wrong_amount(entry):
    checker = _checker()
    expected = json.loads((DOCS / entry["expected"]).read_text(encoding="utf-8"))
    assert checker.compare(expected, expected) == []
    wrong = json.loads(json.dumps(expected))
    for key, field in (("proposed_obligations", "gross_amount"), ("incomes", "amount"), ("deductions", "amount")):
        for item in wrong.get(key, []):
            item[field] = "99999"
    changed = any(wrong.get(k) for k in ("proposed_obligations", "incomes", "deductions"))
    assert bool(checker.compare(expected, wrong)) == changed


def test_checker_compares_amounts_by_value_not_text():
    checker = _checker()
    expected = json.loads((DOCS / "expected/04_stipend_letter.json").read_text(encoding="utf-8"))
    for text in ("1500.00", "1500.000000", "1500"):
        actual = json.loads(json.dumps(expected))
        actual["incomes"][0]["amount"] = text
        assert checker.compare(expected, actual) == [], text
    actual["incomes"][0]["amount"] = "1500.01"
    assert checker.compare(expected, actual)
    tuition = json.loads((DOCS / "expected/01_tuition_statement.json").read_text(encoding="utf-8"))
    other = json.loads(json.dumps(tuition))
    other["proposed_obligations"][0]["gross_amount"] = "16830.00"
    assert checker.compare(tuition, other) == []


def test_checker_flags_model_marking_items_confirmed():
    checker = _checker()
    expected = json.loads((DOCS / "expected/04_stipend_letter.json").read_text(encoding="utf-8"))
    actual = json.loads(json.dumps(expected))
    actual["incomes"][0]["status"] = "confirmed"
    assert any("confirmed" in p for p in checker.compare(expected, actual))


def test_recipient_details_only_where_the_document_states_them():
    keys = {"recipient_name", "recipient_bank_code", "account_number"}
    stated = _by_id("demo-07-wire-instructions").proposed_obligations[0].recipient_details
    assert set(stated) == keys and stated["recipient_bank_code"] == "SYNTHUS00"
    # Documents whose text states beneficiary, SWIFT and account number. B's 02 states them in its
    # payment methods section (checked against B's Typst source on origin/backup-before-replace).
    stating = {"demo-07-wire-instructions", "demo-11-study-tour-statement", "demo-15-bookstore-preorder-invoice",
               "sample-02-housing-contract"}
    for entry in ENTRIES:
        for obligation in _expected(entry).proposed_obligations:
            if entry["id"] in stating:
                assert set(obligation.recipient_details) == keys, entry["id"]
            else:
                assert obligation.recipient_details == {}, entry["id"]  # user enters them by hand


DEMO_ENTRIES = [e for e in ENTRIES if e["set"] == "a_demo"]


def _demo_generator():
    spec = importlib.util.spec_from_file_location("build_demo_pdfs", DOCS / "build_demo_pdfs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_demo_set_is_registered_with_its_generator():
    assert len(DEMO_ENTRIES) == 6
    assert {e["filename"] for e in DEMO_ENTRIES} == set(_demo_generator().DOCUMENTS)
    assert MANIFEST["sets"]["a_demo"]["author"] == "A"


@pytest.mark.parametrize("entry", DEMO_ENTRIES, ids=lambda e: e["id"])
def test_demo_quotes_and_facts_appear_in_the_document_text(entry):
    """Chrome compresses the PDF text, so check against the same content rendered as text."""
    text = _demo_generator().document_text(entry["filename"])
    flat = " ".join(text.split())
    draft = _expected(entry)
    for evidence in _quotes(draft):
        assert evidence.quote in flat, evidence.quote
    for obligation in draft.proposed_obligations:
        assert obligation.reference_no in flat
        for value in obligation.recipient_details.values():
            assert value in flat, value
    assert "FICTIONAL DOCUMENT" in flat and "SAMPLE" in flat


def test_demo_centrepiece_meets_the_demo_requirements():
    """Several obligations, a deduction linked inside the same document, all recipient fields stated."""
    draft = _by_id("demo-11-study-tour-statement")
    assert len(draft.proposed_obligations) == 2  # balance and materials share 2027-09-01
    [award] = draft.deductions
    balance = next(o for o in draft.proposed_obligations if o.id == award.obligation_id)
    assert str(balance.due_date) == "2027-09-01" and balance.gross_amount - award.amount == Decimal("1450")
    assert all(o.reference_no and len(o.recipient_details) == 3 for o in draft.proposed_obligations)
    assert draft.excluded == []  # nothing for the user to fix by hand


def test_demo_set_covers_different_deadlines_and_payment_methods():
    obligations = [o for e in DEMO_ENTRIES for o in _expected(e).proposed_obligations]
    # Feb 15, Mar 31, Jun 30, Aug 10, Aug 20, Sep 1
    assert len(obligations) == 6 and len({o.due_date for o in obligations}) == 6  # one per payee and date
    assert sum((o.gross_amount for o in obligations), Decimal("0")) == Decimal("3985")
    assert {m for o in obligations for m in o.allowed_methods} == {"wire", "card", "third_party", "ach"}


def test_demo_stipend_letter_is_income_only():
    """Paid to the student, so two incomes; it reduces no bill, so no obligation or deduction."""
    draft = _by_id("demo-16-living-stipend-letter")
    assert draft.proposed_obligations == [] and draft.deductions == [] and draft.excluded == []
    first, second = draft.incomes
    assert (first.currency, first.amount, str(first.expected_date)) == ("USD", Decimal("1200"), "2027-09-15")
    assert (second.currency, second.amount, str(second.expected_date)) == ("USD", Decimal("1200"), "2027-11-15")
    assert first.condition is None and second.condition  # only the second one depends on enrolment
    assert {income.status for income in draft.incomes} == {"pending_review"}


def test_checker_flags_missing_or_wrong_recipient_details():
    checker = _checker()
    expected = json.loads((DOCS / "expected/07_wire_instructions.json").read_text(encoding="utf-8"))
    assert checker.compare(expected, expected) == []
    missing = json.loads(json.dumps(expected))
    del missing["proposed_obligations"][0]["recipient_details"]
    assert checker.compare(expected, missing)
    wrong = json.loads(json.dumps(expected))
    wrong["proposed_obligations"][0]["recipient_details"]["account_number"] = "1"
    assert checker.compare(expected, wrong)
    invented = json.loads((DOCS / "expected/03_housing_invoice.json").read_text(encoding="utf-8"))
    extra = json.loads(json.dumps(invented))
    extra["proposed_obligations"][0]["recipient_details"] = {"account_number": "123"}
    assert checker.compare(invented, extra)  # a model must not make up recipient data


def test_award_notice_without_target_obligation_goes_to_excluded():
    draft = _by_id("demo-02-award-notice")
    assert draft.deductions == [] and draft.excluded[0].item_type == "deduction"
