# zsh_bridge HA 集成 · Options「HomeKit 同步」清单 · 设计 v1

> 阶段 1 设计交付 · 2026-12-29 · 桥设（UI 设计）
> 基线：`custom_components/zsh_bridge` @ `3b5ef59`（45 个 zsh_bridge 实体；Options 菜单 params/devices/scan/monitor/yaml/close）
> 本轮只新增本文档：不改代码 / config / secrets，不 commit / push。阶段 2 由桥栈按本文实现。
> 用户选 B：**单独一页「HomeKit 同步」清单，一页看全、逐个勾选**（不是逐设备进入编辑）。

---

## 0. 一句话方案

Options 首页新增 **「HomeKit 同步」**（`homekit_sync`）→ 一个 **多选清单表单**，把当前 zsh_bridge 的 **26 个可勾选实体**（45 − 19 个 disabled）一页列出，**默认勾上现在在 HomeKit 里的 25 个**：

- 勾了 = 希望它出现在 Apple「家庭」App；取消 = 从 HomeKit 拿掉。
- **唯一真源 = HomeKit config entry 的 `options.filter`**（`include_domains` / `include_entities` / `exclude_entities`）。**不给 zsh_bridge 新增任何存储字段**。
- 保存只改 `filter` 里 **zsh_bridge 实体** 的 `include_entities` / `exclude_entities`：**不改 `include_domains`，不动那 13 个美的的 `exclude_entities`**。
- `hass.config_entries.async_update_entry(hk_entry, options=新)` → HomeKit 自己的 update listener 触发 `async_reload(hk_entry.entry_id)` → 重建配件。zsh_bridge 的 options 不变 → OptionsFlowWithReload 不触发 zsh reload。
- 19 个 `disabled_by`（设备禁用）**不进可选项**（只在说明里列数量/名单：先到实体设置里启用才可同步）；1 个 `hidden_by` 的灯**在清单里**、标「已隐藏」、默认不勾，勾上会显式 `include_entities` 把它带进 HomeKit。

---

## 1. 背景 / 现状（2026-12-29）

- HA HomeKit 桥配置项：**「HASS Bridge:21064」**，entry id `01MAMEJ1T2B6MX1V8HGHH9J46B`（**不写死**，见 §4.1 发现规则）；`options.filter` = `include_domains` 13 个域 + `exclude_entities` 13 个美的实体。
- zsh_bridge 现有 **45** 个实体：34 light + 6 climate + 4 cover + 1 fan。其中：
  - **19 盏灯 `disabled_by=device`** → 不在 HomeKit；
  - **1 盏灯 `hidden_by=user`**（睡眠模式）→ 不在 HomeKit；
  - 现在 HomeKit 里的 zsh 配件 **25** 个 = 14 light + 6 climate + 4 cover + 1 fan（另有 1 个其它集成的 switch，不属于本页）。
- HA HomeKit 的 `async_configure_accessories`（`homeassistant/components/homekit/__init__.py`）：
  - 对 `hass.states.async_all()` 的每个 state：先 `entity_filter(entity_id)` 不通过 → 跳过；
  - 再：`entity_category is not None` 或 `hidden_by is not None`，且 `not explicitly_included(entity_id)` → 跳过；
  - **不看 `disabled_by`**（但 disabled 实体不在 state machine → 自然不会进）；
  - `explicitly_included(eid)` = eid 在 `include_entities` 或匹配 `include_entity_globs`。
- HomeKit filter 语义由 `homeassistant.helpers.entityfilter.EntityFilter` 决定（`FILTER_SCHEMA(...)`）：
  - 有 `include_domains` 时：`include_entities` 最先放行；`exclude_entities` 最先排除（除了 include_entities）；然后 `include_entity_globs` / `include_domains`（排除 globs 除外）；否则不放行。
  - **关键**：要额外放行一个域包含外的实体，加 **`include_entities`**（不用改 `include_domains`）；要排除一个域已包含的实体，加 **`exclude_entities`**（并移出 `include_entities`）。
- 目前没有 zsh_bridge 的 HomeKit 同步设置；此前是 Chief 用 HomeKit 自己的 options flow 直接设的 filter。

---

## 2. 设计决定（先说清）

1. **唯一真源 = HomeKit entry 的 `options.filter`**。**不给 zsh_bridge 加新 options 字段 / 不改 `options.devices`**。本页每次打开都从 HomeKit filter + entity registry 实时算「现在是否同步」。
   - 好处：与 HomeKit 自带选项 UI 永远是一份数据；不会两处打架/迁移。
   - 代价：若 HomeKit 桥被删除了，状态也没了（本来就以它为准）；本页不能替代 HomeKit 集成自身。
2. **本页只改** `filter.include_entities` / `filter.exclude_entities` 里 **zsh_bridge 实体 id** 的条目；**不动 `include_domains`**、**不动 13 个美的 `exclude_entities`**、不动其它 option key / 其它 filter key。
3. **可勾选 = 非 disabled 的 zsh 实体（26 个）**。19 个 disabled 只在说明里出现（数量+名单），**不进多选 options**（它们在 HomeKit 里根本不会出现，不管 filter 怎么设）。
4. **hidden 1 个在可勾选列表里**（加 `（已隐藏）` 后缀），**默认不勾**。勾上 = 把它写进 `include_entities` → `explicitly_included` → 越过 hidden 跳过、进入 HomeKit。
5. **没有 HomeKit 桥 / 多个桥 / 桥未 loaded / filter 坏** → 只读提示，**不写**任何东西。
6. 保存成功后由 **HomeKit 自己的 update listener** 做 `async_reload(hk_entry.entry_id)`；**不**在流程里再手动 `async_reload` 一次（避免 double reload）。本流程**不`async_create_entry`改 zsh options**（options 没变；用同一份 `_options()` 关闭 → OptionsFlowWithReload 不触发 zsh reload）。
7. 无新依赖；无新 entity/设备；不改 entity_id / unique_id / 设备合并 / 38 通道 / 轮询。

