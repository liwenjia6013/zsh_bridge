# zsh_bridge HA 集成 · 设备与网关一致：按物理模块合并 · 设计 v1

> 阶段 1 设计交付 · 2026-12-27 · 桥设（UI 设计）
> 基线：`custom_components/zsh_bridge` @ `0387d62`（`entity.py` / `__init__.py` / 34 个 light 设备现状）
> 本轮只新增本文档：不改代码 / config / secrets，不 commit / push。阶段 2 由桥栈按本文实现。

---

## 0. 一句话方案

**把 HA 的 46 个 zsh_bridge 设备收敛为与网关 loadModules 一致的 21 个物理模块设备**：

```
46 现在 = 34 个「灯」设备（10 个复合开关的 dp24–27 每路一个）
        + 5 空调 + 1 地暖 + 1 新风 + 4 开合帘电机
        + 1 个「智好生活桥」hub（via_device 落点，无实体）

21 之后 = 5 空调 + 1 地暖 + 1 新风
        + 10 个复合开关设备（同 cid 的 2–4 路灯实体共用 1 个设备）
        + 4 开合帘电机
        （不新建 hub）
```

- **不改实体身份**：34 个 light 实体的 `unique_id`、`entity_id` 原样；45 个实体的集合不变。用户改过的实体名、entity_id、区域、仪表盘、自动化引用**保留**。
- 同一 cid 的 2–4 个 light 实体合并到**一个**新 HA「复合开关」设备下（10 个设备），一实体都没重建；旧 34 个「灯」设备 + hub 设备做**幂等**清理。
- **不再有 hub 设备、不再有 `via_device`**；`gateway_hub_identifier` 只保留作「找旧 hub 删除」的 legacy lookup。
- 其它全不动：38 通道、实时监测、轮询、`options.devices`、5 种设备类型语义、无新依赖。

---

## 1. 现状 → 目标

### 1.1 数字（Chief 从 HA 设备注册表核对）

| 模块 | 现在 HA 设备数 | 目标设备数 | 动作 |
|---|---|---|---|
| 空调 | 5 | 5 | 不变（KNX，一 aid 一设备） |
| 地暖 | 1 | 1 | 不变 |
| 新风 | 1 | 1 | 不变 |
| 复合开关（10 cid） | **34** 个「灯」设备（每 `aid` 一个） | **10** 个 | **按 cid 归并**（4 路×6 / 3 路×2 / 2 路×2 = 34 路） |
| 开合帘电机 | 4 | 4 | 不变 |
| 智好生活桥 hub | 1 | **0** | 删除；全部设备 `via_device_id = None` |
| **合计** | **46** | **21** | |

- 实体不变：**45** 个 = 6 climate + 1 fan + 34 light + 4 cover。
- 10 个复合开关 cid 的路数：6 个 4 路（24 个通道）+ 2 个 3 路（6）+ 2 个 2 路（4）= **34**；全部都已作为 34 个 light 实体存在。
- 4 个开合帘电机、7 个 KNX 设备（5 空调+1 地暖+1 新风）**已经是「一模块一设备」**，不改它们的设备标识/名字/区域。

### 1.2 本轮要做的

- 新设备标识（按 cid）、设备名/model、每路 light 的默认实体名。
- 迁移：新建 10 个复合开关设备 → 把 34 个 light 实体的 `device_id` 迁过去 → 清 via_device → 删旧 34 个灯设备 + hub。
- 幂等 / 部分完成可续跑 / 失败不丢数据 / 旧遗留清理 / 用户区域/名字的迁移取舍。
- 验收清单（U 编号）与验收标准。

### 1.3 明确不做

- **不改 `unique_id` / `entity_id`**；**不删除、不重建任何实体**（只改 entity registry 的 `device_id`）。
- **不改 `options.devices`**（aid / name / cid / dp / state_dp 一个字节不动）；不改轮询参数；不改 `entry.data`。
- 不改 5 种设备类型语义、不改 38 通道（34 light + 4 curtain）口径、不改实时监测 / 扫描。
- 不新增依赖、不新增 HTTP endpoint / UI 流程、不加「重新识别」。
- 不删 7 个 KNX 设备 / 4 个 curtain 设备；不动它们的 identifier / name / area；只清它们的 `via_device_id`。
- 不替用户填新区域；不做批量实体改名。

### 1.4 已知影响（要提前说）

