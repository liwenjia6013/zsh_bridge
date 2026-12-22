# zsh_bridge HA 集成 · loadModules 补全 Zigbee 扫描（8 灯 + 4 帘电机）· 设计 v1

> 阶段 1 设计交付 · 2026-12-22 · 桥设（UI 设计）
> 基线：`custom_components/zsh_bridge` @ `bcdaea8`；上一轮设计 `docs/design-discovery.md`（59 条 S 验收，已实现并验收）
> 本轮只新增本文档：不改代码 / config / secrets，不 commit / push。阶段 2 由桥栈按本文实现。

---

## 0. 一句话方案

**保持上一轮的扫描入口与流程**（Options → 扫描网关设备 → progress → scan_result → scan_select → 保存 reload），只做三件事：

1. **加一个扫描源**：`KnxService.loadModules` 里的 **Zigbee 模块名单**（带 `type` / 默认名）——来源 = `loadModules Zigbee ∪ subdev_query online ∪ 已配置 cid`。
2. **用 type 分类候选**：`…复合开关` → 仍按 dp24–27 出 light 通道；`开合帘电机` → 每台出 **1 个 curtain 候选**（`dp=1`、`state_dp=1` → 走现有 cover 平台）。
3. **补漏**：`loadModules` 里 2 块不在 online 列表的四路面板 → 补 **8 个 light 通道**；4 个帘电机 → **4 个 curtain 候选**。本轮真机数据可添加 **12 = 8 light + 4 curtain**；全加后 **45 实体 = 6 climate + 1 fan + 34 light + 4 cover**。

仍是只读扫描 + 用户勾选确认：**不配网、不自动加、不动已有 33 台、不改轮询参数、不猜房间**。

---

## 1. 背景与目标

### 1.1 上一轮之后的实际状态（2026-12-22）

- HA 集成已有 **33 台设备 / 33 实体** = 6 climate + 1 fan + **26 light**（原 sfdd 灯 1 个 + 上一轮扫描加的 25 个 light）。
- 上一轮扫描只用了 `subdev_query online ∪ 已配置 cid`，**没看 `loadModules`**。
- 后来在 `KnxService.loadModules` 里发现：**21 条 = 7 条 KNX + 14 条 Zigbee**；14 条 Zigbee 每一条都带 `type` 和网关默认名。
- 由此暴露：
  - **2 块四路面板** `a4c138af97774bfb`、`a4c1385d4b65544f` 不在 `subdev_query` online 列表里，但 `status` 能读、有 dp24–27 → **8 个 light 通道漏了**；
  - **4 个开合帘电机**：`a4c1384d4d57ab50`、`a4c1386f215c0045`、`a4c138d0deaec125`、`a4c13891a994f5ee`，dps 是 `{1: "open", 2: 0, 3: 0}` → 应该是 `curtain`（cover），不是灯；
  - 上一轮那 4 个「dps 读取失败」的 cid 正是这 4 个帘电机（现在读到了）。
- 用户回「做」。

### 1.2 本轮要做的

- `gateway._module_dict` / `parse_load_modules_data` 保留 `type`、`productType`、`pType` 等字段（原来只留 module/name/online）。
- 扫描源扩成 **loadModules Zigbee ∪ subdev_query online ∪ 已配置 cid**；`loadModules` 失败也重试、也要有 issue 与部分结果。
- 候选分两类：`light`（dp24–27 继电器通道）与 `curtain`（开合帘电机，每 cid 一条，dp=state_dp=1）。
- 候选 label / 默认 name 用 loadModules 的 **type 短名 + cid**；aid 别和已有冲突；追加到设备表；保存后 reload；已有 33 台原样不动。
- 更新 scan_result / scan_select / 空 / 全已添加 / 失败态的计数与文案。
- 验收清单（T-01 起，可测）。

### 1.3 明确不做

- **不配网、不发现未入网设备、不绑子设备**。
- **不扫 KNX**：仍不调 `queryKnx` / `controlKnx`；`loadModules` 只用来**取 Zigbee 名单**，那 7 条 `productType=标准KNX` 的条目**忽略**，不成为候选、不进 UI。
- **不猜房间**：不用 7 条 KNX 的 `name`/`position`、也不用 Zigbee 的 `room_name`（空）拼房间名；只显示 `type` 短名 + cid。
- **不自动加**：不启动自动加、无后台定时扫、不发现即加；每次都要勾选提交。
- 不改已有 33 台的 aid / name / 映射 / 顺序；不改轮询参数；不改 `entry.data`。
- 不改旧包（已删）、不改上一轮设计文档（`docs/design-discovery.md` 不动；冲突处由本文覆盖，见 §10）。
- 不新增依赖 / 无 bemfa、paho / 无自定义 CSS / 无新前端资源。

### 1.4 与上一轮设计的关系（覆盖哪些旧条）

本文是 **增量规格**。`docs/design-discovery.md` 的 59 条仍有效，除了下面这些被本文更新（以本文 T 条为准）：

| 旧条 | 上一轮口径 | 本文更新 |
|---|---|---|
| S-16 | cid = online ∪ 已配置 | 再加 **loadModules Zigbee**（§3.1） |
| S-17 / S-25 | 15 online / 16 cid / 26 通道 / 25 可添加 / 1 已添加 | 现在 **14 loadModules Zigbee / 18 cid / 34 灯通道 + 4 帘 / 12 可添加 / 26 已添加**（§2.2） |
| S-24 | 只认 dp24–27 → light | 加 type 识别：`…复合开关` → light；`开合帘电机` → 1 条 curtain；未知 → 旧规则兜底（§3.4） |
| S-28 | 只看 cid + dp/state_dp | light 同旧；**curtain 看 cid + type=="curtain"**（§3.5） |
| S-31 | 扫描不调 load_modules | **允许** `load_modules`（只取 Zigbee 名单）；仍不调 queryKnx/controlKnx（T-11） |
| S-34 / S-35 | aid `light_…`；name `灯 {cid} · dp…` | light 沿用；**curtain aid `curtain_{cid}`**、name `开合帘电机 {cid}`；有 type 的 light 用 type 短名（§5） |
| S-08 / S-09 / S-10 | 空/全已添加/失败文案 | 文案按两类计数更新（§6） |

