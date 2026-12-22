# zsh_bridge HA 集成 · 扫描网关 Zigbee 设备并批量添加灯 · 设计

> 阶段 1 设计交付 · 2026-12-22 · 桥设（UI 设计）
> 基线：`custom_components/zsh_bridge` @ `fd45768`（`docs/design.md` 118 条验收）
> 仓库整理注（2026-12-22）：旧 standalone 包/旧测试已从仓库删除；本文中的旧路径是当时背景，当前结构见 README。
> 增量更新：`loadModules` 补全扫描（8 灯 + 4 帘电机）见 [`docs/design-scan2.md`](design-scan2.md)；其 §1.4 列出的旧条以 T 条为准，其余 59 条仍有效。
> 本轮只写这一份文档：不改代码 / config / secrets，不 commit / push。阶段 2 由桥栈按本文实现。

---

## 0. 一句话方案

现有 `Options（配置）` 的 `init` 菜单（轮询参数 / 设备表 / 从 config.yaml 导入导出 / 完成）新增第 3 项 **「扫描网关设备」**：

1. `subdev_query` 取在线 Zigbee 节点（**无响应重试 3 次**）**∪** 设备表里已配置的 cid（补查不在 online 列表里的 `sfdd灯`）；
2. 逐个 cid 读 dps，把 **dp24–27** 的通道列出来（dps 的**键**出现即算，不看值）；
3. 已有设备的 `(cid, dp)` 标「已添加」不可再选，剩下的作为候选，用 HA 原生 `SelectSelector(multiple=True, mode=LIST)` 多选（另给一个「全选」勾选框）；
4. 提交后每个选中通道 = 一条 `type=light` 的设备记录（`cid`、`dp`、`state_dp=dp`、aid 自动生成）；`async_create_entry` → `OptionsFlowWithReload` 自动 reload → HA 里立刻多出对应的 light 实体。

只读扫描 + 用户显式勾选：**不配网、不扫 KNX、不自动加、不改已有 8 台设备、不改轮询参数。**

---

## 1. 背景 / 目标 / 非目标

### 1.1 现状（用户提问 → 事实）

- 用户：「为什么只有一个灯，其他的灯呢，怎么能自动识别到所有灯」；确认方案后：「按建议做吧」。
- 现在 entry 的 `options.devices` 只有从旧 config 导入的 **8 台**（6 climate + 1 fan + 1 light）；灯只有 1 条 `sfdd灯`（Tuya dp25）。
- HA 集成的 Options **没有扫描功能**（`docs/design.md` 早期把「扫描设备」写在了本轮范围外）。
- 网关的 `subdev_query` 实测：15 个在线 Zigbee 节点，其中 7 个是继电器面板，共 **24 个 dp24–27 通道**，都不在设备表。
- 已配置的 `sfdd灯` 的 cid（`a4c1389f8a38d578`）**不在 online 列表里**，但 `status` 能读到 dps（24 和 25），现在只配了 25 → 扫描要补查已配置 cid，并把 24 也列为未添加候选。
- `subdev_query` 时好时坏（第一次「无响应」，第二次才 15 个）→ 扫描必须重试，**不能一次失败就当空结果**。

### 1.2 本轮要做的

- `Options init` 菜单新增「扫描网关设备」入口；**扫描 → 结果 → 勾选 → 保存 reload** 全流程。
- 扫描规则：`online cid ∪ 已配置 cid`；`subdev_query` 重试；dps 失败/超时的表现；dp24–27 通道识别；已添加判定；同 cid 多通道。
- 批量添加：aid/name 自动生成、重复防护、已有设备/轮询参数不动、保存后 reload。
- 成功 / 部分成功 / 空 / 全部已添加 / 失败 / 忙 / 未配置 Tuya 全部有明确文案与去路。
- 验收清单（本文 §11，S-01 起）。

### 1.3 明确不做

- **不配网**：不调配网、不发现未入网设备、不绑子设备。
- **不扫 KNX**：不调 `loadModules` / `queryKnx` / `controlKnx`；不列 KNX 模块（旧 Web 版的 KNX 扫描不带回来）。
- **不自动加**：不启动时自动加 24 个灯、无后台定时扫、无扫描缓存落盘、不「发现即添加」；每次都要用户勾选提交。
- **不猜名字**：不按房间/网关节点名推断设备名；不自动映射 dp 语义（dp24–27 就是「继电器通道」这个事实，没有别的语义）。
- 不改已有设备（aid / name / 映射 / 排列顺序）、不改轮询参数、不删除设备。
- 不改旧 standalone 代码（已从仓库删除）、不新增依赖、不加自定义 CSS/前端资源。
- 不改 `docs/design.md`（本文是增量规格；与它冲突的地方以本文为准，见 §10）。

### 1.4 与既有设计的关系

- `docs/design.md` §1.2「扫描不在范围」、§14 待答里的「是否需要扫描」→ **由本文取代（仅限「扫描网关设备 + 批量添加灯」这一块）**。
- `docs/design.md` **D-01** 写「Options 首页菜单有 3 项 + 完成」→ 现在是 **4 项 + 完成**（新增「扫描网关设备」；由 **S-01** 取代）。
- 除 D-01 的菜单项数由 S-01 更新外，其余 117 条继续有效：`self.config_entry`、`OptionsFlowWithReload`、无 update listener、翻译走 `strings.json` + `translations/{zh-Hans,en}.json`、aid 创建后不可改、`unique_id = f"{entry.entry_id}_{aid}"`、同一 `DeviceInfo` 方案、无硬编码设计令牌。

---

## 2. 真机数据（2026-12-22，Chief 在 HA 的 192.168.1.3 网关实读）

> 以下数字来自 Chief 的实机探测；**本设计没有再跑一次实机扫描**（本轮不改代码）。

### 2.1 在线节点与继电器通道

`subdev_query`（重试后）→ **15 个在线节点**；其中 **7 个继电器面板 = 24 个 dp24–27 通道**：

| cid | dp24–27 通道 | 说明 |
|---|---|---|
| `d7b4487a75` | 24 / 25 / 26 | 3 路 |
| `169fd3c47d` | 24 / 25 / 26 | 3 路 |
| `5548ec323b` | 24 / 25 / 26 / 27 | 4 路 |
| `99163aeec8` | 24 / 25 | 2 路 |
| `a31786cdc5` | 24 / 25 / 26 / 27 | 4 路 |
| `d1ad90bba8` | 24 / 25 / 26 / 27 | 4 路 |
| `b12124372c` | 24 / 25 / 26 / 27 | 4 路 |
| `a4c1389f8a38d578` | 24 / 25 | **不在 online 列表**；已配置 `sfdd灯`（dp25），status 可读；dp24 未添加 |

