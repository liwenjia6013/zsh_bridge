# zsh_bridge HA 集成 · 窗帘「开合反向」per-device 选项 · 设计 v1

> 阶段 1 设计交付 · 2026-12-27 · 桥设（UI 设计）
> 基线：`custom_components/zsh_bridge` @ `f50dffb`（`cover.py` / `validators.py` / `config_flow.py` 的 `_device_schema`）
> 本轮只新增本文档：不改代码 / config / secrets，不 commit / push。阶段 2 由桥栈按本文实现。

---

## 0. 一句话方案

给 zsh_bridge 的**窗帘（`type=curtain`）** 加一个 per-device 布尔选项 **`invert`**（直译「开合反向」）：

- Options → **设备表** → 选窗帘 → 设备编辑表单 → 勾选 **「开合反向」**（默认不勾）。
- 勾上后：`cover.open_cover` 发的 dp1 值是 **`close`**、`close_cover` 发 **`open`**；`is_closed` 的开/关判断也**反过来**；`stop` 不变。
- 不勾 / 没有这个字段 = 现有行为完全不变；老配置不迁移、不重写。
- `entity_id` / `unique_id` / 设备归属 / 38 通道口径不变；无新依赖。

---

## 1. 背景与范围

### 1.1 为什么（用户拍板 B）

- 4 个开合帘电机（cid `a4c1384d4d57ab50` / `a4c1386f215c0045` / `a4c13891a994f5ee` / `a4c138d0deaec125`）的 `open` / `close` 方向与真实动作相反。
- 现有 `cover.py`：`async_open_cover` 发 `dp1="open"`、`async_close_cover` 发 `dp1="close"`、`async_stop_cover` 发 `dp1="stop"`；`is_closed` 按 `state_dp`（dp1）的 `open`/`close`/`stop` 直判；**没有反向选项**。
- 方案 A（App 里找「电机反向」）用户不要；用户选 **B：集成里加 per-device「开合反向」**。

### 1.2 本轮做

- `options.devices[]` 里只对 curtain 生效的布尔字段 `invert`（省略 = 假）。
- 设备编辑表单里在 type=curtain 时显示复选框；三份翻译同步；非 curtain 不显示。
- `cover.py` 命令/状态反向；`stop`/无 position/entity identity 不变。
- `validators.normalize_device` 保留/清理；YAML 导入导出/`validate_devices` roundtrip 保留。
- U 验收 + 测试点 + 文档更新清单。

### 1.3 不做

- 不改 `entity_id` / `unique_id` / 设备归属（device identifier 仍是 `device_identifier(entry_id, aid)` / 复合开关分组逻辑）。
- 不改其它设备类型（ac / thermostat / freshair / light）的行为；它们的数据 dict 不加 `invert`。
- 不增加 position / tilt 支持；不改 cover 的 features（仍是 OPEN | CLOSE | STOP，`CoverDeviceClass.CURTAIN`）。
- 不新增依赖、不新增 Options step / 菜单 / endpoint；不迁 old config，不做全局（entry 级）反向。
- 不改 38 通道（34 light dp24–27 + 4 curtain dp1）、扫描 / 实时监测 / 设备合并 / 轮询。
- 不改 `coordinator.normalize_tuya_value` / `TuyaCoordinator.async_execute` 的映射（它们只处理 dp1 原始值）。

---

## 2. 数据字段

### 2.1 字段位置 / 形态

- **位置**：`entry.options["devices"][i]`（和 `aid` / `name` / `type` / `cid` / `dp` / `state_dp` 同级）加一个布尔字段 `invert`。
- **仅 `type == "curtain"` 生效**；别的 type 绝不带这个字段。
- **缺省 = 关**：`bool(dev.get("invert"))`；没有这个 key 就是现有行为。
- **canonical 存储**：`invert: true` 时保存 `"invert": True`；填 `False` / 没有 → 归一化后**不写这个 key**（不是 `"invert": False`）。
  - 目的：**老配置一字不改**；已有 curtain dict 与旧 options 完全保持原样，不用迁移/写回。
  - 读时永远 `bool(dev.get("invert", False))`，所以「true / 省略」二态就足够。