其余（入口菜单、progress、两阶段确认、select 选项 value/排序规则、stale/invalid/no_selection、aid 冲突规则、`_io_lock`、60 秒预算、`OptionsFlowWithReload` 等）**不变**。

---

## 2. 真机数据（2026-12-22，Chief 在网关 192.168.1.3 实读）

> 下面数字来自 Chief 的实机读数；本设计**没有重跑实机扫描**（本轮只写文档）。

### 2.1 `loadModules` 21 条 = 7 KNX + 14 Zigbee

| 类别 | 条数 | 关键字段（实读） | 本轮候选 |
|---|---|---|---|
| KNX | 7 | `productType` = `标准KNX`；有 `name` / `position` | **忽略**（不是候选） |
| Zigbee：四路复合开关 | 6 | `productType`=`ZIGBEE`、`pType`=1、`room_name` 空、`type`=`ZA8_四路复合开关`、`name`=`zg_ZA8_四路复合开关_<cid>` | dp24–27 → light（24 通道） |
| Zigbee：三路复合开关 | 2 | 同上，`type`=`ZA8_三路复合开关` | dp24–26 → light（6 通道） |
| Zigbee：二路复合开关 | 2 | 同上，`type`=`ZA8_二路复合开关` | dp24–25 → light（4 通道） |
| Zigbee：开合帘电机 | 4 | `type`=`开合帘电机`、`name`=`zg_开合帘电机_<cid>` | 每台 1 个 curtain 候选 |
| **合计** | **21** | 其中 **14** 是 Zigbee | light 34 通道 + curtain 4 |

- `type` **不含 cid**；cid 在 **`name` 的末尾（16 位 hex）**。
- Zigbee 的 `room_name` 是空；KNX 的 `name`/`position` 不能拿来猜 Zigbee 房间 → 一律不用。
- 14 个 Zigbee cid 里，已知的：6 块四路里 2 块是新的 `a4c138af97774bfb`、`a4c1385d4b65544f`（都不在 subdev online）；4 个帘电机是 `a4c1384d4d57ab50`、`a4c1386f215c0045`、`a4c138d0deaec125`、`a4c13891a994f5ee`。
- 上一轮通过 online ∪ 已配置拿到 7 个面板（3+3+4+2+4+4+4 = 24 个已加灯通道）+ `a4c1389f8a38d578`（二路，dp24 已加、dp25 是 sfdd 灯）。

### 2.2 本轮扫描（真机数据）应得到的数

| 项 | 值 |
|---|---|
| loadModules 总条数 / Zigbee 数 | 21 / **14**（7 KNX 忽略） |
| 扫描 cid 并集 | **18** = 15 online ∪ 14 loadModules Zigbee ∪ 33 台已配置 cid |
| 灯通道总数 | **34** = 6×4 + 2×3 + 2×2 |
| 灯通道：已添加 / 可添加 | **26 / 8**（8 全来自那 2 块四路新面板） |
| 开合帘电机：total / 可添加 / 已添加 | **4 / 4 / 0** |
| 可添加候选合计 | **12 = 8 light + 4 curtain** |
| 全选后设备 / 实体 | **45 = 6 climate + 1 fan + 34 light + 4 cover** |

- 数字必须如实出现：`addable=12`（不能只算 8 个灯，也别漏 4 个帘）；灯/帘计数分开展示。
- 已有的 33 台 = 6 climate + 1 fan + 26 light（含 sfdd 灯与上一轮的 25 个 light）。

---

## 3. 扫描源与规则

### 3.1 `gateway.py`：`_module_dict` 扩字段

现在 `_module_dict(row)` 只返回 `{"module","name","online"}`（`gateway.py:61-77`）。改为多保留下面这些字段（**不要另写第二个 loadModules 解析器**）：

| 输出 key | 源字段（兼容大小写/下划线） | 真机样例 | 用途 |
|---|---|---|---|
| `module` | 既有 `_module_id` 逻辑 | … | 既有去重/兼容 |
| `name` | `name` | `zg_ZA8_四路复合开关_a4c138af97774bfb` | **解析末尾 cid**；不直接当房间名 |
| `online` | 既有 `online`/`isOnline` | None | 不变（可为空） |
| **`type`** | `type`（可容 `moduleType`/`module_type`） | `ZA8_四路复合开关` / `开合帘电机` | 分类 + label |
| **`product_type`** | `productType`（容 `product_type`） | `ZIGBEE` / `标准KNX` | 过滤 Zigbee |
| **`p_type`** | `pType`（容 `p_type`） | `1` | productType 缺时的兜底 |
| `room_name` | `room_name`（容 `roomName`） | `""` | 只保留，**不用于 naming** |
| `position` | `position` | （KNX 有） | 只保留，**不用于 Zigbee** |

- 字段缺失 → None / 空串（保持 defensive；老测试的 `{"module","name","online"}` 结构仍成立，只是多几个 key）。
- `parse_load_modules_data(data)` 的返回仍是 `(modules, error)`、条数 21（7 KNX + 14 Zigbee）；**不能因为加了字段就丢条**。
- **扫描用 `gateway.load_modules_detailed()`** → `(ok, modules, err)`。不要用 `load_modules()`（它失败时吞成 `[]`，无法区分「失败」和「没有」）。
- 调用走 `hass.async_add_executor_job`，并**与 `queryKnx` / `controlKnx` 串行**：复用 `runtime.knx._io_lock`（`ZshCoordinator` 的同一把 asyncio.Lock；`runtime.knx is None` 则没有别的 gateway 会话使用者，直接 executor 即可）。`requests.Session` 不是线程安全的，不要再开第二把互不相关的锁。

### 3.2 Zigbee 名单过滤（7 条 KNX 忽略）

