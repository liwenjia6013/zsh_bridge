# zsh_bridge HA 集成 · Options「实时监测」按开关找通道 · 设计 v1

> 阶段 1 设计交付 · 2026-12-23 · 桥设（UI 设计）
> 基线：`custom_components/zsh_bridge` @ `00b7534`（45 台 = 6 climate + 1 fan + 34 light + 4 cover）
> 本轮只新增本文档：不改代码 / config / secrets，不 commit / push。阶段 2 由桥栈按本文实现。
> 参考：`docs/design-discovery.md`（扫描）与 `docs/design-scan2.md`（loadModules 补全）；本文只加「实时监测」，不改它们。

---

## 0. 一句话方案

`Options` 首页菜单新增 **「实时监测（按开关找通道）」**：

**说明页**（怎么办 + 38 通道 + 只读提醒）→ 点 **开始监测（60 秒）** → HA 进度框（固定文案：**现在去按墙上的开关**）→ **60 秒结束后一次性给结果** → **再监测一次 / 返回 Options 菜单**。

- 60 秒内 **每秒** 轮询一次这 38 个**已知 Zigbee 通道**：34 个灯（dp24–27）+ 4 个帘（dp1）。
- 用**基线 snapshot → 逐轮比较**：谁从旧值变成新值就列出来（`cid · dp`、类型、旧值→新值、`T+32s`、次数、当前设备名）；用户**自己比对**。
- 只读：**不写 `options.devices`、不改设备、不改轮询参数**；不配网、不扫 KNX、不加设备。
- HA 的 OptionsFlow progress 只能显示**固定文字**（不是流式实时表格）→ 结果在 60 秒结束后一次显示。文案里讲清楚「监测中 → 去按开关 → 60s 后看结果」。

---

## 1. 背景 / 目标 / 非目标

### 1.1 背景

- 用户：「有没有可能帮我做一下，实时扫描的时候，我去按家里的开关，监测哪个扫描结果有反应」；随后「做这个功能就行，我自己去比对」。
- Chief 刚临时跑过一次 95 秒监听（14 cid、`status_many` 一次约 0.7s、每 1.1s 一轮），记录到 8 条变化（6 个通道、2 个 cid：`a4c138af97774bfb` 的 dp24/25/26/27、`a4c1385d4b65544f` 的 dp24/25）。
- 现在要把这个能力做进 HA 集成的 Options。
- 当前状态：45 台 = 6 climate + 1 fan + 34 light + 4 cover；38 个可监测通道 = 34 个灯通道（10 个 cid：6×4 + 2×3 + 2×2）+ 4 个帘电机（4 个 cid，dp1）。

### 1.2 本轮要做的

- `Options init` 菜单加 `monitor` 入口 → 说明 → 开始 → 60 秒 progress → 结果菜单 → 再监测一次 / 回配置。
- 通道 = 当前设备表里的 38 个已知 Zigbee 通道（灯 dp24–27 + 帘 dp1）；每秒 `scan_status` 一次；60 秒 deadline。
- 基线 → 逐轮变化检测：旧值→新值、首次时间、次数、当前设备名；按 cid 分组；上限；无变化态。
- 只读 + 锁（Tuya 轮询被推迟最多约 60s）、未配 Tuya / 无通道 / 忙 / 基线失败 / 全轮询失败 / 部分失败文案。
- 验收清单 U-01 起。

### 1.3 明确不做

- **不写任何东西**：不写 `options.devices` / `options`，不改 `entry.data`，不改轮询参数，不改 coordinator state，不调 `set_dp`、不调 `control_knx` / `query_knx`。
- **不配网、不扫 KNX、不加设备**；不调 `subdev_query`；`loadModules` 只用来取 type 标签（可选）。
- **不自动判断是哪个墙开关 / 不猜房间 / 不把变化归因到某盏灯**——只列有变化的通道，**由用户自己比对**。
- 不做实时流式 UI、不加 WebSocket/HTTP 接口、不做 UI 轮询；HA OptionsProgress 只显示固定文案，**结果 60 秒后一次给**。
- 不持久化历史；不改扫描/添加灯的现有流程；不加新依赖（无 bemfa/paho）；无自定义 CSS/前端 bundle。

### 1.4 与旧设计的关系（只改一处旧菜单条数）

- `docs/design-discovery.md` **S-01**（Options 菜单 4 项 + 完成）→ 现在变成 **5 个菜单项 + 完成**：`轮询参数 / 设备表 / 扫描网关设备 / 实时监测（按开关找通道） / 从 config.yaml 导入导出 / 完成`（本文 **U-01** 更新 S-01 的菜单项数）。
- 其余所有旧条（S / T）继续有效：OptionsFlowWithReload、`self.config_entry`、翻译三份同 key、不改已有设备、每次扫描 60 秒预算、`_io_lock` 等。
- 不改 `docs/design-discovery.md`、`docs/design-scan2.md` 文本本身（本轮只新增本文档）。

---

## 2. 监测通道（38 个）与标签

### 2.1 通道从当前 `options.devices` 派生（不是扫描候选）

开始监测时从 `self._devices()`（当前 options.devices）里取**已存在的设备**：

```
for dev in devices:
    if not dev.get("cid"):                       continue   # KNX 设备 / 无 cid → 不监测
    if dev["type"] == "light":
        dp = str(dev.get("state_dp") or dev.get("dp") or "")
        if dp in {"24","25","26","27"}: 通道 = (light, cid, dp)
    elif dev["type"] == "curtain":
        dp = str(dev.get("state_dp") or dev.get("dp") or "")
        if dp == "1": 通道 = (curtain, cid, dp)
    # 其它 type（ac/thermostat/freshair）忽略
```

