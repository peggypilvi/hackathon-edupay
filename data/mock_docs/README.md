# 模擬繳費文件

F1（繳款單輸入）開發、測試與 Demo 用。所有機構、人名、地址、帳號都是虛構的；每頁有「SAMPLE · 模擬文件」浮水印和頁尾聲明。

- 重新產生 PDF：`sh build.sh`（需要 typst）
- 重新產生翻拍版：`python3 make_scans.py`（需要 PyMuPDF、Pillow）
- 標準答案：`answer_key.json`。內容是每份文件應該擷取出的款項、哪些不能建成待繳，以及學生情境的完整時間軸。

## 情境一：學生交換（主角，Demo 用）

林以安（Yi-An Lin），國立北辰大學資管系學生，2027 秋季到美國 Calloway Ridge University 交換。全部 USD。

| 檔案 | 內容 | 要測的事 |
| --- | --- | --- |
| `01_admission_letter.pdf` | 錄取信：訂金 USD 500，2027-01-15 前繳；附費用估計表 | 估計表**不是**帳單，不能建成待繳 |
| `02_housing_contract.pdf` | 住宿合約：總額 7,600，分訂金 300＋兩期 3,650 | 分期、不同收款方、訂金 5/1 前可退 |
| `03_tuition_statement.pdf` | 學費帳單：總額 16,830，扣訂金後應繳 16,330，2027-07-30 截止 | 已扣訂金不能重複扣；刷卡要加 2.85%；ACH 台灣不能用 |
| `04_insurance_notice.pdf` | 保險通知：USD 1,450 已列在學費帳單內 | **重複計算陷阱**，不能變成另一筆 |
| `05_scholarship_notice_zh.pdf` | 母校公文：獎學金 NT$150,000，出國後分兩期撥 | 中文、民國年；台幣收入；造成出國前資金缺口（F3） |
| `06_host_grant_award.pdf` | 對方學校補助 USD 2,000 抵學費 | **F5 觸發**：上傳後學費改成 14,330 並重新規劃 |

01–06 全部上傳後，應繳 USD 22,430，分 5 筆（1/15、2/26、7/30、8/13、10/15）。

## 情境二：一般人

| 檔案 | 內容 | 要測的事 |
| --- | --- | --- |
| `07_conference_invoice_eur.pdf` | 德國研討會註冊費 EUR 690，2/15 前「收到款」才享早鳥，否則 840 | EUR；期限要扣匯款天數；晚付的代價大於匯率波動 |

## 情境三：中小企業（P2，可選）

晨曦設計有限公司（虛構）。

| 檔案 | 內容 | 要測的事 |
| --- | --- | --- |
| `08_supplier_invoice_jpy.pdf` | 日本供應商貨款 JPY 2,860,000，2/10 Net 30 | JPY；提早付款折扣（年化約 37%）vs. 等匯率 |
| `09_saas_invoice_usd.pdf` | SaaS 月費 USD 288，每月 5 日自動扣卡 | 週期性款項；年繳省 15% |

## 翻拍與掃描版（`scan/`）

| 檔案 | 用途 |
| --- | --- |
| `03_tuition_statement_photo.jpg` | 手機翻拍：傾斜、光線不均、雜訊 |
| `05_scholarship_notice_zh_photo.jpg` | 中文公文翻拍 |
| `08_supplier_invoice_jpy_scanned.pdf` | 掃描 PDF，**沒有文字層**，要走 OCR／Vision |