- **不新增顶层 options key**、不改 `entry.data`；只在被编辑的那条 device dict 上多一个 `invert`。

### 2.2 `validators.normalize_device`（必须）

在当前两个分支（KNX 分支 / Zigbee 分支）的 obj 构造末尾加同一段（**type 仍从 `typ` 取**）：

```
if typ == "curtain" and raw.get("invert") is True:
    obj["invert"] = True
# 其余（typ != curtain / invert 缺省 / False / 其它值）都不写 key
```

- **只认真正的布尔 True**：YAML 的 `invert: true` 经 `yaml.safe_load` 就是 `bool True`；字符串 `"true"`、数字 1 等其它值一律当 **关**（不报错）。
- **保留**：curtain + `invert: true` → normalized 里有 `"invert": True`。
- **非 curtain 不得带**：ac / thermostat / freshair / light 的 normalized obj **永远不会**有 `invert` key（即便 raw 里带了）。
- **type 从 curtain 改成别的**：normalize 以新的 `typ` 为唯一依据重新组 obj → 新 type 非 curtain 时自动没有 `invert`（顺带清掉）。
- **type 从别的改为 curtain**：只有 raw 明确 `invert is True` 才写入；正常编辑走 UI 时这次提交还没这个字段 → 缺省关（见 §3.3）。
- KNX 的 `type=curtain`（config 里理论可配）同样按此规则；`invert` 与 transport 无关，只看 `type`。
- `validate_devices()`（import 路径）本来就逐个调用 `normalize_device` → 自然保留；**不要**另写第二个判断。
- `normalize_device` 的其它字段（aid/name/type/cid/dp/state_dp/temp_*）**不变**；不新增错误 key（`invert` 不合法时静默视为关）。
- **不做 migration**：加载 options 时不对老 devices 做 normalize/回写；旧 dict 原样。

### 2.3 导入 / 导出

- `export_options_yaml` 直接把 `options["devices"]` 原样 dump → curtain 的 `invert: true` 自然出现；没开的不出现。
- `parse_import_yaml` → `validate_devices` → `normalize_device` → 保留 true、丢非 curtain 的；`options_from_import` 原样带 devices。
- roundtrip：`export → parse_import_yaml → options_from_import` 后，curtain 的 `invert` 值与原始一致；老 YAML（无 invert）导入后也没有新增 key。
- `compare_summary`（options 整体导入的差异摘要）里 invert 改变算一条 `modified`（dict !=）；不需要单独文案。
- `build_import_summary` 的计数按 type 不区分 invert；不必改。

---

## 3. UI / 文案

### 3.1 入口（复用现有表单，不加新 step）

**设置 → 设备与服务 → zsh_bridge → 配置（Options）→ 设备表 → 选窗帘（`{name}（{aid}）`）→ 设备编辑（`device_edit`）**。

- 在 `ZshBridgeOptionsFlow._device_schema(dev, transport)` 里，**当被编辑设备的 type 是 curtain** 时，在 `delete_device` 之前加一个 BooleanSelector 字段：

```
fields[vol.Optional("invert", default=bool((dev or {}).get("invert")))] = BooleanSelector()
```

- 表单其它字段沿用：name / type / transport / cid / dp / state_dp / temp_dp / temp_min / temp_max / delete_device 等。
- **非 curtain 设备（ac / thermostat / freshair / light）的表单里不出现这个字段（不是 disabled，是完全没有）。**
- `data` label（中文）：**`开合反向（窗帘）`**；英文：**`Reverse open/close (curtain)`**。
- `data_description`：
  - zh-Hans：**`勾选后：「打开」发 close、「关闭」发 open，开/关状态也反过来；「停止」不变。仅窗帘有效。`**
  - en：**`When on: Open sends close and Close sends open, and the open/closed state is inverted too. Stop is unchanged. Curtain only.`**
- 三个文件同一组 key：`options.step.device_edit.data.invert` 与 `options.step.device_edit.data_description.invert`，`strings.json` / `translations/zh-Hans.json` / `translations/en.json` 都加（values 不需要 placeholder）。不改其它 key。
- 不做单独的「反向」入口/菜单；不用全局 `entry.options` 开关。

### 3.2 表单显示的判定

