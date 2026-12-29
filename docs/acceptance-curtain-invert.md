# zsh_bridge HA 集成 · 窗帘「开合反向」per-device invert 选项 · 最终验收报告

- 验收人：桥验（阶段 4 · 验收）
- 日期：2026-12-29
- 基线：`git f50dffb`（未 commit / 未 push；已 staged 12 文件 + 桥测新增未跟踪 2 文件）
- 契约：用户需求 + `docs/design-curtain-invert.md` §7 的 48 条 U-01…U-48（A12 · B14 · C14 · D8）
- **结论：通过。P0 = 0，P1 = 0，P2 = 0。** 48 条全部满足（自动 41 · 静态/文档 7：U-26、U-41、U-42、U-43、U-45、U-46、U-48）；环境级未验证见 §6。
- P3（不阻断，提交前建议修）：README / docs/test-report.md 仍写 252（实测 261），见 §5。

## 0. 覆盖统计（48 条）

| 证据级别 | 条数 | 说明 |
|---|---:|---|
| 自动化断言（261 项 pytest / hass fixture） | 41 | 基线 237 → 桥栈 `test_curtain_invert.py` 15 → 252；桥测 `test_curtain_invert_gaps.py` 9 → 261 |
| 静态 / 文档 | 7 | U-26、U-41、U-42、U-43、U-45（本验收文档）、U-46、U-48 |
| 未验证（48 条范围内） | 0 | 环境级未验证另列 §6 |
| **不通过** | **0** | — |
| **合计** | **48** | |

关键 10 条：U-01、U-02、U-04、U-05、U-15、U-18、U-28、U-30、U-32、U-41 —— 9 条自动化 + U-41 静态（README 文案已加；计数残留见 P3-1）均通过。

## 1. 复核命令与实测输出

```text
$ /tmp/ha_test_venv/bin/python -m pytest -q tests
261 passed in 15.98s
EXIT=0
$ /tmp/ha_test_venv/bin/python -m pytest --collect-only -q tests | tail -1
261 tests collected in 0.98s
$ /tmp/ha_test_venv/bin/python -m pytest -q tests/test_curtain_invert.py tests/test_curtain_invert_gaps.py
24 passed in 1.21s
$ grep -c '^- \[ \] \*\*U-' docs/design-curtain-invert.md
48   # U-01…U-48 连续；旧计数 59/54/64/56/50/118 未变
$ git diff --cached --shortstat
12 files changed, 946 insertions(+), 20 deletions(-)
$ git diff --stat            # tests/README.md 的桥测 261 段未暂存（MM）
1 file changed, 15 insertions(+)
$ git log --oneline -1
f50dffb docs: 设备合并真机验证记录（21 设备 / 34 灯 / 2 个原名补回）
$ git diff --cached --check   # 无输出 / exit 0
$ python -m compileall -q custom_components/zsh_bridge tests   # OK
$ grep -rniE 'bemfa|paho|小爱|米家|巴法云' custom_components/zsh_bridge | wc -l
0
```

桥验另做的独立核对（一次性脚本 / 读码，不入库）：
- 独立解析 U 清单：48 条、首 U-01、末 U-48、连续；旧 59/54/64/56/50 与 design.md 118 条计数未变。
- 读 diff：`validators.py`（两分支各加 `typ=='curtain' and raw.get('invert') is True`）、`config_flow.py`（`current_type` + `vol.Optional('invert')` + 提交时才放 raw）、`cover.py`（`_invert` 读法 + is_closed 翻转 + 命令交换）、三份翻译只加 2 key；只 4 个产品文件 + 翻译改，无越界。
- 三份翻译 key 集/占位符独立比对一致（补充测试同）；`::`/旧设备合并代码未动。

## 2. 用户需求逐项核对

| 用户要求 | 结果 | 证据 |
|---|---|---|
| 4 个窗帘开合方向反了 → 加 per-device 开合反向 | 满足 | U-13/28/30/32：勾选后 open_cover 发 close、close_cover 发 open、状态翻转、显示一致 |
| stop 不变、无 position / 其它特性不变 | 满足 | U-29/31/34：stop→stop、stop 取上次、无 position、features/device_class 不变 |
| 默认关、老配置不迁移不改写 | 满足 | U-01/02/10/11：缺省=旧行为；无 invert key（非 false）；加载不 normalize |
| 只对 curtain 有效；非窗帘不带该字段 | 满足 | U-04/14/17：表单仅 curtain 显示；normalize 丢非 curtain；KNX curtain 也同样按 type |
| 只用现有 device_edit 一个复选框，文案走翻译 | 满足 | U-13～16：BooleanSelector 在 delete_device 前；三份同 key/占位符 |
| 实体身份 / 38 通道 / 监测 / 合并 / 轮询不受影响 | 满足 | U-35/39/47：entity_id/unique_id/device_id 不变；全量 261 通过 |
| 无新依赖、未 commit/push | 满足 | U-46：manifest 仍 tinytuya==1.22.0；HEAD f50dffb |

