# zsh_bridge — 智好生活全屋（KNX + Zigbee）本地桥 · Home Assistant 自定义集成

zsh_bridge 是一个 **Home Assistant 自定义集成**（HACS 可装，`custom_components/zsh_bridge`）：
把智好生活（KNX + Zigbee）网关接进 HA，全程局域网执行，**不经涂鸦云**。

- KNX：网关 HTTP API（`controlKnx` / `queryKnx`）；每 `gateway_poll_interval`（默认 8s）轮一个 module。
- Zigbee：网关 `:6668` Tuya LAN v3.5（`tinytuya` + 网关 localKey + `cid`）；每 `tuya_poll_interval`（默认 20s）`status_many`。
- 映射：`ac` / `thermostat` → `climate`；`freshair` → `fan`；`light` → `light`；`curtain` → `cover`。
  按 `docs/config.example.yaml` 的 8 台设备 → 6 `climate` + 1 `fan` + 1 `light`；Options 里可继续加设备。
- **不含** MQTT discovery / 云 MQTT / 独立 Web 控制台；旧 standalone 代码与文档已从仓库删除（需要时从 git 历史找回）。
- 环境：Home Assistant **2026.8.3**（Docker 版，无 Add-on 商店）+ 已装 HACS。

## 安装

### HACS 自定义仓库（推荐）

1. HACS → 右上 `⋮` → **自定义存储库（Custom repositories）** → 填
   `https://github.com/liwenjia6013/zsh_bridge` → 类别选 **Integration** → 添加。
2. HACS 搜索 **zsh_bridge** → 下载（HACS 不强制 GitHub Release；无 release 用默认分支）。
   会装到 `/config/custom_components/zsh_bridge/`。
3. **重启 Home Assistant**（设置 → 系统 → 重新启动）。

### 手动安装

把仓库里的 `custom_components/zsh_bridge/` 整个目录复制到 HA 的
`/config/custom_components/zsh_bridge/`（Docker：`docker cp custom_components/zsh_bridge <ha容器>:/config/custom_components/zsh_bridge`），
然后重启 HA。

**依赖**：`manifest.json` 精确 pin `tinytuya==1.22.0`，HA 会用 uv 自动安装（`requests` / PyYAML 是 HA
核心自带，不列）。HA 需要能访问 PyPI；直连慢/不稳时在 HA 容器环境配
`UV_DEFAULT_INDEX=https://mirrors.aliyun.com/pypi/simple/`。没有其它依赖或构建步骤。

## 添加集成（Config Flow）

设置 → 设备与服务 → **添加集成** → 搜 **智好生活桥** / `zsh_bridge`：

1. **选择方式**：`手动配置` 或 `从现有 config.yaml 导入（推荐）`。
2. `1/2 · 网关连接`：网关地址（只填 IP/主机名）、网关用户名（默认 `admin`）、网关密码。
   提交时实调 `Gateway.login()`：`cannot_connect` / `invalid_auth` 会停在原步骤。
3. `2/2 · Zigbee 局域网（Tuya 6668）`：启用开关 + `GW_DEV` + `localKey`（这里不连 6668；
   没有 Zigbee 设备可关闭，之后在「重新配置」里补）。
4. **确认** → 创建 entry → 立即 setup（首轮失败 → HA 自动重试；凭据被拒 → 重新验证）。

导入路径：粘贴旧 `config/config.yaml` 全文（或复制为 `/config/zsh_bridge_import.yaml` 后勾选读取）。
只读取 `devices` / `gateway.poll_interval` / `tuya.poll_interval`；`mqtt.*` / `web.*` / 旧 bemfa 段忽略。
**凭据不写在 config.yaml 里**，下一步单独填（`GW_USER` / `GW_PASS` / `GW_DEV` / `GW_LOCAL_KEY`）。
精简样例见 [`docs/config.example.yaml`](docs/config.example.yaml)。
配置成功后：8 台设备 + 1 个网关 hub；8 个主实体（`climate`×6、`fan`×1、`light`×1），无额外重复实体。