- 34 个 light 实体的 `device_id` 会换到新的复合开关设备（同一 `entity_id` 的**实体**还在）。
  - ✅ 以 `entity_id` 引用：仪表盘卡片、automation / script / scene / 模板、统计/历史——全不受影响。
  - ⚠ 以**旧 light 设备 `device_id`** 做「设备触发器 / 设备条件」的自动化：旧设备被删，引用会失效，需要重新指向新的复合开关设备（HA 的 device 自动化的设备引用无法在原 device 被合并时自动迁移）。
  - ⚠ 一个 cid 下多个旧灯设备的 `area_id` 若不同，一个设备只能留一个：取**最多**的非空 area（并列取 dp 最小的旧设备），并 `WARNING` 列出；`name_by_user` 同理（唯一才继承）。详见 §2.4。
- 实体默认显示名（未被用户改名的）会从旧「`灯 cid · dp24`」改成 `复合开关名 dp24`；改过名的不动。
- 回滚到旧版本：旧代码会按旧 identifier 重建 34 灯设备 + hub；entity_id/unique_id 不变仍可对齐（但 device 区域/名可能丢，不建议回滚；需要回滚就走备份）。

---

## 2. 目标设备模型

### 2.1 新设备 identifier（按 cid）

新增 helper：

```
def switch_identifier(entry_id: str, cid: str) -> tuple[str, str]:
    return (DOMAIN, f"{entry_id}::switch::{cid}")

def switch_device_name(cid: str, n_channels: int) -> str:
    cn = {4: "四", 3: "三", 2: "二"}.get(n_channels)
    return f"{cn}路复合开关 {cid}" if cn else f"复合开关 {cid}"
```

- 10 个复合开关设备：`identifiers = {switch_identifier(entry.entry_id, cid)}`，**cid 使用 config 里原样（小写 hex）的 cid**，一 cid 一个设备。
- `::` **不在 aid 的合法字符集**（`AID_RE = ^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$`，不含冒号）→ 与旧的 `(DOMAIN, f"{entry_id}_{aid}")` 不会撞。entry-scoped 也避免多 entry 冲突。
- 7 个 KNX 设备 + 4 个 curtain 设备：identifier **不变**，仍是 `device_identifier(entry_id, aid)`；一 aid 一 device。
- 无 cid 的 light（边界）→ **不归并**，继续用旧 `device_identifier(entry_id, aid)` 的单独设备（见 §3.5）。
- **不**把 34 个旧 light identifier 加到新 group device 的 identifiers 里（避免 HA 设备身份合并的歧义）；旧 identifier 只用于「找到旧设备 → 迁移/删除」。

### 2.2 复合开关设备元数据

| 字段 | 值 |
|---|---|
| `name` | `switch_device_name(cid, n_channels)`：`四路复合开关 <cid>` / `三路复合开关 <cid>` / `二路复合开关 <cid>`；**n 不是 2/3/4 时** `复合开关 <cid>` |
| `identifiers` | `{switch_identifier(entry.entry_id, cid)}`（只有这一个） |
| `model` | `复合开关` |
| `manufacturer` | `智好生活`（不变） |
| `sw_version` | `INTEGRATION_VERSION`（1.0.0） |
| `config_entry_id` | `entry.entry_id` |
| `via_device` | **无**（不设置） |

- `n_channels` = 该 cid 下**已配置的 light 设备数**（当前 6×4、2×3、2×2 → 正好与网关的 6 four / 2 three / 2 two 一致）。
- **不用 loadModules 取类型名**（setup 不新增网络请求）；通道数不够 2/3/4 就用通用 `复合开关 <cid>`，不虚报「四路」。
- 真机示例：`四路复合开关 a4c138af97774bfb`、`三路复合开关 a4c138169fd3c47d`、`二路复合开关 a4c1389f8a38d578`。
- 不再新建 `智好生活桥（host）` hub 设备；`HUB_MODEL` 不再用于创建，`gateway_hub_identifier` **保留**（仅用来找旧 hub 以便删除——不是新 `via_device` 落点）。

### 2.3 实体命名（34 个 light）

- `_attr_has_entity_name = True` 保持；`unique_id` / `entity_id` 不动。
- **用户改过名**（`entity_registry` 的 `name` 非空，如「次卧-射灯」「客厅-氛围灯」「书房-灯带」）→ **保持原样**，不写也不清。
- **没改过名**（`entity_registry.name is None`）→ light 实体给一个默认后缀 `_attr_name = f"dp{state_dp}"`（`state_dp` 即该路 dp，24–27）：
  - 显示 = `{设备名} {后缀}` → 例 `四路复合开关 a4c138af97774bfb dp24`。
  - 用 dp 号（和监测/扫描里的 `dp24` 同一个词），不用「第 N 路」序数（省得和 2/3/4 路排序纠缠）。
  - 同组 4 个实体后缀互不相同（dp24/25/26/27），不会重名。
