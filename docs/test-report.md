# zsh_bridge · HA 集成测试报告（阶段汇总）

> 2026-12-29 追加：Options「HomeKit 同步」清单（`docs/design-homekit-sync.md`，50 条 U）实现于 config_flow.py + 三份翻译；新增 `tests/test_homekit_sync.py` 17 项；旧 init 菜单断言同步加 `homekit_sync`；`pytest -q tests` → 292 passed（275 + 17）。

> 2026-12-29 追加：桥测补测 `tests/test_homekit_sync_gaps.py` 16 项，发现 U-27 的 P2（单字符串 include_entities）并已由桥栈修复（读 filter 时 6 个 list key 严格为 list，非法 → homekit_sync_error 不写）；全量 `pytest -q tests` → **308 passed**。

> 2026-12-29 追加：真机 device_edit 500 修复——temp_min/temp_max 的 3 参 Any 改为 TextSelector（可被 voluptuous_serialize）；新增 `tests/test_device_schema_serialize.py` 14 项，旧测试 temp 输入改字符串；`pytest -q tests` → 275 passed。

> 2026-12-29 追加：窗帘「开合反向」per-device `invert`（`docs/design-curtain-invert.md`，48 条 U-01…U-48）实现于 validators / config_flow / cover / 三份翻译；新增 `tests/test_curtain_invert.py` 15 项；桥测补 `tests/test_curtain_invert_gaps.py` 9 项；`pytest -q tests` → 261 passed。

> 2026-12-27 追加：设备与网关一致 · 按物理模块合并（`docs/design-device-grouping.md`，50 条 U-01…U-50）实现于 `__init__.py` 迁移 / `entity.py` / `light.py`；新增 `tests/test_device_grouping.py` 13 项 + 桥测补测 `tests/test_device_grouping_gaps.py` 7 项，旧 hub/via 断言同步；`pytest -q tests` → 237 passed。

> 2026-12-24 追加：实时监测「更快看到结果」（`docs/design-monitor-fast.md`，56 条 U-65…U-120）实现于 `monitor.py` / `config_flow.py` 的 monitor 段；新增 `tests/test_monitor_fast.py` 15 项 + 桥测补测 `tests/test_monitor_fast_gaps.py` 15 项，旧 monitor 测试按新口径更新；`pytest -q tests` → 217 passed。

> 2026-12-23 追加：Options「实时监测」（`docs/design-monitor.md`，64 条 U）新增 `monitor.py` + `tests/test_monitor_flow.py` 18 项与 `tests/test_monitor_gaps.py` 18 项；`pytest -q tests` → 185 passed。

> 2026-12-22 追加：`loadModules` 补全扫描（scan2）的 15 项自测见 `tests/test_discovery2_flow.py`；当前 `pytest -q tests` → 149 passed。

> 2026-12-22 · 桥测 · 两份阶段报告合并；仓库整理后测试目录统一为 `tests/`（117 项）。
> 环境：`/tmp/ha_test_venv`（Python 3.14.2 · homeassistant 2026.8.3 ·
> pytest-homeassistant-custom-component 0.13.357 · pytest 9.0.3 · tinytuya==1.22.0）。
> 当前复跑：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **117 passed**。
> 历史细节（缺陷留证、逐条验收归类）保留在下面两节；旧 standalone 套件已随仓库整理删除。

---

## 一、HA 自定义集成（118 条验收）

> 2026-12-22 · 桥测（测试）· 契约 `docs/design.md`（851 行 / 118 条）
> 范围：独立复跑桥栈 tests 32 项 + 独立补测 52 项；不改产品代码。
> 测试环境：`/tmp/ha_test_venv`（Python 3.14.2 · homeassistant 2026.8.3 ·
> pytest-homeassistant-custom-component 0.13.357 · pytest 9.0.3 · tinytuya==1.22.0）。

### 1. 结论（含 2026-12-22 复验）

- 初始基线（桥栈自己的 tests）：**32 passed in 0.98s**。
- 桥测独立补测后首轮：**84 项（32 + 52）→ 81 passed, 3 failed in 2.53s**。
  3 个失败全部是新发现的产品缺陷（1×P1 + 2×P2），已原样留证并退回桥栈。
- 桥栈修复 3 处（fan 签名 / cover stop 保状态 / host 小写归一）后复验（本轮）：
  **84 passed in 2.52s，0 failed**。