```
def is_zigbee(mod):
    pt = str(mod.get("product_type") or "").strip().upper()
    if pt == "ZIGBEE": return True
    if pt: return False                      # 标准KNX / 其它 → 不是 Zigbee 名单
    # product_type 缺失时兜底：pType == 1 且 name 末尾带 16 hex cid
    return str(mod.get("p_type") or "") == "1" and bool(cid_from_name(mod.get("name")))
```

- 真机 21 条过滤后 → **14 条 Zigbee**（6 四 + 2 三 + 2 二 + 4 帘）；7 条 `标准KNX` 不进任何候选。
- **不使用** 7 条 KNX 的 `name` / `position` 当房间或设备名。
- 不按 `room_name`（空）推断。

### 3.3 从 `name` 末尾解析 cid

```
m = re.search(r"([0-9a-fA-F]{16})\s*$", str(name or "").strip())
cid = m.group(1).lower() if m else ""
```

- 例：`zg_ZA8_四路复合开关_a4c138af97774bfb` → `a4c138af97774bfb`；`zg_开合帘电机_a4c1384d4d57ab50` → `a4c1384d4d57ab50`。
- `type` 不含 cid（不要从 type 解析）；`cid` 一律小写。
- 解析不到：该条 **忽略**（不是候选、不崩溃），并计入 issue：`loadModules 有 {n} 条 Zigbee 条目无法解析 cid（已忽略）：{name}`。
- 同 cid 多条 → 只保留一条（第一次出现），别把同一 cid 重复成多候选。
- 14 个 Zigbee 的 cid 都要进 `load_zigbee`；**包括不在 online 列表的 3 个**（`a4c138af97774bfb`、`a4c1385d4b65544f`、`a4c1389f8a38d578`）。

### 3.4 type → 候选类别（核心）

先取短名（type 去前缀）：

```
def type_label(type_raw):
    s = str(type_raw or "").strip()
    if s.upper().startswith("ZA8_"): s = s.split("_", 1)[1]   # ZA8_四路复合开关 → 四路复合开关
    return s   # 开合帘电机 原样
```

| loadModules type | 类别 | 候选 |
|---|---|---|
| 含 `复合开关` | relay → light | 该 cid 的 dps 键 ∈ {24,25,26,27} → 每个一条 light 候选（**沿用上一轮规则**） |
| 含 `开合帘` / `帘`（`开合帘电机`） | curtain | **每 cid 只 1 条**：`{kind:"curtain", cid, dp:"1"}`；**不再按 dp24–27 出 light** |
| 未知 / 缺 type；或 cid 不在 loadModules 里 | unknown → **旧规则兜底** | dps 键 ∈ {24,25,26,27} → light 候选；label 不带 type 前缀。**不产生 curtain** |

- **curtain 必须 dps 里有 `"1"` 键**（真机 `{1:"open",2:0,3:0}`）。有 type 是帘、但 dps 没有 1 → 不产候选，issue：`开合帘电机 {cid} 的 dps 里没有 dp1，未列为候选。`
- 该 cid **读不到 dps** → 沿用旧失败逻辑（`dps 读取失败` / `扫描超时`），不产候选，不出现在可选里 → 重新扫描再试。
- 未知 type 用旧规则（dp24–27→light）是为了 loadModules 失败 / 缺 type 时不倒退（上一轮行为）；**不会**把未知东西当帘。
- 已知 `复合开关` 也只认 24–27；其它 dp（1–10、101、102…）不参与。
- 不按 "二路/三路/四路" 限制 dp 个数——用 dps 实际键（如三路有 24/25/26 三条）。

### 3.5 候选对象、排序、value

```
Candidate = {kind: "light"|"curtain", cid, dp, type_label}
```

- light：`{kind:"light", cid, dp:"24", type_label:"四路复合开关"}`（未知 type → type_label=None）。
- curtain：`{kind:"curtain", cid, dp:"1", type_label:"开合帘电机"}`。
- **排序**：先 light 后 curtain；light 按 `(cid, int(dp))` 升序；curtain 按 cid 升序。
  即 key `(0 if kind=="light" else 1, cid, int(dp))`。
- `SelectSelector` 的 **value 仍是 `{cid}:{dp}`**（帘 = `{cid}:1`）；kind 不靠 value 猜，用 `{(cid,dp): candidate}` 查回来。
  - 因为 light 只出 24–27，不可能和帘的 dp1 撞。

### 3.6 「已添加」判定（按 kind）

- **light**：沿用上一轮 `is_added(devices, cid, dp)`：同 cid 且（`str(dp)==dp` 或 `str(state_dp)==dp`）的任意 type 设备 → 已添加。
- **curtain**：`any(str(d.cid)==cid and d.type=="curtain" for d in devices)` → 已添加（**看 cid+type，不看 dp**）。
- 得到 `addable` / `added` 后，再按 kind 分别计数：`light_addable`、`light_added`、`curtain_addable`、`curtain_added`。

---

## 4. 扫描执行：源、重试、预算、失败态

### 4.1 顺序

```
scan 开始（started=monotonic(); deadline=started+60s）
  1) loadModules  → gateway.load_modules_detailed()  [executor + gateway 锁]  ← 新增
  2) subdev_query → tuya.online_nodes_detailed()      [executor]             ← 旧
  3) cids = load_zigbee ∪ online ∪ configured（排序去重）
  4) scan_status(cids, deadline)（旧：整轮 + 缺 cid 补读 1 次）
  5) 按 §3.4 生成 candidates → §3.6 分 addable / added → 计数
```

- `discovery.async_scan` 的签名要能拿到 gateway：加 `gateway` 参数（如 `async_scan(hass, tuya, gateway, devices)`），config_flow 传 `runtime.gateway`；不要在里面新建 Gateway。
- 全流程总预算仍 **60 秒**（从 scan 起点 monotonic 算，**含**两个源的 retry 与 sleep），沿用 `/tmp/ha_test_venv` 已验的 `async_show_progress(progress_task=...)`。
- `loadModules` 与 `subdev_query` 各自重试（见 4.2）；**重试 sleep 也要看剩余预算**，到期不再发起新尝试。
- 只读：不改 options / entry.data / 设备注册表 / coordinator state / poll index；不调 `set_dp`；不调 `query_knx`/`control_knx`。

