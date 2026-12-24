# zsh_bridge HA 集成 · 实时监测「更快看到结果」（时长可选 + 3 秒早停）· 阶段 3 测试报告

> 2026-12-24 · 桥测（测试）· 契约 `docs/design-monitor-fast.md`（458 行 / 56 条 U-65…U-120，关键 12 条）
> 基线：桥栈实现 + 自测 `tests/test_monitor_fast.py`（15 项）+ 旧测试按新口径适配；全量 202 passed。
> 环境：`/tmp/ha_test_venv`（Python 3.14.2 · homeassistant 2026.8.3 ·
> pytest-homeassistant-custom-component 0.13.357 · pytest 9.0.3 · tinytuya==1.22.0）。
> 全部用 fake / 假时钟 / hass fixture；不连真网关、不真等 10–60 秒。
> 桥测只改 `tests/` 与报告文档，未改产品代码，未 commit / push。

---

## 1. 结论

- 桥栈基线复跑：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **202 passed in 14.06s**。
- 桥测新增 **15 项**：`tests/test_monitor_fast_gaps.py`。
- 补测后全量 → **217 passed in 16.71s**（202 + 15），**0 failed**。
- **缺陷：P0 0 / P1 0 / P2 0**（本轮未发现新缺陷）。
- 56 条 U 覆盖：**自动化/行为断言 53 · 静态断言 3（U-110 / U-113 / U-119）· 未验证 0**；
  关键 12 条（U-66、U-67、U-78、U-80、U-82、U-84、U-89、U-98、U-105、U-111、U-118、U-120）全部自动化通过。
- 结论：**阶段 3 测试通过（限本报告自动化的范围；真机级未验证见 §6）**。

---

## 2. 可复现命令与实测输出

```bash
cd /Users/liaobuqi/project/zsh_bridge

# 基线（桥栈 202 项）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 202 passed in 14.06s

# 桥测新增 15 项
/tmp/ha_test_venv/bin/python -m pytest -q tests/test_monitor_fast_gaps.py
# 15 passed in 0.99s

# 全量（202 + 15 = 217）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 217 passed in 16.71s

# 契约计数
grep -c '^- \[ \] \*\*U-' docs/design-monitor-fast.md   # 56
grep -c '^- \[ \] \*\*U-' docs/design-monitor.md        # 64（旧文档未改）
```

---

## 3. 本轮新增测试（15 项，`tests/test_monitor_fast_gaps.py`）