- 复验确认三处修复：`fan.turn_on/off/set_preset_mode`（含 preset_mode / 无效 preset 报错）、
  curtain `stop` 保持最近 open/closed 且可再 close→stop→open、host `strip().lower()` 用于
  unique_id / login / data / reconfigure。修了 `test_flow_gaps.py` 的 `_add` helper
  （gateway 步返回 ABORT already_configured 即返回，匹配既有 `test_config_flow` 的去重时机）。
- 无巴法云 / paho 残留；无 8080 / 旧 `/api/*` / webui 残留；manifest 与 hacs.json 结构符合。
- **结论：阶段 3 测试通过（限本报告自动化的范围；未验证项见 §5）。**
- 桥测侧只改 `tests/` 与本文档；3 处产品代码由桥栈改（`fan.py` / `cover.py` / `config_flow.py`）；
  未改产品代码，未 commit / push。

### 2. 复现命令与实测输出

```bash
cd /Users/liaobuqi/project/zsh_bridge

# 全量（桥栈 32 + 桥测新增 52 = 84 项）——桥栈修复后复验
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 84 passed in 2.52s
# 修复前同命令：3 failed, 81 passed in 2.53s（缺陷留证：test_fan_turn_on_service /
#   test_cover_stop_keeps_last_state / test_host_uniqueness_is_case_insensitive）

# 只跑新补的 5 个文件
/tmp/ha_test_venv/bin/python -m pytest -q tests/test_contract_static.py \
  tests/test_flow_gaps.py tests/test_options_gaps.py \
  tests/test_entity_gaps.py tests/test_protocol_gaps.py

```

静态证据（本轮实际跑过）：

```bash
grep -c '^- \[ \] \*\*[A-Z]' docs/design.md                 # 118
grep -rniE 'bemfa|paho|小爱|米家|巴法云|zhsh' custom_components/zsh_bridge hacs.json | wc -l
# 0
```

### 3. 本轮新增测试（52 项，tests/）

| 文件 | 项数 | 覆盖 |
|---|---:|---|
| `test_contract_static.py` | 10 | manifest/hacs.json 结构、requirements 精确 pin、无云 MQTT/paho/旧 Web/旧包 import/自定义 CSS、翻译 zh↔en key 对齐与 error key 齐全、README 迁移/回滚/未验证、OPTION_KEYS/DATA_KEYS 最小集、无 Thread 创建、en 翻译运行期加载 |
| `test_flow_gaps.py` | 12 | tuya 关闭 flow 不建 TuyaCoordinator；取消 flow 无残留 entry/session；错误保留输入（suggested_value）；reconfigure 预填与留空保持；reconfigure 错密码不动实体；reconfigure 补 localKey 后出现 Tuya 与 light 实体；auth 失败→reauth→成功 reload 且 options 保留；命令时 auth 失败抛 HomeAssistantError 并起 reauth；密码不进日志；confirm 占位符不泄密；**host 大小写重复缺陷**；导入报错保留粘贴文本 |
| `test_options_gaps.py` | 9 | 新增 KNX 设备（8 映射/实体/模块列表）；KNX 校验（空映射/重复 DP/temp_dp/温区/module 缺失/name 过长/state_dp）；cid 缺失报错与同 cid warning 不阻断且新灯可控制；已有设备无 aid 字段；改 type 换平台并清旧实体；校验保留输入；YAML 预览不落地、abort 不改 options；params 保存后 entity_id 不变；选择器 8 台 + ➕ 新增 |
| `test_entity_gaps.py` | 16 | climate turn_on/off、off→heat 先开后写模式、越界 ServiceValidationError；dinuan 设温/模式；fan 三档 preset 与 turn_off（**fan.turn_on 缺陷**）；light 开关/无 brightness；首次未知→轮转后出状态；attrs 无 raw dps/凭据；DeviceInfo model/sw/名称/unique_id/ hub via_device；改名不改 entity_id；reload 重建 runtime 且实体不变；Tuya 失败只令 Zigbee unavailable 并恢复；仅 KNX 无 TuyaCoordinator；executor 线程与 asyncio.Lock 串行；未知 fan 值→None；删后重建同 aid 的 unique_id 稳定；**cover stop 状态缺陷** |
| `test_protocol_gaps.py` | 5 | 新 gateway `parse_load_modules_data` 防御式变体、tuya `_parse_online_tokens`、`login_checked` 的 auth/connection/bad-json 分类、`query_knx`/`control_knx` 请求形、`_online_bool` 别名 |

