# n4c-weather

Nature4Cast 气象 API 的 Python 客户端，支持单节点访问、三节点预检和按 UTC 起报时间路由。

通过环境配置 `WEATHER_API_KEY` 和可信的 HTTPS 地址 `WEATHER_API_URL`。

```python
import os
from n4c_weather import Weather

with Weather(os.environ["WEATHER_API_URL"], protocol="v2") as api:
    print(api.sources().keys())
```

[三节点配置、示例与重试规则](https://github.com/nature4cast/weather-api-sdk#readme)
