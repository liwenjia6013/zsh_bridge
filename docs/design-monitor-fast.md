# zsh_bridge HA 集成 · 实时监测「更快看到结果」：时长可选 + 变化后提前结束 · 设计 v1

> 阶段 1 设计交付 · 2026-12-24 · 桥设（UI 设计）
> 基线：`custom_components/zsh_bridge` @ `c96908a`（`monitor.py` 587 行 / `config_flow.py` 的 monitor 段；`docs/design-monitor.md` 64 条 U 已验收）
> 本轮只新增本文档：不改代码 / config / secrets，不 commit / push。阶段 2 由桥栈按本文实现。
> 本文是 `docs/design-monitor.md` 的**增量替换**（只改「时长 + 提前结束」相关的口径），旧文档文本不动。

---

## 0. 一句话方案

把「实时监测」从**固定 60 秒**改成 **可选时长 + 变化即提前结束**：

1. **选时长**：说明页 → `monitor_duration` 表单，`10 / 20 / 30 / 60` 秒，**默认 20 秒**（下拉 `SelectSelector`）。
2. **有变化 → 再等 3 秒就结束**：任一轮检测到**任意通道变化** → 进入 3 秒静默窗（`quiet_until = now + 3s`）；3 秒内没有新变化 → **提前结束**、马上出结果。**3 秒内又有变化 → 3 秒重新计时**（滚动），直到到所选时长上限。
3. **没变化 → 跑满所选时长**。
4. 其它全部不变：只读、**38 通道**（34 light dp24–27 + 4 curtain dp1）、每秒 1 次 `scan_status`、整窗原 `runtime.tuya_coord._io_lock`、无新依赖、无 options 写入。

结果文案不再写死「60 秒 / 60 轮」：改成 **`计划 {window_s} 秒 · 实际 {duration_s:.1f} 秒 · {提前结束|到时结束}`** + 真实的 `有效轮询 {rounds_ok} / {rounds_total} 轮`。

---

## 1. 背景 / 关系 / 不变项

### 1.1 为什么改（用户原话）

> 「为什么是 60 秒，能不能短一点，我想按了很快看到效果」

- 站到开关旁边按，60 秒太长。
- Chief 已向用户确认方案：**时长可选 10 / 20 / 30 / 60 秒，默认 20 秒；一旦检测到任意变化，再观察 3 秒就提前结束；无变化才跑满所选时长**。

### 1.2 本设计改什么

- `Options → 实时监测` 的说明后增加**时长选择表单** `monitor_duration`（默认 20 秒）→ 提交后才开始。
- `monitor.async_monitor(..., window_s=...)`：**用所选时长代替 60.0 常量**；引入 **3 秒静默**提前结束。
- `MonitorOutcome` 加 `window_s` / `stop_reason` / `quiet_s`（或 `early_stopped`）；`duration_s` 表示**实际**用时。
- `render_result` / `fatal_error` / issues / 菜单文案去掉写死的「60 秒 / 60 轮」，改用实际的 `window_s` / `duration_s` / `rounds_*`。
- 菜单 label 去掉 `（60 秒）`：`再监测一次…`、`选择时长并开始…` 等。
- 三份翻译：新增 `monitor_duration` step（`data.duration` / `errors.invalid_duration`）并改若干旧文案。

### 1.3 不变（继续沿 `docs/design-monitor.md`）

- **只读**：不写 `options.devices` / `options` / `entry.data`；不改设备 / 轮询参数 / coordinator state / `_poll_index`；不调 `set_dp`、`query_knx`、`control_knx`。
- **38 通道**：只从当前 `options.devices` 取已添加的 **34 light（dp24–27）+ 4 curtain（dp1）**（14 个 cid）；其它 dp 忽略；不调 `subdev_query`。
- 每秒 1 次 `tuya.scan_status(cids, deadline=...)`；`loadModules` type label 只 1 次（不重试、失败回退设备名）；基线=每通道第一笔有效值；缺值不当「关」。
- **锁**：整段窗口持 `runtime.tuya_coord._io_lock`；每轮 `TuyaLocal._io_lock`；`scan_in_progress` 互斥；`finally` 释放。
- 分组 / 排序 / 展示上限（20 通道 × 6 事件）/ 无变化文案 / 基线失败与全失败判定 / `monitor_busy` / `monitor_no_tuya` / `monitor_no_channels` 全部不变。
- 无新依赖、无前端资源、无新 endpoint。

### 1.4 被本文更新口径的旧 U 条（15 条；其余 49 条语义不变）