- `ZshLightEntity` 覆盖 `_attr_name` 即可（`ZshEntity.__init__` 现在是 `None`；其它平台不改）。**不**把 `entity_registry.name` 写成默认名（否则以后就不是默认名了）。
- **非 light 的平台**（climate / fan / cover）仍 `_attr_name = None` → 显示 = 设备名（现状不变）。
- 旧的 config `dev.name`（如 `灯 cid · dp24`、`四路复合开关 cid · dp24`、`sfdd灯`）**不拿来**当合并后的实体名——它是 per-channel 的配置名，合并后仅用于 options/扫描显示；实体用户改名仍只看 entity registry。

### 2.4 device 级的 area / name_by_user / labels

一个组只有一个 device，旧 2–4 个设备若各自不同只能取一个；规则必须确定（**只在新 group device 刚建 / 对应字段还空时做一次，之后不覆盖用户后来的修改**）：

- **area_id**：取旧 light 设备的非空 `area_id` 中出现**次数最多**的；并列取 dp 最小的旧设备的。若所有旧都无 area → 不设。若多个不同 → `WARNING` 列出冲突；组设备已有 area（用户改过/重载再来）→ 不覆盖。
- **name_by_user**：若旧 light 设备中「非空 name_by_user 的唯一值」恰有 1 个 → 继承到 group device 的 `name_by_user`；有多个不同值 → 不猜、保留 canonical name、`WARNING`；不覆盖已有值。
- **labels**：旧 light 设备 labels 的并集写入 group device 的 labels（若已有则并集）。
- 其它 device 字段（disabled_by 等）不处理；**7 个 KNX / 4 个 curtain 的 area/name_by_user 不动**。

---

## 3. 迁移：旧设备 → 新设备（幂等）

### 3.1 时机

- 在 `async_setup_entry` 里、`async_forward_entry_setups` **之前**跑一个幂等 helper（eg. `_async_sync_device_groups(hass, entry, devices)`）。
- 每一次 setup/reload 都会跑（无 migration flag）：它靠「是否存在旧 identifier」判断，已经是 21 的状态下是 no-op（快）。
- 首次安装（没有任何旧 registry）也走同一路径：直接创建 10 个 group device、不建 hub，得到 21。
- `_prune_stale_entities` 继续跑（entity 集合的预期 `unique_id` 完全没变，不会误删）。

### 3.2 步骤（顺序不能乱）

```
0) 计算（纯内存，不改 registry）：
   groups = { cid: [light dev with cid...] }        # 用 dev["cid"]，不看 aid 前缀
   对每组 n = len(members)；group_id = switch_identifier(entry_id, cid)
   计算 area / name_by_user / labels 的迁移候选（§2.4）

1) 为 10 个 cid 调 device_registry.async_get_or_create(
       config_entry_id=entry.entry_id,
       identifiers={switch_identifier(entry_id, cid)},
       name=switch_device_name(cid, n), manufacturer=MANUFACTURER,
       model="复合开关", sw_version=INTEGRATION_VERSION)
   → 得到 group device.id（同 cid 重复 setup 返回同一个，不会新建）

2) 对每个有 cid 的 light 设备（旧 per-aid device）：
     old = device_registry.async_get_device(
               identifiers={device_identifier(entry.entry_id, aid)})
     if old is None or old.id == group.id: continue
     for ent in entity_registry.async_entries_for_device(
                    entity_registry, old.id, include_disabled_entities=True):
         entity_registry.async_update_entity(ent.entity_id, device_id=group.id)
         # 只改 device_id——不动 entity_id / unique_id / name / area / labels
     # 只有 old 上已无任何 entity 才删它：
     if entity_registry.async_entries_for_device(entity_registry, old.id,
                                                 include_disabled_entities=True) == []:
         device_registry.async_remove_device(old.id)

3) 对本 entry 的所有 device：若 via_device_id 非空 → device_registry.async_update_device(id, via_device_id=None)
   （先清引用，再删 hub！）

4) hub = device_registry.async_get_device(identifiers={gateway_hub_identifier(entry.entry_id)})
   若 hub 存在且无 entity → device_registry.async_remove_device(hub.id)

5) 历史遗留（可选、只做安全清理）：本 entry 下 `identifiers` 只有 zsh_bridge 的、
   无实体、且不在 expected 集合里的旧 device → remove；**有 entity / 与其它整合共用的 → 不动**。
   expected = 10 个 group id + 7 KNX + 4 curtain 的 device_identifier + 无 cid light 的旧 id

6) 应用到 group device 的 area / name_by_user / labels（§2.4；只填仍为空/新建的字段，不覆盖用户已有值）。
   （可放在 1) 之后、2) 之前的任意点；同一 setup 内完成）

7) 记录：INFO 一行 `设备按物理模块合并：34 灯设备 → 10 复合开关设备；移除 hub；共 21 个设备`（仅迁移有变化时打）。
```