- 编辑已有设备：`dev is not None` → 用 `dev.get("type") == "curtain"` 决定是否显示 `invert` 字段。
- 新建（`dev is None`）：用当前 draft type（`self._draft_type`，没有则默认 light）判断；通常新建设备 type 默认 light → **不显示**。只有已是 curtain draft 才显示。
- 不根据 `transport` 判断（只看类型）——即便一个 `type=curtain` 的 KNX 设备也显示。
- 打开编辑时默认值 = `bool(dev.get("invert"))`（已勾的保持勾）。

### 3.3 「改 type 同一次提交」的行为（必须说清）

HA 表单是一次提交的静态 schema：type 的 select 变了，同一次渲染里不会重新长出新字段。按现有 `_process_device_submit` 的方式：

| 原设备 → 新 type（同次提交） | `invert` 字段当时是否显示 | 保存结果 |
|---|---|---|
| curtain → curtain | 显示（原类型是 curtain） | 按本次勾选 → true / 省略 false |
| curtain → ac/thermostat/freshair/light | 显示（原类型是 curtain） | **丢弃** `invert`（新 type 非 curtain，normalize 自动清）；保存后该设备无 invert |
| light 等非 curtain → curtain | **不显示**（原类型不是 curtain，本次表单里没有该字段） | 新 curtain `invert` 缺省 false；**保存后再进编辑就会出现复选框**（可勾） |
| 非 curtain → 非 curtain | 不显示 | 不变（normalize 永不保留 invert） |

- 实现上：`_process_device_submit` 里**只在最终 new type == "curtain" 时**才 `raw["invert"] = bool(user_input.get("invert"))`；非 curtain 不放进 raw（normalize 也会再挡一道）。
- 改 type 提交后不另加确认页 / 不弹窗；表单的错误重显时（`_show_device_form(... suggested=user_input)`）保留输入里的勾选状态（curtain 才有 invert 字段，`add_suggested_values_to_schema` 会回填）。
- 如果用户急着在「light→curtain」同一次里想设反向：说明文字提示「保存后重新打开该设备再勾『开合反向』」——不为此新增一步。

---

## 4. 行为（`cover.py`）

`invert = bool(self._device.get("invert"))`（实体构造时从 device dict 读；Options 保存后 reload 会重新构造实体）。

### 4.1 命令映射

| HA 服务 | invert 关（false/缺省） | invert 开（true） |
|---|---|---|
| `cover.open_cover` (`async_open_cover`) | 发 `dp1 = "open"` | 发 **`dp1 = "close"`** |
| `cover.close_cover` (`async_close_cover`) | 发 `dp1 = "close"` | 发 **`dp1 = "open"`** |
| `cover.stop_cover` (`async_stop_cover`) | 发 `dp1 = "stop"` | 发 **`dp1 = "stop"`**（不变） |

- 仍走 `self.async_execute(self._state_dp, <value>)`（`state_dp` 默认 1）；不改 coordinator 的 `dp` 映射 / `normalize_tuya_value`。
- `async_execute` 失败照旧抛 `HomeAssistantError`（文案同旧）。

### 4.2 `is_closed` 状态映射（反向）

当前逻辑是：raw `True`/`"open"`/`"1"` → 开（`is_closed False`）；`False`/`"close"`/`"0"` → 关（`is_closed True`）；`"stop"` → 返回 `_last_is_closed`；`None` → None。

加 invert 后：

| 原始 dp1（state_dp） | invert 关 | invert 开 |
|---|---|---|
| `True` / `"open"` / `"true"` / `"1"` | `is_closed = False`（开） | **`is_closed = True`（关）** |
| `False` / `"close"` / `"closed"` / `"false"` / `"0"` | `is_closed = True`（关） | **`is_closed = False`（开）** |
| `"stop"` | 返回 _last_is_closed（上次判定） | **同样返回 _last_is_closed（已按 invert 计算过的上次判定）** |
| `None` / 其它未知值 | `None` | `None` |

实现建议（先算 `closed`，再按 invert 翻转，翻转后才写 `_last_is_closed`）：

```
closed = <现有逻辑算出的 bool>          # open→False; close→True
if self._invert:
    closed = not closed
self._last_is_closed = closed
return closed
# raw == "stop": 直接 return self._last_is_closed（不翻转第二次）
```