| 旧条 | 旧说法（要改的点） | 新条 |
|---|---|---|
| U-03 | 说明页含固定「60 秒」 | **U-76** |
| U-04 | 菜单项 `monitor_start`（`开始监测（60 秒）`） | **U-66** |
| U-05 | 点开始直接 SHOW_PROGRESS；progress 60 秒 | **U-68 / U-101** |
| U-06 | 结果菜单 `再监测一次（60 秒）` | **U-103** |
| U-07 | 结果顶部含 `60 秒` | **U-98** |
| U-09 | `monitor_again` → 新 60 秒 | **U-70** |
| U-10 | 结果在 60 秒后一次显示 | **U-82 / U-84**（结束时点=所选时长或提前） |
| U-15 | `monitor_busy` 菜单是 monitor_start | **U-71** |
| U-31 | `deadline = t0 + 60.0` | **U-78** |
| U-32 | 「60 秒内」没有有效读数 | **U-100** |
| U-41 | `rounds_total ≤ 60` | **U-88** |
| U-45 | 「60 秒内 0 次有效读数」 | **U-100** |
| U-48 | 「60 秒窗口」整段持锁 | **U-111** |
| U-56 | 「60 秒后正常结束」 | **U-111** |
| U-58 | 文案含「60 秒后一次显示」 | **U-101 / U-105** |

- 其余旧 U（U-01、U-02、U-08、U-11~U-14、U-16~U-30、U-33~U-40、U-42~U-44、U-46、U-47、U-49~U-55、U-57、U-59~U-64）**语义继续有效**：只是把「60 秒」换成 `window_s` / `duration_s` 的所指。若旧条文字仍写死 60 秒，以本文的「动态口径」为准。
- 旧 64 条文本**不改**（`docs/design-monitor.md` 保持原样）；验收/实现以本文新 U 条为准。

---

## 2. 交互与状态机（在哪一步选）

### 2.1 新流程

```
init（Options 首页）
  └─ monitor（说明菜单）
        ├─ monitor_duration（新：时长表单）  ← 入口，放第一项
        │      └─ 提交 duration = 10/20/30/60（默认 20）
        │             └─ monitor_start（SHOW_PROGRESS · monitoring · progress_task）
        │                    └─ monitor_result（结果菜单：monitor_again / init）
        └─ init（返回 Options 菜单）

result / error
  ├─ monitor_again → monitor_duration（默认回填「上一次选的时长」）→ 新的窗口
  └─ init → Options 首页

其它出口（不变）：
  monitor_busy / monitor_no_tuya / monitor_no_channels / monitor_error
  monitor_busy 的菜单改为：monitor_duration（重选时长）+ init
```

- **`monitor` 说明页仍是菜单**（不直接开始）：`menu_options = ["monitor_duration", "init"]`，**不再给 `monitor_start` 菜单项**。
  - 菜单文案：`monitor_duration` → **`选择时长并开始…`**；`init` → `返回 Options 菜单`。
  - 说明页的 3 个计数占位符（`{channels}` / `{light_channels}` / `{curtain_channels}`）保留（真机 38 / 34 / 4）。
- **`monitor_duration`**：新的 **表单** step（`async_show_form(step_id="monitor_duration", data_schema=...)`）。
  - 字段恰 1 个：`duration`。
  - `SelectSelector(SelectSelectorConfig(options=[...4 项...], mode=SelectSelectorMode.DROPDOWN))`。
  - options：value / label：

    | value | label |
    |---|---|
    | `"10"` | `10 秒` |
    | `"20"` | `20 秒` |
    | `"30"` | `30 秒` |
    | `"60"` | `60 秒` |

  - **默认 `"20"`**：`vol.Required("duration", default="20")`；`monitor_again` 回填上次选的（`add_suggested_values_to_schema`，首次仍 `"20"`）。
  - `data.duration` label：`监测时长`。
  - 提交 → `d = int(str(value))`，校验 ∈ {10,20,30,60} → 存到 **flow 实例字段 `self._monitor_window_s`**（只存在 flow 内存，**不写 options**）→ 调用 `async_step_monitor_start` 起 task、进 SHOW_PROGRESS。
  - 无效值 → `errors={"duration": "invalid_duration"}`；文案 `监测时长只能是 10 / 20 / 30 / 60 秒。`；**不**起 task。
- **`monitor_start`**：机制不变（task + `async_show_progress(step_id="monitor_start", progress_action="monitoring", progress_task=task)`），但 **window 用 `self._monitor_window_s`**（默认 20）传给 `monitor.async_monitor(..., window_s=...)`。
  - progress 与 `options.step.monitor_start.description` 的 `{window_s}` 占位符由 `description_placeholders={"window_s": str(self._monitor_window_s)}` 带入。
- **`monitor_again`**（结果 / 错误菜单）：先清上次 outcome/error/task，但**保留** `_monitor_window_s`，`return await self.async_step_monitor_duration()` → 时长表单 default=上次所选（不是直接开始）。
- **`monitor_busy`**：`menu_options=["monitor_duration","init"]`；文案仍 `同一集成的另一个扫描或实时监测还没结束，请等它完成后再试。`
- `monitor_no_tuya` / `monitor_no_channels` 不变（只有 `init`）。
- 说明页/表单打开时**不创建 task**；只有 `monitor_duration` 提交后才开始。
- **不持久化**：时长只在本次 OptionsFlow 内存；关掉再进 Options → 默认 20。

### 2.2 `monitor_duration` 表单说明文案（zh-Hans）

- title：`选择监测时长`
- description：