- **必须的 3 个不变量**：
  1. 先 `async_get_or_create` group → 再把 entity.device_id 移过去 → **最后**才 `async_remove_device(old/hub)`。
  2. 删除任何 device 前，`er.async_entries_for_device(..., include_disabled_entities=True)` 必须为空（防止 HA 把 device 的 entity 一起删掉）。
  3. 先清完所有 `via_device_id`，再删 hub。
- 只改 `entity_registry` 的 `device_id`；不改 `entity_id` / `unique_id` / `name` / `area_id` / `disabled_by` / `hidden_by` / `labels` / `aliases`。
- 不删除 7 KNX / 4 curtain 设备，不动它们的 name/area；只清 via。
- `entity_registry.async_update_entity(..., device_id=group.id)` 是 HA 官方「把实体迁到另一设备」的路径；不重建实体、不改 unique_id，所以 HA 的 entity_id / 历史统计 / 引用照旧。
- `device_registry.async_get_or_create` 传 `identifiers` 是单一 source of truth；**不**把旧 identifier 塞进 group ids。

### 3.3 幂等（重复 setup / reload）

- 第 2 次 setup：`async_get_or_create` 返回同 10 个 group（device.id 稳定）；旧 light identifier 查不到 → 不再 move；via 已 None；hub 已不存在 → 全 no-op。
- 结果：21 个 device id **集合完全相同**，34 个 entity 的 device_id 仍 10 个 group，没有新增/删除；日志无 error。
- 无持久 migration flag（不往 options 写东西）；状态完全从 registry 推导 → 重复执行安全。

### 3.4 部分完成 / 失败回退

- 所有步骤都按「存在就更新，不存在就创建」做，**可重入**：若上次在 step 2 或 4 中途中断，下一次 setup 会从 1 再开始补齐。
- **失败不丢**：若某一步抛异常 → `_LOGGER.exception("设备合并迁移失败；保留旧设备，下次重载重试")`，**不让 `async_setup_entry` 失败**（integrations 仍加载，实体仍可用）；且此时尚未删除有实体的旧设备，无数据丢失。
- 「仍有 entity 的旧设备绝不删」：若某个 entity 的 `device_id` 更新失败 / 还有 entity 挂在 old 上 → 不调 `async_remove_device(old)`，留待下次重试。
- 不做自动回滚到 46（旧 device 一旦删了就没有）；失败时维持现状并继续重试。若实现阶段发现新 group 已经建好只是 entity 没搬完，下一次即可续完。
- 部分完成的中间态最多是多出一些空 group / 空 old device，不会改变 entity_id / unique_id。

### 3.5 边界

| 边界 | 处理 |
|---|---|
| **改过 aid（`sfdd_deng`）** | **绝不能用 aid 前缀判断归属**。按 `dev["cid"]` 归组：`sfdd_deng`（cid `a4c1389f8a38d578`）与其同 cid 的 `light_..._24` 一起归到 `二路复合开关 a4c1389f8a38d578`。`unique_id = entry_id + "_sfdd_deng"` / entity_id 原样；这组 2 个 light 实体都在。 |
| light 有 `cid` 但 aid 不是 `light_*` | 照样按 cid 归组（看字段，不看 aid 形状） |
| **无 cid 的 light**（或 `cid` 空） | 不归并，保留旧 identifier 的 standalone device（不删、不改名）；仍 1 个实体 1 个设备。计为 expected 设备，不进 10 个 group |
| 该 cid 只有 **1 个** light | 仍建 1 个 `复合开关 {cid}` 设备（1 实体）；n=1 → 通用名（不叫二路） |
| 同一 cid 多 aid / 多通道 | 全都归同一个 group（4/3/2 路） |
| 非 light 的设备 | 一律不动 identifier；只清 via_device |
| 旧 light 设备下还有 disabled/hidden 的实体 | `include_disabled_entities=True` 一并迁 device_id（不改 disabled/hidden） |
| 旧 light 设备还有别的 entity（非 zsh_bridge） | 不动设备（不能删）；只迁 zsh_bridge 的 entity 并保留旧设备 |
| device registry 里其它历史遗留设备 | 只清理「本 entry、仅 zsh_bridge identifier、无 entity、不在 expected」的；与其它整合共享 identifier 或有 entity 的不碰 |
| 用户设备改名 `name_by_user`、区域冲突 | §2.4：唯一才继承；冲突有 warning、不猜；组已有 area 不覆盖 |
| 用户改了实体名 / entity_id | entity_registry 的 name / entity_id 原样；不调用改名/改 entity_id 的 API |
| 用户在 dashboard / 自动化引用 entity_id | 仍然有效（entity_id 没变） |
| 用旧 light `device_id` 的设备触发器/条件 | 会失效 → 需重新指向「复合开关 cid」设备（§1.4 已知影响） |
| 设备数量读到不是 21 | 校验/日志；不擅自删未知设备 |
| `gateway_hub_identifier` | 保留 helper 仅作 legacy lookup；新路径不创建 hub、不设置 `via_device`；`HUB_MODEL` 不再用于创建 |

