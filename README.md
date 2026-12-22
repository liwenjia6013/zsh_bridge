# zsh_bridge —— 智好生活全屋（KNX + Zigbee）本地桥 · Home Assistant 自定义集成

从 v1.0 起，主路径是 **Home Assistant 自定义集成**（HACS 可装，目录 `custom_components/zsh_bridge`）：
HA 里直接出现 8 台设备的主实体，全程本地执行，**不经涂鸦云**。

- KNX：网关 HTTP API（`controlKnx` / `queryKnx`，8s 轮一个 module）
- Zigbee：网关 `:6668` 涂鸦 LAN v3.5（tinytuya，网关 localKey + `cid`）
- 当前 8 台设备 → 6 `climate`（5 空调 + 地暖）+ 1 `fan`（新风）+ 1 `light`（示例灯）；窗帘 → `cover`
- **不再有**独立 8080 Web 控制台 / 容器 / MQTT discovery / 巴法云（小爱 / 米家）；
  旧 `zsh_bridge/` 包与部署保留，仅作参考与回滚（见文末 legacy 段）
- 设计 + 118 条验收：[docs/ha-design.md](docs/ha-design.md)

环境：Home Assistant **2026.8.3**（Docker 版，无 Add-on 商店）+ 已装 HACS。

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
`UV_DEFAULT_INDEX=https://mirrors.aliyun.com/pypi/simple/`。**不装** paho / MQTT 客户端。

## 添加集成（Config Flow）

设置 → 设备与服务 → **添加集成** → 搜 **智好生活桥** / `zsh_bridge`：

1. **选择方式**：`手动配置` 或 `从现有 config.yaml 导入（推荐）`。
2. `1/2 · 网关连接`：网关地址（只填 IP/主机名）、网关用户名（默认 admin）、网关密码。
   提交时实调 `Gateway.login()`：`cannot_connect` / `invalid_auth` 会停在原步骤。
3. `2/2 · Zigbee 局域网（Tuya 6668）`：启用开关 + `GW_DEV` + `localKey`（这里不连 6668；
   没有 Zigbee 设备可关闭，之后在「重新配置」里补）。
4. **确认** → 创建 entry → 立即 setup（失败 → HA 自动重试；凭据被拒 → 重新验证）。

导入路径：粘贴旧 `config/config.yaml` 全文（或复制为 `/config/zsh_bridge_import.yaml` 后勾选读取）。
只读取 `devices` / `gateway.poll_interval` / `tuya.poll_interval`；`mqtt.*` / `web.*` / 旧 bemfa 段忽略。
**凭据不写在 config.yaml 里**，下一步单独填（`GW_USER` / `GW_PASS` / `GW_DEV` / `GW_LOCAL_KEY`）。
配置成功后：8 台设备 + 1 个网关 hub；8 个主实体（`climate`×6、`fan`×1、`light`×1），无额外重复实体。

## 配置（Configure / Options）

集成卡片 → **配置** → 菜单：

1. **轮询参数**：`gateway_poll_interval`（默认 8s）、`tuya_poll_interval`（默认 20s）；保存后自动 reload。
2. **设备表**：选设备编辑 / `➕ 新增设备…`；KNX 映射是多行 YAML 文本框；可改 name / 映射 / 类型，
   **aid 创建后不可改**；删除要确认。改完自动 reload（不用重启 HA）。
3. **扫描网关设备**：只读扫描网关已接入的 Zigbee 子设备（`subdev_query`，无响应自动重试 3 次；并把
   `options.devices` 里已配置的 cid 也补查一遍）→ 读每个 cid 的 dps → 列出 **dp24–27** 继电器通道。
   已添加的 `(cid, dp)` 只在说明里列出、不可再选；勾选（或勾「全选」）后每通道追加一条 `type=light`
   设备（`aid=light_{cid}_{dp}`、`dp=state_dp=通道号`），保存即自动 reload，HA 里多出对应 light 实体。
   - 不配网、不扫 KNX、不自动添加；不改已有设备与轮询参数；同一 `(cid, dp)` 不会重复添加。
   - 扫描期间持 Tuya 本地锁，Tuya 轮询最多被推迟约 60 秒（KNX 不受影响）；没配 Tuya 凭据时会提示先「重新配置」。