桥栈 32 项 + 桥测 52 项 = 84。**桥栈套件质量评估**：真 integration 级断言
（真实 `hass.config_entries.flow` / options flow / entity+device registry / coordinator / hass.states），
只 mock 网关与 Tuya 边界（`Gateway` / `TuyaLocal`）——mock 合理，不绕 HA 内核。
弱点：① `climate set_temperature` 越界用 `pytest.raises(Exception)`，不校验异常类型；
② 关键 20 条宣称「均自动化」不准确：B-09/E-18/H-04 仅静态，F-02 仅轮转未做计时（见 §5）；
③ 缺 fan.turn_on、cover stop 状态、host 大小写、Options 新增 KNX、仅 KNX、reauth 重载、
预览不落地、yaml 粘贴保留等。以上已由 §3 补上（并因此抓到 §4 的 3 个缺陷）。

### 4. 缺陷列表（首轮原样留证；3 条均已被桥栈修复，本轮复验通过）

> 首轮（修复前）84 = 81 passed / 3 failed；桥栈按下述 3 处修复后，本轮复验 84 passed / 0 failed。
> 3 条失败用例保留为回归，现在全部通过。

#### P1 · `fan.turn_on` 服务必然 TypeError（freshair 无法服务开）

- 复现：`/tmp/ha_test_venv/bin/python -m pytest -q tests/test_entity_gaps.py::test_fan_turn_on_service`
- 实际：`TypeError: ZshFanEntity.async_turn_on() takes 1 positional argument but 3 were given`
- 位置：`custom_components/zsh_bridge/fan.py:62 async def async_turn_on(self) -> None`。
  HA 2026.8.3 的 `FanEntity.async_turn_on(self, percentage=None, preset_mode=None, **kwargs)`
  （`fan/__init__.py:async_handle_turn_on_service` 以 `await self.async_turn_on(percentage, preset_mode, **kwargs)` 调用）。
- 影响：只对新风实体存在一条标准服务 `fan.turn_on` 必炸；`fan.turn_off` 因无 extra kwargs 才碰巧通过
  （它的签名也缺 `**kwargs`）。验收 E-11「fan on/off」/ E-21「标准服务可调用」不通过。
- 建议：`async def async_turn_on(self, percentage=None, preset_mode=None, **kwargs)` + `async_turn_off(self, **kwargs)`，
  传了 preset_mode 时同时写风档。
- **复验：已修复，通过。** `fan.py` 现为 `async_turn_on(self, percentage=None, preset_mode=None, **kwargs)`（percentage 忽略）；
  传 `preset_mode` 先 `async_set_preset_mode` 再写 state_dp=true，无效值报 `ServiceValidationError`；`async_turn_off(self, **kwargs)` 已补。
  `test_fan_turn_on_service` 加强为：无参 turn_on、带 preset_mode=turn_on、无效 preset 不发请求 → 全过。

#### P2 · curtain `stop_cover` 后状态变 unknown，而非「保持最近一次状态」

- 复现：`/tmp/ha_test_venv/bin/python -m pytest -q tests/test_entity_gaps.py::test_cover_stop_keeps_last_state`
- 实际：`assert 'unknown' == 'open'`。
- 原因：`TuyaCoordinator.async_execute` 把 stop 的归一值 `"stop"` 写回 state（coordinator.py:320-321），
  `cover.py:40-51 is_closed` 对 `"stop"` 返回 `None` → HA 显示 unknown；设计 §6.3 要求
  「`stop` → 保持最近一次状态（不编造位置）」。
- 影响：窗帘点「停」后 HA 状态从 open/closed 变 unknown（验收 E-14 相关）。建议 stop 不覆盖 state
  （或 cover 记住最近 is_closed）。
- **复验：已修复，通过。** `cover.py` 新增 `_last_is_closed`：`is_closed` 遇 `"stop"` 返回最近一次确定的
  open/closed 判定（从未见过仍 None → unknown）；用例扩为 open→stop 保持 open→close→stop 保持 closed→open → 全过。

