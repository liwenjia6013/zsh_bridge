# HA 2026.8.3 集成自测（桥栈）

**环境**：`/tmp/ha_test_venv`
（Python 3.14.11（临时环境重建后）· homeassistant 2026.8.3 · pytest-homeassistant-custom-component 0.13.357 ·
pytest 9.0.3 · habluetooth 6.26.5；`tinytuya==1.22.0`）

**运行**（在仓库根）：

```bash
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 阶段 3 桥测补测 + U-27 修复后：308 passed（292 + tests/test_homekit_sync_gaps.py 16）
# HomeKit 同步后：292 passed（275 + tests/test_homekit_sync.py 17）
# device_edit schema 可序列化修复后：275 passed（261 + tests/test_device_schema_serialize.py 14）
# 阶段 3 桥测补测后：261 passed（252 + 桥测 curtain invert gaps 9）
# 窗帘 invert 后：252 passed（237 + tests/test_curtain_invert.py 15）
# 阶段 3 桥测补测后：237 passed（230 + 桥测 device grouping gaps 7）
# 设备合并后：230 passed（217 + tests/test_device_grouping.py 13）
# 阶段 3 桥测补测后：217 passed（202 + 桥测 fast gaps 15）
# 桥栈阶段 2 自测时：202 passed（187 + 实时监测 fast 15）
# 上一轮末：185 passed（U-46 缺陷已修）
# 阶段 3 桥测补测时：1 failed, 184 passed（U-46 留证）
# 桥栈阶段 2 自测时：167 passed（149 + 实时监测 18）
# 上一轮末：149 passed（T-19 缺陷已修）
```

`tests/pytest.ini` 设 `asyncio_mode = auto`；`conftest.py` 把仓库根加入 `sys.path`、
启用 `enable_custom_integrations`。全部网络用 fake（`fakes.py`）——不连真网关。

## 覆盖

| 文件 | 内容 |
|---|---|
| `test_smoke.py` | manifest/version/requirements；HA 加载集成；空设备 entry 可 setup/unload；中文 `config` / `options` 翻译运行期可加载 |
| `test_validators.py` | config.example 8 台设备规范化；`parse_import_yaml`（正常 / invalid_yaml / invalid_import / invalid_devices / 忽略 mqtt+web）；导出→导入往返；KNX YAML 往返 + 非法 addr/type/DP/重复 DP；轮询边界 2–3600；host 校验；state_dp/temp 校验；同 cid warning 不阻断 |
| `test_config_flow.py` | user 菜单；手动 flow 全程（invalid_host 不发请求 / cannot_connect / invalid_auth / tuya 缺字段 / confirm / create_entry）；同 host abort already_configured；粘贴导入（摘要、host 预填、8 devices/8/20、无 bemfa 字段）；三类导入错误保输入；读 `/config/zsh_bridge_import.yaml`；reconfigure（host 只读占位、错误不写入、成功更新 data 保留 options）；reauth 只问密码；所有用到的 error key 在 zh/en 翻译中存在 |
| `test_setup_entities.py` | 8 台设备 setup：6 climate / 1 fan / 1 light；device registry 9 条（8 + hub）via_device；unique_id；首次刷新只查 module 255；ac1 状态来自 dp；`climate.set_temperature` → `controlKnx(12/4/0,2,27)`；set_hvac_mode / set_fan_mode / 越界温度不请求；6 次 refresh 轮完 7 个 module 再回 255；fan preset → dp102；dinuan；light → set_dp `25`；unload 关 session；UpdateFailed → unavailable → 恢复；首次刷新失败 → SETUP_RETRY（ConfigEntryNotReady）；只有 Tuya 设备时无 KNX coordinator；cover open/close/stop + device_class；auth 失败触发 reauth flow；写命令失败抛 HomeAssistantError 不改状态 |
| `test_options_flow.py` | init 菜单 7 项（6 工作项 + close，含 scan / monitor / homekit_sync）；params 校验 + 保存后 reload 生效（间隔 11/25）；设备表选择器 + 新增 Tuya 设备（重复 aid / 坏 dp 报错 → 成功 → reload → 新实体）；编辑 ac1（坏 addr / state_dp 不在映射报错 → 改名成功）；删除设备确认 → 实体从注册表消失；YAML 导出（无凭据、字段只 devices+2 参数）→ 改轮询导入 → 摘要 → 确认；非法 YAML 留表单；切换传输确认（取消 / 确认后清空旧侧字段再填 KNX）；close 不改 options |