4. **从 config.yaml 导入 / 导出**：先摘要后确认（整体替换）；导出 YAML 只含 `devices` + 2 个轮询参数，不含凭据。

凭据修改走集成条目 `⋯` → **重新配置**（host 只读；要换网关地址：导出 YAML → 删除集成 → 新 host
重新添加 → 导入）或 **重新验证**（只问密码）。

## 从旧 zsh-bridge 迁移（避免同 localKey 双连）

0. 备份旧 `config/config.yaml`、`config/secrets.env`（只读备份，不提交）。
1. 按上面装好集成并重启 HA，**先不要创建 entry**。
2. **停旧 zsh-bridge**（必须在创建 entry 前）：
   - NAS（compose）：`cd /volume1/docker/zsh-bridge && docker compose stop zsh-bridge`
     （mosquitto 只为旧桥做 discovery 时可一并停）。
   - 本机：`docker stop zsh-bridge`；再 `docker update --restart=no zsh-bridge`，确认 `docker ps | grep zsh-bridge` 无输出。
3. 在 HA 添加集成 → **从现有 config.yaml 导入** → 粘贴旧 config.yaml → 填 `secrets.env` 里的凭据 → 确认。
4. 验证：8 台设备 + hub、`climate`×6 / `fan`×1 / `light`×1；控制 1 台空调看报文，等 8s×7 module 一轮后看状态回读。
5. 清旧 **MQTT discovery** 实体：设置 → 设备与服务 → MQTT → 设备 → 删旧的 `zhsh_*` 设备（8 台）；
   若 MQTT 集成只被旧桥使用可移除/禁用。旧 `zhsh_*` 是 retained，只停旧桥不会自动消失。
   **旧 bridge 的巴法云（小爱 / 米家）入口随旧 bridge 一起停用。**
6. 收尾：旧部署目录里禁用 zsh-bridge 服务（别删文件），旧镜像保留作回滚。旧 Web 8080 不再需要。

**回滚**：HA 删除 zsh_bridge entry → 旧目录 `docker compose up -d zsh-bridge`（或 `docker start zsh-bridge`）
→ 旧 8080 / MQTT discovery 恢复；旧 config 未改。回滚后务必不要再保留 HA 的 entry（会双连）。

**网络未验证**：HA Docker 必须能到网关 `80`（HTTP）与 `6668`（Tuya）。不通时检查：
`docker exec -it <ha容器> sh -c 'nc -vz 192.168.1.2 6668'`（或 `wget -qO- http://192.168.1.2/`）；标为待用户验证。

**未验证**：真实 HA 实例里 HACS 端到端安装、真实网关 `queryKnx/subdev_query` 形状、真实 6668 并发、
Docker HA 网络；以上为 API 级 pytest + hass fixture 验证，详见 `docs/ha-design.md` §13。

---

## 旧 standalone Web 控制台 / 容器（legacy，仅回滚）

> 下面是旧独立桥（8080 Web 控制台 + MQTT discovery + 巴法云 + mosquitto）的文档，**不是当前主路径**。
> 用户已明确新集成**不要巴法云 / 小爱 / 米家**；旧 bridge 的巴法云入口随旧 bridge 一起停用。
> 旧代码/镜像/部署目录保留作回滚；当前 HA 集成不要启动这一套。

替代原 ESP32 固件的**纯 NAS** 方案：一个 Docker 容器把所有控制逻辑接过来，
**完全本地执行**（不经涂鸦云），同时保留**小爱/米家（巴法云）**入口。

```
小爱 / 米家 App ──云── 巴法云 ──MQTT──┐
                                       ▼
Home Assistant（你的 NAS 容器）──MQTT──▶ zsh-bridge 容器 ──▶ 中枢网关 192.168.1.2
                                       ▲                    ├─ HTTP controlKnx → 空调/地暖/新风 (KNX 本地)
                    zsh-mosquitto ─────┘                    └─ TCP 6668 Tuya LAN v3.5 → 灯/窗帘 (Zigbee 本地)
```