---

## 3. 状态模型：读 HomeKit filter 算「每项是否勾着」

### 3.1 zsh 实体集合（45）

```
ent_reg = entity_registry.async_get(hass)
zsh = [e for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
       if e.platform == "zsh_bridge"]
assert len(zsh) == 45
```

- 只看这个 config entry 的 zsh_bridge 实体；不列其它集成（含 13 个美的、其它 switch）。
- 每条有：`entity_id`、`hidden_by`、`disabled_by`、`entity_category`、`device_id`、`name`（用户改名）等。
- **entity_id ↔ zsh_bridge aid**：entity registry entry 的 `unique_id == f"{entry.entry_id}_{aid}"`（现有 `ZshEntity` 规则）→ `aid = unique_id.removeprefix(f"{entry.entry_id}_")`；本页可用它把 entity 对应回 `options.devices` 的那条 device（如显示/排错用），但 **selector 的 value 是 entity_id**、不是 aid。45 条都要能对上（sfdd_deng 这类改过的 aid 也一样）。
- 房间/区域：从实体 area 或它 device 的 `area_id`（经 area registry 拿名字）；拿不到就不显示（排序的 tie-break 用 entity_id）。
- 显示名：用户的 entity registry name > 状态 `friendly_name` > entity_id。

### 3.2 HomeKit filter 的「当前同步」判定（照 HA 的规则）

```
ef = FILTER_SCHEMA(hk_entry.options.get("filter", {}))   # 用 HA 的 EntityFilter，别自己写一套
filter_fn = ef.get_filter()
explicit  = ef.explicitly_included(eid)                  # include_entities 或 include_entity_globs

blocked_hidden = (ent.entity_category is not None or ent.hidden_by is not None) and not explicit
state_present  = hass.states.get(eid) is not None
disabled       = ent.disabled_by is not None

in_homekit_now = (not disabled) and state_present and filter_fn(eid) and not blocked_hidden
```

- 这就是 HomeKit `async_configure_accessories` 的过滤 + 跳过条件（再加 `state` 是否存在的现实条件）：**`in_homekit_now` 就是默认勾选集合**。
- 现状核对：默认勾 **25** = 14 light + 6 climate + 4 cover + 1 fan；`disabled` 19；`hidden` 1（默认不勾）；可勾选 26。

### 3.3 显示分组

| 组 | 数量 | 在 `sync_entities` options？ | 默认勾? | 说明 |
|---|---:|---|---|---|
| 当前在 HomeKit（filter 放行、没 hidden） | 25 | ✅ | ☑ | 14 light + 6 climate + 4 cover + 1 fan |
| `hidden_by=user` 的灯 | 1 | ✅ label 加 `（已隐藏）` | ☐ | 勾 → 写 include_entities → 显式放行 |
| 域未被 include_domains 覆盖、但非 disabled | （当前 0）| ✅ | ☐ | 勾 → 写 include_entities |
| `disabled_by` 的灯 | 19 | ❌（只在 description 列名字/数量）| — | 需先去 HA 实体设置启用，回来才可勾 |
| **可勾选合计** | **26** |  | 默认 ☑ **25** | 45 − 19 |

- `hidden`/域未覆盖 的实体勾上：**只加 `include_entities`**（不碰 include_domains）→ HomeKit `explicitly_included` 生效。
- 未勾 = 当前在 HomeKit 的实体 → 写 `exclude_entities` + 从 include_entities 删；未勾的本来就不在 HomeKit 的 → 不改它的条目。
- **disabled 19 个永远不写它们的 include/exclude**（用户没勾/勾不到它们；以免误冲突）。

### 3.4 数字口径（description 里要出现）

`total=45`、`synced=25`、`disabled=19`、`hidden=1`、`selectable=26`、`selected_now=25`、`disabled_list`（19 个实体名，逗号分隔）。这些从上面算出来、动态填。

---

## 4. 入口与页面

### 4.1 `init` 菜单（新增第 5 个工作项）

`async_step_init` 的 `menu_options` 改为（顺序即显示顺序）：

| # | step | zh-Hans | en |
|---|---|---|---|
| 1 | `params` | 轮询参数 | Poll intervals |
| 2 | `devices` | 设备表 | Devices |
| 3 | `scan` | 扫描网关设备 | Scan gateway devices |
| 4 | `monitor` | 实时监测（按开关找通道） | Realtime monitor: press a wall switch to find the channel |
| 5 | **`homekit_sync`** | **HomeKit 同步** | **HomeKit sync** |
| 6 | `yaml` | 从 config.yaml 导入 / 导出 | Import / export config.yaml |
| 7 | `close` | 完成 / 取消 | Done / cancel |

- 插在 `monitor` 之后、`yaml` 之前；**6 个工作项 + 完成**。本文 **U-01** 更新 `docs/design-monitor.md` U-01（5 项 + 完成）的菜单项数/顺序；其它流程不动。
- 新 step id = `homekit_sync`（与 `menu_options` 的值同名）。

### 4.2 页面：`homekit_sync` 表单（`async_show_form`）

| 字段 | 类型 | 说明 |
|---|---|---|
| `sync_entities` | `SelectSelector(multiple=True, mode=LIST, sort=False)` | options = **26 个可勾选 zsh 实体**；`value = entity_id`；默认选中 = `in_homekit_now`（25 个）；可空（全不选 = 都不同步，合法） |
| `select_all` | `BooleanSelector`，默认 False | 勾上 → `wanted = 全部 26 个可选项`（忽略 `sync_entities`）；**不含 19 个 disabled** |