## 未覆盖（如实）

- 真实 HACS 安装、真实 HA UI 的前端渲染/DOM、真实翻译在浏览器的显示（仅验证后端翻译加载）。
- 真实网关的 `loadModules` / `queryKnx` / `subdev_query` 形状、真实 6668、真实并发 / reload 时序。
- Docker HA 网络到网关 80 / 6668；Docker daemon 本机未运行。
- HA 内置 hassfest/HACS 校验动作；只有 manifest/translations JSON 的本地断言。
- 真实 60 秒计时轮询（只验证了每 refresh 只查一个 module 且按 module 轮转）。

## 桥测独立补测（阶段 3，52 项）

桥栈原 32 项之外，桥测新增 5 个文件（共 52 项）：
`test_contract_static.py`、`test_flow_gaps.py`、`test_options_gaps.py`、
`test_entity_gaps.py`、`test_protocol_gaps.py`。

```bash
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 84 passed（桥栈修复 3 缺陷后复验）
```

首轮实测发现的 3 个缺陷（曾作为失败用例留证，桥栈修复后已全部转绿；未改产品代码）：
`test_fan_turn_on_service`（P1 · ZshFanEntity.async_turn_on 签名与 HA 2026.8.3 不兼容）、
`test_cover_stop_keeps_last_state`（P2 · stop 后状态 unknown）、
`test_host_uniqueness_is_case_insensitive`（P2 · host unique_id 未 lower）。
完整证据与 118 条覆盖归类：`docs/test-report.md`。

## 扫描网关设备补充测试（docs/design-discovery.md）

桥栈自测 `test_discovery_flow.py` 15 项 + 桥测补测 `test_discovery_gaps.py` 18 项：

```bash
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 132 passed in ~10s（84 + 15 + 18）
```

覆盖：init 菜单含 scan；scan → SHOW_PROGRESS → scan_result → scan_select → select_all → create_entry；
真机数据 15 online / 16 cid / 26 通道 / addable 25 / added 1 → 8→33 设备（reload 后 33 实体）；
scan_config 空 / 全部已添加 / scan_error / scan_no_tuya / scan_busy；subdev 3 次重试（1.5s×2）；
3 次失败但已配置 cid 有候选 → partial scan_result；无候选 → scan_error；缺失 dps 补读一次；
dps 读取失败 / 扫描超时 issues；no_selection / invalid_selection / stale_selection；
aid 冲突 `_2` / 非法字符 / 长 cid sha1 兜底；name 重名 ` (2)`；扫描只读（不调 KNX / set_dp / 不改 options）。

夹具：`fakes.FakeTuya` 新增 `online_nodes_detailed()` / `scan_status(cids, deadline=None)` 与
`online_failures` / `online_always_fail` / `scan_status_queue` / `scan_missing` 等可控字段；
`FakeTuya.default_dps_by_cid` 可设置 setup 时的 dps。
旧的 `test_options_flow.py` 只同步了 1 行 init 菜单断言（加 `"scan"`）。

未覆盖（新增）：真机 60s 预算计时、真机前端 progress 观感、真机并发双窗口、
扫描期间 Tuya 轮询被 `_io_lock` 推迟的实际表现、真实 `subdev_query` 形状（仍由设计 §8 标注）。

## 桥测独立补测·扫描（阶段 3，18 项）

`tests/test_discovery_gaps.py` 补扫描的 59 条验收缺口（翻译/占位符、导航重扫、
25 选项排序、真机 outcome 细节、deadline/预算、state_dp 判定、partial 后勾选保存与
light 控制、unknown→poll、per-entry flag、select_all stale、重复提交、大写 aid 冲突、
只读状态深比较、真实双 Options flow stale）。

```bash
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 117 passed（桥栈 99 + 桥测 18）
```

报告：`docs/test-report.md`。桥测侧只改 `tests/` 与本报告。


## loadModules 补全扫描（docs/design-scan2.md）

