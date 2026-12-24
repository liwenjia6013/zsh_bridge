# zsh_bridge HA 集成 · 实时监测「更快看到结果」（时长可选 + 3 秒早停）· 最终验收报告

- 验收人：桥验（阶段 4 · 验收）
- 日期：2026-12-24
- 基线：`git c96908a`（未 commit / 未 push；已 staged 12 文件 + 桥测新增未跟踪 2 文件）
- 契约：用户需求 + `docs/design-monitor-fast.md` §7 的 56 条 U-65…U-120（A13 · B20 · C13 · D10）+ §1.4 的 15 条旧 U 被替换
- **结论：通过。P0 = 0，P1 = 0，P2 = 0。** 56 条全部满足（自动 53 · 静态/代码审 3：U-110、U-113、U-119）；环境级未验证见 §6。

## 0. 覆盖统计（56 条）

| 证据级别 | 条数 | 说明 |
|---|---:|---|
| 自动化断言（217 项 pytest / hass fixture） | 53 | 基线 185 → 桥栈 fast 自测 `test_monitor_fast.py` 15 → 202；桥测 `test_monitor_fast_gaps.py` 15 → 217 |
| 静态 / 代码审 | 3 | U-110、U-113、U-119 |
| 未验证（56 条范围内） | 0 | 环境级未验证另列 §6 |
| **不通过** | **0** | — |
| **合计** | **56** | |

关键 12 条：U-66、U-67、U-78、U-80、U-82、U-84、U-89、U-98、U-105、U-111、U-118、U-120 —— 全部自动化覆盖且通过。

## 1. 复核命令与实测输出

```text
$ /tmp/ha_test_venv/bin/python -m pytest -q tests
217 passed in 14.85s
EXIT=0
$ /tmp/ha_test_venv/bin/python -m pytest --collect-only -q tests | tail -1
217 tests collected in 0.49s
$ /tmp/ha_test_venv/bin/python -m pytest -q tests/test_monitor_fast.py tests/test_monitor_fast_gaps.py
30 passed in 1.79s
$ grep -c '^- \[ \] \*\*U-' docs/design-monitor-fast.md
56   # U-65…U-120 连续无重；docs/design-monitor.md 仍 64、未被改
$ git diff --cached --shortstat
12 files changed, 1262 insertions(+), 121 deletions(-)
$ git diff --shortstat
1 file changed, 16 insertions(+), 1 deletion(-)   # tests/README.md（桥测部分未暂存）
$ git log --oneline -1
c96908a zsh_bridge: 加 HA brand 图标（icon.png / icon@2x.png）+ 静态测试
$ git diff --cached --check
docs/design-monitor-fast.md:45: trailing whitespace.   # 仅此 1 处，见 P3-2
```

桥验另做的独立核对（一次性脚本 / 读码，不入库）：
- 独立解析 U 清单：56 条、首 U-65、末 U-120、= range(65,121)（连续不重）；旧 `design-monitor.md` 仍 64 条且未出现 `monitor_duration`（旧文本未改）。
- 独立比对三份翻译（扁平化）：key 集相等、占位符 0 不一致、`strings.json == en.json`；`monitor_duration` / `invalid_duration` / `{window_s}` 均在。
- grep `MONITOR_WINDOW_S` → 代码/测试 0 处（只在已编译的 `.pyc` 里，非源码）；`60 秒` 仅出现在选项文案/说明/scan 的 60s（合理）。
- 读 diff：`monitor.py` +89/−24（早停 loop + 文案）、`config_flow.py` +74/−10（时长表单/回填/守卫）、三份翻译各 +16/−8、README、tests；旧 design 文档未改。

## 2. 用户需求逐项核对