| 测试函数 | 覆盖（U 条） |
|---|---|
| `test_duration_invalid_variants_custom_value_then_valid` | U-67/68/69/74：selector `custom_value=True`、4 个 value/label、默认 20；`15/0/-1/abc/10.5/30.0` 都留表单 `errors.duration=invalid_duration`，不建 task、不 scan、不改 `_monitor_window_s`；随后合法 30 → `window_s` 30 |
| `test_duration_submit_rechecks_busy_and_no_tuya` | U-73：表单打开后 `scan_in_progress=True` → 提交回 `monitor_busy`（menu monitor_duration/init）；`tuya=None` → 提交回 `monitor_no_tuya`；均不起 task / 不 scan |
| `test_duration_submit_rechecks_no_channels` | U-73：表单打开后设备表无通道 → 提交回 `monitor_no_channels`，不 scan |
| `test_sustained_changes_run_to_window_and_stop_duration` | U-93：每轮都变（10s 窗）→ 不早停，rounds=10/duration=10，`stop_reason=duration`，9 条 events |
| `test_quiet_exactly_at_deadline_is_duration_just_before_is_changed` | U-84 边界：20s 窗 change@T+17 → quiet=20=deadline → `duration`/20轮；change@T+16 → quiet=19<20 → `changed`/19轮；另 U-95：20s 窗 change@T+10 → 13 轮早停 |
| `test_multiple_channels_same_round_arm_only_one_quiet` | U-92：同一轮 2 个通道变化 → 只设一次 quiet，T+5 → 结束 T+8（不是 11） |
| `test_t_s_clamped_to_window_on_slow_change_round` | U-87：第 2 轮慢 12s → 事件 `t_s` clamp 为 window=10（不是 13），`duration_s` 实际 13.0，`rounds_total=2`、stop_reason=duration |
| `test_load_modules_time_is_inside_selected_window` | U-78：loadModules 标签耗 2s 也算在 10s 窗内 → 8 轮、duration 10、loadModules 1 次 |
| `test_change_after_monitor_again_clears_previous_events` | U-70/96：早停结果 → monitor_again 回时长表单（默认上次 60）→ 改 10s 无变化 → 跑满 10 轮，上次 events/「dp24」不残留 |
| `test_cancel_during_quiet_period_releases_lock_and_flag` | U-117：在 3 秒静默 sleep 中途 cancel → CancelledError、flag/lock 复位、options 不变 |
| `test_early_stop_lock_released_and_coordinator_recovers` | U-111/112：flow 中 60s 窗 T+1 变→T+4 早停 → lock/flag 释放、`async_refresh` 恢复成功、options 不变 |
| `test_monitor_again_from_error_returns_duration_default_last` | U-70：monitor_error → monitor_again 回时长表单，默认上次 30；outcome/task 清空；改 10 → `window_s` 10 |
| `test_invalid_after_again_keeps_last_good_and_default` | U-69/70：30 → again 表单默认 30 → 非法 15 报错但仍保留 30 → 合法 10 → progress window 10 |
| `test_duration_related_translations_and_no_stale_60` | U-99/105/107/109：三份翻译 `monitor_duration`/`invalid_duration`/`{window_s}` 一致；en 菜单同义；20s 结果无 `60 秒`/`60 轮` |
| `test_fast_static_contract_and_docs` | U-110/113/119：无 CSS 令牌/HTTP/WS/paho/bemfa；manifest 仅 tinytuya==1.22.0；scan_status 仍 `with TuyaLocal._io_lock`；64/56/59/54 计数；旧 design-monitor 未写入 monitor_duration |

---

## 4. 缺陷列表

**无（P0 0 / P1 0 / P2 0）。**

本轮未发现需要退回的产品缺陷。上一轮 U-46 的 P2（2 轮有效后 58 轮全失败但 issues 为空）在本次基线中已修复
（`monitor._async_monitor_window` 现在 `rounds_failed and rounds_ok >= 2` 时追加 issue）；
`test_monitor_gaps.py::test_monitor_partial_failed_rounds_after_valid_must_issue` 亦通过。

**观察（非缺陷）**：
- `duration` 的 `SelectSelector` 开了 `custom_value=True`（桥栈已披露）：为了 U-69「非法值能到 handler →
  `errors.duration=invalid_duration`」可达（HA 默认 schema 会先拒绝非法值）。副作用是 HA 前端可能多一个自定义输入口；
  行为已按 U-69 验证。与 scan 的 `channels` 同一处理。
- `MONITOR_WINDOW_S` 常量已删除、`MONITOR_DEFAULT_WINDOW_S=20.0` / `MONITOR_QUIET_S=3.0`；
  旧 64 条里被 §1.4 更新口径的 15 条测试已由桥栈按新口径适配（60→默认 20 / 早停轮数），数值算术核对一致。
- `60 秒` 仍合理出现在：`MONITOR_WINDOW_OPTIONS` 的选项 label、`scanning` 进度文案（scan 的 60s）。
  20 秒监测结果正文已无固定 `60 秒`/`60 轮`（U-99）。
- 桥栈修了一条与 monitor 无关的 stale README 断言（上一轮已记）；本轮基线 202 全绿。

---

## 5. 56 条 U 覆盖归类（U-65…U-120）

统计：**56/56 → 自动化/行为 53 · 静态 3（U-110 / U-113 / U-119）· 未验证 0**。
关键 12 条全部自动化通过。