---

## 4. 与 38 通道 / 实时监测的兼容

- `options.devices` 完全不变：34 个 light 的 aid / name / cid / dp / state_dp 原样；4 个 curtain 原样。
- `monitor.channels_from_devices` / `scan` 的 38 通道（34 light dp24–27 + 4 curtain dp1）**不变**（没有改任何通道字段）。
- `entity.unique_id` 仍是 `f"{entry.entry_id}_{aid}"`；所有旧扫描/监测的 label → 设备对应逻辑不受影响。
- `runtime.devices`、coordinator、轮询参数、`entry.data` 不变。
- 该迁移只动 `device_registry` 与 `entity_registry.device_id`，**不**动 `hass.states`、不重启 coordinator、不触发 reload。

---

## 5. 日志 / 文案（无新 UI）

- 仅日志（INFO，只在有变化时打一次）：`设备按物理模块合并：34 个灯设备 → 10 个复合开关设备，移除 hub，共 21 个设备。`
- 冲突日志 WARNING：`cid {cid} 的旧灯设备区域不一致：…（取 …）`；`cid {cid} 的 name_by_user 有多个不同值，保留默认名`。
- 迁移失败：`_LOGGER.exception("设备合并迁移失败；保留旧设备，下次重载重试")`。
- 不新增 Options 流程 / 对话框 / 按钮 / 翻译 / 通知。

---

## 6. 可判定验收清单（U-01 … U-50）

> 本文 U 编号从 U-01 起（文档内独立编号；`docs/design-monitor*.md` 的 U 编号是另一份）。每条可测（自动 / 静态 / 手工）。

### A. 目标设备模型（U-01 … U-14）

- [ ] **U-01** 从当前 46 设备状态 setup 后，`device_registry.async_entries_for_config_entry(entry.entry_id)` 恰 **21** 条：5 空调 + 1 地暖 + 1 新风 + **10 复合开关** + 4 开合帘电机。
- [ ] **U-02** 没有任何 zsh_bridge 设备带旧 hub identifier（`(DOMAIN, f"{entry.entry_id}_gateway")`）；21 个设备的 `via_device_id` 全是 `None`，无悬空 via 引用。
- [ ] **U-03** 10 个复合开关设备各只有一个 identifier：`(DOMAIN, f"{entry.entry_id}::switch::{cid}")`（cid 为该 cid 原值）；不再有任何旧 per-aid light identifier（`(DOMAIN, f"{entry_id}_{aid}")`）的设备。
- [ ] **U-04** 7 个 KNX 设备（5 空调 + 地暖 + 新风）和 4 个 curtain 的 device.id / identifiers / name / area 不变（只有 `via_device_id` 被清空）；它们的 identifier 仍是 `device_identifier(entry_id, aid)`。
- [ ] **U-05** 10 个复合开关名 = 6×`四路复合开关 <cid>`、2×`三路复合开关 <cid>`、2×`二路复合开关 <cid>`（按通道数 4/3/2）；通道数不是 2/3/4 时用 `复合开关 <cid>`；model=`复合开关`、manufacturer=`智好生活`、sw_version=`1.0.0`、config_entry_id=entry。
- [ ] **U-06** 10 group device 的 light 实体分布 = 6 个 4 实体、2 个 3 实体、2 个 2 实体，共 **34**；34 个 light entity 的 `device_id` 全部落在这 10 个 group device（无遗漏）。
- [ ] **U-07** 没有任何 entity 的 `device_id` 仍指向旧 34 个 light devices 或 hub。
- [ ] **U-08** 全新安装（无旧 device registry 记录）直接得到 21 个设备（同 10 group 结构），**从不创建** hub 设备 / 不写 via_device。
- [ ] **U-09** entity 数量不变：45 = 6 climate + 1 fan + 34 light + 4 cover（不多不少）；无新增/删除实体。
- [ ] **U-10** 本 entry 的 device 集合 = expected（10 group + 7 KNX + 4 curtain；+无 cid light 若有）；没有不认识的 zsh_bridge 设备残留。
- [ ] **U-11** 连续两次 reload/setup 后，21 个 device 的 id 集合与 34 个 light 的 device_id 完全相同（无 churn）；没有 `device_registry` 新增/删除。
- [ ] **U-12** 新代码不再引用 `gateway_hub_identifier` 作为任何 DeviceInfo / 创建 hub；该 helper 只用于查找旧 hub 删除；`HUB_MODEL` 不再创建设备。
- [ ] **U-13** 21 个设备的 `config_entry_id == entry.entry_id`。
- [ ] **U-14** setup 不新增网络调用（不调 loadModules）：group 名由 `n_channels` 推（4/3/2）而非依赖网关；无新依赖。