| 用户要求 | 结果 | 证据 |
|---|---|---|
| 不再固定等 60 秒，时长可选 10/20/30/60，默认 20 | 满足 | U-65/67/77：`MONITOR_WINDOW_OPTIONS`、默认 20、四时长都到 progress 且 window_s 一致 |
| 一旦检测到任意通道变化，再观察 3 秒就提前结束 | 满足 | U-80/82/83：change@T+10 → T+13 早停、中间 11/12 继续 poll、end_at 后不再 poll |
| 3 秒内又有变化重新计时 | 满足 | U-81：T+10、T+12 变 → 结束 T+15；U-92 同轮多通道只重置一次 |
| 无变化则跑满所选时长 | 满足 | U-79/94：20s 无变化 20 轮 duration；10/30/60 同测 |
| 其余只读 / 38 通道 / 锁约束不变 | 满足 | U-111/114/115/118：锁整窗+finally、38 通道 14 cid、基线/归一化/排序/上限、options deep-equal |
| 无新依赖；未 commit/push | 满足 | U-119：manifest 仍 tinytuya==1.22.0；HEAD 仍 c96908a |
| 未验证项如实标注 | 满足 | U-64/§6：README 未验证段已加可变窗口/3 秒手感；本报告 §6 |

## 3. 56 条逐条验收（U-65 … U-120）

### A. 入口与时长选择（U-65 … U-77）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-65** | 满足 | 自动 — `test_fast_constants`：`MONITOR_WINDOW_OPTIONS==(10,20,30,60)`、`MONITOR_DEFAULT_WINDOW_S==20.0`、`MONITOR_QUIET_S==3.0`，`MONITOR_WINDOW_S` 已不存在。 |
| **U-66** | 满足 | 自动 — `test_monitor_menu_to_duration_form_defaults` + m flow：monitor 菜单恰 `['monitor_duration','init']`（无 monitor_start）；zh「选择时长并开始…」；仍 `async_show_menu`，不建 task。 |
| **U-67** | 满足 | 自动 — 表单恰 1 字段 `duration`；SelectSelector dropdown 4 项 value 10/20/30/60 → label 10/20/30/60 秒；default `20`；`data.duration`=「监测时长」（m flow + g）。 |
| **U-68** | 满足 | 自动 — 提交合法 20 → 存 `flow._monitor_window_s`（int）；SHOW_PROGRESS step_id monitor_start / action monitoring / task 非空；打开说明页/表单时 `scan_status_calls==[]`、task is None。 |
| **U-69** | 满足 | 自动 — 非法 25（m）+ 6 变体 15/0/-1/abc/10.5/30.0（g）→ 留 `monitor_duration` 表单 + `errors.duration='invalid_duration'`，无 task、无 scan、`_monitor_window_s` 不变；再交 30 通过。 |
| **U-70** | 满足 | 自动 — `monitor_again` 清 outcome/error/task 后回 `monitor_duration` 表单，default=上次所选（10/20/30/60 全循环；30 来自 error 路径；非法后仍回上次 good）；不直接开始。 |
| **U-71** | 满足 | 自动 — `monitor_busy` 菜单 `['monitor_duration','init']`（m flow + g 提交时重判 busy）。 |
| **U-72** | 满足 | 自动 — 新 OptionsFlow 默认回到 20；`entry.options`/`entry.data` 无 duration 字段、options deep-equal（4 时长循环后）；`_monitor_window_s` 初始化 20。 |
| **U-73** | 满足 | 自动 — 说明/时长表单前先判 no_tuya / busy / no_channels；表单打开后状态变化，提交时重判 busy→monitor_busy、tuya=None→no_tuya、0 通道→no_channels，均不 scan、不建 task（g 3 个测试）。 |
| **U-74** | 满足 | 自动 — 三份翻译都有 `options.step.monitor_duration` 的 title/description/data.duration 与 `options.error.invalid_duration`（m + g 翻译测试）；我另用脚本确认三文件同 key、占位符 0 不一致。 |
| **U-75** | 满足 | 自动 — zh `monitor_duration.description` 含「默认 20 秒」「3 秒内没有新变化」「3 秒内又有变化」「10 / 20 / 30 / 60 秒」（m 翻译断言）。 |
| **U-76** | 满足 | 自动 — monitor 说明去「60 秒内」、「每 1 秒」「默认 20 秒」「10 / 20 / 30 / 60 秒」「3 秒…提前结束」「去按墙上的开关」在；3 个计数占位符仍 channels/light_channels/curtain_channels（38/34/4）。 |
| **U-77** | 满足 | 自动 — 10/20/30/60 依次 → progress，`description_placeholders.window_s` == 所选、结果「计划 N 秒」；flow 传给 async_monitor 的 window_s=20 有断言。 |