- 真机数据：**38 通道** = 34 light（10 cid：6 个四路 = 24 + 2 个三路 = 6 + 2 个二路 = 4）+ 4 curtain（4 cid，dp1）。
- 去重 key = `(kind, cid, dp)`；同 key 只留一条（若多设备同通道，device 名称取第一条）。
- **忽略**：`curtain` 的 dp2/3、其它 dp、KNX 设备（无 cid，6 climate + 1 fan → 共 7 台不监测）、类型不是 light/curtain 的设备。
- 不算 scan 的 addable 候选（没加进设备表的通道不算「已知」→ 不监测）；**只监测已添加的通道**。
- 若设备表变了，下一次「开始监测」重新取；**本次窗口内的 38 通道列表冻结**（中途别处改设备不影响本次）。
- 如果过滤后 0 个通道 → `monitor_no_channels`（不开始任何轮询）。

### 2.2 类型标签：复用 scan 的 loadModules 规则（不猜房间）

- monitor 开始时可调一次 `gateway.load_modules_detailed()`（走 executor + `runtime.knx._io_lock`，**和 scan 一样**；**只调用 1 次、不重试**）——只用来给 38 通道带 **type_label**。
- 复用现有 `discovery` helpers（不写第二套）：`is_zigbee_module`、`cid_from_name`、`classify_type`、`type_short_label`：
  - `ZA8_四路复合开关` → `四路复合开关`；`ZA8_三路复合开关` → 三路复合开关；`ZA8_二路复合开关` → 二路复合开关；`开合帘电机` 原样。
  - 组标题：`四路复合开关 <cid>` / `开合帘电机 <cid>`；通道 label：`四路复合开关 <cid> · dp24` / `开合帘电机 <cid>`。
- **不用** KNX 的 `name` / `position`、不用 `room_name`（空）、不猜房间；显示的就是 type 短名 + cid。
- 若 loadModules 失败：**不阻断**；`type_label=None`，label 回退为**当前设备 name**（没有 name 就用 `{cid} · dp{dp}`），并在结果 issues 里写一行 `loadModules 读取失败：…类型名不可用，用当前设备名代替。`
- **当前设备名**：每个有变化的通道行都带 `dev.name` 与 `aid`（用户之后在设备表里改了房间名，结果里就是改后的名字）→「与已加设备名对应」。
- 同一 cid 也可能有几个通道（四路面板 4 个），按 cid 分组即可。

### 2.3 一轮读什么

- 参与轮询的 cid = 38 通道的 cid 去重 → 真机 **14 个 cid**（10 个灯面板 cid + 4 个帘 cid）。
- **每轮只调一次** `tuya.scan_status(cids, deadline=<窗口 deadline>)`（executor 里；返回 `(dps_by_cid, errors_by_cid)`）——**不是** 38 次 `status()`、也**不是**每通道一轮。
- 返回的 dps 里只取 38 个 `(cid, dp)` 键；**其它 dps 忽略**（例如帘的 dp2/3、面板的其它 dp）。
- 本轮没返回的 cid（`errors` 或缺失）→ 该轮这些通道**跳过**（详见 §4）。
- 不调 `subdev_query`（不用在线列表）；不调 `loadModules` 除 §2.2 标签那一次外；不调用任何写方法。
- 每秒一次、60 秒窗口、deadline 语义 → §4.1。

---

## 3. Options 流程与状态机

### 3.1 入口菜单

`async_step_init` 的 `menu_options` 改成（**5 个菜单项 + 完成**，顺序即显示顺序）：

| # | step | zh-Hans 标签 |
|---|---|---|
| 1 | `params` | 轮询参数 |
| 2 | `devices` | 设备表 |
| 3 | `scan` | 扫描网关设备 |
| 4 | **`monitor`** | **实时监测（按开关找通道）** ← 新增 |
| 5 | `yaml` | 从 config.yaml 导入 / 导出 |
| 6 | `close` | 完成 / 取消 |

- 插在 `scan` 之后；不加别的项。旧 S-01（4 项 + 完成）→ U-01。
- 原有 4 个流程（params / devices / scan / yaml）完全不动。

### 3.2 状态机

```
init  ── 实时监测(monitor) ──▶ monitor（说明菜单）
                                   ├─ monitor_start ─▶ SHOW_PROGRESS
                                   │    step_id=monitor_start · progress_action=monitoring
                                   │    固定文案（现在去按墙上的开关）· progress_task
                                   │          │ 60s 后 task 完成
                                   │          ▼
                                   │    monitor_result（结果菜单）
                                   │          ├─ monitor_again → 再跑一轮（新的 60s）
                                   │          └─ init → 返回 Options 首页
                                   └─ init → 返回 Options 首页

其它出口（都是菜单）：
  monitor_busy        同一 entry 的 scan 或 monitor 正在跑 → 不排队
  monitor_no_tuya     无 Tuya 凭据（runtime.tuya is None / GW_DEV、localKey 空）
  monitor_no_channels 设备表里没有可监测的已知通道（0 个）
  monitor_error       无有效读数（基线失败 / 全程轮询失败）→ monitor_again / init
```

- **`monitor`**：`async_show_menu(step_id="monitor", menu_options=["monitor_start","init"], description_placeholders=...)`；**只显示说明，不开始轮询**。
- **`monitor_start`**：起 asyncio task 后 `async_show_progress(step_id="monitor_start", progress_action="monitoring", progress_task=<task>)`；task 完成后 `async_show_progress_done(next_step_id="monitor_result")`。**不要把 60 秒 `await` 在表单步骤里**。
  - 重入套路同 scan：`_monitor_task is None` → 起 task；`not done()` → 同一个 progress 结果；`done()` → 收结果 → `show_progress_done`。
  - `step_id` 用 `monitor_start`（不是说明菜单的 `monitor`）——progress 中/完成后 flow manager 回到 `async_step_monitor_start`。
- **`monitor_result`**：`async_show_menu(step_id="monitor_result", menu_options=["monitor_again","init"], description_placeholders={"result": <见 §5>})`。结果正文是 `{result}` 占位符里的多行文本（无 SQL/HTML；转义由 HA 做）。
- **`monitor_again`**：清掉上次 task/outcome → 回到 `async_step_monitor_start` → 新的 60 秒（重新取通道/label）。
- **`monitor_error`**：`async_show_menu(..., menu_options=["monitor_again","init"], description_placeholders={"error": ...})`。
- **`monitor_busy`**：`menu_options=["monitor_start","init"]`（等 60 秒后可再试）；正文 `同一集成的另一个扫描或实时监测还没结束，请等它完成后再试。`
- **`monitor_no_tuya`** / **`monitor_no_channels`**：`menu_options=["init"]`（先解决前提问题）。
- 所有「退出」都可回 `init`；没有死路。`monitor_result` / `monitor_error` 都提供 `monitor_again`。

