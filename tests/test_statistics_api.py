from datetime import datetime, timedelta, timezone

import pytest


def interval():
    now = datetime.now(timezone.utc)
    return {"from_ts": (now - timedelta(days=65)).isoformat(),
            "to_ts": (now + timedelta(days=65)).isoformat()}


@pytest.mark.parametrize("path", ["/admin/stats/monthly", "/admin/stats/popular", "/admin/overdue"])
def test_statistics_require_administrator(client, auth, path):
    params = {} if path.endswith("overdue") else interval()
    assert client.get(path, params=params).status_code == 401
    assert client.get(path, params=params, headers=auth["student"]).status_code == 403


def test_monthly_excludes_cancellations_and_fills_empty_months(client, auth):
    response = client.get("/admin/stats/monthly", params=interval(), headers=auth["admin"])
    assert response.status_code == 200
    data = response.json()
    assert data["timezone"] == "Asia/Shanghai"
    assert data["total"] == 6
    assert sum(month["reservation_count"] for month in data["items"]) == 6
    assert data["items"][0]["reservation_count"] == data["items"][-1]["reservation_count"] == 0


def test_popularity_counts_actual_pickups_and_overdue_is_time_sensitive(client, auth):
    response = client.get("/admin/stats/popular", params=interval(), headers=auth["admin"])
    assert response.status_code == 200
    assert response.json()["items"] == [{"type_name": "教学相机", "loan_count": 3}]

    now = datetime.now(timezone.utc)
    for observed, expected in [(now, {"DEMO-CAM-003"}),
                               (now + timedelta(days=1), {"DEMO-CAM-002", "DEMO-CAM-003"})]:
        response = client.get("/admin/overdue", params={"as_of": observed.isoformat()},
                              headers=auth["admin"])
        assert response.status_code == 200
        assert {row["asset_code"] for row in response.json()["items"]} == expected


@pytest.mark.parametrize("path", ["/admin/stats/monthly", "/admin/stats/popular"])
def test_statistics_reject_reversed_intervals(client, auth, path):
    params = {"from_ts": "2026-02-01T00:00:00+08:00", "to_ts": "2026-01-01T00:00:00+08:00"}
    assert client.get(path, params=params, headers=auth["admin"]).status_code == 422


def test_overdue_requires_timezone(client, auth):
    response = client.get("/admin/overdue", params={"as_of": "2026-01-01T00:00:00"},
                          headers=auth["admin"])
    assert response.status_code == 422