### B. 提前结束与轮次口径（U-78 … U-97）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-78** | 满足 | 自动 — `deadline == started_at + window_s`（20/10/60 多断言）；t_s 夹在 [0,window_s]；loadModules 耗 2s 也计入 10s 窗 → 8 轮（g）。 |
| **U-79** | 满足 | 自动 — 20s 无变化 → 20 轮、`duration_s==20.0`、`stop_reason=='duration'`（`test_default_window_20_no_change_runs_full`）。 |
| **U-80** | 满足 | 自动 — 60s 窗 T+10 首次变化 → 11、12 秒仍 poll，T+13 结束（13 次 scan_status、13 轮）。 |
| **U-81** | 满足 | 自动 — T+10 变、T+12 再变 → T+15 结束（不是 T+13）：`test_rolling_quiet_resets_on_new_change`。 |
| **U-82** | 满足 | 自动 — 3 秒无新变化 → 早停，`stop_reason=='changed'`、`early_stopped True`，flow 走 `monitor_result`（g early_stop flow）。 |
| **U-83** | 满足 | 自动 — 结束时 `clock.t == started_at + 13.0`（最后一次变化 +3s）；13 次 scan_status，到 end_at 后不再多发。 |
| **U-84** | 满足 | 自动 — 20s 窗 T+17 变 → quiet 20 == deadline → duration / 20 轮；T+16 变 → quiet 19 < 20 → changed / 19 轮（g）。 |
| **U-85** | 满足 | 自动 — 10s 窗 T+3 变 → T+6 早停；T+9 变 → 到 T+10 结束，`duration`。 |
| **U-86** | 满足 | 自动 — 基线首笔、None、`1`（与 True 归一化等价）都不武装 quiet：`changed==[]`、20 轮、duration。 |
| **U-87** | 满足 | 自动 — 早停前所有 events 在（events 完整、t_s 相对 t0）；慢轮（2 轮跨 12s）`t_s` clamp 到 window_s=10 而不是 13，`duration_s` 如实 13.0。 |
| **U-88** | 满足 | 自动 — `rounds_total == len(scan_status_calls)`（13/20/…）；早停后不再累加；不是固定 60。 |
| **U-89** | 满足 | 自动 — `outcome.window_s` / `stop_reason` / `quiet_s==3.0` / `early_stopped` / `duration_s` 均有断言；旧字段仍在。 |
| **U-90** | 满足 | 自动 — `async_monitor(..., window_s=)` 新参，缺省 20（`test_default_window_20…`）；旧调用（4 args / 3 args + lock kwargs）旧测试仍跑通。 |
| **U-91** | 满足 | 自动 — 早停后仍 `monitor_result`（flow + early_stop 测试）；`fatal_error` 两条「基线失败 / 只拿到基线」语义不变（`test_fatal_error…`）。 |
| **U-92** | 满足 | 自动 — 同一轮 2 个通道变化 → 只设一次 quiet：T+5 → T+8 结束（8 轮）、events 2 条（g）。 |
| **U-93** | 满足 | 自动 — 每轮都变 10s 窗 → 10 轮、9 条事件、`stop_reason=='duration'`、`duration_s==10.0`（g）。 |
| **U-94** | 满足 | 自动 — 20s 无变化 `rounds_total==20`（不是 60），头部「有效轮询 20 / 20 轮」。 |
| **U-95** | 满足 | 自动 — 20s 窗 T+10 首次变化后无新变化 → 13 轮、`duration_s==13.0`、changed（g）。 |
| **U-96** | 满足 | 自动 — 早停后不再 poll（同 U-83 断言）；`monitor_again` 回时长表单改 10s 无变化跑满 10 轮、旧 events 不残留（g）。 |
| **U-97** | 满足 | 自动 — 三态均测：20s 无变化→duration；T+10 变→changed；T+9 变→10s 到点 duration。 |