- **label 格式**（建议，确保唯一可辨）：`{domain} · {名称} · {entity_id}`（domain 直接用 entity_id 的域，不用中文译名，省一套译名），例：
  - `light · 客厅-氛围灯 · light.ke_ting_fen_wei_deng`
  - `cover · 主卧-布帘 · cover.zhu_wo_bu_lian`
  - 若实体 `hidden_by` 非空 → 末尾追加 `（已隐藏）`；若它的域不在 include_domains → 可加 `（域未包含）`（提示勾了会写 include_entities）。
  - **排序**：域顺序 `light → climate → cover → fan`；同域按区域名（有则）、显示名、`entity_id` 升序；`sort=False`（用我们给的顺序）。
  - name / area / entity_id 是数据（不翻译）；静态的「已隐藏 / 域未包含」后缀走三份翻译的新 key（如 `options.step.homekit_sync.hidden_tag` / `domain_missing_tag`）。
- 全选文案（data label 静态，无占位符）：zh `全选：同步所有可选项（含已隐藏的；不含已禁用的）`；en `Select all: sync every selectable entity (includes hidden ones; excludes disabled ones)`。
- `data.sync_entities` label：zh `要同步到 HomeKit 的实体`；en `Entities to sync to HomeKit`。
- `data.select_all` label：如上。
- 表单没有 `init` / 返回按钮（HA 对话框可关）；**关闭 = 不保存**。

### 4.3 description（占位符：`{hk_title}`、`{total}`、`{synced}`、`{disabled}`、`{hidden}`、`{selectable}`、`{disabled_list}`）

zh-Hans：

```
HomeKit 桥：{hk_title}

zsh_bridge 共 {total} 个实体。现在 HomeKit 里的 {synced} 个默认已勾；已禁用 {disabled} 个（不列入可选项，HomeKit 不会出现）；已隐藏 {hidden} 个（在列表里，勾上会显式加入 HomeKit）。可勾选 {selectable} 个。

勾上 = 希望它在 Apple「家庭」App 出现。只改 HomeKit 桥 filter 里 zsh_bridge 实体的 include_entities / exclude_entities：不改 include_domains，不动其它集成（如美的）的排除项，也不改 zsh_bridge 的设备表 / 轮询。
若某类型不在 HomeKit 的 include_domains 里，勾上会写 include_entities（不改你的 include_domains）。

保存后 HomeKit 桥会重建配件（可能有几秒断开）。HA 自带 HomeKit 选项里改了筛选，回来这里会按最新 filter 重新显示。

已禁用（不列入可勾；请先在 HA 实体设置里启用，再回来）：{disabled_list}
```

- en 同义：`HomeKit bridge: {hk_title}` / `zsh_bridge has {total} entities. ...` / 最后一行 `Disabled (not selectable; enable them in HA's entity settings first): {disabled_list}`。
- `disabled_list` 空时写 `（无）/ (none)`。`{hk_title}` = `entry.title`（实际 `HASS Bridge:21064`）。
- **不要**在 description 里写死 25/19/1/45（要占位符）。

### 4.4 说明页状态（不是表单的失败/前置状态）

| step | 触发 | 文案（要点） | menu |
|---|---|---|---|
| `homekit_sync_missing` | `async_entries("homekit")` 里找不到可用桥 | `没有找到 HomeKit 桥。请先在 设置 → 设备与服务 添加 HomeKit 桥（HASS Bridge）；本页只调已存在的桥的筛选。` | `init` |
| `homekit_sync_multiple` | 有多个 bridge 候选且无法唯一确定 | `找到多个 HomeKit 桥（{titles}）。请先在 HA 的 HomeKit 配置里确认；本页不猜。` | `init` |
| `homekit_sync_error` | HomeKit 配置项未 loaded / 更新异常 / filter 读不了 | `读取或更新 HomeKit 桥配置失败：{error}。本次没有改动。` | `init` |

- 这些状态都是 `async_show_menu(step_id=..., menu_options=["init"])`；不写任何东西。
- 找不到 / 多个 → 不显示 `sync_entities` 表单。

### 4.5 怎么找 HomeKit 配置项（不硬编码 entry_id）

- `entries = hass.config_entries.async_entries("homekit")`；无 → `homekit_sync_missing`。
- 只要 **bridge 模式** 的：`mode = entry.options.get("mode", entry.data.get("mode", "bridge"))`；`mode == "bridge"`（accessory 模式的一个实体一个 entry 不要）。
- 若 bridge 候选恰 1 → 用它（当前唯一就是 `HASS Bridge:21064` / `01MAME…`；**不写死该 id**）。
- 若多个 bridge：优先选「其 filter 当前放行任意 zsh 实体」的唯一一个；仍不唯一 → `homekit_sync_multiple`。
- 若 `entry.state` 不是 `ConfigEntryState.LOADED` → `homekit_sync_error`（读 `options` 可以，但不猜不写）。
- 没有额外权限系统：Options 入口本身要求管理员；读/写 `hass.config_entries` 为 HA 内部 API。异常 → `homekit_sync_error`（不崩 / 不写）。
- `filter` 缺失：按 `{}` 走 `FILTER_SCHEMA`（空 filter = 全包含，`explicitly_included` False）；不要当错误。filter 结构非法 → 提示 `homekit_filter_invalid`（不写）。

---

## 5. 保存：只改 HomeKit filter 的 zsh 条目

### 5.1 `wanted` 计算

- `select_all == True` → `wanted = selectable_ids`（26 个 `disabled_by is None` 的 zsh eid）。
- 否则 `wanted = set(user_input.get("sync_entities") or [])`；**必须是 `selectable_ids` 的子集**，否则 error。
- 可空：`wanted = set()` 也合法（→ 全部可勾选的都不同步）。

### 5.2 最小改动算法（用 HA 的 EntityFilter 做前后校验）