### 3.3 一次完整的用户操作

1. 设置 → 设备与服务 → 智好生活桥 → **配置** → **实时监测（按开关找通道）**。
2. 看说明：60 秒、38 通道（34 灯 + 4 帘）、现在去按开关、只读、**不会逐秒刷表**。
3. 点 **开始监测（60 秒）** → HA 进度框出现（固定文案：`现在去按墙上的开关…`）。
4. 用户去按墙上的开关（按一下再按回来也可以）→ 等 60 秒结束 → 自动出现结果页。
5. 结果页看：哪些 `cid · dp` 有反应、旧值→新值、`T+` 时间、次数、当前设备名 → 用户自己比对。
6. 可选 **再监测一次（60 秒）**，或 **返回 Options 菜单**。

---

## 4. 算法：60 秒 / 基线 / 变化判定 / 结果

### 4.1 预算与节奏

| 常量（建议） | 值 |
|---|---|
| `MONITOR_WINDOW_S` | **60.0** 秒 |
| `MONITOR_INTERVAL_S` | **1.0** 秒（每秒 1 轮） |
| 每轮读取 | **1 次** `tuya.scan_status(cids, deadline=deadline)` |
| cids | 38 通道的 cid 去重（真机 14 个） |

- `t0 = time.monotonic()`（task 起点）；`deadline = t0 + 60.0`。**loadModules 标签、基线、所有轮询都在这个 60 秒里**；到 deadline 后不再发起新的读取。
- 节拍：`next_tick = t0 + 1.0, t0 + 2.0, …`；一轮结束后 `await asyncio.sleep(max(0, next_tick - now))` 到下一 tick；**如果已错过 tick，下一个 tick 从 now+1 重新起算（跳过错过的，不补打、不连发）**。任一时刻最多一个 round 在跑。
- 一轮的 `scan_status` 的 `deadline` 传同一个窗口 deadline（快结束时它会提前把没读的标 `扫描超时`——不阻塞窗口）。
- 整个 task 在 `hass.async_add_executor_job` 里跑 tuya 的阻塞调用；event loop 不阻塞。
- 单位是真机 `status_many` 一次约 0.7s → 1 秒 1 轮可行；若某轮慢过 1 秒，跳过迟到 tick。**不保证严格 60 次**（`rounds_total ≤ 60`，以实际计）。
- 时钟/测试：`time.monotonic` 可用 fake 时钟替换（与现有 tests 一致）。

### 4.2 基线（Baseline）与「有效值」

- **基线 = 每个通道的第一笔有效读数**（不要求所有通道同一秒）；**基线本身不算变化**。
  - 第 1 轮（t0 后第一次 status）先读一次；没读到的通道，在之后第一次读到时填上它的基线（不报 old→new）。
  - 60 秒内一次有效读数都没拿到的通道 → 列为「没读到」（issue 行），不参与比较。
- **有效读数**：该轮 `dps[cid]` 是 dict，且 `str(dp)` 这个 key **存在**、值 **不是 None**。
  - `False` / `0` 是合法读数（「关」），**不能**把「没读到 / None」当 `False`。
  - 缺失（cid 没返回、key 没有、值为 None）→ 该轮这个通道**跳过**；保留上一次有效值，下轮回来再比。
- **归一化**（比较和显示都用归一化后的值）：
  - `light`：用现有 `truthy()` → `开` / `关`。
  - `curtain`：`str(raw).strip().lower()` → `open` / `close` / `stop`（原样小写显示）。
  - 其它值 → `str(raw)` 原样。
  - 归一化后相等（例 `True` 与 `1`）**不算变化**。

### 4.3 变化事件

- 对每个通道维护 `last`（上一个有效归一化值）。新读数 `new != last` → 记 **1 条变化事件**：`{t_s, before, after}`，`t_s = time.monotonic() - t0`（保留 1 位小数，显示 `T+{round(t_s)}s`；0–60）。
- 更新 `last = new`。**同一个通道来回变**（开→关→开）是 2 条事件，都要记；**不合并/不去重**。
- 每个 channel 汇总：
  - `count` = 事件数（次数）
  - `first_s` = 首次变化的 `t_s`
  - `last_s` = 最后一次变化的 `t_s`
  - `events`（按时间顺序的 `{t_s, before, after}`）
  - `kind`、`type_label`、`cid`、`dp`、`device_name`（当前 name）、`aid`
- **只在有事件的通道出现在结果里**；没有变化的通道不列（顶部只给汇总数）。
- 秒数显示：每事件 `@T+32s`；首次时间 `首次 T+32s`；重复次数 `共 3 次`。
- 结果还显示：`开始 HH:MM:SS` / `结束 HH:MM:SS`（HA 本地时区）、窗口 `60 秒`、通道数 `38`、`有效轮询 {rounds_ok} / {rounds_total} 轮`。

### 4.4 结果排序、分组、上限

- **按 cid 分组**：组标题 = `{type_label} {cid}` + 类型（`light` / `curtain`）。
  - 组顺序 = **组内最早变化时间升序**（最早动的组在前）；并列按 cid 升序。
  - 组内按 `dp` 数值升序（dp24 → dp27；帘只有 dp1）。
- 每条通道行包含：`dp`、变化序列（旧→新 + `@T+Ns`）、次数、首次时间、当前设备名 + aid。
  - 例：`- dp24　开→关 @T+33s；关→开 @T+34s　｜2 次｜首次 T+33s｜设备：客厅主灯（light_a4c138af97774bfb_24）`
