# zsh_bridge HA 集成 · 窗帘「开合反向」per-device invert · 阶段 3 测试报告

> 2026-12-29 · 桥测（测试）· 契约 `docs/design-curtain-invert.md`（353 行 / 48 条 U-01…U-48，关键 10 条）
> 基线：桥栈实现 + `tests/test_curtain_invert.py`（15 项），全量 252 passed。
> 环境：`/tmp/ha_test_venv`（Python 3.14.11 · homeassistant 2026.8.3 ·
> pytest-homeassistant-custom-component 0.13.357 · pytest 9.0.3 · tinytuya==1.22.0）。
> 全部用 HA test fixture + fake 网关/Tuya；不连真网关。桥测只改 `tests/` 与报告文档，未改产品代码，未 commit / push。

---

## 1. 结论

- 桥栈基线复跑：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **252 passed in 16.66s**。
- 桥测新增 **9 项**：`tests/test_curtain_invert_gaps.py`。补测后全量 → **261 passed in 16.05s**（252 + 9），**0 failed**。
- **缺陷：P0 0 / P1 0 / P2 0**（本轮未发现新缺陷）。
- 48 条 U 覆盖：**自动化 41 · 静态/文档 6 · 待桥验（U-45 acceptance 文档）1 · 测试范围内未验证 0**；
  关键 10 条（U-01、U-02、U-04、U-05、U-15、U-18、U-28、U-30、U-32、U-41）全部通过。
- 结论：**阶段 3 测试通过**（限本报告自动化范围；真机级未验证见 §6）。

---

## 2. 可复现命令与实测输出

```bash
cd /Users/liaobuqi/project/zsh_bridge

# 基线（桥栈 252 项）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 252 passed in 16.66s

# 桥测新增 9 项
/tmp/ha_test_venv/bin/python -m pytest -q tests/test_curtain_invert_gaps.py
# 9 passed in 0.76s

# 全量（252 + 9 = 261）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 261 passed in 16.05s

# 契约计数
grep -c '^- \[ \] \*\*U-' docs/design-curtain-invert.md   # 48
```

---

## 3. 本轮新增测试（9 项，`tests/test_curtain_invert_gaps.py`）

| 测试函数 | 覆盖（U 条）与要点 |
|---|---|
| `test_knx_curtain_schema_shows_invert_by_type_not_transport` | U-17：`_device_schema` 只看 type 不看 transport → KNX curtain 也有 `invert` 且 default=True（dev invert True）、KNX ac 无；Zigbee curtain default=False；invert 在 `delete_device` 前 |
| `test_old_options_without_invert_are_not_migrated_on_load` | U-10/01：老 45 台 dict 加载后逐字原样（无 `invert:false`）、`entry.data`/顶层 options 无 invert；curtain 缺省=旧行为（raw open → state open） |
| `test_edit_name_and_invert_saves_only_that_device_and_data_unchanged` | U-22/25：同次保存 name+invert 都落盘；其它 44 条 device 完全不变、只有 1 台 True、顶层 options/entry.data 无 invert、options key 集合不变、38 通道仍 38、unique_id 未变 |
| `test_invert_uses_state_dp_and_reload_resets_last_state` | U-40：curtain state_dp="2"/dp="1" 时 invert 仍走 state_dp（state closed、open_cover 发 `(cid,"2","close")`）；reload 后 raw stop → 新实体 `_last` 从 None → state unknown（不继承旧 last） |
| `test_normalize_tuya_value_ignores_invert` | U-39：coordinator `normalize_tuya_value` 的 dp1 原值映射（True/False/stop）完全不受 invert 影响 |
| `test_unknown_raw_does_not_clobber_last_under_invert` | U-37/31：invert 下未知 raw 返回 None 且不改写 `_last_is_closed`；随后 stop 仍取上次（open→True，weird→None，stop→True；close→False，None→None，stop→False） |
| `test_options_yaml_flow_import_invert_roundtrip` | U-08：走真正 Options → yaml → 导入含 `invert: true` 的文本 → yaml_confirm 摘要「修改 1」→ 保存 → options 该 curtain invert True、reload 后 state closed；再导入删除 invert → 回到 open 且无 key |
| `test_untick_invert_restores_command_mapping` | U-33：勾 invert → open_cover 发 close；取消勾选并 reload 后 → open_cover 发 open（行为还原） |
| `test_invert_static_docs_counts_and_manifest` | U-41/42/43/46/48：48 条 U 计数、README/tests README 252 计数、design.md 有「开合反向」、manifest 仍只 tinytuya、旧 59/54/64/56/50 计数不变 |