- 在线 15 个 = 7 个继电器面板 + **4 个 `0-…` 空调类节点** + **4 个读不到 dps 的节点**。
- 「已配置 cid 补查」把 `a4c1389f8a38d578` 加进来 → 它的 dps 里有 24 与 25。

### 2.2 在这份真机数据上扫描应得到

| 项 | 值 |
|---|---|
| 扫描 cid 数 | **16** = 15 online ∪ 1 已配置（`a4c…` 不在 online） |
| 继电器通道总数 | **26** = 24（在线 7 面板）+ 2（a4c… 的 24/25） |
| 已添加 | **1** = `a4c1389f8a38d578 · dp25`（sfdd灯） |
| 可添加（未添加） | **25** = 24 在线通道 + `a4c… · dp24` |
| 非继电器 | 4 个 `0-…` 空调类（dps 可读但没有 dp24–27） |
| dps 读取失败 | 4 个在线 cid（读不到 dps） |

- 全选这 25 个 → 设备表 `8 → 33` 条，HA 主实体 `8 → 33` 个（新增 25 个 `light`，其余 8 个主实体不变）。
- 结果数字必须在 UI 上如实出现；不得把 25 写成 24（漏补查），也不得把失败 4 个当成「没有设备」。

---

## 3. 扫描规则（实现契约）

### 3.1 cid 集合 = online ∪ 已配置

```
online    = [n["cid"] for n in subdev_query 成功结果的 nodes]
configured = [str(d["cid"]).strip() for d in options["devices"] if d.get("cid")]
cids      = sorted(set(online) | set(configured))
```

- 来源必须是并集：已配置 cid **不要求**在 online 里（`sfdd灯` 的 cid 就不在）。
- 在线节点的 `name` 不用于默认设备名（见 §5.2），只用 cid。
- 去重、按 cid 字符串升序（`sorted`）逐个读——顺序确定，方便测试与超时定位。
- 若并集为空（没配 Tuya cid、online 也空）→ `scan_empty` 类空态：`扫描了 0 个 cid…`（不报错）。

### 3.2 `subdev_query` 重试（必须）

| 参数 | 值 |
|---|---|
| 总尝试次数 | **3**（1 次初试 + 2 次重试） |
| 重试间隔 | **1.5 秒**（`await asyncio.sleep(1.5)`；在 executor 之外等） |
| 成功条件 | `online_nodes_detailed()` 返回 `ok == True`（`nodes` 可为空）立即 break，不再多试 |
| 失败包括 | `无响应` / 返回格式无法识别 / 返回 Err / 抛异常，一视同仁地重试 |
| 全部失败 | `subdev_ok = False`，**不得显示「空结果」**；继续走已配置 cid 的补查——有候选 → `scan_result`（带 partial 警告），没候选 → `scan_error` |

逻辑：

```
for attempt in 1..3:
    ok, nodes, err = await hass.async_add_executor_job(tuya.online_nodes_detailed)
    if ok: break
    if attempt < 3 and 预算还有: await asyncio.sleep(1.5)
```

- 用 2026.8.3 里已经有的 `TuyaLocal.online_nodes_detailed()`（返回 `(ok, nodes, error)`）；不要改 `online_nodes()` 的既有语义。
- 3 次都失败时，最后错误原文放 `{error}`（例：`subdev_query 无响应`）。文案必须出现「**已重试 3 次**」。
- 重试间隔也计入 60 秒总预算（见 §3.3）。

### 3.3 dps 读取（`scan_status`，有 deadline，有补读）

| 参数 | 值 |
|---|---|
| 调用 | `runtime.tuya.scan_status(cids, deadline=<scan 起点 monotonic + 60.0>)` → `(dps_by_cid, errors_by_cid)` |
| 不用的 | 不用 `status_many`（它丢掉 errors，无法区分「没返回」和「读失败」） |
| 执行 | 阻塞调用一律走 `hass.async_add_executor_job`；**复用 `entry.runtime_data.tuya`**，不新建第二个 `TuyaLocal`/6668 会话 |
| 总预算 | **60 秒**，从点扫描的 monotonic 起算，**含** subdev 重试与 sleep |
| 到点 | 不再发起新 cid 读取；没读到的 cid 记 **`扫描超时`**（`scan_status` 自己就会这样标） |
| 补读 | 第一轮没拿到 dps 的 cid，**最多再试 1 次**（`SCAN_STATUS_RETRY = 1`），仅当剩余预算 ≥ `TUYA_TIMEOUT`（4 秒）时；仍无 → 按 `errors_by_cid` 或默认 `dps 读取失败` |
| 超时值 | 沿用 `TUYA_TIMEOUT = 4.0`（`TuyaLocal` 现有的 `timeout`/`socketRetryLimit=1`） |

- 第一轮/补读都可能有 **部分 cid 缺失**：缺失 = `cid not in dps_by_cid`。缺失 **不能静默丢掉**——进 issues 列表（见 §4.4），且不算「无通道」的成功空态。
- 失败原因两类（用 `scan_status` 的原文）：**`dps 读取失败`**、**`扫描超时`**。两条都要能出现在 issues 里。
- **锁的取舍（写清楚）**：`scan_status` 会持 `TuyaLocal._io_lock`（threading.Lock）直到结束；这期间 20s 的 Tuya 轮询 `status_many` 会等锁（被推迟，最多约 60 秒，不是错误）；KNX 轮询不受影响。不新开第二条 6668 连接。扫描结束/取消立刻释放。**这是有意的取舍，不新增锁、不并发读。**
- 扫描不写 coordinator 的 state、不动 `_poll_index` / 轮询时间戳。

### 3.4 继电器通道识别

- 只认「dps 的**键**」：`str(dp) in {"24","25","26","27"}` → 一个通道 `(cid, dp)`。
- 值是什么**不影响**识别：`False` / `0` / `None` / 字符串都算（灯关着也要列出来）。
- 其它 dp（如 1–10、101、102…）**不参与候选**，也不解释语义。
- 一个 cid 有几个命中 dp 就是几个通道（**不按 cid 去重**）：如 `d7b4487a75` 出 3 条、`5548ec323b` 出 4 条。
- 通道排序固定：`(cid 字符串升序, int(dp) 升序)`。
- 读到了 dps 但没有 dp24–27 的 cid → 记「非继电器」（`ignored`），不算失败、不出现在候选/已添加里。
- 读不到 dps 的 cid → `failed`（§3.3），不算「无通道」。