- **展示上限**（一次结果正文不要无限长）：
  - 最多列 **20 个有变化的通道**；超出的通道只给汇总：`…另有 {n} 个有变化的通道未列出（共 {m} 个 / {e} 次变化）。`
  - 每个通道最多列 **6 条事件**；超出：`…另有 {n} 次未列出。`
  - 顶部**总数仍是真实值**（不受展示上限影响）。
  - 展示上限常量建议放 module 顶部（`MONITOR_MAX_CHANNELS=20`、`MONITOR_MAX_EVENTS=6`）。

### 4.5 汇总/状态返回值（建议形状）

```
MonitorOutcome:
  started_wall_dt / ended_wall_dt
  duration_s (≈60)
  channels: list[MonitorChannel]      # 38（含 kind,cid,dp,type_label,device_name,aid）
  rounds_total / rounds_ok / rounds_partial / rounds_failed
  events: list[ChangeEvent]           # 全部（未截断；截断只发生在显示）
  changed: list[ChangedChannel]       # 有变化的通道，带 count/first_s/last_s/events
  unread_channels: list[通道 key]     # 60s 内从未读到有效值
  baseline_missing: list[key]         # 第 1 次没读到、后来补上基线的（可选）
  issues: list[str]
  all_failed: bool
  last_error: str | None
  load_ok: bool
```

（字段名不强绑验收；验收看的是结果文案/计数/只读。）

---

## 5. 文案（zh-Hans；en 同义、三处同 key）

> `strings.json` + `translations/zh-Hans.json` + `translations/en.json`。新增 step 的 key 与占位符见下；计数/时间/列表由 `description_placeholders` 带入。

### 5.1 `init` 菜单

- `options.step.init.menu_options.monitor` → `实时监测（按开关找通道）`

### 5.2 说明页（step `monitor`，菜单）

- title：`实时监测：按墙开关找通道`
- description（占位符 `{channels}` / `{light_channels}` / `{curtain_channels}`，真机 38 / 34 / 4）：

```
60 秒内每秒读一次网关 Zigbee 的 {channels} 个已知通道：
· 灯通道 {light_channels} 个：dp24–27
· 开合帘电机 {curtain_channels} 个：dp1

点「开始监测」后，去按墙上的开关（按一下再按回来也可以）。60 秒后自动给结果：哪个通道的 dp 有变化、旧值→新值、第几秒变的，都会列出来，你自己比对。

只读：不改设备表、不改轮询参数。监测期间 Tuya 轮询 / 控制会被推迟最多约 60 秒（KNX 不受影响）。
HA 的进度框只显示固定文字，不会逐秒刷表；结果在 60 秒结束后一次显示。
```

- `menu_options.monitor_start` → `开始监测（60 秒）`
- `menu_options.init` → `返回 Options 菜单`

### 5.3 进度（`options.progress.monitoring`，临时固定文案）

```
正在实时监测（约 60 秒）… 现在去按墙上的开关，按一下再按回来也可以。60 秒后自动显示有反应的通道；关闭本窗口会取消监测。
```

- `options.step.monitor_start.title` → `正在实时监测…`（description 可留空/同一句短说明）。
- **固定文案，无参数、无计时器、无百分比**；不要假装「已监测 12 秒」之类的动态进度。

### 5.4 结果（step `monitor_result`，菜单；description = `{result}`）

- title：`实时监测结果`
- `menu_options.monitor_again` → `再监测一次（60 秒）`
- `menu_options.init` → `返回 Options 菜单`

`{result}` 有变化时：

```
实时监测结果 · 60 秒 · 38 通道 · 有效轮询 58 / 60 轮
开始 20:11:30 · 结束 20:12:30

6 个通道有反应（共 8 次变化）：

四路复合开关 a4c138af97774bfb · light
- dp24　开→关 @T+33s；关→开 @T+34s　｜2 次｜首次 T+33s｜设备：客厅主灯（light_a4c138af97774bfb_24）
- dp25　关→开 @T+38s　｜1 次｜首次 T+38s｜设备：四路复合开关 a4c138af97774bfb · dp25（light_a4c138af97774bfb_25）
- dp26　开→关 @T+32s；关→开 @T+38s　｜2 次｜首次 T+32s｜设备：…
- dp27　关→开 @T+38s　｜1 次｜首次 T+38s｜设备：…

四路复合开关 a4c1385d4b65544f · light
- dp24　关→开 @T+38s　｜1 次｜首次 T+38s｜设备：…
- dp25　关→开 @T+38s　｜1 次｜首次 T+38s｜设备：…

{issues}

只比较这 38 个已知 Zigbee 通道；没列出的通道 60 秒内没有检测到变化。
```

（上面数字是 2026-12-22 临时 95 秒监听那 8 条变化的示意，**不是本轮实测**；60 秒窗口下时间会不同。）

`{result}` 没有变化时：

```
实时监测结果 · 60 秒 · 38 通道 · 有效轮询 60 / 60 轮
开始 20:11:30 · 结束 20:12:30

没有检测到变化。

{issues}

只比较这 38 个已知 Zigbee 通道；没列出的通道 60 秒内没有检测到变化。
```

- `{issues}` 为空时不留空行；**空的 issues 不要显示「无错误」之类的假话**。
- 结果页永远是 `monitor_result` 菜单（含 `monitor_again` / `init`）；**没有变化也用这个菜单**。

### 5.5 其它状态（都是菜单）

| step | title | description | menu |
|---|---|---|---|
| `monitor_busy` | `已有扫描 / 监测在进行中` | `同一集成的另一个扫描或实时监测还没结束，请等它完成后再试。` | monitor_start / init |
| `monitor_no_tuya` | `未配置 Zigbee 网关` | `集成没有 Tuya 局域网凭据（GW_DEV / localKey），无法读取 Zigbee 通道。请先到「重新配置」补齐 Tuya 项。` | init |
| `monitor_no_channels` | `没有可监测的通道` | `设备表里还没有可监测的 Zigbee 通道（灯 dp24–27 或开合帘电机 dp1）。请先到「扫描网关设备」添加灯 / 帘。` | init |
| `monitor_error` | `实时监测失败` | `实时监测没有拿到可用的读数：{error}。请稍后重试。` | monitor_again / init |

