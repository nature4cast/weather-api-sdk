---
name: n4c-weather
description: 使用 Nature4Cast Weather API 和 n4c-weather Python SDK 查询气象产品、UTC 起报轮次、站点预报或历史预报，估算查询额度并解释结果。适用于指定 Nature4Cast、N4C 或已配置该数据源的请求。
---

## 准备

使用 n4c-weather 2.2.2 或更高版本，从环境读取 WEATHER_API_KEY。Cluster 默认使用 Nature4Cast 的三个 HTTPS 节点。可用 WEATHER_API_URLS 按主、备、历史顺序覆盖全部地址，使用英文逗号分隔。2.2.0 和 2.2.1 需配置三个地址，历史节点使用 https://weather2.nature4cast.com:12443。单节点使用 WEATHER_API_URL。只使用用户信任的 HTTPS 地址或本机回环地址。不要输出密钥、请求头、环境变量清单或含密钥的命令。缺少配置时请用户在运行环境中设置。

## 查询

1. 明确经纬度、产品、变量和时间含义。区分 UTC 起报时间与预报有效时间，后者等于起报时间加预报时效。查询历史预报时标明这是当时发布的预报。需要观测实况时请另选观测数据源。
2. 单节点使用 Weather(url, protocol="v2") 的 sources() 和 cycles(source) 检查权限、变量、单位及轮次。三节点可通过 Cluster 的 nodes[0] 查看主节点、nodes[2] 查看历史目录。目标产品缺失时检查备用目录。
3. 同一时刻比较多个产品选 latest_common。允许不同起报时选 latest_each，并分别标注。指定轮次用 YYYYMMDDHH，日期范围用 start 和 end（YYYYMMDD）。需要完整数据时使用 missing="strict"。
4. 先用 estimate 估算。检查 allowed、estimated_max 和 available。超出用户授权范围时先缩小请求或确认预算。不要为了绕过额度或权限切换节点。
5. 使用原参数执行 query。返回产品、实际起报时间、时效、单位、匹配格点和缺测说明。保留缺失值，不用零代替。按用户时区展示有效时间，并保留 UTC 起报标识。
6. 查询提交后如果超时或中断，记录节点和请求 ID，在原节点核对 usage。结算状态未知时不要在其他节点重新提交。遇到 401、403 或 429 先处理认证、授权或限额。

## Python 示例

```python
from n4c_weather.cluster import Cluster

params = dict(sources=["hres"], cycle="latest_common",
              longitude=102.71, latitude=25.04, variables=["u100"],
              lead_start=1, lead_end=3, missing="strict")
with Cluster() as api:
    plan = api.estimate(**params)
    print(plan["estimated_max"], plan["allowed"], plan["cycles"])
```

用户已授权查询且预算允许时，在同一上下文中调用 `api.query(**params)`。示例中的 u100 是东西向风分量，不能直接作为风速。
