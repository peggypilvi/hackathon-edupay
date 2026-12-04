"""Browser smoke test. Run only against the isolated H2 review app."""

import argparse
import json
from decimal import Decimal
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def verify_browser(base_url, executable):
    if urlsplit(base_url).hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("Use the loopback address of the isolated H2 review app.")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=executable)
        context = browser.new_context(base_url=base_url)
        page = context.new_page()
        http = context.request

        def ok(response):
            assert response.ok, f"{response.url}: {response.status} {response.text()}"
            return response.json()

        assert ok(http.get("/api/v1/h2-review")) == {"isolated_h2_review": True}
        documents = Path(__file__).resolve().parents[2] / "fixtures" / "documents"
        replay_context = browser.new_context(base_url=base_url)
        replay = replay_context.request
        ok(replay.get("/api/v1/session"))
        replay_page = replay_context.new_page()
        replay_page.goto("/payments")
        expect(replay_page.get_by_text("隔離 Demo 使用合成 PDF", exact=False)).to_be_visible()
        samples = sorted((documents / "sample_set").glob("*.pdf"), reverse=True)
        replay_page.locator('input[type="file"]').set_input_files(samples)
        with replay_page.expect_response("**/api/v1/documents/import") as imported:
            replay_page.get_by_role("button", name="建立待確認草稿").click()
        batch = ok(imported.value)
        assert len(batch["data"]["proposed_obligations"]) == 5
        unknown = ok(replay.post("/api/v1/documents/import", multipart={
            "files": {"name": samples[0].name, "mimeType": "application/pdf", "buffer": b"%PDF-1.7 unknown"},
        }))
        assert unknown["data"]["proposed_obligations"] == []
        wire_pdf = documents / "synthetic" / "07_wire_instructions.pdf"
        wire = ok(replay.post("/api/v1/documents/import", multipart={
            "files": {"name": wire_pdf.name, "mimeType": "application/pdf", "buffer": wire_pdf.read_bytes()},
        }))
        wire_draft = wire["data"]
        confirmed_wire = ok(replay.post(f"/api/v1/documents/{wire_draft['extraction_id']}/confirm", data={
            "expected_revision": wire["revision"],
            **{key: wire_draft[key] for key in ("proposed_obligations", "deductions", "incomes", "excluded", "evidence")},
        }))
        wire_obligation, = confirmed_wire["data"]["obligations"]
        ok(replay.post("/api/v1/demo/link-huanan", data={"consent": True}))
        wire_path = f"/api/v1/obligations/{wire_obligation['id']}"
        wire_options = ok(replay.get(wire_path + "/options"))
        wire_offer = next(item for item in wire_options["data"]["eligible_options"] if item["offer_applied"])
        ok(replay.put(wire_path + "/selected-option", data={
            "option_id": wire_offer["id"], "expected_revision": wire_options["revision"],
        }))
        wire_preview = ok(replay.post("/api/v1/huanan/drafts", data={
            "obligation_id": wire_obligation["id"], "option_id": wire_offer["id"],
            "expected_revision": wire_options["revision"],
        }))["data"]["draft"]
        assert Decimal(wire_preview["amount"]) == Decimal("3000")
        replay_context.close()
        ok(http.get("/api/v1/session"))
        tuition_id = str(uuid4())

        def confirm_document(filename, form):
            imported = ok(http.post("/api/v1/documents/import", multipart={
                "files": {"name": filename, "mimeType": "application/pdf",
                          "buffer": b"%PDF-1.7 synthetic " + filename.encode()},
                "manual": json.dumps(form),
            }))
            source = imported["data"]
            for deduction in source["deductions"]:
                deduction["effective_status"] = "confirmed"
            return ok(http.post(f"/api/v1/documents/{source['extraction_id']}/confirm", data={
                "expected_revision": imported["revision"],
                **{name: source[name] for name in
                   ("proposed_obligations", "deductions", "incomes", "excluded", "evidence")},
            }))

        confirmed = confirm_document("synthetic-invoice.pdf", {
            "proposed_obligations": [{
                "id": tuition_id, "name": "Synthetic tuition", "currency": "USD", "gross_amount": "16830",
                "due_date": "2099-07-15", "allowed_methods": ["wire"], "reference_no": "DEMO-01",
                "recipient_details": {"recipient_name": "Synthetic University",
                                      "recipient_bank_code": "DEMO", "account_number": "0000000000"},
            }, {
                "name": "Synthetic housing", "currency": "USD", "gross_amount": "4000",
                "due_date": "2099-08-15", "allowed_methods": ["wire"], "reference_no": "HOUSING-01",
            }],
            "deductions": [{"obligation_id": tuition_id, "amount": "500", "currency": "USD"}],
        })
        tuition_id = next(item["id"] for item in confirmed["data"]["obligations"]
                          if item["name"] == "Synthetic tuition")
        account = {"bank_code": "MOCK", "currency": "TWD", "balance": "500000"}
        ok(http.post("/api/v1/accounts", data=account))
        ok(http.post("/api/v1/accounts", data={
            "bank_code": "MOCK_FX", "type": "fx_deposit", "currency": "USD", "balance": "5000",
        }))

        def verify_amounts(net, gap, required_fx):
            items = ok(http.get("/api/v1/obligations"))["data"]
            tuition = next(item for item in items if item["id"] == tuition_id)
            assert Decimal(tuition["net_amount"]) == Decimal(net)
            allocation = ok(http.post("/api/v1/funding/allocate", data={}))["data"]
            tuition_gap = next(item for item in allocation["gaps"] if item["obligation_id"] == tuition_id)
            assert Decimal(tuition_gap["amount"]) == Decimal(gap)
            assert sum(Decimal(item["amount"]) for item in allocation["allocations"]
                       if item["currency"] == "USD") == Decimal("5000")
            plans = ok(http.get("/api/v1/fx/plans"))["data"]
            usd_plan = next(item for item in plans if item["currency"] == "USD")
            assert Decimal(usd_plan["required_amount"]) == Decimal(required_fx)
            quote = ok(http.get(f"/api/v1/huanan/quotes/{tuition_id}"))["data"]
            assert quote["eligibility"] is False and quote["quote"]["is_mock"] is True
            return Decimal(quote["quote"]["cost_twd"])

        original_cost = verify_amounts("16330", "11330", "15330")
        confirm_document("synthetic-award.pdf", {
            "deductions": [{"obligation_id": tuition_id, "amount": "2000", "currency": "USD"}],
        })
        assert verify_amounts("14330", "9330", "13330") < original_cost

        page.goto("/huanan")
        expect(page.get_by_text("連結模擬華南帳戶後即可建立草稿。")).to_be_visible()
        expect(page.get_by_role("region", name="華南繳費資金專區")).to_have_count(0)
        assert http.get("/api/v1/huanan/funding-zone").status == 403
        page.get_by_role("button", name="同意並模擬連結").click()
        expect(page.get_by_text("已連結模擬華南帳戶")).to_be_visible()
        page.goto("/comparison")
        offer = page.locator("article.b-option-partner")
        offer.get_by_role("button", name="選這個方案").click()
        expect(offer.get_by_text("已選擇", exact=False)).to_be_visible()

        page.goto("/huanan")

        def preview_and_review():
            page.get_by_role("button", name="建立模擬草稿").click()
            expect(page.locator(".huanan-draft").filter(has=page.get_by_role(
                "heading", name="匯款草稿", exact=True,
            )).get_by_text("USD 14,330", exact=True)).to_be_visible()
            expect(page.get_by_text("Synthetic University", exact=True)).to_be_visible()
            button = page.get_by_role("button", name="確認模擬交易")
            expect(button).to_be_disabled()
            page.get_by_role("checkbox", name="已核對收款資訊和金額").check()
            expect(button).to_be_disabled()
            page.get_by_role("checkbox", name="同意額外確認").check()
            expect(button).to_be_enabled()
            return button

        zone = page.get_by_role("region", name="華南繳費資金專區")
        tuition_funds = zone.get_by_role("listitem").filter(has_text="Synthetic tuition")
        expect(tuition_funds.get_by_text("USD 14,330", exact=True)).to_be_visible()
        expect(tuition_funds.get_by_text("USD 7,500", exact=True)).to_be_visible()
        expect(tuition_funds.get_by_text("USD 6,830", exact=True)).to_be_visible()
        confirm = preview_and_review()
        ok(http.post("/api/v1/accounts", data=account))
        with page.expect_response(lambda response: "/confirm" in response.url) as stale_response:
            confirm.click()
        rejected = stale_response.value
        error = rejected.json()["error"]
        assert rejected.status == 409 and error["code"] in {"STALE_SELECTION", "DRAFT_CHANGED"}, error
        expect(page.get_by_role("alert").filter(has_text=error["message"])).to_be_visible()
        expect(page.get_by_role("button", name="返回並重新取得草稿")).to_be_visible()

        obligation_id = ok(http.get("/api/v1/obligations"))["data"][0]["id"]
        option_path = f"/api/v1/obligations/{obligation_id}"
        current = ok(http.get(option_path + "/options"))
        huanan = next(item for item in current["data"]["eligible_options"] if item["offer_applied"])
        ok(http.put(option_path + "/selected-option", data={
            "option_id": huanan["id"], "expected_revision": current["revision"],
        }))
        page.get_by_role("button", name="返回並重新取得草稿").click()
        confirm = preview_and_review()
        sent = []
        stored = []

        def drop_first_reply(route):
            sent.append(route.request.post_data_json)
            reply = route.fetch()
            stored.append(ok(reply))
            if len(sent) == 1:
                route.abort("failed")
            else:
                route.fulfill(response=reply)

        pattern = "**/api/v1/huanan/drafts/*/confirm"
        page.route(pattern, drop_first_reply)
        confirm.click()
        expect(page.get_by_role("alert").filter(has_text="未收到確認結果")).to_be_visible()
        confirm.click()
        expect(page.get_by_text("模擬交易已確認", exact=True)).to_be_visible()
        assert len(sent) == 2 and sent[0] == sent[1]
        assert len(stored) == 2 and stored[0] == stored[1]
        page.unroute(pattern)

        expect(page.get_by_text("已模擬匯出", exact=True)).to_be_visible()
        expect(page.get_by_text("待確認收款", exact=True)).to_be_visible()
        page.reload()
        page.get_by_role("button", name="建立模擬草稿").click()
        expect(page.get_by_role("alert").filter(has_text="這筆款項已有模擬確認紀錄")).to_be_visible()
        expect(page.get_by_role("button", name="確認模擬交易")).to_have_count(0)
        tuition = next(item for item in ok(http.get("/api/v1/obligations"))["data"] if item["id"] == tuition_id)
        ok(http.patch(f"/api/v1/obligations/{tuition_id}/status", data={
            "status": "received", "expected_revision": tuition["revision"],
        }))
        expect(page.get_by_text("已確認收款", exact=True)).to_be_visible(timeout=20_000)
        expect(tuition_funds).to_have_count(0, timeout=20_000)
        clean_context = browser.new_context(base_url=base_url)
        assert ok(clean_context.request.get("/api/v1/session"))["data"]["customer_status"] == "guest"
        assert ok(clean_context.request.get("/api/v1/obligations"))["data"] == []
        assert clean_context.request.get("/api/v1/huanan/transactions").status == 403
        ok(clean_context.request.post("/api/v1/demo/link-huanan", data={"consent": True}))
        assert ok(clean_context.request.get("/api/v1/huanan/transactions"))["data"] == []
        assert ok(clean_context.request.get("/api/v1/huanan/funding-zone"))["data"]["payments"] == []
        clean_context.close()
        connections = ok(http.get("/api/v1/connections"))["data"]
        huanan_connection = next(item for item in connections if item["bank_code"] == "HNCB")
        ok(http.delete(f"/api/v1/connections/{huanan_connection['id']}"))
        disconnected = ok(http.get("/api/v1/huanan/funding-zone"))["data"]
        assert disconnected["connection_active"] is False
        assert disconnected["payments"]
        assert all(Decimal(item["allocated"]) == 0 for item in disconnected["payments"])
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url")
    parser.add_argument("--chrome")
    args = parser.parse_args()
    verify_browser(args.base_url, args.chrome)
    print("A–D demo passed: award recalculation, H2 review and retry, stale/duplicate rejection, fresh session.")