### 3.5 「已添加」判定

```
def is_added(devices, cid, dp):
    return any(
        str(d.get("cid") or "") == cid
        and (str(d.get("dp") or "") == dp or str(d.get("state_dp") or "") == dp)
        for d in devices
    )
```

- **任何 type** 的设备都算占用（light / curtain / 其它 cid 的设备）；`dp` 或 `state_dp` 命中都算已添加。
- 已添加 → **不是可选 options**（HA `SelectSelector` 2026.8.3 无 per-option disabled，见 §4.5），只在 description 的「已添加」段列出：`{cid} · dp{dp} → {name}（{aid}）`。
- 真机例子：`a4c1389f8a38d578 · dp25` 已添加（sfdd灯）；`a4c1389f8a38d578 · dp24` 未添加 → 必须出现在可选列表里。
- 既然 `dp` 或 `state_dp` 命中都算，选完之后再扫不会重复列出。

### 3.6 扫描结果（内部数据，建议字段名）

```
ScanOutcome:
  started_at / duration_s        # monotonic
  subdev_ok: bool
  subdev_attempts: int           # ≤3
  subdev_error: str | None
  online_cids: list[str]
  configured_cids: list[str]
  cids: list[str]                # union, sorted
  channels: list[{"cid","dp"}]   # 全部继电器通道（含已添加）
  addable: list[...]             # channels - added
  added: list[{..., "name","aid"}]
  failed: dict[cid, "dps 读取失败" | "扫描超时"]
  ignored: list[str]             # 无 dp24–27 的 cid
  timed_out: bool
```

字段名不强绑验收；验收看的是流程结果/文案/保存后的 options。

---

## 4. Options Flow：入口、状态机、字段与文案

### 4.1 `init` 菜单（新增第 3 项）

`async_step_init` 的 `menu_options` 改为（顺序即显示顺序）：

| # | step | 中文标签（zh-Hans） |
|---|---|---|
| 1 | `params` | 轮询参数 |
| 2 | `devices` | 设备表 |
| 3 | **`scan`** | **扫描网关设备**（新增） |
| 4 | `yaml` | 从 config.yaml 导入 / 导出 |
| 5 | `close` | 完成 / 取消 |

- 只加这一项；不出现第 6 项；旧 `D-01` 的「3 项 + 完成」由 S-01 更新。
- 现有 3 个流程（params / devices / yaml）不动。

### 4.2 状态机

```
init ── 扫描网关设备(scan) ──▶ [SHOW_PROGRESS · scanning · ≤60s]
                                      │ (task 完成)
                                      ▼
                     ┌────────────────┴─────────────────┐
                     │ scan_result（菜单）                │
                     │ 有可添加候选：scan_select / scan / init │
                     └──────────────────────────────────┘
                                  │ scan_select（表单）
                                  ▼
                     勾选（或全选）→ 提交 → 校验 → async_create_entry
                     → OptionsFlowWithReload 自动 reload → 流程结束
     没有可添加候选时（都不是 scan_result 表单）：
       · scan_empty      成功，但没有任何 dp24–27 通道
       · scan_all_added  有通道，但全部已添加
       · scan_error      subdev 3 次失败 + 已配置 cid 补查也没候选
       · scan_busy       同一 entry 另一个扫描还在跑（不排队）
       · scan_no_tuya    没配 Tuya 凭据（GW_DEV / localKey）
     这些状态都是菜单：scan = 重新扫描 / init = 回 Options 首页；
     scan_no_tuya 只有 init。
```

- 用 HA 2026.8.3 已有的 `async_show_progress(step_id="scan", progress_action="scanning", progress_task=<task>)`（`FlowHandler` 有；`OptionsFlow` 继承它，已用 `/tmp/ha_test_venv` 核对签名）→ 完成后 `async_show_progress_done(next_step_id="scan_result")`。
- **不要把 60 秒扫描 `await` 在 `async_step_scan` 里**（会长时间卡住表单；S-02 要求 progress）。
- `async_step_scan` 重入时的套路：`_scan_task is None` → 起 task；`not done()` → 继续 `async_show_progress`；`done()` → 取结果 → `async_show_progress_done`。
- `async_step_scan_result` 按 outcome 分流：用 `async_show_menu(step_id="scan_result" | "scan_empty" | "scan_all_added" | "scan_error" …, menu_options=[...], description_placeholders=...)`；`async_show_menu` 2026.8.3 接受 `description_placeholders`（已核对签名）。
- 任何菜单点 `scan` 回来 → **先清掉上一次的 `_scan_task` / outcome**，再新起一次扫描（重新计 60 秒）。菜单 `init` → 回 §4.1。
- 只有 `scan_select` 是表单；`scan_result` 等用的都是菜单（HA 原生 `async_show_menu`）。

### 4.3 可查看的交互路径（用户怎么走）

1. 设置 → 设备与服务 → 智好生活桥 → **配置** → 「扫描网关设备」；
2. 进度对话框（`正在扫描网关的 Zigbee 子设备…`，最多约 60 秒，等待即可）；
3. `扫描完成：发现可添加的通道` → 看计数/warning → 「选择要添加的通道…」；
4. 在 25 个选项里勾选（或多选后，怕麻烦就勾「全选」）→ 提交；
5. 对话框关闭 → 集成自动 reload（不重启 HA）→ 新 `light` 出现（状态在下一轮 Tuya 轮询后出现，≤20 秒）。

### 4.4 文案（zh-Hans；en 给同义英文）

> 新增的固定文案全进 `strings.json` + `translations/zh-Hans.json` + `translations/en.json`。
> 动态的 cid 列表/计数由占位符带入；不新增前端/自定义 CSS。

**`options.progress.scanning`**

```
正在扫描网关的 Zigbee 子设备… 读取在线设备列表（失败会重试）并逐个 cid 读 dps，最多约 60 秒。
```

**`options.step.scan_result`**（菜单）

- title：`扫描完成：发现可添加的通道`
- description：

```
扫描完成 — 在线节点 {online} 个，扫描 cid {cids} 个（其中已配置补查 {configured} 个）；继电器通道 {channels} 个：未添加 {addable} 个，已添加 {added} 个。

{issues}

点「选择要添加的通道…」勾选；或重新扫描。
```

- `menu_options.scan_select` → `选择要添加的通道…`
- `menu_options.scan` → `重新扫描`
- `menu_options.init` → `返回 Options 菜单`

