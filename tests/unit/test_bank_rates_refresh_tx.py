"""自動更新牌告不能 commit 呼叫端的交易（D 確認匯款在 sessions.begin() 內比較方案）。"""

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.modules.optimizer import bank_rates


def test_auto_refresh_keeps_caller_transaction_open(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'rates.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine)
    calls = []

    def fake_refresh(session, **_):
        calls.append(session)
        session.commit()   # 真正的 refresh 會 commit
        return {"status": "refreshed", "banks": {}}

    monkeypatch.setenv("BANK_RATES_MODE", "live")
    monkeypatch.setattr(bank_rates, "refresh", fake_refresh)
    with sessions.begin() as session:
        assert bank_rates.current_rates(session) == []
        session.execute(select(1))   # 交易仍開著
    assert calls and calls[0] is not session
    engine.dispose()
