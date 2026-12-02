"""Browser smoke test. Run only against the isolated H2 review app."""

import argparse
import json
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
        ok(http.get("/api/v1/session"))
        imported = ok(http.post("/api/v1/documents/import", multipart={
            "files": {"name": "synthetic.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.7 synthetic"},
            "manual": json.dumps({"proposed_obligations": [{
                "name": "Synthetic tuition", "currency": "USD", "gross_amount": "1000",
                "due_date": "2099-07-15", "allowed_methods": ["wire"], "reference_no": "DEMO-01",
                "recipient_details": {"recipient_name": "Synthetic University",
                                      "recipient_bank_code": "DEMO", "account_number": "0000000000"},
            }]}),
        }))
        source = imported["data"]
        ok(http.post(f"/api/v1/documents/{source['extraction_id']}/confirm", data={
            "expected_revision": imported["revision"],
            **{name: source[name] for name in
               ("proposed_obligations", "deductions", "incomes", "excluded", "evidence")},
        }))
        account = {"bank_code": "MOCK", "currency": "TWD", "balance": "100000"}
        ok(http.post("/api/v1/accounts", data=account))

        page.goto("/huanan")
        expect(page.get_by_text("連結模擬華南帳戶後即可建立草稿。")).to_be_visible()
        page.get_by_role("button", name="同意並模擬連結").click()
        expect(page.get_by_text("已連結模擬華南帳戶")).to_be_visible()
        page.goto("/comparison")
        offer = page.get_by_role("article").filter(has_text="華南客戶專屬優惠")
        offer.get_by_role("button", name="選擇此方案").click()
        expect(offer.get_by_text("已選擇此方案", exact=False)).to_be_visible()
        replanned = ok(http.post("/api/v1/agent/replan/pending"))
        assert replanned["data"], "Expected the synthetic document event to be processed."

        page.goto("/huanan")

        def preview_and_review():
            page.get_by_role("button", name="建立模擬草稿").click()
            expect(page.locator(".huanan-draft-details").get_by_text("USD 1,000")).to_be_visible()
            expect(page.get_by_text("Synthetic University", exact=True)).to_be_visible()
            button = page.get_by_role("button", name="確認模擬交易")
            expect(button).to_be_disabled()
            page.get_by_role("checkbox", name="已核對收款資訊和金額").check()
            expect(button).to_be_disabled()
            page.get_by_role("checkbox", name="同意額外確認").check()
            expect(button).to_be_enabled()
            return button

        confirm = preview_and_review()
        ok(http.post("/api/v1/accounts", data=account))
        confirm.click()
        expect(page.get_by_role("alert").filter(has_text="付款方案或資金已更新")).to_be_visible()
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

        page.reload()
        page.get_by_role("button", name="建立模擬草稿").click()
        expect(page.get_by_role("alert").filter(has_text="這筆款項已有模擬確認紀錄")).to_be_visible()
        expect(page.get_by_role("button", name="確認模擬交易")).to_have_count(0)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url")
    parser.add_argument("--chrome")
    args = parser.parse_args()
    verify_browser(args.base_url, args.chrome)
    print("H2 browser flow passed: two reviews, same-key retry, stale funding rejection, duplicate obligation rejection.")