```
hk = find_bridge(...)
old = deepcopy(dict(hk.options))
f_old = old.get("filter") or {}
f = deepcopy(f_old)
sel = selectable_ids                                  # 26（当前非 disabled 的 zsh 实体）
f["include_entities"] = [x for x in f.get("include_entities", []) if x not in sel]
f["exclude_entities"] = [x for x in f.get("exclude_entities", []) if x not in sel]

ef = FILTER_SCHEMA(f)                                 # 用未改 zsh 的其余 filter（domains/globs）判断
for eid in sel:
    ent = ent_reg.async_get(eid)
    blocked = (ent.entity_category is not None or ent.hidden_by is not None) and not ef.explicitly_included(eid)
    base_in = ef(eid) and not blocked
    if eid in wanted:
        if not base_in:                               # 域未包含 / 被 exclude / hidden 等
            f["include_entities"].append(eid)         # 用 include_entities 显式放行
    else:
        if ef(eid):                                   # 域/glob 现在会放行 → 显式排除
            f["exclude_entities"].append(eid)

# 最终校验（必须）：用 FILTER_SCHEMA(f) + 同一 hidden 规则，26 个 sel 的 effective == wanted
```

- 说明：
  - **不改 `include_domains`**；不在 include 域里的想要 → `include_entities`。
  - 对「旧 `exclude_entities` 里、现在想放行」的：先被从 exclude 移除；移除后如果 by domain 已经放行 → **不用**再写 include_entities（保持最小；防止把 filter 变成 include-only）。
  - 若该实体在 `include_entities` 里但这次未勾 → 从 include_entities 移除并加入 exclude_entities。
  - 不在 sel 的（disabled 的 19、美的等非 zsh）**完全不动**；它们的 include/exclude/顺序 保留。
  - 空的 `include_entities`/`exclude_entities` 数组可以继续存在或保持原样；不新增 filter 其它 key。
  - 排序：non-zsh 保留原顺序；新加的 zsh 按 entity_id 升序追加（可选）。`select` 未改变时不写。

### 5.3 写 / reload / 返回

1. 同步前 **重新读** `hk_entry = find_bridge(...)` 的最新 `options`（不要用打开表单时的旧快照）；`f_old` 用最新。
   - 若用户在 HA 自带 HomeKit 选项里改过 → 这次以最新为准；只调整 sel 的条目（其它人的改动不丢）。
2. 若 `f != f_old` 或 `new_options != old`：
   - `changed = hass.config_entries.async_update_entry(hk_entry, options=new_options)`（**只需这一句**）。
   - HomeKit 集成在 setup 时注册了 `entry.add_update_listener(_async_update_listener)`；`async_update_entry` 会派发它的 update listener → `_async_update_listener` 调 `await hass.config_entries.async_reload(hk_entry.entry_id)` → 重建 accessory。
   - **不要**再手动 `await hass.config_entries.async_reload(hk_entry.entry_id)`（会触发两次 reload，HomeKit 会短暂断开两回）。测试里 `await hass.async_block_till_done()` 等 listener 的 reload 落完。
   - 如果实现一定要 await：可先等 `hass.async_block_till_done()` 或自己 `async_reload` 一次并接受 HA 后续 listener 再 reload（不推荐）；以「只由 listener 触发一次」为准。
3. 成功 → `return self.async_create_entry(title="", data=self._options())`（**zsh_bridge options 没变**）→ 关闭 Options 对话框。
   - `OptionsFlowWithReload` 的自动 reload 仅当 `async_update_entry(zsh_entry, options)` 返回 changed 才会 schedule；data 相同 → 不 reload zsh。UI 关闭即成功，无额外 toast。
4. 无改动（`wanted == current` 或算出的 filter 相同） → 不调 `async_update_entry`；照常关闭。
5. `async_update_entry` 抛异常 → `_LOGGER.exception` + `homekit_sync_error`（`error` 文案）→ 不写 zsh 任何东西；HK 保持旧值。

### 5.4 校验 / 错误重显

- 提交的 `sync_entities` 有不在 `selectable_ids` 的值 / 非字符串 → `async_show_form(step_id="homekit_sync", errors={"sync_entities": "invalid_selection"})`，保留输入 suggested；**不写**。
- 读 filter 失败或 filter 结构非法 → `homekit_sync_error`（或表单 `base` error）；不写。
- 表单校验失败重显时：`suggested` 含 `sync_entities` + `select_all`（`add_suggested_values_to_schema`），保持原有勾选；用户点取消/关窗口 → 什么都不发生。
- `select_all=True` 且 `sync_entities` 也传了 → 全选优先（忽略 sync_entities）。

### 5.5 与 HA 自带 HomeKit 选项 UI 共存

- 两边都改同一个 `hk_entry.options["filter"]`。本页每次**打开/提交都重新读** filter（不缓存）→ 在 HomeKit 自带 UI 里改完后，回本页就是新状态。
- 本页**只动 zsh 实体**的 include_entities/exclude_entities；`include_domains` / 其它集成（美的 13 个）排除项原样保留。
- 同时操作（两个窗口并发）是「后保存者覆盖」：没法原子合并；但我们在提交时重读最新，所以此前别人的改动不会因 stale 快照丢失（只可能在 milliseconds 内被 concurrently 覆盖）。
- 不要在 zsh 里再存一份「同步开关」（会双源不同步）。HomeKit 自带 UI 仍是高级筛选（可配 include/exclude 域、globs、entity_config 等）；本页只是它之上针对 zsh 实体的便捷清单。

---

## 6. 边界

