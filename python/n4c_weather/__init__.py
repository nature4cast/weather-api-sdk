"""HTTP client for the Nature4Cast weather API."""

import json
import os
import struct
import time
import uuid
from datetime import datetime

import httpx


class WeatherError(RuntimeError):
    def __init__(self, code, message, request_id=None, status=None):
        self.code = code
        self.message = message
        self.request_id = request_id
        self.status = status
        super().__init__(f"{code}: {message} ({request_id or '-'})")


class StreamError(WeatherError):
    def __init__(self, error, request_id, key, index):
        super().__init__(getattr(error, "code", "INTERRUPTED"), str(error), request_id)
        self.idempotency_key = key
        self.resume_from = index


def _check(r):
    if not r.is_error:
        return
    r.read()
    try:
        info = r.json()
    except ValueError:
        info = {}
    raise WeatherError(
        info.get("code", "HTTP_ERROR"),
        info.get("message", r.reason_phrase),
        r.headers.get("x-request-id"),
        r.status_code,
    )


class Weather:
    def __init__(self, url=None, *, key=None, timeout=120, protocol="auto"):
        if protocol not in ("auto", "v1", "v2"):
            raise ValueError("protocol 请选择 auto、v1 或 v2")
        self.protocol = protocol
        url = url or os.getenv("WEATHER_API_URL") or "http://127.0.0.1:8100"
        key = key or os.getenv("WEATHER_API_KEY")
        if not key:
            raise ValueError("请配置 WEATHER_API_KEY 或传入 key")
        self.client = httpx.Client(
            base_url=url, timeout=timeout, trust_env=False, headers={"X-API-Key": key}
        )
        self.last_request_id = None
        self.last_usage = None
        self.last_retry_key = None

    def _path(self, path, params):
        v2 = (
            self.protocol == "v2"
            or self.protocol == "auto"
            and (
                path == "/sources"
                or any(
                    s not in ("hres", "ens", "ai-01", "ai-02", "ai-03")
                    for s in params.get("sources", [])
                )
                or "layout" in params
                or params.get("cycle") == "latest_each"
                or params.get("variables_by_source") is not None
                or params.get("lead_start") == 0
                or params.get("lead_end") == 0
            )
        )
        return "/v2" + path if v2 else path

    def __enter__(self):
        return self

    def close(self):
        self.client.close()

    def __exit__(self, *_):
        self.close()

    def _call(self, method, path, **kwargs):
        for attempt in range(2):
            try:
                r = self.client.request(method, path, **kwargs)
                break
            except httpx.TransportError:
                if attempt:
                    raise
                time.sleep(0.25)
        self.last_request_id = r.headers.get("x-request-id")
        _check(r)
        if path.endswith("/query"):
            self.last_usage = int(r.headers.get("x-series-used", 0))
        return r.json()

    def sources(self):
        return self._call("GET", self._path("/sources", {}))["sources"]

    def cycles(self, source, **filters):
        return self._call(
            "GET",
            self._path("/cycles", {"sources": [source]}),
            params={"source": source, **filters},
        )["cycles"]

    def estimate(self, **params):
        return self._call("POST", self._path("/estimate", params), json=params)

    def usage(self, request_id=None):
        return self._call(
            "GET", "/usage", params={"request_id": request_id} if request_id else {}
        )

    def query(self, *, idempotency_key=None, **params):
        self.last_retry_key = idempotency_key or uuid.uuid4().hex
        return self._call(
            "POST",
            self._path("/query", params),
            json=params,
            headers={"Idempotency-Key": self.last_retry_key},
        )

    def batch(self, *, batch_size=32, idempotency_key=None, resume_from=None, **params):
        """Stream arrays. Resume a failed group with the same key and zero-based index."""
        if type(batch_size) is not int or not 1 <= batch_size <= 32:
            raise ValueError("batch_size 需为 1–32")
        if resume_from is not None and not idempotency_key:
            raise ValueError("续取需要原 idempotency_key")
        key = idempotency_key or uuid.uuid4().hex
        self.last_retry_key = key
        self.last_usage = None
        self.last_request_id = None
        headers = {"Idempotency-Key": key}
        if resume_from is not None:
            headers["X-Resume-From"] = str(resume_from)
        progress = {"index": resume_from or 0}
        delivered = False
        for attempt in range(2):
            try:
                with self.client.stream(
                    "POST", self._path("/batch", params), headers=headers, json=params
                ) as r:
                    self.last_request_id = r.headers.get("x-request-id")
                    _check(r)
                    for entry in _decode(
                        r, batch_size, params.get("missing") == "strict", progress
                    ):
                        delivered = True
                        yield entry
                    self.last_usage = progress["used"]
                    return
            except (httpx.TransportError, IOError, WeatherError) as e:
                if isinstance(e, WeatherError) and e.status:
                    raise
                if delivered or attempt or isinstance(e, WeatherError):
                    raise StreamError(
                        e, self.last_request_id, key, progress["index"]
                    ) from e
                headers["X-Resume-From"] = str(progress["index"])
                time.sleep(0.25)