新增 `tests/test_discovery2_flow.py`（15 项）：
- 真机 33 台基线 + 21 条 loadModules（7 KNX + 14 Zigbee）→ `load_zigbee=14 / online=15 / cids=18 /
  light_total=34 / light_addable=8 / light_added=26 / curtain_total=4 / curtain_addable=4` →
  `scan_select` 12 个候选（8 light 前、4 curtain 后）→ 全选 → 45 台设备 / 45 实体 =
  6 climate + 1 fan + 34 light + 4 cover → 重扫 `scan_all_added`
- loadModules 3 次重试（1.5s×2）、3 次全失败仍 partial `scan_result`、subdev 失败 + loadModules 成功仍 12 候选、
  双源失败 `scan_error` 的 `{error}` 同时含两个源；loadModules 失败 + 全已添加 → `scan_all_added`
- curtain dps 缺 dp1 → issue 不出候选；未知 type → 旧 dp24–27 light 兜底（type_label=None）；
  curtain 的 `is_added`（cid+type）与 aid `curtain_{cid}` 冲突 / 长 cid sha1 兜底 / 名字 ` (2)`

桥栈阶段 2 自测时全量：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **132 passed**（阶段 3 补测后见下）。


## 桥测独立补测·loadModules 扫描（阶段 3，17 项）

新增 `tests/test_discovery2_gaps.py`（17 项），补 `docs/design-scan2.md` 54 条缺口：
Zigbee 过滤/cid 正则边界、14 条类型分布（6 四路/2 三路/2 二路/4 开合帘）、真机 18 cid 并集与
34 light + 4 curtain / addable 12 / added 26、只用 `load_modules_detailed()`、解析失败重试、
0 Zigbee 算成功、type 分类互斥、curtain 缺 dps、curtain aid `_2`/`_3` 与 12 个 name 唯一、
normalize 失败不写、同 cid warning、added_list 26 行、4 个 cover 的 DeviceInfo/features/控制、
全加后重扫 scan_all_added 与无重复、loadModules 全失败 + 33 台不出 curtain、scan2 三文件占位符/文案、
T 文档计数静态断言。

**结果**：新增 17 项 → 16 passed / **1 failed**（`test_deadline_exhausted_stops_new_source_attempts`，
T-19 缺陷留证：60 秒预算到点后仍调 `scan_status`）。全量 `1 failed, 148 passed in 10.38s`；**T-19 修后复验 149 passed**。
报告：`docs/test-report-scan2.md`。桥测只改 `tests/` 与报告；未改产品代码、未 commit/push。


## Options「实时监测」按开关找通道（docs/design-monitor.md）

新增 `tests/test_monitor_flow.py`（18 项）：
- 38 通道 = 34 light dp24–27 + 4 curtain dp1（14 cid）；排除 KNX / 其它 dp / curtain dp2–3；`(kind,cid,dp)` 去重；
  light truthy → 开/关、curtain 小写；
- 假时钟 60 秒窗口：60 轮、每轮 1 次 `scan_status(14 cid, deadline)`、基线不算变化、开→关→开 2 条事件、
  t_s 正确、`rounds_ok{partial,failed,total}`、缺失 key 不当作「关」、部分轮询失败 issue；
- 全失败 → `基线读取失败`、只有基线 → `只拿到基线`；loadModules 失败不阻断且只调 1 次（回退设备名 + issue）；
  慢轮询仍停在 deadline；结果按 cid 最早变化排序；25 通道 → 20 上限、8 事件 → 6 上限；
- OptionsFlow：init 菜单（monitor 在 scan 之后）→ monitor 说明（38/34/4）→ `monitor_start` SHOW_PROGRESS
  `monitoring` → `monitor_result` → `monitor_again` / `init`；`monitor_busy` / `monitor_no_tuya` /
  `monitor_no_channels` / `monitor_error`；只读 deep-equal；tuya/knx lock 透传；cancel 复位 flag 并释放锁；
- 三份翻译同 key/占位符，progress/menus/说明/结果文案。

**结果**：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **167 passed in 11.52s**。


## 桥测独立补测·实时监测（阶段 3，18 项）