### C. 文案 / 时长与轮数口径（U-98 … U-110）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-98** | 满足 | 自动 — 精确首行：「实时监测结果 · 计划 20 秒 · 实际 20.0 秒 · 到时结束 · 38 通道 · 有效轮询 20 / 20 轮」；两种 stop_text 都断言（`test_stop_text_and_header_are_dynamic`）。 |
| **U-99** | 满足 | 自动 — 20s 结果断言不含「60 秒」/「60 轮」；60s 时才出现「计划 60 秒」（m flow + fast default + g translation）。 |
| **U-100** | 满足 | 自动 — 页脚「没列出的通道在本次监测内没有检测到变化。」、unread issue「⚠ 这些通道本次监测内没读到（没有参与比较）：…」、fatal「基线读取失败：本次监测内没有任何一次成功的 status 读取（…）。」。 |
| **U-101** | 满足 | 自动 — `progress.monitoring` 含 `{window_s}` /「现在去按墙上的开关」/「3 秒无新变化就提前」/「关闭本窗口会取消监测」；flow `description_placeholders.window_s=='20'`。 |
| **U-102** | 满足 | 自动 — `monitor_start.description == progress.monitoring`（m 翻译测试）；无「60 秒」。 |
| **U-103** | 满足 | 自动 — monitor_result / monitor_error 的 monitor_again =「再监测一次…」；monitor_busy 菜单 key = monitor_duration。 |
| **U-104** | 满足 | 自动 — 无变化仍「没有检测到变化」、无分组行；新头模板 + 两个菜单（`test_default_window_20…`）。 |
| **U-105** | 满足 | 自动 — 三份翻译同 key 同占位符（改/增 key 全在），含 `invalid_duration`（m + g；我独立脚本：key 集相等、占位符 0 不一致、strings==en）。 |
| **U-106** | 满足 | 自动 — 新 step `monitor_duration`（title/description/data.duration）与 `options.error.invalid_duration` 三份都有；旧「开始监测（60 秒）」「再监测一次（60 秒）」menu 文案已清。 |
| **U-107** | 满足 | 自动 — `duration_s` 1 位小数（13.0 / 20.0）、`window_s` 整数（`_window_text`）；`rounds_ok/total` 真值；无「60 轮」固定字样。 |
| **U-108** | 满足 | 自动 — 「提前结束（变化后 3 秒无新变化）」vs「到时结束」在 U-84/U-85/U-97 边界下与 stop_reason 一致。 |
| **U-109** | 满足 | 自动 — monitor 说明与 monitor_duration 都有「默认 20 秒」；`10/20/30/60 秒` 只作选项/说明（非结果头写死）。 |
| **U-110** | 满足 | 静态 — 无 `<style`/`--c-`/前端资源；无 http/websocket/webhook；仍只有 HA OptionsFlow step（g static）。 |