| 能力 | 实现 |
|---|---|
| KNX 气候（空调×5、地暖、新风） | 网关 HTTP API：登录拿 PHPSESSID → `controlKnx` / `queryKnx`（8s 轮询） |
| Zigbee 灯/窗帘回路 | 网关 `<网关IP>:6668` 涂鸦局域网协议 v3.5（网关 localKey，`cid`=Zigbee 节点 id） |
| Home Assistant | 局域网 MQTT + 自动发现（`homeassistant/.../config`），topic 约定沿用原固件 `zhsh/<aid>/*` |
| 小爱 / 米家 | 巴法云 MQTT（`mqtt.bemfa.com:9501`，clientId=uid）；订阅主题收 on/off/on#温度，状态回写 |
| 配置/应用分离 | 镜像里只有代码；`config/config.yaml`（设备表、主题表） + `config/secrets.env`（凭据）挂载进容器 |

---

### 1. 部署（NAS）

```bash
# 把整个目录传到 NAS，例如 /volume1/docker/zsh-bridge
cd /volume1/docker/zsh-bridge

# 1) 准备配置（如果还没填）
cp config/secrets.env.example config/secrets.env
cp config/config.example.yaml config/config.yaml
vi config/secrets.env      # GW_USER / GW_PASS / GW_DEV / GW_LOCAL_KEY / BEMFA_UID
vi config/config.yaml      # 按自家网关/面板/主题改（见下）

# 2) 起容器（mosquitto + zsh-bridge）
docker compose up -d --build
docker compose logs -f zsh-bridge
```

首次启动成功日志应该看到：

```
[main] 配置加载：8 台设备，2 个巴法云主题
[webui] Web 控制台已启动: http://<本机IP>:8080/
[ha_mqtt] MQTT connected (mosquitto:1883)
[ha_mqtt] HA discovery published (8 台)
[gateway] gateway login OK
[bemfa] 巴法云已连接，订阅 2 主题
```

#### Web 控制台（不需要 HA 就能看桥接状态）

容器自带一个 Web 界面，默认监听 `8080`（compose 已映射 `8080:8080`，可在 `config.yaml` 的 `web.port` 改）：

```
http://<NAS-IP>:8080/          （本机 docker 测试: http://127.0.0.1:8080/）
```

页面是单文件内嵌 CSS/JS（无外链依赖），5 个视图用 hash 路由：

- `#/overview` **现状**：5 条链路状态（中枢网关 / 本地 MQTT / 巴法云 / 涂鸦本地 Zigbee / KNX 轮询）、设备卡（开 / 关、设温、窗帘）、类型筛选、运行日志（全部 / 警告以上、复制、仅贴底时自动滚动）。设备卡 3 秒刷新，不覆盖正在编辑的输入。
- `#/scan` **扫描设备**（按需，不在轮询里）：`loadModules` 列出网关 KNX 模块，`subdev_query().data.online` 列出已接入的 Zigbee 子设备并逐 cid 读 dps；标出已桥接 / 未桥接，可带入桥接设置。只读，不配网、不扫 KNX 总线；KNX 在线状态无字段时显示“未知”。
- `#/bridges` **桥接设置**：`config.devices` 增删改，含 KNX 映射、Zigbee cid/dp、校验与撤销。
- `#/bemfa` **巴法云主题**：`bemfa.topics` 增删改，主题名后缀 / kind 不一致会提示。
- `#/settings` **参数设置**：10 个白名单参数（gateway.host / gateway.poll_interval / tuya.poll_interval / web.port / mqtt.host / mqtt.port / mqtt.base_topic / mqtt.discovery_prefix / bemfa.server / bemfa.port）；凭据只读，不显示也不可改。