> `f` = `tests/test_monitor_fast.py`（桥栈），`g` = `tests/test_monitor_fast_gaps.py`（桥测新增），
> `m` / `mg` = `test_monitor_flow.py` / `test_monitor_gaps.py`（按新口径适配）。

| 条 | 主要证据 | 结果 |
|---|---|---|
| U-65 | `f test_fast_constants`（10/20/30/60、默认 20、quiet 3、无 MONITOR_WINDOW_S） | 通过 |
| U-66 | `f test_monitor_menu_to_duration_form_defaults`（menu 恰 monitor_duration+init） | 通过 |
| U-67 | 同上（表单 1 字段、DROPDOWN 4 项、默认 20）；`g invalid_variants`（custom_value） | 通过 |
| U-68 | 同上 + `f four_durations…`；`g invalid_variants`（`_monitor_window_s=30`） | 通过 |
| U-69 | `f test_monitor_duration_invalid_value_stays_on_form`；`g invalid_variants`（6 个坏值） | 通过 |
| U-70 | `f four_durations_reach_progress_and_monitor_again_refills_last`；`g monitor_again_from_error…`；`g invalid_after_again…` | 通过 |
| U-71 | `m test_flow_monitor_busy_no_tuya_no_channels`（menu monitor_duration/init） | 通过 |
| U-72 | `f test_new_options_flow_defaults_back_to_20`；`f four_durations…`（无 duration 持久化） | 通过 |
| U-73 | `m` busy/no_tuya/no_channels + `g duration_submit_rechecks_busy_and_no_tuya` + `g …no_channels` | 通过 |
| U-74 | `m test_monitor_translations_…`；`g test_duration_related_translations…` | 通过 |
| U-75 | `m` translation（默认20、3秒没有新变化、3秒内又有变化） | 通过 |
| U-76 | `m` translation（去「60 秒内」，默认 20，3 组计数占位符） | 通过 |
| U-77 | `f four_durations_reach_progress…`（4 时长 window_s 一致） | 通过 |
| U-78 | `f` happy/tick；`g test_load_modules_time_is_inside_selected_window`（load 时间也算） | 通过 |
| U-79 | `f test_default_window_20_no_change_runs_full`（20轮、duration） | 通过 |
| U-80 | `f test_60s_window_change_at_10_early_stops_at_13`（10→13，中间 11/12 仍 poll） | 通过 |
| U-81 | `f test_rolling_quiet_resets_on_new_change`（T+10 & T+12 → T+15） | 通过 |
| U-82 | 同上 / `f test_60s_window…`（stop_reason changed） | 通过 |
| U-83 | `f test_60s_window…`（clock==13、13 次 call、deadline 同一） | 通过 |
| U-84 | `f test_quiet_past_deadline_ends_as_duration`；`g quiet_exactly_at_deadline…`（== 边界） | 通过 |
| U-85 | `f test_short_window_early_stop_at_6`；`f quiet_past_deadline…`（T+9 → 10） | 通过 |
| U-86 | `f test_none_and_equivalent_reading_do_not_arm_quiet`（None/1 不武装） | 通过 |
| U-87 | `m` happy path 3 events；`g test_t_s_clamped_to_window_on_slow_change_round` | 通过 |
| U-88 | `f` happy / early（rounds == scan 次数，非固定 60） | 通过 |
| U-89 | `f` 断言 window_s/stop_reason/quiet_s/early_stopped；`g` outcome 字段 | 通过 |
| U-90 | `f test_default_window_20…`；全套旧测试 3 参 + lock kwargs 仍能跑 | 通过 |
| U-91 | `f test_early_stop_releases_lock…`（早停走 monitor_result）；旧 fatal 语义 | 通过 |
| U-92 | `g test_multiple_channels_same_round_arm_only_one_quiet` | 通过 |
| U-93 | `g test_sustained_changes_run_to_window_and_stop_duration` | 通过 |
| U-94 | `f test_default_window_20…`（20 轮，不是 60） | 通过 |
| U-95 | `g test_quiet_exactly_at_deadline…` 的 20s/T+10 段（13 轮） | 通过 |
| U-96 | `f early_stop_releases…`；`g change_after_monitor_again_clears_previous_events` | 通过 |
| U-97 | `f` 无变化 20s / T+10 early / T+9→10 duration 三个用例 | 通过 |
| U-98 | `f test_stop_text_and_header_are_dynamic` + 精确首行 | 通过 |
| U-99 | `f default_20…`（无 60 秒/60 轮）；`g translations…` | 通过 |
| U-100 | `f test_unread_issue_uses_this_monitor_wording`；`f fatal_error…`；`f default_20` 页脚 | 通过 |
| U-101 | `f four_durations…`（progress `window_s`）；`m` 翻译占位符 | 通过 |
| U-102 | `m` translation（monitor_start.description == progress） | 通过 |
| U-103 | `m` translation（again「再监测一次…」；busy menu monitor_duration） | 通过 |
| U-104 | `f test_default_window_20_no_change_runs_full` | 通过 |
| U-105 | `m` translation；`g test_duration_related_translations…` | 通过 |
| U-106 | `m` translation（monitor_duration / invalid_duration 三份都有） | 通过 |
| U-107 | `f` 精确首行（1 位小数、整数 window） | 通过 |
| U-108 | `f test_stop_text_and_header_are_dynamic` | 通过 |
| U-109 | `f`/`m` 翻译默认 20 文案 | 通过 |
| U-110 | `g test_fast_static_contract_and_docs` | 静态通过 |
| U-111 | `f early_stop_releases_lock_and_flag_in_flow`；`g cancel_during_quiet…` | 通过 |
| U-112 | `g early_stop_lock_released_and_coordinator_recovers`；`mg` 锁行为适配 | 通过 |
| U-113 | `g fast_static_contract_and_docs`（TuyaLocal scan_status with _io_lock） | 静态通过 |
| U-114 | `mg` 通道测试（38 / 34 light + 4 curtain / 14 cid）适配通过 | 通过 |
| U-115 | `mg` 基线/缺失/归一化/分组/上限旧测试适配通过 | 通过 |
| U-116 | `mg test_other_flows_scan_and_monitor_busy…` 适配通过；`f early_stop…` | 通过 |
| U-117 | `g test_cancel_during_quiet_period_releases_lock_and_flag`；`m` cancel 适配 | 通过 |
| U-118 | `mg test_monitor_deep_read_only…` 适配；`f early_stop…` options deep-equal | 通过 |
| U-119 | `g test_fast_static_contract_and_docs`（manifest/旧文档计数） | 静态通过 |
| U-120 | 全量 217 passed（旧 64 条的适配 + scan/options 等无回归） | 通过 |