**`options.step.scan_select`**（表单）

- title：`选择要添加的灯`
- description：

```
将新增 {addable} 条 light 设备记录：每通道一条，type=light，dp=state_dp=通道号，aid 自动生成。
保存后立即写入设备表并自动重载（不需要重启 HA）。

{issues}

已添加（不可重复添加，{added} 个）：
{added_list}

同一节点多通道 → 同一 cid 多个 aid，属正常。
```

- `data.channels` → `要添加的通道（可多选）`
- `data.select_all` → `全选：添加全部未添加的通道（勾选后忽略上面的选择）`
- `errors.no_selection` → `请至少选择一个通道，或勾选「全选」。`
- `errors.invalid_selection` → `所选通道已失效，请重新扫描后再选。`
- `errors.stale_selection` → `设备表刚刚变化：所选的通道里有的已被添加，已刷新可选列表，请重新确认。`

**其他状态（都是菜单，`menu_options` 见上）**

| step | title | description |
|---|---|---|
| `scan_empty` | `扫描完成：没有发现继电器通道` | `扫描了 {cids} 个 cid，dps 里没有 dp24–27 通道。{issues}` |
| `scan_all_added` | `扫描完成：没有可添加的通道` | `发现 {channels} 个继电器通道，全部已添加（{added} 个）。如需改动请到「设备表」。{issues}` |
| `scan_error` | `扫描失败` | `没有拿到在线设备列表：{error}（已重试 3 次）；已配置 cid 的补查也没有发现可添加的通道。请稍后重新扫描。` |
| `scan_busy` | `已有扫描在进行中` | `同一集成的另一个扫描还没结束，请等它完成后再试。` |
| `scan_no_tuya` | `未配置 Zigbee 网关` | `集成没有 Tuya 局域网凭据（GW_DEV / localKey），无法读取 Zigbee 子设备。请先到「重新配置」补齐 Tuya 项，再回来扫描。` |

- `scan_empty` / `scan_all_added` / `scan_error` / `scan_busy` 的菜单 = `scan`（重新扫描）+ `init`（返回 Options 菜单）。
- `scan_no_tuya` 的菜单 = 只有 `init`（没有凭据再扫也一样）。
- `{issues}` 可为空串；它由下面几类行按需组成（全中文，cid 列表用 `、` 连接）：

```
⚠ 在线设备列表读取失败：{error}（已重试 3 次）。下面只显示设备表里已配置 cid 的补查结果，可能漏掉新设备。
dps 读取失败 {n} 个 cid：{cid 列表}。
扫描超时 {n} 个 cid：{cid 列表}（未读取，重新扫描再试）。
```

- `{added_list}`：一行一条 `- {cid} · dp{dp} → {name}（{aid}）`；没有已添加时写 `无`。
- `{issues}` 为空时，`scan_result`/`scan_select` 里那一行就空着（不要写「无错误」之类的假数据）。
- `summary` 示例（真机数据）：`在线节点 15 个，扫描 cid 16 个（其中已配置补查 1 个）；继电器通道 26 个：未添加 25 个，已添加 1 个。`

### 4.5 表单字段与「全选」折衷

- HA 2026.8.3 `SelectSelectorConfig` 的字段只有 `options / multiple / custom_value / mode / translation_key / read_only / sort`（已核对）——**没有 per-option disabled**。
  → 因此 **已添加的通道不放进 `channels` 的 options**（不可能被勾选），改在 `scan_select` 的 description 里逐行列出（§4.4）。这就是「标已添加、不可再选」的实现。
- `channels`：
  ```
  SelectSelector(SelectSelectorConfig(options=<SelectOptionDict 列表>, multiple=True,
                                      mode=SelectSelectorMode.LIST, sort=False))
  ```
  - `value = f"{cid}:{dp}"`（cid 是 hex，不含冒号；用 `rsplit(":", 1)` 还原）。
  - `label = f"{cid} · dp{dp}"`（**全 cid**，不截断；这样带同一 cid 的多个通道一眼能看出是同一个面板）。
  - 顺序：cid 升序、同 cid 的 int(dp) 升序。真机数据的第一个选项是 `169fd3c47d · dp24`。
  - `sort=False`（用我们给的确定顺序，别让 HA 再按字母乱排）。
  - 只放 **addable** 通道（26−1 = 25 个）。
- `select_all`：`BooleanSelector`，默认 `False`。
  - HA 的 multiple SelectSelector 前端没有「全选」按钮 → 用表单里一个独立勾选框折衷：**`全选：添加全部未添加的通道（勾选后忽略上面的选择）`**。
  - 语义：`select_all == True` → 取**所有** addable（忽略 `channels` 里选了什么）；→ 仍是用户显式提交（不是自动加）。
  - 字段 label **不带占位符**（HA 的 data label 不做 description_placeholders 格式化），数字在 description / 勾选后由 UI 反映。
- 校验：`channels` 可为空（用 `vol.Optional`），提交后再判 `chosen == []` → `no_selection` 错误（同一 `scan_select` 表单重显）。

### 4.6 提交时再校验（重复防护）

`async_step_scan_select(user_input)` 在保存前**重新读 `self._devices()`**（扫描期间/之后别人的 options 可能变）：

1. `select_all` 为真 → `chosen = outcome.addable` 的全部（忽略 channels）。
   否则 `chosen = outcome.addable ∩ 解析后的 channels 值`。
2. 解析失败 / 值不在 outcome 的通道集合里 → `errors.base = invalid_selection`，不写。
3. `chosen` 里任何一个 `(cid,dp)` 现在已 `is_added(self._devices())` → **不写**，`errors.base = stale_selection`；用「outcome 的通道 − 现在已添加」刷新 `channels` options / 计数 → 用户重新确认。
4. `chosen == []` → `errors.base = no_selection`。
5. 以上都过 → 按 §5 生成设备、`async_create_entry(title="", data=<full options>)`。

- 「全选」也要走 3/4：全选后若设备表刚多出一批，同样 `stale_selection` 刷新（不静默跳）。
- 重复提交：`async_create_entry` 后 flow 被 HA 删除 → 同一 flow 再提交会「flow not found」；再来一遍扫描 → 这些通道已全部在 `added` 里 → `scan_all_added`，不会重复添加。
- 两个窗口各扫一次：后提交的那个会在第 3 步拿到 `stale_selection`（不会重复创建）。

### 4.7 成功之后