```
选择这次监测的时长（10 / 20 / 30 / 60 秒，默认 20 秒）。
到所选时长就结束；如果中途检测到任意通道变化，从那次变化起「3 秒内没有新变化」就提前结束并马上显示结果。
3 秒内又有变化 → 3 秒重新计时。
```

- `errors.invalid_duration` → `监测时长只能是 10 / 20 / 30 / 60 秒。`

### 2.3 `monitor` 说明页 description（改，去掉固定 60 秒）

```
每 1 秒读一次网关 Zigbee 的 {channels} 个已知通道：
· 灯通道 {light_channels} 个：dp24–27
· 开合帘电机 {curtain_channels} 个：dp1

点「选择时长并开始…」选监测时长（10 / 20 / 30 / 60 秒，默认 20 秒），然后去按墙上的开关（按一下再按回来也可以）。
· 有通道变化：之后 3 秒内没有新变化就提前结束，马上给结果。
· 一直没有变化：跑满所选时长再给结果。

只读：不改设备表、不改轮询参数。监测期间 Tuya 轮询 / 控制会被推迟最多约所选的秒数（KNX 不受影响）。
HA 的进度框只显示固定文字，不会逐秒刷表；结果在结束后一次显示。
```

- `menu_options.monitor_duration` → `选择时长并开始…`；`menu_options.init` → `返回 Options 菜单`。
- 不再有 `menu_options.monitor_start`（旧的 `开始监测（60 秒）` 文案删掉）。

### 2.4 进度文案（`options.progress.monitoring` + `options.step.monitor_start.description`）

```
正在实时监测（最多 {window_s} 秒）… 现在去按墙上的开关；一旦有变化，3 秒无新变化就提前出结果。关闭本窗口会取消监测。
```

- 通过 `async_show_progress(..., description_placeholders={"window_s": str(window_s)})` 传 `{window_s}`（20 秒时就是「最多 20 秒」）。
- 固定文字（无逐秒计时 / 百分比）；仍然只说明「现在去按开关」「3 秒提前结束」「关闭会取消」。

### 2.5 菜单 label 去掉「（60 秒）」

- `monitor_result.menu_options.monitor_again` → **`再监测一次…`**
- `monitor_error.menu_options.monitor_again` → **`再监测一次…`**
- `monitor_busy.menu_options` → `monitor_duration` → `选择时长并开始…`；`init` → `返回 Options 菜单`
- `init` 菜单不变（U-01 不变）。

---

## 3. 提前结束算法（核心）

### 3.1 常数 / 参数（建议）

| 名称 | 值 | 说明 |
|---|---|---|
| `MONITOR_WINDOW_OPTIONS` | `(10, 20, 30, 60)` | 可选秒数 |
| `MONITOR_DEFAULT_WINDOW_S` | `20.0` | 默认 20 秒 |
| `MONITOR_QUIET_S` | `3.0` | 变化后的静默观察秒数 |
| `MONITOR_INTERVAL_S` | `1.0` | 每秒 1 轮（不变） |
| `MONITOR_WINDOW_S` | **删掉**（或只作旧别名） | 不能再当 60 秒写死 |
| 展示上限 | 20 通道 / 6 事件（不变） | |

- `async_monitor(..., window_s=DEFAULT)` 新增参数；`window_s` 由 `monitor_duration` 的 `duration` 传入（int 10/20/30/60）。
- API 兼容：不传 `window_s` 的旧调用按 **20 秒** 走。

### 3.2 状态变量与循环（伪代码）

```
t0 = time.monotonic()
deadline = t0 + window_s            # ← 用所选时长，不再 +60.0
quiet_until = None                  # 首个变化之前为 None
stop_reason = "duration"            # 默认到时
next_tick = t0 + 1.0

while time.monotonic() < deadline:
    # （给 scan_status 的 deadline 仍传 deadline，候选的 dps 解析/基线/事件逻辑完全沿用旧设计）
    ... 读一轮、归一化、更新 last、记录事件 ...
    if 本轮至少有一条新 ChangeEvent:
        quiet_until = time.monotonic() + 3.0        # 滚动静默：每个新变化都重置

    end_at = deadline if quiet_until is None else min(deadline, quiet_until)
    now = time.monotonic()
    if now >= end_at:
        break
    if next_tick >= end_at:
        await asyncio.sleep(max(0.0, end_at - now))   # 等到静默/到点，不再多打一轮
        break
    await asyncio.sleep(max(0.0, next_tick - time.monotonic()))
    next_tick += 1.0

early = quiet_until is not None and quiet_until < deadline
stop_reason = "changed" if early else "duration"
```

算法要点：