---

## 6. 未覆盖 / 未验证（环境级）

- 真机 10 / 20 / 30 / 60 秒窗口的实际轮数与抖动（只假时钟 + fake `scan_status`）。
- 3 秒静默的手感/延迟（1s tick 决定最迟约 1 秒感知；仅 fake）；真实墙开关 & 4 个帘 dp1 是否变化。
- 早停后 `runtime.tuya_coord._io_lock` 立刻恢复 20s Tuya 轮询的真实时序（只假时钟下 `async_refresh` 恢复）。
- 取消发生在 3 秒静默期（只在 fake sleep 里验证）。
- HA 2026.8.3 前端时长下拉/`{window_s}` 占位符展示、长结果文本（20 通道×6 事件）排版。
- 真实 `loadModules` 耗时与窗口交互、`scan_status` 真实异常形态、6668 并发、Docker 网络、HACS/hassfest。
- 以上均为 fake / 假时钟 / hass fixture 级证据，未在真机验证。

---

## 7. 改动文件（桥测侧）

- 新增 `tests/test_monitor_fast_gaps.py`（15 项）。
- 新增本报告 `docs/test-report-monitor-fast.md`。
- 改 `tests/README.md`（追加桥测补测段）。
- 未改产品代码、未改 `docs/design-monitor-fast.md`、未 commit / push。