- **stop 的语义**：只沿用「上次解释后的 `_last_is_closed`」；不要对 stop 再翻一次。从没见过 open/close 就 `None`（unknown），同旧。
- **命令后的显示要和操作一致**（重要）：
  - 例：invert 开，`cover.open_cover` → 发 `close` → coordinator 成功后 `_set_state(aid, state_dp, False)`（原 raw 是 close）→ `is_closed` 以 invert 翻 `False` → `False`（显示开 = 用户点了打开）。✅
  - 例：invert 开，`cover.close_cover` → 发 `open` → 状态 `True` → 翻转后 `True`（显示关）。✅
  - `stop` → `"stop"` → 返回上次判定（不改变开/关）。
  - 这依赖**现成**的 coordinator 写回（`TuyaCoordinator.async_execute`：`"open"`→`True`、`"close"`→`False`、`"stop"`→`"stop"`），不改它。
- **无 position**：`current_cover_position` / tilt 仍不提供（None）；`_attr_supported_features`（OPEN | CLOSE | STOP）、`device_class = CURTAIN` 不变。
- **不变**：`unique_id`（`entry_id_aid`）、`entity_id`、device identifier（复合开关 / curtain 归属）、`state_dp` 取法。改 invert 只改这次 reload 后的实体行为，不换实体。
- 其它 3 个 curtain（没勾）完全不受影响；非 curtain 实体的 `is_closed` 不经过这段逻辑。

---

## 5. 兼容 / 边界

- **老配置 / 缺省**：`invert` 不存在 → `bool(dev.get("invert"))` = False → 命令/状态与现在完全一致。**不迁移、不写回**；加载不 normalize。
- **非 curtain**：表单不显示；normalize 不带；`cover.py` 只会在 `type==curtain` 时实例化；light/climate/fan 等状态不受影响。
- **变 type**：见 §3.3（curtain→别的：invert 丢弃；别的→curtain：这次默认关，下次编辑可勾）。
- **YAML 导入**：`invert: true` 保留；非 curtain 的 `invert: true` 被静默丢弃；旧 YAML（无）导入仍没有 key、不会因为对比而多出 modified。
- **38 通道 / 扫描 / 设备合并**：`options.devices` 的 cid/dp/state_dp 没变 → 34 light + 4 curtain 通道、`channels_from_devices` 仍 38；`aid`/entity unique_id 没变 → 设备合并逻辑不受影响。
- **实时监测**：只看 dps 值、不看 invert 方向；invert 只影响 cover 的 commands/is_closed 解释，不改 dp1 原始值比较。
- **roundtrip**：`export_options_yaml` 原样 dump，`parse_import_yaml`+`normalize_device` 保留 `invert: true`。
- **实体更换 invert**：走现有 Options 保存 → `OptionsFlowWithReload` 自动 reload → 新实体实例读新 device dict；entity_id/unique_id 不变。

---

## 6. 测试点建议（给桥测 / 桥栈）

1. **normalize / validate**
   - `normalize_device({"type":"curtain",...,"invert":True})` → `dev["invert"] is True`。
   - 无 invert / invert False → normalized 没有 `invert` key（canonical）。
   - `type` = ac / thermostat / freshair / light（含 KNX 分支）raw 带 invert True → normalized 无 invert。
   - type 从 curtain 改 light（走 options submit 或 normalize）→ 结果无 invert。
   - `validate_devices([curtain invert true, light invert true])` → 前者有 invert，后者无；无 problem。
2. **YAML roundtrip / import**
   - export 的文本里带 `invert: true` → `parse_import_yaml` → `options_from_import` → 该 curtain `invert is True`；没有 invert 的老文本 roundtrip 不变。
   - 带 `invert: true` 的非 curtain YAML 导入 → 丢弃，无 error。
3. **cover commands**
   - fake coordinator/cid：invert true → `async_open_cover` 收到 `(aid, state_dp, "close")`；`close_cover` → "open"；`stop_cover` → "stop"。
   - invert false/缺省 → 三个命令和旧测试一致。
