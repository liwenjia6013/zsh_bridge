# zsh_bridge → Home Assistant 自定义集成（HACS）· 体验设计 v1

> 阶段 1 设计交付 · 2026-12-22 · 桥设（UI 设计）
> 目标环境：Home Assistant **2026.8.3** · Docker 版（无 Add-on 商店）· 已装 HACS
> 范围：**只做设计文档**。由桥栈在阶段 2 按本文实现 `custom_components/zsh_bridge`；本文不改代码、不改 config/secrets、不 commit/push。

> 仓库整理注（2026-12-22）：旧 standalone `zsh_bridge/` 包、Docker/Web 资产与旧测试已从仓库删除；
> 本文提到的旧 standalone 路径为当时设计背景，当前目录结构见 README。

---

## 0. 一句话方案

把「独立 zsh-bridge 容器 + Web 控制台 + MQTT 自动发现」整条路径撤掉，改成一个 **HACS 可装的 Home Assistant 自定义集成**（domain `zsh_bridge`，目录 `custom_components/zsh_bridge`）：

- HA「添加集成」里用 **Config Flow** 填网关地址 / 网关账号密码 / Tuya localKey，并可**从现有 `config.yaml` 粘贴导入 8 台设备**；
- 配好后 HA 里直接出现 **8 个主实体**：5 台空调 + 地暖 → `climate`（共 6 个）、新风 → `fan`、示例灯 → `light`；窗帘 → `cover`；
- 新增/改设备、改 KNX 映射、改轮询间隔 → 集成页的 **Configure（Options）**；换网关凭据 → **重新配置 / 重新验证**；
- 后台仍走 **KNX 网关 HTTP** + **Tuya LAN 3.5 (6668)**，请求节奏与旧桥一致（**不新增轮询压力**）；全程局域网，不连接任何云端 MQTT；
- 旧 standalone `zsh_bridge/` 包已从仓库删除（git 历史可找回）；本集成是独立副本，不再运行旧包。

### 0.1 关键决策（先看这 8 条）

| # | 决策 |
|---|---|
| D1 | 只做 **custom_components**（HACS 自定义仓库 / 手动拷贝），不做 Add-on；不需要单独容器、不需要 8080 Web 控制台。 |
| D2 | **不再使用 HA MQTT discovery**：没有 `ha_mqtt.py`、不再发 `zhsh/<aid>/*`、不需要 mosquitto / MQTT 集成；`mqtt.*` 与 `web.port` 参数随之作废。 |
| D3 | 设备仍由 **显式设备表** 驱动（`aid` 是唯一键）；不靠自动发现。旧 `config.yaml` 可整段粘贴导入。 |
| D4 | 一个 HA 设备 = 一个主实体；**不额外造 number / switch / sensor 重复实体**（旧 discovery 的 switch+number 合成 climate/fan/light/cover）。 |
| D5 | 轮询改成 **两个 `DataUpdateCoordinator`**：KNX 每个 `gateway.poll_interval`（默认 8s）轮一个 module；Tuya 每个 `tuya.poll_interval`（默认 20s）`status_many` 一次 —— 与旧桥的请求次数一一对应。 |
| D6 | 所有阻塞 I/O（requests / tinytuya socket）在 **executor** 里跑；同一传输用一把 `asyncio.Lock` 串行；`reload/unload` 时能把 coordinator 与 session 收干净。 |
| D7 | 凭据（GW_USER / GW_PASS / GW_DEV / GW_LOCAL_KEY）在 **entry.data**，只在 Config Flow / 重新配置 / 重新验证里录入；Options 只放 params / devices，绝不回显密码。 |
| D8 | **用户明确不要云 MQTT 入口**：集成不建任何云 MQTT 客户端，也不配置主题映射；迁移时旧 bridge 的该入口随旧 bridge 一起停用。 |

---

## 1. 范围 / 非目标

### 1.1 本轮要做的

- 安装：HACS 自定义仓库 + 手动 `custom_components` 两种路径。
- **Config Flow**：网关连接 → Tuya 局域网（可选）→ 确认；可粘贴导入 `config.yaml` 的设备表。
- **Reconfigure / Reauth**：改网关凭据；登录失效时引导重新输入。
- **Options（配置）**：轮询参数；设备表增删改；YAML 整体导入/导出。
- **实体映射**：ac / thermostat / freshair / light / curtain → HA 实体平台、属性、服务。
- **状态刷新与写入**：DataUpdateCoordinator、轮询节奏、不可用、重连、错误文案。
- **迁移切换**：停旧容器 → 导入 → 清理旧 MQTT discovery 实体；回滚步骤。
- **可判定验收清单**（§12，编号）。

### 1.2 明确不做

- Add-on、独立 Web 控制台（8080）、`/api/*` 页面接口、扫描设备页、`config_store.py` 的 Web 保存/rev 机制。
- HA MQTT discovery、`ha_mqtt.py`、mosquitto（这几样可以保留给用户别的用途，但本集成不用它）。
- 新云服务、涂鸦云、云 API；不改 HA 内置组件；不引入新依赖 / 构建步骤（只 pin `tinytuya==1.22.0`；HA 自带 requests / PyYAML 供 YAML 导入）。
- 云 MQTT 入口（用户明确不要）：不建 MQTT 客户端、不做主题映射/Topic 配置、不读取任何云 UID；旧 bridge 的该入口随旧 bridge 一起停用。
- 多网关/多实例调度（同一 `gateway.host` 只允许一个 entry；可加不同 host 的不同 entry，但不在本轮体验承诺内——先按单网关设计）。
- 自动发现新设备（mDNS / UDP / 配网 / KNX 总线扫描）；新设备一律通过 Options 设备表手工加。
- 「当前温度」传感器：现有 config 没有当前温度 DP，**不伪造**（climate 的 current_temperature 留空 / 未知）。
- 旧 MQTT 主题 `zhsh/<aid>/*` 的兼容发布。
- 本轮不做 Ardot / emil-skills 的界面稿：HA 配置界面必须沿用 HA 自己的对话框 / 表单组件（不自定义 CSS、不硬编码设计令牌）。

---

## 2. 集成形态与仓库结构

### 2.1 仓库根（HACS 自定义仓库要求）

```
zsh_bridge/                           # 仓库根（GitHub liwenjia6013/zsh_bridge）
├── README.md
├── hacs.json                         # HACS 元数据（name: "zsh_bridge"）
├── custom_components/
│   └── zsh_bridge/                   # HA 自定义集成（自包含）
│       ├── manifest.json  const.py  __init__.py
│       ├── config_flow.py             # ConfigFlow / OptionsFlow / reauth / reconfigure
│       ├── coordinator.py  entity.py  discovery.py
│       ├── climate.py  fan.py  light.py  cover.py
│       ├── gateway.py  tuya_local.py  validators.py
│       ├── strings.json
│       └── translations/{zh-Hans.json,en.json}
├── docs/                             # design*.md · acceptance*.md · test-report.md · config.example.yaml
└── tests/                            # pytest + HA hass fixture 自动化测试
```

- `manifest.json`（2026.8.3 源码核对）：必填 `domain`、`name`、`codeowners`、`documentation`、`issue_tracker`；自定义集成还**必须** `version`（AwesomeVersion 可读的 SemVer/CalVer）与 `config_flow: true`。建议值：`domain: "zsh_bridge"`、`name: "智好生活桥"`、`version: "1.0.0"`、`integration_type: "hub"`、`iot_class: "local_polling"`、`config_flow: true`；`requirements: ["tinytuya==1.22.0"]`（**必须精确 pin**；不要列 HA 核心自带的 `requests`（2.34.2）与 PyYAML）；可加 `loggers: ["tinytuya"]`；`quality_scale` 可选，不强填。`dependencies: []` 可省略。`documentation` / `issue_tracker` 指向仓库 URL，`codeowners` 填仓库 owner。
- `hacs.json`（仓库根）：**`name` 必填**（`"zsh_bridge"`），可加 `"homeassistant": "2026.8.3"`（最低 HA 版本，只对有 GitHub Release 的仓库生效）；`content_in_root` 默认 false，所以保持 `custom_components/zsh_bridge/` 路径。**HACS 不强制 GitHub Release**（没 release 时用默认分支；有 release 才列出多个版本）；推荐发 `v1.0.0` tag 与 manifest `version` 对齐，但非阻塞。
- 旧 standalone `zsh_bridge/` 包已从仓库删除（git 历史可找回）；HA 不 import 它。新集成把复用的 `gateway.py` / `tuya_local.py` 放在 `custom_components/zsh_bridge/` 内自包含（见 §9 复用清单）。
- 只允许一个 entry 绑定同一 `gateway.host`：Config Flow 用 `await self.async_set_unique_id(host.strip().lower())` + `self._abort_if_unique_id_configured()`（`entry.unique_id` = 归一化 host）。HA 的 reconfigure 要求 unique_id 不变，所以**「重新配置」里 host 只读**；要换网关地址：先 Options → 导出 YAML → 删除集成 → 用新 host 重新添加 → 导入设备表/主题。

### 2.2 数据在 entry 里的分工

| 存储 | 内容 | 谁读谁写 |
|---|---|---|
| `entry.data` | `host`（gateway.host）、`username`（GW_USER）、`password`（GW_PASS）、`gw_dev`（GW_DEV）、`local_key`（GW_LOCAL_KEY） | Config Flow 填；Reconfigure 改凭据（**host 只读**）、Reauth 改密码；**Options 看不到、不回显** |
| `entry.options` | `gateway_poll_interval` 8、`tuya_poll_interval` 20、`devices[]`（原 config.devices 结构） | Options 读写；导入/导出也写这里 |
| `entry.title` | `智好生活桥 (192.168.1.2)` 之类（含 host） | — |

- **不存** `mqtt.*`、`web.port`、`transport` 派生字段（`transport` 由有无 `knx` 推导，与旧 config 一致）；**不存**任何云 MQTT 配置（UID / server / port / 主题表 / 开关）。
- `devices[]` 结构**保持与旧 `config.yaml` 完全同形**（`aid/name/type/module/state_dp/temp_dp/temp_min/temp_max/knx` 或 `cid/dp/...`），这样导入导出/校验可以逐字段复用旧 `config_store` 的规则。`device` 里不需要存 `transport`。
- HA 的 config entry 存在本地 `.storage`；凭据只进不出（日志、页面、诊断都不打印）。与 HA 其它集成同等级的本地存储，不额外加密。

### 2.3 HA 2026.8.3 实测结论（桥栈解包 wheel 核对，已回填）

- **Python**：`homeassistant==2026.8.3` 的 PyPI 元数据 `requires_python >=3.14.2`；项目 `.venv` 是 Python 3.12.14、系统 3.9.6，**都跑不了 HA**。要用 Python 3.14.2。
- **已实测测试环境**：`/tmp/ha_test_venv` = Python 3.14.2 + homeassistant 2026.8.3 + pytest-homeassistant-custom-component 0.13.357 + pytest 9.0.3 + habluetooth 6.26.5；命令 `pytest -o asyncio_mode=auto`（hass fixture 最小 smoke：1 passed）。
  - `pytest-homeassistant-custom-component` **必须 0.13.357**（它 pin homeassistant==2026.8.3；最新 0.13.375 pin 的是 2026.10.4，不要用）。
  - `habluetooth` 必须 **6.26.5**（不固定时 10.0.1 的 `mock_bluetooth_adapters` 会报 `recover_adapter` 不存在）。
