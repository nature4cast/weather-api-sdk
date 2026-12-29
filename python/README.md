# n4c-weather

Nature4Cast 气象 API 的 Python 客户端，支持单节点访问、三节点预检和按 UTC 起报时间路由。

```sh
python -m pip install --upgrade n4c-weather
```

从 2.2.2 开始，历史节点使用 `https://weather2.nature4cast.com:12443`。配置 `WEATHER_API_KEY` 后，`Cluster()` 默认使用 Nature4Cast 的三个 HTTPS 节点。可通过 `WEATHER_API_URLS` 按实时主、实时备、历史顺序覆盖全部地址，地址之间用英文逗号分隔。显式传入的 `urls` 优先。

```python
from n4c_weather.cluster import Cluster

with Cluster() as api:
    print(api.estimate(sources=["hres"], cycle="latest", longitude=102.71,
                       latitude=25.04, variables=["u100"], lead_end=3))
```

单节点查询需另设 `WEATHER_API_URL`，指向可信的 HTTPS 地址。

```python
import os
from n4c_weather import Weather

with Weather(os.environ["WEATHER_API_URL"], protocol="v2") as api:
    print(api.sources().keys())
```

[三节点配置、示例与重试规则](https://github.com/nature4cast/weather-api-sdk#readme)
