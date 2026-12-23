# zsh_bridge HA 集成 · Options「实时监测」按开关找通道 · 阶段 3 测试报告

> 2026-12-23 · 桥测（测试）· 契约 `docs/design-monitor.md`（525 行 / 64 条 U-01…U-64，关键 12 条）
> 基线：桥栈实现 + 自测 `tests/test_monitor_flow.py`（18 项），全量 167 passed。
> 环境：`/tmp/ha_test_venv`（Python 3.14.2 · homeassistant 2026.8.3 ·
> pytest-homeassistant-custom-component 0.13.357 · pytest 9.0.3 · tinytuya==1.22.0）。
> 测试全部用 fake / 假时钟（`tests/fakes.py`、`_patch_clock`）+ 本地 threading.Event 控锁；
> 不连真网关、不真实等 60 秒。
> 桥测只改 `tests/` 与报告文档，未改产品代码，未 commit / push。

---

## 1. 结论

- 桥栈基线复跑：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **167 passed in 11.24s**。
- 桥测新增 **18 项**：`tests/test_monitor_gaps.py`。补测后全量 → **1 failed, 184 passed in 12.56s**
  （总数 185 = 原 167 + 新增 18）。
- 新增 18 项中 **17 通过 / 1 失败**。失败的 1 项是**新发现的产品缺陷（P2）**，已原样留证：
  **U-46 — 有 2 轮有效读数、其余 58 轮全失败时，结果没有 issues 提示**。
- **缺陷汇总：P0 0 / P1 0 / P2 1（U-46）**。
- **修后复验（最终）**：U-46 已由桥栈修复（monitor 补 `部分轮询失败` issue，仍返回 monitor_result）；`pytest -q tests` → **185 passed in 12.06s**（该失败用例转绿）。
- 64 条 U 覆盖：自动化断言 58（57 通过 + 1 失败 = U-46）· 静态断言 6 · 未验证 0。
  关键 12 条（U-01、U-05、U-17、U-19、U-21、U-32、U-34、U-37、U-44、U-45、U-48、U-51）全部自动化通过。
- 结论：**阶段 3 测试发现 1 个 P2 缺陷，需桥栈修复后复跑转绿**；其余 38 通道/60s 窗口/变化判定/只读/锁行为通过。

---

## 2. 可复现命令与实测输出

```bash
cd /Users/liaobuqi/project/zsh_bridge

# 基线（桥栈 167 项；补测前）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 167 passed in 11.24s

# 桥测新增 18 项（1 失败 = U-46 缺陷留证）
/tmp/ha_test_venv/bin/python -m pytest -q tests/test_monitor_gaps.py
# 1 failed, 17 passed in 1.21s

# 全量（167 + 18 = 185）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 1 failed, 184 passed in 12.56s

# 复现失败用例（U-46）
/tmp/ha_test_venv/bin/python -m pytest -q \
  tests/test_monitor_gaps.py::test_monitor_partial_failed_rounds_after_valid_must_issue

# 契约计数
grep -c '^- \[ \] \*\*U-' docs/design-monitor.md   # 64
```

失败输出（原样）：

```
E       AssertionError: []
E       assert ([])
FAILED tests/test_monitor_gaps.py::test_monitor_partial_failed_rounds_after_valid_must_issue
```

（`out.rounds_ok == 2`、`out.rounds_failed == 58`、`out.rounds_partial == 0`，
`monitor.fatal_error(out) == ""`，但 `out.issues == []`。）

---

## 3. 本轮新增测试（18 项，`tests/test_monitor_gaps.py`）