- `options = self._options()`（merged，含两个轮询参数与所有现有设备）；`options["devices"] = 原有（顺序原样） + 新设备（按 (cid,int(dp)) 升序）`。
- `return self.async_create_entry(title="", data=options)` → `OptionsFlowWithReload` 自动 `async_schedule_reload`；**不要**自己再调 `async_reload`、**不要**挂 update listener。
- HA 关闭对话框后自动 reload；`light.async_setup_entry` 会给每条新设备建一个 `ZshLightEntity`（`async_add_entities`）。
- 新实体首屏可能 `unknown`，下一轮 Tuya 轮询（≤20 秒）后出状态；不影响成功判定。
- 不显示额外「保存成功」提示（HA Options 流程关闭即成功）。

### 4.8 并发守卫（同一 entry 只跑一个扫描）

- 在 `entry.runtime_data` 上加一个字段（或 `hass.data[DOMAIN]` 里 per-entry 的 dict）：**`scan_in_progress: bool`**（事件循环单线程，检查+置位是原子的）。
- `async_step_scan` 开始前：已为 `True` → 直接 `async_show_menu(step_id="scan_busy", menu_options=["scan","init"])`，**不排队、不 await、不报异常**。
- 起 task 前置 `True`；task 的 `try/finally` 里无论成功、失败、取消都复位 `False`。
- 取消：用户关掉 HA 对话框 → HA cancel progress task → 我们的 task `finally` 复位；不写任何 options。（可选：在 task 开始后取消要能中断下一次 cid 循环。）
- 不同 entry 不共享这个 flag（按 entry 独立）。

---

## 5. 批量添加：aid / name / 设备记录

### 5.1 aid 自动生成

对选中的每个通道（按 `(cid, int(dp))` 升序）：

```
base = "light_" + re.sub(r"[^A-Za-z0-9_-]", "", cid) + "_" + dp
if not AID_RE.match(base) → fallback: "light_" + sha1(cid).hexdigest()[:8] + "_" + dp
candidate = base; n = 2
while candidate.lower() in 已有 aid 小写集合 ∪ 本次已生成小写集合:
    candidate = f"{base}_{n}"; n += 1
```

- 形状必须是 `^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$`（直接用 `validators.AID_RE`）。
- 例：`169fd3c47d · dp24` → `light_169fd3c47d_24`；`a4c1389f8a38d578 · dp24` → `light_a4c1389f8a38d578_24`。
- 冲突（和已有任何 aid，或本批另一个）→ 加 `_2`、`_3`…直到空；比较**不区分大小写**（避免 `light_x` / `Light_X` 并存）。
- 若 base 长度 > 48 → `light_{sha1(cid)[:8]}_{dp}`（≤ 48 合法）；再冲突同样加序号。
- **不改任何已有 aid**；aid 创建后在设备表里仍不可改（沿用原约束）。

### 5.2 name 默认

- 默认：**`灯 {cid} · dp{dp}`**，例 `灯 a4c1389f8a38d578 · dp24`、`灯 d7b4487a75 · dp25`。
- 重名（和已有 name 或本批）→ 尾部追加 ` (2)`、` (3)`…；≤ 64 字（超过 → 先缩短 cid 为前 8 位）。
- 不按房间/网关节点名推断；不做「客厅灯 1」这类猜测名。用户之后在设备表里改 name。
- 真机 25 个默认名互不相同（cid 不同 / dp 不同）。

### 5.3 新设备记录（写进 `options["devices"]` 的形状）

```json
{
  "aid": "light_a4c1389f8a38d578_24",
  "name": "灯 a4c1389f8a38d578 · dp24",
  "type": "light",
  "cid": "a4c1389f8a38d578",
  "dp": "24",
  "state_dp": "24"
}
```

- 恰好这 6 个键；不要带 `transport`、`temp_dp` 等派生/多余字段。
- `type = "light"`、`dp = state_dp = 通道号`（两位字符串）、`cid` 原文。
- 生成后过一遍现有 `validators.normalize_device()`（同一 validator，不复制一套）；有问题 → 不写（错误归 `invalid_selection`）。
- 保存时**只**改 `options["devices"]`：已有 8 条原样不动（deep equal，顺序不变），轮询参数不变，`entry.data` 不变。

### 5.4 添加后的实体（沿用现有 light 平台，不改代码）

- `unique_id = f"{entry.entry_id}_{aid}"`（`ZshEntity` 现有逻辑，不新造）。
- `DeviceInfo` identifiers = `(DOMAIN, f"{entry_id}_{aid}")`、`name = 设备 name`、`via_device = gateway hub`（沿用现有 `entity.py`）。
- `supported_color_modes = {ColorMode.ONOFF}`；`is_on` 读 `state_dp`；`turn_on` / `turn_off` 写该 dp（现有 `light.py` 就是 `self._state_dp`）。
- 一通道 = 一条设备记录 = 一个 `light` 实体；不造 number/switch/sensor 副实体。
- 同 cid 多 aid：沿用既有 `_LOGGER.warning("同一 cid 已被 %d 个 aid 使用，确认是否多回路。cid=%s", n, cid)` 的日志（**允许**，不弹窗、不阻断；`scan_select` 的 description 已写明「同一节点多通道 → 同一 cid 多个 aid，属正常。」）。

---

## 6. 边界 / 错误 / 空态一览

| 情况 | 触发 | 显示 |
|---|---|---|
| 正常有候选 | 有 addable | `scan_result` 菜单 → `scan_select` 表单 |
| 全部已添加 | 通道存在但 addable=0 | `scan_all_added` 菜单，无 `scan_select` |
| 无继电器通道 | dps 可读但无 24–27 | `scan_empty` 菜单；`{issues}` 如列读取失败 |
| subdev 3 次失败、补查有候选 | partial | `scan_result` + `{issues}` 警告，仍可勾选补查候选 |
| subdev 3 次失败、无候选 | 失败 | `scan_error`，不显示「空结果」 |
| 读不到 dps 的 cid | 有缺失 | 出现在 `{issues}`（dps 读取失败 / 扫描超时），不算候选 |
| 没配 Tuya | `runtime.tuya is None` | `scan_no_tuya`，菜单只 `init` |
| 另一个扫描在跑 | `scan_in_progress` | `scan_busy`，菜单 scan/init，不排队 |
| 提交时没选 | chosen=[] | 留在 `scan_select`，error `no_selection` |
| 提交时设备表已变 | 有 chosen 已 added | 留在 `scan_select`，error `stale_selection`，刷新 options |
| 提交了不存在的值 | 解析失败/不在 outcome | 留在 `scan_select`，error `invalid_selection` |