4. **is_closed**
   - invert true：raw `True`/`"open"` → `is_closed True`；raw `False`/`"close"` → `False`；
   - invert true：先 raw "open" → is_closed True → raw "stop" → 仍 True；is_closed 调用顺序/被缓存一致。
   - invert false：全同旧。
   - None/未知 → None。
5. **命令后状态**
   - invert true + async_open_cover 成功后 coordinator state 变 `False` → `is_closed` 为 False（开）——命令与显示一致。
6. **Options Flow**
   - 选 curtain → 编辑表单有 `invert` 字段（默认按 dev）；
   - 选 light → 表单 data_schema 无 `invert`；
   - 勾选保存 → options.devices 该条多 `invert: True`；
   - 取消勾选保存 → key 消失；
   - curtain→light 同次提交 → invert 被丢；light→curtain 同次提交 → 保存后默认关，再编辑才出现 checkbox；
   - 翻译三份 key 一致。
7. **regression**
   - 全量 pytest 旧用例不破；旧 237 计数更新为新数；`entity_id`/`unique_id` 不变；38 通道/监测/device grouping 全过。

---

## 7. 可判定验收清单（U-01 … U-48）

> 本文 U 编号从 U-01 起（文档内独立；`docs/design-monitor*.md` / `docs/design-device-grouping.md` 的 U 是各自文档编号）。每条可测（自动 / 静态 / 手工）。

### A. 数据字段 / 校验 / 往返（U-01 … U-12）

- [ ] **U-01** `invert` 是 `options["devices"][i]` 里与 `aid`/`name`/`type`/`cid`/`dp`/`state_dp` 同级的布尔字段；只对 `type=="curtain"` 有意义；缺省（key 不存在）= 关；没有新的顶层 option key。
- [ ] **U-02** canonical 存储：curtain + `invert: True` 保存 `"invert": True`；`False`/缺省 → **不写** `invert` key（不是 `invert: False`）；读一律 `bool(dev.get("invert"))`。
- [ ] **U-03** `normalize_device` 对 curtain + `invert: True` 的两种传输（Zigbee / KNX）都保留 `"invert": True`；其它字段不变。
- [ ] **U-04** 非 curtain（ac / thermostat / freshair / light，含 KNX）即使 raw 带 `invert: True`，normalized 结果**没有** `invert` key（静默丢弃，不报错）。
- [ ] **U-05** 原 curtain 改 type 为非 curtain（同一次 options 提交）→ 保存结果没有 `invert`（自动清掉，即使表单里勾着）。
- [ ] **U-06** 原非 curtain 改 type 为 curtain（同一次提交）→ 保存为默认（无 `invert` key / false），**不会**自动 true。
- [ ] **U-07** `validate_devices`（import 路径）保留 curtain 的 `invert: True`；非 curtain 的丢弃；不新增 problem 类型。
- [ ] **U-08** `export_options_yaml` 对开了反向的 curtain 输出 `invert: true`（原样 dump）；`parse_import_yaml` → `options_from_import` roundtrip 后 `invert is True`。
- [ ] **U-09** 旧 YAML（没有 invert）roundtrip 前后 `devices` 完全一致（不多出 `invert: false` key，不变成 modified）。
- [ ] **U-10** 老 `entry.options.devices` 中无 invert 的 curtain 加载后**原样**（不迁移 / 不 normalize / 不写回 options）；行为=关（同现在）。
- [ ] **U-11** 只认布尔 `True`（`raw.get("invert") is True`）；字符串 `"true"`、数字等其它值 → 当关、不报错、不写 key。
- [ ] **U-12** 其它 device 字段（aid / name / type / cid / dp / state_dp / temp_*）与现有 `normalize_device` 结果逐字一致（加 invert 前后没有回归）。

### B. UI / 文案（U-13 … U-26）