#### P2 · 同一 host 大小写不同可重复建 entry（unique_id 未 lower 归一）

- 复现：`/tmp/ha_test_venv/bin/python -m pytest -q tests/test_flow_gaps.py::test_host_uniqueness_is_case_insensitive`
- 实际：`MyHost.local` 建 entry 后，`myhost.local` 仍 `CREATE_ENTRY`（不是 abort `already_configured`）。
- 原因：design §2.1 明确 `async_set_unique_id(host.strip().lower())`；实现
  `config_flow.py:230 await self.async_set_unique_id(host)` 未小写。
- 影响：同一网关可建两个 entry → 双 coordinator / 6668 双连（设计 §10 明确要避免），边界输入。
  建议 `host.lower()`。
- **复验：已修复，通过。** gateway 在 `check_host` 后 `host = host.lower()`，unique_id / login / data 都用小写；
  reconfigure 的 host 也 `strip().lower()`（placeholder、login、写回 data）。修了 `_add` helper 的时序：
  gateway 提交返回 `ABORT already_configured` 即直接返回。断言第一次 `unique_id == host == "myhost.local"`、
  第二/第三个大小写变体（`myhost.local` / `MYHOST.LOCAL`）均在 gateway 步 abort、reconfigure 后 data.host 为小写 → 全过。

**未计为缺陷的观察**：`climate.set_temperature` 越界走 HA service schema 的
`ServiceValidationError`（`Provided temperature 99.0 is not valid…`），并非设计 §6.3 的
`目标温度需在 16–32°C 之间。` 文案；类型满足「ServiceValidationError 且不发请求」。仅记作观察，不阻断。

### 5. 118 条验收覆盖统计

分类口径：**自动化**=有测试断言；**静态/代码审**=静态测试或代码/文档审读确认，无运行时断言；
**未验证**=本轮环境无法验证。逐条全部归类，无遗漏（118/118）。

| 组 | 总数 | 自动化 | 静态/代码审 | 未验证 |
|---|---:|---:|---:|---:|
| A 安装与入口 | 10 | 6 | 2 | 2 |
| B Config Flow | 20 | 17 | 3 | 0 |
| C Reconfigure/Reauth | 8 | 8 | 0 | 0 |
| D Options | 22 | 19 | 3 | 0 |
| E 实体映射 | 22 | 21 | 1 | 0 |
| F 轮询/错误/并发 | 14 | 10 | 3 | 1 |
| H 迁移/回滚 | 14 | 2 | 12 | 0 |
| R 通用约束 | 8 | 2 | 6 | 0 |
| **合计** | **118** | **85** | **30** | **3** |

**逐组归类**

- **A** 自动化：A-01、A-03、A-04、A-06、A-07、A-09；静态：A-05、A-10；未验证：A-02、A-08。
- **B** 自动化：B-01–B-08、B-12–B-20；静态：B-09、B-10、B-11。
- **C** 自动化：C-01–C-08 全部。
- **D** 自动化：D-01–D-14、D-17–D-20、D-22；静态：D-15、D-16、D-21。
- **E** 自动化：E-01–E-17、E-19–E-22；静态：E-18。
  （E-11 / E-21 曾暴露 P1 fan.turn_on、E-14 曾暴露 P2 stop 状态，均已修复，用例已转绿）
- **F** 自动化：F-01、F-04–F-07、F-09–F-11、F-13、F-14；静态：F-03、F-08、F-12；未验证：F-02。
- **H** 自动化：H-02、H-03；静态：H-01、H-04–H-14。
- **R** 自动化：R-01、R-04；静态：R-02、R-03、R-05–R-08。

**关键 20 条实际覆盖**：自动化 16 条（A-06、B-04、B-12、B-17、B-18、C-06、D-04、D-08、D-13、
D-17、E-01、E-06、E-11、E-13、F-05、F-11）；静态 3 条（B-09、E-18、H-04）；未验证 1 条（F-02）。
其中 E-11 的 fan.turn_on 断言曾在首轮失败（P1），桥栈修复后已通过。

**未验证项（3 条 + 环境级）**：
- A-02 HACS 真实端到端安装 / 列表搜索（无真实 HACS 实例）；
- A-08 manifest 依赖安装失败的真实 HA 行为；
- F-02 真实 60 秒计时轮询（只自动化验证「每次 refresh 只查一个 module + 轮转顺序」，
  以及 `update_interval` 设了 11/25 秒；时间旅行 helper 下调度与真实 loop 不一致，未当通过证据）；