设计断言质量评估（桥栈 15 项）：

- 优点：覆盖 normalize 两传输、False/缺省/非 bool 丢弃、四类非 curtain 丢弃、type 同次改、validate_devices、
  YAML export/import/旧 YAML roundtrip；Options 表单仅 curtain 有、默认真、保存/取消、
  curtain↔light 同次改、错误重显 suggested；cover 命令/open→close、close→open、stop → stop、is_closed 全映射、
  命令后状态一致、另一台未勾窗帘不受影响、无 position、identity 不变、翻译三文件一致。
- 缺口（本轮 9 项补上）：KNX curtain 的 schema（type 不看 transport）；老 options 无 `invert` 加载后原样（不写回）；
  改名 + invert 同次提交只动该 device 且 entry.data 不变；`state_dp != 1` 时 invert 仍走 state_dp 与 reload 后 `_last` 重置；
  coordinator dp 映射不受 invert 影响；未知 raw 不污染 `_last`；通过 Options 的 YAML 流程（非只调函数）导入、
  compare_summary 的 modified；取消勾选后命令映射还原；文档计数/manifest 静态核对。

---

## 4. 缺陷列表

**无（P0 0 / P1 0 / P2 0）。**

观察（非缺陷）：
- `invert` 是 per-device 的仅 curtain 布尔字段，canonical 只写 `True`、缺省省略 key（不写 `invert: false`）；
  `normalize_device` 只认 `is True`，字符串 `"true"` 等静默当关——符合 U-11。
- `_device_schema` 的显示判定按 `current_type = dev.type or _draft_type or "light"`（只看 type 不看 transport）；
  `light→curtain` 同次提交无 checkbox、保存后重进才出现——符合 §3.3 的取舍，非缺陷。
- 旧 light `device_id` 的 device-level 自动化失效是 device grouping 轮的已知影响（§1.4），与 invert 无关。
- `README.md` 的「252 passed / 252 项」是桥栈阶段 2 的计数；桥测补 9 项后全量 261，已在 `tests/README.md` 更新为 261。
  （按任务边界，桥测不改顶层 README；由 Chief/后续文档同步。）

---

## 5. 48 条 U 覆盖归类（U-01 … U-48）

统计：**48/48 → 自动化 41 · 静态/文档 6 · 待桥验 1（U-45 acceptance 文档）· 测试范围内未验证 0**。
关键 10 条全部通过。

> `ci` = `tests/test_curtain_invert.py`（桥栈），`cig` = `tests/test_curtain_invert_gaps.py`（桥测新增），
> 其余为旧 `test_*`（normalize / options / scan / monitor / grouping）。