### B. 实体身份 / 命名（U-15 … U-28）

- [ ] **U-15** 34 个 light 实体的 `unique_id` 迁移前后逐个相等：`f"{entry.entry_id}_{aid}"`（包括改过的 `..._sfdd_deng`）。
- [ ] **U-16** 34 个 light 的 `entity_id` 迁移前后逐个相等（包括用户改的拼音 slug，如 `light.si_lu_fu_he_kai_guan_..._dp24`）。
- [ ] **U-17** 45 个 entity registry entry 的 `(entity_id, unique_id)` 集合在迁移前后完全相同；没有 entity 被重建/新增/删除。
- [ ] **U-18** 用户改过名的实体（`entity_registry.name` 非空，如「次卧-射灯」「客厅-氛围灯」「书房-灯带」）迁移前后**完全不变**（name、name_by_user 不写不清）。
- [ ] **U-19** 没改过名的 light 实体默认 `_attr_name = f"dp{state_dp}"` → 显示 `<设备名> dp24`（例 `四路复合开关 a4c138af97774bfb dp24`）；同组 4 个默认名互不相同。
- [ ] **U-20** 不把旧 config 的 `dev.name`（`灯 cid · dp24` / `四路复合开关 cid · dp24` / `sfdd灯`）当作合并后的实体默认显示名；新默认名用 dp 后缀。
- [ ] **U-21** `has_entity_name` 仍为 True；未改名的实体在 entity registry 里 `name` 仍为 None（不把默认名写进 registry.name）；改名后仍可被用户再次改。
- [ ] **U-22** 不改 entity registry 的其它字段：`disabled_by` / `hidden_by` / `labels` / `aliases` / `area_id` 原样；`entity_registry.async_update_entity` 只传 `device_id`。
- [ ] **U-23** 被 disabled/hidden 的实体也一起迁移 device_id（`include_disabled_entities=True`）；disabled 集合不变。
- [ ] **U-24** 所有 34 个 light 的 `device_id` 都从旧 per-aid 设备改到 group device；没有任何 entity 还挂在旧 light 设备上。
- [ ] **U-25** 以 `entity_id` 为引用的仪表盘 / 自动化 / 场景 / 模板：迁移后 `hass.states.get(entity_id)` 仍可用（entity 存在、可用态正常）。
- [ ] **U-26** 全部 45 实体的 `friendly_name`：改名的 == 用户名；未改名的 light == `<复合开关名> dpNN`；其它平台与之前一致。
- [ ] **U-27** 7 KNX / 4 curtain 的实体名、设备名、unique_id、entity_id 都不变。
- [ ] **U-28** 「旧 light device_id 的设备级自动化 / device trigger」已列 §1.4 已知影响；entity 级引用不受影响（不搞自动改 device_id）。

### C. 迁移 / 清理 / 幂等（U-29 … U-46）

