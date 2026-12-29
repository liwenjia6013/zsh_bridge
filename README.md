# zsh_bridge — 智好生活全屋（KNX + Zigbee）本地桥 · Home Assistant 自定义集成

zsh_bridge 是一个 **Home Assistant 自定义集成**（HACS 可装，`custom_components/zsh_bridge`）：
把智好生活（KNX + Zigbee）网关接进 HA，全程局域网执行，**不经涂鸦云**。

- KNX：网关 HTTP API（`controlKnx` / `queryKnx`）；每 `gateway_poll_interval`（默认 8s）轮一个 module。
- Zigbee：网关 `:6668` Tuya LAN v3.5（`tinytuya` + 网关 localKey + `cid`）；每 `tuya_poll_interval`（默认 20s）`status_many`。
- 映射：`ac` / `thermostat` → `climate`；`freshair` → `fan`；`light` → `light`；`curtain` → `cover`。
  按 `docs/config.example.yaml` 的 8 台设备 → 6 `climate` + 1 `fan` + 1 `light`；Options 里可继续加设备。
- **不含** MQTT discovery / 云 MQTT / 独立 Web 控制台。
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
`/config/custom_components/zsh_bridge/`，然后重启 HA。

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
配置成功后：8 台设备（7 个 KNX 设备 + 1 个复合开关设备；没有 hub 设备）；8 个主实体
（`climate`×6、`fan`×1、`light`×1），无额外重复实体。

**设备按物理模块合并**：同一 `cid` 的 2–4 个 light 通道共用一个「复合开关」设备（按通道数名
`二路/三路/四路复合开关 <cid>`，model=`复合开关`）——当前 45 台设备在 HA 里是 **21 个设备**：
5 空调 + 1 地暖 + 1 新风 + 10 复合开关 + 4 开合帘电机；34 个 light 实体（unique_id / entity_id 不变）
挂在这 10 个复合开关设备下，7 个 KNX 与 4 个 curtain 设备照旧。不再有「智好生活桥」hub / via_device。
未改名的 light 默认名是 `<复合开关名> dpNN`；用户改过的实体名、entity_id、区域、仪表盘按 entity_id 保留。
旧 34 个灯设备 + hub 在 setup 时幂等迁移删除；用旧 light **device_id** 的设备级自动化/条件需重新指向新的
复合开关设备（device-level 引用无法自动迁移）。

## 配置（Configure / Options）

集成卡片 → **配置** → 菜单：

1. **轮询参数**：`gateway_poll_interval`（默认 8s）、`tuya_poll_interval`（默认 20s）；保存后自动 reload。
2. **设备表**：选设备编辑 / `➕ 新增设备…`；KNX 映射是多行 YAML 文本框；可改 name / 映射 / 类型，
   **aid 创建后不可改**；删除要确认。改完自动 reload（不用重启 HA）。
   **窗帘（curtain）** 的编辑表单另有 **「开合反向（窗帘）」** 勾选框（`invert`，默认关）：勾上后
   `open_cover` 发 dp1=`close`、`close_cover` 发 dp1=`open`，开/关状态也反过来；`stop` 不变；
   仅窗帘有效（非窗帘表单不显示这个字段），`invert: true` 才写进对应 device dict
   （缺省不写 key，老配置不改）；`docs/design-curtain-invert.md`。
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
4. **实时监测（按开关找通道）**：先选监测时长 **10 / 20 / 30 / 60 秒（默认 20 秒）**；每秒读一次
   38 个已知 Zigbee 通道（当前设备表里的 34 个 light dp24–27 + 4 个 curtain dp1；14 个 cid）。
   - 有任意通道变化后进入 **3 秒静默**：3 秒内没有新变化就**提前结束**并马上出结果；3 秒内又有变化 →
     重新计时；一直没有变化就**跑满所选时长**。结果头显示 `计划 N 秒 · 实际 Y.Y 秒 · 提前结束（变化后 3 秒无新变化）/ 到时结束 · 有效轮询 ok/total 轮`。
   - 基线 = 每通道第一笔有效读数；逐轮比较后列出有变化的 `cid · dp`、旧值→新值（灯 开/关，帘 open/close/stop）、
     `T+Ns`、次数与当前设备名。结果在结束时一次显示（HA 进度框只有固定文案，不逐秒刷表）。
   - 只读：不改设备表 / 轮询参数；整段实际窗口持 Tuya 本地锁（早停就不等满），Tuya 20s 轮询/控制最多被推迟约所选秒数（KNX 不受影响）。
   - 类型 label 只调 1 次 `loadModules`（不重试）取，失败回退当前设备名并在结果里给 issue；不猜房间。
   - 另有 `monitor_busy` / `monitor_no_tuya` / `monitor_no_channels` / `monitor_error` 状态；
     缺值不当「关」，部分轮询失败给 issue；`monitor_again` 回到时长表单（默认上次选的时长），时长只在 flow 内存、不写 options。
