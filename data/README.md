# EduPay AI 資料

全部是公開資料，抓取時間 2026-11-28。重新抓取：在 `data/` 底下執行 `scripts/` 裡的腳本。

| 腳本 | 內容 | 時間 |
| --- | --- | --- |
| `scripts/download_fred.py` | FRED 匯率、美國利率、總經 | 約 30 秒 |
| `scripts/download_policy.py` | 台灣央行日匯率與新聞稿、FOMC 日程與聲明 | 約 1 分鐘 |
| `scripts/download_news.py` | GDELT 歷史新聞與情緒、Google News 最新新聞 | 約 30 分鐘，可重跑續傳 |
| `scripts/snapshot_hncb.py` | 華南當下牌告匯率、台幣與外幣存款利率 | 數秒；開發期間**每天跑一次**累積歷史 |

## 檔案對照

| 路徑 | 內容 | 期間 | 給哪個功能 |
| --- | --- | --- | --- |
| `raw/cbc/fx_daily.csv` | 台灣央行：新台幣與 17 種貨幣對美元日匯率（銀行間 16:00） | 1993-01 至 2026-10-30 | F4 匯率模型主資料 |
| `raw/fred/DEX*.csv` | Fed H.10 日匯率（TWD、JPY、EUR、GBP、AUD、CAD、CNY、KRW、CHF、SGD、HKD） | 2010 至 2026-11-20 | 補央行最近幾週、交叉驗證 |
| `raw/fred/DTWEXBGS.csv` | 美元廣義指數 | 2010 起 | 模型特徵 |
| `raw/fred/DFF, DFEDTARU/L, SOFR, DGS3MO, DGS2, DGS10` | 美國政策利率與殖利率 | 2010 起 | 模型特徵、利差 |
| `raw/fred/IR3TIB01*` | 日、英、歐元區、澳 3 個月利率（月） | 2010 起 | 利差特徵 |
| `raw/fred/VIXCLS, CPIAUCSL, UNRATE, PAYEMS` | VIX、CPI、失業率、非農 | 2010 起 | 事件與情緒特徵 |
| `raw/fed/fomc_calendar.csv` | FOMC 會議日程（含 2027 未來會議、是否有點陣圖） | 2021–2027 | F4 事件訊號、F5 通知 |
| `raw/fed/statements/*.html` | FOMC 會後聲明原文 48 份 | 2021 起 | LLM 判讀鷹鴿 |
| `raw/fed/press_monetary.xml` | Fed 貨幣政策新聞 RSS | 最新 | Demo 即時事件 |
| `raw/cbc/press_releases.xml` | 台灣央行新聞稿 RSS 全文 500 則（含理監事會決議） | 最近 500 則 | 台灣利率決策事件 |
| `raw/news/google/*.xml` | Google News：新台幣、聯準會、央行、美元、日圓、歐元 | 最新約 100 則 | Demo 新聞畫面 |
| `raw/news/gdelt/*_YYYYMM.json` | GDELT 新聞標題，每月最多 250 則，4 組關鍵字 | 2024-01 起 | 回測用事件訊號 |
| `raw/news/gdelt_tone/*.json` | GDELT 每日新聞情緒分數 | 2024-01 起 | 模型特徵 |
| `raw/hncb/<日期>/fx_board.json` | 華南牌告：即期、遠期 30–180 天，14 種貨幣 | 每日快照 | F4 成本計算、版本 A |
| `raw/hncb/<日期>/fx_deposit_rate.json` | 華南外幣存款利率（活存、定存 1 週至 1 年） | 每日快照 | 時間價值（利差） |
| `raw/hncb/<日期>/ntd_deposit_rate.json` | 華南台幣存款利率 | 每日快照 | 時間價值（利差） |
| `raw/hncb/fx_board_history.csv` | 牌告匯率快照累積 | 從 2026-11-28 起 | 估算華南買賣價差 |
| `reference/payment_methods.csv` | 匯款手續費、郵電費、到帳天數（**空白範本，需手動填**） | — | F4 付款方式比較 |
| `reference/credit_cards.csv` | 信用卡海外手續費與回饋（**空白範本，需手動填**） | — | F4、版本 B |

## 欄位注意

- 央行 `fx_daily.csv`：英鎊、澳幣、歐元是「美元 / 該貨幣」，其他是「該貨幣 / 美元」。空白 = 當天無資料。
- FRED：`.` 代表當天無資料（美國假日）。DEXUSEU、DEXUSUK、DEXUSAL 是「美元 / 該貨幣」。
- 華南 `fx_board.json`：`TYPE` 空白 = 即期牌告，`forward` = 遠期；`BUY_AMT_BOARD` 是銀行買入（客戶賣外幣）、`SELL_AMT_BOARD` 是銀行賣出（客戶買外幣，付學費用這個）。

## 沒抓到的與原因

- **臺灣銀行歷史牌告匯率**：網站有機器人驗證，不繞過。
- **華南歷史牌告匯率**：查詢需驗證碼，不繞過；改用每日快照累積，歷史部分用「央行中價 + 快照估的價差」近似。
- **匯款手續費、信用卡權益**：沒有機器可讀來源，要從各行官網收費表手動填進 `reference/`，填上 `source_url` 和查核日期。
- **繳費文件樣本（錄取通知、帳單）**：沒有公開資料，已自製 9 份模擬文件與標準答案，見 `mock_docs/README.md`。