- **Docker 路线**：本机 Docker daemon 当前没跑（`docker info` 失败），Docker HA 跑测试**暂不可用**；`docker manifest inspect ghcr.io/home-assistant/home-assistant:2026.8.3` 成功（linux/amd64 + arm64），说明镜像存在。
- **PyPI 与镜像**：直连 pypi 很慢/不稳；阿里云镜像可完整拉下同一个 wheel。测试/构建用 `UV_DEFAULT_INDEX=https://mirrors.aliyun.com/pypi/simple/`；uv 的缓存/安装目录要指向可写目录（如 `UV_CACHE_DIR=/tmp/uv_cache`、`UV_PYTHON_INSTALL_DIR=/tmp/uv_python`）。
- **API 已核（2026.8.3 wheel）**：`ConfigFlowResult` 来自 `homeassistant.config_entries`；OptionsFlow 在 step 里用 `self.config_entry`（**不要**自定义 `__init__` 存 entry）；`OptionsFlowWithReload` 存在（`config_entries.py:4045`），用了它**不能**再跟 config-entry update listener 并用；reconfigure 用 `async_step_reconfigure` + `self.async_update_reload_and_abort(entry, data=...)`；`DataUpdateCoordinator(hass, logger, config_entry=entry, ...)` 有显式 `config_entry` 参数；`ConfigEntry.runtime_data` 可用；`ConfigEntryAuthFailed` 触发 reauth；`UpdateFailed` → `last_update_success=False` → 默认 `CoordinatorEntity.available=False`；翻译运行期只读 `translations/<lang>.json`（至少 `en.json`、`zh-Hans.json`），`strings.json` 是开发/校验源。
- **实体 API**：`ClimateEntityFeature` 有 `TARGET_TEMPERATURE=1` / `FAN_MODE=8` / `PRESET_MODE=16` / `TURN_ON=256` / `TURN_OFF=128`；`LightEntity` **必须**设置 `supported_color_modes`（本设计仅 `ONOFF`）；`CoverEntity` 只声明 `OPEN/CLOSE/STOP`、不做位置。
- **依赖安装**：HA 加载集成前用 `uv` 按 `manifest.requirements` 自动装（`homeassistant/util/package.py` → `install_package`）；缺包安装失败 → 集成不加载。Docker HA 重建容器后依赖要重新下载/缓存。
- **版本后续**：HA 文档说 2026.11 起内置 Marketplace 并屏蔽 HACS 自定义集成；当前用户 2026.8.3 不受影响，**不在本轮范围**。

---

## 3. 安装

### 3.1 HACS 自定义仓库（推荐）

前置：HA 2026.8.3 Docker 已装 HACS；HA 能访问 GitHub（HACS 下载需要；这是安装期联网，不影响运行期本地）。

1. HACS → 右上 `⋮` → **自定义存储库（Custom repositories）** → 仓库地址填 `https://github.com/liwenjia6013/zsh_bridge` → 类别选 **Integration** → 添加。
2. HACS → 搜索 **zsh_bridge**（或「智好生活桥」）→ 打开 → **下载** → （有 GitHub Release 时才出现版本列表，选 `v1.0.0`；没有 Release 用默认分支）→ 下载。HACS 会安装到 `/config/custom_components/zsh_bridge`。
3. 按提示 **重启 Home Assistant**（设置 → 系统 → 重新启动）。
4. 设置 → 设备与服务 → **添加集成** → 搜索 **智好生活桥** / `zsh_bridge` → 进入 §4 的 Config Flow。
5. （推荐）确认 `设置 → 设备与服务 → zsh_bridge` 出现一个集成条目，点进去能看到「配置」与「重新配置」入口。

失败提示（HACS 侧）：下载失败/无法拉取 → 检查 HACS 的 GitHub 连通性；版本列表为空 → **HACS 不强制 GitHub Release**（没有 release 时用默认分支；有 release 才列出多个版本，已确认）；要显示可选版本就发 tag `v1.0.0` 并与 manifest `version` 对齐。`hacs.json` 在仓库根。**在真实 HACS 里的端到端安装未验证。**

### 3.2 手动安装（不依赖 HACS 下载）

1. 从 GitHub 下载仓库 zip（或 `git clone`）→ 把 `custom_components/zsh_bridge/` 整个目录放到 HA 的 `/config/custom_components/zsh_bridge/`。
   - Docker HA：`docker cp custom_components/zsh_bridge <ha容器名>:/config/custom_components/zsh_bridge`（或在 Samba/文件编辑器里拷）。
   - 确认 `<HA>/config/custom_components/zsh_bridge/manifest.json` 存在。
2. 重启 HA（设置 → 系统 → 重新启动）。
3. 设置 → 设备与服务 → 添加集成 → 搜 **智好生活桥** → 进入 §4。

**依赖**：HA 加载集成前用 `uv` 按 `manifest.requirements` 自动装（`homeassistant/util/package.py` → `install_package`）。本集成只精确 pin **`tinytuya==1.22.0`**；**不要列 `requests`**（HA 2026.8.3 核心自带 2.34.2）或 PyYAML（HA 自带）。`tinytuya 1.22.0` 在 Python 3.14.2 下 import 成功；**真实 6668 操作未验证**。Docker HA 需要能访问 PyPI；直连 pypi 慢/不稳，需配阿里云镜像（如 `UV_DEFAULT_INDEX=https://mirrors.aliyun.com/pypi/simple/`）或提前缓存。装不上时 HA 出现 `Unable to install package ...` 通知，集成不加载；先解决依赖再重试。**真实 HA 实例中的自动安装未验证。**

**Python**：HA 2026.8.3 要求 Python **≥3.14.2**（`.venv` 的 3.12 不能跑 HA）；测试环境见 §2.3。

### 3.3 安装后入口

- **设置 → 设备与服务 → 智好生活桥** → 「设备」里有 8 台设备 + 1 个网关 hub 设备（§6.2）。
- 集成卡片右上 `⋯`：**重新配置**（§5.1 / §5.2）、**重新加载**（HA 自带）、**删除**。
- 集成卡片上的 **配置 / Configure** 按钮 → Options（§7）。

---

## 4. 首次配置：Config Flow

入口：设置 → 设备与服务 → 添加集成 → 智好生活桥。

```
选择方式 ──手动──▶ 网关连接 ─▶ Tuya 局域网 ─▶ 确认 ─▶ 完成
   └──从 config.yaml 导入──▶ 粘贴 YAML ─▶(摘要)→ 网关连接 ─▶ Tuya 局域网 ─▶ 确认 ─▶ 完成
```

### 4.1 Step 0 · 选择设置方式（`user` 菜单）

- 标题：`添加智好生活桥`
- 说明：`连接本地的智好生活中枢网关（KNX HTTP + Zigbee 6668）。全程局域网，不经涂鸦云。已有 zsh-bridge 的 config.yaml 可直接导入。`
- 两个菜单项：
  - `手动配置` → §4.2 网关连接
  - `从现有 config.yaml 导入（推荐）` → §4.4 导入

### 4.2 Step 1 · 网关连接（`gateway`）

| 字段 | 来源字段 | 类型 | 必填 | 示例 / 默认 |
|---|---|---|---|---|
| 网关地址 | `gateway.host` | 文本（text） | 是 | `192.168.1.2`（只填 IP 或主机名） |
| 网关用户名 | `GW_USER` | 文本 | 是 | `admin` |
| 网关密码 | `GW_PASS` | 密码（password） | 是 | 不回显 |

- 副标题：`1/2 · 网关连接`；说明：`用网关的 HTTP API（登录后 controlKnx / queryKnx）。地址只填 IP 或主机名，不要带 http:// 或端口。`
- 提交时：用 executor 调一次 `Gateway.login()`（超时 ~6s）验证；**不**因为这一步就发起 6668 连接。
- 错误（`errors["base"]` / `errors["host"]`，中文文案走 translations）：

| error key | 何时 | 文案（zh-Hans） |
|---|---|---|
| `invalid_host` | host 为空 / 带 `http://` / 带端口 / 含 `/` / >253 | `只填 IP 或主机名，例如 192.168.1.2；不要带 http:// 或端口。` |
| `cannot_connect` | login 请求超时 / 连接被拒 / 响应异常 | `无法连接网关。请确认 HA 能访问这个地址，且网关已上电。` |
| `invalid_auth` | HTTP 200 但登录 code ≠ 200 / 用户名密码错误 | `网关登录失败：用户名或密码不正确。` |
| `unknown` | 其它异常 | `发生了未知错误，请查看 HA 系统日志后再试。` |
| abort `already_configured` | 该 host 已有 entry | `这个网关已经配置过了。` |

- 成功后进入 §4.3（Tuya）；Tuya 步骤完成后进入 §4.5 确认。

### 4.3 Step 2 · Zigbee 局域网（`tuya`）

| 字段 | 来源 | 类型 | 默认 |
|---|---|---|---|
| `启用 Zigbee 本地协议（Tuya 6668）` | — | 布尔 | 开（导入内容里有 cid 设备时强制建议开） |
| `网关设备 ID (GW_DEV)` | `GW_DEV` | 文本 | 空 |
| `localKey (GW_LOCAL_KEY)` | `GW_LOCAL_KEY` | 密码 | 空 |

- 副标题：`2/2 · Zigbee 局域网（Tuya 6668）`
- 说明：`灯 / 窗帘通过网关 6668 端口的 Tuya LAN v3.5 控制。localKey 见网关/涂鸦网关信息。没有 Zigbee 设备可关闭这一步。`
- 校验：开 → 两项都必填；`gw_dev` 空 → `errors["gw_dev"] = 请填写网关设备 ID（GW_DEV）。`；`local_key` 空 → `errors["local_key"] = 启用 Zigbee 需要 localKey（GW_LOCAL_KEY）。`。
- **这里不实际连接 6668**（避免配置途中和旧 bridge 抢连接）；首次 setup 的 coordinator 才会用。
- 关 → 不要求这两个字段，也不创建 TuyaCoordinator；以后可在「重新配置」里补。

### 4.4 导入路径 · 从现有 config.yaml 导入（`import_yaml`）

**路径（两种都可）**：

1. **粘贴**（必做）：一个多行文本框 `config_yaml`，标题「粘贴 config.yaml 全文」。
2. **从 HA 本地文件读**（可选 helper）：若 `/config/zsh_bridge_import.yaml` 存在，勾选「从 `/config/zsh_bridge_import.yaml` 读取」后可空着文本框提交。说明里给路径；该文件由用户从旧部署目录复制过来（HA 容器看不到 NAS 其它路径）。

说明文案：`把旧部署里的 config/config.yaml 全文粘贴进来。只读取 devices / gateway.poll_interval / tuya.poll_interval；mqtt、web 段会被忽略（新集成不用它们）。凭据不在这里——下一步会单独填。`