- **disabled 19**：不可勾；description 里列数量+名字；不在 `sync_entities`；`select_all` 不含；它的 filter 条目（如果有）不动。想在 HomeKit 出现 → 用户先在「设置 → 设备与服务 → 实体」里启用该实体，再回来（它就不是 disabled，会进可勾选项）。
- **hidden 1**：在可勾选项里，label 加 `（已隐藏）`，默认不勾（因为 `in_homekit_now` False）。勾上 → 写 include_entities → explicitly_included → HomeKit 放行。
- **域未在 include_domains**：默认不勾（filter 不放行）；勾 → include_entities（不改 include_domains）；`include_domains` 13 个域原样。
- **空 filter**：FILTER_SCHEMA({}) → 全包含、无 exclude；仍按真实规则算。不要无脑写 include_entities（见 §5.2）。
- **无 HomeKit 桥 / 多桥 / 未 load / filter 坏**：只显示提示，不写。
- **`entity_registry` 里 zsh 实体少/多**：用当前 registry 实际列表（不写死 45）；description 的 total 是动态值。当前 45 为真机口径。
- **用户的改名**：清单显示用 entity registry 当前名 / state friendly name；不写任何 name。entity_id 作为 value 不变。
- **`entity_category`**：当前 zsh 无；过滤按 HomeKit 规则算（非 None 且未 explicitly included → 不算「在 HomeKit」），可类推。
- **entity_id/unique_id/设备/38 通道**：一律不动；本页只读 entity registry + 改 HomeKit filter。
- **不会改 zsh options**：`options.devices` / 轮询 / `entry.data` deep-equal；`OptionsFlowWithReload` 不因这次操作 reload zsh（除非 `async_create_entry` 数据竟与旧值不同——不可能，`_options()` 原样返回）。
- **HA 自带 HomeKit UI 的 include_domains 变化**：本页会实时按新 filter 算默认；不「修复」它。
- **权限**：HA Options 本来就是管理员入口；`config_entries.async_update_entry` 是内部 API；没有额外权限流程。找不到/访问异常给 `homekit_sync_error`。
- **空提交 / 全不选**：合法（= 把 26 个可勾选项全部不同步；19 disabled 不动）。没有「至少选一个」校验。

---

## 7. 测试点建议（给桥测 / 桥栈）

1. **状态计算（纯 helper）**：用 fake entity_registry + fake homekit filter：
   - 45 个 zsh 实体、19 disabled、1 hidden → total 45 / selectable 26 / synced 25 / hidden 1。
   - filter 含 `include_domains` 但某 domain 缺 → that entity 默认不勾；勾后会把 eid 加 `include_entities`（不 touch include_domains）。
   - hidden 的 eid：默认不勾；勾后 include_entities 出现 → explicitly_included True / effective True。
   - `include_entities` 已有的 eid：default 已勾；取消 → 从 include_entities 移，加 exclude_entities。
   - filter == {}（全包含）→ 默认=会包含的（25 含 disabled? disabled 不算/状态无）；不要乱写 include_entities。
2. **表单 / OptionsFlow**：
   - `init` menu_options 顺序（含 homekit_sync）。
   - 打开 `homekit_sync`：`sync_entities` options 26（不含 disabled）、默认 25；labels/排序；hidden 带 `（已隐藏）`；`select_all` default false。
   - submit：选中 → options 写入；unknown eid → error 重显；cancel → no write。
   - `select_all=True` → wanted=26；`sync_entities` 忽略；空选择合法。
   - 成功 path：`hass.config_entries.async_update_entry` called on homekit only; zsh options 没变 → 不 schedule reload。
3. **filter diff**：
   - fake hk filter（include_domains 13 + exclude_entities 13 美的）→ 保存后 include_domains / midea excludes / 其它 filter key 完全不变；只 zsh 相关改。
   - 取消 1 个已同步 → `exclude_entities` 加该 eid；其它 13 个 midea 仍在原顺序/原样。
   - 勾 1 个（域已 included）→ 从 exclude_entities 移除，不往 include_entities 乱加。
   - 勾 1 个（域未 included）→ include_entities 加该 eid（include_domains 不动）。
   - 二次保存同选择 → filter 一样（幂等），不再调用 update。
   - fake hk options `include_domains` count 13 前后相等。
4. **reload / listener**：用 hass fixture 造 fake homekit 配置项 + update listener；保存后 `hass.async_block_till_done()` 后 `entry.state` LOADED、filter 更新；listener 被调用 1 次（不 double）。
5. **边界**：找不到 HomeKit 桥、多个桥、未 loaded、filter 非法 → 相应 step / 文案；不写。`disabled` 的 eid 即使提交也不在 allowed。
6. **回归**：全量 pytest 原 275 + 新增；“Menu count update”的新断言；旧 scan/monitor/curtain/device grouping 全过；zsh 45 实体 unique_id/entity_id 没动。
7. **native 共存**：改 hk filter（模拟）后重新打开 `homekit_sync` → 默认 selection 跟进；submit 用最新 filter，别用旧 snapshot。

---

## 8. 可判定验收清单（U-01 … U-50）

> 本文 U 编号从 U-01 起（文档内独立；`docs/design-monitor*.md` / `design-device-grouping.md` 的 U 是各自编号）。每条可测（自动 / 静态 / 手工）。

### A. 入口与页面（U-01 … U-13）