| 测试函数 | 主要覆盖（U 条） |
|---|---|
| `test_channels_use_state_dp_priority_dedupe_and_45_to_38` | U-17/18/29：state_dp 优先（空则 dp）、curtain dp1、其它 type/无 cid/其它 dp 排除、同 key 去重保留第一条、45→38 且 key 唯一、排序 |
| `test_curtain_dp1_events_group_title_and_other_dps_ignored` | U-21/23/30/34/36：帘 dp1 `open→close→stop` 归一化事件、组标题 `开合帘电机 cid · curtain`、设备名+aid 行、帘 dp2 变化被忽略、类型标签分布 24/6/4/4 |
| `test_other_dps_and_non_channel_cids_are_ignored` | U-19：灯 dp1/10、AC cid 的 dps 变化都不产生事件，60 轮正常 |
| `test_frozen_channels_during_window` | U-28：窗口内调用方清空设备表 → 本次 38 通道/14 cid 不变；下一次重取为 0 |
| `test_missing_none_skips_and_truthy_equivalent_not_change` | U-33/34：None 跳过不当关（该轮 partial）、True 与 1 归一化相等不算变化、关→开→关 两事件 |
| `test_late_baseline_and_unread_channels_issues` | U-32/42/44：首轮缺的通道晚些才有值 → baseline_missing + issue；全程没读到 → unread_channels + issue；60 轮 partial |
| `test_render_group_tie_dp_numeric_and_row_fields` | U-36/37：并列最早时间按 cid、组内 dp 数值升序、行内 dp/序列/次数/首次/设备名+aid |
| `test_tick_grid_slow_rounds_no_catchup` | U-31/41：每轮 2.5s → 18 轮、每轮 deadline 同一值、调用都早于 deadline、sleep 全 1.0 不补打 |
| `test_exception_round_counted_failed_no_crash` | U-42 §6.4：scan_status 抛异常 → 该轮记 rounds_failed，不崩，last_error='boom'，其余正常 |
| `test_monitor_partial_failed_rounds_after_valid_must_issue` | **U-46（失败留证）**：2 轮有效 + 58 轮全失败 → 正常结果但 issues 为空 |
| `test_monitor_deep_read_only_state_registries_and_counters` | U-26/54/55：options/data、实体/设备注册表、states、coordinator data、_poll_index、query/control 计数全 deep-equal；无 set_dp/subdev_query |
| `test_monitor_holds_tuya_lock_blocks_poll_keeps_entity_available` | U-48/50/53：整窗持 tuya_coord._io_lock（waiter 被挡）、KNX 锁未占、实体不 unavailable、窗口后 coordinator 轮询恢复 |
| `test_knx_lock_wraps_load_modules_and_executor_threads` | U-22/43：loadModules 在 knx_lock 内跑 executor（非主线程）、scan_status 全在 executor 线程、只调 1 次 |
| `test_other_flows_scan_and_monitor_busy_while_monitor_running` | U-11/52：monitor 运行中另一 flow 的 scan→scan_busy、monitor→monitor_busy、monitor_start→monitor_busy；同 flow 再进同一 task |
| `test_no_tuya_and_no_channels_do_not_call_load_modules_or_scan` | U-25：monitor_no_tuya / monitor_no_channels 前不调 loadModules、不调 scan_status |
| `test_flow_baseline_only_goes_monitor_error` | U-46：首轮 OK 后续全失败 → flow 走 monitor_error「只拿到基线」；`_monitor_task is None` |
| `test_renamed_device_row_uses_current_name_and_aid` | U-24：改名后结果行用当前设备名「客厅主灯」+ 原 aid |
| `test_monitor_static_contract_and_docs` | U-27/49/59/60/62/64：无 http/webhook/websocket/自定义 CSS、manifest 仅 tinytuya、64/59/54 计数、未验证章节、scan_status 仍 with TuyaLocal._io_lock、无 http.py |

设计断言质量评估（桥栈 18 项）：

- 优点：真实 flow + SHOW_PROGRESS/progress_task + fake 假时钟 60 轮；真机 45 台→38 通道→14 cid；
  基线/缺失/部分轮/上限/错误态/锁身份/取消/翻译都有；测试只用 fake 边界与假时钟。
- 缺口（本轮 18 项补上）：**curtain dp1 变化事件完全没测**；`baseline_missing` / `unread_channels`
  issue 没测（仅测「值缺失」）；`rounds_failed` 混合成功轮后无 issue（U-46，本轮缺陷）；
  **整窗锁的真实阻塞时序 / coordinator 恢复 / 其它 flow 的 scan/monitor 互斥**没有行为测试（只断言锁对象身份）；
  channel `state_dp` 优先与冻结快照没测；深只读（注册表/coordinator state）没测；tick 慢轮只断言 `<60`，
  没断言 18 轮/1.0s 节奏；异常轮没测；改名后的当前设备名没测；静态「无 HTTP/WS、文档未改」没测。

---

## 4. 缺陷列表（原样留证 → 待桥栈修）