- 解析成功后显示**摘要步骤**（不是直接保存）：
  `解析成功：8 台设备（5 ac · 1 thermostat · 1 freshair · 1 light），KNX 轮询 8 秒、Zigbee 轮询 20 秒。`
  以及 warning 列表（如有）：
  - `设备 ac1 的 KNX 映射里 dp 1 的 addr 格式不对，已跳过该设备？` → **阻断**（见下）
  - 重复 aid、缺 name 等 → 阻断。
- error（留在 YAML 步骤，不清用户输入）：

| error key | 文案 |
|---|---|
| `invalid_yaml` | `config.yaml 不是有效的 YAML：{错误行}。请检查缩进或粘贴是否完整。` |
| `invalid_import` | `导入内容里没有 devices 列表（或不是列表）。请粘贴完整 config.yaml。` |
| `invalid_devices` | `设备表校验失败：{第 1 条原因}（共 N 条）。请到旧 config.yaml 修正后重试。` |

- 导入成功后：`gateway.host` 预填到下一步的网关地址；`gateway.poll_interval / tuya.poll_interval / devices` 留在 pending options；用户继续走 §4.2 网关连接 → §4.3 Tuya → §4.5 确认 → 创建。
- **导入的可选路径等价**：任意时刻可用 Options →「从 config.yaml 导入 / 导出」重新导入（§7.4）；Config Flow 里的导入只是首发便利，不另开一条规则。
- 未导入/手动走完：设备表默认空；确认页提示 `设备表为空：完成后到 集成 → 配置 → 设备表 添加设备。`

### 4.5 确认（`confirm`）与创建

- 摘要（只读，不回显密码）：
  - `网关：192.168.1.2 · 登录验证通过`
  - `Zigbee 局域网：已启用（gw_dev …abcd）` / `未启用`
  - `设备：8 台（KNX 7 · Zigbee 1）` / `设备表为空，稍后到 Options 添加`
- 提交 → `async_create_entry(title="智好生活桥 (192.168.1.2)", data=…, options=…)`。
- HA 立即 setup：首轮 coordinator 刷新失败 → `ConfigEntryNotReady`（HA 显示「设置失败，将自动重试」，不是崩溃）；凭据被拒 → `ConfigEntryAuthFailed` → 触发 §5.2 reauth。
- 成功后：设置 → 设备与服务 → 智好生活桥 → 8 个设备 + 1 个网关 hub；实体数 = 8 个主实体（当前 config：`climate`×6、`fan`×1、`light`×1）。
- **不要求重启 HA** 才能看到实体（安装后本身要重启一次）。

---

## 5. 凭据的修改：重新配置 / 重新验证

### 5.1 重新配置（Reconfigure）

入口：集成条目 `⋯` → **重新配置**。

- 一个表单，回填非敏感项：网关地址（host，**只读**）、网关用户名（GW_USER）、GW_DEV；密码 / localKey 留空 = **保持原值**（不显示原值）。
- 可写字段：`username`、`password`、`gw_dev`、`local_key`（`host` 只读显示：unique_id=host，HA reconfigure 要求 unique_id 不变）；如果只改其中一项，其余留空。
- 提交 → 用新值调一次 `Gateway.login()`（username/password 等改为新值时）：
  - 通过 → 更新 `entry.data` → reload entry（coordinator 停旧起新）→ HA 回集成页。
  - 失败 → 表单 error 同 §4.2 的 `cannot_connect` / `invalid_auth`，**不写入**。
- 说明：`这里改连接凭据（账号 / 密码 / Tuya localKey）；网关地址只读（要换地址：导出 YAML → 删除集成 → 新 host 重新添加 → 导入）。轮询、设备表在「配置」里改。`
- `host` 在重新配置里只读（unique_id = host，HA 的 reconfigure 要求 unique_id 不变）；要改网关地址按说明删集成重建（由 `_abort_if_unique_id_configured` 阻止重复 host）。
- 2026.8.3 实现：`async_step_reconfigure` + `self._get_reconfigure_entry()` + `self.async_update_reload_and_abort(entry, data=...)`（源码确认可用）；`ConfigFlowResult` 从 `homeassistant.config_entries` 引入。
- 重新配置完成即生效（reload），**不需要重启 HA**。

### 5.2 重新验证（Reauth）

- 触发条件：`ConfigEntryAuthFailed`（闸关登录失败，或 coordinator 连续的 401/登录拒绝）。
- HA 在集成卡片显示「重新验证」→ 弹一个只问密码的步骤（用户名只读展示）：`网关登录凭据已失效，请重新输入网关密码。`
- 输入正确的密码 → 校验登录 → 更新 `entry.data` → reload；取消 → entry 保持 failed（实体不可用）直到下次验证成功。
- 用户名也要改时：走 §5.1 重新配置。
- 密码不会被写进日志/诊断。

---

## 6. 实体映射

### 6.1 8 台设备 → HA 实体（当前 `config.example.yaml`，8 台）

| aid | name | type | 传输 | HA 主实体平台 | 状态来源 | 可用服务（HA 标准动作） |
|---|---|---|---|---|---|---|
| ac1–ac5 | 空调1–5 | ac | KNX | `climate` ×5 | `state_dp=1` 开关；`2` 设定温度；`4` 模式；`5` 风档 | `climate.turn_on` / `turn_off` / `set_temperature` / `set_hvac_mode` / `set_fan_mode` |
| dinuan | 地暖 | thermostat | KNX | `climate` ×1 | `state_dp=1`；`32` 设定温度 | `climate.turn_on/off`、`set_temperature`、`set_hvac_mode`（off / heat） |
| xinfeng | 新风 | freshair | KNX | `fan` ×1 | `state_dp=39` 开关；`102` 风档（1/3/5） | `fan.turn_on/off`、`set_preset_mode`（low / medium / high） |
| light1 | 示例灯 | light | Zigbee | `light` ×1 | `dp=25`（= state_dp）开/关 | `light.turn_on/off` |
| curtain（配置里是注释示例，将来加） | 示例窗帘 | curtain | Zigbee | `cover` | `dp=1`（= state_dp）`open`/`close`/`stop` | `cover.open_cover` / `close_cover` / `stop_cover` |

**合计**：当前 8 台 = **6 climate + 1 fan + 1 light = 8 个主实体**（每个 aid 恰好一个主实体，不额外造 number/switch/sensor 重复实体）。加一台窗帘 → +1 `cover`。**旧 MQTT discovery 里的 switch + number + 2 个 sensor 不再存在。**

### 6.2 Device Registry / DeviceInfo / 命名

**网关 hub 设备**（每个 entry 一个）：

```python
DeviceInfo(
    identifiers={(DOMAIN, f"{entry.entry_id}_gateway")},
    name=f"智好生活桥（{entry.data['host']}）",
    manufacturer="智好生活",
    model="中枢网关 HC5（KNX HTTP + Tuya 6668）",
    sw_version=INTEGRATION_VERSION,
)
```

**每台设备**（每 aid 一个 DeviceInfo）：

```python
DeviceInfo(
    identifiers={(DOMAIN, f"{entry.entry_id}_{aid}")},
    name=dev["name"],                    # 例如 "空调1"
    manufacturer="智好生活",
    model=TYPE_LABEL[dev["type"]],       # 空调 / 地暖 / 新风 / 灯 / 窗帘
    via_device=(DOMAIN, f"{entry.entry_id}_gateway"),
    sw_version=INTEGRATION_VERSION,
)
```

- **`has_entity_name = True`**，主实体 `_attr_name = None` → 实体显示名 = 设备名（例如「空调1」）；HA 会按自己的语言显示实体的 domain 图标与状态。
- **`unique_id = f"{entry.entry_id}_{aid}"`**（在各自平台内唯一即可；跨平台同用也一样唯一）。**不用 name、不用可变的 aid 重命名**。
  - `aid` 是唯一键；Options 里**不允许改已有设备的 aid**（创建后可改 name/type/mapping，不可改 aid）。要换 aid 就删除旧设备再新建（旧实体会被清掉）。
  - 不用旧 MQTT 的 `zhsh_<aid>` 作为 unique_id（平台不同、已弃用）。
- **entity_id 由 HA 根据实体名生成（如 `climate.` + 名称 slug）——设计不写死 entity_id**；用户可在 HA 实体设置里改。唯一稳定锚点是 unique_id。
- device registry：8 个设备记录 + 1 个 hub（`via_device` 归属）；无 area（HA 里用户自行分配区域）；`entry_id` 与设备的关联由 `device_info` 自动完成。
- 命名冲突：name 重名允许（HA 会自动加 `_2` 后缀），aid 唯一是硬约束。

### 6.3 每类设备的平台能力与属性

#### ac → `climate`

| 能力 | 映射 |
|---|---|
| 开关 | `state_dp`（"1"）：true→运行，false→`HVACMode.OFF` |
| `hvac_modes` | `[off, auto, cool, dry, heat, fan_only]`；对应 dp 4 值：auto=2, cool=3, dry=0, heat=1, fan_only=9（来自 config 注释） |
| `target_temperature` | `state[temp_dp]`（默认 "2"），范围 `temp_min`–`temp_max`（16–32），步长 1 |
| `target_temperature_step` | 1；`temperature_unit = CELSIUS` |
| `fan_modes` | `low` / `medium` / `high` → dp 5 值 1 / 3 / 5；`fan_mode` 由 state 反推（0/2/4 等未知值→None） |
| `current_temperature` | **不提供**（无对应 DP；未填时 HA 显示「未知」，不伪造 24℃） |
| supported features | `ClimateEntityFeature.TARGET_TEMPERATURE`（1）、`FAN_MODE`（8）（若映射存在）；可选 `TURN_ON`（256）/`TURN_OFF`（128）。2026.8.3 源码已确认这些常量 |

- `set_temperature`：`controlKnx(temp_dp 的 addr, type, int(temperature))`；越界（不在 temp_min..temp_max）→ `ServiceValidationError`，文案 `目标温度需在 16–32°C 之间。`（数值取该设备配置）。
- `set_hvac_mode("off")` → `state_dp=false`；选其它模式 → 若当前是 off 先 `state_dp=true`，再写模式 dp 4 的对应整数。失败的写会抛 `HomeAssistantError`。
- `set_fan_mode("low"|"medium"|"high")` → 写 dp 5（1/3/5）。
- `turn_on` → state_dp true；`turn_off` → false（不受 mode 状态影响）。
- 属性暴露 `state_attributes`：`hvac_modes`、`fan_modes`、`min_temp`、`max_temp`、`temperature`；不额外暴露调试 dps（可选 attr `zsh_dps`，默认不放）。

#### thermostat（地暖）→ `climate`

- `hvac_modes = [off, heat]`；`target_temperature` 用 `temp_dp`（"32"），范围 5–35；无 fan / 无 mode dp（config 里只有 dp1、32）。
- 服务：`climate.turn_on/off`、`set_temperature`、`set_hvac_mode`（off / heat）。
- 可选属性：无 current_temperature（如果未来 config 能给出当前温度映射，再添加；本轮不造）。

#### freshair（新风）→ `fan`