### D. 锁 / 只读 / 回归（U-111 … U-120）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-111** | 满足 | 自动 — 整段实际窗口（早停/到点/异常/取消）持 `tuya_coord._io_lock`，finally 释放 + flag 复位（g early_stop flow、cancel；旧 lock 测试适配）。 |
| **U-112** | 满足 | 自动 — 早停后 `async_refresh` 成功恢复（g）；窗口内 waiter 被挡（旧 lock 测试）；KNX 锁已释放（旧测试 assert）。 |
| **U-113** | 满足 | 静态 — `tuya_local.scan_status` 仍 `with self._io_lock`；`self._io_lock = threading.RLock()` 唯一；monitor 复用 scan_status，不新建 TuyaLocal（g static）。 |
| **U-114** | 满足 | 自动 — 38 通道 = 34 light（dp24–27）+ 4 curtain（dp1）、14 cid；来源/去重/过滤测试按新口径适配后通过（mg + m）。 |
| **U-115** | 满足 | 自动 — 基线/有效值/归一化/事件/分组/排序/20×6 上限旧测试适配后全绿（m/mg）。 |
| **U-116** | 满足 | 自动 — `scan_in_progress` 整窗为真；另一 flow scan→scan_busy、monitor→monitor_busy（g 适配）；monitor_again 新窗口。 |
| **U-117** | 满足 | 自动 — 3 秒静默 sleep 中 cancel → CancelledError；flag 复位、`_io_lock` 释放、options 不变（g）；普通 cancel 旧测试适配通过。 |
| **U-118** | 满足 | 自动 — 深只读旧测试适配通过；早停 flow 后 options deep-equal；`duration` 不写 options/options.devices。 |
| **U-119** | 满足 | 静态 — manifest 仍只有 `tinytuya==1.22.0`；无 bemfa/paho；`design-monitor.md`(64) / `design-discovery.md`(59) / `design-scan2.md`(54) 未改（diff name-only 0）。 |
| **U-120** | 满足 | 自动 — 全量 217 passed；§1.4 的 15 条旧 U 已按新口径适配；其余 49 条旧测试仍绿；scan/options 等无回归。 |

## 4. 重点审阅

### 4.1 时长表单 / 默认 / 非法值 / 不持久化
- `MONITOR_WINDOW_OPTIONS = (10,20,30,60)`、`MONITOR_DEFAULT_WINDOW_S = 20.0`、`MONITOR_QUIET_S = 3.0`（`monitor.py:29-31`）；旧 `MONITOR_WINDOW_S` 已删。
- 新 step `monitor_duration`（`config_flow.py:945`）：`SelectSelector(DROPDOWN)` 4 options value "10"/"20"/"30"/"60" + `custom_value=True`；`vol.Required('duration', default=str(window))` + `add_suggested_values_to_schema` → 默认 20、monitor_again 回填上次；`data.duration`「监测时长」。
- 提交 → `int(str(...).strip())` 校验 ∈ OPTIONS → 存 `self._monitor_window_s`（flow 内存，不写 options）→ `async_step_monitor_start()` → SHOW_PROGRESS（`description_placeholders={'window_s': str(window_s)}`，`async_monitor(window_s=...)`）。
- 非法 → 留表单 + `errors.duration=invalid_duration`，不建 task、不改 `_monitor_window_s`、不 scan；非法后表单 default 仍是上次 good。
- 入口守卫：`monitor` 与 `monitor_duration` 每步都重判 tuya 存在 / `scan_in_progress` / 通道数；表单打开后状态变（busy、tuya=None、0 通道）提交时重判（g）。
- `monitor_again`（result/error 菜单）→ 先清 outcome/error/task → 回 `monitor_duration`（`config_flow.py:1083-1087`）；`monitor_busy` 菜单改 `monitor_duration+init`；新 OptionsFlow `_monitor_window_s` 初始 20（`config_flow.py:462`）。

### 4.2 3 秒滚动静默 / 竞速（核心）
- 每轮：`changed_this_round = any(new != last)` → 该轮结束后一次 `quiet_until = time.monotonic() + 3.0`（`monitor.py:422-425`，同轮多通道只设一次）；`end_at = min(deadline, quiet_until)`（`monitor.py:428`）。
- `now >= end_at` → break；`next_tick >= end_at` → `sleep(end_at - now)` 后 break（不再多发一轮，`monitor.py:430-438`）；否则 sleep 到 next_tick 继续 poll（静默期仍每秒 poll）。
- `stop_reason = 'changed' if quiet_until is not None and quiet_until < deadline else 'duration'`（`monitor.py:445-449`）→ quiet 触到 deadline 时是「到时结束」（U-84 边界有断言：20s 窗 T+17 → 20=deadline → duration 20 轮；T+16 → 19<20 → changed 19 轮）。
- t_s clamp 用 `window_s`（`monitor.py:374`）；`duration_s = time.monotonic() - t0` 为实际耗时（慢轮可 >window：13.0 实测、t_s 10.0 clamp）。
- 无变化：`quiet_until=None` → `end_at=deadline` → 跑满（20s → 20 轮）；连续变化：quiet 不断重置但被 deadline 截 → 10s 窗 10 轮 duration。
- loadModules 的 2s 计入窗口（10s 窗 → 8 轮）、t0 在 `_async_monitor_window` 开头（`monitor.py:298`）；`async_monitor` 先拿 tuya lock 再进 window（旧行为不变）。

