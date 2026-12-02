# Synthetic document fixtures

Everything here is fictional. No real student, bank, or payment data belongs in this directory.
There are two sets that coexist: `a_edge_cases` (A's small documents) and `b_student_exchange` (B's documents 01–06).

| Path | Purpose |
|---|---|
| `demo_import.json` | Structured mock extraction for the tuition scenario (offline Mock). It is not extracted from the sample set PDFs. |
| `synthetic/*.pdf` | Set `a_edge_cases`: six small fictional PDFs written by A, generated deterministically by `build_synthetic_pdfs.py`. |
| `sample_set/*.pdf` | Set `b_student_exchange`: documents 01–06 from B (see "Provenance of sample_set"). Never regenerated here. |
| `sample_set/answer_key.json` | B's original answer key for the sample set. |
| `expected/*.json` | Expected extraction for each PDF, valid `ImportDraft` JSON. `sample_*.json` belong to the sample set. |
| `manifest.json` | Fixture identity: set, id, filename, MIME type, SHA-256, size, expected file, scenario. |

## Provenance of sample_set

- **Author:** B (LiPei). The six PDFs are fully fictional and every page carries a "SAMPLE" watermark.
- **Copied from:** branch `origin/backup-before-replace`, commit `dc92d07`, `data/mock_docs/pdf/01..06`, on 2026-12-01. Bytes are unmodified; the SHA-256 in the manifest matches the originals.
- **Permission:** B told A the files can be used here. That is a verbal confirmation relayed by A and is not yet recorded in writing by B. Ask B to confirm in the PR or in `DECISIONS.md`.
- **Expected files:** written by A from B's `answer_key.json` and the document text. They carry no evidence quotes, because the PDFs are compressed and the test cannot read their text.
- **Whole-set acceptance:** all six documents total USD 22,430 in five payments (2027-01-15 deposit 500, 2027-02-26 housing deposit 300, 2027-07-30 tuition 14,330, 2027-08-13 housing 3,650, 2027-10-15 housing 3,650). Tuition is 16,330 before the 2,000 grant in document 06.
- **Modeling rule:** document 03 already subtracts the 500 deposit, so its obligation is 16,330 and the deposit credit goes to `excluded`. The 2,000 grant sits in another file, so it also goes to `excluded` and the user links it at review.

## Scenarios

| File | What it checks |
|---|---|
| 01 tuition statement | Tuition 16,830, deposit 500 (a deduction), "potential" award 2,000 (not approved, so `excluded`). Net 16,330; 14,330 only after the user links an approved award. |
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

## Line endings

`.gitattributes` in this directory marks PDFs and images as binary. Without it, Windows
`core.autocrlf=true` rewrites the PDFs with CRLF on checkout and every SHA-256 in the manifest stops matching.
If the hash test fails after a fresh clone, delete `synthetic/*.pdf` and run `git checkout -- fixtures/documents/synthetic`.

## Checking a model against expected/

`check_extraction.py` sends the **text** of set `a_edge_cases` through the shared Gateway and compares the
result with `expected/*.json` (amounts, currencies, dates, item counts, nothing marked confirmed).
It is a dry run unless `BEDROCK_MODE=aws`. A real run needs a time slot agreed with D. PDF bytes cannot
go through the Gateway yet, so this does not test PDF reading. See the script's docstring for the
environment variables.

## Maintaining

```
python fixtures/documents/build_synthetic_pdfs.py   # rewrites PDFs and manifest hashes
python -m pytest tests/unit/test_document_fixtures.py
```

The test checks hashes, byte-for-byte reproducibility, schema validity, that each evidence quote appears
in its PDF, and the acceptance numbers. It makes no AWS call.