### P2 · U-46 — 有 ≥2 次有效轮后其余轮全失败时，`issues` 为空（结果「没有检测到变化」无警告）

- **验收条**：U-46「只有基线、之后全轮失败 → `monitor_error`（`只拿到基线…`）；
  **有 ≥2 次有效轮且部分失败 → 正常结果 + issues**。」§6.4 同表：「部分轮次 / 部分 cid 没读到
  （有成功读数）→ 结果照出；issues 写 `部分轮询失败…`；缺值不当 0/关」。
- **复现**：
  ```bash
  /tmp/ha_test_venv/bin/python -m pytest -q \
    tests/test_monitor_gaps.py::test_monitor_partial_failed_rounds_after_valid_must_issue
  ```
  假时钟 60 轮：第 1–2 轮读全 38 通道；第 3–60 轮 `scan_status` 返回 `({},
  {每个 cid: "dps 读取失败"})`。
- **实际**：`rounds_ok=2`、`rounds_failed=58`、`rounds_partial=0`、`fatal_error(out)==""`
  → 结果是普通 `monitor_result`，`out.issues == []`；正文只有表头
  `有效轮询 2 / 60 轮` 与 `没有检测到变化。`，没有任何 `⚠` 关于 58 轮失败的提示。
  **期望**：`issues` 至少一行失败提示（按 §6.4 / U-46 的 `部分轮询失败…` 语义）。
- **原因（代码定位）**：`monitor.py` 的 `_async_monitor_window` 只在 `rounds_partial > 0`
  （`0 < valid_count < 38`）时 append `⚠ 部分轮询失败…`；`valid_count == 0` 的轮只累计
  `rounds_failed` 并更新 `last_error`，**没有任何 issue 出口**（`fatal_error` 只在 `rounds_ok == 0`
  或 `rounds_ok == 1 and rounds_failed > 0` 时给 error）。因此 2 轮成功后掉线的场景静默。
- **影响**：用户看不到「后面 58 轮全失败」，可能把「没有检测到变化」误读为「开关不会引起任何反应」。
  无数据损坏；属提示缺失。同一根因也覆盖「59 轮正常 + 1 轮抛异常」（`test_exception_round_counted_failed_no_crash`
  中 `rounds_failed=1`，`issues` 同样为空）。
- **建议**：`rounds_ok >= 2 and rounds_failed > 0` 时给 issues 加一行（如
  `⚠ 部分轮询失败：{rounds_failed} 轮没有拿到任何有效读数（{last_error}）；缺失轮次已跳过，不当成「关」。`），
  或按设计改文案把 `rounds_failed` 也纳入 `部分轮询失败` 口径；`render_result` 表头已有
  「有效轮询 2 / 60 轮」可作为补充信息但不应替代 issue。若 Chief 认定表头已足够，可裁决撤销本断言。
- **状态**：未修（留给桥栈）；失败用例按原样留在 `tests/test_monitor_gaps.py`，修完即转绿。

---

## 5. 64 条 U 覆盖归类

统计：**64/64 已归类 → 自动化断言 58（57 通过 + 1 失败 = U-46）· 静态断言 6 · 未验证 0**。
关键 12 条全部自动化通过。

> `m` = `tests/test_monitor_flow.py`（桥栈），`g` = `tests/test_monitor_gaps.py`（桥测新增）。