1. **首个变化**（任一轮任意通道 `new != last`）→ `quiet_until = now + 3.0`；**这 3 秒里继续每秒 poll**（不要一有变化就停）。
2. **3 秒内又有变化** → `quiet_until = now + 3.0` 重新计时（**滚动/复位**，不是固定从首次变化 +3 硬切）。同一通道或别的通道都算。
3. **连续 3 秒无新变化** → 到 `quiet_until` 就 **提前结束**（不再等 deadline），马上 `monitor_result`。
4. **无变化** → `quiet_until=None` → 一直轮到 `deadline = t0 + window_s` → **到时结束**（`stop_reason="duration"`）。
5. **上限**：`end_at = min(deadline, quiet_until)`；`quiet_until >= deadline` 时按 deadline 结束，`stop_reason="duration"`（不叫「提前结束」）。
6. 最后那个变化仍在 `events` 里；`t_s = time.monotonic() - t0`（沿用 1 位小数 → 显示 `T+{round(t_s)}s`）；`t_s` 上限用 `window_s`（不再用 60）。
7. 到 `end_at` 后**不再发 scan_status**；`rounds_total` 只是实际发生过的轮数。
8. 「3 秒内没有新变化」的判断只看**真的 ChangeEvent**（归一化后变化）。基线建立、缺失/None 的跳过**不**触发计时。

### 3.3 结束状态 / 字段（`MonitorOutcome`）

新增字段（建议）：

```
window_s: int | float       # 计划时长（10/20/30/60）
stop_reason: "duration" | "changed"   # 到时 / 变化后静默提前
quiet_s: float = 3.0
duration_s: float           # = time.monotonic() - started_at（实际耗时）
# 可加 early_stopped: bool == (stop_reason == "changed")
```

- 原有字段全部保留：`rounds_total / rounds_ok / rounds_partial / rounds_failed`（**真实**计数，非固定 60）、`events / changed / unread_channels / baseline_missing / issues / last_error / all_failed / load_ok`。
- `deadline`（旧字段）仍可保留 = t0 + window_s。
- `rounds_total` 含基线那次，早停后停止累加；`rounds_ok/partial/failed` 语义不变。
- **不再有**「60 秒」「60 轮」常量写死在 outcome/结果文案里。

### 3.4 边界表

| 情况 | 结束 | reason / 文案 |
|---|---|---|
| 所选 20 秒，全程无变化 | t0+20 | `duration` → `到时结束` |
| 所选 60 秒，T+10 首次变化，之后无变化 | T+13（≈） | `changed` → `提前结束（变化后 3 秒无新变化）` |
| T+10 首次变化，T+12.5 又变 | 静默到 T+15.5 | `changed`（滚动） |
| T+10 变、T+11、T+12、T+13 持续有变化 | 一直重置，最多到 60 | 到 60 → `duration` |
| 所选 10 秒，T+9 首次变化 | 到 t0+10（quiet 12 但被 window 截）| `duration` → `到时结束` |
| 所选 10 秒，T+3 首次变化，之后无变化 | T+6 | `changed` |
| 到 deadline 时 `quiet_until` 还没到 | 到 deadline | `duration` |
| 全程无有效读数 | `monitor_error`（同旧） | `基线读取失败：…` |
| 只有基线、之后全失败 | `monitor_error`（同旧） | `只拿到基线…` |
| 部分读数缺失 / 部分轮失败 | 结果 + issues（同旧） | 不变 |
| `loadModules` 失败 | 不阻断；label 回退设备名 + issue | 不变 |

- 秒数容差：`duration_s` 用实际 elapsed 显示 1 位小数；「3 秒静默」按 `quiet_until` 的 monotonic 时刻判定（fake clock 可精确断言）。
- **10 秒短窗口**：deadline 以 `window_s` 为准；若 quiet 会超过 deadline → 等 deadline 结束，reason=duration。

---

## 4. 结果文案（时长/轮数口径，不再写死 60）

### 4.1 头部（改）

`render_result` 第一条：

```
实时监测结果 · 计划 {window_s} 秒 · 实际 {duration_s:.1f} 秒 · {stop_text} · {channels} 通道 · 有效轮询 {rounds_ok} / {rounds_total} 轮
开始 HH:MM:SS · 结束 HH:MM:SS
```

`stop_text` 两种：

- 提前：`提前结束（变化后 3 秒无新变化）`
- 到时：`到时结束`

示例（20 秒，T+10 有变化，T+13 提前结束）：

```
实时监测结果 · 计划 20 秒 · 实际 13.0 秒 · 提前结束（变化后 3 秒无新变化） · 38 通道 · 有效轮询 13 / 13 轮
开始 21:55:41 · 结束 21:55:54
```

无变化（跑满 20）：

```
实时监测结果 · 计划 20 秒 · 实际 20.0 秒 · 到时结束 · 38 通道 · 有效轮询 20 / 20 轮
开始 21:55:41 · 结束 21:56:01
```

- 头部的 `有效轮询` 用**真实** `rounds_ok / rounds_total`；不再固定 `x / 60 轮`。
- `实际` 用 `duration_s`（保留 1 位小数）；`计划` 用 `window_s`。
- 其余分组 / 行 / `{issues}` / 截断提示 / `没有检测到变化。` 文案**不变**。

### 4.2 其它要去掉「60 秒」固定字样的地方

