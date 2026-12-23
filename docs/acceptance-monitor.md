# zsh_bridge HA 集成 · Options「实时监测」按开关找通道 · 最终验收报告

- 验收人：桥验（阶段 4 · 验收）
- 日期：2026-12-23
- 基线：`git 00b7534`（未 commit / 未 push；16 个文件已 staged）
- 契约：用户需求 + `docs/design-monitor.md` §9 的 64 条 U-01…U-64（A16 · B14 · C17 · D9 · E8）
- **结论：通过。P0 = 0，P1 = 0，P2 = 0。** 64 条全部满足（自动断言 58 · 静态/代码审 6：U-27、U-49、U-59、U-60、U-62、U-64）；环境级未验证见 §6。

## 0. 覆盖统计（64 条）

| 证据级别 | 条数 | 说明 |
|---|---:|---|
| 自动化断言（185 项 pytest / hass fixture） | 58 | 本轮新增 36：`test_monitor_flow.py` 18 + `test_monitor_gaps.py` 18；既有 149 全绿 |
| 静态 / 代码审 | 6 | U-27、U-49、U-59、U-60、U-62、U-64 |
| 未验证（64 条范围内） | 0 | 环境级未验证另列 §6 |
| **不通过** | **0** | — |
| **合计** | **64** | |

关键 12 条：U-01、U-05、U-17、U-19、U-21、U-32、U-34、U-37、U-44、U-45、U-48、U-51 —— 全部自动化覆盖且通过。

## 1. 复核命令与实测输出

```text
$ /tmp/ha_test_venv/bin/python -m pytest -q tests
185 passed in 12.31s
EXIT=0
$ /tmp/ha_test_venv/bin/python -m pytest --collect-only -q tests | tail -1
185 tests collected in 0.36s
$ /tmp/ha_test_venv/bin/python -m pytest --collect-only -q tests/test_monitor_flow.py tests/test_monitor_gaps.py | tail -1
36 tests collected in 0.17s
$ grep -c '^- \[ \] \*\*U-' docs/design-monitor.md
64
$ git diff --cached --shortstat
16 files changed, 3098 insertions(+), 22 deletions(-)
$ git diff --cached --check      # 无输出 / exit 0
$ git log --oneline -1
00b7534 README: 分清已验证与仍未验证项
$ grep -rniE 'bemfa|paho|小爱|米家|巴法云' custom_components/zsh_bridge | wc -l
0
```

桥验另做的独立核对（一次性脚本 / 读码，不入库）：
- 独立跑 `monitor.channels_from_devices(devices_45())` → `38 channels / 14 cids`，kind `{'light':34,'curtain':4}`，dp 分布 `24:10 25:10 26:8 27:6 1:4`，key 唯一 38。
- 三份翻译扁平化比对：zh / en 对 strings.json 无缺键无多键；25 个 monitor 相关 key 占位符 0 不一致；`strings.json == en.json`。
- 重跑 U-46 修后用例 + 关键条目的 6 个用例 → `6 passed in 0.66s`。
- 读 diff：新增 `monitor.py`（587 行）、`config_flow.py` +175 行（monitor steps）、三份翻译、README、tests；`design-discovery.md` / `design-scan2.md` 未被改。

## 2. 用户需求逐项核对