`{error}` 的两种取值（代码拼接）：

- 全失败：`基线读取失败：60 秒内没有任何一次成功的 status 读取（{last_error}）。`
- 只有基线（之后全失败）：`只拿到基线，之后没有一次成功的轮询（{last_error}）。`

### 5.6 `{issues}` 文案

```
⚠ 部分轮询失败：{partial_rounds} 轮只读到部分通道（{cids} 缺）；缺失轮次已跳过，不当成「关」。
⚠ 这些通道 60 秒内没读到（没有参与比较）：{list}。
⚠ 基线缺 {n} 个通道，改用它第一次读到的值作基线：{list}。
⚠ loadModules 读取失败：{err}。类型名不可用，用当前设备名代替。
⚠ 只显示前 20 个有变化的通道；共 {n} 个通道 / {m} 次变化。
⚠ 每通道只列前 6 次；另有 {n} 次变化未列出。
```

- 这些行只在对应情况出现；`{list}` 每项形如 `四路复合开关 {cid} · dp24` 或 `开合帘电机 {cid}`。
- 部分失败（有成功轮 + 有失败轮）→ 出结果 + `部分轮询失败` 行；**不把缺轮当 0/关**。
- 一轮完整读到（所有 38 通道）→ 无 issue。

---

## 6. 只读、锁、并发与失败边界

### 6.1 只读与状态

- 整个 monitor 只能读：`tuya.scan_status` / `gateway.load_modules_detailed`。**不写** `entry.options`、`entry.data`、`devices`、设备/实体注册表、coordinator state / `_poll_index`；不调 `set_dp`。
- 不调 `query_knx` / `control_knx`，不调 `subdev_query`，不配网、不加设备。
- 除新增 step / 菜单 / 翻译 / `monitor_in_progress` flag 外，**不改 scan 流程与 scan 的输出**。

### 6.2 Tuya 锁（关键取舍）

- **整段 60 秒窗口持有 `runtime.tuya_coord._io_lock`**（Tuya coordinator `_run` 用的同一把 asyncio.Lock），并在 `finally` 释放。
  → 期间 Tuya 的 20 秒轮询、Tuya 实体控制（`async_execute`）被推迟，最多约 60 秒；它们**不会失败**（只是等锁）。**KNX 轮询/控制不受影响**。
- 每轮实际读的 `tuya.scan_status(...)` 内部还会拿 `TuyaLocal._io_lock`（threading.RLock，scan 同一把）→ 与 scan 完全同一串行规则；**不新建第二个 TuyaLocal / 不新开并发 6668 会话**。
- 窗口结束/异常/取消 → 释放两把锁 + 复位 flag；释放后 coordinator 下一轮轮询自动恢复。
- 如果 `runtime.tuya_coord` 不存在但 `runtime.tuya` 在（仅极端），至少每轮 `scan_status` 自带的 `TuyaLocal._io_lock` 串行；设计上的目标是**独占窗口**。
- 取消：用户关闭对话框 → HA cancel progress task → 我们的 task `finally` 复位 `monitor_in_progress` / 释放锁 / 不写任何 options；不留后台任务。

### 6.3 并发守卫

- 复用 per-entry 的 `runtime.scan_in_progress` 作为「网关采样忙」旗标（scan 已用它）：
  - monitor 启动前：`scan_in_progress` 为真 → `monitor_busy`（不排队）。
  - monitor 期间置真；结束/失败/取消 finally 复位。→ scan 的 `async_step_scan` 现有检查也会挡住；两边互斥。
  - 同一个 monitor 再点开始：`_monitor_task` 非 None / 未 done → 继续 progress（不会起第二个 task）。
  - 现在两个 OptionsFlow 实例同时进来也一样被 flag 挡住。
- 若想更清晰，可把 flag 改名为 `sampling_in_progress`（`scan` 与 `monitor` 共用），或以新增 `monitor_in_progress` + 让 scan 也检查；**两种都行，但必须互斥**。

### 6.4 失败 / 空态边界

| 情况 | 处理 |
|---|---|
| 无 Tuya 凭据（`runtime.tuya is None`） | `monitor_no_tuya`；不发起任何 `scan_status` |
| 设备表里没有 38 类通道（0 个） | `monitor_no_channels`；不发起任何 `scan_status` |
| 另一个 scan/monitor 在跑 | `monitor_busy`；不排队 |
| 60 秒内一次有效读数都没有（基线失败） | `monitor_error`（`基线读取失败：…`），不出结果页 |
| 只有基线、之后全失败 | `monitor_error`（`只拿到基线…`），不出结果 |
| 部分轮次/部分 cid 没读到（有成功读数） | 结果照出；issues 写 `部分轮询失败…`；缺值不当 0/关 |
| 某些通道 60 秒内一直没读到 | 仍出结果（其他通道）；issues 列「没读到」；不伪造变化 |
| 全部轮次都正常、没有变化 | 结果页 `没有检测到变化`，仍显示统计与菜单 |
| 用户关掉对话框 / 取消 | 取消 task、释放锁/flag、不写；无残留任务 |
| 60 秒到点（deadline） | 立刻停止发新读取；已完成的事件照常显示；在途那次读完后结束 |
| `loadModules` 失败 | 不阻断；类型名回退设备名 + issue 行 |
| `scan_status` 抛异常 | 该轮记为 failed（不崩）；全失败 → `monitor_error`；部分失败 → issues |

---

## 7. 未验证 / 待确认（诚实清单）

