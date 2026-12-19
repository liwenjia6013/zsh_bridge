# zsh-bridge —— 智好生活全屋（KNX + Zigbee）本地桥 · 纯 NAS 版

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

## 1. 部署（NAS）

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

### Web 控制台（不需要 HA 就能看桥接状态）

容器自带一个 Web 界面，默认监听 `8080`（compose 已映射 `8080:8080`，可在 `config.yaml` 的 `web.port` 改）：

```
http://<NAS-IP>:8080/          （本机 docker 测试: http://127.0.0.1:8080/）
```

页面 3 秒自动刷新，内容：
- **链路状态卡片**：中枢网关是否登录（含最近登录时间）、本地 MQTT 是否连接 + discovery 实体数、巴法云（小爱/米家）是否连接 + 订阅主题数、涂鸦本地轮询、KNX 轮询（最近查询的模块）、设备总数与运行时长
- **设备与状态表**：每台设备的 aid / 名称 / 类型 / 通道（KNX 模块号 或 Tuya 本地 cid）/ 实时状态 JSON；带**开 / 关**按钮和**设温**输入（直接走真实控制链路）
- **巴法云主题表**：主题、绑定设备、kind、dp、最近一条消息值
- **运行日志**：最近 150 条日志（环形缓冲）

接口（可脚本化）：`GET /api/status` 返回 JSON 状态；`POST /api/cmd` body `{"aid":"ac1","dp":"2","value":"26"}` 执行控制。

> 仅内网使用，没有登录鉴权（和原 ESP32 配置页一样）。需要对外暴露请自行加反向代理 + 认证。

### 在 Home Assistant 里接入 MQTT

你 NAS 上的 HA 是 Docker 版（没有加载项商店），所以 Mosquitto 是上面 compose 里的独立容器。

1. HA → 设置 → 设备与服务 → 添加集成 → **MQTT**
2. Broker：填 NAS 的 IP（或 `127.0.0.1` 如果 HA 用 host 网络），端口 `1883`；用户名密码留空（`mosquitto.conf` 默认允许匿名，仅内网用）
3. 保存后几十个实体自动出现（`zhsh_*` 设备）：空调/地暖/新风 的开关 + 温度设定，灯的开关等

> 想加鉴权：mosquitto 里改 `allow_anonymous false` + `password_file`，zsh-bridge 的 secrets.env 里设 `MQTT_USER/MQTT_PASS`，HA 的 MQTT 集成填同一组账号即可。

### 小爱 / 米家

- 米家 App：我的 → 其他平台设备 → 巴法云（原绑定保留，无需重配）
- 巴法云主题名后三位必须是设备类型：`001` 插座 / `002` 灯 / `005` 空调 / `006` 开关 / `009` 窗帘
- 示例配置里的对应关系：`AC005` → ac1（空调），`LIGHT002` → light1（灯，dp25）

---

## 2. 配置文件说明

### config/config.example.yaml → 复制为 config/config.yaml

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
- **改设备表只改 `config.yaml` 重启容器，不需要重建镜像。**
- 设备表从哪来：网关导出（`loadModules` 拿模块列表、`exportConfig` 拿 KNX 地址）；`config.example.yaml` 是占位示例。
- `config/config.yaml`（你的实际配置，含内网地址/cid 等）在 `.gitignore` 中，**不入库**。

### config/secrets.env（凭据，**不进镜像、不进 git**）

```
GW_USER=admin
GW_PASS=******
GW_DEV=<网关(HC5)设备 id>
GW_LOCAL_KEY=******                 # 网关 localKey（涂鸦本地协议 v3.5 的密钥）
BEMFA_UID=******                    # 巴法云私钥；留空 = 禁用小爱/米家入口
```

---

## 3. 怎么加 Zigbee 灯 / 窗帘回路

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

## 4. 本地开发 / 冒烟测试（Mac 上）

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

## 5. 本机 Docker 测试 & 镜像导出（可选）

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

## 6. 从 ESP32 迁移

1. **先停用 ESP32**（断电或改掉它的巴法云 uid），否则板子和本容器用同一个 uid 抢巴法云连接、同一条指令会执行两次。
2. 起本 compose，确认日志里三路（gateway/bemfa/mqtt）都连上。
3. HA 里加 MQTT 集成即可。
4. 原板子的配置页/热点不再需要，可以重新刷回或闲置。

## 目录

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
  webui.py      Web 控制台（8080）：状态总览/设备控制/主题表/日志（/api/status、/api/cmd）
  zlog.py       内存日志环形缓冲
  __main__.py   入口
tools/probe.py              Zigbee 子设备发现/试控工具
tools/mqtt_test_broker.py   本机冒烟测试用极简 broker（非生产）
```