- 状态：`state_dp`（"39"）true → on；false → off。
- 风档：dp 102：`low=1, medium=3, high=5` → `preset_modes = ["low","medium","high"]`；`preset_mode` 由 state 反推。
- 支持：`turn_on/off`、`fan.set_preset_mode`。也可以给出 `percentage`（33/67/100 ↔ 1/3/5）；若实现较复杂可只做 preset_mode（**设计以 preset_mode 为准**）。
- 无 oscillation/direction。

#### light（示例灯）→ `light`

- 仅 on/off：`state_dp`（"25"，与 dp 同）true→on。
- `supported_color_modes = {ColorMode.ONOFF}`，无亮度（不提供 brightness）；服务 `light.turn_on/off`。
- 不用 `switch` 平台来表示灯（语义更准，仍保留开关能力）。

#### curtain（窗帘）→ `cover`

- `device_class = COVER.CURTAIN`；`supported_features = OPEN | CLOSE | STOP`。
- 读 `state[state_dp]`（dp=1）：`open` → 打开；`close`/false → 关闭；`stop` → 保持最近一次状态（不编造位置）。不提供 `current_cover_position`/tilt（没有位置反馈）。
- 服务：`cover.open_cover` → `set_dp(cid, dp, "open")`；`close_cover` → `"close"`；`stop_cover` → `"stop"`。
- 经 KNX 的 curtain 理论上也可配置，但配置示例中 curtain 是 Zigbee；设计不排除。
- **开合反向（per-device `invert`，默认关；见 `docs/design-curtain-invert.md`）**：`device["invert"]` 为 true 时
  `open_cover` 发 `set_dp(cid, dp, "close")`、`close_cover` 发 `"open"`、`stop_cover` 仍 `"stop"`；
  `is_closed` 先按上表原语义算出 `closed` 再取反（`stop` 直接返回已按 invert 计算过的 `_last_is_closed`，不二次翻转）。
  `invert` 缺省/false 与上表原行为一致；只在 cover 实体层处理，不改 coordinator 的 dp1 原值映射 / 无 position。

### 6.4 `state` 值怎么读（沿用旧 core 语义）

- KNX：`queryKnx(module)` 返回 `{dp: raw}` → 按 `knx[dp].type` 归一：type 0 → bool；type 1/2 → int（能转就 int，不能保留原值）。DP 2/32 这类温度值同样是 int。
- Tuya：`status_many(cids)` 的 `dps` → 按 `dp` 取值；curtain 的 `open/close/stop` 字符串；灯用 bool。
- `state_dp` 是主状态（开/关/窗帘值）；`temp_dp` 是设定温度；`mode_dp=4`、`fan_dp=5`、`freshair_speed_dp=102` 用默认约定读取（**由 config 的 knx 映射键推算，不新增配置项**）。
- 若某 dp 在本次回报里缺失：保留上次值（首次则 None/unknown），不把它当 0/false。
- 不把原始 dps 写进 `entity.extra_state_attributes` 的大 JSON（避免属性爆炸）；如需调试，写 HA 日志 `logger: custom_components.zsh_bridge: debug`。

### 6.5 可选：便捷服务

HA 的标准服务已经覆盖控制（`climate.*` / `fan.*` / `light.*` / `cover.*`），**不要求**自定义 service。可以不注册；若桥栈愿意可额外提供：

- `zsh_bridge.set_dp`（aid, dp, value）：给高级用户；只接受本文设备表里的 aid/dp → 与旧 `core.execute` 等价。
- `zsh_bridge.rescan`（重新加载 coordinator）？

**本轮不依赖这些服务**（可选项，验收不检查）。

---

## 7. Options：参数 / 设备表的编辑

入口：集成卡片 → **配置 / Configure** → Options Flow。

### 7.1 Options 首页（菜单）

标题：`智好生活桥 · 配置`；说明：`轮询参数、设备表。改完立即生效（集成自动重载），不需要重启 HA。凭据请用「重新配置」。`

菜单项（HA `async_show_menu`，显示数字）：

1. **轮询参数**（`params`）
2. **设备表（8 台）**（`devices`）
3. **从 config.yaml 导入 / 导出**（`yaml`）
4. **完成 / 取消**（`close`）

- 每次修改提交完成后回到这个菜单（HA OptionsFlow 可循环）；HA 的「完成」关闭流程后入口更新选项并触发 reload。
- **后续追加注（不改上面 4 项与 118 条旧编号）**：后续迭代在 `params` / `devices` 后依次加了
  `scan`（`docs/design-discovery.md`）、`monitor`（`docs/design-monitor*.md`）与 `homekit_sync`
  （`docs/design-homekit-sync.md`）。当前实际菜单是 6 个工作项 + 完成：
  `params / devices / scan / monitor / homekit_sync / yaml / close`。`homekit_sync` 只读/只改
  HomeKit config entry 的 `options.filter`（`include_entities` / `exclude_entities` 的 zsh 实体条目，
  不改 `include_domains`、不动美的排除项、不给 zsh 加新存储字段）；`docs/design-homekit-sync.md` 的
  U-01…U-50 是这一页的逐条验收。
- **不需要 reconfigure flow** 来改设备/轮询；只有网络凭据用「重新配置」。**不需要** HA 重启。
- Options 与 Config Flow 用同一批 validator（同一套中文错误文案），不复制两套校验。
- **2026.8.3 OptionsFlow 实现约束**：step 里用 `self.config_entry`（不要自定义 `__init__` 存 entry）；可用 2026.8.3 的 `OptionsFlowWithReload`（`config_entries.py:4045`），`async_create_entry` 后自动 reload；**用了它就不要再挂 config-entry update listener**（二选一）。菜单 / 动态表单 / voluptuous 校验在 2026.8.3 可用。

### 7.2 轮询参数（`params`）

| 字段 | options key | 类型 | 校验 | 默认 |
|---|---|---|---|---|
| KNX 轮询间隔（秒） | `gateway_poll_interval` | 整数 | 2–3600 | 8 |
| Zigbee 轮询间隔（秒） | `tuya_poll_interval` | 整数 | 2–3600 | 20 |

- 说明：`KNX 每隔 X 秒查询一个 module（多个模块轮流）；Zigbee 每隔 Y 秒 status_many 一次。改后立即 reload 生效。`
- 错误文案：`轮询间隔需为 2–3600 的整数。`
- **旧 10 参数中只保留这 2 个**：`web.port`、`mqtt.*` 在新集成没有意义（没有 Web 控制台、没有 MQTT discovery），不出现在界面也不存；原云 MQTT 相关参数也随该入口一并移除。
- 不提供「立即重启」「热重载容器」。
- **与 HA 规范的取舍（要知会）**：HA 的 Options flow 指南建议「轮询间隔由集成自己定，不暴露给用户」（appropriate polling）。这里保留可调，是因为旧桥的 `gateway.poll_interval` / `tuya.poll_interval` 是既有参数、用户本轮也点名要「参数（轮询间隔等）」；界面文案写成「一般不用改，默认 8 / 20 秒」。之后若按 HA quality scale 收紧，可改成只读隐藏配置，不影响其它 UX。参考：<https://contributors.home-assistant.io/core/integrations/options-flow/>。

### 7.3 设备表（`devices`）

选一台设备或新增（HA `SelectSelector` 下拉）：

- 选项：`➕ 新增设备…` + 每台一行 `空调1（ac1）` / `示例灯（light1）`。
- 选中已有 → 编辑表单；选中新增 → 先选传输（Zigbee / KNX）→ 对应表单。
- **aid 在已有设备上只读**（字段 disabled/仅显示）；说明：`aid 是唯一 id，改了会变成另一台设备。要改 aid：删除后重建。`
- 编辑表单顶部显示 `aid: ac1 · 类型: ac · 传输: KNX`。

**共用字段**

| 字段 | 校验 |
|---|---|
| 名称 `name` | 必填，1–64 字 |
| 类型 `type` | 下拉：空调 ac / 地暖 thermostat / 新风 freshair / 灯 light / 窗帘 curtain（只这 5 类） |
| 传输 `transport` | 下拉 KNX / Zigbee（对应 knx 段 / cid+dp；切换传输时另一侧字段清空，需确认） |

**KNX 表单**：`module`（必填、字符串）、`state_dp`（必填、须在 knx 键中）、`temp_dp`（可选，须在 knx 键中）、`temp_min` / `temp_max`（有 temp_dp 时 0 ≤ min < max ≤ 50）、**`knx` 映射（多行 YAML/JSON 文本框）**：

```yaml
"1": {addr: "12/1/0", type: 0}
"2": {addr: "12/4/0", type: 2}
"4": {addr: "12/2/0", type: 1}
"5": {addr: "12/3/0", type: 1}
```

  - 说明：`DP → {addr, type}。type：0 开关 · 1 枚举 · 2 数值。地址格式 12/1/0（段/段/段）。`
  - 不接受空的 `knx`；DP 键需数字字符串；DP 不重复；addr 需 `^\d+/\d+/\d+$`；type ∈ {0,1,2}。

**Zigbee 表单**：`cid`（必填）`dp`（必填，数字字符串）`state_dp`（默认 = dp）`temp_dp` / `temp_min` / `temp_max`（可选，规则同上）。

**窗帘字段**：`type == curtain` 的 `device_edit` 表单（KNX / Zigbee 都一样）在 `delete_device` 前多一个
`invert`（BooleanSelector，label `开合反向（窗帘）`，默认 `bool(dev.get("invert"))`）；非 curtain schema 完全没有该字段。
`invert` 只对 `type=="curtain"` 生效，canonical 只在 `invert: true` 时写入该 device dict（false/缺省不写 key）；
`normalize_device` 只认 bool True 并丢弃非 curtain 的 invert；`curtain→其它` 同次提交丢弃、`其它→curtain` 同次提交默认关
（保存后再编辑才出现 checkbox）。

**校验文案（options 表单字段 errors）**

| 条件 | 文案 |
|---|---|
| `aid` 非法 | `aid 只能包含字母、数字、- 和 _，且不能包含空格（最长 48 位）。` |
| `aid` 重复 | `aid 已存在：{aid}。` |
| name 空 | `请填写设备名称。` |
| KNX 映射空 / 解析失败 | `请至少添加一条 KNX 映射；格式：1: {addr: "12/1/0", type: 0}` |
| KNX DP 重复 / 非法 | `DP {dp} 重复。` / `DP 必须是数字字符串。` |
| KNX 地址非法 | `KNX 地址格式应为「段/段/段」，例如 12/1/0。` |
| `state_dp` / `temp_dp` 不在映射 | `state_dp 必须是 KNX 映射里的 DP 键。` / `temp_dp 必须是 KNX 映射里的 DP 键。` |
| 温度范围 | `温度范围需满足 0 ≤ 最低 < 最高 ≤ 50。` |
| Zigbee cid / dp | `请填写 cid（Zigbee 节点 id）。` / `dp 必须是数字字符串，例如 25。` |
| 同一 cid 多 aid（warning 不阻断） | `同一 cid 已被 N 个 aid 使用，确认是否多回路。` |

**删除设备**：编辑表单底部勾选 `删除此设备` → 确认步骤（危险操作）：`删除 空调1（ac1）？`。
- 删除后该 aid 的主实体在 reload 后消失；不能撤销（除非重新添加同 aid）。