## 配置（Configure / Options）

集成卡片 → **配置** → 菜单：

1. **轮询参数**：`gateway_poll_interval`（默认 8s）、`tuya_poll_interval`（默认 20s）；保存后自动 reload。
2. **设备表**：选设备编辑 / `➕ 新增设备…`；KNX 映射是多行 YAML 文本框；可改 name / 映射 / 类型，
   **aid 创建后不可改**；删除要确认。改完自动 reload（不用重启 HA）。
3. **扫描网关设备**：只读扫描网关已接入的 Zigbee 子设备。扫描源 = `KnxService.loadModules`
   的 Zigbee 名单（带 `type` / 默认名）∪ `subdev_query` 在线列表 ∪ `options.devices` 里已配置的 cid
   （两个来源无响应都会重试 3 次，总预算约 60 秒）→ 读每个 cid 的 dps：
   `…复合开关` → **dp24–27 的 light 通道**；`开合帘电机` → 每台一个 **curtain** 候选
   （`dp=state_dp=1`）。已添加的只在说明里列出、不可再选；勾选或「全选」后：
   light `aid=light_{cid}_{dp}`、curtain `aid=curtain_{cid}`，保存即自动 reload。
   - 不配网、不扫 KNX（loadModules 的 7 条 KNX 忽略）、不自动添加、不猜房间名
     （label = `{type 短名} {cid} · dp{n}` / `{type 短名} {cid}`）。
   - 不改已有设备与轮询参数；同一 `(cid, dp)` / 同一 cid 的 curtain 不会重复添加。
   - 扫描期间持 Tuya 本地锁，Tuya 轮询最多被推迟约 60 秒（KNX 不受影响）；没配 Tuya 凭据时会提示先「重新配置」。
4. **从 config.yaml 导入 / 导出**：先摘要后确认（整体替换）；导出 YAML 只含 `devices` + 2 个轮询参数，不含凭据。

凭据修改走集成条目 `⋯` → **重新配置**（host 只读；要换网关地址：导出 YAML → 删除集成 → 新 host
重新添加 → 导入）或 **重新验证**（只问密码）。

## 从旧 zsh-bridge 迁移（避免同 localKey 双连）

0. 备份旧 `config/config.yaml`、`config/secrets.env`（只读备份，不提交）。
1. 按上面装好集成并重启 HA，**先不要创建 entry**。
2. **停旧 zsh-bridge**（必须在创建 entry 前）：
   - NAS（旧 compose 部署）：在旧部署目录 `docker compose stop zsh-bridge`
     （mosquitto 只给旧桥做 discovery 时可一并停）。
   - 本机旧容器：`docker stop zsh-bridge`；再 `docker update --restart=no zsh-bridge`，
     确认 `docker ps | grep zsh-bridge` 无输出。
3. 在 HA 添加集成 → **从现有 config.yaml 导入** → 粘贴旧 config.yaml → 填 `secrets.env` 里的凭据 → 确认。
4. 验证：8 台设备 + hub、`climate`×6 / `fan`×1 / `light`×1；控制 1 台空调看报文，等 8s×7 module 一轮后看状态回读。
5. 清旧 **MQTT discovery** 实体：设置 → 设备与服务 → MQTT → 设备 → 删旧的 `zhsh_*` 设备（8 台）；
   若 MQTT 集成只被旧桥使用可移除/禁用。旧 `zhsh_*` 是 retained，只停旧桥不会自动消失。
   **旧 bridge 的云 MQTT 入口随旧 bridge 一起停用。**
6. 收尾：旧部署目录里禁用 zsh-bridge 服务（别删文件），旧镜像保留作回滚。旧 Web 8080 不再需要。

**回滚**：HA 删除 zsh_bridge entry → 旧目录 `docker compose up -d zsh-bridge`（或 `docker start zsh-bridge`）
→ 旧 8080 / MQTT discovery 恢复；旧 config 未改。回滚后不要再保留 HA 的 entry（会双连）。

