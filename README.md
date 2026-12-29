# Nature4Cast Weather API SDK

[Python SDK](python/) · [Java SDK](java/) · [AI Agent Skill](skills/n4c-weather/SKILL.md)

三个独立节点共用同一业务 API Key。SDK 在客户端按 UTC 起报时间选择节点。使用前需由服务提供方确认所选节点已开通 HTTPS、账号和气象数据。

## 配置

使用密钥管理器或运行环境注入 `WEATHER_API_KEY`。请勿将密钥写入源代码、命令历史或版本库。以下为三节点 HTTPS 配置示例，按实时主节点、实时备用节点、历史节点排列。

```sh
export WEATHER_API_URLS='https://weather.nature4cast.com,https://weather1.nature4cast.com,https://weather2.nature4cast.com'
```

如果只有一个可用节点，将可信的单个服务地址设置为 `WEATHER_API_URL`。三节点客户端仅允许 HTTPS 或本机回环 HTTP。生产环境请勿通过明文 HTTP 发送 API Key。

## Python 3.10+

在仓库根目录运行 `python -m pip install ./python`。使用三节点客户端执行一次站点预报查询。

```python
from n4c_weather.cluster import Cluster

params = dict(sources=["hres"], cycle="latest_common",
              longitude=102.71, latitude=25.04, variables=["u100"],
              lead_start=1, lead_end=3, missing="strict")
with Cluster() as api:
    result = api.query(**params)
    print(result["cycles"], result["results"]["hres"]["forecasts"])
    print(api.selected.last_request_id, api.selected.last_usage)
```

单节点客户端沿用原有接口，支持 V1、V2、批量二进制流与同节点续传。

```python
import os
from n4c_weather import Weather

with Weather(os.environ["WEATHER_API_URL"], protocol="v2") as api:
    print(api.sources().keys())
    print(api.cycles("hres")[-4:])
```

## Java 17+ 和 Maven

确认 `mvn -v` 显示 JDK 17 或更高版本。在仓库根目录运行 `mvn -f java/pom.xml install`，在应用中添加 Maven 依赖 `com.nature4cast:weather-api-sdk:0.1.0`。当前版本支持 V2 JSON 查询、估算、产品、轮次和单节点用量。批量二进制流请使用 Python 单节点客户端。

```java
import com.nature4cast.weather.WeatherClient;
import java.util.List;
import java.util.Map;

class Example {
    public static void main(String[] args) throws Exception {
        var api = new WeatherClient(System.getenv("WEATHER_API_KEY"),
                System.getenv("WEATHER_API_URLS").split(","));
        var result = api.query(Map.of("sources", List.of("hres"),
                "cycle", "latest_common", "longitude", 102.71, "latitude", 25.04,
                "variables", List.of("u100"), "lead_start", 1, "lead_end", 3,
                "missing", "strict"));
        System.out.println(result.node());
        System.out.println(result.body().get("cycles"));
    }
}
```

构造函数传入单个 URL 时固定节点。三地址模式的 `sources()` 和 `usage()` 读取主节点，`cycles(source)` 读取历史节点。各节点的用量独立。

## 路由与重试

- V2 JSON 的 `estimate` 和 `query` 支持三节点路由。显式轮次中任一轮早于当前 UTC 时间减 168 小时，整单发往历史节点。日期范围取首日最早请求小时，省略 hours 时按 00 UTC 计算。
- 最新和近期查询按主、备、历史顺序调用 `/v2/estimate`。预检发生网络错误或返回 404、409、502、503、504 时尝试下一节点。认证、权限、限流和额度错误直接返回。
- `latest`、`latest_common` 和 `latest_each` 由第一个预检成功的节点解析。当前版本未跨节点比较最新轮次。默认 mask 模式允许缺测，要求预检拒绝不完整数据时传 `missing="strict"`。
- `query` 自动预检一次，再在所选节点执行实际查询。已发送的查询不会跨节点重放。Python 单节点传输重试复用幂等键。查询中断后请先核对原节点流水，跨节点切换可能重复计费。
- 连接超时为 3 秒。Python 的 Cluster 保存最近一次选择的节点，请勿在多个并发任务间共享实例。

## AI Agent Skill

将 [skills/n4c-weather](skills/n4c-weather/) 整个目录复制到支持 SKILL.md 的客户端技能目录。Codex 可使用 `~/.codex/skills/n4c-weather/`。安装 Python SDK 并配置环境变量后，可请求“使用 $n4c-weather 估算查询昆明站点最新 HRES 未来 3 小时 100 米东西向风分量的用量”。

## 本地集成测试

[测试程序](tests/) 仅面向独立的本地 Weather API 实例。准备三个回环地址和专用测试账号，三个实例均需包含当日 00 UTC HRES 的 u100 前两个时效，历史实例还需包含 12 天前 00 UTC 数据。测试会实际消耗测试账号额度，使用回环端口 1 模拟主节点不可达。

```sh
python tests/smoke.py
mvn -f java/pom.xml package dependency:build-classpath -Dmdep.outputFile=target/cp.txt
java -cp "java/target/classes:$(cat java/target/cp.txt)" tests/Smoke.java
```

## 自动构建和发布

主分支提交、拉取请求和手动运行只构建并保存产物。推送正式标签会按语言触发对应的发布任务，标签版本须与包版本一致。已发布版本请递增版本号。

| 目标 | 版本文件 | 标签示例 | GitHub Environment |
|---|---|---|---|
| PyPI | python/pyproject.toml | `python-v2.2.0` | pypi |
| Maven Central | java/pom.xml | `java-v0.1.0` | maven-central |

首次发布前完成以下配置。

1. 在 [PyPI Trusted Publishing](https://pypi.org/manage/account/publishing/) 添加 GitHub 发布者。项目为 `n4c-weather`，所有者为 `nature4cast`，仓库为 `weather-api-sdk`，工作流文件为 `python.yml`，环境为 `pypi`。使用 OIDC，无需保存 PyPI API Token。
2. 在 [Central Portal](https://central.sonatype.com/) 验证 `com.nature4cast` 命名空间，生成用户令牌。将令牌的用户名和密码分别存为 `maven-central` 环境的 `CENTRAL_USERNAME` 和 `CENTRAL_PASSWORD`。发布签名公钥，配置签名专用的 ASCII 装甲私钥 `GPG_PRIVATE_KEY` 和口令 `GPG_PASSPHRASE`。
3. 在 GitHub 仓库设置中限制两个环境只接受相应的发布标签。建议使用标签规则限制创建和修改权限。确认主分支构建通过，再从已审核的提交推送选定标签。

```sh
git tag -a python-v2.2.0 -m "Python 2.2.0"
git push origin python-v2.2.0

git tag -a java-v0.1.0 -m "Java 0.1.0"
git push origin java-v0.1.0
```

## 许可

SDK 和 Skill 采用 [MIT 许可证](LICENSE)。数据访问和 API 用量遵循账号授权。