- 所有失败态都**给去路**（重新扫描 / 返回 Options 菜单），不留死路。
- `{issues}` 中的 cid 列表不截断（最多 16 个 cid，可读）。
- 空态不假装成功：「没有发现继电器通道」只用于 **dps 读成功且确实没有 24–27**；读失败/超时不能走这条（要带 issues 或 `scan_error`）。

---

## 7. 测试 / 可复现核对（建议给桥测）

- 用 fake 的 `online_nodes_detailed()` / `scan_status()`（不碰真网关）在 HA `hass` fixture 下走 OptionsFlow：
  - 15 online（含 7 继电器 + 4 空调类 + 4 读失败）+ 已配置 sfdd cid 16 位 → 断言 `addable=25, added=1, channels=26`。
  - **subdev 第 1、2 次失败第 3 次成功** → 扫描成功（attempts=3）。
  - 3 次全失败 + 已配置 cid 可读 → partial `scan_result` 带 issues；全失败 + 无候选 → `scan_error`。
  - 部分 cid 没 dps → issues、不是空态、不是候选。
  - 已添加（`dp` 或 `state_dp` 命中）→ 不在 channels options。
  - `select_all=True` → 追加全部 addable；`select_all=False` + 无选 → `no_selection`。
  - 提交时设备表被改 → `stale_selection` 不写。
  - 保存后：前 8 条设备 deep-equal；`gateway_poll_interval` / `tuya_poll_interval` 未变；`entry.data` 未变；`devices` 长度 8+25=33。
  - 同一 cid 多 aid 允许；aid 唯一、符合 `AID_RE`。
- 静态：没有 `load_modules` / `query_knx` / `control_knx` / `set_dp` 被扫描路径调用；没有新增依赖 / bemfa / paho。

---

## 8. 未验证 / 待确认（诚实清单）

- 真机数字（§2）来自 Chief 2026-12-22 的实测；**本设计没有重跑实机扫描**。
- `OptionsFlow` 的 `async_show_progress(..., progress_task=task)` / `async_show_progress_done` / `async_show_menu(description_placeholders=...)` 在 HA 2026.8.3 的 Python 侧已核对存在 + 签名；**真实前端进度对话框的观感、以及 60 秒内多次刷新是否稳定，未在真实 HA 上端到端验证**。
- 60 秒总预算 / 3 次重试 / 1.5 秒间隔 / 补读 1 次：**按设计数值**；真实网关耗时没有逐项计时。
- 扫描期间持 `TuyaLocal._io_lock` → 20 秒 Tuya 轮询被推迟最多约 60 秒：未在真机测过表现（只确认不会新开第二个 6668 会话）。
- HA 前端把 25 个 `SelectSelector LIST` 选项渲染成可滚动列表的高度/观感未实测（HA 原生组件，无自定义 CSS）。
- `async_show_progress` 的 `progress_action` 翻译 key `options.progress.scanning` 的加载路径已按 HA 约定写；真实语言切换未验证（要至少 en + zh-Hans 都写）。
- 多窗口同时操作 Options / HA 是否序列化 flow 请求：设计用 `scan_in_progress` 自己兜底 + 提交时 re-check；真机并发未测。

## 9. 待答问题（无阻塞）

无阻塞未决。以下是本设计的**已定取舍**，Chief 如不同意可直接改：

1. `扫描网关设备` 放在 init 菜单第 3 位（设备表之后、导入导出之前）。
2. 已添加的通道不进 `channels` options（HA 没有 per-option disabled），只在 description 的「已添加」段列——这是必须的折衷。
3. 扫描期间不新开 6668 会话：Tuya 轮询等锁（最多约 60 秒被推迟），KNX 不受影响。
4. 「全选」用独立 BooleanSelector（HA 多选没有全选按钮）。
5. 默认名用 `灯 {cid} · dp{dp}`（不猜房间）。

---

## 10. 对 `docs/design.md` 的增量

- D-01 的「Options 首页菜单有 3 项 + 完成」→ **4 项 + 完成**（新增 `扫描网关设备`）。**本文 S-01 取代 D-01 的菜单项数**。
- §1.2 / §14 的「扫描不在范围」→ 本文范围。
- 除 D-01 菜单项数被 S-01 更新外，其余 117 条不变；`docs/design.md` 本身本轮**不改**（等 Chief 决定是否回填，本文以增量规格生效）。

---

## 11. 可判定验收清单

> 编号 `S-01` 起；`grep -c '^- \[ \] \*\*S-' docs/design-discovery.md` 可数。每条都能测（自动 / 静态审 / 手工）。

### A. 入口、流程与文案（S-01 … S-15）

