import os
from datetime import datetime, timezone, timedelta
from n4c_weather.cluster import Cluster
from n4c_weather import WeatherError

urls = os.environ["WEATHER_API_URLS"].split(",")
assert all(u.startswith("http://127.0.0.1:") for u in urls)
past = (datetime.now(timezone.utc) - timedelta(days=12)).strftime("%Y%m%d00")
q = dict(
    sources=["hres"],
    longitude=102.71,
    latitude=25.04,
    variables=["u100"],
    lead_end=2,
    missing="strict",
)
for primary, cycle, expected in [
    (urls[0], "latest", 0),
    ("http://127.0.0.1:1", "latest_common", 1),
    (urls[0], past, 2),
]:
    with Cluster([primary, *urls[1:]] if expected == 1 else None) as api:
        data = api.query(**q, cycle=cycle)
        assert api.selected is api.nodes[expected]
        assert data["results"]["hres"]["forecasts"][0]["values"]["u100"]
        assert api.selected.last_usage == 1
        assert api.selected.usage(api.selected.last_request_id)["used"] == 1
        print(cycle, expected, "OK")

with Cluster(key="invalid-test-only") as api:
    try:
        api.query(**q)
    except WeatherError as exc:
        assert exc.status == 401
    else:
        raise AssertionError("Expected 401")
