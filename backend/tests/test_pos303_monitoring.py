from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import httpx
import pytest

from app.api import monitoring as monitoring_api
from app.auth import login_manager
from app.core.config import Settings
from app.main import create_app
from app.models import User
from app.services import monitoring

DAY = date(2026, 12, 16)
START = datetime(2026, 12, 16, 8, 15, tzinfo=monitoring.TAIPEI)


@pytest.fixture
def settings():
    return Settings(
        DATABASE_URL="sqlite://", SECRET_KEY="test-secret-key-that-is-at-least-32-characters",
        ZABBIX_URL="https://zabbix.example/api_jsonrpc.php", ZABBIX_TOKEN=uuid4().hex,
        _env_file=None,
    )


def sample_items():
    return [
        {
            "hostid": "7", "itemid": str(index), "key_": f"pos303.{key}",
            "status": "0", "state": "0", "value_type": "4" if key == "summary" else "3",
            "lastclock": str(int(START.timestamp())),
            "lastvalue": "門市正常\nERP 異常" if key == "summary" else "0",
        }
        for index, key in enumerate(monitoring.POS303_ITEMS, 1)
    ]


def mock_zabbix(monkeypatch, items, events=None, history=None):
    calls = []

    def call(_, method, params):
        calls.append((method, params))
        if method == "host.get":
            assert params["filter"]["host"] == ["CST-POS303"]
            return [{"hostid": "7", "host": "CST-POS303", "status": "0"}], 1
        assert params["hostids"] == ["7"]
        if method == "item.get":
            return items, 1
        if method == "problem.get":
            assert params["recent"] is False and params["suppressed"] is False
            return events or [], 1
        assert method == "history.get"
        return history[params["history"]], 1

    monkeypatch.setattr(monitoring, "_zabbix_call", call)
    return calls


@pytest.mark.parametrize(("minute", "age", "expected"), [
    (-1, 600, "off_hours"),
    (0, None, "waiting"),
    (14, 3600, "waiting"),
    (15, None, "stale"),
    (15, 900, "ok"),
    (16, 901, "stale"),
    (940, 300, "ok"),
    (941, 3600, "off_hours"),
    (945, 3600, "off_hours"),
    (16, -1, "unknown"),
])
def test_taipei_schedule_and_freshness(minute, age, expected):
    now = (START + timedelta(minutes=minute)).astimezone(UTC)
    sample = None if age is None else now - timedelta(seconds=age)
    assert monitoring._pos303_status(now, sample, 0) == expected


def test_pos303_snapshot_is_scoped_and_checks_each_item(monkeypatch, settings):
    items = sample_items()
    items[2]["lastvalue"] = "1"
    items[3]["lastvalue"] = "invalid"
    items[0]["lastclock"] = str(int(START.timestamp()) - 1)
    items.append({**items[2], "hostid": "99", "lastvalue": "0"})
    items.append({**items[2], "key_": "pos303.raw", "lastvalue": settings.ZABBIX_TOKEN})
    event = {"eventid": "10", "name": "ERP 未回報", "clock": "1700000000", "severity": "2"}
    mock_zabbix(monkeypatch, items, [event, {**event, "eventid": "9", "r_eventid": "11"}])
    result = monitoring.get_pos303_health(settings, START + timedelta(minutes=15))
    assert result.states == {
        "stores": "stale", "bat": "ok", "erp": "abnormal", "line": "unknown", "summary": "ok",
    }
    assert result.status == "abnormal"
    assert result.last_updated_at == START
    assert result.summary == "門市正常\nERP 異常"
    assert [problem.event_id for problem in result.problems] == ["10"]
    assert settings.ZABBIX_TOKEN not in result.model_dump_json()


def test_missing_or_disabled_items_are_unknown(monkeypatch, settings):
    items = sample_items()
    items[0]["status"] = "1"
    items[1]["state"] = "1"
    mock_zabbix(monkeypatch, items[:4])
    result = monitoring.get_pos303_health(settings, START)
    assert result.status == "unknown"
    assert all(result.states[key] == "unknown" for key in ("stores", "bat", "summary"))


def test_api_failure_is_unknown_without_private_details(monkeypatch, settings):
    def fail(*args):
        raise TimeoutError(settings.ZABBIX_TOKEN)

    monkeypatch.setattr(monitoring, "_zabbix_call", fail)
    result = monitoring.get_pos303_health(settings)
    assert result.status == "unknown" and result.error
    assert not result.problems and result.last_updated_at is None
    assert settings.ZABBIX_TOKEN not in result.model_dump_json()


def test_history_uses_taiwan_day_and_separate_value_types(monkeypatch, settings):
    def row(item, offset, value):
        return {"itemid": str(item), "clock": str(int(START.timestamp()) + offset), "value": value}

    calls = mock_zabbix(monkeypatch, sample_items(), history={
        3: [row(1, 300, "1"), row(1, 12, "0"), row(1, 0, "1"), row(2, 0, "1")],
        4: [row(5, 19, "批次執行異常")],
    })
    result = monitoring.get_pos303_history(settings, DAY)
    assert len(result) == 2
    assert result[0].values == {"stores": 1} and result[0].summary is None
    assert result[1].values == {"stores": 0, "bat": 1}
    assert result[1].summary == "批次執行異常"
    assert result[1].sampled_at == START + timedelta(seconds=19)
    queries = [params for method, params in calls if method == "history.get"]
    assert [q["itemids"] for q in queries] == [["1", "2", "3", "4"], ["5"]]
    midnight = int(datetime(2026, 12, 15, 16, tzinfo=UTC).timestamp())
    assert all(q["time_from"] == midnight and q["time_till"] == midnight + 86399 for q in queries)


@pytest.mark.anyio
async def test_monitoring_endpoints_deliver_pos303_to_viewers(monkeypatch, settings):
    app = create_app()
    app.dependency_overrides[login_manager] = lambda: User(monitoring_only=True)
    monkeypatch.setattr(monitoring_api, "settings", settings)
    items = sample_items()
    history = [{"itemid": "1", "clock": str(int(START.timestamp())), "value": "0"}]

    def call(_, method, params):
        if method == "apiinfo.version":
            return "7.4.10", 1
        if method == "host.get":
            return [{"hostid": "7", "host": "CST-POS303", "status": "0"}], 1
        if method == "item.get" and "key_" in params.get("filter", {}):
            return items, 1
        if method == "history.get" and params["history"] == 3:
            return history, 1
        return [], 1

    monkeypatch.setattr(monitoring, "_zabbix_call", call)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/api/monitoring/summary")
        assert response.status_code == 200
        assert response.json()["pos303"]["summary"] == "門市正常\nERP 異常"
        assert settings.ZABBIX_TOKEN not in response.text
        response = await client.get("/api/monitoring/pos303/history", params={"day": "2026-12-16"})
        assert response.status_code == 200
        assert response.json()[0]["values"] == {"stores": 0}
        assert settings.ZABBIX_TOKEN not in response.text
        invalid = await client.get("/api/monitoring/pos303/history", params={"day": "invalid"})
        assert invalid.status_code == 422