### 4.2 `loadModules` 也要重试（同 subdev 的节奏）

| 参数 | 值 |
|---|---|
| 尝试次数 | **3**（1 初试 + 2 重试） |
| 间隔 | **1.5 秒**（`await asyncio.sleep(1.5)`，不在 executor 里睡） |
| 成功 | `load_modules_detailed()` 的 `ok == True` → break |
| 失败包括 | 连接失败 / 超时 / 返回格式无法识别（`ok=False`）→ 一样重试；**解析失败也算失败** |
| 全失败 | `load_ok=False`、`load_error=<最后错误>`；**不中断**，继续用 `online ∪ 已配置 cid`（上一轮规则），不是空结果 |

- 例：第 1、2 次失败、第 3 次成功 → `load_attempts=3`、`load_ok=True`。
- 计数字段：`load_attempts`（≤3）、`load_error`、`load_ok`。
- `loadModules` 回 `ok=True` 但 0 条 Zigbee → 不算失败（只少 type 信息；走旧规则）。

### 4.3 部分失败 → issue 文案

`{issues}` 是 `description_placeholders` 里的多行文本（旧的两类 dps 失败行保留），新增：

```
⚠ loadModules 读取失败：{error}（已重试 3 次）。本次只用 subdev_query 在线列表 ∪ 已配置 cid 扫描，可能漏掉不在在线列表里的面板与开合帘电机。
⚠ 在线设备列表读取失败：{error}（已重试 3 次）。本次只用 loadModules Zigbee 名单 ∪ 已配置 cid 扫描。
开合帘电机 {cid} 的 dps 里没有 dp1，未列为候选。
loadModules 有 {n} 条 Zigbee 条目无法解析 cid（已忽略）：{name}。
```

- loadModules 失败但 subdev 成功 → 照常出 `scan_result`（如果能从 online/已配置里找到候选），`{issues}` 第一行必须出现 `loadModules 读取失败` + `已重试 3 次`；别把整个扫描标 `scan_error`。
- subdev 失败但 loadModules 成功 → 也照常（14 个 Zigbee 名单已经把该有的都给出）；`{issues}` 出现 `在线设备列表读取失败`。
- 反之只有**两个源都失败 / 没有任何候选**才走 `scan_error`（见 4.4）。
- `loadModules` 失败时，**不能识别帘**（没有 type 信息）：帘电机 dps 只有 1/2/3，不满足旧的 dp24–27 规则 → 它们不会被列为候选，这是预期（issue 已说明「可能漏掉」）。

### 4.4 结果分流（改一处优先级）

```
if addable:                    → scan_result（有可添加候选；带 issues）
elif candidates:               → scan_all_added（有候选，全部已添加）
elif not load_ok or not subdev_ok: → scan_error（有源失败且没有任何候选）
else:                          → scan_empty
```

与上一轮 `if not subdev_ok → scan_error` 的差别：**loadModules 成功也算一个源成功**。
- 例：subdev 失败 + loadModules 成功（14 个）→ 仍能给出 8 light + 4 curtain → `scan_result`。
- 例：loadModules 失败 + subdev 成功、但 33 台都已添加（有旧通道、addable=0）→ `scan_all_added` 带 issues（不是 `scan_error`）。
- **`scan_error` 的 `{error}`** 拼两个源：`loadModules: {load_error}（已重试 3 次）；subdev_query: {subdev_error}（已重试 3 次）`（哪个成功就写「成功」或只写失败项）。文案：`扫描没有拿到可添加的候选，至少一个扫描源读取失败：{error}。请稍后重新扫描。`

---

## 5. UI：scan_result 计数、scan_select 两类候选

### 5.1 一个多选列表，不分两段（决定）

- HA 的 `SelectSelector` 没有分组标题 / 每项 disabled。**用一个 `channels` 多选列表**把两类候选放一起：
  - **label 带类型前缀** → 一眼区分；**顺序 light 前、curtain 后**。
  - `value` 仍 `cid:dp`；点击后 `(cid,dp)` 反查候选的 `kind`。
- 不新增第二个选择框（`curtains`）。一类一框会让「全选」和计数变复杂，也和旧表单结构不一致。

**label 格式（同时就是默认 name）：**

| 候选 | label / 默认 name |
|---|---|
| light（有 type） | `四路复合开关 a4c138af97774bfb · dp24`（`type_label {cid} · dp{dp}`） |
| light（type 未知） | `a4c138… · dp24`（无 type 前缀，沿用旧兜底） |
| curtain | `开合帘电机 a4c1384d4d57ab50`（`type_label {cid}`，无 dp 后缀） |

- 2 个新四路面板的 8 个标签如：`四路复合开关 a4c138af97774bfb · dp24` … `… · dp27`；`四路复合开关 a4c1385d4b65544f · dp24` …。
- 4 个帘标签：`开合帘电机 a4c1384d4d57ab50`、`开合帘电机 a4c1386f215c0045`、`开合帘电机 a4c138d0deaec125`、`开合帘电机 a4c13891a994f5ee`。
- **不出现** KNX 的 `name`/`position`、不出现 `zg_` 全名、不猜房间。
- 「已添加」列表用同一 label：`- 四路复合开关 {cid} · dp24 → {name}（{aid}）` / `- 开合帘电机 {cid} → {name}（{aid}）`。
- 排序：light 按 (cid,int(dp))，然后 curtain 按 cid。

### 5.2 「全选」两款都选

- `select_all=True` → **灯 + 帘的所有 addable**（真机 **12**）都选中并提交；`channels` 里选了什么被忽略（旧语义不变）。
- 文案（data label，静态不带占位符）：`全选：添加全部未添加的灯通道与开合帘电机（勾选后忽略上面的选择）`
- `channels` label：`要添加的候选（灯通道 + 开合帘电机，可多选）`
- 仍**必须**用户显式提交；仍不是自动加。

### 5.3 新的计数占位符（scan_result）

