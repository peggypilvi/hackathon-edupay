# backend/app/modules/fx（C：F6）

| 檔案 | 內容 |
|---|---|
| `rates.py` | `get_rates(currencies, session=, user_id=)`：fixture 報價，套用使用者的示範匯率事件；`get_history`／`history_for`（央行銀行間收盤匯率快照 `history_usd_cbc.json`，`refresh_history` 每 6 小時重抓；收盤＋目前買賣價差的一半換算成賣出價估計；沒有快照或 `FX_HISTORY_SOURCE=synthetic` 時用合成序列 `history_usd.json`）；`reference_quote`（`FX_MODE=public` 時的公開中間價，只顯示、不計算） |
| `cbc.py` | 央行「銀行間市場新臺幣對美元收盤匯率」下載與快照：在 `backend/` 下 `python -m app.modules.fx.cbc`（B 代改，2026-12-04） |
| `strategy.py` | 純函式：`volatility_range`（平均、標準差、P10/P25/P90）、`build_fx_plan(snapshot, risk_profile)`、`fx_steps_for_cashflow`、`triggered_steps` |
| `service.py` | 讀 A 款項、B 分配／現金流，組成計畫並存 `fx_plans`；`get_fx_steps(session, user_id)` 給 B 現金流用 |
| `router.py` | API（見下） |

規則：步驟總額＝B 的缺口；日期不晚於最晚安全換匯日（最晚匯出日前 1 個營業日，只排除週末）；
過了安全日、沒有匯率、台幣不足都回 `warnings`（`DEADLINE_AT_RISK`、`NO_RATE`、`FUNDING_GAP`）。
風險偏好（conservative／balanced／aggressive）只改變分批時間，不改總額；歷史區間不是預測。

| Method / path | 說明 |
|---|---|
| `GET /api/v1/fx/rates?currency=USD` | 計算用報價（provider、source、as_of、is_mock）＋ `reference` |
| `GET /api/v1/fx/history?currency=USD&days=90` | 合成歷史收盤、目前報價、統計區間 |
| `GET /api/v1/fx/plans[?risk_profile=]` | 最近一次儲存的計畫（`stored: true`）；未存過或指定偏好時即時試算（`stored: false`，不寫入） |
| `POST /api/v1/demo/fx-event` | `{currency, ask}`（字串）→ `{event_id, revision, rate}`；只影響該使用者 |

測試：`tests/unit/test_c_strategy.py`、`tests/integration/test_fx_agent_api.py`。