- [ ] **U-01** `init` 菜单 6 个工作项 + 完成，顺序 = 轮询参数 / 设备表 / 扫描网关设备 / 实时监测（按开关找通道） / **HomeKit 同步** / 从 config.yaml 导入导出 / 完成；新 step = `homekit_sync`，中文 label `HomeKit 同步`，en `HomeKit sync`；本文更新旧 U-01 的菜单项数。
- [ ] **U-02** 选 `homekit_sync` → `async_show_form(step_id="homekit_sync")`（不是 menu）；title = `HomeKit 同步`；表单有 `sync_entities`、`select_all` 两个字段；不启动任何 task/网络请求。
- [ ] **U-03** `sync_entities` = `SelectSelector(multiple=True, mode=LIST, sort=False)`；options 恰 **26** 个（所有非 disabled 的 zsh 实体）；`value = entity_id`；默认选中 = `in_homekit_now` 的 **25** 个；19 个 disabled 不在 options。
- [ ] **U-04** label 格式 = `{domain} · {名称} · {entity_id}`（例 `light · 客厅-氛围灯 · light.ke_ting_fen_wei_deng`）；按域顺序 light→climate→cover→fan，域内按区域/显示名/entity_id 升序；hidden 的 label 末尾带 `（已隐藏）`；label/value 全不重复。
- [ ] **U-05** `select_all` 是 BooleanSelector、默认 False；为 True 时 `wanted` = 全部 **26** 个可勾选项（含 hidden 的 1 个、不含 19 disabled），忽略 `sync_entities`；文案含「全选…不含已禁用」。
- [ ] **U-06** description 占位符 `{hk_title}/{total}/{synced}/{disabled}/{hidden}/{selectable}/{disabled_list}` 有值；当前显示 `HASS Bridge:21064`、45 / 25 / 19 / 1 / 26，并列出 19 个 disabled 的名字（`disabled_list`）。
- [ ] **U-07** description 明确：只改 HomeKit 桥 filter 里 zsh 实体的 `include_entities` / `exclude_entities`；**不改 include_domains**、不动其它集成（美的）排除项、不改 zsh 设备表/轮询。
- [ ] **U-08** description 说明：保存后 HomeKit 桥会重建配件（几秒可能断）、zsh 实体身份（entity_id/unique_id）不变；HA 自带 HomeKit 改完回来按最新 filter 显示。
- [ ] **U-09** 不给 zsh_bridge 新增任何存储字段：无新 `options` key、无 `options.devices` 字段、无 `entry.data` 字段；唯一真源是 HomeKit options.filter。
- [ ] **U-10** 空选择合法：全不选提交 → 26 个可勾选都 `wanted=False`（写 exclude），不报 `no_selection`；`select_all`+有选项同时给 → 全选优先。
- [ ] **U-11** 成功提交 → `async_create_entry(title="", data=self._options())` 关闭对话框（data 与旧 options 相同 → 不触发 zsh reload）；界面无新 toast。
- [ ] **U-12** 未提交关闭窗口 / 取消 → 零写入 HomeKit options/filter；打开页面只读。
- [ ] **U-13** `sync_entities` 有不属于 26 个 allowed 的 entity_id / 类型不对 → 同表单 `errors.sync_entities="invalid_selection"` 重显（suggested 保留选择）；不写 HomeKit。

### B. 状态来源 / 发现 HomeKit 桥（U-14 … U-31）

- [ ] **U-14** zsh 实体来自 `er.async_entries_for_config_entry(ent_reg, entry.entry_id)` 且 `platform=="zsh_bridge"`，当前 45 个；只列它们（不列美的、其它集成、其它 HomeKit accessory 的实体）。每条 `unique_id == f"{entry.entry_id}_{aid}"` → 能 map 回 `options.devices` 的 aid（含 `sfdd_deng`）。
- [ ] **U-15** 用 HA 的 `EntityFilter`（`homeassistant.helpers.entityfilter.FILTER_SCHEMA`）把 `hk_entry.options.get("filter", {})` 转 filter：用 `ef(eid)` 与 `ef.explicitly_included(eid)`，不自写第二套包含语义。
- [ ] **U-16** `in_homekit_now(eid)` = `disabled_by is None` 且 `hass.states.get(eid)` 存在 且 `ef(eid)` 且（`entity_category` 且 `hidden_by` 都没阻挡，或 `explicitly_included`）——等价 HomeKit `async_configure_accessories` 的判定（再加 disabled/state 存在）。
- [ ] **U-17** 现状默认选中恰 25 = 14 light + 6 climate + 4 cover + 1 fan；与 Chief 从 HomeKit 实际配件数的 25 一致。
- [ ] **U-18** hidden 1 的灯：在 26 options 里、label 带 `（已隐藏）`、默认不勾（`in_homekit_now` false）；勾上提交后它进 `include_entities` → `explicitly_included` true → 视作可以进 HomeKit。
- [ ] **U-19** 19 个 disabled：不在 options 里；`select_all` 也不含；description 列出数量 19 + 名单；它们的 include/exclude 条目（若有）不被改。提示先启用再回来。
- [ ] **U-20** 某实体 domain 不在 `include_domains`：默认不勾（filter false）；可选；勾上只写 `include_entities`（不看 transport、不改 include_domains）。
- [ ] **U-21** 找桥：`hass.config_entries.async_entries("homekit")` → bridge mode（mode 取 options/data，缺省 bridge）；当前唯一命中 `HASS Bridge:21064`（id 01MAME…）；**不硬编码 entry_id/title**。
- [ ] **U-22** 没有 HomeKit entry → `homekit_sync_missing` 菜单 step，文案提示先添加 HomeKit 桥；不显示表单、不写任何东西；菜单 init。
- [ ] **U-23** 多个 HomeKit bridge 候选无法唯一确定 → `homekit_sync_multiple`，列出候选 titles；不写；菜单 init。
- [ ] **U-24** HomeKit entry 不是 `ConfigEntryState.LOADED` → `homekit_sync_error`（不写）；异常 / 读 options 失败也同此。
- [ ] **U-25** filter 缺失 → 以 `FILTER_SCHEMA({})`（全包含）走，不当错误；不为了「补」而乱写 include_entities。
- [ ] **U-26** `include_domains`（13 个域）和 13 个美的 `exclude_entities` 读取后显示在 state 中不被计入可选项；它们的内容由 U-33 验保持不变。
- [ ] **U-27** filter 的结构非法（非 dict / 值不是 list）→ `homekit_filter_invalid`/`homekit_sync_error`；不写。
- [ ] **U-28** 每次打开 `homekit_sync` 都重新读 HomeKit options.filter + entity registry（不缓存）→ 用户从 HA 自带 HomeKit UI 改后，回来显示全新状态。
- [ ] **U-29** counts（total/synced/disabled/hidden/selectable）与 option 数、默认选中数一致；description 不写死数字（全部占位符）。
- [ ] **U-30** `hass.states.get(eid)` 缺失 / entity_category 非空（若有）与 hidden 规则同 HomeKit：默认不算 in。
- [ ] **U-31** 状态读取只读：不调用 `hass.config_entries.async_update_entry` / 不写 registry；仅展示。

