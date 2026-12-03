"""Build the demo document set `a_demo` (fictional bills and a stipend letter for an exchange student) as PDFs via Chrome.

    python fixtures/documents/build_demo_pdfs.py            # writes demo_set/*.pdf and updates manifest.json
    python fixtures/documents/build_demo_pdfs.py --only 16_living_stipend_letter.pdf   # one new document
    EDUPAY_CHROME=/path/to/chrome python fixtures/documents/build_demo_pdfs.py

Chrome embeds a creation time, so every run produces different bytes and new SHA-256 values in the
manifest. Build once, commit the PDFs, and do not rebuild them unless the documents must change
(the server-side allowlist is keyed by the hash). Use `--only` when adding a document, so the
existing PDFs and their manifest entries stay as they are. `document_text()` gives the same content as plain
text for `check_extraction.py`, which can only send text to the Gateway.

Everything here is fictional: people, institutions, banks, SWIFT codes and account numbers.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "demo_set"
STUDENT = "Yi-An Lin"
STUDENT_ID = "C2780415"

CSS = """
@page { size: Letter; margin: 16mm 16mm 18mm; }
* { box-sizing: border-box; }
body { margin: 0; font: 10.5pt/1.45 Arial, Helvetica, sans-serif; color: #1d2433; }
.watermark { position: fixed; top: 38%; left: 8%; transform: rotate(-28deg); font-size: 72pt; font-weight: 700;
  color: rgba(179, 0, 14, .07); letter-spacing: .2em; z-index: -1; }
header { display: flex; justify-content: space-between; align-items: flex-start; padding-bottom: 10px;
  border-bottom: 3px solid var(--brand); margin-bottom: 14px; }
.org { font-size: 15pt; font-weight: 700; color: var(--brand); }
.org small { display: block; font-size: 9pt; font-weight: 400; color: #556; }
.doc-title { text-align: right; font-size: 13pt; font-weight: 700; }
.doc-title small { display: block; font-size: 9pt; font-weight: 400; color: #556; }
.meta { display: grid; grid-template-columns: 1fr 1fr; gap: 4px 24px; margin: 0 0 14px; font-size: 9.5pt; }
.meta b { color: #445; font-weight: 600; }
h2 { margin: 16px 0 6px; font-size: 11pt; color: var(--brand); }
table { width: 100%; border-collapse: collapse; font-size: 10pt; }
th, td { padding: 6px 8px; border-bottom: 1px solid #d9dee7; text-align: left; vertical-align: top; }
th { background: #f1f3f7; font-weight: 600; }
td.num, th.num { text-align: right; white-space: nowrap; }
tr.credit td { color: #17613c; }
tr.total td { font-weight: 700; border-top: 2px solid #1d2433; }
.box { margin-top: 10px; padding: 8px 10px; border: 1px solid #d9dee7; border-radius: 6px; background: #fafbfd; font-size: 9.5pt; }
.box p { margin: 2px 0; }
p { margin: 6px 0; }
/* Inside the page box: a footer placed below the bottom margin makes Chrome add an empty page. */
footer { position: fixed; bottom: 0; left: 0; right: 0; padding-top: 4px; border-top: 1px solid #e3e7ee;
  font-size: 7.5pt; color: #778; text-align: center; }
"""


def page(brand: str, org: str, org_line: str, title: str, title_line: str, meta: list[tuple[str, str]], body: str) -> str:
    meta_html = "".join(f"<div><b>{html.escape(k)}:</b> {html.escape(v)}</div>" for k, v in meta)
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>:root {{ --brand: {brand}; }}{CSS}</style></head>
<body><div class="watermark">SAMPLE</div>
<header><div class="org">{html.escape(org)}<small>{html.escape(org_line)}</small></div>
<div class="doc-title">{html.escape(title)}<small>{html.escape(title_line)}</small></div></header>
<section class="meta">{meta_html}</section>
{body}
<footer>FICTIONAL DOCUMENT FOR SOFTWARE TESTING. All names, institutions, banks and account numbers are invented. 模擬文件</footer>
</body></html>"""


def rows(items: list[tuple[str, ...]], cls: str = "") -> str:
    out = []
    for item in items:
        cells = "".join(
            f'<td class="num">{html.escape(c)}</td>' if i == len(item) - 1 else f"<td>{html.escape(c)}</td>"
            for i, c in enumerate(item)
        )
        out.append(f'<tr class="{cls}">{cells}</tr>' if cls else f"<tr>{cells}</tr>")
    return "".join(out)


DOCUMENTS: dict[str, str] = {}

# 1. Demo centrepiece: several obligations, an approved credit for one of them, full wire instructions.
DOCUMENTS["11_study_tour_statement.pdf"] = page(
    "#6b1f2a", "Calloway Ridge University", "College of Business · Global Programs Office · 1200 Alder Crest Drive, Calloway Ridge, OR 97999",
    "PROGRAM FEE STATEMENT", "Global Business Study Tour — New York, Fall 2027",
    [("Billed to", f"{STUDENT} (Student ID {STUDENT_ID})"), ("Statement no.", "GBST27-0415"),
     ("Statement date", "December 1, 2026"), ("Program dates", "October 11 – October 16, 2027")],
    "<h2>Charges</h2><table><tr><th>Description</th><th>Due date</th><th class='num'>Amount (USD)</th></tr>"
    + rows([("Program deposit (non-refundable)", "March 31, 2027", "400.00"),
            ("Program balance", "September 1, 2027", "1,800.00"),
            ("Course materials fee", "September 1, 2027", "150.00")])
    + rows([("Global Mobility Travel Award (approved) — credited to the Program balance", "", "(500.00)")], "credit")
    + "</table>"
    "<p>Your Global Mobility Travel Award of USD 500.00 has been approved and will be credited to the Program balance.</p>"
    "<p>Each charge must be received by its due date. Late payments may result in removal from the program.</p>"
    "<h2>How to pay</h2><div class='box'>"
    "<p><b>International wire transfer</b> (sender pays all bank charges)</p>"
    "<p>Beneficiary name: Calloway Ridge University - College of Business</p>"
    "<p>Beneficiary bank: Cascadia Federal Bank (sample)</p>"
    "<p>SWIFT/BIC: CSFBUS00</p>"
    "<p>Account number: 0000-5521-3380</p>"
    "<p>Payment reference: GBST27-0415</p>"
    "<p><b>Credit card</b> through the CRU payment portal (2.85% card service fee).</p></div>",
)

# 2. Third-party portal; mentions an optional add-on that is billed elsewhere.
DOCUMENTS["12_orientation_invoice.pdf"] = page(
    "#1d5c8c", "CRU English Language Institute", "Calloway Ridge University · eli@cru.example",
    "INVOICE", "Pre-semester Orientation & Academic English, August 2027",
    [("Bill to", f"{STUDENT} (Student ID {STUDENT_ID})"), ("Invoice no.", "ELI-27-1183"),
     ("Invoice date", "November 28, 2026"), ("Program dates", "August 9 – August 20, 2027")],
    "<table><tr><th>Description</th><th class='num'>Amount (USD)</th></tr>"
    + rows([("Orientation & Academic English program fee", "650.00")])
    + rows([("Total due", "650.00")], "total") + "</table>"
    "<p>Payment due: June 30, 2027</p>"
    "<p>Optional airport transfer add-on: USD 85.00. This add-on is not included in this invoice; "
    "book and pay for it separately through CRU Arrival Services.</p>"
    "<h2>How to pay</h2><div class='box'>"
    "<p>Pay online through PayBridge (sample third-party payment service) using invoice no. ELI-27-1183,</p>"
    "<p>or by credit card at the ELI office.</p></div>",
)

# 3. Two obligations in one invoice; a discount that is already included in the amounts.
DOCUMENTS["13_arrival_services_invoice.pdf"] = page(
    "#2f6b4f", "CRU Arrival Services", "Calloway Ridge University · arrival@cru.example",
    "BOOKING INVOICE", "Arrival package, August 2027",
    [("Guest", f"{STUDENT} (Student ID {STUDENT_ID})"), ("Booking no.", "ARR-27-6620"),
     ("Invoice date", "December 2, 2026"), ("Arrival date", "August 8, 2027")],
    "<table><tr><th>Service</th><th>Details</th><th class='num'>Amount (USD)</th></tr>"
    + rows([("Airport pickup", "Calloway Ridge Regional Airport to campus", "85.00"),
            ("Temporary housing", "3 nights, August 8 – August 11, 2027", "360.00")])
    + rows([("Total due", "", "445.00")], "total") + "</table>"
    "<p>Payment due: August 10, 2027</p>"
    "<p>An early booking discount of USD 40.00 has already been applied to the amounts above.</p>"
    "<h2>How to pay</h2><div class='box'><p>Credit card only, through the Arrival Services booking page.</p></div>",
)

# 4. Small fee with the earliest deadline.
DOCUMENTS["14_document_courier_invoice.pdf"] = page(
    "#6b1f2a", "Calloway Ridge University", "Office of Global Engagement · global@cru.example",
    "SERVICE FEE NOTICE", "Admission documents express courier",
    [("Student", f"{STUDENT} (Student ID {STUDENT_ID})"), ("Notice no.", "OGE-CR-27-0932"),
     ("Notice date", "December 3, 2026"), ("Delivery", "Express courier to Taipei, Taiwan")],
    "<p>Standard mail delivery of your admission documents is free of charge. Our records show that you "
    "selected express courier delivery.</p>"
    "<table><tr><th>Description</th><th class='num'>Amount (USD)</th></tr>"
    + rows([("Express courier fee", "120.00")]) + rows([("Total due", "120.00")], "total") + "</table>"
    "<p>Payment due: February 15, 2027. Documents are dispatched after payment is received.</p>"
    "<h2>How to pay</h2><div class='box'><p>Credit card through the CRU payment portal.</p></div>",
)

# 5. Wire, card and ACH (U.S. accounts only); student discount already included.
DOCUMENTS["15_bookstore_preorder_invoice.pdf"] = page(
    "#7a4b00", "CRU Campus Store", "Calloway Ridge University · 410 Commons Way · store@cru.example",
    "TEXTBOOK PRE-ORDER INVOICE", "Fall 2027 course materials",
    [("Customer", f"{STUDENT} (Student ID {STUDENT_ID})"), ("Order no.", "CS27-PO-55813"),
     ("Invoice date", "December 3, 2026"), ("Pickup", "From August 23, 2027 at the Campus Store")],
    "<table><tr><th>Item</th><th class='num'>Amount (USD)</th></tr>"
    + rows([("Business Analytics, 6th ed. (sample)", "185.00"), ("Managerial Accounting, 4th ed. (sample)", "160.00"),
            ("Global Marketing course pack", "75.00")])
    + rows([("Total due", "420.00")], "total") + "</table>"
    "<p>The 10% student discount has already been applied to the prices above.</p>"
    "<p>Payment due: August 20, 2027</p>"
    "<h2>How to pay</h2><div class='box'>"
    "<p><b>International wire transfer</b></p>"
    "<p>Beneficiary name: CRU Campus Store</p>"
    "<p>Beneficiary bank: Ridgeline Community Bank (sample)</p>"
    "<p>SWIFT/BIC: RCBKUS00</p>"
    "<p>Account number: 0000-7710-4462</p>"
    "<p>Payment reference: CS27-PO-55813</p>"
    "<p><b>Credit card</b> in store or online.</p>"
    "<p><b>ACH / e-check</b> (U.S. bank accounts only).</p></div>",
)

# 6. Income only: a stipend paid to the student, which is not a deduction of any bill.
DOCUMENTS["16_living_stipend_letter.pdf"] = page(
    "#6b1f2a", "Calloway Ridge University", "Office of Global Engagement · Scholarships & Stipends · global@cru.example",
    "STIPEND AWARD LETTER", "Global Exchange Living Stipend, Fall 2027",
    [("Student", f"{STUDENT} (Student ID {STUDENT_ID})"), ("Award no.", "GELS27-0415"),
     ("Letter date", "December 4, 2026"), ("Award period", "Fall 2027 semester")],
    f"<p>Dear {STUDENT},</p>"
    "<p>We are pleased to inform you that you have been awarded a Global Exchange Living Stipend of "
    "USD 2,400.00 for the Fall 2027 semester.</p>"
    "<p>The stipend is paid directly to you to help with living expenses. It is not applied to your "
    "university charges and does not reduce any amount on your program fee statement.</p>"
    "<h2>Payment schedule</h2><table><tr><th>Installment</th><th>Payment date</th><th class='num'>Amount (USD)</th></tr>"
    + rows([("First installment", "September 15, 2027", "1,200.00"),
            ("Second installment", "November 15, 2027", "1,200.00")])
    + rows([("Total award", "", "2,400.00")], "total") + "</table>"
    "<p>The second installment is paid only if you remain enrolled full-time (at least 12 credits) on November 1, 2027.</p>"
    "<h2>How you will be paid</h2><div class='box'>"
    "<p>Direct deposit to the U.S. bank account you register in the student portal by August 31, 2027.</p>"
    "<p>No action is needed to accept this award. Keep this letter for your records.</p></div>",
)

SCENARIOS = {
    "11_study_tour_statement.pdf": "Demo centrepiece: two obligations by due date (deposit 400 on 2027-03-31; balance 1,800 and materials 150 both due 2027-09-01, so one obligation of 1,950), an approved 500 award credited to the balance in the same document, and complete wire instructions (beneficiary, SWIFT, account, reference).",
    "12_orientation_invoice.pdf": "Orientation fee 650 paid through a third-party service or card. An optional 85 airport add-on is billed elsewhere and must not become an obligation.",
    "13_arrival_services_invoice.pdf": "Pickup 85 and temporary housing 360 share one due date, so one obligation of 445, card only. A 40 early booking discount is already included and must not be deducted again.",
    "14_document_courier_invoice.pdf": "Express courier fee 120, card only, earliest deadline (2027-02-15).",
    "15_bookstore_preorder_invoice.pdf": "Textbooks 420 with wire, card and ACH (U.S. accounts only); bank details for the wire; student discount already included.",
    "16_living_stipend_letter.pdf": "Income only: a USD 2,400 living stipend paid to the student in two installments of 1,200 (2027-09-15, and 2027-11-15 only if still enrolled full-time). Not a deduction of any bill, so no obligation or deduction.",
}


def document_text(filename: str) -> str:
    """Plain-text rendering of a document (for text-only checks)."""
    markup = DOCUMENTS[filename]
    markup = re.sub(r"<style.*?</style>", "", markup, flags=re.S)
    markup = re.sub(r"</(p|div|tr|h2|header|section|footer)>|<br\s*/?>|<small>", "\n", markup)
    markup = re.sub(r"</t[dh]>", "  ", markup)
    text = html.unescape(re.sub(r"<[^>]+>", "", markup))
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


def find_chrome() -> str:
    candidates = [os.environ.get("EDUPAY_CHROME", ""),
                  r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                  r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                  r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    sys.exit("Chrome not found; set EDUPAY_CHROME to the Chrome or Edge executable.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--only", nargs="+", metavar="FILENAME", choices=sorted(DOCUMENTS),
                        help="build only these documents; other a_demo PDFs and manifest entries are kept")
    args = parser.parse_args()
    selected = args.only or list(DOCUMENTS)
    chrome = find_chrome()
    OUT_DIR.mkdir(exist_ok=True)
    manifest_path = HERE / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.setdefault("sets", {})["a_demo"] = {
        "description": "Fictional bills and a stipend letter for the exchange-student demo (Fall 2027 extras that do not overlap B's 01-06).",
        "author": "A",
        "generated_by": "fixtures/documents/build_demo_pdfs.py (HTML printed to PDF by Chrome; bytes differ per build)",
    }
    manifest["documents"] = [e for e in manifest["documents"]
                             if not (e.get("set") == "a_demo" and e.get("filename") in selected)]
    with tempfile.TemporaryDirectory() as tmp:
        for filename in selected:
            markup = DOCUMENTS[filename]
            source = Path(tmp) / filename.replace(".pdf", ".html")
            source.write_text(markup, encoding="utf-8")
            target = OUT_DIR / filename
            subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                            f"--print-to-pdf={target}", source.as_uri()],
                           check=True, capture_output=True, timeout=120)
            content = target.read_bytes()
            stem = filename.removesuffix(".pdf")
            manifest["documents"].append({
                "id": "demo-" + stem.replace("_", "-"), "set": "a_demo", "filename": filename,
                "path": f"demo_set/{filename}", "mime_type": "application/pdf",
                "sha256": hashlib.sha256(content).hexdigest(), "size_bytes": len(content),
                "expected": f"expected/demo_{stem}.json", "scenario": SCENARIOS[filename],
            })
            print(filename, len(content), hashlib.sha256(content).hexdigest()[:12])
    # Keep a_demo entries in document order no matter which ones were rebuilt.
    order = {name: index for index, name in enumerate(DOCUMENTS)}
    others = [e for e in manifest["documents"] if e.get("set") != "a_demo"]
    demo = sorted((e for e in manifest["documents"] if e.get("set") == "a_demo"), key=lambda e: order[e["filename"]])
    manifest["documents"] = others + demo
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
