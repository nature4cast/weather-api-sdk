import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx

from . import Weather, WeatherError

DEFAULT_URLS = (
    "https://weather.nature4cast.com",
    "https://weather1.nature4cast.com",
    "https://weather2.nature4cast.com:12443",
)


def _historical(params, now):
    if params.get("start"):
        hour = min(params.get("hours") or [0])
        cycles = [f"{params['start']}{hour:02d}"]
    else:
        cycles = params.get("cycles") or [params.get("cycle")]
    cutoff = now - timedelta(hours=168)
    return any(
        datetime.strptime(c, "%Y%m%d%H").replace(tzinfo=timezone.utc) < cutoff
        for c in cycles
        if c not in (None, "latest", "latest_common", "latest_each")
    )


class Cluster:
    def __init__(self, urls=None, *, key=None, timeout=120):
        if urls is None:
            configured = os.getenv("WEATHER_API_URLS")
            urls = DEFAULT_URLS if configured is None else configured.split(",")
        self.urls = tuple(u.strip().rstrip("/") for u in urls)
        if len(self.urls) != 3:
            raise ValueError("按主、备、历史顺序配置三个地址")
        for url in self.urls:
            p = urlsplit(url)
            local = p.scheme == "http" and p.hostname in (
                "localhost",
                "127.0.0.1",
                "::1",
            )
            if (
                not p.hostname
                or p.username
                or p.query
                or p.fragment
                or not (p.scheme == "https" or local)
            ):
                raise ValueError("请使用可信 HTTPS 地址或本机回环地址")
        self.nodes = tuple(
            Weather(
                url, key=key, protocol="v2", timeout=httpx.Timeout(timeout, connect=3)
            )
            for url in self.urls
        )
        self.selected = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        for node in self.nodes:
            node.close()

    def _select(self, params):
        self.selected = None
        history = _historical(params, datetime.now(timezone.utc))
        candidates = self.nodes[2:] if history else self.nodes
        for node in candidates:
            try:
                estimate = node.estimate(**params)
            except WeatherError as exc:
                if node is candidates[-1] or exc.status not in (
                    404,
                    409,
                    502,
                    503,
                    504,
                ):
                    raise
            except httpx.TransportError:
                if node is candidates[-1]:
                    raise
            else:
                self.selected = node
                return node, estimate

    def estimate(self, **params):
        return self._select(params)[1]

    def query(self, **params):
        node, estimate = self._select(params)
        if not estimate["allowed"]:
            raise WeatherError("QUOTA", "当前节点额度不足")
        return node.query(**params)
