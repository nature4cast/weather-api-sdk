import os

from n4c_weather.cluster import Cluster

expected = (
    "https://weather.nature4cast.com",
    "https://weather1.nature4cast.com",
    "https://weather2.nature4cast.com:12443",
)
os.environ.pop("WEATHER_API_URLS", None)
with Cluster(key="test") as client:
    assert client.urls == expected

for value in ("", "https://example.org", "https://a,https://b,"):
    os.environ["WEATHER_API_URLS"] = value
    with Cluster(expected, key="test") as client:
        assert client.urls == expected
    try:
        Cluster(key="test")
    except ValueError:
        continue
    raise AssertionError("Invalid configuration was accepted")