| 占位符 | 真机值 |
|---|---|
| `load_zigbee` | 14（loadModules Zigbee 条数） |
| `online` | 15 |
| `cids` | 18（并集） |
| `configured` | configured cids 数（旧含义） |
| `light_total` / `light_addable` / `light_added` | 34 / 8 / 26 |
| `curtain_total` / `curtain_addable` / `curtain_added` | 4 / 4 / 0 |
| `addable` / `added` | 12 / 26（两类合计） |
| `issues` | §4.3 的警告（可空） |
| `added_list` | 已添加列表（label → name（aid）） |

**`options.step.scan_result.description`（zh-Hans，改）**

```
扫描完成 — loadModules Zigbee {load_zigbee} 个；在线节点 {online} 个；扫描 cid {cids} 个（已配置补查 {configured} 个）。
灯通道 {light_total} 个：可添加 {light_addable} 个，已添加 {light_added} 个。
开合帘电机 {curtain_total} 个：可添加 {curtain_addable} 个，已添加 {curtain_added} 个。

{issues}

点「选择要添加的灯 / 窗帘…」勾选；或重新扫描。
```

- `menu_options.scan_select` 文案改成 `选择要添加的灯 / 窗帘…`；`scan`/`init` 不变。
- **`scan_select.description`**：

```
将新增 {light_addable} 条 light + {curtain_addable} 条 curtain 设备记录：
灯通道：每通道一条 light，dp=state_dp=通道号；开合帘电机：每台一条 curtain，dp=state_dp=1。
aid 自动生成。保存后立即写入设备表并自动重载（不需要重启 HA）。

{issues}

已添加（不可重复添加，{added} 条）：
{added_list}

同一节点多通道 → 同一 cid 多个 aid，属正常。
```

- **`options.step.scan_empty`**：title `扫描完成：没有发现可添加的候选`；
  description `扫描了 {cids} 个 cid，没有发现可添加的灯通道或开合帘电机。{issues}`
- **`options.step.scan_all_added`**：title `扫描完成：没有可添加的候选`；
  description `发现灯通道 {light_total} 个、开合帘电机 {curtain_total} 个，全部已添加（共 {added} 条设备）。如需改动请到「设备表」。{issues}`
- **`options.step.scan_error`**：title `扫描失败`；
  description `扫描没有拿到可添加的候选，至少一个扫描源读取失败：{error}。请稍后重新扫描。`
- **`options.progress.scanning`**：`正在扫描网关的 Zigbee 子设备… 读取 loadModules 的 Zigbee 名单（失败会重试）与在线设备列表（失败会重试），再逐个 cid 读 dps，最多约 60 秒。`
- `scan_busy` / `scan_no_tuya` 文案不变（仍是菜单，菜单项不变）。
- 英文 en 同义同步（三份：`strings.json` + `translations/zh-Hans.json` + `translations/en.json`，同 key 同占位符）。

### 5.4 空 / 全已添加 / 失败态

| 状态 | 触发 | step |
|---|---|---|
| 有可添加候选 | addable>0（含 8 light + 4 curtain 的真机情况） | `scan_result` |
| 全部已添加 | addable=0 但有候选（如全加后再扫：34 灯 + 4 帘） | `scan_all_added` |
| 无候选、源都 ok | 没有任何 light/curtain 候选 | `scan_empty` |
| 失败 | 无候选 + 至少一个源失败；或两源都失败 | `scan_error` |
| 忙 / 没 Tuya | 同旧 | `scan_busy` / `scan_no_tuya` |

- 菜单结构与上一轮一致：`scan_result` → `scan_select` / `scan` / `init`；空/失败 → `scan` / `init`。
- 空态不再叫「继电器通道」，统一「灯通道 / 开合帘电机」。

---

## 6. 添加规则：新设备字段 / aid / name

### 6.1 light（沿用上一轮）

```json
{"aid":"light_a4c138af97774bfb_24","name":"四路复合开关 a4c138af97774bfb · dp24",
 "type":"light","cid":"a4c138af97774bfb","dp":"24","state_dp":"24"}
```

- 6 个键；`aid` = `light_{cid}_{dp}`（冲突 `_2`、`_3`…；>48 位→sha1 兜底）；name 重名加 ` (2)`；≤64。
- 有 type 的 light 默认 name = `{type_label} {cid} · dp{dp}`；无 type 时仍是旧 `灯 {cid} · dp{dp}`。

### 6.2 curtain（新增）

```json
{"aid":"curtain_a4c1384d4d57ab50","name":"开合帘电机 a4c1384d4d57ab50",
 "type":"curtain","cid":"a4c1384d4d57ab50","dp":"1","state_dp":"1"}
```

- 恰好 6 个键：`aid` / `name` / `type=curtain` / `cid` / `dp="1"` / `state_dp="1"`；没有 `temp_dp` 等。
- **aid**：`curtain_{cid}`（`curtain_a4c1384d4d57ab50`）；冲突 → `_2`、`_3`…（大小写不敏感比较）；≥48 位 / 非法 → `curtain_{sha1(cid)[:8]}` 兜底；`AID_RE` 同旧。
- **name**：`开合帘电机 {cid}`（type 短名 + cid）；重名 ` (2)`…；≤64；不猜房间。
- `dp = state_dp = 1` → 现有 `cover.py` 的 `ZshCoverEntity` 读 state_dp=1 的 `open/close/stop`，`DeviceClass.CURTAIN`，features OPEN/CLOSE/STOP，无 position（沿用既有语义）。
- `validators.normalize_device()` 对 curtain 已合法（type 允许 curtain；dp/state_dp 数字串）→ 必须再跑一遍同一 validator。

### 6.3 排序、追加、保存

- 选中结果按 §3.5 排序：light（cid,int dp）在前 → curtain（cid）在后。
- `options["devices"] = 原 33 条（顺序、内容完全不动） + 新设备`；
  - 只追加；`gateway_poll_interval` / `tuya_poll_interval` 不变，`entry.data` 不变，不删不改旧 aid/name。
  - 全选 → 33 + 12 = **45**。按 type 计：6 climate（5 ac + 1 thermostat）+ 1 fan（freshair）+ **34 light** + **4 cover**。