| 用户要求 | 结果 | 证据 |
|---|---|---|
| Options 里加「实时监测」入口，可反复跑 | 满足 | U-01/U-02/U-09：init 菜单第 4 项 → 说明 → 开始 → 结果 → monitor_again / init |
| 60 秒内每秒轮询 Zigbee 灯 dp24–27 + curtain dp1 | 满足 | U-17/U-19/U-41：38 通道 14 cid，60 轮、每轮 1 次 scan_status(14 cid) |
| 按墙开关后列出有反应的通道 | 满足 | U-35/U-36/U-37：cid·dp、开→关、@T+Ns、次数、首次、设备名+aid；按 cid 分组排序 |
| 38 通道 = 34 light + 4 curtain；其它 dp 忽略 | 满足 | U-17/U-18/U-19/U-29：独立复核 38/14；其它 dp / AC cid 不产生事件 |
| 只读：不改 options.devices / 设备 / 轮询参数 | 满足 | U-26/U-54：options/data/注册表/states/coordinator/poll_index deep-equal |
| 不配网、不扫 KNX、不加设备 | 满足 | U-20/U-55：无 subdev_query / query_knx / control_knx / set_dp；只有 scan_status + 1 次 loadModules |
| 无 bemfa/paho、无新依赖 | 满足 | U-27：manifest 仍 `tinytuya==1.22.0`，grep 0，无新 import |
| 未 commit / 未 push | 满足 | HEAD 仍 `00b7534`；16 文件全部 staged，工作区无 unstaged |
| 未验证项如实标注 | 满足 | U-64：design §7 + README「未验证」已写 60s 实测/锁推迟/前端排版；本报告 §6 |

## 3. 64 条逐条验收

### A. 入口 / 流程 / 状态（U-01 … U-16）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-01** | 满足 | 自动 — `test_options_flow._open_options` 与 `test_monitor_flow.test_flow_monitor_menu_to_result_and_again`：init 菜单先为 params/devices/scan/**monitor**/yaml/close，恰 6 项；zh 标签「实时监测（按开关找通道）」、en 有对应文案。 |
| **U-02** | 满足 | 自动＋代码审 — flow 测试点 monitor → MENU `monitor`；`config_flow.async_step_monitor`（899-919）只 `async_show_menu`，不建 task、不调 scan_status。 |
| **U-03** | 满足 | 自动 — flow 测试 `description_placeholders == {channels:'38', light_channels:'34', curtain_channels:'4'}`；`test_monitor_translations_…` 断言含「去按墙上的开关」「只读」「不会逐秒刷表」「60 秒结束后一次显示」。 |
| **U-04** | 满足 | 自动 — monitor 菜单 `['monitor_start','init']`；zh「开始监测（60 秒）」「返回 Options 菜单」；MENU 无输入表单。 |
| **U-05** | 满足 | 自动 — SHOW_PROGRESS：`step_id='monitor_start'`、`progress_action='monitoring'`、`progress_task` 非空；`options.progress.monitoring` 含「现在去按墙上的开关」「关闭本窗口会取消监测」。 |
| **U-06** | 满足 | 自动 — progress done → `monitor_result`，菜单恰 `['monitor_again','init']`（flow 测试）。 |
| **U-07** | 满足 | 自动＋代码审 — 表头「实时监测结果 · 60 秒 · 38 通道」「有效轮询 60 / 60 轮」有断言；`开始 HH:MM:SS · 结束 HH:MM:SS` 由 `monitor.py:505-508` 生成（未单独断言，见 P3-3）。 |
| **U-08** | 满足 | 自动 — 无变化正文「没有检测到变化」，无分组行，仍显示统计与两个菜单（`test_render_result_no_change…` + flow 测试）。 |
| **U-09** | 满足 | 自动 — `monitor_again` 起新 task（`task2 is not task1`）、旧 outcome 清空；`init` 回 init 菜单。 |
| **U-10** | 满足 | 自动＋静态 — 结果只在 `async_block_till_done` 后一次给；progress 文案固定无计时/百分比；静态断言无 http/websocket。 |
| **U-11** | 满足 | 自动 — `scan_in_progress` 真 → `monitor_busy`（菜单 monitor_start/init），不排队、不新起 task、无 scan_status（m + g 互斥测试）。 |
| **U-12** | 满足 | 自动 — `runtime.tuya is None` → `monitor_no_tuya`（菜单仅 init），不调 loadModules / scan_status；zh 文案含 GW_DEV / localKey。 |
| **U-13** | 满足 | 自动 — 0 通道 → `monitor_no_channels`（菜单仅 init），不调 scan_status / loadModules；文案指向「扫描网关设备」。 |
| **U-14** | 满足 | 自动 — 全失败 → `monitor_error`，error 含「基线读取失败」，菜单 monitor_again/init；title 走翻译「实时监测失败」。 |
| **U-15** | 满足 | 自动 — result/error 有 monitor_again+init，busy 有 monitor_start+init，no_tuya/no_channels 有 init，各自 `menu_options` 断言。 |
| **U-16** | 满足 | 自动 — 既有 149 项测试全绿；params/devices/scan/yaml 用例未受影响（旧 init 菜单断言同步为 6 项）。 |