**网络**：HA Docker 必须能到网关 `80`（HTTP）与 `6668`（Tuya）。不通时检查：
`docker exec -it <ha容器> sh -c 'nc -vz 192.168.1.2 6668'`（或 `wget -qO- http://192.168.1.2/`）——**待用户验证**。

## 文档

| 文档 | 内容 |
|---|---|
| [`docs/design.md`](docs/design.md) | HA 集成设计：Config Flow / Options / 实体映射 / coordinator / 118 条验收 |
| [`docs/design-discovery.md`](docs/design-discovery.md) | 扫描网关设备 + 批量添加灯设计：59 条验收 |
| [`docs/design-scan2.md`](docs/design-scan2.md) | loadModules 补全扫描（8 灯 + 4 帘电机）设计：54 条 T 验收 |
| [`docs/acceptance.md`](docs/acceptance.md) | HA 集成最终验收记录（历史，基线 `fd45768`） |
| [`docs/acceptance-discovery.md`](docs/acceptance-discovery.md) | 扫描功能最终验收记录（历史，基线 `591723e`） |
| [`docs/test-report.md`](docs/test-report.md) | 测试报告汇总（两阶段） |
| [`docs/config.example.yaml`](docs/config.example.yaml) | 旧 `config.yaml` 导入用的精简样例 |

> 说明：`design.md` / `design-discovery.md` / `acceptance*.md` 是 2026-12-22 的阶段设计与验收历史记录，
> 文中提到的旧 standalone 路径（旧 `zsh_bridge/` 包、旧 Web 控制台与旧测试）已在仓库整理中删除。
> 当前目录结构与使用方式以本 README 为准。

## 目录

```
zsh_bridge/                           # 仓库根（GitHub liwenjia6013/zsh_bridge）
├── README.md
├── hacs.json                         # HACS 元数据
├── custom_components/zsh_bridge/     # HA 自定义集成本体
│   ├── manifest.json  const.py  __init__.py
│   ├── config_flow.py                # Config Flow / Options Flow（含扫描）
│   ├── coordinator.py  entity.py  discovery.py
│   ├── climate.py  fan.py  light.py  cover.py
│   ├── gateway.py  tuya_local.py  validators.py
│   ├── strings.json
│   └── translations/{en.json,zh-Hans.json}
├── docs/                             # design / acceptance / test-report / config.example.yaml
└── tests/                            # pytest + HA hass fixture（117 项）
    ├── conftest.py  fakes.py  pytest.ini  README.md
    └── test_*.py
```

## 测试

```bash
# 依赖：/tmp/ha_test_venv（Python 3.14.2 + homeassistant 2026.8.3 +
# pytest-homeassistant-custom-component 0.13.357 + pytest 9.0.3 + tinytuya==1.22.0）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 117 passed
```

## 已知限制 / 未验证

- 真实 HACS 安装、真实 HA 2026.8.3 端到端；真实网关 `loadModules` / `queryKnx` / `subdev_query`
  的返回形状、耗时；真实 6668 并发与 reload 时序；Docker HA 到网关 80 / 6668 的网络。
- 真实前端：扫描 progress 对话框观感、25 个多选列表的滚动体验、真实 60 秒预算计时。
- 扫描期间持 Tuya 本地锁使 20s 轮询被推迟（最多约 60 秒）的实际表现。
- HA 内置 hassfest / HACS action 校验；本仓库只有本地静态断言与 hass fixture 测试。
- `current_temperature` 无对应 DP，不伪造（保持 unknown）；DP 语义（模式/风档值）来自
  `docs/config.example.yaml` 注释，真实设备回报未逐一验证。
- 同一 `gateway.host` 只允许一个 entry；要换网关地址：导出 YAML → 删除集成 → 新 host 重新添加 → 导入。

未验证项的完整清单见 `docs/design.md` §13 与 `docs/test-report.md`。