- [ ] **U-13** 在 Options → 设备表 → 选窗帘 → `device_edit` 表单里**出现** `invert` 字段：`vol.Optional("invert", default=bool(dev.get("invert")))` + `BooleanSelector()`；已勾的打开时默认 True。
- [ ] **U-14** 非 curtain 设备的 `device_edit` 表单 data_schema 里**完全没有** `invert` 字段（不是 disabled）；ac / thermostat / freshair / light 都验。
- [ ] **U-15** 中英文文案：`data.invert` = `开合反向（窗帘）` / `Reverse open/close (curtain)`；`data_description.invert` 写明「打开→close、关闭→open、开/关状态反过来、stop 不变、仅窗帘」/ 英文同义。
- [ ] **U-16** 三份翻译 `strings.json` + `translations/zh-Hans.json` + `translations/en.json` 的 `options.step.device_edit.data.invert` 与 `data_description.invert` 同 key 同值（无 placeholder）；旧 key 未坏。
- [ ] **U-17** 表单里 `invert` 显示判定只看 type（`dev.get("type")=="curtain"` 或新建设备的 draft type 为 curtain），不看 transport；不改其它字段顺序（放在 `delete_device` 前）。
- [ ] **U-18** 勾选 `invert` 提交（curtain 保持 curtain）→ 保存成功 options 该条 `invert: True`；取消勾选再保存 → 该 key 被去掉（normalize canonical）。
- [ ] **U-19** 同次提交 type 从 curtain 改 light → `invert` 字段在这次表单中仍出现，但保存结果里被丢弃（U-05）；保存后重进编辑无 checkbox。
- [ ] **U-20** 同次提交 type 从 light 改为 curtain → 该次表单不出现 invert（原 type 非 curtain），保存后是默认关；保存后重新进入编辑才出现 checkbox。
- [ ] **U-21** 表单校验出错重显（`suggested=user_input`）时，curtain 的 `invert` 勾选状态保留（`add_suggested_values_to_schema`）。
- [ ] **U-22** `_process_device_submit` 只在最终 type==curtain 才把 `invert` 放进 raw（非 curtain 不放）；其余 device 字段/校验/`duplicate_aid`/warning 行为不变。
- [ ] **U-23** Options 设备表既有行为不变：仍能选设备/新增/编辑/删除/改传输；没多新菜单、没多 step（`device_edit` 仍同一 step）。
- [ ] **U-24** 扫描新加的 curtain（`_build_scan_devices`）不会带 `invert`（缺省=关）；不会因为 UI 字段影响扫描/添加流程。
- [ ] **U-25** `invert` 不写进 `entry.data` / 顶层 options / 任何新的全局开关；只在对应 device dict。
- [ ] **U-26** 现有 device_edit 的 description/其它 data label 未改；只新增 invert 的 label/description（+必要代码说明）。

### C. 行为（U-27 … U-40）

- [ ] **U-27** `invert` 缺省/false：`async_open_cover` 发 `"open"`、`async_close_cover` 发 `"close"`、`async_stop_cover` 发 `"stop"`（与旧实现逐字一致）；`is_closed` 映射与旧一致。
- [ ] **U-28** `invert=true`：`async_open_cover` 发 **`"close"`**；`async_close_cover` 发 **`"open"`**（通过 `state_dp` 同一个 dp 值，不是改 dp）。
- [ ] **U-29** `invert=true`：`async_stop_cover` 仍发 `"stop"`（不变）。
- [ ] **U-30** `invert=true`：raw `True`/`"open"`/`"1"` → `is_closed True`；raw `False`/`"close"`/`"0"` → `is_closed False`（正好与旧相反）。
- [ ] **U-31** `invert=true`：`"stop"` 返回按 invert 计算后的 `_last_is_closed`（不是再翻一次）；从未见过 open/close → `None`（unknown），同旧。
- [ ] **U-32** 命令后显示一致：invert=true + `open_cover` 成功（coordinator state 变 False）→ `is_closed False`（开）；`close_cover` 成功 → `is_closed True`（关）。
- [ ] **U-33** invert 从 true 改回 false（保存 reload）→ 行为/状态映射完全回到旧语义（命令与 is_closed 都回原）。
- [ ] **U-34** 无 position：`current_cover_position` / tilt 仍无（None）；`supported_features` 仍 OPEN|CLOSE|STOP；`device_class` = CURTAIN；`current_cover_position` 不能凭空出现。
- [ ] **U-35** 切 invert 前后 `unique_id`（`entry_id_aid`）/ `entity_id` / entity 的 device_id（复合开关/curtain 设备归属）都不变；不重建实体。
- [ ] **U-36** 只影响被勾的那台 curtain；其它 3 个 curtain 的命令/状态不变；非 curtain 实体完全不受影响。
- [ ] **U-37** 未知 raw（非 open/close/stop 的怪值）/None → `is_closed None`（同旧）；`invert` 不改变此行为。
- [ ] **U-38** invert 的 `bool(raw=True)` 分支翻转正确：bool True 在 invert 下 → is_closed True；bool False → False（不要只在字符串分支翻转）。
- [ ] **U-39** `coordinator.normalize_tuya_value` / `TuyaCoordinator.async_execute` 的 dp1 原值映射**未改**；invert 只在 cover 实体层处理，dp/轮询数据不变。
- [ ] **U-40** 命令的 `state_dp` 仍取 `state_dp or dp`（curtain=1）；`invert` 不改变 dp；`stop` 后 `_last_is_closed` 状态、reload 后从 None 重新开始（同旧）。