class _Frames:
    def __init__(self, response):
        self.chunks = response.iter_bytes()
        self.left = memoryview(b"")

    def read(self, n):
        result = bytearray(n)
        dest = memoryview(result)
        while dest:
            if not self.left:
                try:
                    self.left = memoryview(next(self.chunks))
                except StopIteration:
                    raise IOError("批量数据流不完整") from None
            size = min(len(dest), len(self.left))
            dest[:size] = self.left[:size]
            self.left = self.left[size:]
            dest = dest[size:]
        return result

    def header(self):
        (length,) = struct.unpack("<I", self.read(4))
        if length > 16 * 1024**2:
            raise IOError("批量数据头超长")
        h = json.loads(self.read(length))
        if "error" in h:
            raise WeatherError(
                h.get("code", "STREAM_ERROR"), h["error"], h.get("request_id")
            )
        return h


def _decode(response, batch_size, strict, progress):
    import numpy as np

    frames = _Frames(response)
    plan = frames.header()
    if plan["format"] == 2:
        yield from _decode_v2(frames, plan, batch_size, strict, progress)
        return
    if plan["format"] != 1:
        raise IOError("未知的批量格式")
    grid = plan["grid"]
    order = np.asarray(grid["order"], dtype=np.intp)
    cells = np.asarray(grid["cells"])
    start = plan["lead_start"]
    progress["index"] = plan.get("start_group", 0)
    for e in plan["entries"]:
        s = e["source"]
        keys = plan["variables"][s]
        last = plan["lead_end"] or e["native_lead_end"]
        if not 1 <= start <= 276 or not 0 <= last <= 276:
            raise IOError("无效的预报时效")
        hours = np.arange(start, last + 1)
        init = datetime.strptime(e["cycle"], "%Y%m%d%H")
        valid = np.datetime64(init, "h") + hours.astype("timedelta64[h]")
        shape = (len(cells), len(hours), len(keys))
        nbytes = 0 if e["missing_cycle"] else len(cells) * len(hours) * len(keys) * 4
        if nbytes > 1024**3 or frames.header().get("nbytes") != nbytes:
            raise IOError("批量数据长度不匹配")
        data = None
        if not e["missing_cycle"]:
            data = np.frombuffer(frames.read(nbytes), dtype="<f4").reshape(shape)
        for i in range(0, len(order), batch_size):
            idx = order[i : i + batch_size]
            y, x = np.divmod(cells[idx], 241)
            if data is None:
                values = np.full((*idx.shape, *shape[1:]), np.nan, dtype="<f4")
            else:
                values = data.take(idx, axis=0)
            mask = ~np.isfinite(values)
            if strict and (data is None or mask.any()):
                raise RuntimeError(f"{s} {e['cycle']} 存在缺测")
            yield {
                **e,
                "group": progress["index"],
                "variables": keys,
                "metadata": plan["metadata"][s],
                "units": plan["units"],
                "timezone": plan["timezone"],
                "ids": grid["ids"][i : i + batch_size],
                "shape": grid["shape"],
                "longitude": 74 + x / 4,
                "latitude": 54 - y / 4,
                "lead_hours": hours,
                "valid_time_utc": valid,
                "missing_leads": hours > e["native_lead_end"],
                "values": values,
                "missing": mask,
            }
        del data
        progress["index"] += 1
    end = frames.header()
    progress["used"] = end.get("charged", end.get("used"))
    if end.get("complete") is not True:
        raise IOError("批量数据未正常结束")