| 条 | 主要证据 | 结果 |
|---|---|---|
| U-01 | `ci test_normalize_*` + `cig old_options…`（同 dict 层级；无顶层 key） | 通过 |
| U-02 | `ci test_normalize_curtain_false_absent_nonbool_omits_key` | 通过 |
| U-03 | `ci test_normalize_curtain_invert_true_for_both_transports` | 通过 |
| U-04 | `ci test_normalize_non_curtain_drops_invert_even_with_true` | 通过 |
| U-05 | `ci test_options_curtain_to_light_drops_invert…` | 通过 |
| U-06 | 同上（light→curtain 默认关） | 通过 |
| U-07 | `ci test_validate_devices_keeps_curtain_and_drops_light_invert` | 通过 |
| U-08 | `ci test_yaml_export_import_roundtrip…`；`cig options_yaml_flow_import_invert_roundtrip` | 通过 |
| U-09 | `ci` 旧 YAML roundtrip == devices；`cig yaml flow` 删 invert 回归 | 通过 |
| U-10 | `cig test_old_options_without_invert_are_not_migrated_on_load` | 通过 |
| U-11 | `ci test_normalize_curtain_false_absent_nonbool_omits_key` | 通过 |
| U-12 | 既有 normalize 测试 + 全量 261 回归 | 通过 |
| U-13 | `ci test_device_edit_invert_field_only_for_curtain`（default） | 通过 |
| U-14 | 同上（ac/thermostat/freshair/light 均无） | 通过 |
| U-15 | `ci test_invert_translations_three_files_and_keys` | 通过 |
| U-16 | 同上（三文件 key/值一致） | 通过 |
| U-17 | `cig test_knx_curtain_schema_shows_invert_by_type_not_transport`；`ci test_new_device_draft_type_curtain…` | 通过 |
| U-18 | `ci test_options_toggle_invert_save_reload_and_identity` | 通过 |
| U-19 | `ci test_options_curtain_to_light_drops_invert…` | 通过 |
| U-20 | 同上（light→curtain 同次无字段、重进出现） | 通过 |
| U-21 | `ci test_device_edit_error_rerender_keeps_invert_checked` | 通过 |
| U-22 | `cig test_edit_name_and_invert…` | 通过 |
| U-23 | 全量旧 options flow（新增 252 基线内） | 通过 |
| U-24 | 旧 scan 新增 curtain `set(d)==6 键` 测试通过 | 通过 |
| U-25 | `cig test_edit_name_and_invert…`（entry.data / 顶层） | 通过 |
| U-26 | 代码 diff 审：仅新增 `data.invert` + `data_description.invert` | 静态 |
| U-27 | `ci test_is_closed_mapping_without_invert_unchanged` + 旧行为测试 | 通过 |
| U-28 | `ci test_invert_cover_commands_and_states` | 通过 |
| U-29 | 同上（stop → stop） | 通过 |
| U-30 | `ci test_is_closed_mapping_with_invert_true_and_stop_semantics` | 通过 |
| U-31 | 同上（stop 返回已 invert 的 last，不二次翻） | 通过 |
| U-32 | `ci` 命令后 state open/closed 一致；`cig untick` | 通过 |
| U-33 | `ci test_options_toggle…` + `cig test_untick_invert_restores_command_mapping` | 通过 |
| U-34 | `ci` attributes：无 position、features OPEN|CLOSE|STOP、device_class curtain | 通过 |
| U-35 | `ci test_options_toggle_invert_save_reload_and_identity`（entity_id/unique_id/device_id） | 通过 |
| U-36 | `ci test_invert_cover_commands_and_states`（另 3 台不受影响） | 通过 |
| U-37 | `ci test_is_closed_mapping…`；`cig unknown_raw_does_not_clobber_last…` | 通过 |
| U-38 | `ci test_is_closed_mapping_with_invert_true…`（bool 分支翻转） | 通过 |
| U-39 | `cig test_normalize_tuya_value_ignores_invert` | 通过 |
| U-40 | `cig test_invert_uses_state_dp_and_reload_resets_last_state` | 通过 |
| U-41 | `cig test_invert_static_docs_counts_and_manifest`（README 252 + 开合反向） | 静态 |
| U-42 | 同上（tests/README 252 / curtain_invert） | 静态 |
| U-43 | 同上（design.md §6.3/§7.3 invert） | 静态 |
| U-44 | 新增 15 项 + 本轮 9 项；全量 261 passed | 通过 |
| U-45 | 本报告 `docs/test-report-curtain-invert.md` 已写；`acceptance-curtain-invert.md` 待桥验 | 待桥验 |
| U-46 | `cig static`（manifest 仅 tinytuya==1.22.0） | 静态 |
| U-47 | 全量 261 passed（旧 118+59+54+64+56+50 条回归） | 通过 |
| U-48 | docs/README 计数静态审；设计计数 48、旧计数未破 | 静态 |

---

## 6. 未覆盖 / 未验证（环境级）

- 真机 4 个窗帘的 `invert` 反向动作、状态回显与 HACS 更新+重启后的 UI 复选框观感。
- `light→curtain` 同次提交在真实前端「保存后再编辑才出现 checkbox」的心智提示体验。
- 真实窗帘 DP1 原始值（open/close/stop）与 coordinator 写回时序（只 fake 级验证 U-32）。
- 回滚/迁移（旧配置不改）的真机持久化；多用户同时编辑 options。
- Docker/HACS/hassfest、真实 6668 并发、`state_dp≠1` 的真实电机（已用 fake 验证 state_dp 逻辑）。
- 以上为 hass fixture + fake 网关级证据。

---

## 7. 改动文件（桥测侧）

- 新增 `tests/test_curtain_invert_gaps.py`（9 项）。
- 新增本报告 `docs/test-report-curtain-invert.md`。
- 改 `tests/README.md`（顶部 261 计数 + 追加桥测补测段）。
- 未改产品代码、未改 `docs/design-curtain-invert.md`、未 commit / push。