- 另：真实网关 loadModules/queryKnx/subdev_query 返回形状与耗时、真实 6668 并发、
  Docker HA 网络到 80/6668、hassfest/HACS action、真实 HA UI 渲染与浏览器翻译显示、
  exact entity_id 中文 slug、旧 retained MQTT 清理实况 —— 均**未验证**（详见 `docs/design.md §13`）。
- 自动化用例只覆盖上述功能行为，不代表「真实 HA 2026.8.3 + 真实设备」已端到端验证。

### 6. 改动文件

- 新增 `tests/test_contract_static.py`（10）
- 新增 `tests/test_flow_gaps.py`（12）
- 新增 `tests/test_options_gaps.py`（9）
- 新增 `tests/test_entity_gaps.py`（16）
- 新增 `tests/test_protocol_gaps.py`（5）
- 修改 `tests/README.md`（补测说明）
- 新增 `docs/test-report.md`（本文件）

复验轮（桥测侧）：修改 `tests/test_flow_gaps.py` 的 `_add` helper（允许 gateway 步 ABORT
already_configured）并加强 host 回归；加强 `tests/test_entity_gaps.py` 的 fan.turn_on
（preset_mode / 无效 preset）与 cover stop 序列断言。**未新增/删减用例数，仍 84 项**。
桥栈原 32 项用例未改；3 个产品文件由桥栈修：`fan.py`、`cover.py`、`config_flow.py`。

---

## 二、扫描网关 Zigbee 设备 + 批量添加灯（59 条验收）

> 2026-12-22 · 桥测（测试）· 契约 `docs/design-discovery.md`（598 行 / 59 条 S-01…S-59）
> 环境：`/tmp/ha_test_venv`（Python 3.14.2 · homeassistant 2026.8.3 ·
> pytest-homeassistant-custom-component 0.13.357 · pytest 9.0.3）。

### 1. 结论

- 桥栈基线（原 99 项）：**99 passed in 3.37s**。
- 桥测独立补测：新增 **`tests/test_discovery_gaps.py` 18 项** → **117 passed in 9.63s**（0 failed）。
- 59 条验收全部归类：**自动化 57 · 静态/代码审 2（S-37、S-59）· 未验证 0**。
- **未发现新缺陷**（P0 0 / P1 0 / P2 0）；2 条观察见 §5，不阻断。
- 只新增 `tests/test_discovery_gaps.py`、更新 `tests/README.md` 与本文档；
  **未改产品代码**，未 commit / push。

### 2. 复现命令与实测输出

```bash
cd /Users/liaobuqi/project/zsh_bridge

# 全量 tests（桥栈 99 + 桥测新增 18 = 117 项）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 117 passed in 9.63s

# 只跑桥测新增文件
/tmp/ha_test_venv/bin/python -m pytest -q tests/test_discovery_gaps.py
# 18 passed in 6.73s

```

静态核对：`grep -c '^- \[ \] \*\*S-' docs/design-discovery.md` → `59`；
`discovery.py` 无 `query_knx / control_knx / load_modules / set_dp / paho / bemfa`；
`manifest.requirements == ["tinytuya==1.22.0"]`。

### 3. 桥栈 15 项扫描测试的质量评估

- **扎实的部分**：用真实 HA 2026.8.3 `hass` fixture + OptionsFlow（`async_show_progress` →
  `scan_result` → `scan_select` → `CREATE_ENTRY` → reload），不是只测纯函数；
  Tuya 边界 fake 只替换 `online_nodes_detailed / scan_status`，不改 HA 内核；
  真机数据 15/16/26/25/1 全量流程、重试 sleep 断言、3 次失败 partial/error、
  已添加 state_dp 之外的大多数流程、stale/invalid/no_selection、取消 flag 复位都有真断言。