- `async_create_entry(title="", data=options)` → `OptionsFlowWithReload` 自动 reload；不自己 `async_reload`、不挂 update listener。
- reload 后 `cover.async_setup_entry` 认 `type == "curtain"` → 4 个 cover 实体；`unique_id = f"{entry.entry_id}_{aid}"`、`DeviceInfo identifiers = (DOMAIN, f"{entry_id}_{aid}")`、`via_device` hub —— 沿用 `ZshEntity`。
- 新实体首屏 unknown → 下一轮 Tuya 轮询（≤20s）`state_dp=1` 得到 open/close/stop；≤20s 不阻塞成功判定。
- 同 cid 多 aid 的 warning 仍照旧（`_LOGGER.warning("同一 cid 已被 %d 个 aid 使用…")`）；帘是一 cid 一个 aid，不触发。

### 6.4 提交时再校验（kind-aware）

- `select_all=True` → 取全部 addable（灯+帘 12）；否则解析 `channels` 的 `{cid}:{dp}`。
- `(cid,dp)` 不在候选里 / 解析失败 → `errors.base = invalid_selection`。
- 该候选按 §3.6 现在已是已添加（另一窗口刚加过）→ 不写，`errors.base = stale_selection` + 刷新列表（**light 和 curtain 都要走各自判定**）。
- 没选 → `errors.base = no_selection`（文案同旧）。
- 保存前再读 `self._devices()`；`normalize_device` 失败 → `invalid_selection`。
- 重复提交：`async_create_entry` 后 flow 关闭；重新扫描时 addable=0（`34 灯 + 4 帘 = added 38`）→ `scan_all_added`，不重复。

---

## 7. 未验证 / 待确认（诚实清单）

- §2 真机数字来自 Chief 2026-12-22 在 HA（192.168.1.3）的实读；**本设计未重跑实机扫描**。
- `loadModules` 真实字段（`productType`/`pType`/`room_name`/`type`/`position`）取自 Chief 的探测；`_module_dict` 扩字段的实际行为待实现后由真机验。
- `loadModules` 超时/重试的真实耗时（每次请求可能多慢）未测；60 秒总预算按设计。
- `loadModules` 与 `queryKnx` 共用 `runtime.knx._io_lock` 的串行化只在代码层设计，真机并发未测。
- HA 前端渲染 12 个（含长 label 的）`SelectSelector LIST` 的观感未测（HA 原生组件）。
- 4 个帘电机的 `open/close/stop` 真实动作未在本轮设计里实测；只按 dps `{1:"open",2:0,3:0}` 的既有语义接 `cover`。
- 未把「加完 12 个后 45 实体」在真实 HA 实例上验证（设计预期：6 climate + 1 fan + 34 light + 4 cover = 45）。
- 其它既有未验证项（HACS 端到端、6668 并发、Docker 网络等）沿用 `docs/acceptance*.md`。

## 8. 待答问题（无阻塞）

已定取舍（Chief 可改）：

1. `loadModules` 也重试 3 次 × 1.5 秒（和 subdev 一样，共用 60 秒预算）。
2. 用一个多选列表 + type 前缀 label（不分两段）；先 light 后 curtain。
3. 「全选」= 灯 + 帘两类都选。
4. `curtain` aid = `curtain_{cid}`；name = `开合帘电机 {cid}`；light 的 name 带 type 短名（`四路复合开关 … · dp24`）。
5. 未知 / 缺 type 的 cid 沿用旧 dp24–27 → light 兜底；**不会**据此造 curtain。
6. `scan_error` 只在「没有候选且至少一个源失败」时出现；单源成功就能正常出结果（带 issue）。

---

## 9. 可判定验收清单（T-01 … T-54）

> 编号 `T-01` 起；`grep -c '^- \[ \] \*\*T-' docs/design-scan2.md`。每条可测（自动 / 静态 / 手工）。

### A. loadModules 来源与解析（T-01 … T-13）

- [ ] **T-01** `gateway._module_dict` 在原有 `module/name/online` 之外保留 `type`、`product_type`、`p_type`（另可留 `room_name`/`position`）；`parse_load_modules_data` 的 21 条（7 KNX + 14 Zigbee）一条不丢，老字段仍可读。
- [ ] **T-02** 扫描用 `gateway.load_modules_detailed()` 的 `ok`；**不用** `load_modules()`（不能用 `[]` 把失败吞掉）。返回 `(ok, modules, err)` 与 `load_ok` / `load_attempts` / `load_error` 一致。
- [ ] **T-03** Zigbee 过滤：`productType == "ZIGBEE"`（大小写不敏感）→ 14 条；`标准KNX` 7 条被排除，**不出现在任何候选/UI**；`productType` 缺失时用 `pType == 1` 兜底。
- [ ] **T-04** cid = `name` 末尾 16 位 hex 正则（`([0-9a-fA-F]{16})\s*$`）→ 小写；例：`zg_ZA8_四路复合开关_a4c138af97774bfb` → `a4c138af97774bfb`；`zg_开合帘电机_a4c1384d4d57ab50` → `a4c1384d4d57ab50`；不从 `type` 解析。
- [ ] **T-05** 无法解析 cid 的 Zigbee 条目 → 忽略、不崩溃、不产候选，issue 含 `无法解析 cid`。
- [ ] **T-06** 扫描 cid 并集 = loadModules Zigbee ∪ subdev online ∪ 已配置 cid；真机数据得 **18 cids**（15 online ∪ 14 loadModules ∪ 33 台已配置；含不在 online 的 3 个：`a4c138af97774bfb`、`a4c1385d4b65544f`、`a4c1389f8a38d578`）。
- [ ] **T-07** 两个漏掉的四路面板 **`a4c138af97774bfb`、`a4c1385d4b65544f`**（均不在 online）被 loadModules 加进扫描，各出 **dp24–27 共 4 个 light 候选 → 合计 8 个**。
- [ ] **T-08** 4 个开合帘电机（`a4c1384d4d57ab50`、`a4c1386f215c0045`、`a4c138d0deaec125`、`a4c13891a994f5ee`）**各出 1 条 curtain 候选**：`kind=curtain, dp="1"`，`state_dp` 也 "1"。
- [ ] **T-09** 14 个 Zigbee 的类型分布：6 四路 / 2 三路 / 2 二路 / 4 开合帘；light 通道总数 = 34（24+6+4）。`type_label`：`ZA8_四路复合开关` → `四路复合开关`（去 `ZA8_` 前缀），`开合帘电机` 原样。
- [ ] **T-10** 不用 7 条 KNX 的 `name`/`position`（或 Zigbee `room_name`）猜房间：所有 label/name 都不含房间字样，也不含 `zg_` 前缀。
- [ ] **T-11** 仍不调 `query_knx` / `control_knx`；`loadModules` 完的 7 条 KNX 不成为候选；不配网、不自动加；manifest 仍只有 `tinytuya==1.22.0`、无 bemfa/paho。
- [ ] **T-12** 扫描到提交前只读：不改 `entry.options` / `entry.data` / 设备与实体注册表 / coordinator state / `_poll_index`；不调 `set_dp`。
- [ ] **T-13** `loadModules` 调用走 executor，并复用 `runtime.knx._io_lock`（与 queryKnx/controlKnx 串行；`runtime.knx is None` 则直接 executor），不新增一把互不相关的锁 / 不新开 gateway session。