- 本设计基于 Chief 2026-12-22 的 95 秒临时监听实测（14 cid、每 1.1s、8 条变化）与当前 45 实体状态；**新的 60 秒监测流程还没有实现，未在真机跑过**。
- HA 前端进度框在 60 秒期间的观感（是否一直转圈、浏览器会不会断）未实测；HA 的 OptionsFlow progress 只能给固定文字是既有行为。
- `runtime.tuya_coord._io_lock` 整窗独占 60 秒后，20 秒 Tuya 轮询/控制被推迟的实际表现（会不会有 coordinator 日志/重试）未实测；只按现有锁结构推断。
- 「每秒 1 轮」在真机 `status_many` 0.7s 的基础上的实际轮数/抖动未测；设计为 1.0s tick 网格 + 跳过错过的 tick。
- 每秒读 14 cid 的 `scan_status` 连续 60 次（约 60 次 6668 会话）对网关的压力、是否掉线未验证。
- 4 个帘 dp1 的 `open/close/stop` 状态变化是否真会随墙开关变，未验证（它们现在是 open）。
- 结果文本在 HA 前端长 placeholder 的换行/排版（最多 20 通道 × 6 事件）未实测；上限按文本量估。
- 其它既有未验证项沿用 `docs/acceptance*.md` / `docs/test-report*.md`。

## 8. 待答问题（无阻塞）

已定取舍（Chief 可改）：

1. 入口放 `init` 菜单第 4 项（`scan` 之后）；菜单变 5 项 + 完成。
2. 通道**从 `options.devices`** 取已添加的 38 个（不是 scan 的 addable 候选）。
3. 类型标签复用 `loadModules`（可调 1 次，不重试，失败回退设备名）；不猜房间。
4. 60 秒从 task 起点计（含 loadModules 标签、基线、轮询）；1.0s tick 网格、错过不补。
5. 整段窗口独占 `runtime.tuya_coord._io_lock`；Tuya 轮询/控制被推迟最多约 60s，KNX 不受影响。
6. 结果页不是表单，是 `monitor_result` 菜单；最多展示 20 个变化通道，每通道最多 6 条事件。
7. 变化按 `T+Ns` 相对秒 + 顶部 `HH:MM:SS`；按 cid 分组，组按最早变化时间排序。
8. 无变化也显示 `没有检测到变化`；`monitor_error` 只在「有效读数不够（基线失败/只拿到基线）」时出现。

---

## 9. 可判定验收清单（U-01 … U-64）

> 编号 `U-01` 起；`grep -c '^- \[ \] \*\*U-' docs/design-monitor.md` 可数。每条可测（自动 / 静态 / 手工）。

### A. 入口 / 流程 / 状态（U-01 … U-16）

- [ ] **U-01** `Options init` 菜单恰 **5 个菜单项 + 完成**，顺序 = 轮询参数 / 设备表 / 扫描网关设备 / **实时监测（按开关找通道）** / 从 config.yaml 导入导出 / 完成；新项 `monitor` 在 `scan` 之后，中文标签恰为 `实时监测（按开关找通道）`（en 有对应文案）；**没有**第 7 项。旧 S-01 的「4 项 + 完成」由本条更新。
- [ ] **U-02** 选 `monitor` → 进 `monitor` 说明菜单（`async_show_menu`，不立刻开始轮询）；title 为 `实时监测：按墙开关找通道`；此时没有创建 `scan_status` task。
- [ ] **U-03** 说明页 description 含动态计数占位符：`{channels}`/`{light_channels}`/`{curtain_channels}`（真机 38 / 34 / 4）；文案含 `去按墙上的开关`、`60 秒`、`只读`、`不会逐秒刷表`/`60 秒结束后一次显示`。
- [ ] **U-04** 说明页菜单恰 2 项：`monitor_start` 文案 `开始监测（60 秒）`、`init` 文案 `返回 Options 菜单`；没有其它输入框。
- [ ] **U-05** 点开始 → 返回 `SHOW_PROGRESS`：`step_id="monitor_start"`、`progress_action="monitoring"`、`progress_task=<task>`（不是把 60 秒 `await` 在步骤里）；`options.progress.monitoring` 含 `现在去按墙上的开关` 与 `关闭本窗口会取消监测`。
- [ ] **U-06** task 完成后 → `async_show_progress_done(next_step_id="monitor_result")` → `monitor_result` 菜单；菜单恰 `monitor_again`（`再监测一次（60 秒）`）与 `init`（`返回 Options 菜单`）。
- [ ] **U-07** `monitor_result` 顶部含：`60 秒`、`38 通道`、`有效轮询 {rounds_ok} / {rounds_total} 轮`、`开始 HH:MM:SS`、`结束 HH:MM:SS`、变化通道数/总次数。
- [ ] **U-08** 无变化结果：正文含 `没有检测到变化`，无分组行；仍显示统计与两个菜单项；不是 error 态。
- [ ] **U-09** `monitor_again` → 新的 60 秒（旧 outcome/events 清空、新 task），不会复用上次结果；`init` → 回 Options 首页菜单；result/error 都能走。
- [ ] **U-10** 结果只在 60 秒结束后一次显示（无逐秒 UI / 无 WebSocket / 无新增 HTTP endpoint）；progress 文案是固定文字，没有动态计时/百分比。
- [ ] **U-11** `monitor_busy`：`runtime.scan_in_progress` 为真或另一个 monitor 在跑 → 提示 `同一集成的另一个扫描或实时监测还没结束`，不排队、不新起 task、不抛异常。
- [ ] **U-12** `monitor_no_tuya`：`runtime.tuya is None`（或 GW_DEV/localKey 空）→ 文案含 `GW_DEV`/`localKey`；菜单只有 `init`；**不发起任何** `scan_status`。
- [ ] **U-13** `monitor_no_channels`：没有可监测通道（0 个）→ 文案指向「扫描网关设备」添加灯/帘；菜单只有 `init`；不发起任何 `scan_status`。
- [ ] **U-14** `monitor_error`：无有效读数 → title `实时监测失败`；description 含 `实时监测没有拿到可用的读数` 与 `{error}`；`{error}` 在基线失败时为 `基线读取失败：…`；菜单 `monitor_again` / `init`。
- [ ] **U-15** 所有出口都有去路：`monitor_result` / `monitor_error` 有 `monitor_again` + `init`；`monitor_busy` 有 `monitor_start` + `init`；`monitor_no_tuya` / `monitor_no_channels` 有 `init`。
- [ ] **U-16** 原有 `params` / `devices` / `scan` / `yaml` 流程保持可用、行为不变（入口菜单只多了一项）。

### B. 通道 / 来源 / 标签（U-17 … U-30）