| 条 | 主要证据 | 结果 |
|---|---|---|
| U-01 | `m test_flow_monitor_menu_to_result_and_again`（menu 序列 + 中文标签） | 通过 |
| U-02 | 同上（monitor 说明菜单；不启动 task） | 通过 |
| U-03 | 同上（38/34/4 占位符）；`m test_monitor_translations_…` | 通过 |
| U-04 | 同上（menu `monitor_start`/`init`） | 通过 |
| U-05 | `m test_flow_monitor_menu_to_result_and_again`（SHOW_PROGRESS/monitoring）；翻译 | 通过 |
| U-06 | 同上（monitor_result menu monitor_again/init） | 通过 |
| U-07 | 同上 + `m test_monitor_happy_path…`（表头统计） | 通过 |
| U-08 | 同上（没有检测到变化） | 通过 |
| U-09 | 同上（monitor_again 新 task；init 回菜单） | 通过 |
| U-10 | `m` flow（完成后一次给 result）＋ 翻译固定进度；静态无 WS/HTTP（`g test_monitor_static…`） | 通过 |
| U-11 | `m test_flow_monitor_busy_no_tuya_no_channels`；`g test_other_flows_…` | 通过 |
| U-12 | 同上；`g test_no_tuya_and_no_channels_…` | 通过 |
| U-13 | `m test_flow_monitor_no_channels`；`g test_no_tuya_and_no_channels_…` | 通过 |
| U-14 | `m test_flow_monitor_error_when_all_rounds_fail` | 通过 |
| U-15 | `m` menus（result/error/busy/no_tuya/no_channels） | 通过 |
| U-16 | 全套旧测试（167 基线中 params/devices/scan/yaml 用例） | 通过 |
| U-17 | `m test_channels_from_45_devices_are_38_and_14_cids`；`g test_channels_use_state_dp_…` | 通过 |
| U-18 | `m test_channels_exclude_knx_other_dps_and_dedupe`；`g …state_dp_priority_dedupe…` | 通过 |
| U-19 | `m test_monitor_happy_path…`（60×1 scan_status / 14 cid / 同一 deadline）；`g other_dps…` | 通过 |
| U-20 | 同上（`online_calls==0`）；通道只来自 devices | 通过 |
| U-21 | `m` happy path（四路复合开关）；`g curtain…`（帘 label + 分布 24/6/4/4） | 通过 |
| U-22 | `m test_monitor_load_modules_failure…`（1 次不重试 + 回退）；`g knx_lock…` | 通过 |
| U-23 | `g curtain…`（type_label 分布无房间/KNX 名） | 通过 |
| U-24 | `g test_renamed_device_row_uses_current_name_and_aid`；`m` happy path | 通过 |
| U-25 | `g test_no_tuya_and_no_channels_do_not_call_load_modules_or_scan` | 通过 |
| U-26 | `g test_monitor_deep_read_only_state_registries_and_counters` | 通过 |
| U-27 | `g test_monitor_static_contract_and_docs`（manifest 仅 tinytuya / 无 paho / 无 CSS） | 静态通过 |
| U-28 | `g test_frozen_channels_during_window` | 通过 |
| U-29 | `m` channels 38 + `g` keys 38 唯一 + 34/4 | 通过 |
| U-30 | `g curtain…` / `g render_group…`（type_label + `· light/curtain`） | 通过 |
| U-31 | `m` happy path；`g test_tick_grid_slow_rounds_no_catchup` | 通过 |
| U-32 | `m missing_value…`；`g test_late_baseline_and_unread_channels_issues` | 通过 |
| U-33 | 同上；`g test_missing_none_skips_and_truthy_equivalent_not_change` | 通过 |
| U-34 | `m test_normalize_value_…`；`g missing_none…`（True 与 1 不算变化） | 通过 |
| U-35 | `m` happy path（2 次事件）；`g curtain…` | 通过 |
| U-36 | `m` happy path；`g render_group_tie_dp_numeric_and_row_fields` | 通过 |
| U-37 | 同上（组序 tie cid / 组内 dp 数值升序） | 通过 |
| U-38 | `m` happy path（`2 个通道有反应（共 3 次变化）`） | 通过 |
| U-39 | `m` happy path + `g curtain…`（序列/次数/首次） | 通过 |
| U-40 | `m` no-change 结果 / flow | 通过 |
| U-41 | `m slow_rounds…`；`g test_tick_grid_slow_rounds_no_catchup`（18 轮 / sleep=1.0） | 通过 |
| U-42 | `m` happy + partial + all_fail；`g missing_none…/late_baseline…` | 通过 |
| U-43 | `g test_knx_lock_wraps_load_modules_and_executor_threads`（非主线程） | 通过 |
| U-44 | `m test_monitor_missing_value_is_not_off_and_marks_partial` | 通过 |
| U-45 | `m test_flow_monitor_error_when_all_rounds_fail`；`m all_failed…` | 通过 |
| U-46 | `m baseline_only…`（直接）；`g test_flow_baseline_only…`；**`g test_monitor_partial_failed_rounds…` 失败** | **失败（P2）** |
| U-47 | `m test_render_result_truncates_25_channels_and_8_events` | 通过 |
| U-48 | `g test_monitor_holds_tuya_lock_blocks_poll_keeps_entity_available`（真阻塞 waiter） | 通过 |
| U-49 | `g test_monitor_static_contract_and_docs`（scan_status 内 `with self._io_lock`；RLock 唯一） | 静态通过 |
| U-50 | `g …holds_tuya_lock…`（结束后 coordinator refresh 恢复）；`m cancel…` | 通过 |
| U-51 | `m test_flow_cancel_releases_flag_and_lock` | 通过 |
| U-52 | `g test_other_flows_scan_and_monitor_busy_while_monitor_running` | 通过 |
| U-53 | `g …holds_tuya_lock…`（暂停时 state 不变、非 unavailable、last_update_success True） | 通过 |
| U-54 | `g test_monitor_deep_read_only_state_registries_and_counters` | 通过 |
| U-55 | 同上 + `m` happy path（无 query/control/set_dp/online） | 通过 |
| U-56 | `g test_flow_baseline_only_goes_monitor_error`（`_monitor_task is None`）；`m` again | 通过 |
| U-57 | `m test_monitor_translations_three_files_same_keys_and_placeholders` | 通过 |
| U-58 | 同上 + six issue 线（`m` partial/load fail/hidden×2；`g` unread/baseline） | 通过 |
| U-59 | `g test_monitor_static_contract_and_docs`（无 CSS/设计令牌/前端资源） | 静态通过 |
| U-60 | 报告静态证据：`git diff --cached --name-only` 不含 design-discovery/scan2；`g` 计数 59/54 | 静态通过 |
| U-61 | 全量旧测试（scan/discovery/options 等 167 基线内）通过 | 通过 |
| U-62 | `g test_monitor_static_contract_and_docs`（monitor 无 http/websocket/webhook、无 http.py） | 静态通过 |
| U-63 | `m test_render_result_truncates_25_channels_and_8_events` | 通过 |
| U-64 | `g test_monitor_static_contract_and_docs`（design-monitor §7 未验证）+ 本报告 §6 | 静态通过 |