- **缺口**（已由 §4 的新增 18 项补上）：
  - 未断言菜单/进度/状态 title、description 文案与 zh/en/strings 三处翻译占位符一致；
  - 未测 scan_result → init / 重新扫描、scan_empty → init / scan 等导航；
  - 未断言 25 个 channels options 的完整排序与 `select_all` 默认 False；
  - 未直接断言 ignored/failed 列表、7 面板逐条通道、deadline == start+60 与预算不足不补读；
  - 未测值 None/0/字符串的通道识别、is_added 的 state_dp 命中 / 任意 type；
  - 未测 partial 后真正「勾选补查候选 → 保存 → 新 light 可控」；
  - 未测新 light 首屏 unknown → 下一次 Tuya poll 出状态；
  - 未测同一 entry 两个真实 Options flow 的 stale、重复提交、aid 与已有大小写冲突、
    同 cid 多 aid warning、扫描前后 coordinator state 深比较；
  - `test_aid_name_generation_conflicts_and_fallbacks` 有一句 `... or True` 是恒真断言
    （第 512 行），对大小写冲突没有真正断言（桥测在新增用例中已真断言）。
- 这些是**测试缺陷**而不是产品缺陷；新增 18 项均通过，未发现产品侧新问题。

### 4. 新增 18 项（`tests/test_discovery_gaps.py`）

| 用例 | 对应验收 / 缺口 |
|---|---|
| `test_discovery_contract_static` | S-31/S-58：discovery.py 无 KNX 调用/set_dp/paho/bemfa，manifest 依赖、59 条计数、无 CSS/令牌 |
| `test_scan_translation_contract` | S-01/S-02/S-07/S-08–S-11/S-57：zh↔en↔strings key/占位符一致、title/description/data/error 文案 |
| `test_scan_translations_load_runtime` | S-57：HA 运行期加载 zh-Hans options 含扫描文案 |
| `test_scan_menu_navigation_rescan_and_init` | S-13：scan_result→init / init→scan / scan_result→scan 重新扫描；scan_empty→init/scan |
| `test_scan_select_options_sorted_and_select_all_default` | S-04/S-05：25 选项全排序、value/label 格式、select_all 默认 False |
| `test_real_data_scan_outcome_details` | S-16/S-17/S-25/S-26/S-27/S-29：真机 15/16/26/25/1、failed 4 个 cid、ignored 4 ac、7 面板 d7b 24/25/26、deadline=start+60、补读 4 个 cid |
| `test_channel_detection_by_keys_only_and_sorted` | S-24：None/0/"false" 的 dp 键仍算；非继电器、排序 (cid,int(dp)) |
| `test_is_added_uses_dp_or_state_dp_any_type` | S-28：state_dp 命中、任意 type、int dp、split_channels 的 added 字段 |
| `test_deadline_budget_blocks_missing_cid_retry` | S-21/S-22/S-23：剩余预算 2s < 4s 不补读；扫描超时保留；timed_out |
| `test_aid_sha1_long_cid_exact_and_long_name` | S-34/S-35：sha1 长 cid 精确兜底、冲突 `_2`、≤64 名、长 cid 缩 8 位 |
| `test_partial_scan_adds_configured_candidate_controls_light` | S-20/S-40/S-41/S-42/S-46：subdev 全失败用补查候选保存；旧 8 unique_id 不变；DeviceInfo/via_device；light turn_on/off 写 dp24；同 cid warning |
| `test_new_light_unknown_then_poll_populates` | S-45：新 light 首屏 unknown → 下一轮 Tuya refresh 出状态 |
| `test_scan_flag_per_entry_and_reset_after_error` | S-47/S-12：不同 entry flag 独立；busy 不再开扫描；error 后复位 |
| `test_select_all_stale_refresh_and_reconfirm` | S-49/S-52：select_all 后发生 stale → 24 选项刷新、再选可保存 |
| `test_duplicate_submit_rejected_and_no_second_write` | S-53：同 flow 再提交被拒（UnknownFlow）、options 不多写 |
| `test_aid_conflict_with_existing_uppercase_aid_in_flow` | S-32/S-33：已有 aid 大小写冲突 → `light_…_24_2`、aid 全局唯一 |
| `test_scan_read_only_coordinator_state_unchanged` | S-30/S-44：扫描前后 coordinator `_state`/`_poll_index`/last_update_success/options/data 深比较不变 |
| `test_two_real_options_flows_second_gets_stale` | S-54/S-55：真的开两个 Options flow 各扫一次，A 先提交，B 拿 stale_selection 不写；aid/(cid,dp) 无重复 |

### 5. 59 条验收覆盖统计