- [ ] **U-29** 以「46 状态」的 device registry 为起点（34 老 light device + hub + 4 curtain + 7 KNX，via 指向 hub）：setup 后恰 21 个设备；旧 34 个 light device id 与 hub id 全部消失。
- [ ] **U-30** 迁移顺序：只在 34 个 light entity 的 device_id 都改到 group 后，才删旧 light device；删前 `er.async_entries_for_device(old_id, include_disabled_entities=True)` 为空（防同级删实体）。
- [ ] **U-31** 先清 via_device_id，再删 hub；迁移完成后无设备引用已删除的 hub。
- [ ] **U-32** 幂等：从 21 状态再 reload / 再 setup 2 次 → 仍 21；device id 集合不变；不再打 migration INFO；无 error/warning。
- [ ] **U-33** 断点续跑：模拟「group 已建但 entity 未迁 / 旧 light 仍在」的中间态 → 下次 setup 补完后 → 21；entity 不丢。
- [ ] **U-34** 安全阀：若某 old light 设备还有 entity（模拟 update 失败）→ 该 old 不被 `async_remove_device`；无 entity 被 HA 连带删除；下次重试可完成。
- [ ] **U-35** **`sfdd_deng`**：不被当成孤儿；按 cid 归到 `二路复合开关 a4c1389f8a38d578` 的 group；`unique_id` = `{entry_id}_sfdd_deng` 与 entity_id 均原样；该 group 有 2 个 light 实体（另一个随 cid）。
- [ ] **U-36** 分组只看 `dev["cid"]`，不看 `aid` 前缀：aid 不是 `light_*` 的 light 也归组；`sfdd_deng` 就是例。
- [ ] **U-37** 无 cid 的 light → 不归并，保留 `device_identifier(entry_id, aid)` 的 standalone device，不删；仍 1 实体；不在 10 个 group 里；expected 集合含它。
- [ ] **U-38** 同 cid 只有 1 个 light → 仍建 1 个复合开关设备（通用名 `复合开关 <cid>`）、1 实体；不会被漏掉。
- [ ] **U-39** 历史遗留清理：只删「本 entry、仅 zsh_bridge identifier、无 entity、不在 expected」的旧设备；与其它整合共享 / 还有 entity 的设备不删不动；未知设备不误删。
- [ ] **U-40** `options.devices` deep-equal 迁移前后（aid/name/cid/dp/state_dp…）；`entry.data`、两个 poll interval 不变；不写任何 options。
- [ ] **U-41** 38 通道口径不变：`monitor.channels_from_devices(options.devices)` 仍 38 = 34 light + 4 curtain；scan / monitor 不因合并变更。
- [ ] **U-42** 区域迁移：旧 light 设备的非空 area 一致 → group 继承；不一致 → 取最多的（并列取 dp 最小）并 `WARNING`；group 已有 area 不覆盖；无 area → 不设。
- [ ] **U-43** labels：旧 light 设备 labels 的并集进 group；`name_by_user` 旧设备唯一非空 → 继承，多个不同 → 不猜 + WARNING；不覆盖已有值。
- [ ] **U-44** 迁移失败（人为抛异常）→ `_LOGGER.exception` 但 `async_setup_entry` 仍继续/加载成功；不删任何有 entity 的设备；下次 reload 重试可以成功。
- [ ] **U-45** 迁移只动 registry：不改 `hass.states` 状态值、不触发 coordinator 请求 / 不改 `_poll_index` / 不改 coordinator state；不重启动轮询。
- [ ] **U-46** 日志：迁移有变化时 INFO 一行（34→10、移除 hub、共 21）；冲突有 WARNING；迁移失败 exception；不含 host/凭据等秘密。

### D. 约束 / 回归（U-47 … U-50）

- [ ] **U-47** 无新依赖：`manifest.requirements` 仍 `["tinytuya==1.22.0"]`；无 bemfa/paho；无新增 HTTP endpoint / 新 Options。
- [ ] **U-48** 5 种设备类型（ac/thermostat/freshair/light/curtain）的语义/平台不变：6 climate + 1 fan + 34 light + 4 cover 与迁移前一致（实体可用）。
- [ ] **U-49** 旧 4 轮设计（design-discovery / design-scan2 / design-monitor-*）的验收不受破坏：扫描 / 监测 / 轮询 / 只读约束与 38 通道相关条目照旧。
- [ ] **U-50** 文档：`docs/design-device-grouping.md` 写清取舍；旧文档不改；实现后在验收/报告里注明「区域多值冲突取最多」「device_id 变更影响 device-level 自动化」。

### 合计

- **50 条**（U-01 … U-50）：A 14（U-01…U-14）· B 14（U-15…U-28）· C 18（U-29…U-46）· D 4（U-47…U-50）。
- 核对：`grep -c '^- \[ \] \*\*U-' docs/design-device-grouping.md` → `50`；U-01 起连续不重。
- 关键 10 条：**U-01、U-03、U-04、U-06、U-15、U-19、U-29、U-35、U-42、U-44**。

---

## 7. 验收标准（可直接照判）

1. **设备数**：`len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 21`。
2. **构成**：`Counter((d.model, ids))` → 5 空调 + 1 地暖 + 1 新风 + 10 复合开关 + 4 开合帘电机；无 hub（identifier 不含 `_gateway`）。
3. **分组**：10 个 group 的 `switch_identifier(entry_id,cid)` 集合恰等于 config 中 10 个 light cid 的集合；10 个 group 下 light 实体数分别 ∈ {4,3,2}，合计 34；每个 group 的实体 device_id 相同、其它 group 不相同。
4. **实体不变**：34 个 light 的 `unique_id`、`entity_id` 前后完全一致；45 个实体的集合不变；用户改名的 `entity_registry.name` 一条没变。
5. **默认名**：未改名的 light 显示 `<复合开关名> dpNN`（例 `四路复合开关 a4c138af97774bfb dp24`）；同组 4 个不重名。
6. **via/hub**：所有 21 device 的 `via_device_id is None`；旧 hub 设备不存在；没有任何设备引用已删 hub。
7. **旧设备**：旧 34 light device id + hub id 都不在 registry；无 entity 还挂旧设备。
8. **幂等**：第二次 reload 后仍 21、device id 不变、无新 warning。
9. **边界**：`sfdd_deng` 在 `a4c1389f8a38d578` group 内且 unique_id/entity_id 未改；无 cid light 未归并保留；有 entity 的旧设备不盲删。
10. **只读**：`options.devices`/`entry.data`/poll 参数 deep-equal 不变；38 通道（34 light + 4 curtain）与 monitor/scan 不受影响。