### C. 保存 / filter 算法（U-32 … U-46）

- [ ] **U-32** 提交时重读 `hk_entry = find_bridge(...)` 的最新 options（不用表单打开时的旧 snapshot）；只基于最新 filter 计算。
- [ ] **U-33** 保存后 `hk_entry.options["filter"]["include_domains"]` 13 个域逐项相同（顺序也同）；filter 其它 key（globs/domains）原样；`hk_entry.options` 其它 key（entity_config/devices/…）原样；13 个美的 exclude_entities 逐项仍在。
- [ ] **U-34** 保存后用 `FILTER_SCHEMA(new_filter)` + 同 hidden 规则算 26 个可勾选项：**有效状态 == wanted**（逐项，全 26）。
- [ ] **U-35** 「勾上」路径：想从无到有 → 若之前被 exclude_entities 挡则先从 exclude 移除；若移后仍不能进（域没 include / hidden 非 explicit）则加 `include_entities`；不修改 include_domains。
- [ ] **U-36** 「取消」路径：本来被 domain 包含的 → 加 `exclude_entities`，并从 `include_entities` 移除（如果有）；之后 filter 判 false。
- [ ] **U-37** 只动 26 个可勾选 zsh 实体的条目；非 zsh 条目（美的 13 等）及 disabled 19 的条目原样；不产生重复、不丢别条目。
- [ ] **U-38** 幂等：同样选择保存两次 → 第二次 filter 与第一次后相同；不再调用 `async_update_entry`；数组不 churn（no 无故重排）。
- [ ] **U-39** 成功时调 `hass.config_entries.async_update_entry(hk_entry, options=new_options)`；HomeKit 的 update listener 会调 `async_reload(hk_entry.entry_id)`（reload 一次）；不额外手动 reload（不 double）。
- [ ] **U-40** 保存成功后 zsh entry `options` / `entry.data` deep-equal 原样；无新字段 → `OptionsFlowWithReload` 不触发 zsh reload（`async_update_entry(zsh)` 返回 False / 不 schedule）。
- [ ] **U-41** 等 `hass.async_block_till_done()` 后，hk_entry.options.filter 已是新值（变更已落库/内存）；HomeKit reload 能跑通（hass fixture / fake 可验）。
- [ ] **U-42** 保存后再次打开 `homekit_sync`：默认选中 = 刚保存的 wanted（新 filter 读出来一致）。
- [ ] **U-43** `async_update_entry` 抛异常 → catch + `homekit_sync_error` / 错误文案，不写 zsh 任何东西；HomeKit filter 不变。
- [ ] **U-44** 无改动（wanted == 当前、filter 算出相同）→ 不调 `async_update_entry`；仍正常关闭。
- [ ] **U-45** 保存不影响 entity_id / unique_id / 设备归属 / 实体数量（45）/ 设备合并（21）/ 38 通道（34 light + 4 curtain）；不新建 entity。
- [ ] **U-46** 提交时别的窗口改过 HomeKit filter → 用最新 filter 做 diff 并保留它的改动（只动 zsh ids）；不覆盖别人的 include_domains/其它 exclude 改动。

### D. 限定 / 文档 / 测试（U-47 … U-50）

- [ ] **U-47** 无新依赖（manifest 仍 `tinytuya==1.22.0`）；无新 entity；不改轮询/coordinator/扫描/监测/设备合并；只新 flow + 翻译。
- [ ] **U-48** README 加「HomeKit 同步」使用说明（Options 第 5 项、只调 filter、disabled/hidden 怎么处理）；两处 `275` 计数改成实测新数（树里的 `275 项` + `# 275 passed`）。
- [ ] **U-49** `tests/README.md` 加新测试文件/项数 + 总数（从 275 更新，历史行保留）；新 acceptance/test-report 文档按惯例（e.g. `docs/acceptance-homekit-sync.md`）；`docs/design.md` 加与本页的关系（或在 README 文档索引）。
- [ ] **U-50** 全量 pytest 通过（原 275 + 新增）；旧 118 / 59 / 54 / 64 / 56 / 50 / 48 条验收语义不受破坏；未验证项（真机 HomeKit 桥 reload 实际配件变化）在 §9 如实列。

### 合计

- **50 条**（U-01 … U-50）：A 13（U-01…U-13）· B 18（U-14…U-31）· C 15（U-32…U-46）· D 4（U-47…U-50）。
- 核对：`grep -c '^- \[ \] \*\*U-' docs/design-homekit-sync.md` → `50`；U-01 起连续不重。
- 关键 10 条：**U-01、U-03、U-15、U-16、U-21、U-33、U-34、U-39、U-40、U-48**。

---

## 9. 未验证 / 待确认（诚实清单）

- 现状数字（45 实体 / 19 disabled / 1 hidden / 25 HomeKit / filter 13+13 / HASS Bridge:21064）来自 Chief 2026-12-29 的 HA 数据；**本设计未在真机执行**。
- HA 2026.8.3 的 `homekit` entry 的 `mode` 字段在 options 还是 data 未实测（设计按 `options.get("mode", data.get("mode","bridge"))` 兼容）；如实际不同，按「bridge candidates = 非 accessory」选。
- HomeKit `entry.async_update_entry` 会触发它的 update listener（`_async_update_listener` → `async_reload`）这一路按 2026.8.3 source 推；真机 accessory 重建时长/短暂断连未实测。
- 「19 disabled 的实体不在 `hass.states`」是从 HomeKit 遍历 states 的代码 + Chief 的「不在 HomeKit」推；如果实际 disabled 有 state，也按 `disabled_by is not None` 排除（设计已经 so）。
- hidden 的 `explicitly_included` 路径（加 include_entities 后 HomeKit 会放行）按 `async_configure_accessories` 代码推，未真机试。
- `entity_registry` 是否有 entity 级 area 字段未核实；房间前缀是「能拿就带，拿不到不影响排序/功能」。不依赖它。
- 真机 filter 的巨大 list / HomeKit reload 是否影响当前已连接 iOS 设备未验证。
- 其它既有未验证项沿用 `docs/acceptance*.md`。