### B. 重试 / 预算 / 部分失败（T-14 … T-24）

- [ ] **T-14** `loadModules` 也重试：总尝试 ≤ **3**（1 初试 + 2 重试），间隔 **1.5 秒**（`await asyncio.sleep`）；任一次 `ok` 就 break，记录 `load_attempts`。
- [ ] **T-15** `loadModules` 3 次全失败 → `load_ok=False`、`load_error`（最后错误）；**不中断**，继续用 `online ∪ 已配置 cid`（旧规则）→ 有候选仍 `scan_result`；issue 含 `loadModules 读取失败` + `已重试 3 次`。
- [ ] **T-16** loadModules 3 次失败后没有 type ⇒ 不产生 curtain 候选（帘的 dps 无 24–27）；不出 `scan_error` 只因为 loadModules 失败（还有 subdev 成功）。
- [ ] **T-17** subdev 失败 + loadModules 成功 → 仍 `scan_result`（能从 14 个 Zigbee 名单拿到 8 light + 4 curtain）；issue 含 `在线设备列表读取失败`（不是 scan_error）。
- [ ] **T-18** 两个源都失败、且没有候选 → `scan_error`；description 的 `{error}` 同时含两个源的错误（含「已重试 3 次」），不是 `scan_empty`。
- [ ] **T-19** 总预算仍 60 秒（从 scan 起点 monotonic 起算，含两个源的 retry/sleep）；到点后不再发起新尝试/新 cid 读取；未读 cid 记 `扫描超时`。
- [ ] **T-20** `loadModules` 解析失败（`ok=False`）也走同一重试；`loadModules` 成功但 0 条 Zigbee 不算失败（`load_zigbee=0`，走旧规则）。
- [ ] **T-21** 结果分流改对：`addable>0 → scan_result`；`addable=0 但有候选 → scan_all_added`；`无候选且至少一源失败 → scan_error`；`无候选且都 ok → scan_empty`。
- [ ] **T-22** loadModules 失败 + subdev 成功 + 33 台已全部添加（有旧通道、addable=0）→ `scan_all_added` 带 issues（不误进 scan_error）。
- [ ] **T-23** 部分 cid 没 dps → 仍进 issues（`dps 读取失败` / `扫描超时`），不当候选、不当「无设备」。
- [ ] **T-24** `loadModules` / subdev 任一失败都不把已有 33 台删/改；失败态有去路（scan / init 菜单）。

### C. 候选与「已添加」（T-25 … T-36）

- [ ] **T-25** type 含 `复合开关` → 只按 dps 键 24–27 出 light 候选（不看值）；type 含 `开合帘`/`帘` → **每 cid 只 1 条 curtain 候选**，不再对它出 light 候选。
- [ ] **T-26** curtain 候选要求 dps 里有 `"1"` 键；没有 → 不产候选 + issue `dps 里没有 dp1`；读不到 dps → 进 failed，不产候选。
- [ ] **T-27** 未知 type / 缺 type / cid 不在 loadModules → 沿用旧 dp24–27→light 兜底（label 无 type 前缀）；**不**产 curtain。
- [ ] **T-28** light 候选只看 dps 键 24–27（值 false/0/null 也算），其它 dp 不参与。
- [ ] **T-29** 已添加判定：light 沿用 `is_added(devices,cid,dp)`（同 cid 且 dp 或 state_dp 命中，任意 type）；curtain 用 `cid + type=="curtain"`（不看 dp）。
- [ ] **T-30** 真机计数：`light_total=34 / light_addable=8 / light_added=26`；`curtain_total=4 / curtain_addable=4 / curtain_added=0`；`addable=12`；`cids=18`；`load_zigbee=14`。
- [ ] **T-31** `scan_select` 的 `channels` options **恰 12 个**（8 light + 4 curtain）；已有 26 个 light 通道、0 个 curtain 不算候选。
- [ ] **T-32** 候选 label：light → `{type_label} {cid} · dp{dp}`（例 `四路复合开关 a4c138af97774bfb · dp24`）；curtain → `开合帘电机 {cid}`；未知 type → 无前缀的旧格式。
- [ ] **T-33** 排序：light 在前（cid, int(dp) 升序），curtain 在后（cid 升序）；`sort=False`。
- [ ] **T-34** 候选取值仍 `{cid}:{dp}`（curtain 是 `{cid}:1`）；`kind` 由 `(cid,dp)` 反查候选对象得到，不靠 dp 猜。
- [ ] **T-35** 「已添加」description 段用同一 label 列 26 条已添加 light（`… → {name}（{aid}）`）；没有 curtain 已添加项。
- [ ] **T-36** 已添加判定不会因为同一 cid 的其它通道已加就把新帘也当已添加（反之亦然）；`curtain_added` 按 cid+type 独立算。

