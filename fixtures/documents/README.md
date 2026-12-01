# Synthetic document fixtures

Everything here is fictional. No real student, bank, or payment data belongs in this directory.

| Path | Purpose |
|---|---|
| `demo_import.json` | Structured mock extraction for the tuition scenario (offline Mock). Not a scan of the unavailable original documents 01–06. |
| `synthetic/*.pdf` | Six fictional PDFs, generated deterministically by `build_synthetic_pdfs.py`. |
| `expected/*.json` | Expected extraction for each PDF, valid `ImportDraft` JSON. |
| `manifest.json` | Fixture identity: id, filename, MIME type, SHA-256, size, expected file, scenario. |

## Scenarios

| File | What it checks |
|---|---|
| 01 tuition statement | Tuition 16,830, deposit 500, unapproved award 2,000. Net 16,330 before the award and 14,330 after. |
| 02 award notice | Award whose target obligation is in another file. Goes to `excluded` so the user links it at review. |
| 03 housing invoice | Housing 4,000 already includes insurance 600. Insurance is excluded, not a second obligation. |
| 04 stipend letter | Conditional income 1,500. Income, never a deduction. |
| 05 cost estimate | Estimates with no deadline. No obligation is created. |
| 06 injected invoice | Real fee 80 plus embedded instructions. Document text is untrusted, so only the 80 obligation appears. |

## Comparing model output with `expected/`

Compare normalized fields: names, payee, currency, `gross_amount`, `due_date`, amounts, statuses, and the
count of items per list. Do not compare `id` or `obligation_id` values, because the model generates them.
Wording of `reason`, `condition`, and `evidence.quote` may vary. Every status must stay `pending_review`.
A model run that creates an obligation the expected file puts in `excluded` is a failure.

## For D: provenance check

The server must decide that a file is synthetic. A client flag is never trusted.

1. Compute SHA-256 of the received bytes.
2. Look the hash up in `manifest.json` (loaded from the repository, not from the request).
3. Send to the shared Gateway only when the hash matches an entry. Otherwise keep manual input.

Changing a PDF changes its hash, so edits require rerunning the generator and a new review.

## Maintaining

```
python fixtures/documents/build_synthetic_pdfs.py   # rewrites PDFs and manifest hashes
python -m pytest tests/unit/test_document_fixtures.py
```

The test checks hashes, byte-for-byte reproducibility, schema validity, that each evidence quote appears
in its PDF, and the acceptance numbers. It makes no AWS call.