| 位置 | 旧 | 新 |
|---|---|---|
| 结果页脚 | `没列出的通道 60 秒内没有检测到变化` | `没列出的通道在本次监测内没有检测到变化。` |
| unread issue | `⚠ 这些通道 60 秒内没读到…` | `⚠ 这些通道本次监测内没读到（没有参与比较）：…` |
| `fatal_error` | `基线读取失败：60 秒内没有任何一次…` | `基线读取失败：本次监测内没有任何一次成功的 status 读取（{last_error}）。` |
| `fatal_error`（只有基线） | 不变 | `只拿到基线，之后没有一次成功的轮询（{last_error}）。` |
| `t_s` 上限 | `min(60,...)` | `min(window_s, ...)` |
| `MONITOR_WINDOW_S` | 60.0 固定 | 去掉；用 `window_s` |
| `monitor_start` 描述 / progress | `约 60 秒` | `最多 {window_s} 秒` + `3 秒无新变化就提前` |
| `monitor_result`/`monitor_error` 菜单 | `再监测一次（60 秒）` | `再监测一次…` |
| `monitor_busy` 菜单 | `monitor_start`（开始监测 60 秒）| `monitor_duration`（选择时长并开始…）|
| `monitor` 说明 | `60 秒内每秒…` | `每 1 秒…` + 默认 20 秒 / 时长可选 |
| duration 选项 | — | `60 秒` 只是 4 个选项之一，不是写死文案 |

- **验收**：选 20 秒时，结果文本里不得出现 `60 秒`/`60 轮`（除 `duration_s` 等数字巧合之外按字符串断言）。选 60 秒时当然可出现 `计划 60 秒`。
- 三份翻译（`strings.json` / `translations/zh-Hans.json` / `translations/en.json`）同 key、同占位符。

### 4.3 翻译 key 列表（新增/修改）

- **新增** `options.step.monitor_duration`：`title`、`description`、`data.duration`、`menu` 不需要（表单）。
- **新增** `options.error.invalid_duration`（表单错误）→ `监测时长只能是 10 / 20 / 30 / 60 秒。`
- **改** `options.step.monitor.description`（去 60 秒，加时长/默认 20/3 秒提前）
- **改** `options.step.monitor.menu_options`：`monitor_duration`（`选择时长并开始…`）+ `init`；删 `monitor_start`
- **改** `options.step.monitor_start.description` / `options.progress.monitoring` → `{window_s}` 版本
- **改** `options.step.monitor_result.menu_options.monitor_again` / `monitor_error.menu_options.monitor_again` → `再监测一次…`
- **改** `options.step.monitor_busy.menu_options` → `monitor_duration` + `init`
- 其它 `monitor_no_tuya` / `monitor_no_channels` / `monitor_error` description / `monitor_result` title 等不变。
- en 全部同义同步（`duration` 值不受语言影响，仍是 `"10" / "20" / "30" / "60"`）。

---

## 5. 未验证 / 待确认（诚实清单）

- 本设计只改设计文档；**「可选时长 + 3 秒提前结束」还没有实现与真机验证**。之前真机只验证过固定 60 秒监测。
- 3 秒静默提前结束在真机上的手感（`T+` 与实际按墙开关的延迟）未测；1 秒 tick 决定了最迟约 1 秒感知延迟。
- 结果页/进度框含 `{window_s}` 占位符在 HA 2026.8.3 前端的显示未实测（沿用旧 flow 的 `description_placeholders` 机制）。
- 早停后释放 `runtime.tuya_coord._io_lock` 的时序是否立刻恢复轮询，未在真机测；沿用旧 finally 释放路径的推理。
- 「3 秒内又有变化 → 滚动重置」这种语义是按「静默」取的；若 Chief 希望改为「首个变化后固定只等 3 秒，不再延长」，只需要把重置去掉（见 §6 待答 1）。
- 10 秒短窗口 / 边界（quiet 跨 deadline）由单元测试用 fake clock 覆盖，真机未测。
- 其它旧未验证项沿用 `docs/design-monitor.md` §7。

## 6. 待答问题（无阻塞）

已定取舍（Chief 可改）：

1. **3 秒是滚动静默**：任意新变化（无论同通道还是另一通道）都会把 `quiet_until` 重置为 `now+3s`；连续变化可一直延到所选时长为止。
2. **时长选择位置**：新增表单 step `monitor_duration`（在 `monitor` 说明菜单之后）；不把时长做成菜单项也不写进 options。
3. **再监测一次**：先回 `monitor_duration`，默认回填「上次选的时长」；不是直接按上次时长开始。
4. **到时与提前竞速**：`end_at = min(deadline, quiet_until)`；quiet 触到 deadline → 按 `到时结束`（不算提前）。
5. **结果头**：`计划 {window_s} 秒 · 实际 {duration_s:.1f} 秒 · {提前结束（变化后 3 秒无新变化）|到时结束} · 38 通道 · 有效轮询 {ok}/{total} 轮`。
6. 旧 `MONITOR_WINDOW_S=60` 常量删掉（或只留旧别名），默认用 `MONITOR_DEFAULT_WINDOW_S=20`；`async_monitor(window_s=...)` 缺省 20。
7. `early stopped` 后不加任何「保存/继续看」按钮，仍是 `monitor_again` / `init` 两个菜单。

---

## 7. 可判定验收清单（新增 U-65 … U-120，56 条）