新增 `tests/test_monitor_gaps.py`（18 项），补 `docs/design-monitor.md` 64 条 U 缺口：
state_dp 优先/去重/45→38 唯一 key；帘 dp1 `open→close→stop` 事件与组标题（`开合帘电机 cid · curtain`）、
其它 dps / AC cid 忽略；None 跳过不当关、True 与 1 不算变化；late baseline 与 unread_channels issue；
组序并列按 cid、组内 dp 数值升序、行字段；慢轮 2.5s → 18 轮 / sleep=1.0 不补打；scan_status 抛异常记 failed；
2 轮有效 + 58 轮全失败（**U-46 缺陷**）；深只读（options/data/实体+设备注册表/states/coordinator data/poll_index）；
整窗 tuya_coord._io_lock 阻塞 waiter、实体不 unavailable、结束后轮询恢复；knx_lock 包 loadModules + executor 线程；
其它 flow 的 scan_busy/monitor_busy 与同 flow 同 task；no_tuya/no_channels 不 loadModules/scan；
flow 只有基线 → monitor_error；改名后设备名+aid；静态（无 HTTP/WS/CSS、manifest、64/59/54 计数、未验证）。

**结果**：新增 18 项 → 17 passed / **1 failed**（`test_monitor_partial_failed_rounds_after_valid_must_issue`，
U-46 缺陷留证）。全量 `1 failed, 184 passed in 12.56s`；**U-46 修后复验 185 passed**。报告：`docs/test-report-monitor.md`。
桥测只改 `tests/` 与报告；未改产品代码、未 commit/push。


## 实时监测 更快看到结果：时长可选 + 3 秒早停（docs/design-monitor-fast.md）

新增 `tests/test_monitor_fast.py`（15 项）+ 旧 monitor 测试按新口径更新：
- 常量 `MONITOR_WINDOW_OPTIONS=(10,20,30,60)` / 默认 20 / `QUIET=3`；monitor 说明菜单 `monitor_duration`+`init`；
  `monitor_duration` 表单 `duration` dropdown 4 选项、默认 "20"、`custom_value` 让非法值到 handler →
  `errors.duration="invalid_duration"`（不起 task）；四种时长都走到 progress 且 `window_s` 一致；
  `monitor_again` 回时长表单并回填上次；新 flow 默认回 20；duration 不写 options。
- 60 秒窗口 T+10 首变 → T+13 早停（13 轮、`stop_reason="changed"`、`duration_s 13.0`、头部精确匹配）；
  滚动重置（T+10、T+12 → T+15）；quiet 跨 deadline → `duration`（10 秒窗口 T+9 变 → 到 10 结束）；
  10 秒窗口 T+3 变 → T+6 早停；默认 20 无变化 → 20 轮 / `duration` / 头部 `实际 20.0 秒 · 到时结束`；
  None / True-vs-1 不武装 quiet；`fatal_error` / unread issue / 页脚改为「本次监测内」；
  早停流程 finally 释放 flag/lock、options deep-equal。
- 旧 `test_monitor_flow.py` / `test_monitor_gaps.py` 的 60 秒断言与 flow 路径已按 `design-monitor-fast.md` §1.4 更新。

**结果**：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **202 passed in 13.98s**。


## 桥测独立补测·实时监测 fast（阶段 3，15 项）

新增 `tests/test_monitor_fast_gaps.py`（15 项），补 `docs/design-monitor-fast.md` U-65…U-120 缺口：
selector `custom_value` + 6 个非法 duration 值（不建 task/不改状态）→ 合法 30；提交时重判 busy/no_tuya/no_channels；
持续变化（10s 每轮翻）不早停跑满 10 轮；quiet==deadline 边界（T+17→duration 20 轮 / T+16→changed 19 轮）；
20s 窗 T+10 变→13 轮；同轮 2 通道变化只设一次 quiet（T+5→T+8）；慢轮 t_s clamp window（10 不是 13）；
loadModules 2s 也占窗口（8 轮）；早停后 monitor_again 改 10s 无变化不残留旧 events；
3 秒静默 sleep 中 cancel 释放锁/flag；早停后 coordinator 轮询恢复；error→again 回填 30；
非法后保留上次 good；三份翻译/window_s 占位/20s 无 60 秒文案；静态 manifest/无 HTTP/CSS、64/56/59/54 计数。

**结果**：15 passed；全量 `217 passed in 16.71s`（0 failed；本轮未发现缺陷 P0/P1/P2=0）。
报告：`docs/test-report-monitor-fast.md`。桥测只改 `tests/` 与报告；未改产品代码、未 commit/push。


## 设备与网关一致：按物理模块合并（docs/design-device-grouping.md）