### D. 添加 / 实体 / 已有 33 不动（T-37 … T-46）

- [ ] **T-37** 新 light 记录的 6 个键不变（`aid/name/type=light/cid/dp/state_dp`）；新 light 的默认 name 带 type 短名（`四路复合开关 … · dp24`），旧 26 个 light 的 name 不改。
- [ ] **T-38** 新 curtain 记录恰 6 个键：`aid=curtain_{cid}`、`name=开合帘电机 {cid}`、`type=curtain`、`cid`、`dp="1"`、`state_dp="1"`（例 `curtain_a4c1384d4d57ab50`）。
- [ ] **T-39** curtain aid 冲突 → `_2`、`_3`…；≥48 位/非法 → `curtain_{sha1(cid)[:8]}`；全部合 `AID_RE`、大小写不敏感唯一。
- [ ] **T-40** name 重名 → ` (2)`…；≤64 字；两个新四路 8 个 label/name 与 4 个帘 label/name 互不相同。
- [ ] **T-41** 全选 → 追加 12（8 light + 4 curtain），新设备顺序 = light（cid,int dp）→ curtain（cid）；`options.devices` 33 → **45**。
- [ ] **T-42** 已有 33 条 deep-equal（顺序、字段全同）；两个 poll interval、其它 options key、`entry.data` 都不变；没有删改旧 aid/name。
- [ ] **T-43** 保存走 `async_create_entry` + `OptionsFlowWithReload` 自动 reload；不手动 reload、不挂 update listener；reload 后 45 实体 = **6 climate + 1 fan + 34 light + 4 cover**。
- [ ] **T-44** 4 个新 cover 实体走现有 `cover.py`（device_class=curtain，features OPEN/CLOSE/STOP，无 position）；`state_dp=1` 的 open/close/stop 语义按既有；`unique_id = entry_id_aid`、DeviceInfo identifiers/via_device 沿用旧方案、旧 33 的 unique_id 不变。
- [ ] **T-45** 新设备过现有 `validators.normalize_device()`（同一 validator）；不通过不写，`errors.base=invalid_selection`。
- [ ] **T-46** 同 cid 多 aid 的既有 warning 仍保留（8 个新四路通道会触发）；不弹窗、不阻断；帘每 cid 一 aid，不触发。

### E. 重复 / 空态 / 文案（T-47 … T-54）

- [ ] **T-47** `select_all=True` → **灯 + 帘两类全选**（真机 12 个）；不选 `channels` 也成功；`channels` 里选了什么被忽略（旧语义）。
- [ ] **T-48** 提交前重读 devices，kind-aware：任一 chosen（light 或 curtain）现已 added → 不写、`errors.base=stale_selection` + 刷新列表；无选择 → `no_selection`；无效值 → `invalid_selection`。
- [ ] **T-49** 全选并保存后再扫 → `scan_all_added`：`light_total=34`、`curtain_total=4`、`light_added=34`、`curtain_added=4`、`added=38`、`addable=0`；无 `scan_select`、不重复。
- [ ] **T-50** 重复提交/双窗口：`async_create_entry` 后 flow 关闭，同 flow 再提交无第二次写入；后提交者拿到 `stale_selection`；无重复 aid / 重复 (cid,dp) 设备。
- [ ] **T-51** 新增文案在 `strings.json` + `translations/zh-Hans.json` + `translations/en.json` 三份同 key 同占位符；新占位符（`load_zigbee`、`light_*`、`curtain_*`、`light_addable`…）有定义。
- [ ] **T-52** scan_result / scan_select / 空 / 全已添加 / 失败 的标题/正文按 §5 更新：显示两类计数（真机 14/15/18、34/8/26、4/4/0、12/26）；`loadModules 读取失败` 的 issue 文案存在；`scan_error` 的 error 可含两个源。
- [ ] **T-53** 无硬编码设计令牌/自定义 CSS；仅 HA 原生 SelectSelector/BooleanSelector/menu/progress；无新前端资源；无新依赖（manifest 仍仅 `tinytuya==1.22.0`），无 bemfa/paho。
- [ ] **T-54** 文档：`docs/design-discovery.md` 未被改；本文 §1.4 的覆盖关系有落点；`docs/acceptance*.md` 若要回填由验收方做（不在本轮）。

### 合计

- **54 条**（A 13 · B 11 · C 12 · D 10 · E 8）。核对：`grep -c '^- \[ \] \*\*T-' docs/design-scan2.md` → `54`。
- 关键 12 条：**T-03、T-04、T-07、T-08、T-14、T-15、T-17、T-25、T-30、T-38、T-41、T-43**。

---

## 10. 对 `docs/design-discovery.md` 的回填建议（不强制本轮改）

- 若 Chief 要让旧文档自洽，可把 §1.4 表格里的旧条加一句「见 `docs/design-scan2.md` T-…」；本轮按 Chief 要求**不动旧文档**。
- 旧 59 条全部保留（其中被覆盖的以本文为准）；当前仓库的 S 验收/实现如与新口径冲突，本轮实现按 T 条为准。

## 11. 参考资料

- HA 2026.8.3（`/tmp/ha_test_venv`）已核：`SelectSelectorConfig` 无 per-option disabled、`SelectSelectorMode.LIST`、`async_show_progress(progress_task=...)`、`OptionsFlow` 继承 `FlowHandler`（上一轮 `docs/design-discovery.md` §12 的核对仍成立）。
- 既有实现：`gateway.py` 的 `_module_dict` / `parse_load_modules_data` / `load_modules_detailed`；`discovery.py` 的 `async_scan` / `split_channels` / `is_added` / `make_aid` / `make_default_name`；`cover.py` 的 `ZshCoverEntity`；`coordinator.normalize_tuya_value` 的 curtain 语义；`validators.normalize_device`。
- 真机数据来源：Chief 2026-12-22 在 HA（192.168.1.3）的 `loadModules` / `subdev_query` / `status` 实读（§2）。