def _decode_v2(frames, plan, batch_size, strict, progress):
    import numpy as np

    progress["index"] = plan["start_group"]
    grids = {}
    for source, grid in plan["grids"].items():
        order = np.asarray(grid["order"], dtype=np.intp)
        x = np.asarray(grid["longitude"], dtype=float)
        y = np.asarray(grid["latitude"], dtype=float)
        if (
            len(x) != len(y)
            or len(x) != len(grid["cells"])
            or order.ndim != 2
            or order.shape != (len(grid["ids"]), int(np.prod(grid["shape"])))
            or (order < -1).any()
            or (order >= len(x)).any()
        ):
            raise IOError("格点索引无效")
        grids[source] = (grid, order, x, y)
    for e in plan["entries"]:
        s = e["source"]
        grid, order, x, y = grids[s]
        if "_table" in e:
            e = dict(e)
            e.update(plan["time_tables"][e.pop("_table")])
        keys = plan["variables"][s]
        hours = np.array(e["lead_hours"], dtype=int)
        if (hours < 0).any() or (hours > 384).any() or (np.diff(hours) <= 0).any():
            raise IOError("预报时效无效")
        valid = np.datetime64(
            datetime.strptime(e["cycle"], "%Y%m%d%H"), "h"
        ) + hours.astype("timedelta64[h]")
        shape = (len(x), len(hours), len(keys))
        size = shape[0] * shape[1] * shape[2] * 4
        header = frames.header()
        if (
            size > 1024**3
            or header["nbytes"] != size
            or header["group"] != progress["index"]
        ):
            raise IOError("批量组编号或长度错误")
        data = np.frombuffer(frames.read(size), dtype="<f4").reshape(shape)
        for j in range(0, len(order), batch_size):
            idx = order[j : j + batch_size]
            ok = idx >= 0
            lon, lat = np.full(idx.shape, np.nan), np.full(idx.shape, np.nan)
            lon[ok], lat[ok] = x[idx[ok]], y[idx[ok]]
            values = np.full((*idx.shape, *shape[1:]), np.nan, dtype="<f4")
            values[ok] = data[idx[ok]]
            mask = ~np.isfinite(values)
            if strict and mask.any():
                raise IOError("返回数据存在缺测")
            cell_ids = np.full(idx.shape, -1, dtype=np.int64)
            cell_ids[ok] = np.asarray(grid["cells"], dtype=np.int64)[idx[ok]]
            d = grid.get("distance_km")
            distance = (
                None
                if d is None
                else np.where(
                    ok, np.asarray(d[j : j + batch_size], dtype=float), np.nan
                )
            )
            yield dict(
                e,
                cell_id=cell_ids,
                grid=grid["grid"],
                distance_km=distance,
                group=progress["index"],
                variables=keys,
                metadata=plan["metadata"][s],
                units=plan["units"],
                timezone=plan["timezone"],
                ids=grid["ids"][j : j + batch_size],
                shape=grid["shape"],
                longitude=lon,
                latitude=lat,
                lead_hours=hours,
                valid_time_utc=valid,
                missing_reasons=e["missing"],
                missing=mask,
                values=values,
            )
        del data
        progress["index"] += 1
    end = frames.header()
    if end.get("complete") is not True:
        raise IOError("批量流未完整结束")
    progress["used"] = end["charged"]