新增 `tests/test_device_grouping.py`（13 项）：
- 全新安装直接 21 设备（5 空调 + 1 地暖 + 1 新风 + 10 复合开关 + 4 curtain）、无 hub、所有 via=None、
  group identifier `entry::switch::<cid>`、按通道数命名（6 四路 / 2 三路 / 2 二路）、34 light 都挂在 10 group 上、
  默认 light 显示名 `<复合开关名> dpNN`、registry.name 仍是 None、setup 不调 loadModules；
- 以 46 状态旧 registry 为种子（34 旧 light 设备 + hub + 7 KNX + 4 curtain，via 指向 hub）setup 后 → 21：
  旧 light device id 与 hub 消失；7 KNX / 4 curtain device id/identifiers/name/area/model 不变；45 实体集合、
  unique_id、entity_id（含用户拼音改的 entity_id）、用户实体名保留；sfdd_deng 与 light_..._24 同属
  `二路复合开关 a4c1389f8a38d578`；12 与 13 新增边界：disabled/hidden 一并迁、断点态（旧 light 又出现）重试补齐、
  legacy 无实体孤儿删除但共享 identifier / foreign 设备保留；
- 幂等 reload：device id 集合与 entity↔device 映射不变，不再有迁移 INFO；连续两次 reload 稳定；
- area / name_by_user / labels：多数 area + WARNING、name_by_user 唯一才继承/冲突不猜；group 已有 area 不覆盖；
- 无 cid light 保留 standalone 设备；单通道 cid 仍建 `复合开关 <cid>` group；
- 迁移失败（inner 抛错）→ `LOGGER.exception("设备合并迁移失败…")` 但 setup 成功、实体不丢、下一次 reload 补齐并回到 21；
- options / entry.data deep-equal；monitor.channels_from_devices 仍 38=34 light+4 curtain；manifest 仍只 tinytuya。

旧测试按新结构同步：`test_setup_entities`（9→8 设备、无 hub/via）、`test_entity_gaps`（light device 名/model/friendly_name）、
`test_discovery2_gaps`（curtain via=None、无 gateway device）、`test_discovery_gaps`（新加 light → 二路复合开关 group）。
另：`test_monitor_fast_gaps` 3 处 flow 收尾补 `async_block_till_done` + 结果读取，`scan_in_progress is True` /
`not task.done()` 的瞬时断言改为不依赖时序（重建 3.14.11 venv 后假时钟任务有时立即完成）；cancel 用例改为阻塞 scan
后再 cancel。未见产品行为变化。

**结果**：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **230 passed in ~19s**。


## 桥测独立补测·设备按物理模块合并（阶段 3，7 项）

新增 `tests/test_device_grouping_gaps.py`（7 项），补 `docs/design-device-grouping.md` 50 条 U 缺口：
area 2:2 并列取最小 dp（两种方向）/ 无 area 不设 / WARNING 带 cid；group 已有 name_by_user 不覆盖、
labels 并集、之后改 area/name/labels reload 不覆盖；light entity 的 name/area/labels/icon/aliases 原样（仅 device_id 变）、
KNX 与 curtain area/labels/identifier 不变、迁移后 45 states 存在、改名 friendly_name 保持；
`async_remove_device` 调用瞬间该 device 无任何 entity（含 disabled/hidden）、via 清理先于 hub 删除；
迁移**中途** remove 抛错 → setup 仍 LOADED、实体/身份不丢、旧设备残留、下次 reload 续到 21；
21 状态再直接 `_sync_device_groups` → states / coordinator data / `_poll_index` / options / device ids 全不变；
静态：entity.py 无 via_device/gateway_hub_identifier、HUB_MODEL 不再创建、50/56/64/59/54 文档计数、manifest。

**结果**：7 passed；全量 `237 passed in 18.83s`（0 failed；本轮未发现缺陷 P0/P1/P2=0）。
已知背景 flake（非本轮引入）：`test_new_four_way_same_cid_warning_is_logged` teardown Lingering timer，本轮未复现。
报告：`docs/test-report-device-grouping.md`。桥测只改 `tests/` 与报告；未改产品代码、未 commit/push。


## 窗帘「开合反向」per-device invert（docs/design-curtain-invert.md）