### 4.3 结果文案 / 轮数口径 / 翻译
- 首行（`monitor.py:562-571`）：`实时监测结果 · 计划 {window_s} 秒 · 实际 {duration_s:.1f} 秒 · {stop_text} · {channels} 通道 · 有效轮询 {ok}/{total} 轮`；`stop_text` 两种；`_window_text` 把 20.0 → '20'。
- 三处「60 秒内」改「本次监测内」：页脚、unread issue、fatal_error（`monitor.py:242,504,650`）；fatal「只拿到基线」不变。
- 旧 menu 文案「开始监测（60 秒）」「再监测一次（60 秒）」清掉；progress / monitor_start.description 用 `{window_s}` + 「3 秒无新变化就提前」；`monitor_duration` 新 step；`invalid_duration` 错误；三份同 key 同占位符（我脚本确认 0 差异）。
- 20s 结果不含「60 秒」/「60 轮」有断言（U-99）；60s 时才出现「计划 60 秒」（合理）。

### 4.4 只读 / 锁 / 并发 / 回归
- 早停/到点/异常/取消：`finally` 释放 `tuya_coord._io_lock` + `scan_in_progress=False`（旧 finally 结构不变）；3 秒静默 sleep 中被 cancel 也释放（g）。
- 早停后 `async_refresh` 恢复轮询、`last_update_success True`；窗口内 waiter 被挡、KNX 锁已释放（旧 lock 测试按 20 轮适配后通过）。
- 38 通道（34 light dp24–27 + 4 curtain dp1）/14 cid / 来源去重 / 基线 / 归一化 / 事件 / 分组 / 排序 / 20×6 上限：旧测试按新口径（60→20、早停轮数）适配后全绿。
- `scan_in_progress` 整窗为真；另一 flow scan→scan_busy / monitor→monitor_busy（g 适配）；`monitor_again` 清旧 outcome/events 后新窗口。
- 只读：options/data/注册表/states/coordinator/poll_index deep-equal；duration 不写 options；无 set_dp/query_knx/control_knx/subdev_query。
- 无 manifest/requirements 改动（仍仅 tinytuya==1.22.0）；旧 design 三份文档未改；无 HTTP/WS/CSS/新 endpoint。

### 4.5 必查三项
1. **同类交互一致性**：`monitor_duration` 沿用既有 OptionsFlow 的 SelectSelector 表单 + `errors` 形式（同 scan 的 SelectSelector 用 custom_value 折衷）；`monitor` 菜单 → 表单 → SHOW_PROGRESS（`monitor_start` step 复用）→ `monitor_result` 的菜单/回退结构与旧一致，`monitor_again` 现在回时长表单（同一 flow 状态）；文案全走 translations 三份。✓
2. **重复实现收敛**：时长常量只在 monitor.py；flow 用 `monitor.MONITOR_WINDOW_OPTIONS/DEFAULT_WINDOW_S`；window_s 只在 `async_monitor` 一处进入；早停 loop 复用原 tick 结构；label/normalize/真值复用旧 helper；没新造解析或第二套 6668。✓
3. **无硬编码设计令牌**：纯 HA 原生 UI，无 CSS/`--c-`/前端资源；无颜色/字号/圆角。唯一硬编码中文是 dropdown 的 `f"{v} 秒"` label（设计表给的 label 就是中文；同 scan 的 label 做法）→ 记 P3。✓