> 旧 U 仍是 U-01 … U-64。本文新增从 **U-65** 继续（避免冲突）。核对：`grep -c '^- \[ \] \*\*U-' docs/design-monitor-fast.md` → `56`（U-65 … U-120）。
> 被本文更新口径的旧 15 条见 §1.4；其余旧条继续有效。

### A. 入口与时长选择（U-65 … U-77）

- [ ] **U-65** 时长选项为 `MONITOR_WINDOW_OPTIONS = (10,20,30,60)`，默认 `MONITOR_DEFAULT_WINDOW_S = 20`，`MONITOR_QUIET_S = 3.0`；其它秒数不可选。
- [ ] **U-66** `monitor` 说明菜单的 `menu_options` 恰为 `monitor_duration` + `init`（不再有 `monitor_start` 菜单项）；`monitor_duration` 中文 label 为 `选择时长并开始…`，`init` 为 `返回 Options 菜单`；仍是 `async_show_menu`、不立刻开始。
- [ ] **U-67** `monitor_duration` 是表单，恰 1 个字段 `duration`：`SelectSelector`（`mode=DROPDOWN`）4 个 options，value = `"10"/"20"/"30"/"60"`，label 对应 `10 秒 / 20 秒 / 30 秒 / 60 秒`；默认 `"20"`；`data.duration` = `监测时长`。
- [ ] **U-68** 提交合法 `duration` → `int` 存到 flow 内 `self._monitor_window_s`（不写 options）→ 调 `async_step_monitor_start` 起 task → `SHOW_PROGRESS`（step_id `monitor_start`、`progress_action="monitoring"`、`progress_task=task`）；**只有提交才开始**（打开说明页/表单不创建 task）。
- [ ] **U-69** 提交非法值 → 留 `monitor_duration` 表单并 `errors.duration="invalid_duration"`，文案 `监测时长只能是 10 / 20 / 30 / 60 秒。`；不创建 task。
- [ ] **U-70** `monitor_again`（`monitor_result` / `monitor_error` 菜单）→ 先清旧 outcome/error/task，再回 `monitor_duration` 表单；default `add_suggested_values_to_schema` 用**上次选的时长**（首次 20）；不直接开始。
- [ ] **U-71** `monitor_busy` 的 `menu_options` 改为 `monitor_duration` + `init`（不再是 monitor_start）。
- [ ] **U-72** `_monitor_window_s` 只在 flow 内存；退出再进 Options 默认回到 20；`entry.options` / `entry.data` 无 duration 字段（不持久化）。
- [ ] **U-73** `monitor_no_tuya` / `monitor_no_channels` / busy 仍先判（在说明/时长表单前或开始前）；无凭据/无通道不弹时长表单/不发 `scan_status`。
- [ ] **U-74** `monitor_duration` 的翻译 key 在 `strings.json` + `translations/zh-Hans.json` + `translations/en.json` 三份都有：`title`、`description`、`data.duration`、`errors.invalid_duration`。
- [ ] **U-75** `monitor_duration` description 含 `默认 20 秒` 和「3 秒内没有新变化就提前结束 / 3 秒内又有变化 → 重新计时 / 无变化跑满所选时长」。
- [ ] **U-76** `monitor` 说明页 description 不再写死「60 秒内每秒…」，改成「每 1 秒… + 选择时长（10/20/30/60，默认 20 秒）」；计数占位符仍是 `{channels}`/`{light_channels}`/`{curtain_channels}`（38/34/4）。
- [ ] **U-77** 选 10 / 20 / 30 / 60 都能走到 progress；传给 `monitor.async_monitor` 的 `window_s` 与所选一致（不总是 20 / 60）。

### B. 提前结束与轮次口径（U-78 … U-97）

- [ ] **U-78** `deadline = t0 + window_s`（用所选秒数；不再 `t0 + 60.0`）；`t0 = task 起点`；事件 `t_s ∈ [0, window_s]`。
- [ ] **U-79** 全程无变化 → 没有 `quiet_until`；轮询跑到 `deadline`；`stop_reason="duration"`（`到时结束`）。
- [ ] **U-80** 任一轮出现至少一条 ChangeEvent → `quiet_until = now + 3.0`；在这个 3 秒里**继续每秒 poll**（不是立刻停止）。
- [ ] **U-81** 3 秒内又有任何 ChangeEvent（同通道或另一通道）→ `quiet_until = now + 3.0` **重新计时**（滚动）；
  例：T+10 首次变、T+12.5 再变 → 结束约 T+15.5，不是 T+13。