### D. 文档 / 测试 / 约束（U-41 … U-48）

- [ ] **U-41** `README.md` 更新：Options 设备表段说明窗帘的「开合反向」勾选；树/示例中的测试计数 `237` → 实际新总数（`237 项` / `237 passed` 两处）。
- [ ] **U-42** `tests/README.md` 更新：新增测试的计数/文件说明（顶层 `# 237 passed` 及结果段落；历史数字保留）。
- [ ] **U-43** `docs/design.md` 更新 §6.3 curtain 语义 / §7.3 设备字段：加 `invert`（默认关、勾选后的映射）；不重排 118 条验收。
- [ ] **U-44** 新增测试（如 `tests/test_curtain_invert.py`，或并入现有 cover/options 测试）：覆盖 §6 的 normalize/roundtrip/commands/is_closed/options-flow 五组；全量 pytest 通过且计数与 README 一致。
- [ ] **U-45** 新验收/测试报告按仓库惯例新增（如 `docs/acceptance-curtain-invert.md`），不改旧 `docs/acceptance*.md` 的结论；旧 design 文档不动（除 U-43 的必要回填）。
- [ ] **U-46** 无新依赖：`manifest.requirements` 仍 `["tinytuya==1.22.0"]`；无新 HTTP endpoint / 新 Options step / 新翻译以外的 UI。
- [ ] **U-47** 不改 38 通道 / 34 light + 4 curtain / 实时监测 / 设备合并 / 轮询；旧 118 + 59 + 54 + 64 + 56 + 50 条验收语义不受破坏。
- [ ] **U-48** 文档里的「237」计数全部核实同步（README/tests README 的实际新数），`git grep` 不再留下过期测试数；未验证项（真机反向动作）如实写。

### 合计

- **48 条**（U-01 … U-48）：A 12（U-01…U-12）· B 14（U-13…U-26）· C 14（U-27…U-40）· D 8（U-41…U-48）。
- 核对：`grep -c '^- \[ \] \*\*U-' docs/design-curtain-invert.md` → `48`；U-01 起连续不重。
- 关键 10 条：**U-01、U-02、U-04、U-05、U-15、U-18、U-28、U-30、U-32、U-41**。

---

## 8. 文档更新清单（实现后）

| 文件 | 改什么 |
|---|---|
| `README.md` | Options 设备表：加「窗帘 → 编辑 → 开合反向（仅 curtain）」。更新测试计数 237 → 新数（`# 237 passed` 与树里的 `237 项`） |
| `tests/README.md` | 新增测试文件/项数、新总计（保留历史行 237），测试说明加 invert |
| `docs/design.md` | §6.3 curtain（`open_cover`/`close_cover` 映射加 invert 分支、is_closed 反转、stop/无 position 不变）；§7.3 设备表可编辑字段加 `invert`；118 条不重排（可在 note 提） |
| `docs/design-curtain-invert.md`（本文） | 设计基线；不改 |
| `docs/acceptance-curtain-invert.md`（新增，验收方写） | 按 U-01…U-48 逐条验收（或并入 acceptance 的追加段） |
| `docs/test-report-curtain-invert.md`（新增，测试方写） | 测试计数/结果/新用例清单 |
| `docs/config.example.yaml` | 可选：若无 curtain 示例，可不改；要加示例则 `type: curtain` 行加注释 `# invert: true` 示例 |
| `docs/design-device-grouping.md` | 不改（分组/实体身份未变） |
| `docs/design-monitor*.md` / `docs/design-discovery.md` / `docs/design-scan2.md` | 不改（38 通道/监测未变） |
| `docs/test-report.md` | 可在顶部追加一行本轮测试摘要（计数同 README），不改旧结论 |