5. **HomeKit 同步**：一页清单把 zsh_bridge 实体逐个列出来、勾选是否同步到 Apple「家庭」App。
   - 当前 45 个实体里 19 个已禁用（不列可勾，只在说明里列数量+名单；请先在 HA 实体设置里启用）→
     可勾选 26 个（含 1 个标「已隐藏」的）；**默认勾选 25 个** = 现在 HomeKit 桥 filter 实际放行的。
   - 状态唯一真源 = HomeKit config entry 的 `options.filter`（用 HA 的 `EntityFilter` 判定）；不给
     zsh_bridge 加新存储字段。保存只改 filter 里 zsh_bridge 可勾选实体的
     `include_entities` / `exclude_entities`：**不改 `include_domains`**、不动其它集成（13 个美的）的排除项、
     不改设备表 / 轮询 / `entity_id` / `unique_id`。
   - 勾一个域未包含的实体 → 写 `include_entities`（不改 `include_domains`）；取消 → 写 `exclude_entities`。
     勾那盏已隐藏的灯会写 `include_entities` 显式放行。`全选` 含 hidden、不含 disabled。
   - 保存后由 HomeKit 自己的 update listener 重载桥（可能短暂断开几秒）；HA 自带 HomeKit options 里改过筛选，
     回来这里会按最新 filter 重新算。找不到桥 / 多个桥 / 未加载 / filter 非法 → 只提示不写。
     详见 `docs/design-homekit-sync.md`。
6. **从 config.yaml 导入 / 导出**：先摘要后确认（整体替换）；导出 YAML 只含 `devices` + 2 个轮询参数，不含凭据。

凭据修改走集成条目 `⋯` → **重新配置**（host 只读；要换网关地址：导出 YAML → 删除集成 → 新 host
重新添加 → 导入）或 **重新验证**（只问密码）。

## 文档

| 文档 | 内容 |
|---|---|
| [`docs/design.md`](docs/design.md) | HA 集成设计：Config Flow / Options / 实体映射 / coordinator / 118 条验收 |
| [`docs/design-discovery.md`](docs/design-discovery.md) | 扫描网关设备 + 批量添加灯设计：59 条验收 |
| [`docs/design-scan2.md`](docs/design-scan2.md) | loadModules 补全扫描（8 灯 + 4 帘电机）设计：54 条 T 验收 |
| [`docs/design-monitor.md`](docs/design-monitor.md) | Options「实时监测」按开关找通道设计：64 条 U 验收 |
| [`docs/design-monitor-fast.md`](docs/design-monitor-fast.md) | 实时监测「更快看到结果」：时长可选 + 变化后 3 秒早停设计：56 条 U 验收 |
| [`docs/design-device-grouping.md`](docs/design-device-grouping.md) | 设备与网关一致：按物理模块合并（46→21 设备）设计：50 条 U 验收 |
| [`docs/design-curtain-invert.md`](docs/design-curtain-invert.md) | 窗帘「开合反向」per-device invert 选项设计：48 条 U 验收 |
| [`docs/design-homekit-sync.md`](docs/design-homekit-sync.md) | Options「HomeKit 同步」清单设计：50 条 U 验收 |
| [`docs/acceptance.md`](docs/acceptance.md) | HA 集成最终验收记录（历史，基线 `fd45768`） |
| [`docs/acceptance-discovery.md`](docs/acceptance-discovery.md) | 扫描功能最终验收记录（历史，基线 `591723e`） |
| [`docs/acceptance-scan2.md`](docs/acceptance-scan2.md) | loadModules 补全扫描最终验收记录（54 条 T） |
| [`docs/test-report.md`](docs/test-report.md) | 前两阶段测试报告汇总 |
| [`docs/test-report-scan2.md`](docs/test-report-scan2.md) | loadModules 补全扫描测试报告 |
| [`docs/acceptance-monitor.md`](docs/acceptance-monitor.md) | 实时监测验收记录 |
| [`docs/test-report-monitor.md`](docs/test-report-monitor.md) | 实时监测测试报告 |
| [`docs/config.example.yaml`](docs/config.example.yaml) | 旧 `config.yaml` 导入用的精简样例 |