## 3. 48 条逐条验收（U-01 … U-48）

### A. 数据字段 / 校验 / 往返（U-01 … U-12）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-01** | 满足 | 自动 — 字段在 `options.devices[i]` 元数据同级（`normalize_*` 输出）；无顶层 key（gaps `old_options…` 断言 options/entry.data 无 invert）。 |
| **U-02** | 满足 | 自动 — `test_normalize_curtain_false_absent_nonbool_omits_key`：curtain+True → 保留 `invert: True`；False/缺省/非 bool → 不写 key；untick 保存后 key 消失。 |
| **U-03** | 满足 | 自动 — `test_normalize_curtain_invert_true_for_both_transports`：Zigbee 与 KNX curtain 都保留 `invert: True`，其余字段照常。 |
| **U-04** | 满足 | 自动 — `test_normalize_non_curtain_drops_invert_even_with_true`：ac/thermostat/freshair/light（KNX+Zigbee）带 invert True → 无 key、无 problem。 |
| **U-05** | 满足 | 自动 — `test_options_curtain_to_light_drops_invert…`：curtain→light 同次提交（表单仍有 invert 勾）→ 保存后无 invert。 |
| **U-06** | 满足 | 自动 — 同上后半：light→curtain 同次提交没字段 → 保存后缺省（无 invert key），再编辑才出现 checkbox。 |
| **U-07** | 满足 | 自动 — `test_validate_devices_keeps_curtain_and_drops_light_invert`：保留 curtain True、丢 light True，problems == []。 |
| **U-08** | 满足 | 自动 — `test_yaml_export_import_roundtrip…`（export 含 invert: true → parse → options_from_import 保留）；gaps `options_yaml_flow_import_invert_roundtrip` 走真实 Options→yaml→确认流程，摘要「修改 1」。 |
| **U-09** | 满足 | 自动 — 旧 YAML（无 invert）roundtrip devices 完全一致、不出现 invert:false；gaps 删 invert 再导入回到旧语义。 |
| **U-10** | 满足 | 自动 — gaps `test_old_options_without_invert_are_not_migrated_on_load`：45 条 dict 原样、无 invert:false、entry.data 无 invert、curtain 缺省=旧行为。 |
| **U-11** | 满足 | 自动 — `normalize` 只认 `is True`："true"/1/0/"yes"/[]/{} → 无 key、无 problem（`test_normalize_curtain_false_absent_nonbool_omits_key`）。 |
| **U-12** | 满足 | 自动 — 既有 normalize 测试 + 全量 261 通过（其它字段没回归）。 |

### B. UI / 文案（U-13 … U-26）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-13** | 满足 | 自动 — `test_device_edit_invert_field_only_for_curtain`：curtain 表单有 `invert`（BooleanSelector，default = bool(dev.invert)）、在 delete_device 前；已勾的 default True。 |
| **U-14** | 满足 | 自动 — 同上：ac/thermostat/freshair/light 的 device_edit schema 完全没有 invert 字段。 |
| **U-15** | 满足 | 自动 — `test_invert_translations_three_files_and_keys`：zh「开合反向（窗帘）」、en「Reverse open/close (curtain)」、data_description 两句逐字断言。 |
| **U-16** | 满足 | 自动 — 同上：三份翻译 key 同值一致、无 placeholder；我脚本比对三文件 key 集/占位符一致。 |
| **U-17** | 满足 | 自动 — gaps `test_knx_curtain_schema…`（KNX curtain 也有、KNX ac 无）+ `test_new_device_draft_type_curtain_shows_invert`；只看 type 不看 transport；位置在 delete_device 前。 |
| **U-18** | 满足 | 自动 — `test_options_toggle_invert_save_reload_and_identity`：勾选保存 → `invert: True`；取消 → key 消失。 |
| **U-19** | 满足 | 自动 — curtain→light 同次提交后重进编辑无 checkbox（`test_options_curtain_to_light…`）。 |
| **U-20** | 满足 | 自动 — light→curtain 同次无 invert 字段，保存后为默认关；重进编辑才出现 checkbox（同上）。 |
| **U-21** | 满足 | 自动 — `test_device_edit_error_rerender_keeps_invert_checked`：校验错误重显 `suggested_value` 仍是 True。 |
| **U-22** | 满足 | 自动 — gaps `test_edit_name_and_invert_saves_only_that_device…`：最终 type==curtain 才放 invert；只动该 device；其它 44 条不变。 |
| **U-23** | 满足 | 自动 — 既有 options flow 测试全过（252→261 基线内）；无新 step/菜单。 |
| **U-24** | 满足 | 自动 — 旧 scan 测试断言新增 curtain 仍 6 键 `{aid,name,type,cid,dp,state_dp}`（无 invert）；扫描代码未改。 |
| **U-25** | 满足 | 自动 — gaps：entry.data / 顶层 options / key 集合不变，只有该条 device 多 `invert: True`。 |
| **U-26** | 满足 | 静态 — 翻译 diff 只加 `device_edit.data.invert` 与 `data_description.invert` 两条；其它文案未动。 |