**传输切换**：确认文案 `切换传输会清空另一侧的映射字段（knx 或 cid/dp）。`，确认后清空；取消不动。
**类型切换**：提示 `改类型会换 HA 实体平台（例如 switch → climate），原实体会被重新创建。`

**新设备默认**：`transport = Zigbee`（只需 cid + dp，最容易；KNX 需填映射）。也可先选 KNX。

### 7.4 从 config.yaml 导入 / 导出（`yaml`）

- 一个多行框：`把 config.yaml 全文粘贴到这里`；说明 `导入会整体替换当前设备表（不是合并），并采用 gateway.poll_interval / tuya.poll_interval。`
- **先预览后确认**：
  - 解析成功显示：`设备 8 → 9（新增 1 · 修改 0 · 删除 0）；轮询 8s → 11s`
  - 再给一个确认步骤：`确认替换？当前设备表将被覆盖。` [取消][确认]
  - 若校验失败：`config.yaml 不是有效的 YAML…` 留在原步骤，用户输入保留。
- **导出**：页面显示当前 options 的 `devices + 2 个轮询参数` 的 YAML 纯文本（不包含凭据）；用户复制。
  - 导出字符串可重新被导入（往返一致）。
  - 备注：旧 config.yaml 的 `mqtt`/`web` 段被忽略，导出时不会出现。
- 导入的等价规则与 Config Flow 里的导入共用同一个解析器。

### 7.5 Options 保存后

- 写入 `entry.options` → **`OptionsFlowWithReload` 自动 reload**（或 `async_create_entry` 后由 HA 调 reload；不要再用 `entry.add_update_listener` 作为第二条触发，两者只能二选一，否则会 reload 两次）→ coordinators 重建（首次刷新）→ 实体平台 reload。
- 已验证/实体 unique_id 不变 → 实体 ID 保留；新设备新增实体；删掉设备不再有实体。
- **不重启 HA**；旧 Web 的「保存后需重启容器」不再适用。
- 表单校验失败不丢输入；错误显示在字段下（HA 标准 errors）。

---

## 8. 状态刷新、轮询与错误处理

### 8.1 两个 DataUpdateCoordinator（与旧桥同节奏）

```
KnxCoordinator:   update_interval = gateway_poll_interval (默认 8s)
   每次 _async_update_data:
     if no KNX device: return cached (不发起请求)
     module = modules[轮转下标]; 下标=(下标+1)%len(modules)
     data = await executor(gateway.query_knx(module))
     if data is None: raise UpdateFailed("queryKnx 无响应")
     把 data 按 DP 语义归一 → 更新 state
     返回 coordinator.data

TuyaCoordinator:  update_interval = tuya_poll_interval (默认 20s)
   每次 _async_update_data:
     if no Zigbee device: return cached
     res = await executor(tuya.status_many(sorted(cids)))
     if not res: raise UpdateFailed("status_many 无响应")
     把 dps 更新到 state
```

- **请求压力对比**（当前 config：7 个 KNX module、1 个 Zigbee cid）：
  - 旧桥：每 8s 一次 `queryKnx(一个 module)`，每 20s 一次 `status_many(全部 cid)`，另有 3s Web 轮询（`/api/status` 只是内存读，无网关请求）。
  - 新集成：**相同** 8s 一次 `queryKnx(一个 module)`、20s 一次 `status_many`；**没有** 3s Web 轮询 / `/api/status` / MQTT discovery 发布。
  - 每 60s：KNX ≈7.5 次，Tuya ≈3 次（按 8s/20s）。`选项`改间隔后按新间隔。
  - **不因实体数量增加请求**：一个 coordinator 刷新一次更新所有订阅实体（`CoordinatorEntity`），无 per-entity polling。
  - 命令（set_temperature 等）后**不额外全局刷新**：成功时把归一后的值写入本地 state 并 `async_update_listeners()`（即时反馈），下一次定时轮询校准。**不新增 timer**。
- 两个 coordinator 的 `data` 可以是共享的 `dict[aid, state]` 或各自数据；实体按自己的 transport 选 coordinator。
- **2026.8.3 构造**：`DataUpdateCoordinator(hass, logger, config_entry=entry, name="zsh_bridge knx", update_interval=timedelta(seconds=gw_interval))`——构造器有显式 `config_entry` 参数；`hass.data`/`ConfigEntry.runtime_data` 都可作运行时容器（推荐 `runtime_data`）。
- 启动：每个 coordinator `async_config_entry_first_refresh()`；任一失败 → `ConfigEntryNotReady`（HA 自动重试，不要程序里死循环 sleep）。
- **初始状态**：尚未 poll 到的实体 state 为 unknown；不要用 0/false 冒充。KNX 轮转第一圈（7 module × 8s ≈56s）内逐步有值；期间实体显示「未知」不是「关」。
- **设置修改**：poll interval / devices 变 → `entry.async_reload` → coordinator 重建；首次刷新会把能看到的状态补齐。

### 8.2 不可用 / 重连 / 错误

| 情况 | 表现 | 恢复 |
|---|---|---|
| 单次 KNX 查询 None / 超时 | 该 coordinator `UpdateFailed` → 它的全部 KNX 实体 `unavailable`；保留上一次 data | 下一次定时刷新成功即恢复；无需手工 |
| Tuya `status_many` 返回空 | 同上（Zigbee 全部 unavailable） | 同上 |
| 网关登录被拒（401 / login code≠200） | `ConfigEntryAuthFailed` → HA 集成卡「重新验证」入口 | 走 §5.2，重新输入密码成功后恢复 |
| 启动时连不上 | `ConfigEntryNotReady` → HA「设置失败，将自动重试」 | HA 自动重试（不用手动） |
| 单个设备读不到（缺 dp） | 不标记整套不可用；该设备的该属性保留上次或 `unknown` | 下次成功回报后自动更新 |
| 写命令失败（controlKnx/set_dp false） | 服务调用抛 `HomeAssistantError("网关未响应：{name} 未能执行，请稍后重试。")`；HA 服务 toast 显示 | 用户重试；下一次 poll 校正 |
| 写入参数越界（温度等） | `ServiceValidationError`（例如 `目标温度需在 16–32°C 之间。`），不发请求 | 用户改值 |
| 写命令超时 | 同上；不乐观写 state（或乐观写后下次 poll 退出——设计：**不乐观写，成功后写**） | — |
| 集成 reload / unload | 取消 coordinator 的 refresh、close session；HA 显示实体稍后恢复 | reload 后首轮刷新 |
| 长时间不可用 | 不再额外刷日志；HA 的 unavailable 状态足够；不做 Repairs 流 | — |

- 日志：仅在 debug 打回包大小/摘要；warn 只在失败。**绝不打印密码 / localKey / Authorization**。
- **不新增轮询压力**的硬指标：见 §12 验收 F-12 / F-13。

### 8.3 并发与事件循环

- 所有 `requests` / `tinytuya` 调用 → `await hass.async_add_executor_job(...)`；禁止在事件循环里直接 socket。
- `Gateway` 的 `requests.Session` 不线程安全：每个 entry 一把**异步锁**（或 executor 内一把 threading lock）串行 KNX 更新与命令；`TuyaLocal` 保留旧 `_io_lock` 语义并在 executor 执行。
- 两个 coordinator 不互相阻塞（KNX 在 HTTP；Tuya 在 6668）。
- 关闭：`async_unload_entry` 先 `await coordinator.async_shutdown()`，再 `await gateway.session.close()`（在 executor）；reload 同样。
- 不占 HA event loop；除 HA 的 executor 线程池外不新增线程。

---

## 9. 旧代码怎么搬 / 怎么弃

### 9.1 复用（拷到 `custom_components/zsh_bridge/` 并适度改造）

| 旧文件 | 新位置 | 改造点 |
|---|---|---|
| `gateway.py` | `gateway.py` | 保留 login/control_knx/query_knx/防御式 load_modules；只在 executor 用；可删掉/保留 export_config。**不要**在 config flow 里连 6668。 |
| `tuya_local.py` | `tuya_local.py` | 保留 `status_many` / `set_dp` / `_io_lock`；扫描专用 `scan_status` / `online_nodes` 可删或留（本轮不用扫描）。 |
| `core.py` | 逻辑拆进 `entity.py` / coordinator / `services` | 去掉 `self.ha` / `ha_mqtt` 发布；保留 `is_numeric_dp` / `_truthy` / 归一；`execute(aid, dp, val)` 改 async（executor）。 |
| `config_store.py` 的校验 | `config_flow` 的 validator | 复用 `devices` 校验规则与文案；去掉 rev/文件写入/原子写（不再有 config.yaml 写入）。 |
| `const.py` 缺省值 | `const.py` | 轮询默认 8/20；类型列表等。 |

### 9.2 弃用（新集成不 import，不运行）

`webui.py`（8080、PAGE、`/api/status` / `/api/cmd` / `/api/scan` / `/api/config`）、`scanner.py`、`config_store.py`（Web 写文件/rev/backup）、`ha_mqtt.py`（MQTT discovery）、`__main__.py`（独立容器入口）、`zlog.py`、旧 docker-compose 的 zsh-bridge/mosquitto 服务 —— 旧 standalone 资产已随仓库整理删除（历史见 git）。
**旧 `config.yaml` / `secrets.env` 不修改**（迁移只读复制）。

### 9.3 与旧 `/api/*`、`ha_mqtt` 的关系

- 旧 HTTP API 不再存在 → 旧 Web 控制台那套（含 5 视图、扫描、参数设置）随独立容器一起下线。旧的 116 条 Web 验收不再适用（历史归档，不再作为本轮契约）。
- 新版验收以本文为准。
- `mqtt.base_topic` / `discovery_prefix` 随 discovery 一起弃用；没有「按 aid 命名的 topic」需要保留。

---

## 10. 迁移切换（停旧 bridge → HA 集成）

### 10.1 迁移映射表（旧 config → 新集成）

| 旧位置 | 新位置 |
|---|---|
| `config.yaml: gateway.host` | Config Flow 第 1 步「网关地址」→ `entry.data.host` |
| `secrets.env: GW_USER` | Config Flow 第 1 步「网关用户名」→ `entry.data.username` |
| `secrets.env: GW_PASS` | Config Flow 第 1 步「网关密码」→ `entry.data.password` |
| `secrets.env: GW_DEV` | Config Flow 第 2 步「网关设备 ID」→ `entry.data.gw_dev` |
| `secrets.env: GW_LOCAL_KEY` | Config Flow 第 2 步「localKey」→ `entry.data.local_key` |
| `config.yaml: gateway.poll_interval` | Options「轮询参数」→ `options.gateway_poll_interval` |
| `config.yaml: tuya.poll_interval` | Options「轮询参数」→ `options.tuya_poll_interval` |
| `config.yaml: devices[]` | Options「设备表」或 YAML 导入 → `options.devices[]` |
| `config.yaml: mqtt.*` / `web.port` | **丢弃**（新集成不用） |
| 旧容器、旧镜像、旧 compose 里的 zsh-bridge / mosquitto | 停止（镜像/文件保留作回滚） |

> 旧 bridge 的巴法云入口随旧 bridge 一起停用。