- [ ] **S-01** `Options` 首页菜单恰 **4 项 + 完成**，顺序 = 轮询参数 / 设备表 / **扫描网关设备** / 从 config.yaml 导入导出 / 完成；`scan` 步骤的中文标签恰为 `扫描网关设备`（en 有对应文案）；**没有**第 6 项。
- [ ] **S-02** 选「扫描网关设备」→ 返回 `SHOW_PROGRESS`（`async_show_progress(..., progress_action="scanning", progress_task=<task>)`），不是把 60 秒 `await` 在表单步骤里；`options.progress.scanning` 文案含 `正在扫描网关的 Zigbee 子设备` 与 `最多约 60 秒`。
- [ ] **S-03** 扫描结束自动进 `scan_result`（不是停住）：有可添加候选时菜单含 `scan_select`（`选择要添加的通道…`）、`scan`（`重新扫描`）、`init`（`返回 Options 菜单`）；title 为 `扫描完成：发现可添加的通道`；description 含 `未添加 {addable} 个，已添加 {added} 个`。
- [ ] **S-04** `scan_select` 表单恰 2 个字段：`channels`（SelectSelector，`multiple=True`，`mode=LIST`，只含可添加通道）与 `select_all`（BooleanSelector，默认 False）；没有别的输入框。
- [ ] **S-05** `channels` 的 value 恰为 `{cid}:{dp}`；label 恰为 `{cid} · dp{dp}`（全 cid）；顺序 = cid 升序、同 cid int(dp) 升序；真机数据第一个选项 `169fd3c47d · dp24`（`sort=False`）。
- [ ] **S-06** 已添加通道**不出现在** `channels` options（HA 无 per-option disabled）；在 `scan_select` description 的「已添加（不可重复添加，N 个）：」段逐行 `{cid} · dp{dp} → {name}（{aid}）`；真机数据含 `a4c1389f8a38d578 · dp25`（sfdd灯），且它不计入 `addable`。
- [ ] **S-07** `scan_select` description 含固定一句 `同一节点多通道 → 同一 cid 多个 aid，属正常。`
- [ ] **S-08** 成功扫描但无任何 dp24–27 → step `scan_empty`，title `扫描完成：没有发现继电器通道`，description 含 `扫描了 {cids} 个 cid` 与 `dp24–27`；菜单只有 scan + init，无 `scan_select`。
- [ ] **S-09** 有通道但全部已添加 → step `scan_all_added`，title `扫描完成：没有可添加的通道`，description 含 `全部已添加`；菜单只有 scan + init，无 `scan_select`。
- [ ] **S-10** `subdev_query` 3 次失败且已配置 cid 也没候选 → step `scan_error`，title `扫描失败`，description 含 `已重试 3 次` 与最后错误文本；菜单 scan + init；**不能**显示成 `scan_empty` 的空态。
- [ ] **S-11** 没有 Tuya 凭据（`runtime.tuya is None` / GW_DEV、localKey 空）→ step `scan_no_tuya`，文案含 `GW_DEV` 与 `localKey`，菜单只有 `init`。
- [ ] **S-12** 同一 entry 有扫描在跑时再进 → step `scan_busy`，文案含 `已有扫描在进行中`；不排队、不异常、不并发开第二个扫描。
- [ ] **S-13** 菜单点 `scan` → 重新扫描（旧 outcome/task 清掉，重新计 60 秒）；点 `init` → 回 Options 首页菜单。`scan_empty/scan_all_added/scan_error/scan_busy` 都同时提供这两个出口。
- [ ] **S-14** `scan_select` 提交成功 → 直接 `async_create_entry` 结束流程（无多余二次确认页）；HA 对话框关闭 = 已保存。
- [ ] **S-15** subdev 3 次失败、但已配置 cid 补查有候选 → 仍显示 `scan_result`，`{issues}` 含 `在线设备列表读取失败` 与 `已重试 3 次`（partial），`scan_select` 仍可选补查候选。

### B. 扫描数据规则（S-16 … S-31）

- [ ] **S-16** cid 集合 = `online` cid ∪ `options.devices` 中所有非空 cid；去重后 `sorted()` 顺序读；不要求已配置 cid 在 online 里。
- [ ] **S-17** 真机数据：online 15 + 已配置补查 1（sfdd cid 不在 online）→ 扫描 cid 数 16；15 个里 4 个无 dps / 4 个非继电器都如实计数。
- [ ] **S-18** `subdev_query` 总尝试 ≤ 3（1 初试 + 2 重试），重试间隔 1.5 秒（`await asyncio.sleep`，不占 executor 线程阻塞）；任一次 `ok` 就 break，`subdev_attempts ≤ 3`。
- [ ] **S-19** subdev 3 次全失败 → `subdev_ok=False`；**不得返回空结果**；继续用已配置 cid 读 dps → 有候选→`scan_result`（partial），无→`scan_error`。
- [ ] **S-20** 部分成功：subdev 失败但已配置 cid 有未添加通道 → `scan_result` 可显示、可勾选、可添加（不受 subdev 失败拖死）。
- [ ] **S-21** dps 读取调 `runtime.tuya.scan_status(cids, deadline=...)`，返回 `(dps, errors)` 的 errors 必须用来标 `dps 读取失败` / `扫描超时`（不是只用 `status_many` 把错误丢掉）。
- [ ] **S-22** 总预算 60 秒（从 scan 起点 monotonic 起算，含重试 sleep）；到点后不再发起新 cid 读取；未读 cid 记 `扫描超时` 并出现在 issues，不当作「无通道」。
- [ ] **S-23** 第一轮没拿到 dps 的 cid：剩余预算 > 4 秒（`TUYA_TIMEOUT`）时**补读 1 次**；仍无 → 按 errors 标记 `dps 读取失败` 或 `扫描超时`；不无限重试。
- [ ] **S-24** 通道识别 = dps 的键 str 化后 ∈ {24,25,26,27}；值为 false/0/null 也照算；其它 dp 不参与；按 (cid, int(dp)) 排序；同 cid 多 dp 各自一条、不按 cid 去重。
- [ ] **S-25** 真机数据结果：online 7 面板 24 通道（3+3+4+2+4+4+4）+ a4c… 的 24/25 → 总 26，`addable=25`，`added=1`；25 个 addable 的 options 数量也对。
- [ ] **S-26** 4 个 `0-…` 空调类 + 其它没有 dp24–27 的 cid → 记入 ignored（非继电器），不出现在候选/已添加，不算失败。
- [ ] **S-27** 4 个读不到 dps 的在线 cid → 进 `failed` 并出现在 issues 的 `dps 读取失败 {n} 个 cid：…` / `扫描超时…`；不生成候选；不能把整体判成「空成功」。
- [ ] **S-28** 已添加判定：同一 `cid` 且（`str(dp)==dp` 或 `str(state_dp)==dp`）的**任意 type** 设备 → 已添加；真机里 a4c…:25 已添加（sfdd灯），a4c…:24 未添加。
- [ ] **S-29** 真机里 `d7b4487a75` 必须出 dp24/25/26 三条独立候选（同 cid 不去重）；同 cid 多通道每通道都能单独勾选。
- [ ] **S-30** 扫描只读：扫描期间到提交前不改 `entry.options`、`entry.data`、设备/实体注册表；不调 `set_dp`。
- [ ] **S-31** 扫描路径不调 `load_modules` / `query_knx` / `control_knx`，不扫 KNX、不配网；不新增依赖（manifest 仍仅 `tinytuya==1.22.0`）；无 bemfa/paho。

### C. 添加 / aid / name / 持久化（S-32 … S-46）