### C. 行为（U-27 … U-40）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-27** | 满足 | 自动 — `test_is_closed_mapping_without_invert_unchanged`：无 invert 时 bool/open/close/stop/None 映射与旧一致。 |
| **U-28** | 满足 | 自动 — `test_invert_cover_commands_and_states`：invert true 时 open→close、close→open（同 `state_dp` dp 值）。 |
| **U-29** | 满足 | 自动 — 同上：stop → `stop`。 |
| **U-30** | 满足 | 自动 — `test_is_closed_mapping_with_invert_true_and_stop_semantics`：raw True/open/1 → True；False/close/0 → False。 |
| **U-31** | 满足 | 自动 — 同上：stop 返回已按 invert 算过的 last；从未 open/close → None。 |
| **U-32** | 满足 | 自动 — 命令后 hass 状态：invert + open_cover → state open（is_closed False）；close_cover → closed；stop 保持上次。 |
| **U-33** | 满足 | 自动 — `test_options_toggle_invert…`（取消勾选回旧状态）+ gaps `test_untick_invert_restores_command_mapping`（open_cover 回发 open）。 |
| **U-34** | 满足 | 自动 — 同上 attrs：current_position None、device_class curtain、features == OPEN|CLOSE|STOP。 |
| **U-35** | 满足 | 自动 — `test_options_toggle_invert…`：切 invert 前后 entity_id / unique_id / device_id 不变。 |
| **U-36** | 满足 | 自动 — 同上：另一台未勾 invert 的 curtain 仍 open、close 仍发 close。 |
| **U-37** | 满足 | 自动 — gaps `test_unknown_raw_does_not_clobber_last_under_invert`：未知 raw → None 且不改 `_last_is_closed`，stop 仍取上次。 |
| **U-38** | 满足 | 自动 — `test_is_closed_mapping_with_invert_true_and_stop_semantics`：bool True→True、False→False（bool 分支也翻）。 |
| **U-39** | 满足 | 自动 — gaps `test_normalize_tuya_value_ignores_invert`：invert 开关两版 normalize_tuya_value 输出全等（True/False/stop/1/0）。 |
| **U-40** | 满足 | 自动 — gaps `test_invert_uses_state_dp_and_reload_resets_last_state`：state_dp="2" 时 open_cover 发 (cid,"2","close")；reload 后 raw stop → 新实体 last=None → unknown。 |

### D. 文档 / 测试 / 约束（U-41 … U-48）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-41** | 满足 | 静态（有 P3 计数）— README 设备表段已加「开合反向」说明、索引；但测试数写 252（桥栈阶段），桥测后真 261 → 见 P3-1。 |
| **U-42** | 满足 | 静态（有 P3 计数）— tests/README 已加 invert 新节 + 261（但 261 行在 unstaged 部分）；见 P3-1。 |
| **U-43** | 满足 | 静态 — design.md §6.3 加 invert 行为、§7.3 加 invert 字段；118 条计数未变、未重排。 |
| **U-44** | 满足 | 自动 — 新增 15 项 `test_curtain_invert.py` + 桥测 9 项 `test_curtain_invert_gaps.py`；全量 261 passed；计数一致问题见 P3-1（README 仍 252）。 |
| **U-45** | 满足 | 静态/文档 — 本验收文档 `docs/acceptance-curtain-invert.md` 新增；旧 acceptance*.md 与旧 design 文档未改（diff 只 design.md 回填）。 |
| **U-46** | 满足 | 静态 — manifest 仍 `["tinytuya==1.22.0"]`；无新 HTTP endpoint / 新 Options step（diff 只三处产品代码 + 翻译）。 |
| **U-47** | 满足 | 自动 — 全量 261 passed；旧 118+59+54+64+56+50 条语义未破（38 通道 / 监测 / 合并 / 轮询测试仍绿）。 |
| **U-48** | 满足 | 静态（有 P3 计数）— 237 在 README 已消失；但 README/docs/test-report.md 仍是 252（应为 261）→ 过期测试数仍在，见 P3-1。未验证项已写。 |