- `237` 出现在 `README.md:127`（树 `237 项`）、`README.md:138`（`# 237 passed`）、`tests/README.md:11`（顶部历史段）等；实现/测试完后 `grep -rn 237 README.md tests/README.md` 逐处确认，历史数字可保留但「当前」要改对。**不要**只改一处。

---

## 9. 未验证 / 待确认（诚实清单）

- 设计来自 `cover.py` 现有实现与用户「窗帘开合反了」的实测/实验；**「invert」实现和真机验证还没做**。
- `cover.open_cover` 成功后 coordinator 写回 raw state 的现有路径（`TuyaCoordinator.async_execute` 的 `norm`）是按代码推的；真机上 dp1 返回值/状态刷新时机需实测（U-32）。
- 4 个窗帘电机把 dp1 语义当 `open/close/stop` 是既有设计与实验结论；某些电机 DP 位置反馈（dp2/dp3）不可靠（Chief 已见），本设计不依赖 position。
- `validators.normalize_device` 只认 bool True 的策略：YAML `invert: true` 是 bool（PyYAML）。若用户手写字符串 `"true"` 会被当关——设计如此，U-11。
- `type` 同次改动的表单两难（HA 表单静态 schema）按 §3.3 处理；真实 UI 上是否让人困惑（需保存再编辑才能勾）未真机看。
- area/设备合并/监视的旧验收不受影响（未另测）；本轮只设计文档。
- 文档计数：实现后实际 pytest 总数未定（当前 237）；README/tests README 以实际跑出的数字为准。

## 10. 待答问题（无阻塞）

已定取舍（Chief 可改）：

1. 字段名就用 **`invert`**（boolean，仅 curtain）；缺省省略 key，`invert: True` 才写。
2. 不迁移老 config（`invert` 缺省=false）；加载时不 normalize / 不写回 options。
3. UI 用现有 `device_edit` 里的 BooleanSelector 复选框，不新开 step / 菜单；非 curtain 不显示；改 type 的同次行为按 §3.3（特别 `light→curtain` 要保存后再编辑）。
4. `stop` 不变；`is_closed` 用「先算 closed 再 invert，再写 `_last_is_closed`」；无 position。
5. 只认 bool True（字符串 "true" 视关，不报错）。
6. 非 curtain 的 invert 静默丢弃（不是 validation error）。
7. 不改 coordinator 的 dp 映射 / 不改 38 通道；`invert` 只在 cover 实体层生效。

---

## 11. 参考 / 改动落点

- `custom_components/zsh_bridge/validators.py`：`normalize_device`（两分支 obj 构造处）加 `invert: True`（仅 curtain）；其它不动。
- `custom_components/zsh_bridge/config_flow.py`：`_device_schema`（type==curtain 时加 BooleanSelector 字段 / default）；`_process_device_submit`（最终 type==curtain 才把 user_input 的 invert 放进 raw）；`_show_device_form` 的 suggested 已可回填。其它步骤不动。
- `custom_components/zsh_bridge/cover.py`：`__init__` 读 `self._invert = bool(device.get("invert"))`；`async_open_cover`/`async_close_cover` 按 invert 交换；`is_closed` 翻转（stop 返回上次，不二次翻）；`stop` 不变。
- `strings.json` / `translations/zh-Hans.json` / `translations/en.json`：`options.step.device_edit.data.invert` + `data_description.invert` 各一条。
- 不改：`coordinator.py` 的 `normalize_tuya_value` / `async_execute`、`light.py` / `climate.py` / `fan.py`、`discovery.py` / `monitor.py` / `entity.py`（设备归属）。
- 参考：`docs/design.md` §6.3、§7.3；`cover.py` 现有 `is_closed` 及 `_last_is_closed` 语义；`config_flow.py` 的 `_device_schema` / `_process_device_submit`；`validators.py` 的 `normalize_device` / `validate_devices` / `export_options_yaml` / `parse_import_yaml`。