- [ ] **S-32** aid 形如 `light_{cid}_{dp}`（例 `light_169fd3c47d_24` / `light_a4c1389f8a38d578_24`），通过 `AID_RE`；新 aid 不与任何已有 aid 冲突（大小写不敏感比较）。
- [ ] **S-33** aid 冲突 → 尾部 `_2`、`_3`… 直到空（仍 ≤48 且符合 AID_RE）；不改任何已有 aid。
- [ ] **S-34** cid 里非法字符被去掉；base 超过 48 位 → 用 `light_{sha1(cid).hexdigest()[:8]}_{dp}` 兜底，仍合法、仍查冲突。
- [ ] **S-35** 默认 name = `灯 {cid} · dp{dp}`（例 `灯 a4c1389f8a38d578 · dp24`）；重名加 ` (2)`、` (3)`…；≤64 字；不按房间/节点名推断 name。
- [ ] **S-36** 新设备记录恰 6 个键：`aid` / `name` / `type=light` / `cid` / `dp` / `state_dp`，后两者 = 通道号的字符串；无 `transport`、`temp_dp` 等额外键。
- [ ] **S-37** 新设备过现有 `validators.normalize_device()` 校验（同 validator、不复制一套）；过不了就不写，error `invalid_selection`。
- [ ] **S-38** 保存后 `options["devices"] = 原 8 条原样（deep equal、顺序不变）+ 新设备（按 (cid, int(dp)) 升序）`；`gateway_poll_interval` / `tuya_poll_interval` 未变；`entry.data` 未变；没有别的 options key 被改。
- [ ] **S-39** 成功提交走 `async_create_entry(title="", data=<完整 options>)`，由 `OptionsFlowWithReload` 自动 reload；不自己调 `async_reload`，不挂 update listener（二选一约束不破）。
- [ ] **S-40** reload 后：每新 aid 多出一个 `light` 实体 + 一个设备；`unique_id = f"{entry.entry_id}_{aid}"`、DeviceInfo identifiers / via_device 沿用既有；旧 8 个实体与 unique_id 不变。
- [ ] **S-41** 新增 light 用现有 light 平台：`ColorMode.ONOFF`；`is_on` 读 `state_dp`；`turn_on/turn_off` 写该 dp（真机可试一个灯）；无 number/switch/sensor 副实体。
- [ ] **S-42** 同 cid 多 aid（一面板多通道）允许：保存后 `_LOGGER.warning("同一 cid 已被 %d 个 aid 使用…")` 出现，但不弹窗、不阻断。
- [ ] **S-43** 全选 25 → 设备表 8→33、light 数 8→33；再扫一次 → `scan_all_added`（无 `scan_select`），options 不变、不重复。
- [ ] **S-44** 扫描不写 coordinator state、不动 `_poll_index` 与轮询时间戳；不触发额外轮询。
- [ ] **S-45** 新 light 首屏可为 `unknown`，下一轮 Tuya 轮询（≤20 秒）后出状态，无报错/无 unavailable 崩。
- [ ] **S-46** 新设备 `DeviceInfo.name` = 默认 name（`灯 … · dp…`），实体显示名随 `has_entity_name` 取同一 name；实体 `unique_id` 由 aid 得出，不写死 entity_id。

### D. 重复 / 并发 / 错误（S-47 … S-59）

- [ ] **S-47** per-entry `scan_in_progress` 旗标：在起 task 前同步检查并置 True；task `finally` 复位（成功/失败/取消都复位）；不同 entry 互不影响。
- [ ] **S-48** 用户关闭对话框 / flow 取消 → progress task 取消 → 旗标复位、不写 options、无悬挂任务。
- [ ] **S-49** 提交时重新读 `self._devices()`：任一 chosen 现已是已添加 → 不写，留在 `scan_select` 且 `errors.base = "stale_selection"`，同时刷新 channels options / 计数。
- [ ] **S-50** 提交的 `channels` 值不在扫描通道集合里 / 解析失败 → 不写，`errors.base = "invalid_selection"`。
- [ ] **S-51** `channels` 空且 `select_all` 假 → 不写，`errors.base = "no_selection"`，文案 `请至少选择一个通道，或勾选「全选」。`
- [ ] **S-52** `select_all=True` → 取全部 addable 并发起保存（忽略 channels 里选了什么）；即使不选 channels 也成功。
- [ ] **S-53** 重复提交：第一次 `async_create_entry` 后 flow 已被 HA 删掉（同 flow 再提交无第二次写入）；重走扫描 → 全部已添加 → `scan_all_added`，不重复。
- [ ] **S-54** 两个窗口各扫一次都提交：后提交者吃到 `stale_selection`，不重复创建；不会出现重复 aid / 重复 (cid, dp) 设备。
- [ ] **S-55** 同一 `(cid,dp)` 不会出现两条设备（保存前总以最新 devices 再判定）；`options.devices` 里 aid 全局唯一。
- [ ] **S-56** 每次新扫都会重新判断已添加：添加 25 后重扫，`addable=0 / added=26`（原 1 + 新 25）→ `scan_all_added`。
- [ ] **S-57** 固定文案（step 的 title/description、menu_options、data label、errors、progress）在 `strings.json` 与 `translations/zh-Hans.json`、`translations/en.json` 三处同 key（无缺失、占位符一致）；动态 issue 行 / cid 列表 / 计数走 `description_placeholders`。
- [ ] **S-58** 只用 HA 原生组件（菜单 / progress / SelectSelector / BooleanSelector）；无自定义 CSS、无硬编码设计令牌、无前端 bundle。
- [ ] **S-59** `docs/design.md` 的 D-01 与「扫描不在范围」的口径由本文更新（S-01）；其它既有约束未被破坏。

### 合计

- 合计 **59 条**（A 15 + B 16 + C 15 + D 13）。核对：`grep -c '^- \[ \] \*\*S-' docs/design-discovery.md` → `59`。
- 关键 12 条（阶段验收优先抽查）：**S-01、S-02、S-18、S-19、S-21、S-25、S-28、S-32、S-38、S-39、S-49、S-52**。

---

## 12. 公开资料 / 本次核对

- HA 2026.8.3 本机环境 `/tmp/ha_test_venv`（Python 3.14.2）已核对：
  - `FlowHandler.async_show_progress(*, step_id=None, progress_action, description_placeholders=None, progress_task=None)`、`async_show_progress_done(next_step_id=...)`、`async_show_menu(..., description_placeholders=...)` 均存在；
  - `OptionsFlow` MRO 含 `FlowHandler`（OptionsFlow 也能用 progress）；`OptionsFlowWithReload` 仍存在；
  - `SelectSelectorConfig` 字段 = `options / multiple / custom_value / mode / translation_key / read_only / sort`（**没有 per-option disabled**）；`SelectSelectorMode` 有 `LIST` / `DROPDOWN`；
  - option progress 翻译在 HA 其它集成里有 `options.progress.*` 的既有写法（`homeassistant_sky_connect`）。
- 参考：HA config flow 指南 <https://contributors.home-assistant.io/core/integrations/config-flow/>；Options flow 指南 <https://contributors.home-assistant.io/core/integrations/options-flow/>。
- 真机数字来源：Chief 2026-12-22 在 HA（192.168.1.3）对 `subdev_query` / `status` 的实读（§2）。