### B. 通道 / 来源 / 标签（U-17 … U-30）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-17** | 满足 | 自动 — `channels_from_devices(devices_45())` → 38 = 34 light + 4 curtain；我独立复核：dp 分布 24×10 / 25×10 / 26×8 / 27×6 / 1×4，state_dp 优先、空则 dp。 |
| **U-18** | 满足 | 自动 — 无 cid 的 KNX、非 light/curtain、灯其它 dp、帘 dp2/3 均排除；`(kind,cid,dp)` 去重保留首条（g state_dp/dedupe 测试）。 |
| **U-19** | 满足 | 自动 — 14 cid；60 轮每轮恰 1 次 `scan_status(14 cid, deadline=窗口 deadline)`；其它 dp（1/10、AC 的 dps）忽略（g other_dps 测试）。 |
| **U-20** | 满足 | 自动 — `tuya.online_calls == 0`（不调 subdev_query）；通道只来自 options.devices 的 34 light + 4 curtain。 |
| **U-21** | 满足 | 自动 — 标签来自 loadModules，分布 24 四路 / 6 三路 / 4 二路 / 4 开合帘；组标题「四路复合开关 cid · light」「开合帘电机 cid · curtain」（g curtain 测试）。 |
| **U-22** | 满足 | 自动 — loadModules 恰 1 次、包在 knx_lock + executor；失败不阻断：type_label=None 回退设备名 + issue 行（m loadModules failure + g knx_lock 测试）。 |
| **U-23** | 满足 | 自动 — 标签只用 type 短名 + cid；g 测试断言 type_label Counter 只有四个类型名，无房间/KNX 名。 |
| **U-24** | 满足 | 自动 — 改名后结果行「设备：客厅主灯（light_cid_24）」（g renamed 测试）。 |
| **U-25** | 满足 | 自动 — no_tuya / no_channels 分支不调 loadModules、不调 scan_status（g）。 |
| **U-26** | 满足 | 自动 — 深只读：options/data、实体与设备注册表、states、coordinator data、poll_index 全 deep-equal；无 set_dp（g deep read-only 测试）。 |
| **U-27** | 满足 | 静态 — manifest requirements 仍仅 `tinytuya==1.22.0`；无 paho/bemfa；无 CSS/前端资源；monitor 只 import 标准库 + HA + 本包。 |
| **U-28** | 满足 | 自动 — 窗口内清空调用方设备表，本次 38 通道 / 14 cid 不变；下次 `channels_from_devices` 为 0（g frozen 测试）。 |
| **U-29** | 满足 | 自动 — 38 个唯一 key；34 light（26 旧 + 8 新）+ 4 curtain 全覆盖；无其它通道、每个只出现一次。 |
| **U-30** | 满足 | 自动 — 组标题 `type_label cid · light|curtain`；curtain 的 dp1 仍按 curtain 归一化，不当 light。 |

