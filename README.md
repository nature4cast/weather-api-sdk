# Nature4Cast Weather API SDK

[气象数据服务 API 使用手册（PDF）](docs/weather-api-manual.pdf) · [Python SDK](python/) · [Java SDK](java/) · [AI Agent Skill](skills/n4c-weather/SKILL.md)

使用 Python、Java 或 HTTPS 查询 Nature4Cast 气象预报。手册第 2 章以昆明气温为例，分别演示三种调用方式。第 4、5 章介绍邻域、区域和批量取数。

| 客户端 | 安装来源 | 内置下表地址的起始版本 |
|---|---|---|
| Python 3.10+ | [PyPI · n4c-weather](https://pypi.org/project/n4c-weather/) | 2.2.2 |
| Java 17+ | [Maven Central · com.nature4cast:weather-api-sdk](https://central.sonatype.com/artifact/com.nature4cast/weather-api-sdk) | 0.1.2 |

## 配置

默认只需通过密钥管理器或运行环境注入 `WEATHER_API_KEY`。请确保同一个业务账号已在目标节点开通。请勿将密钥写入代码、命令历史或版本库。

| 优先顺序 | 节点 | 内置地址 |
|---|---|---|
| 1 | 实时主节点 | `https://weather.nature4cast.com` |
| 2 | 实时备用节点 | `https://weather1.nature4cast.com` |
| 3 | 历史节点 | `https://weather2.nature4cast.com:12443` |

Python 的 `Cluster()` 和 Java 的 `new WeatherClient()` 均按以下优先级选择地址。

1. 构造函数显式传入的地址。Python 使用 `Cluster(urls=[primary, standby, history])`，Java 使用 `new WeatherClient(key, primary, standby, history)`。
2. 环境变量 `WEATHER_API_URLS`，按主、备、历史顺序填写三个地址，以英文逗号分隔。空值、缺少节点或地址无效时会报错。恢复默认值请执行 `unset WEATHER_API_URLS`。
3. 上表的三个内置地址。

正常访问公网服务只需配置 API Key。若程序和气象服务在同一台机器上，且本机服务同时提供实时和历史数据，可在启动程序的终端执行：

```sh
base='http://127.0.0.1:8100'
export WEATHER_API_URLS="$base,$base,$base"
```

三个地址都要带协议。只填写可信的 HTTPS 地址或本机回环 HTTP 地址，客户端会向所选服务发送 API Key。上例的三个入口指向同一个服务，本机服务停止时没有其他服务器可切换。修改或取消设置后，从同一终端重新启动客户端。

需要固定单个地址时使用 Python 的 `Weather(url, protocol="v2")` 或 Java 的 `new WeatherClient(key, url)`。Python 的 `Weather()` 读取单数变量 `WEATHER_API_URL`，不使用 `WEATHER_API_URLS`。

<details>
<summary>旧版客户端覆盖历史节点端口</summary>

Python 2.2.1 和 Java 0.1.1 默认使用历史节点的 443 端口，请设置以下环境变量切换到 12443。Python 2.2.0 的 `Cluster()` 读取下列变量，Java 0.1.0 请调用 `new WeatherClient(System.getenv("WEATHER_API_KEY"), System.getenv("WEATHER_API_URLS").split(","))`。

```sh
export WEATHER_API_URLS='https://weather.nature4cast.com,https://weather1.nature4cast.com,https://weather2.nature4cast.com:12443'
```

</details>

## Python 3.10+

```sh
python -m pip install --upgrade n4c-weather
```

使用三节点客户端查询指定位置最新 HRES 起报后第 1 至第 3 小时的 100 米东西向风分量。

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

查询目录和批量下载沿用上述三个地址。用 `sdk.nodes[0]` 查询产品目录，用 `sdk.nodes[2]` 查询历史起报、下载批量数据。断点续传时使用原来的入口。

```python
from n4c_weather.cluster import Cluster

with Cluster() as sdk:
    print(sdk.nodes[0].sources().keys())
    history = sdk.nodes[2]
    print(history.cycles("hres")[-4:])
```

## Java 17+

Maven 项目在 `pom.xml` 的 `<dependencies>` 中添加以下依赖。

```xml
<dependency>
    <groupId>com.nature4cast</groupId>
    <artifactId>weather-api-sdk</artifactId>
    <version>0.1.2</version>
</dependency>
```

Gradle 项目启用 `mavenCentral()` 后，在 `dependencies` 中添加以下依赖。

```kotlin
implementation("com.nature4cast:weather-api-sdk:0.1.2")
```

Java SDK 支持 V2 JSON 查询、估算、产品、轮次和单节点用量。批量二进制流请使用 Python 单节点客户端。

```java
import com.nature4cast.weather.WeatherClient;
import java.util.List;
import java.util.Map;

class Example {
    public static void main(String[] args) throws Exception {
        var api = new WeatherClient();
        var result = api.query(Map.of("sources", List.of("hres"),
                "cycle", "latest_common", "longitude", 102.71, "latitude", 25.04,
                "variables", List.of("u100"), "lead_start", 1, "lead_end", 3,
                "missing", "strict"));
        System.out.println(result.node());
        System.out.println(result.body().get("cycles"));
    }
}
```

构造函数传入单个 URL 时固定节点。三地址模式的 `sources()` 和 `usage()` 读取主节点，`cycles(source)` 读取历史节点。

## 路由与重试

- V2 JSON 的 `estimate` 和 `query` 支持三节点路由。显式轮次中任一轮早于当前 UTC 时间减 168 小时，整单发往历史节点。日期范围取首日最早请求小时，省略 hours 时按 00 UTC 计算。
- 最新和近期查询按主、备、历史顺序调用 `/v2/estimate`。预检发生网络错误或返回 404、409、502、503、504 时尝试下一节点。认证、权限、限流和额度错误直接返回。
- `latest`、`latest_common` 和 `latest_each` 由第一个预检成功的节点解析。当前版本未跨节点比较最新轮次。默认 `mask` 模式允许缺测，要求预检拒绝不完整数据时传 `missing="strict"`。
- `query` 自动预检一次，再在所选节点执行实际查询。已发送的查询不会跨节点重放。Python 单节点传输重试复用幂等键。查询中断后请先核对原节点流水，跨节点切换可能重复计费。
- 三节点客户端连接超时为 3 秒。Python 的 `Cluster` 保存最近一次选择的节点，请勿在多个并发任务间共享实例。

## AI Agent Skill

将 [skills/n4c-weather](skills/n4c-weather/) 整个目录复制到支持 SKILL.md 的客户端技能目录。Codex 可使用 `~/.codex/skills/n4c-weather/`。安装 Python SDK 并配置环境变量后，可请求“使用 $n4c-weather 估算查询昆明站点最新 HRES 未来 3 小时 100 米东西向风分量的用量”。

## 从源码构建

在仓库根目录执行以下命令。请确认 `mvn -v` 显示 JDK 17 或更高版本。

```sh
python -m pip install ./python
mvn -f java/pom.xml install
```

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

维护者可按以下步骤核对发布配置。

1. 在 [PyPI Trusted Publishing](https://pypi.org/manage/account/publishing/) 添加 GitHub 发布者。项目为 `n4c-weather`，所有者为 `nature4cast`，仓库为 `weather-api-sdk`，工作流文件为 `python.yml`，环境为 `pypi`。使用 OIDC，无需保存 PyPI API Token。
2. 在 [Central Portal](https://central.sonatype.com/) 验证 `com.nature4cast` 命名空间，生成用户令牌。将令牌的用户名和密码分别存为 `maven-central` 环境的 `CENTRAL_USERNAME` 和 `CENTRAL_PASSWORD`。发布签名公钥，配置签名专用的 ASCII 装甲私钥 `GPG_PRIVATE_KEY` 和口令 `GPG_PASSPHRASE`。
3. 在 GitHub 仓库设置中限制两个环境只接受相应的发布标签。建议使用标签规则限制创建和修改权限。确认主分支构建通过，再从已审核的提交推送选定标签。

例如，版本文件更新后可分别推送 `python-vX.Y.Z` 或 `java-vX.Y.Z`，将 X.Y.Z 替换为未发布的新版本。请勿复用已发布标签。

## 许可

SDK 和 Skill 采用 [MIT 许可证](LICENSE)。数据访问和 API 用量遵循账号授权。