> 说明：`design*.md` / `acceptance*.md` 是阶段设计与验收的历史记录，当前目录结构与使用方式以本 README 为准。

## 目录

```
zsh_bridge/                           # 仓库根（GitHub liwenjia6013/zsh_bridge）
├── README.md
├── hacs.json                         # HACS 元数据
├── custom_components/zsh_bridge/     # HA 自定义集成本体
│   ├── manifest.json  const.py  __init__.py
│   ├── config_flow.py                # Config Flow / Options Flow（含扫描 / 实时监测）
│   ├── coordinator.py  entity.py  discovery.py  monitor.py
│   ├── climate.py  fan.py  light.py  cover.py
│   ├── gateway.py  tuya_local.py  validators.py
│   ├── strings.json
│   ├── translations/{en.json,zh-Hans.json}
│   └── brand/{icon.png,icon@2x.png}  # HA 本地品牌图标
├── docs/                             # design / acceptance / test-report / config.example.yaml
└── tests/                            # pytest + HA hass fixture（308 项）
    ├── conftest.py  fakes.py  pytest.ini  README.md
    └── test_*.py
```

## 测试

```bash
# 依赖：/tmp/ha_test_venv（Python 3.14.11（重建后）+ homeassistant 2026.8.3 +
# pytest-homeassistant-custom-component 0.13.357 + pytest 9.0.3 + tinytuya==1.22.0）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 308 passed
```

## 已验证

在 HA 2026.8.3（Docker）+ HACS 实测：

- HACS 安装/更新自定义仓库；重启 HA 后集成 loaded；
- Config Flow 粘贴旧 config.yaml 导入 8 台设备；Options 参数 / 设备表 / 导入导出；
- Options → 扫描网关设备（loadModules ∪ subdev online ∪ 已配置 cid）→ 12 候选 → 全选 → 45 实体
  （6 climate + 1 fan + 34 light + 4 cover）；
- 真实网关 `queryKnx` / `loadModules` / `subdev_query` 与 Tuya 6668 状态读取；HA 服务 `climate.set_temperature` 控制成功；
- Options 保存后自动 reload。

## 仍未验证

- 浏览器里看：扫描 progress 对话框观感、多选列表滚动体验（流程通过 HA REST 跑通，没在浏览器点 UI）。
- 60 秒预算真的到点：单测用假时钟覆盖了这条路径；真机扫描约 30s 正常结束。
- 6668 并发 / reload 时序压力；扫描期间 Tuya 本地锁把 20s 轮询推迟的实际表现。
- 实时监测真机可变窗口 + 3 秒早停：每秒 1 轮的实际轮数/抖动、按墙开关后的真实变化、4 个帘 dp1 是否随开关变、
  3 秒滚动重置的手感、10 秒短窗与 quiet 跨 deadline 的边界、早停后 `tuya_coord._io_lock` 立刻恢复轮询的实际表现
  （目前只有假时钟 / fake 测试）。
- 实时监测的 progress 观感、时长下拉在 HA 前端的样子与长结果文本（最多 20 通道 × 6 事件）的前端排版。
- `monitor_duration` 的 `SelectSelector` 开了 `custom_value=True`（让非法值过 schema 后由 handler 回
  `invalid_duration`）；前端是否会露出自定义输入框未看。
- 设备合并迁移真机执行（46→21 设备）：目前只在 hass fixture 里用种子 registry 测试；真实 HA 对 34 个旧灯设备
  的 area / name_by_user 冲突、device-level 自动化受影响范围、以及重启后迁移一次到位的观感未实测。
- HomeKit 同步清单：只在 hass fixture + fake HomeKit entry 验证；真机 HomeKit 桥 reload / 配件数实际变化、
  hidden 的 `include_entities` 显式放行是否真进「家庭」、与 HA 自带 HomeKit options 改动的实时联动未实测。
- HA 内置 hassfest / HACS action 校验（只有本地 pytest + hass fixture、HA API 流程）。
- DP 语义（模式/风档值）来自 config 注释；`current_temperature` 无对应 DP，按设计保持 unknown（不是未验证）。

同一 `gateway.host` 只允许一个 entry；要换网关地址：导出 YAML → 删除集成 → 新 host 重新添加 → 导入。
未验证项的完整清单见 `docs/design.md` §13 与 `docs/test-report.md`。