接口（可脚本化）：
- `GET /api/status`（旧接口不变）；`POST /api/cmd` body `{"aid":"ac1","dp":"2","value":"26"}` 执行控制（旧接口不变）。
- `GET /api/scan` 读最新扫描快照（不触发扫描）；`POST /api/scan` 触发扫描（202；运行中重复 POST 返回当前快照）。状态 `idle / running / done / partial / error`，结果只在内存，重启清空。
- `GET /api/config` 读原始 `config.yaml` 的 `params / devices / topics / rev / writable / shadowed`；`POST /api/config` body `{"section":"params|devices|topics","rev":"<sha256>","data":...}`。`rev` 过期 409，字段校验 400，只读 / IO 错误 500；`params` 结构的嵌套形状同 config.yaml。

**Web 保存 config.yaml 的行为**（桥接 / 主题 / 参数三页）：
- 只写白名单字段，不碰 `secrets.env`；保存成功返回新 `rev` 与 `restart_required: true`。**保存后需重启容器生效**，页面不会自动重启。
- 原子写：同目录临时文件 + fsync + 旧文件备份 `config.yaml.bak` + `os.replace`。YAML 注释与排版会丢失（有 `.bak` 备份）。
- 需要可写挂载：`docker-compose.yml` 里必须是 `./config:/config`（不要 `:ro`）；只读挂载时保存返回 `readonly`，页面提示怎么改。
- 环境变量或 secrets.env 中的 `GW_HOST` / `MQTT_HOST` / `MQTT_PORT` 覆盖同名 config 字段时，`/api/config` 的 `shadowed` 会给出提示。
- `web.port` 改后需同步 compose 的 ports 映射；改 `mqtt.base_topic` / `discovery_prefix` / aid 会影响 HA 实体 topic，保存前有提示。

> 仅内网使用，没有登录鉴权（和原 ESP32 配置页一样）。需要对外暴露请自行加反向代理 + 认证。

#### 在 Home Assistant 里接入 MQTT

你 NAS 上的 HA 是 Docker 版（没有加载项商店），所以 Mosquitto 是上面 compose 里的独立容器。

1. HA → 设置 → 设备与服务 → 添加集成 → **MQTT**
2. Broker：填 NAS 的 IP（或 `127.0.0.1` 如果 HA 用 host 网络），端口 `1883`；用户名密码留空（`mosquitto.conf` 默认允许匿名，仅内网用）
3. 保存后几十个实体自动出现（`zhsh_*` 设备）：空调/地暖/新风 的开关 + 温度设定，灯的开关等

> 想加鉴权：mosquitto 里改 `allow_anonymous false` + `password_file`，zsh-bridge 的 secrets.env 里设 `MQTT_USER/MQTT_PASS`，HA 的 MQTT 集成填同一组账号即可。

#### 小爱 / 米家

- 米家 App：我的 → 其他平台设备 → 巴法云（原绑定保留，无需重配）
- 巴法云主题名后三位必须是设备类型：`001` 插座 / `002` 灯 / `005` 空调 / `006` 开关 / `009` 窗帘
- 示例配置里的对应关系：`AC005` → ac1（空调），`LIGHT002` → light1（灯，dp25）

---

### 2. 配置文件说明

#### config/config.example.yaml → 复制为 config/config.yaml

```yaml
gateway:
  host: 192.168.1.100         # 网关地址（示例）
  poll_interval: 8            # KNX 状态轮询（秒，模块轮转）
tuya:
  poll_interval: 20           # Zigbee 子设备状态轮询（秒）
mqtt:
  host: mosquitto             # compose 服务名（裸机直接跑时用环境变量 MQTT_HOST=127.0.0.1）
  port: 1883
  base_topic: zhsh
  discovery_prefix: homeassistant
bemfa:
  server: mqtt.bemfa.com
  port: 9501
  topics:                     # 小爱/米家主题 → 设备映射（主题名后三位=设备类型）
    - {topic: AC005,    device: ac1,    kind: ac,    dp: "1"}
    - {topic: LIGHT002, device: light1, kind: light, dp: "25"}
devices:
  - aid: ac1                  # aid = HA 实体名（zhsh_<aid>）
    name: 空调1
    type: ac
    module: "255"             # 网关模块 id（queryKnx 用，以自家网关导出为准）
    state_dp: "1"             # 主状态 dp
    temp_dp: "2"
    temp_min: 16
    temp_max: 32
    knx:                      # dp → KNX 地址 + 数据类型(0=开关 1=枚举 2=数值)
      "1": {addr: "12/1/0", type: 0}
      "2": {addr: "12/4/0", type: 2}
      "4": {addr: "12/2/0", type: 1}
      "5": {addr: "12/3/0", type: 1}
  - aid: light1
    name: 示例灯
    type: light               # light / curtain
    cid: a4c1380000000000     # Zigbee 节点 id（占位，实际用 tools/probe.py 查）
    dp: "25"
    state_dp: "25"
```