### 10.2 切换步骤（建议顺序，避免双连）

0. **备份**：复制旧 `config.yaml`、`secrets.env` 到安全位置（只读备份；不要 commit）。记下 HA 版本 2026.8.3。
1. **安装集成文件**（§3.1/§3.2）并重启 HA，但**先不要创建 entry**。
2. **停旧 zsh-bridge**：
   - NAS（compose 部署）：`cd /volume1/docker/zsh-bridge && docker compose stop zsh-bridge`（如果 mosquitto 只给旧桥做 MQTT discovery，可一并停：`docker compose stop zsh-bridge mosquitto`）。
   - 本机 Docker（之前的本地部署）：`docker stop zsh-bridge` 或 `docker compose stop zsh-bridge`。
   - 确认旧容器不再是 running：`docker ps | grep zsh-bridge` 不应该有输出。
   - 如旧容器设置了自动重启：`docker update --restart=no zsh-bridge`（或旧 compose 的 `restart: unless-stopped` 停用后不要被拉起来）。
   - 确认 6668 已无旧连接（旧 bridge 停掉后套接字关闭）。
3. **在 HA 里创建 entry**：设置 → 设备与服务 → 添加集成 → 智好生活桥 → **从现有 config.yaml 导入** → 粘贴旧 `config.yaml` → 填 `secrets.env` 的凭据 → 按 §4 走完确认。
   - 如不想粘贴：手动配置后在 Options → 设备表 逐台添加（8 台）；或 Options → 导入。
4. **验证**（第一轮）：集成卡显示 8 台设备 + hub；实体：climate×6、fan×1、light×1；用 HA 控制 1 台空调（开/暖）确认网关与 KNX 报文；看 HA 系统日志有无 `zsh_bridge` 报错；观察一个 8s × 7 module 周期后的状态回读。
5. **清理旧 MQTT discovery 实体（避免重复）**：
   - 旧 discovery 是 `retain=True` 的：光停旧桥不会移除。去 **设置 → 设备与服务 → MQTT → 设备**，删除旧的 `zhsh_*` 设备（8 台）或对应实体；或发布空 retained config 清掉（可选）。
   - 如果 MQTT 集成只被旧桥使用，可移除/禁用该集成；如果还有别的东西用 MQTT 就保留。
   - **不清理**会出现：旧 `switch.xxx`/`number.xxx` 与新 `climate.xxx` 并存（旧实体变不可用）。文档要求在验证后清理。
6. **收尾**：在旧部署目录里把 zsh-bridge compose 服务注释掉/禁用（别删文件）；重启 NAS 后不应自动拉起；旧目录与镜像保留。
7. 记录迁移完成；旧 Web 端口 8080 不再需要。

### 10.3 回滚（保留旧路）

1. HA → 设置 → 设备与服务 → zsh_bridge → 删除集成（会删 8 设备 + 主实体；`entry.data/options` 一起没了）。如果只临时禁用：先卸载集成（Disable）。
2. 旧目录里：`docker compose up -d zsh-bridge`（或 `docker start zsh-bridge`）；旧镜像（如 `zsh-bridge:f58343c`）已在本地，`docker load` 仍可用。
3. 旧 Web 控制台回到 `http://<NAS>:8080/`；旧 config.yaml 未被改（迁移没碰它）。
4. 若旧的 MQTT discovery 实体已被清掉：HA 的旧 MQTT 集成重新发现，或按旧 README 重新添加 MQTT 集成。
5. 回滚后 **不要** 同时保留 HA 的 zsh_bridge 集成 entry（要删/禁用）；否则旧 bridge 与 HA 集成会同时连 6668（双连）。
6. 回滚时间点：建议在 HA 验收前不删除旧容器/旧目录（停用即可）。

### 10.4 切换风险（写清）

- **同 localKey 双连**：旧 bridge 与 HA 集成同时连 6668 会触发未验证的竞争。→ 必须 step 2 先停旧。
- **旧的 retained discovery 主题** 留在 MQTT broker：清设备或清 retained topic（§10.2 step 5）。
- **旧 HA MQTT 实体还在** 造成重复实体 → 清掉。
- HA Docker 网络必须能到网关 80（HTTP log in / controlKnx / queryKnx）与 6668（Tuya）——如果旧桥是在 NAS 上跑、HA 是在同 NAS 其他容器，需验证路由/防火墙；**未验证**，列入 §13。

---

## 11. 安全、权限与数据

- **访问控制交给 HA**：配置/选项仅 HA 管理员可见（HA 自带权限系统）；实体控制由 HA 用户权限体系管理。不需要也不存在 8080 无鉴权 Web。
- **凭据不外泄**：Config Flow 输入框为 password；错误文案不回显输入值；日志/诊断/属性不打印 host 以外的凭据；Options 与导出 YAML 不含凭据（只含 devices/params）。
- **本地存储**：`entry.data` 存在 HA 的 `.storage/core.config_entries` 本地文件（HA 通用做法）。不向任何云服务发送信息；运行期只有本地 KNX HTTP 与 Tuya 6668 流量。
- **不新增外部依赖**：`manifest.requirements` 只有精确 pin 的 `tinytuya==1.22.0`（HA 核心自带 requests / PyYAML 不列）；HA 里不安装第三方 UI 包/无构建。
- **允许的安全原文**：`host` 只接受 IP/主机名，不接受 URL scheme/path（避免 SSRF 及误配）；`cid` / DPs / `knx.addr` 只作为字符串传给既有 API，不拼 URL。
- **XSS**：HA 的配置界面是原生表单，渲染由 HA 处理（通过 `data_entry_flow`）；我们不在 UI 里插 HTML。错误文案用 `translation_key`，不拼未转义的输入。

---

## 12. 可判定验收清单

> `HA` = Home Assistant 2026.8.3；`C` = Config Flow；`O` = Options。每条都能在 HA UI、日志或测试里判定。**共 118 条**（A 10 · B 20 · C 8 · D 22 · E 22 · F 14 · H 14 · R 8）。

### A. 安装与入口（A-01 … A-10）

- [ ] **A-01** 仓库根有 `hacs.json`（`name` 必填）；`custom_components/zsh_bridge/manifest.json` 必填字段齐全：`domain` / `name` / `version`（SemVer）/ `documentation` / `issue_tracker` / `codeowners`，且 `config_flow: true`、`integration_type: "hub"`、`iot_class: "local_polling"`；version 与 tag 对齐（推荐 v1.0.0）。
- [ ] **A-02** HACS → 自定义存储库 → 添加 `https://github.com/liwenjia6013/zsh_bridge`（Integration）成功；HACS 列表可搜到 `zsh_bridge` 并下载到 `/config/custom_components/zsh_bridge`（HACS 不强制 Release：无 release 用默认分支，有 release 才显示可选版本）。
- [ ] **A-03** 手动路径：把 `custom_components/zsh_bridge` 拷入 `/config/custom_components/` → 重启 HA → 添加集成里能搜到「智好生活桥」（`zsh_bridge`）。
- [ ] **A-04** 重启后 `设置 → 设备与服务` 只新增 **1** 个 zsh_bridge 集成条目；不再有 8080 控制台依赖；不要求安装/配置 MQTT 集成。
- [ ] **A-05** 旧的 `/api/status` `/api/cmd` `/api/scan` `/api/config` 及 Web 页面不再由本集成提供（不启 8080、不注册这些 route）；`zsh_bridge/` 旧包不进入 HA 的加载路径。
- [ ] **A-06** `manifest.requirements` 恰为 `["tinytuya==1.22.0"]`，精确 pin；**不列** requests（HA 核心 2.34.2）/ PyYAML；无其它新依赖；无构建步骤、无前端 bundle；`loggers: ["tinytuya"]` 可选。
- [ ] **A-07** 两个 `translations/*.json` 可被 HA 读入：在中文界面里 Config Flow 的标题/字段标签/错误均为中文，无裸 key（如 `cannot_connect`）出现在界面上。
- [ ] **A-08** 依赖安装失败（模拟 manifest requirement 无法安装）时：HA 日志有明确 error；集成不显示为已加载；不出现半启用的 coordinator/session 状态。
- [ ] **A-09** 同一 host 重复添加 → abort `already_configured`，提示「这个网关已经配置过了。」，不会创建第二个 entry。
- [ ] **A-10** 安装后无需改任何 config.yaml/secrets.env 即可进入 §4 的 Config Flow；旧配置完全只读参考。

### B. Config Flow 首次配置（B-01 … B-20）

- [ ] **B-01** 添加集成 → 首个界面可选「手动配置」或「从现有 config.yaml 导入（推荐）」。
- [ ] **B-02** 网关步骤有 3 个字段：网关地址 / 网关用户名（默认 admin）/ 网关密码（password，键入不回显）；带 `1/2 · 网关连接` 标题。
- [ ] **B-03** 网关地址带 `http://`、端口或 `/` → `errors.host` 显示 `只填 IP 或主机名…`；不发登录请求。
- [ ] **B-04** 网关不可达（模拟 timeout）→ `cannot_connect` 文案 `无法连接网关。请确认 HA 能访问这个地址，且网关已上电。`；停在原步骤，输入保留。
- [ ] **B-05** 网关用户名/密码错误 → `invalid_auth` 文案 `网关登录失败：用户名或密码不正确。`；停在原步骤。
- [ ] **B-06** 正确凭据 → 用 `Gateway.login()` 通过 → 进入 `2/2 · Zigbee 局域网（Tuya 6668）` 步骤；**此步不连 6668**（抓包/日志无 6668 连接）。
- [ ] **B-07** Tuya 步骤有 `启用 Zigbee 本地协议（Tuya 6668）` 开关 + `GW_DEV` + `localKey`；开启时二者为空 → 分别报 `请填写网关设备 ID（GW_DEV）。` / `启用 Zigbee 需要 localKey（GW_LOCAL_KEY）。`。
- [ ] **B-08** 关闭 Tuya 开关 → 直接进入确认步骤，不要求 GW_DEV/localKey；创建后不创建 TuyaCoordinator（无 6668 请求）。
- [ ] **B-09** Config Flow 只有「选择方式 → 网关连接 → Tuya 局域网 → 确认」；确认前不存在任何第三凭据/云 MQTT/UID 步骤与字段（界面与 DOM 均无）。
- [ ] **B-10** Config Flow 的 GUI/DOM/translation 中无云 MQTT 相关文案（无 UID / 主题 / server 字段）；给网关与 Tuya 凭据后即可直接确认页。
- [ ] **B-11** 集成没有 MQTT 客户端或后台线程：运行时只访问网关 HTTP 与 6668；`manifest.requirements` 无 MQTT 依赖。
- [ ] **B-12** 导入步骤：粘贴旧 config.yaml 全文 → 解析成功 → 摘要显示设备数量 + 轮询 8/20；随后 gateway.host 预填在网关步骤。
- [ ] **B-13** 导入非法 YAML → `invalid_yaml`；没有 devices 列表 → `invalid_import`；校验失败的 devices → `invalid_devices`；都不清空粘贴文本。
- [ ] **B-14** 导入文件替代路径：把旧 config.yaml 复制为 `/config/zsh_bridge_import.yaml` → 勾选读取 → 与粘贴等价（文本框可留空）。
- [ ] **B-15** 手动路径不导入设备 → 确认页说明「设备表为空，稍后到 Options 添加」；仍可创建 entry（0 实体）；之后 Options 能加设备。
- [ ] **B-16** 确认页显示：网关 host、登录已验证、Zigbee 启用/未启用、设备数（KNX/Zigbee 拆分）；**不显示任何密码 / localKey 明文**。
- [ ] **B-17** 提交后创建 entry（title 含 host）；setup 调用 `async_config_entry_first_refresh`；首轮失败 → HA 显示 `ConfigEntryNotReady`（设置失败将自动重试），不 crash。
- [ ] **B-18** 成功后：设备列表出现 8 台设备 + 1 个网关 hub；实体数为 8（climate×6、fan×1、light×1），无额外重复实体。
- [ ] **B-19** 任何一步按「取消/上一步」不创建半成品 entry；cancel 后没有残留 coordinator/线程（连接在 setup 后才启动）。
- [ ] **B-20** Config Flow 的所有 error key 都在 `translations/zh-Hans.json` 有中文；无未翻译 key。