新增 `tests/test_curtain_invert.py`（15 项）：
- `normalize_device`：Zigbee / KNX curtain 的 `invert: True` 保留；False / 缺省 / 非 bool 不写 key；ac / thermostat /
  freshair / light（含 KNX）即使 raw 带 invert 也丢弃；curtain→其它自动清；`validate_devices` 同口径；
- YAML：`export_options_yaml` 含 `invert: true` → `parse_import_yaml` → `options_from_import` roundtrip 保留；
  旧 YAML（无 invert）roundtrip 后 devices 完全一致（不多 `invert: false`）；非 curtain 的 invert true 被静默丢弃；
- Options 表单：仅 curtain 的 `device_edit` 有 `invert`（BooleanSelector，放 `delete_device` 前，默认 bool(dev.get("invert"))）；
  ac/thermostat/freshair/light 无该字段；勾选保存→`invert: True`，取消→key 消失；实体 entity_id/unique_id/device_id 不变；
  curtain→light 同次提交丢弃 invert、light→curtain 同次默认关（保存后再编辑才出现 checkbox）；校验错误重显时
  `suggested_value` 保留勾选；新建设备按 draft type 判（默认 light → 不显示）；
- cover：invert true `open_cover` 发 close（显示开）、`close_cover` 发 open（显示关）、`stop` 发 stop 且保持；
  invert false 行为不变；`is_closed` 对 bool/open/close/stop/None/unknown 的全映射（先翻转再写 `_last_is_closed`，
  stop 不二次翻）；无 position / features / device_class 不变；其它 curtain 不受影响；
- 三份翻译 `device_edit.data.invert` / `data_description.invert` 同 key 同值且无 placeholder。

**结果**：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **252 passed**（237 + 15）。


## 桥测独立补测·窗帘 invert（阶段 3，9 项）

新增 `tests/test_curtain_invert_gaps.py`（9 项），补 `docs/design-curtain-invert.md` 48 条 U 缺口：
`_device_schema` 只看 type → KNX curtain 也有 invert（default True）、KNX ac 无；旧 45 台无 invert 加载后逐字原样
（不补 `invert:false`、entry.data/顶层无 invert）；改名+invert 同次保存只动该条 device、其它 44 条不变、38 通道仍 38；
state_dp="2" 时 invert 仍走 state_dp（open_cover 发 `(cid,"2","close")`）、reload 后 raw stop → 新实体 last=None → unknown；
`normalize_tuya_value` dp1 原值映射不受 invert；未知 raw 不改写 `_last_is_closed`（之后 stop 仍用上次）；
Options→yaml 流程导入 `invert:true`（摘要「修改 1」→ 保存 → reload closed）与再删 invert 还原；
untick 后 open_cover 回发 "open"；文档 48 U / 252 计数 / design.md 开合反向 / manifest 静态。

**结果**：9 passed；全量 `261 passed in 16.05s`（0 failed；本轮未发现缺陷 P0/P1/P2=0）。
报告：`docs/test-report-curtain-invert.md`。桥测只改 `tests/` 与报告；未改产品代码、未 commit/push。


## 设备表单 500 修复：device_edit schema 可被 voluptuous_serialize 序列化

新增 `tests/test_device_schema_serialize.py`（14 项）。真机 bug：`_device_schema` 的 temp_min/temp_max 用
`vol.Any(int, str, None)`（3 参 Any），HA HTTP 层 `voluptuous_serialize.convert` 抛
`ValueError: Unable to convert schema: Any(...)` → 整个 device_edit 表单 500（invert 复选框也点不到）。
- 修复：两个分支（KNX / tuya）改用 `_text_selector()`（TextSelector），default 为字符串
  （None→""，保留 0→"0"，int→str）；validators._as_int 仍接受 "26" → int，`temp_range` 语义不变。
- 测试：5 类型 × 2 传输的 `_device_schema` 全部 `voluptuous_serialize.convert(..., custom_serializer=cv.custom_serializer)`
  不抛且可 json.dumps；curtain 的序列化结果有 invert（boolean，default False），非 curtain 没有；
  新建设备 / temp 0 或 None 的 default 也是字符串；真实 Options flow 的 device_edit data_schema 可序列化；
  `temp_min="26"` / `temp_max="32"` 保存为 int 26/32，`"40"/"30"` 仍回 `temp_range`。