- **KNX 设备**：有 `knx:` 段即为本地 HTTP 直控；`module` 用于状态轮询。
- **Zigbee 设备**：`cid` + `dp`，走网关 6668 本地协议；`type: curtain` 时 `dp` 填 `"1"`（值 open/close/stop）。
- **改设备表可手改 `config.yaml`，也可用 Web 控制台（`#/bridges` / `#/bemfa` / `#/settings`）；都要重启容器生效，不需要重建镜像。** Web 保存会丢 YAML 注释（自动备份 `config.yaml.bak`）且要求 compose 的 config 挂载可写（`./config:/config`）。
- 设备表从哪来：网关导出（`loadModules` 拿模块列表、`exportConfig` 拿 KNX 地址）；`config.example.yaml` 是占位示例。Web 的 `#/scan` 可以按需扫描网关当前在线的 Zigbee 子设备与 KNX 模块并标出未桥接。
- `config/config.yaml`（你的实际配置，含内网地址/cid 等）在 `.gitignore` 中，**不入库**；`config/config.yaml.bak` 与临时文件也已忽略。

#### config/secrets.env（凭据，**不进镜像、不进 git**）

```
GW_USER=admin
GW_PASS=******
GW_DEV=<网关(HC5)设备 id>
GW_LOCAL_KEY=******                 # 网关 localKey（涂鸦本地协议 v3.5 的密钥）
BEMFA_UID=******                    # 巴法云私钥；留空 = 禁用小爱/米家入口
```

---

### 3. 怎么加 Zigbee 灯 / 窗帘回路

1. 列出网关下子设备并看它们的 dp（只读，安全）：

   ```bash
   docker compose exec zsh-bridge python /app/tools/probe.py 2>/dev/null || \
   CONFIG_DIR=./config .venv/bin/python tools/probe.py
   ```

   输出形如 `a4c138xxxxxxxx -> {'18': 'switch_1', '19': 'switch_2', '24': False, '25': True, ...}`；
   面板回路就是 24/25/26/27 这几个布尔 dp。
2. 到 `config/config.yaml` 的 `devices:` 下加一条（参考文件里的注释示例），`dp` 填 24/25/…
3. 想接小爱：巴法云建一个 `xxx002` 主题，把它加到 `bemfa.topics:` 里，重启容器；米家 App 里重新绑定巴法云即可。
4. 试控制（会真的动作）：`tools/probe.py <cid> 24 true` / `... false`。

> 上面示例里的 `a4c1380000000000` / `AC005` / `LIGHT002` 均为占位；实际部署时把 `tools/probe.py` 查到的真实 cid 与你的巴法云主题填进 `config.yaml`。

---

### 4. 本地开发 / 冒烟测试（Mac 上）

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# 用自带极简 broker（仅测试用；生产用 mosquitto 容器）
.venv/bin/python tools/mqtt_test_broker.py &