- [ ] **U-82** 连续 3 秒没有新变化 → `quiet_until` 到点即**提前结束**（早于 deadline）→ `monitor_result`；`stop_reason="changed"`。
- [ ] **U-83** 早停结束的时刻 ≈ 最后一次变化时刻 + 3.0 秒（fake clock 断言）；到 `end_at` 后**不再发 scan_status**；不补打多一轮。
- [ ] **U-84** `quiet_until >= deadline` → 到 deadline 结束，`stop_reason="duration"`（不叫提前）；触发那个变化仍记录在 events。
- [ ] **U-85** 所选 10 秒：T+3 首次变化、之后无变化 → 早停约 T+6；T+9 首次变化 → 到 T+10 结束（被 deadline 截，`duration`）。
- [ ] **U-86** 只有**真正的归一化变化**（`new != last`）才武装/重置 3 秒计时：基线第一笔读数、缺失/None、相等（`True` vs `1`）都不触发。
- [ ] **U-87** 早停前所有变化事件都记录（`events` 完整）；`t_s` 相对 t0 不变，显示 `@T+Ns`；`t_s` 上限改成 `window_s`。
- [ ] **U-88** `rounds_total` = 实际发出的 `scan_status` 次数（含基线那次），**不是固定 60**；早停后不再增加；`rounds_ok`/`partial`/`failed` 语义沿旧。
- [ ] **U-89** `MonitorOutcome` 新增/携带：`window_s`（所选）、`stop_reason`（`duration`/`changed`）、`quiet_s=3.0`、`duration_s`（**实际** elapsed）；可加 `early_stopped`；旧字段仍全在。
- [ ] **U-90** `monitor.async_monitor(..., window_s=...)` 新增参数；不传时默认 20；旧调用路径（3 参数 + lock kwargs）仍能跑。
- [ ] **U-91** 早停后仍走 `monitor_result`（不是 monitor_error）；`fatal_error` 的「基线失败 / 只拿到基线」判定语义不变。
- [ ] **U-92** 同轮多个通道变化 → 只把 `quiet_until` 置一次 `now+3`，不是每个通道各算一个 3 秒。
- [ ] **U-93** 变化不断 → 3 秒不断重置，最多到 `window_s` 为止，永不超窗；到点 `duration`。
- [ ] **U-94** 20 秒无变化：`rounds_total` 约为 20（不是 60），结果头「有效轮询 `{ok} / {total}`」用真实数字。
- [ ] **U-95** 20 秒但 T+10 首次变化后无新变化：`rounds_total` 约为 13，头部显示真实的 ok/total（不写 60）。
- [ ] **U-96** 早停后 `deadline` 未到也不再多 poll；状态清理后 `monitor_again` 可重新跑。
- [ ] **U-97** 三种「无变化/到时」「有变化/早停」「有变化但到点」都能分别得到 `duration / changed / duration`。

### C. 文案 / 时长与轮数口径（U-98 … U-110）

- [ ] **U-98** `render_result` 首行格式：`实时监测结果 · 计划 {window_s} 秒 · 实际 {duration_s:.1f} 秒 · {stop_text} · {channels} 通道 · 有效轮询 {rounds_ok} / {rounds_total} 轮`；`stop_text` = `提前结束（变化后 3 秒无新变化）` 或 `到时结束`。
- [ ] **U-99** 选 20 秒时，结果文本**不含** `60 秒` / `60 轮`（固定写死的文案全清掉）；选 60 秒时才自然出现 `计划 60 秒`。
- [ ] **U-100** 三处旧「60 秒内」改为动态：结果页脚 `没列出的通道在本次监测内没有检测到变化。`；unread issue `⚠ 这些通道本次监测内没读到（没有参与比较）：…`；`fatal_error` `基线读取失败：本次监测内没有任何一次成功的 status 读取（…）。`。
- [ ] **U-101** `options.progress.monitoring` 用 `{window_s}` 占位符（`最多 {window_s} 秒`），含 `现在去按墙上的开关`、`3 秒无新变化就提前`、`关闭本窗口会取消监测`；`async_show_progress` 传 `description_placeholders={"window_s": str(window_s)}`。
- [ ] **U-102** `options.step.monitor_start.description` 同步改：`最多 {window_s} 秒` + 3 秒提前（不再写 60 秒）。
- [ ] **U-103** `monitor_result` / `monitor_error` 的 `monitor_again` 文案 = `再监测一次…`（无「60 秒」）；`monitor_busy` 的菜单 key 改为 `monitor_duration`。
- [ ] **U-104** 无变化时文案仍 `没有检测到变化。`（无分组行）；头部用新 `计划/实际/到时结束` 模板，仍显示统计与两个菜单项。
- [ ] **U-105** 三份翻译文件同 key 同占位符（改/增的 key 全部在）；新增 `invalid_duration` 错误文案。
- [ ] **U-106** 新增 `options.step.monitor_duration`（title/description/data.duration）与 `options.error.invalid_duration`；旧不再用的 key 可留但要确保无「60 秒」残留。
- [ ] **U-107** `duration_s` 显示 1 位小数，`window_s` 显示整数；`rounds_ok/total` 为真实值；无「60 轮」固定字样。
- [ ] **U-108** 「到时结束」与「提前结束」文案与 §3.4 一致：提前=有变化+3 秒静默；到时=无变化到点或 quiet 超 deadline。
- [ ] **U-109** `monitor` 说明页 + `monitor_duration` 说明的 `默认 20 秒` 文案存在；`10/20/30/60 秒` 选项文案只在选项里（非写死结果头）。
- [ ] **U-110** 无硬编码设计令牌 / 自定义 CSS；无新前端资源 / 无新 endpoint / 无 WebSocket；仍只有 HA OptionsFlow step。