- [ ] **U-17** 监测通道从**当前 `options.devices`** 派生：`light` 用 `state_dp or dp` ∈ {24,25,26,27}；`curtain` 用 `state_dp or dp` == `1`。当前 45 台 → **38 通道 = 34 light + 4 curtain**。
- [ ] **U-18** 排除其它：无 cid 的 KNX 设备（6 climate + 1 fan）、类型不是 light/curtain、帘的 dp2/3、灯的其它 dp；按 `(kind,cid,dp)` 去重；未加入设备表的 addable 通道不监测。
- [ ] **U-19** 参与轮询的 cid 去重 → 真机 **14** 个；每轮**只 1 次** `tuya.scan_status(cids, deadline=窗口 deadline)`（不是 38 次 per-channel 调用）；只读 38 个 `(cid,dp)` 的 dps，其它返回的 dp 忽略。
- [ ] **U-20** 不调用 `subdev_query`；不把已 scan 的 addable / ignored 当监测源；monitor 的通道=设备表里的已添加通道（34 灯 = 10 cid：6×4 + 2×3 + 2×2；4 帘 = 4 cid）。
- [ ] **U-21** 类型 label 复用 loadModules+discovery helpers（`is_zigbee_module` / `cid_from_name` / `classify_type` / `type_short_label`）；组标题 `四路复合开关 <cid>` / `开合帘电机 <cid>`，通道 label `四路复合开关 <cid> · dp24`。
- [ ] **U-22** monitor 开头调 **1 次** `gateway.load_modules_detailed()`（executor + `runtime.knx._io_lock`）取 type label；**失败不阻断**：type_label 用当前设备名兜底 + issues 行 `loadModules 读取失败`；不进入重试循环。
- [ ] **U-23** 不用 KNX 的 `name`/`position`、`room_name` 生成任何房间文案；所有 label 只有 type 短名 + cid（或设备名）。
- [ ] **U-24** 每个变化通道行带**当前设备名** + `aid`（在设备表里改名后，结果里显示新名）；可在结果里认出现有设备。
- [ ] **U-25** 未配 Tuya 或 0 通道时先走 U-12/U-13，**不**发起 `scan_status`、**不**调 loadModules。
- [ ] **U-26** 只读：全程不改 `entry.options` / `entry.data` / `options.devices` / 设备与实体注册表 / coordinator state / `_poll_index`；不调 `set_dp`；不调 `query_knx` / `control_knx`。
- [ ] **U-27** 不配网、不扫 KNX、不加设备；manifest 仍只有 `tinytuya==1.22.0`；无新依赖 / 无 bemfa / 无 paho / 无自定义 CSS、前端资源。
- [ ] **U-28** 通道集合在开始时冻结：本次窗口内别处改设备表不影响本次的 38 通道；下一次「开始监测」重新取。
- [ ] **U-29** 34 灯通道全部被覆盖（含原来的 26 个 light + 新 8 个 light），4 个帘全被覆盖；**没有**其它通道；任何通道只在结果中出现一次。
- [ ] **U-30** 组标题带类型（type_label + cid）并标 `light` / `curtain`；不会把 curtain 的 dp1 当 light 通道。

### C. 基线 / 变化判定 / 结果（U-31 … U-47）

- [ ] **U-31** 窗口：`t0` = task 起点，`deadline = t0 + 60.0`；loadModules 标签、基线、轮询都算在 60 秒内；到点后不再发起新读取；事件 `t_s ∈ [0,60]`。
- [ ] **U-32** 基线 = 每个通道的第一笔有效读数（第一笔有效可来自之后某轮）；**基线本身不产生事件**；60 秒内没有任何有效读数的通道进「没读到」（issue），不参与比较。
- [ ] **U-33** 有效 = `dps[cid]` 里 `str(dp)` 这个 key 存在且值 not None；`False`/`0` 是合法「关」；缺失（cid 没回、key 没有、None）→ 该轮跳过，**不**当「关/0」。
- [ ] **U-34** 归一化比较：light truthy → `开` / 否则 `关`；curtain → `open`/`close`/`stop` 小写原样；归一化相等（`True` vs `1`）不算变化。
- [ ] **U-35** 每次状态转移记 1 条事件 `{t_s,before,after}`；channel 汇总 `count` = 事件数、`first_s`、`last_s`、按时间排序的 events；来回变（开→关→开）记 2 条不合并。
- [ ] **U-36** 每条变化通道行包含：dp、变化序列（旧→新 + `@T+Ns`）、次数、首次时间、当前设备名 + aid；组标题/行里有 cid 与 type。
- [ ] **U-37** 按 cid 分组：组顺序 = 组内最早变化时间升序（并列按 cid）；组内 dp 数值升序；组标题 `{type_label} {cid} · light|curtain`。
- [ ] **U-38** 只显示有变化的通道；没变化的不列；顶部 `{changed_channels} 个通道有反应（共 {change_count} 次变化）` 的数字与明细一致。
- [ ] **U-39** 多次事件有正确展示（例 `开→关 @T+33s；关→开 @T+34s`，`2 次`、`首次 T+33s`）；同一通道倒回旧值也照记。
- [ ] **U-40** 无变化时显示 `没有检测到变化`；无分组行；仍显示统计与 `monitor_again`/`init`；不显示 `monitor_error`。
- [ ] **U-41** 1.0s tick 网格：`next_tick += 1.0` → `sleep` 到 tick；错过的 tick **跳过不补**，不连发；同一时刻至多 1 个 round 在跑；`rounds_total ≤ 60`（含基线）。
- [ ] **U-42** `rounds_total` / `rounds_ok` / `rounds_partial` / `rounds_failed` 与实现一致（`rounds_ok` 至少有一次有效通道读数；`rounds_partial` 有 cid 缺失；`rounds_failed` 无任何有效）；`有效轮询 {ok}/{total}` 显示同数。
- [ ] **U-43** 每轮的 `scan_status` 走 `hass.async_add_executor_job`，event loop 不阻塞；不 sleep 在 executor 里，不在 event loop 直接调 tinytuya。
- [ ] **U-44** 部分缺失：某轮 cid 缺失 → 该轮该通道跳过（保留上次有效值）；**不记变化、不记关**；汇总出 `部分轮询失败…` issue 行；不影响其它通道/其它轮。
- [ ] **U-45** 全失败（60 秒内 0 次有效读数）→ `monitor_error`，`{error}` 含 `基线读取失败`；`monitor_result` 不出现。
- [ ] **U-46** 只有基线、之后全轮失败 → `monitor_error`（`只拿到基线…`）；有 ≥2 次有效轮且部分失败 → 正常结果 + issues。
- [ ] **U-47** 展示上限：最多 20 个变化通道；每通道最多 6 条事件；超出有 `…另有 N 个` / `另有 N 次` 提示；顶部总数仍为真实值；`changed_channels` 计数不受截断影响。