| 组 | 总数 | 自动化 | 静态/代码审 | 未验证 |
|---|---:|---:|---:|---:|
| A 入口、流程与文案（S-01–S-15） | 15 | 15 | 0 | 0 |
| B 扫描数据规则（S-16–S-31） | 16 | 16 | 0 | 0 |
| C 添加 / aid / name / 持久化（S-32–S-46） | 15 | 14 | 1 | 0 |
| D 重复 / 并发 / 错误（S-47–S-59） | 13 | 12 | 1 | 0 |
| **合计** | **59** | **57** | **2** | **0** |

- **静态/代码审 2**：S-37（经 `validators.normalize_device` 校验的调用链是代码审，无「校验失败
  → invalid_selection」的专门用例）、S-59（文档口径更新，静态）。
- **自动化 57**：包含原有 15 项 + 新增 18 项 + 以前 84 项中仍有效的断言。工具同步：
  `test_options_flow.py` 的 init 菜单断言已包含 `scan`（桥栈改 1 行）。
- **关键 12 条**：S-01、S-02、S-18、S-19、S-21、S-25、S-28、S-32、S-38、S-39、S-49、S-52
  —— 全部自动化覆盖（S-39 另含代码审：不自己调 async_reload、不挂 update listener）。
- 逐条映射补充：
  - S-16/S-17/S-19/S-20/S-25/S-26/S-27/S-29 → `test_real_data_scan_outcome_details` + 原
    discovery 流程测试 + 新增 partial add；
  - S-18 → 原 `test_scan_retries_subdev_three_times_with_sleep`（attempts=3、sleeps [1.5,1.5]）；
  - S-21/S-22/S-23 → 原 `test_scan_missing_dps_retried_once`、`test_scan_dps_read_failure_and_timeout_issues`
    与新增 `test_deadline_budget_blocks_missing_cid_retry`；
  - S-30/S-44 → 原 `test_scan_is_read_only_no_knx_no_set_dp` 与新增状态深比较验证；
  - S-56 → 原主流程 rescan 26/26 `scan_all_added`；
  - S-57 → 新增翻译三文件一致 + 运行期加载；
  - S-58 → 新增静态 + 旧 `test_contract_static.py`；
  - S-59 → 静态审（`docs/design-discovery.md` 59 条计数通过；design.md 当时未改）。

**未验证环境级项（不属 59 条缺口，继承设计 §8）**
- 真实 HA 前端的 progress 对话框观感 / 60 秒计时刷新 / 25 个 LIST 选项滚动体验；
- 真实网关 subdev_query / status 的返回形状与耗时、真实 6668 并发（扫描持 `_io_lock` 时
  20s 轮询推迟最多约 60s 的真实表现）；
- Docker HA 到网关 80/6668 网络、HACS 安装、hassfest/HACS action；
- 真实多窗口竞态（本报告用两个真实 Options flow 在 HA 内核测试里覆盖了 stale 逻辑；
  浏览器真实并发仍属环境级未验证）。

### 6. 观察（非缺陷，不阻断）

1. `channels` 的 `SelectSelector` 设了 `custom_value=True`（桥栈已披露）——为了能让非法值
   进入 handler 触发 `errors.invalid_selection`（HA SelectSelector 没有 per-option disabled）。
   后果是 UI 多一个可输入自定义值的入口；options 仍只列 25 个 addable。
2. stale_selection 刷新后若**再次勾「全选」**，`chosen` 仍取扫描快照 `outcome.addable`（含已
   被别的窗口添加的通道）→ 再次 `stale_selection`；从刷新后的 channels 里重选可以成功保存
   （已由 `test_select_all_stale_refresh_and_reconfirm` 验证）。符合 §4.6「select_all → chosen
   = outcome.addable 的全部」的字面；提示可从「重新扫描」或手选继续。
3. `test_aid_name_generation_conflicts_and_fallbacks` 的原 `or True` 恒真断言已由新增
   `test_aid_sha1_long_cid_exact_and_long_name` 的严格断言补上（非产品缺陷）。

### 7. 改动文件

- 新增 `tests/test_discovery_gaps.py`（18 项）
- 修改 `tests/README.md`（补测段）
- 新增 `docs/test-report.md`（本文件）

未修改 `custom_components/`（产品代码）与 `docs/design-discovery.md`；未 commit / push。