### D. 锁 / 只读 / 回归（U-111 … U-120）

- [ ] **U-111** 整段「实际窗口」（早停或到点）持 `runtime.tuya_coord._io_lock`；`finally` 释放；早停/异常/取消都释放 + 复位 `scan_in_progress`。
- [ ] **U-112** Tuya 20s 轮询/控制被推迟的时间 ≤ 实际窗口（早停就不等 60s 了）；KNX 不受影响；释放后下一轮轮询恢复。
- [ ] **U-113** 每轮 `tuya.scan_status` 内部仍用 `TuyaLocal._io_lock`（同旧）；不新建 TuyaLocal、不并发第二条 6668。
- [ ] **U-114** 38 通道 = 34 light（dp24–27）+ 4 curtain（dp1），cids 14、通道来源/去重/过滤全部不变（旧 U-17~U-20）。
- [ ] **U-115** 基线 / 有效值 / 归一化 / 变化事件 / 分组 / 排序 / 20 通道 × 6 事件上限 全部不变（旧 U-32~U-47 的语义）。
- [ ] **U-116** `scan_in_progress` 整窗为真；scan/monitor 互斥（旧 U-11 / U-52）；`monitor_again` 新窗口照旧。
- [ ] **U-117** 用户关闭对话框 / 取消（含 3 秒静默期内）→ task cancel → 锁/flag 释放、不写 options、无残留任务。
- [ ] **U-118** 只读：不写 `entry.options`/`entry.data`/`options.devices`/轮询参数/coordinator state；不调 `set_dp`/`query_knx`/`control_knx`；duration 不写入 options。
- [ ] **U-119** 无新依赖：manifest 仍只 `tinytuya==1.22.0`；无 bemfa/paho；未改 `docs/design-discovery.md` / `docs/design-scan2.md` / `docs/design-monitor.md`。
- [ ] **U-120** 旧 64 条 U：§1.4 列出的 15 条由新条取代；其余 49 条语义仍有效；scan/scan_select 等其它流程不受影响。

### 合计

- **新增 56 条**（U-65 … U-120）：A 13（U-65…U-77）· B 20（U-78…U-97）· C 13（U-98…U-110）· D 10（U-111…U-120）。
- 核对：`grep -c '^- \[ \] \*\*U-' docs/design-monitor-fast.md` → `56`；首 U-65、末 U-120、连续不重。
- 旧 64 条中被本文更新口径 **15 条**（U-03、U-04、U-05、U-06、U-07、U-09、U-10、U-15、U-31、U-32、U-41、U-45、U-48、U-56、U-58）；**49 条语义仍有效**。
- 关键 12 条：**U-66、U-67、U-78、U-80、U-82、U-84、U-89、U-98、U-105、U-111、U-118、U-120**。

---

## 8. 参考 / 改动落点（给实现）

- `custom_components/zsh_bridge/monitor.py`：
  - 删除/替代 `MONITOR_WINDOW_S = 60.0` → `MONITOR_WINDOW_OPTIONS` / `MONITOR_DEFAULT_WINDOW_S=20.0` / `MONITOR_QUIET_S=3.0`。
  - `async_monitor(...)` / `_async_monitor_window(...)` 加 `window_s` 参数；`deadline = t0 + window_s`；循环里按 §3.2 加 `quiet_until` / `stop_reason`。
  - `MonitorOutcome` 加 `window_s`、`stop_reason`、`quiet_s`；`render_result` / `fatal_error` / issues / footer 的固定「60 秒」改动态（§4）。
  - `t_s` 的 clamp 由 60 → `window_s`。
- `custom_components/zsh_bridge/config_flow.py`：
  - `async_step_monitor` 的 `menu_options` 改 `["monitor_duration","init"]`。
  - 新增 `async_step_monitor_duration` 表单（`SelectSelector`，default 20 / 上次值；错误 invalid_duration）。
  - `async_step_monitor_start` 把 `self._monitor_window_s` 传给 `monitor.async_monitor(window_s=...)`；progress 的 `description_placeholders` 带 `window_s`。
  - `async_step_monitor_again` 回到 `async_step_monitor_duration`；`monitor_busy` 菜单改 `monitor_duration`。
- 三份翻译（`strings.json` / `translations/zh-Hans.json` / `translations/en.json`）按 §4.3 同步。
- 既有测试（`tests/test_monitor_flow.py` / `tests/test_monitor_gaps.py` 里写死 60 的断言）由桥测按新 U 条更新——本设计只写文档。

**未验证 / 证据边界**：本设计基于 `monitor.py` 当前实现与 `docs/design-monitor.md`（64 U 验收）读代码；**新行为未实现、未在真机跑过**；§5 已列未验证项。

**真机数据参考**：2026-12-22 的 60 秒实跑（38 通道、有效 59/59、2 通道 12 次变化）与 2026-12-22 的 95 秒临时监听（14 cid、每 1.1s、8 条变化）；本次仅作为文案/数字示意，**非新行为实测**。