### C. Reconfigure / Reauth（C-01 … C-08）

- [ ] **C-01** 集成条目 `⋯` 菜单有「重新配置」与「重新验证」（后者在 auth 失效时出现）；「重新配置」表单回填 username/gw_dev，host 只读显示，password/localKey 不回显（留空=保持原值）。
- [ ] **C-02** 重新配置改 gateway 密码并提交 → 用新值 login 成功 → 更新 entry.data → reload（不重启 HA），后续轮询正常。
- [ ] **C-03** 重新配置给错密码 → `invalid_auth` 留在表单，旧凭据不被覆盖，现有实体不因失败而重置。
- [ ] **C-04** 重新配置表单 host 只读（unique_id = host 不变）；要换网关地址按文档：导出 YAML → 删除集成 → 用新 host 重新添加 → 导入。同一 host 重复添加 → abort `already_configured`。
- [ ] **C-05** 重新配置补 `local_key` / `gw_dev`（之前关闭 Zigbee）→ reload 后出现 TuyaCoordinator，灯实体可控制。
- [ ] **C-06** 模拟密码失效 → coordinator 抛 `ConfigEntryAuthFailed` → 集成卡出现「重新验证」；密码步骤只有密码输入（用户名只读显示）；输对 → reload 恢复；输错 → 仍停在 reauth。
- [ ] **C-07** `reauth`/`reconfigure` 成功后 `entry.data` 更新、`entry.options`（设备/间隔）不被清掉。
- [ ] **C-08** 重新配置/重新验证的错误文案/日志都不含密码或 localKey 明文（DOM / 日志检查）。

### D. Options：参数 / 设备表（D-01 … D-22）

- [ ] **D-01** 集成卡片「配置」→ Options 首页菜单有 3 项 + 完成：轮询参数 / 设备表 / 从 config.yaml 导入导出；**没有** 云 MQTT 主题菜单。
- [ ] **D-02**「轮询参数」恰好 2 个可写字段：gateway_poll_interval（8）、tuya_poll_interval（20）；**没有** mqtt.* / web.port / 云 MQTT 字段。
- [ ] **D-03** 轮询间隔填 1 / 3601 → 字段错误 `轮询间隔需为 2–3600 的整数。`；界面不存在端口字段。
- [ ] **D-04** 改 gateway_poll_interval 保存 → 不重启 HA，entry reload 后 coordinator 的 update_interval 变为新值（用测试/日志或 config entry 断言）。
- [ ] **D-05** 设备表选择器列出 8 台 + `➕ 新增设备…`；选已有 → 打开编辑表单（显示 aid/type/transport 摘要）。
- [ ] **D-06** 新增 Zigbee 设备：填 name/aid/cid/dp → 保存 → reload 后出现对应平台实体（light→light 等）且能在 HA 控制。
- [ ] **D-07** 新增 KNX 设备：填 name/aid/module/state_dp/temp_dp/temp_min/temp_max + 映射 YAML 4 条 → 保存成功；DPI/YAML 格式错误有正确文案。
- [ ] **D-08** KNX 映射为多行文本；DP 重复 → `DP {dp} 重复。`；空映射 → `请至少添加一条 KNX 映射；格式…`；addr 非法 → 地址格式文案。
- [ ] **D-09** `state_dp` 不在 knx 键 → `state_dp 必须是 KNX 映射里的 DP 键。`；temp_dp 同样；temp_min ≥ temp_max → 范围文案。
- [ ] **D-10** Zigbee 缺 cid / dp 非数字 → 对应文案；同一 cid 多 aid → warning 但不阻断保存。
- [ ] **D-11** 已有设备的 aid 编辑框不可修改（readonly）；改 name 或 mapping 保存成功；重新添加同 aid → `aid 已存在：{aid}。`
- [ ] **D-12** 切换传输（KNX↔Zigbee）需确认，确认后另一侧字段被清空；取消则保持。
- [ ] **D-13** 删除设备：勾选删除 → 确认 → reload 后该实体消失；取消则不变；不存在任何“被主题引用阻止删除”的分支（不再有主题映射）。
- [ ] **D-14** 导入后 `options.devices` 保留 8 台设备的原字段（5 ac + 1 thermostat + 1 freshair + 1 light：aid/name/type/module/state_dp/temp_dp/temp_min/temp_max/knx 或 cid/dp），不丢字段。
- [ ] **D-15** `entry.options` 键只有 gateway_poll_interval / tuya_poll_interval / devices；**没有** topics / 云 MQTT 字段；`entry.data` 只有 host/username/password/gw_dev/local_key。
- [ ] **D-16** Options 里没有任何云 MQTT 主题列表/表单/菜单；设备删除也不再依赖主题引用是否解除。
- [ ] **D-17** 从 config.yaml 导入：先显示变更摘要（新增/修改/删除数量）再确认；确认后整体替换 devices + 2 个轮询参数；取消不改。
- [ ] **D-18** 导出输出 YAML 只含 devices + 2 个轮询参数；**不含凭据、不含 topics**；导出→原样导入往返一致。
- [ ] **D-19** 所有 Options 保存后自动 reload，不需要重启 HA；reload 后 entity_id 保持不变（同一 unique_id），新设备出现/旧设备消失。
- [ ] **D-20** Options 的校验错误显示为字段下/表单 error，已填内容保留、不用重新输入。
- [ ] **D-21** Options 里没有任何密码/localKey 输入框（这些只在「重新配置」）；没有泄露。
- [ ] **D-22** 选项取消/关闭不写 entry.options；再次打开显示当前已保存值。

### E. 实体映射（E-01 … E-22）

- [ ] **E-01** 当前 config 的 8 台设备生成 6 `climate`、1 `fan`、1 `light` 共 8 个主实体；无额外 number/switch/sensor 重复实体。
- [ ] **E-02** 每台设备的 DeviceInfo：identifiers 含 `{entry_id}_{aid}`；name=name；manufacturer=智好生活；model 为对应类型标签；via_device=网关 hub；设备注册表出现 8 设备 + 1 hub。
- [ ] **E-03** 实体 `has_entity_name=True`，主实体 name=None（显示名=设备名）；unique_id 含 entry_id + aid（同一 name 变化不改 unique_id）；无 entity_id 硬编码。
- [ ] **E-04** 所有实体的 `available` 跟随所属 coordinator 的 `last_update_success`；不可用时 state=unavailable。
- [ ] **E-05** ac1 的 climate：state 由 dp1 决定 off/heat…；`hvac_modes` 含 off/auto/cool/dry/heat/fan_only；`fan_modes` 含 low/medium/high。
- [ ] **E-06** 调 `climate.set_temperature`（空调1 → 26）→ 调用 `controlKnx` 到 `12/4/0` type 2 value 26（用 fake 断言）；state.target_temperature=26（成功后或下次 poll 后）。
- [ ] **E-07** 调 `climate.set_hvac_mode('cool')` → dp1=true 且 dp4=3；`set_hvac_mode('off')` → dp1=false；非法 modes 被 HA 拒绝。
- [ ] **E-08** 调 `climate.set_fan_mode('medium')` → dp5=3；未知 fan 值 → fan_mode=None 不报错。
- [ ] **E-09** `climate.turn_on/turn_off` 分别写 dp1 true/false；target temperature 超界（15/33）→ `ServiceValidationError` 且不发请求。
- [ ] **E-10** dinuan 为 climate：hvac_modes = off/heat；set_temperature → `11/0/18` type 2（dp32）；min/max=5/35；无 fan_mode。
- [ ] **E-11** xinfeng 为 fan：on/off 由 dp39 映射；`preset_modes`=low/medium/high；`fan.set_preset_mode('high')` → dp102=5；`low`→1、`medium`→3。
- [ ] **E-12** light1 为 light：`light.turn_on/off` 写 cid 的 dp=25 true/false；state 反映；不支持 brightness（无 brightness attr 或为 None）。
- [ ] **E-13** curtain 为 cover（配置新增后）：`cover.open_cover`→dp1 "open"；`close_cover`→"close"；`stop_cover`→"stop"；device_class=curtain。
- [ ] **E-14** cover 不提供 position/tilt（attributes 中为 None/无）；`stop` 不虚构位置。
- [ ] **E-15** 缺 state_dp 值 / 首次未 poll → 实体状态 unknown，而不是 off/false。
- [ ] **E-16** 设备显示名=name；修改 name 后 reload 显示新名（entity_id 不变或 HA 默认行为），unique_id 不变。
- [ ] **E-17** 删除设备后其主实体随 reload 消失；重建同 aid 时 unique_id 相同但状态新。
- [ ] **E-18** 旧 MQTT discovery 实体（zhsh_*）不再出现；HA 中无 `zhsh/` topic 订阅/发布。
- [ ] **E-19** 任何实体状态/属性不包含原始完整 dps JSON 或密码/localKey；extra attributes 受控。
- [ ] **E-20** 新实体在 HA 里可按 device 关联：hub → via_device，8 台设备各自在设备注册表有 manufacturer/model。
- [ ] **E-21** `switch`/`fan`/`light`/`cover`/`climate` 的标准服务（HA Default Services）都可调用；不需要自定义 service 才能控制。
- [ ] **E-22** 实体数量在重启 HA 后保持一致（unique_id 稳定、无重复新建实体）。

### F. 轮询 / 错误 / 并发（F-01 … F-14）