### C. 基线 / 变化判定 / 结果（U-31 … U-47）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-31** | 满足 | 自动 — `deadline == started_at + 60.0`；t_s 夹在 [0,60]；tick 测试断言每轮开始 < deadline。 |
| **U-32** | 满足 | 自动 — 每通道第一笔有效读数为基线、不产生事件；迟到基线进 baseline_missing 并出 issue；全窗未读到进 unread_channels issue（g late baseline）。 |
| **U-33** | 满足 | 自动 — None/缺 key → 跳过保留上次值，不是「关」（部分轮）；False/0 是合法「关」。 |
| **U-34** | 满足 | 自动 — light truthy→开/关；curtain 小写；True 与 1 归一化相等不算变化（g missing_none…）。 |
| **U-35** | 满足 | 自动 — 每次转移一条 `{t_s,before,after}`；count/first/last/顺序；开→关→开 2 条不合并。 |
| **U-36** | 满足 | 自动 — 行含 dp、序列 `旧→新 @T+Ns`、`｜N 次｜首次 T+Ns｜设备：name（aid）`（g render_group 测试）。 |
| **U-37** | 满足 | 自动 — 组序 = 最早变化时间升序、并列按 cid；组内 dp 数值升序（g render_group_tie 测试）。 |
| **U-38** | 满足 | 自动 — 只列有变化的通道；顶部「{changed_channels} 个通道有反应（共 {change_count} 次变化）」与明细一致。 |
| **U-39** | 满足 | 自动 — 多事件序列、2 次、首次 T+Ns 断言（happy path + curtain 测试）。 |
| **U-40** | 满足 | 自动 — 无变化：没有检测到变化、无分组、仍有统计与 monitor_again/init、不进 monitor_error。 |
| **U-41** | 满足 | 自动 — 1.0s tick 网格；2.5s 慢轮 → 18 轮、sleeps 全 1.0、开始间隔 ≥3.5s 不补打；rounds_total ≤60。 |
| **U-42** | 满足 | 自动 — rounds_ok 含 partial 轮；rounds_ok + rounds_failed = rounds_total；`有效轮询 {ok}/{total}` 同数（happy/partial/all-fail 测试）。 |
| **U-43** | 满足 | 自动 — scan_status 与 loadModules 都在 executor 线程（非主线程），event loop 不直接调 tinytuya（g knx_lock…threads 测试）。 |
| **U-44** | 满足 | 自动 — 缺 cid / 值缺 → 该轮 partial、该通道跳过、不记变化不当关、出「部分轮询失败 60 轮…」issue（g missing/partial 测试）。 |
| **U-45** | 满足 | 自动 — 60 秒内 0 次有效读数 → monitor_error「基线读取失败」，不出 monitor_result（m flow error 测试）。 |
| **U-46** | 满足 | 自动 — 只有基线→ monitor_error「只拿到基线」；修复后 2 轮有效 + 58 轮全失败 → monitor_result + issue 行（test_monitor_partial_failed_rounds… 转绿，见 §5）。 |
| **U-47** | 满足 | 自动 — 25 通道 → 只列 20、5 个未列提示；8 事件 → 只列 6、另有 2 次；顶部总数仍真实（test_render_result_truncates…）。 |

### D. 锁 / 并发 / 取消（U-48 … U-56）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-48** | 满足 | 自动 — 整窗 `tuya_coord._io_lock.locked() is True`，waiter 被挡；knx_lock 在 loadModules 后已释放；窗口后 coordinator refresh 恢复。 |
| **U-49** | 满足 | 静态 — `tuya_local.scan_status` 内仍 `with self._io_lock`；`self._io_lock = threading.RLock()` 全文件恰 1 处；monitor 复用同一 scan_status、不新建 TuyaLocal。 |
| **U-50** | 满足 | 自动 — 正常/异常/取消都在 finally 释放锁 + `scan_in_progress=False`；结束后 `async_refresh` 成功恢复。 |
| **U-51** | 满足 | 自动 — 手动 cancel task → flag False、`_io_lock.locked()` False、options 不变、无残留 task（m cancel 测试）。 |
| **U-52** | 满足 | 自动 — monitor 全窗 flag 真：另一 flow scan→scan_busy、monitor→monitor_busy、monitor_start→monitor_busy；同 flow 再进 → 同一 task 对象。 |
| **U-53** | 满足 | 自动 — 持锁期间实体 state 不变且 != unavailable、last_update_success True；窗口后轮询恢复。 |
| **U-54** | 满足 | 自动 — `entry.options` / `entry.data` / poll interval / options.devices 全程 deep-equal 原样。 |
| **U-55** | 满足 | 自动 — 只调 `load_modules_detailed` 与 `scan_status`；无 subdev_query / query_knx / control_knx / set_dp（计数断言）。 |
| **U-56** | 满足 | 自动 — 正常结束 `_monitor_task is None`（baseline-only flow 断言）；monitor_again 是新 task；连续多次不累积旧 outcome。 |