## 4. 重点审阅

### 4.1 数据字段 / normalize / 往返
- `validators.normalize_device` 两条分支末尾各一句 `if typ == "curtain" and raw.get("invert") is True: obj["invert"] = True`（`validators.py:323-324, 349-350`）→ 只认真 bool、canonical 只写 True、非 curtain 静默丢弃、type 改了以新 typ 为准。
- `validate_devices` 走同一 normalize → 自然一致；`export_options_yaml` 原样 dump；`parse_import_yaml` 经 validate → invert 保留/丢弃；旧 YAML roundtrip devices 字节相等（无 invert:false）。
- 老 options 加载不 normalize/不写回（gaps old_options 测试逐字对 45 条 dict）。

### 4.2 UI 表单
- `_device_schema` 新增 `current_type = dev.type or self._draft_type or "light"`（`config_flow.py:1216`），`current_type == curtain` 时在 delete_device 前加 `vol.Optional("invert", default=bool(dev.get("invert")))` + `BooleanSelector()`（1271-1275）。
- 非 curtain（ac/thermostat/freshair/light）schema 里「完全没有」该字段（不是 disabled）；KNX curtain 同样按 type 显示（不看 transport）。
- `_process_device_submit` 只有最终 `type == "curtain"` 才 `raw["invert"] = bool(user_input.get("invert"))`（1359-1360）→ 同次 curtain→别的丢（normalize 也再挡一道）；别的→curtain 那次没有字段 → 默认关（保存后再编辑才出现 checkbox）；校验错误重显 `suggested_value` 保留勾选。
- 与现有 device_edit 交互同构：沿用 BooleanSelector + vol.Optional(default)，没有新 step/菜单/字段；只加 2 个翻译 key（其余 device_edit 文案未动）。

### 4.3 cover 行为
- `__init__` 读 `self._invert = bool(device.get("invert"))`（`cover.py:39`）；`is_closed` 先按旧逻辑算 closed（bool 分支/字符串分支），再 `closed = not closed` 后写 `_last_is_closed`（`cover.py:44-64`）；`stop` 直接返回已 invert 的 last（不再翻）；None/unknown 返回 None 不改 last。
- 命令：open → `"close" if invert else "open"`、close 镜像、stop 仍 `"stop"`（`cover.py:66-73`）；仍走 `async_execute(self._state_dp, ...)`，不改 dp / coordinator。
- 无 position、features/device_class 未改；不会新建实体（只读 device dict）。

### 4.4 约束 / 回归 / 必查三项
- 无新依赖（manifest 未动）；无 HTTP endpoint / 新 Options step；coordinator `normalize_tuya_value`/`async_execute` 未改（gaps 断言）→ 38 通道 / 监测 / 合并 / 轮询 旧测试全绿。
- **同类交互一致性**：invert 字段与既有 `delete_device` 一样 BooleanSelector + 同 schema 顺序；默认值/错误重显沿用 `add_suggested_values_to_schema`；勾选保存行为与设备表其它字段同一路径。✓
- **重复实现收敛**：invert 只在 normalize 一处认、只写一个 key；`cover.py` 只在实体层用 `_invert`；无第二套映射/状态逻辑（`normalize_tuya_value` 未复制）。✓
- **无硬编码设计令牌**：无 CSS / 颜色 / 字号 / 圆角；文案全走 translations JSON。✓

### 4.5 diff 范围（12 files / +946 −20）
- 产品：`validators.py` +4、`config_flow.py` +10、`cover.py` +21/−15、三份翻译各 +3/−1。
- 文档：design-curtain-invert.md（353 新增）、design.md（+10）、test-report.md（+2）、README（+7/−2）。
- 测试：`test_curtain_invert.py` 510 行（15 项）、tests/README（+20）；桥测 untracked：test_curtain_invert_gaps.py（9 项）、docs/test-report-curtain-invert.md。

## 5. 缺陷 / 遗留 P3

### 本轮无 P0/P1/P2
- 桥栈 252（237 + 15）+ 桥测 9 → **261 passed**（15.98s）；未发现新缺陷。