## 5. 缺陷复核与遗留项

### 本轮无 P0/P1/P2
- 桥测 202 基线（旧 185 + 桥栈 fast 15 + 旧测试按新口径适配）+ 15 补测 → 217 passed；未发现新缺陷（与前轮 U-46 已修无关，旧 U-46 用例在本轮 217 内仍通过）。
- 旧 185 到 202：新增 `test_monitor_fast.py` 15；`test_monitor_flow.py` / `test_monitor_gaps.py` 的 60s 数值断言按 §1.4 适配（20 轮 / 早停轮数），语义未弱化（适配后的断言更精确：window_s/stop_reason/duration_s/plan header）。

### 遗留 P3（不阻断）
1. **P3-1 测试数未回填**：`README.md:117,128` 与 `docs/test-report.md:3` 仍写 **202 passed**（实测 217）；`tests/README.md` 的 217 段还是 **unstaged**（MM）。提交前请 `git add -A`（含未跟踪的 `tests/test_monitor_fast_gaps.py`、`docs/test-report-monitor-fast.md`、本验收文档）并把 README/test-report 数字改 217。
2. **P3-2 `git diff --cached --check` 不干净**：`docs/design-monitor-fast.md:45` 行尾有 1 个 trailing space（设计文档，非代码）。建议删掉再提交。
3. **P3-3 dropdown label 硬编码中文**：`config_flow._monitor_duration_schema` 的 `label=f"{v} 秒"` 不进 translations → en 界面也显示「10 秒」；设计给的 label 表就是中文，且与 scan label 做法一致，可接受。
4. **P3-4 上一轮 P3 沿用**：`monitor.py:274,404` 仍 `datetime.now()`（非 HA `dt_util.now()`）；`rounds_ok==1, rounds_failed==0`（60s 内只跑成 1 轮）仍走普通结果而非 error（设计未定义）。本轮未动。
5. **观察**：`t0` 在拿到 `tuya_coord._io_lock` 之后才计（`async_monitor` 先 `async with tuya_lock` 再进 `_async_monitor_window`），若锁正被 20s 轮询占用，从提交到「计划 N 秒」起点会多等锁的时间；与上一轮相同，非本轮引入。

## 6. 未验证（环境级，如实标注）

- 真机 10/20/30/60 秒窗口的实际轮数/抖动；3 秒滚动静默的手感与实际延迟（1s tick → 最迟约 1 秒感知）。
- 真实墙开关按下后 38 通道是否变化；4 个帘 dp1 的 open/close/stop 是否随开关变。
- 早停后 `tuya_coord._io_lock` 立即恢复 20s Tuya 轮询的真实时序（只测了 async_refresh 恢复）；KNX 不受影响的行为只在锁层面断言。
- 取消发生在 3 秒静默期：只在 fake sleep 里验证；HA 前端关闭对话框是否真的 cancel progress task 未实测。
- HA 2026.8.3 前端：`monitor_duration` 时长下拉（含 custom_value 是否露自定义输入）、`{window_s}` 占位符显示、长结果文本（20×6）排版、移动端。
- 真实 `loadModules` 耗时与窗口交互、`scan_status` 真实异常形态、6668 并发、Docker 网络、HACS/hassfest。

## 7. 结论

**通过（P0 = 0，P1 = 0，P2 = 0）。** 56/56 条 U-65…U-120 满足（自动 53 · 静态/代码审 3），关键 12 条全部自动化覆盖；
217 项 pytest 全绿（14.85s）；时长可选 10/20/30/60 默认 20、3 秒滚动静默早停与 deadline 竞速、
结果文案去 60 秒、只读/锁/38 通道/旧 49 条语义均有断言；无 bemfa/paho、无新依赖、未改旧设计、未 commit / 未 push。
遗留 P3 不阻断；§6 未验证项如实保留。