## 10. 待答问题（无阻塞）

已定取舍（Chief 可改）：

1. **不加 zsh 存储字段**；唯一真源 = HomeKit filter。没有单独的 `homekit_sync` option。
2. 可勾选 = 26 个非 disabled zsh 实体；19 disabled 只在 description 列（不列可勾）；hidden 1 个在列表里带标注、默认不勾。
3. 清单是**一个** `SelectSelector(multiple, LIST)`（按域排序+前缀，无分组标题——HA Selector 不支持）；加 `select_all` Boolean 折衷（含 hidden、不含 disabled）。
4. 保存只动 `include_entities` / `exclude_entities` 的 zsh ids；`include_domains` 不动；域的 include 缺 → 用 `include_entities` 补。
5. HomeKit reload 交给它的 update listener；不手动二次 reload。成功后 `async_create_entry(..., self._options())` 关闭对话框（zsh options 不变）。
6. 找桥：homekit 的 bridge entry；唯一用；多个时按「当前 filter 放行 zsh 实体的」唯一匹配，否则报 `homekit_sync_multiple`；没有 → `homekit_sync_missing`。
7. 空选择 = 全部不同步（合法，无 no_selection 错误）。

---

## 11. 文档更新清单（实现后）

| 文件 | 改什么 |
|---|---|
| `README.md` | Options 节加第 5 项 **HomeKit 同步**（清单、默认在 HomeKit 的 25、disabled 19/hidden 1 的处理、只改 filter、不改 include_domains/美的）；树里 `275 项` 和 `# 275 passed` → 实测新数 |
| `tests/README.md` | 新测试文件/项数、新的总计数（275 → 新）；历史数字保留；加「HomeKit 同步清单」段落 |
| `docs/design.md` | 摘要区/Options 段加引用本文；如要同时改 §7 菜单项数（5→6 工作项）做成 addendum 不改旧条编号；不改旧 118 |
| **本文** `docs/design-homekit-sync.md` | 设计基线 |
| `docs/acceptance-homekit-sync.md`（新增，验收方写） | 按 U-01…U-50 逐条 |
| `docs/test-report-homekit-sync.md`（新增，测试方写） | 新测试数据、计数、未覆盖 |
| `docs/test-report.md`（可选） | 顶部追一行本轮测试摘要（计数同 README），不动旧结论 |
| `docs/acceptance-monitor*.md` 等旧验收 | **不改**；如需可加注「菜单项数见 homekit-sync U-01」 |
| `docs/config.example.yaml` | 不改（没有 HomeKit 字段） |

- 计数 `275` 现在在 `README.md`（树 `275 项` / `# 275 passed`）与 `tests/README.md:11` 等处；实现/测试后 `grep -rn '275' README.md tests/README.md` 逐处核，旧历史行可留但「当前」要改对。**别只改一处**。
- 不要改 `docs/design-monitor*.md`、`docs/design-device-grouping.md`、`docs/design-curtain-invert.md` 的旧验收语义（只引用本文的菜单项数更新）。

---

## 12. 参考 / 改动落点（给实现）

- `custom_components/zsh_bridge/config_flow.py`：
  - `async_step_init` 的 `menu_options` 加 `homekit_sync`（在 `monitor` 后、`yaml` 前）。
  - 新 `async_step_homekit_sync(self, user_input=None)`：算 state → `async_show_form(step_id="homekit_sync", data_schema=..., description_placeholders=...)`；submit 做 diff/写 HK/关闭。
  - 新 helper：`_homekit_sync_state()`（zsh entities/ef/effective/default lists）、`_find_homekit_bridge()`；错误 step `homekit_sync_missing` / `homekit_sync_multiple` / `homekit_sync_error`。
  - 新 errors：`invalid_selection`（`sync_entities` 字段）/ `homekit_filter_invalid`（base）。
  - 复用 `self._options()` / `self.config_entry`；不碰 `OptionsFlowWithReload` 的 `async_create_entry` 语义。
- `strings.json` + `translations/zh-Hans.json` + `translations/en.json`：`options.step.init.menu_options.homekit_sync`；`options.step.homekit_sync.{title,description,data.sync_entities,data.select_all,data_description.*}`；`options.step.homekit_sync_missing` / `homekit_sync_multiple` / `homekit_sync_error`；`options.error.invalid_selection`、`homekit_filter_invalid`（若 error keys）。
- **不改**：`coordinator.py` / `entity.py` / `light.py` / `climate.py` / `fan.py` / `cover.py` / `discovery.py` / `monitor.py` / `validators.py`；`entry.options` / `options.devices` 没有新字段。
- 用 HA：`homeassistant.helpers.entityfilter.FILTER_SCHEMA`（`EntityFilter` 的 `.get_filter()` / `.explicitly_included()`）；`homeassistant.helpers.entity_registry` 的 `async_entries_for_config_entry`；`homeassistant.config_entries` 的 `async_entries("homekit")` / `async_update_entry(hk_entry, options=...)`；`ConfigEntryState.LOADED`。
- HA 2026.8.3 source 依据：`components/homekit/__init__.py` 的 `async_configure_accessories`（filter → entity_category/hidden → explicitly_included）；`components/homekit/config_flow.py` 的 filter keys（include_domains/include_entities/exclude_domains/exclude_entities）；`components/homekit/__init__.py` 的 `entry.add_update_listener(_async_update_listener)`（调 `async_reload`）；`helpers/entityfilter.py` 的 `FILTER_SCHEMA` / `EntityFilter.explicitly_included`。