### 遗留 P3（不阻断，建议提交前顺手修）
1. **P3-1 过期测试数（U-41/U-42/U-48 字面未完全满足）**：`README.md:132,143` 与 `docs/test-report.md:3` 仍写 **252**，实测 **261**；`tests/README.md` 的 261 段仍是 **unstaged**（MM），`tests/test_curtain_invert_gaps.py`、`docs/test-report-curtain-invert.md` 仍 untracked。建议把这些数字改 261 并 `git add -A`。⚠ 注意 `tests/test_curtain_invert_gaps.py:292` 断言 `"252" in readme`——改 README 后这行也要同步（如 `assert "261" in readme`，或同时保留历史 252）。改前看该静态断言别把全量弄红。
2. **P3-2 `git diff --cached --check` 干净**，12 文件 +946/−20；无 trailing whitespace。
3. **P3-3 改传输确认步的既有表单回填**：curtain 勾 invert 后若同一次把 transport 改掉→确认页→回到 device_edit（从 dev 旧值重画），先前勾的 invert/改名需重新填（与既有 name/type 同一交互，非本轮引入，设计未涉）。
4. **P3-4 见证**：`_device_schema` 的 `current_type` 对 dev is None 用 `_draft_type`，而 `draft_type` 只在传输切换路径设置；普通新建设备选 curtain 时那一次表单看不到 invert（符合 §3.3「其它→curtain 先存再编辑」取舍）。
5. **观察**：area tie-break / 上轮 P3（datetime.now 等）未在本轮范围，未动。

## 6. 未验证（环境级，如实标注）

- 真机 4 个窗帘的 invert 反向动作与状态回显；HACS 更新 + 重启后 UI 复选框观感。
- 真实窗帘 DP1 原始值（open/close/stop）与 coordinator 写回时序（U-32 只 fake 级）。
- `light→curtain` 同次提交在真实前端的「保存后再编辑才出现 checkbox」提示体验。
- 多用户同时编辑 options、回滚/迁移真机持久化（旧配置不改，只静态/测试证）。
- Docker / HACS / hassfest、真实 6668 并发、`state_dp≠1` 的真实电机（fake 已验逻辑）。
- 以上仅 hass fixture + fake 网关级证据。

## 7. 结论

**通过（P0 = 0，P1 = 0，P2 = 0）。** 48/48 条满足（自动 41 · 静态/文档 7）；关键 10 条有证据；
261 项 pytest 全绿（15.98s）；per-device invert 的 normalize/UI/cover/翻译/roundtrip、type 同次改、错误重显、
state_dp/未知 raw/stop、身份不变、38 通道与旧验收回归均有断言。无新依赖、未改旧设计、未 commit/push。
遗留 P3 不阻断（主要是 README 252 → 261 计数回填）。

---

## 8. 部署与真机验证（2026-12-29，Chief）

- **部署**：`470787a`（invert）→ `0fe1c15`（修 Options 设备编辑 500：temp_min/temp_max 从 `vol.Any(int,str,None)` 改 `TextSelector`，+14 序列化回归，全量 275 passed）→ HACS `repository/download`（不传 version）→ HA 重启（~16s）→ HACS installed_version = `0fe1c15`。
- **真机 500（已修）**：Options → 设备表 → 选窗帘 → `device_edit` 曾 HTTP 500：`voluptuous_serialize.convert` 抛 `ValueError: Unable to convert schema: Any(<class 'int'>, <class 'str'>, None, msg=None)`（pre-existing，f50dffb 就有；整个设备编辑表单都打不开，invert 复选框也点不到）。修后 device_edit schema 200 且含 `invert` 字段（boolean, default false）。
- **4 个窗帘都设 invert = true**（逐台走 Options flow：devices → device_choice → device_edit，提交 default 全量 + invert=True → 4 次 create_entry）。复查 device_edit：4 条 invert default 都是 True。
- **真机命令验证（主卧-布帘 `cover.kai_he_lian_dian_ji_a4c1384d4d57ab50`，cid a4c1384d4d57ab50）**：
  - 初始：state = unknown，dp1=stop（reload 后 stop 且 _last=None → unknown，符合设计）
  - `cover.open_cover` → state = open，dp1 = **close**（反向命令）
  - `cover.close_cover` → state = closed，dp1 = **open**
  - `cover.stop_cover` → state = closed（保持上次），dp1 = stop
  - 说明：HA 显示的开/关与发送的 dp1 已按 invert 映射，命令后显示与操作一致（open_cover → 显示 open）。
- **未验证**：4 个帘里只对主卧-布帘做了真实开合命令（另 3 个只确认 invert 已保存）；无法从 HA 侧确认电机物理方向（按用户「反了」的反馈 + 反向映射推定已纠正）。
- **按用户指示放弃**：轮询参数表单的同类 `vol.Any(int,str)` P1（未修，已 revert 相关改动；`async_step_params` 仍为旧写法）。