---

## 8. 未验证 / 待确认（诚实清单）

- 本设计基于当前代码（`entity.py`/`__init__.py`）与 Chief 从 HA device/entity registry 的实测数据（46 设备/34 light/10 cid 分布/`sfdd_deng`）；**新迁移代码还没实现，未在真机执行**。
- HA 2026.8.3 的 `entity_registry.async_update_entity(..., device_id=...)` / `device_registry.async_remove_device` / `async_update_device(via_device_id=None)` 具体签名，等桥栈按本机 API 核对；若接口不同，按「实体 → 新 device、清 via、删空旧 device」等价路径实现。
- 「`async_remove_device` 会不会连带删 device 的 entity」以实际 HA 行为为准——本设计已加**不可能删到还有 entity 的设备**的硬门（U-30/U-34）。
- 真实用户是否对 light device 设了多套不同 area / name_by_user：未查；冲突按多数/唯一继承 + warning（可能不是用户想要的单个值）。
- 设备级自动化（device trigger）用旧 light `device_id` 的迁移无法自动，影响用户多少未知；entity_id 级不受影响（§1.4）。
- 34 个 light 的 entity display 默认名从旧 `灯 cid · dp24` 变成 `<复合开关名> dp24` 的 UI 感受未真机看过（用户改过名的保持）。
- 本次没检查 `device_registry` 的 `labels` 真实字段名（HA 2026.8.3 应有）；如果实际无该字段，跳过 labels 并集即可，不影响 U 主项。
- 其它既有未验证项沿用 `docs/acceptance*.md`。

## 9. 待答问题（无阻塞）

已定取舍（Chief 可改）：

1. 新 group device identifier = `(DOMAIN, f"{entry_id}::switch::{cid}")`；7 KNX / 4 curtain 的 identifier 不动。
2. group device 名 = 按通道数推 `二/三/四路复合开关 <cid>`（不是 loadModules 名；setup 不加网络请求）；n 不在 2/3/4 → `复合开关 <cid>`。
3. 未改名的 light 默认实体名后缀用 `dpNN`（不是第 N 路）；改名过的实体一字不动；不把默认名写进 entity_registry.name。
4. area 冲突取多数（并列 dp 最小）+ WARNING；name_by_user 唯一才继承；labels 并集；group 已有 area 不覆盖。
5. 旧 hub 删除；`gateway_hub_identifier` 只留作 legacy lookup；不设 via_device。
6. 不做持久 migration flag（registry-derived 幂等）；迁移失败只 log、不 raise、下次 reload 重试。
7. 无 cid light 不归并（保留 per-aid 设备）；1 通道 cid 仍建 group。
8. 不自动迁移 device-level 自动化引用（已知影响）。

---

## 10. 参考 / 改动落点

- `custom_components/zsh_bridge/entity.py`：`DeviceInfo` 的 identifiers/name/model/via_device 改为按 device 类型：light(有 cid) → group identifier/name/model；其余 → 旧 `device_identifier(entry_id, aid)`；全部**删掉 `via_device`**。`ZshLightEntity` 设 `_attr_name=f"dp{state_dp}"`；其它平台不改。
- `custom_components/zsh_bridge/__init__.py`：去掉 hub 创建；在 `async_forward_entry_setups` 前调用幂等迁移（group get_or_create → move entity.device_id → clear via → remove old light/hub → legacy cleanup → area/name/labels）；保留 `_prune_stale_entities`。
- `custom_components/zsh_bridge/const.py`：`switch_identifier`、`switch_device_name` helper（或放新小模块）；`gateway_hub_identifier` 保留（legacy lookup）、`HUB_MODEL` 不再使用。
- 不改：`light.py` 的实体功能逻辑（只加 `_attr_name`）、`cover.py`/`climate.py`/`fan.py` 的设备信息语义；config_flow / discovery / monitor / validators 不改。
- 既有测试需要新增/改：`tests/test_setup_entities.py` 的「8 devices + 1 hub via_device」断言（现应 21 结构 / 无 hub），保持 34 个 light 的 unique_id/entity_id 不变断言，新增迁移/幂等边界用例。

- 数据来源：Chief 2026-12-27 从 HA device/entity registry 读出：46 设备（34 灯+5 空调+4 窗帘+1 地暖+1 新风+1 hub）；34 灯分属 10 cid；`sfdd_deng`（cid `a4c1389f8a38d578`）有 aid 改名；用户改过多个 light 实体名/entity_id。