# 复制一份测试配置（去掉 BEMFA_UID，避免和板子抢同一个巴法云 clientId）
cp -r config test-config   # 删掉 test-config/secrets.env 里的 BEMFA_UID 行
CONFIG_DIR=./test-config .venv/bin/python -m zsh_bridge
```

已验证（2026-12-19）：
- 8 台设备 discovery 发布（switch×8 / number×6 / sensor×2）
- 状态轮询：`zhsh/ac1/state = {"1": false, "2": 26, "4": 3, "5": 3}`、`zhsh/light1/state = {"25": false}`
- HA 命令 → `controlKnx 12/4/0 type=2 value=26 -> OK`、`set_dp a4c1380000000000 25=True -> True`
- 巴法云连接订阅 2 主题 + 状态回写（`AC005 = off` / `LIGHT002 = off`）；消息解析单测通过

---

### 5. 本机 Docker 测试 & 镜像导出（可选）

装了 Docker Desktop（Mac）后可以在本机完整预演部署态：

```bash
cd zsh-bridge
docker compose up -d --build          # 同 Dockerfile/compose，本机起 mosquitto + zsh-bridge
docker compose logs -f zsh-bridge     # 看 gateway/bemfa/mqtt 三路日志
# 用 mqtt 客户端看发现与状态（不装客户端也可以用一次性容器）：
docker run --rm --network host eclipse-mosquitto:2 \
  mosquitto_sub -h 127.0.0.1 -p 1883 -t '#' -v
```

想在本机看 HA 效果：把 compose 里注释掉的 `homeassistant` 服务放开（或另起 `ghcr.io/home-assistant/home-assistant:stable`），
打开 `http://localhost:8123` 完成初始化 → 添加 MQTT 集成 → broker 填 `mosquitto` 或 `host.docker.internal`（或 NAS IP）、端口 1883。

「构建一次，到处部署」：把镜像导出带到 NAS：

```bash
# ⚠️ 绿联 NAS 一般是 x86_64，Mac 是 arm64 —— 给 NAS 用必须按 amd64 构建
docker build --platform linux/amd64 -t zsh-bridge:1.0 .
docker save zsh-bridge:1.0 | gzip > zsh-bridge-1.0.tar.gz

# NAS 上：
docker load < zsh-bridge-1.0.tar.gz
# 然后 docker-compose.yml 里 zsh-bridge 的 `build: .` 换成 `image: zsh-bridge:1.0`，再：
docker compose up -d
```

注意：**同一时间只能有一个客户端用同一个 BEMFA_UID**（本机测试容器与 NAS 容器别同时开）；本机测试时不要和 NAS 上已运行的实例并存。

### 6. 从 ESP32 迁移

1. **先停用 ESP32**（断电或改掉它的巴法云 uid），否则板子和本容器用同一个 uid 抢巴法云连接、同一条指令会执行两次。
2. 起本 compose，确认日志里三路（gateway/bemfa/mqtt）都连上。
3. HA 里加 MQTT 集成即可。
4. 原板子的配置页/热点不再需要，可以重新刷回或闲置。

### 目录

```
Dockerfile / docker-compose.yml / requirements.txt
config/config.example.yaml     设备表、巴法云主题表（占位示例）
config/config.yaml             本机实际配置（.gitignore，不入库）
config/secrets.env.example     凭据模板
mosquitto/mosquitto.conf       内网匿名 MQTT
zsh_bridge/
  config.py     配置加载（yaml + secrets.env + env 覆盖）
  gateway.py    网关 HTTP（login/controlKnx/queryKnx/loadModules/exportConfig）
  tuya_local.py 网关 6668 本地协议 v3.5（tinytuya）
  core.py       状态缓存、命令路由、轮询
  ha_mqtt.py    HA discovery + zhsh/<aid>/* 命令/状态
  bemfa.py      巴法云 MQTT（小爱/米家入口）
  webui.py      Web 控制台（8080）：5 视图单页 + /api/status /api/cmd /api/scan /api/config
  config_store.py config.yaml 白名单校验、rev 冲突、原子写与 config.yaml.bak
  scanner.py    按需扫描（KNX loadModules + Zigbee subdev_query）
  zlog.py       内存日志环形缓冲
  __main__.py   入口
tools/probe.py              Zigbee 子设备发现/试控工具
tools/mqtt_test_broker.py   本机冒烟测试用极简 broker（非生产）
```