### E. 文案 / 翻译 / 文档（U-57 … U-64）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-57** | 满足 | 自动 — `test_monitor_translations_three_files_same_keys_and_placeholders` 通过；我另用脚本比三文件：同 key、25 个 monitor 相关 key、占位符 0 不一致。 |
| **U-58** | 满足 | 自动 — 翻译测试断言说明页 3 占位符/关键词、progress、menu 文案、no_tuya/no_channels/busy 文案；issues 6 种与结果正文字符串在实现/测试中出现。 |
| **U-59** | 满足 | 静态 — 无 `<style` / `--c-`、无前端资源；全用 HA 原生 menu/progress + translations（静态契约测试）。 |
| **U-60** | 满足 | 静态 — `git diff --cached --name-only` 无 design-discovery / design-scan2；计数仍 59 S / 54 T / 64 U。 |
| **U-61** | 满足 | 自动 — 既有 149 项测试全绿（scan / scan_select / scan_result / options / discovery 等）；仅 init 菜单断言 +1 项同步。 |
| **U-62** | 满足 | 静态 — 无 http/websocket/webhook、无 http.py（静态测试）。 |
| **U-63** | 满足 | 自动 — 展示上限 20 通道 × 6 事件 + issues，均有截断提示（同 U-47）。 |
| **U-64** | 满足 | 静态 — `docs/design-monitor.md` §7「未验证」在；README 已加 true 未验证项（60s 实测/墙开关/锁推迟/前端排版）。 |

## 4. 重点审阅

### 4.1 通道 / 来源 / 标签
- `channels_from_devices`（`monitor.py:135-167`）只看 `options.devices`：`cid` 必填、type ∈ light/curtain；dp 用 `state_dp or dp`，light 只收 24–27、curtain 只收 dp1；`(kind,cid,dp)` 去重；排序 light 前（cid, int(dp)）curtain 后。45 台 → 38 通道 / 14 cid（独立复核）。
- 不调 subdev_query、不用 scan 的 addable 候选：`tuya.online_calls == 0` 有断言。通道快照在 `async_step_monitor_start` 里 `[dict(d) for d in devices]`（`config_flow.py:968`）冻结，窗口内改设备表不影响本次（U-28 测试）。
- type label 复用 `discovery.is_zigbee_module / cid_from_name / classify_type / type_short_label`（`monitor.py:199-217`），从 1 次 `load_modules_detailed` 取；失败不阻断 → `type_label=None` + `channel_label` 回退设备名 + issue 行；不猜房间。
- 归一化 light 用既有 `coordinator.truthy`，curtain `strip().lower()`；`None`/缺 key 跳过保留上值，`False`/`0` 合法。

### 4.2 60 秒窗口 / 节拍 / 基线 / 事件
- `MONITOR_WINDOW_S=60.0`、`MONITOR_INTERVAL_S=1.0`、上限 20/6（`monitor.py:27-30`）；`t0` → `deadline=t0+60`，loadModules、基线、轮询都在窗口内（`monitor.py:274-276`）。
- tick：`next_tick=t0+1`；每轮结束若 `now >= deadline` 停；若 `next_tick <= now` 则 `next_tick = now + 1`（跳过不补）；sleep 后 `next_tick += 1`（`monitor.py:390-402`）。2.5s 慢轮 → 18 轮、sleep 全 1.0s 有断言。
- `t_s` 夹在 `[0,60]` 并 round 1 位；基线 = 每通道第一笔有效值（可为后续轮），不记事件；晚到基线 → baseline_missing issue；全窗没读到 → unread_channels issue；`rounds_ok + rounds_failed == rounds_total`（partial 轮算 ok）。
- 每次转移 `ChangeEvent(t_s, before, after)`；来回变记 2 条；`ChangedChannel.count/first_s/last_s` 从 events 派生。
- 结果：按 cid 分组（组序最早变化 / cid；组内 dp 升序）、上限 20/6 带「…另有」与 ⚠ 行、顶部总数为真实值；无变化用 `没有检测到变化`；`monitor.py:449-457` 是 U-46 的补 issue 分支。

