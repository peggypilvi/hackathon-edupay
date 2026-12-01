# Payments backend

This A-owned module exposes `GET /api/v1/obligations`,
`GET /api/v1/incomes`, and `PATCH /api/v1/obligations/{id}/status`.
Read-only `get_obligations(user_id)` and `get_incomes(user_id)` services are
available to other backend modules.

Net amounts subtract only confirmed deductions in the obligation currency;
income records are never treated as deductions. Wire latest-send dates use five
weekdays before the due date. Status changes require the obligation's expected
revision. `sent` is a manual export state and does not imply `received`.

All endpoints require D's verified server-side session at `request.state.user_id`.