### D. 锁 / 并发 / 取消（U-48 … U-56）

- [ ] **U-48** 60 秒窗口整段持有 `runtime.tuya_coord._io_lock`（与 TuyaCoordinator `_run` 同一把 asyncio.Lock）→ 期间 Tuya 20s 轮询 / Tuya 控制被推迟（最多约 60s），不失败；KNX 轮询不受影响。
- [ ] **U-49** 每轮 `tuya.scan_status` 内部 `TuyaLocal._io_lock`（RLock）仍生效（和 scan 同一把）；不新建 TuyaLocal、不并发第二条 6668 会话。
- [ ] **U-50** 正常结束/异常/取消都在 `finally` 释放锁 + 复位 `scan_in_progress`；释放后 Tuya coordinator 的下一轮轮询恢复（不会永久卡）。
- [ ] **U-51** 用户关闭对话框（cancel progress task）→ task 取消 → 锁/flag 复位、无 options 写入、无残留 monitor task、无 "Task was destroyed" 警告。
- [ ] **U-52** 并发互斥：`scan_in_progress` 在 monitor 全窗口为真；此时再开 scan 得到 `scan_busy`，再开 monitor 得到 `monitor_busy`；同一个 flow 内重复点开始不会起第二个 task。
- [ ] **U-53** monitor 期间 Tuya 实体可能暂时是旧状态（没有新轮询），但**不被置 unavailable**、不产生失败状态；窗口结束后轮询恢复。
- [ ] **U-54** monitor 结束后 `entry.options` / `entry.data` / 两个 poll interval / `options.devices` **deep-equal 原样**（没有任何写）。
- [ ] **U-55** 只读 RPC 只包括 `gateway.load_modules_detailed` 与 `tuya.scan_status`/status；不调用 `subdev_query`、`query_knx`、`control_knx`、`set_dp`。
- [ ] **U-56** 60 秒后正常结束且 `_monitor_task` 置 None；连续多次 monitor 不累积旧 outcome / 定时器 / 悬挂 task。

### E. 文案 / 翻译 / 文档（U-57 … U-64）

- [ ] **U-57** 新增文案在 `strings.json` + `translations/zh-Hans.json` + `translations/en.json` 三份同 key 同占位符；新增 step key（monitor / monitor_start / monitor_result / monitor_error / monitor_busy / monitor_no_tuya / monitor_no_channels）与 `progress.monitoring` 都有。
- [ ] **U-58** 新增文案完整包含：说明页的 3 个计数占位符/「去按墙上的开关」/「60 秒后一次显示」；progress 的「现在去按墙上的开关」「关闭本窗口会取消」；结果页的有没有变化两套文案；issues 6 种；menu 文案。
- [ ] **U-59** 无硬编码设计令牌 / 自定义 CSS；只用 HA 原生 menu / progress / menu list；无新增前端资源；全部文案走翻译。
- [ ] **U-60** 不改 `docs/design-discovery.md`、`docs/design-scan2.md`；本文只更新 S-01 菜单项数与新增 U 条。
- [ ] **U-61** 不改 scan / scan_select / scan_result 的现有行为与翻译（除 init 菜单多一项外）；旧 59+54 条验收不受破坏。
- [ ] **U-62** 不新增 HTTP endpoint / WebSocket / event；所有 UI 都是 HA OptionsFlow step。
- [ ] **U-63** 结果文本受 §4.4 上限控制（最长 20 通道 × 6 事件 + 6 条 issues），不会无限增长；超限有提示。
- [ ] **U-64** 未验证项写进文档（§7）；实现完成后不得把未测的真机结果/锁行为写成「已验证」。

### 合计

- **64 条**（A 16 · B 14 · C 17 · D 9 · E 8）。核对：`grep -c '^- \[ \] \*\*U-' docs/design-monitor.md` → `64`。
- 关键 12 条：**U-01、U-05、U-17、U-19、U-21、U-32、U-34、U-37、U-44、U-45、U-48、U-51**。

---

## 10. 对旧文档的影响 / 参考

- 只改旧设计 `docs/design-discovery.md` 的 **S-01 菜单项数**（4 项 + 完成 → 5 项 + 完成）；其余旧条仍有效。**旧文档文本本轮未改**（按 Chief 要求只新增文档）。
- 参考：`docs/design-discovery.md`（扫描流程 / progress / `_io_lock` / 60 秒预算 / 翻译）、`docs/design-scan2.md`（loadModules 类型 label / 通道模型 / 组 label）、`docs/design.md`（实体与 `state_dp` 语义）。
- 实现参考位置：`config_flow.py` 的 `ZshBridgeOptionsFlow.async_step_init`（菜单）/ `async_step_scan`（progress task 套路）；`discovery.py` 的 `type_short_label` / `classify_type` / `candidate_label` / `scan_status` 返回形状；`coordinator.py` 的 `ZshCoordinator._run` / `TuyaCoordinator._async_update_data`（同一把 `_io_lock`）；`__init__.py` 的 `ZshBridgeRuntime`（`scan_in_progress` flag）。
- 真机数据来源：Chief 2026-12-22 临时 95 秒监听（14 cid、每 1.1 秒、8 条变化）与当前 45 实体 = 6 climate + 1 fan + 34 light + 4 cover。