### 4.3 锁 / 并发 / 取消 / 错误边界
- `async_monitor` 用 `async with tuya_lock` 整窗持有 `runtime.tuya_coord._io_lock`（`monitor.py:249-268`）；只有 loadModules 那一次短暂拿 `runtime.knx._io_lock`（`monitor.py:294-300`）。同窗不新建 TuyaLocal（复用 `tuya.scan_status` 内的 `TuyaLocal._io_lock`）。
- `scan_in_progress` 复用 scan 的旗标：start 前置真，`finally` 复位；monitor 期间别的 flow scan→scan_busy / monitor→monitor_busy（g 行为测试）；同 flow 重复 start 返回同一 task。
- `_monitor_task` 完成置 None；`monitor_again` 清 outcome/error → 新 task；cancel 后 flag/锁复位、options 不变（m cancel 测试）。
- 错误态：无 tuya → monitor_no_tuya；0 通道 → monitor_no_channels；0 轮有效 → 基线读取失败；1 轮有效且随后失败 → 只拿到基线；`rounds_ok>=2` 且有失败轮 / partial → 结果 + issues。

### 4.4 只读 / 依赖 / 兼容
- 只调 `gateway.load_modules_detailed`（1 次）与 `tuya.scan_status`；无 `set_dp` / `query_knx` / `control_knx` / `subdev_query`（计数断言 + deep-equal）。
- `manifest.json` 仍 `requirements: ["tinytuya==1.22.0"]`；无 paho/bemfa；无 HTTP endpoint/WebSocket/webhook/http.py（静态测试）。
- 旧 149 测试全绿；仅 `init` 菜单 + monitor 的断言同步 + 1 条 HEAD 已过期的 README 断言修正（见 §5）。

### 4.5 必查三项
1. **同类交互一致性**：monitor 走既有 scan 的同一套 HA 原生套路——`async_show_menu` → `async_show_progress(step_id=..., progress_action=..., progress_task=...)` → `async_show_progress_done(next_step_id=...)`；结果/错误/忙/无凭据都是 `async_show_menu` 菜单且文案全走 translations（三份同 key/占位符）。与 scan 的 task 重入、completed-task 判定、`scan_in_progress` 互斥、finally 复位同构。✓
2. **重复实现收敛**：type label 复用 `discovery` 的 4 个 helper，loadModules/scan_status 解析复用 `_normalize_load_modules` / `_normalize_scan_result`，truthy 复用 `coordinator.truthy`；没有第二套 6668/解析。`channel_label` / `_group_title` 是 monitor 专用展示（DataClass 形状），未复制 scan 的 candidate 逻辑。✓
3. **无硬编码设计令牌**：纯 HA 原生 UI（menu/progress），无 CSS/`--c-`/自定义前端资源；颜色/字号/圆角都没有。结果正文与 issue 文本由 `monitor.render_result` 生成（设计 §5.4 规定）；step 级文案全走 JSON。✓

### 4.6 diff 范围（16 files / +3098 −22）
- 新增 `monitor.py` 587 行；`config_flow.py` +175（`_monitor_*` 步、init 菜单 1 行）；三份 translations +54 行；`README.md` 加 monitor 说明；docs 新增 design/test-report；tests 新增 2 文件；旧测试只动 init 菜单断言 + `test_contract_static` 过期 README 断言。
- 无 `design-discovery.md` / `design-scan2.md` 改动；无 manifest/hacs.json 改动；无新依赖。

## 5. 缺陷复核与遗留项