- 旧测试里提交 temp_min/max 的 int 改成 str（TextSelector 只收字符串）：`test_entity_gaps` / `test_options_flow` /
  `test_options_gaps` 的 `_edit_values` 助手与两处显式 int（16/32、40/30）。校验语义未改。

**结果**：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **275 passed in 15.63s**。



## Options「HomeKit 同步」清单（docs/design-homekit-sync.md）

新增 `tests/test_homekit_sync.py`（17 项）：
- 45 实体 / 19 disabled / 1 hidden → 26 selectable、默认 25；label `domain · 名称 · entity_id`、hidden 标 `(hidden)`；
  `SelectSelector` multiple/list/sort=False；`select_all` 默认 False；计数占位符 45/25/19/1/26 + 19 名 disabled 名单。
- 默认提交 → 给 hidden 写 exclude_entities（include_domains、13 个美的排除项不变）；再次打开提交相同选择 →
  listener 不再触发（幂等，filter 逐字相同）；取消一个 light → 加 exclude、其它 filter key / entity_config 不动；
  hidden 勾上 → include_entities 显式放行，取消 → 从 include 移除并加 exclude；域不在 include_domains →
  默认不勾、label 带 `(domain not included)`、勾上只写 include_entities；`select_all=True` → 26 个全选（含 hidden、
  不含 disabled，忽略 sync_entities）；空选择合法 → 26 个可勾选 effective 全 false；
  未知 entity_id / disabled entity_id → 同表单 `errors.sync_entities=invalid_selection`、suggested_value 保留、不写。
- 找桥：无 → `homekit_sync_missing`；2 个 bridge 用「filter 放行 zsh 实体」唯一匹配，仍多个 → `homekit_sync_multiple`；
  state 非 LOADED / filter 非 dict → `homekit_sync_error`；filter 缺失 `{}` → 全 45 个默认选中且提交不写 filter；
  提交重读最新 HomeKit filter（native UI 改动保留）；`async_update_entry` 抛异常 → error step、filter/options 不变；
  成功 → update listener 恰好 1 次、无手动 async_reload / async_schedule_reload；45 条 entity_id/unique_id/device_id 不变。
- 三份翻译 key/placeholder 对齐（hidden_tag / domain_missing_tag / 4 个新 step / homekit_filter_invalid）；
   旧 init 菜单断言按新事实加 `homekit_sync`（6 工作项 + close）；中文语言下 hidden/域未包含标签与 disabled_list 的「、」分隔。

**结果**：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **292 passed in 20.39s**。


## 桥测独立补测·HomeKit 同步清单（阶段 3，16 项）

新增 `tests/test_homekit_sync_gaps.py`（16 项）：
- 默认 25 构成 14 light/6 climate/4 cover/1 fan；entity_category(默认不算 in，勾选→include)；state 缺失不算 in；
  area 排序（entity area 与 device area 兜底）；disabled zsh / 其它集成 filter 条目原样保留；
  勾回 exclude → 移出 exclude 不乱加 include；取消 include_entities → 移出 include + 加 exclude；
  空 filter 取消一盏只写 `{"exclude_entities":[eid]}`；外部改 filter 后重开按最新（34 light）；
  accessory 模式忽略/缺 mode 默认 bridge；坏 filter 变体 → error 不写；非字符串 invalid + select_all 优先；
  homekit update 只 1 次、zsh options/data deep-equal、不 schedule zsh reload、同选择第二次 0 update；
  open/abort 只读；HomeKit 表单 `voluptuous_serialize` + json.dumps（含 invalid 重显、自定义 SelectSelector 子类）。
- **U-27 边界已修（桥栈，2026-12-29）**：原来单字符串 `include_entities` 被按字符迭代，默认提交报 `Entity ID l`。
  现在打开/提交读 filter 时校验 6 个已知 list key（`include_domains` / `include_entities` / `include_entity_globs` /
  `exclude_domains` / `exclude_entities` / `exclude_entity_globs`）：缺省可，存在则必须是 list（None 也不算），
  否则 `homekit_sync_error`、不写。`test_string_include_entities_filter_is_rejected_or_saved_cleanly` 已转绿。

**结果**：修复后 `tests/test_homekit_sync_gaps.py` → 16 passed；全量 **`308 passed in 19.80s`**（292 + 16）。
报告：`docs/test-report-homekit-sync.md`。桥测只改 `tests/` 与报告；未改产品代码、未 commit/push。