- [ ] **F-01** 使用两个 coordinator：Knx（`gateway_poll_interval`=8s）与 Tuya（`tuya_poll_interval`=20s）；无设备时相应 coordinator 不发起请求。
- [ ] **F-02** 60 秒内 KNX 请求次数 ≈ 60/8（7–8 次），且每次只查一个 module，按 module 轮转；Tuya ≈3 次 `status_many`（1 个会话）——与旧桥同量级，**无新增轮询**。
- [ ] **F-03** 实体读取由 `CoordinatorEntity` 共享（不是每个实体各自定时）；增减设备数量不改变请求次数（相同 module 集合下）。
- [ ] **F-04** 启动 `async_config_entry_first_refresh`：网关失败 → `ConfigEntryNotReady`；HA 自动重试，不出现 unhandled exception。
- [ ] **F-05** 单次 `queryKnx` 返回 None → 该 coordinator `UpdateFailed` → 相应实体 unavailable；下一次成功 → 自动恢复可用。
- [ ] **F-06** 登录凭据失效 → `ConfigEntryAuthFailed` → reauth 入口出现（C-06）；不会无限静默重试。
- [ ] **F-07** 写命令失败 → 抛 `HomeAssistantError` 且 HA 服务调用失败可见 toast；不改 state（不乐观写）；下一次成功 poll 校正。
- [ ] **F-08** 命令成功后无额外定时轮询启动（无新 timer）；下一次定时 poll 仍按 8s/20s。
- [ ] **F-09** requests / tinytuya 调用都在 executor；把网关查询设为慢 2 秒时 HA event loop 不阻塞（其他集成响应正常）。
- [ ] **F-10** 同一 transport 的并发（轮询与命令）被锁串行；无 `requests.Session` 并发访问（可加日志/测试断言）。
- [ ] **F-11** `async_unload_entry` 后：coordinator 取消、无待执行 executor 任务、session 关闭、无残留线程；再次 setup 正常。
- [ ] **F-12** reload 后首轮刷新不重复旧 coordinator 的 refresh（不会同时两个 coordinator 跑）。
- [ ] **F-13** 修改 `gateway_poll_interval`/`tuya_poll_interval` 立即生效（reload 后新间隔；不重启 HA）。
- [ ] **F-14** 只有一项 transport 有设备时（例如只有灯）另一个 coordinator 不存在；也不会因空 coordinator 报错。

### H. 迁移 / 回滚（H-01 … H-14）

- [ ] **H-01** 迁移映射表 §10.1 的每一项有落点（config 字段→entry.data/options；mqtt/web 丢弃）。
- [ ] **H-02** 旧 config.yaml 可直接粘贴导入（无需改字段名/结构）；8 台设备全数进 Options devices；旧 config 的云 MQTT 段被忽略、不写 options。
- [ ] **H-03** 旧 config.yaml 的 `mqtt.*`/`web.port` 不被写入 entry；再次导出 YAML 不包含它们。
- [ ] **H-04** 文档写明并遵守顺序：安装集成（不建 entry）→ 停旧 zsh-bridge → 建 entry → 验证 → 清旧 MQTT discovery。
- [ ] **H-05** 旧桥停止命令（compose stop / docker stop）与确认命令（`docker ps`）在 NAS 与本机两条部署路径都有；`restart` 不会再把旧容器拉起来。
- [ ] **H-06** 没有「同时运行」步骤：文档明确同 localKey 双连的后果与禁止（先停旧 bridge 再建 entry）；并写明旧 bridge 的云入口随之停用。
- [ ] **H-07** 旧 MQTT discovery 的清除步骤写明（MQTT 设备删除 / retained config 清空）；清完 HA 无 zhsh_* 旧实体。
- [ ] **H-08** 旧的 config/config.yaml 与 secrets.env 未被修改（迁移只读复制）——git status 无这些文件变更。
- [ ] **H-09** 回滚步骤：删除 zsh_bridge entry → 起旧 compose（`docker compose up -d zsh-bridge`）→ 8080 和旧 MQTT 发现恢复；旧 config 未改。
- [ ] **H-10** 回滚后 HA 不再有 zsh_bridge entry；不会双连。
- [ ] **H-11** 切换时间线：安装集成后不重启 HA 也能返回；停旧→新 entry 创建→实体出现（不复需要等 scan）。
- [ ] **H-12** 旧 zsh-bridge 镜像/部署目录保留，不在迁移步骤删除；回滚可用。
- [ ] **H-13** 迁移后「旧 Web 5 视图 / 扫描页 / MQTT discovery / `/api/*`」在文档「不再使用」清单中，验收不再引用旧 116 条。
- [ ] **H-14** 如 HA Docker 网络到网关 80/6668 不通，文档给出检查命令/提示（`docker exec …` 连接测试），并标为待用户验证。

### R. 通用约束（R-01 … R-08）

- [ ] **R-01** 不新增项目依赖 / 构建步骤：`manifest.requirements` 只含精确 pin 的 `tinytuya==1.22.0`（HA 核心已有 requests/PyYAML 不列，也没有其它 MQTT 依赖）；无 npm/前端 bundle。
- [ ] **R-02** 改动仅限 `docs/design.md`（本轮）；不改产品代码、config、secrets；不 commit/push。
- [ ] **R-03** 设计不依赖任何云服务：不建 MQTT 客户端/无主题映射，运行期只有本机 HA↔网关 HTTP 与 6668 流量。
- [ ] **R-04** 不把凭据写进日志、实体属性、事件、诊断或导出 YAML。
- [ ] **R-05** 旧 `zsh_bridge` 包不被 HA 自动加载（避免与 custom_components 同名模块冲突），只作参考/回滚。
- [ ] **R-06** HA UI 沿用 HA 原生对话框/表单（无自定义 CSS / 硬编码设计令牌 / 自定义图标包）。
- [ ] **R-07** 同义交互一致：Config Flow 与 Options 用同一 validator 与同一错误文案；同一字段两种入口（首次导入/后续选项）行为相同。
- [ ] **R-08** 未验证项在文档里逐条标注（见 §13），不得写成已验证。

**合计 118 条**（A10 + B20 + C8 + D22 + E22 + F14 + H14 + R8 = 118）。
核对：`grep -c '^- \[ \] \*\*[A-Z]' docs/design.md` → `118`。

### 关键 20 条（阶段验收优先抽查）

A-06、B-04、B-09、B-12、B-17、B-18、C-06、D-04、D-08、D-13、D-17、E-01、E-06、E-11、E-13、E-18、F-02、F-05、F-11、H-04。

---

## 13. 未验证 / 待确认（诚实清单）

**已确认并回填（2026.8.3 实测，桥栈）**：见 §2.3。下面是这些原先的「待回填」已消除的项，不再是未验证：Python ≥3.14.2 与 ha_test_venv（phacc 0.13.357 / habluetooth 6.26.5）、`OptionsFlowWithReload` / `self.config_entry`、`DataUpdateCoordinator(config_entry=...)`、`ConfigFlowResult` / `async_update_reload_and_abort`、`ClimateEntityFeature` 常量、manifest 必填字段与 requirements 精确 pin、HACS 不强制 Release。

**仍未验证 / 待确认**：

- 在真实 HA 2026.8.3 实例里通过 HACS **端到端**安装整个集成：本机只有 API 级核对 + hass fixture smoke；没有真实 HACS 运行实例。
- 真实网关的 `loadModules` / `queryKnx` / `subdev_query` 返回形状与耗时（旧桥阶段仍未实测）；2026.8.3 + Python 3.14.2 下的真实 KNX HTTP 操作未测。
- 真实 Tuya 6668 并发、HA reload 时的连接清理行为：`_io_lock` 已保留，实际并发未测。
- HA Docker 网络到 `192.168.1.2:80` 与 `:6668` 的连通性；本机 Docker daemon 没跑（`docker info` 失败），Docker HA 路线暂不可用（`ghcr.io/home-assistant/home-assistant:2026.8.3` manifest 可见，amd64+arm64）。
- HACS / hassfest 的真实校验（本机没有 `custom_components` 实现可跑 hassfest）。
- `queryKnx` 的 mode / fan DP 值语义来自 `config.example.yaml` 注释（auto=2 cold=3 dry=0 hot=1 wind=9；level1=1 level2=3 level3=5），真实设备返回值未验证。`current_temperature` 无对应 DP → 不伪造。
- HA 里 dynamic 设备表的原生体验：选择器 + 单设备表单 + 多行 YAML 是折衷；是否比旧 Web 顺手需要实测（导入/整表 YAML 可一键批量改）。
- 从 HA 容器路径读 `/config/zsh_bridge_import.yaml` 是否允许（取决于部署）；粘贴路径始终可用。
- 旧 MQTT retained discovery 清理的实际表现：HA 里删设备不一定清 retained config，按实际 HA 版本确认。
- exact entity_id、中文名在 HA 的 slug 结果未验证（不写死 entity_id，只约定 unique_id）。
- tinytuya 1.22.0 在 HA 的 cryptography 48.0.1 下仅验证 import；真实 6668 操作未验证。
- 2026.11 起 HA 内置 Marketplace 屏蔽 HACS 自定义集成（官方文档提及）：当前 2026.8.3 不受影响；未来升级迁移不在本轮范围。

（本轮没有 Ardot / emil-skills 预览——可选、非强制；HA UI 用 HA 原生组件，不自定义视觉。）

## 14. 待答问题（无阻塞）

- 是否要保留旧 `zsh_bridge` 顶层包（建议保留为参考/回滚，不加载——见 §2.1）。
- 是否需要把旧「扫描设备」能力移植到 HA（当前**不在范围**；本轮用导入或手工 Options 添加设备）。
- 多 entry 多网关：当前只保证同 host 去重；跨 host 两个 entry 同时使用可行但未设计 UI 提示（同 host 仍去重）。
- 是否是「一个 `zsh_bridge` 集成实例 = 一个网关」还是允许同一个网关多个 entry → 本设计按 **一个 host 一个 entry**。

## 15. 公开资料参考（本次检索可见）

- Home Assistant 2026.8 完整 changelog（确认该版本存在；环境版本以用户「关于」页 2026.8.3 为准）：<https://www.home-assistant.io/changelogs/core-2026.8>
- Options flow 指南（含「轮询间隔不是用户选项」的建议，见 §7.2 取舍）：<https://contributors.home-assistant.io/core/integrations/options-flow/>
- Config flow（表单/菜单/校验）：<https://contributors.home-assistant.io/core/integrations/config-flow/>
- Reauth and reconfigure（重新验证 / 重新配置）：<https://contributors.home-assistant.io/core/integrations/reauth-reconfigure/>
- Data fetching（DataUpdateCoordinator / 可用性 / 轮询）：<https://contributors.home-assistant.io/core/integrations/fetching-data/>
- Setup failures and exceptions（`ConfigEntryNotReady` / `ConfigEntryAuthFailed`）：<https://contributors.home-assistant.io/core/integrations/setup-failures/>
- Manifest：<https://contributors.home-assistant.io/core/integrations/manifest/>

> 以上页面只用于确认 HA 现行概念与命名；具体到 2026.8.3 的 API 常量/字段以 §2.3 的桥栈实测结论与实现阶段测试为准。

**桥栈 2026.8.3 实测来源（阶段 1 调研）**：解析 `homeassistant==2026.8.3` wheel 源码（`config_entries.py` / `update_coordinator.py` / `translation.py` / `homeassistant/components/mqtt/manifest.json` / `package_constraints.txt`），`pytest-homeassistant-custom-component==0.13.357` 的 pin 与 hass fixture smoke；参考链接：
- <https://pypi.org/project/homeassistant/2026.8.3/>
- <https://contributors.home-assistant.io/marketplace/reference/repository-structure/>
- <https://contributors.home-assistant.io/marketplace/reference/hacs-json/>
- <https://www.hacs.dev/docs/publish/integration/>