### U-46（P2）已修并复验通过
- 首轮：`test_monitor_partial_failed_rounds_after_valid_must_issue` 失败（2 轮有效 + 58 轮全失败 → `out.issues == []`）。
- 修复：`monitor.py:449-457` 新增分支 `if rounds_failed and rounds_ok >= 2:` → 追加「⚠ 部分轮询失败：{rounds_failed} / {rounds_total} 轮没有读到任何有效通道；这些轮次已跳过，不当成「关」。」并仍返回 monitor_result（不进 error）。
- 复跑：该用例通过；全量 185 passed（12.31s）。无新 P0/P1/P2。

### 遗留 P3（不阻断）
1. **P3-1 测试数文档未回填**：`README.md:111`（`tests/ ... 167 项`）与 `README.md:122`（`# 167 passed`）、`docs/test-report.md:3`（`167 passed`）、`tests/README.md:11`（`1 failed, 184 passed ... 待桥栈修`）都停在补测/修复前。当前实测 **185 passed**；建议提交前把这几处数字改成 185。
2. **P3-2 阶段 3 报告无修后补记**：`docs/test-report-monitor.md` 仍是「1 failed, 184 passed / P2 待修」的原始留证，未加一行「U-46 修后复验 185 passed」；可接受（原样留证），但可补。
3. **P3-3 时间用 `datetime.now()`（`monitor.py:274,404`）而不是 HA 的 `homeassistant.util.dt.now()`**：若 HA Docker 容器系统 TZ 与 HA 配置时区不一致，结果里的「开始/结束 HH:MM:SS」可能与 HA 本地时间偏差；本仓库其它模块未用 dt_util。设计说 HA 本地时区，建议改 `dt_util.now()`（只是显示，不阻断）。
4. **P3-4 未定义边界**：若 60 秒内只跑成 1 轮有效且之后没有任何失败轮（`rounds_ok==1, rounds_failed==0`，例如网关极慢），`fatal_error` 返回空 → 走普通结果「有效轮询 1 / 1 轮」而不是 error。设计只规定 0 轮有效 / 之后全失败，未规定此边界。
5. **P3-5 上一轮遗留**：同 cid warning 计数块仍重复（上一轮 P3，本轮未动）。
6. **观察**：`开始/结束` 只有代码审（无直接断言，U-07）；结果正文与 issue 文本是在 `monitor.py` 里拼的中文（设计 §5.4 指定），en 界面下也会显示中文——按设计接受。

## 6. 未验证（环境级，如实标注）

- 真机 60 秒窗口：每秒 1 轮的实际轮数/抖动、tick 慢轮、deadline 到点表现（本轮只有假时钟 / fake scan_status）。
- 真实墙开关按下后 38 通道（灯 dp24–27 / 帘 dp1）是否真有变化；4 个帘的 open/close/stop 是否随开关变。
- `tuya_coord._io_lock` 整窗独占期间 20s Tuya 轮询 / 控制被推迟的实际表现（只测了锁被占、waiter 被挡、结束后 refresh 恢复）。
- 连续 60 次 `scan_status(14 cid)` 对 6668 网关的压力 / 掉线；`loadModules` 真机耗时与字段。
- HA 2026.8.3 前端 60 秒 progress 观感、长结果文本（20 通道 × 6 事件）的换行/排版、移动端。
- 用户关闭对话框时 HA 是否真的 cancel progress task（测试是手动 `task.cancel()`）；真实浏览器多窗口 / 多 flow。
- Docker 网络、HACS/hassfest 真机校验、真实 HA 时区 vs 容器 TZ 是否一致（见 P3-3）。

## 7. 结论

**通过（P0 = 0，P1 = 0，P2 = 0）。** 64/64 条满足（自动 58 · 静态/代码审 6），关键 12 条全部自动化覆盖；
185 项 pytest 全绿（12.31s）；U-46 已修并复验通过；38 通道 / 14 cid、每轮 1 次 scan_status、只读、
锁 / 互斥 / 取消、文案均有断言；无 bemfa/paho、无新依赖、未改旧设计、未 commit / 未 push。
遗留 P3 不阻断；§6 未验证项如实保留。