**偏差/观察**：
- `rounds_ok` 口径（桥栈已披露）：至少读到 1 个有效通道的轮（partial 轮也算 `rounds_ok`，并计入
  `rounds_partial` 子集）；`rounds_ok + rounds_failed = rounds_total`。按 U-42 括号字面一致，
  本轮 `test_missing_none…` 里 `rounds_ok=60 / rounds_partial=1` 验证了这个口径。
- 桥栈修了 1 条与 monitor 无关的 stale test（`test_contract_static` 的 README 断言，旧 docker/8080 文案已删）。
  已确认当前 README 断言（HACS/Options/未验证等）通过；不算缺陷。
- U-60：`docs/design-discovery.md` / `docs/design-scan2.md` 本轮未改（`git diff --cached --name-only` 无它们）。
- 无其它缺陷；`P0 0 / P1 0 / P2 1`。

---

## 6. 未覆盖 / 未验证（环境级，沿用设计 §7）

- 真实 60 秒窗口与每秒 1 轮实际轮数/抖动（只用假时钟与 fake scan_status；测了 60 轮和 2.5s 慢路径的 18 轮）。
- 真实墙开关按下后 38 通道（灯 dp24–27 / 帘 dp1）是否真有变化；4 个帘的 `open/close/stop` 状态是否随开关变。
- `runtime.tuya_coord._io_lock` 整窗独占对 20s Tuya 轮询/控制的实际推迟表现（只测了锁被占、waiter 等待与释放后恢复）。
- `TuyaLocal._io_lock` 与 `scan_status` 真实 6668 会话的并发/压力（60 次连续 `scan_status` 对网关的压力）。
- HA 2026.8.3 前端 60 秒 progress 的观感、长结果文本（20 通道×6 事件）排版、移动端。
- `loadModules` 真机字段/耗时、`scan_status` 异常的真实形态、Docker 网络、HACS/hassfest、真实多窗口 flow。
- 以上均为 fake / 假时钟 / hass fixture 级证据，未在真机验证。

---

## 7. 改动文件（桥测侧）

- 新增 `tests/test_monitor_gaps.py`（18 项）。
- 新增本报告 `docs/test-report-monitor.md`。
- 改 `tests/README.md`（追加桥测补测段）。
- 未改产品代码、未改 `docs/design-monitor.md`、未 commit / push。
