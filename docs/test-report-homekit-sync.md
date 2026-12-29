# zsh_bridge HA 集成 · Options「HomeKit 同步」清单 · 阶段 3 测试报告

> 2026-12-29 · 桥测（测试）· 契约 `docs/design-homekit-sync.md`（437 行 / 50 条 U-01…U-50，关键 10 条）
> 基线：桥栈实现 + `tests/test_homekit_sync.py`（17 项），全量 292 passed。
> 环境：`/tmp/ha_test_venv`（Python 3.14.11 · homeassistant 2026.8.3 ·
> pytest-homeassistant-custom-component 0.13.357 · pytest 9.0.3 · tinytuya==1.22.0）。
> 用 hass fixture + fake HomeKit `MockConfigEntry` + 假 Gateway/Tuya；未加载真实 homekit 组件（venv 无 pyhap）。
> 桥测只改 `tests/` 与报告文档，未改产品代码，未 commit / push。
>
> **修复后复验（2026-12-29，桥栈）**：U-27 P2 已修。读 filter 时校验 6 个已知 list key（缺省可；存在必须是 list，None 也拒），
> 否则返回 `homekit_sync_error`、不写。`tests/test_homekit_sync_gaps.py` → **16 passed**；全量 → **308 passed in 19.80s**。
> 原缺陷章节 / 失败输出保留为历史留证。

---

## 1. 结论

- 桥栈基线复跑：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **292 passed in 18.14s**。
- 桥测新增 **16 项**：`tests/test_homekit_sync_gaps.py` → **15 passed / 1 failed**。
- 补测后全量 → **1 failed, 307 passed in 17.83s**（292 + 16 = 308）。
- **缺陷：P0 0 / P1 0 / P2 1**：
  **U-27 边界 — `include_entities` 为单字符串时页面可开、提交必报 `Entity ID l` 无效**
  （HA 的 `FILTER_SCHEMA` 用 `cv.entity_ids`/ensure_list 接受单字符串；实现却按字符迭代 raw
  filter → 默认 no-op 提交也走 error）。
- 50 条 U 覆盖：自动化 46（其中 U-27 有 1 个失败边界）· 静态/文档 4（U-07、U-08、U-48、U-49）·
  未验证 0；关键 10 条（U-01、U-03、U-15、U-16、U-21、U-33、U-34、U-39、U-40、U-48）全部通过（U-15 以行为验）。
- 结论：**阶段 3 测试发现 1 个 P2 缺陷；桥栈已修，复跑 `308 passed`，缺陷关闭**。
- **修复后复验**：`tests/test_homekit_sync_gaps.py` → 16 passed；全量 → 308 passed in 19.80s。

---

## 2. 可复现命令与实测输出

```bash
cd /Users/liaobuqi/project/zsh_bridge

# 基线（桥栈 292 项）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 292 passed in 18.14s

# 桥测新增 16 项（1 failed = U-27 边界缺陷留证）
/tmp/ha_test_venv/bin/python -m pytest -q tests/test_homekit_sync_gaps.py
# 1 failed, 15 passed in 1.20s

# 全量（292 + 16 = 308）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 1 failed, 307 passed in 17.83s

# 复现缺陷
/tmp/ha_test_venv/bin/python -m pytest -q \
  tests/test_homekit_sync_gaps.py::test_string_include_entities_filter_is_rejected_or_saved_cleanly

# 契约计数 / 文档计数
grep -c '^- \[ \] \*\*U-' docs/design-homekit-sync.md   # 50
grep -n '292' README.md tests/README.md                 # 已更新
```

失败输出（原样）：

```
E       AssertionError: Entity ID l is an invalid entity ID for dictionary value @ data['include_entities']
E       assert <FlowResultType.MENU: 'menu'> is <FlowResultType.CREATE_ENTRY: 'create_entry'>
```

---

## 3. 本轮新增测试（16 项，`tests/test_homekit_sync_gaps.py`）

| 测试函数 | 覆盖（U 条）与要点 |
|---|---|
| `test_default_25_breakdown_is_14_light_6_climate_4_cover_1_fan` | U-17：默认 25 的域构成 14 light/6 climate/4 cover/1 fan |
| `test_entity_category_is_blocked_unless_explicitly_included` | U-16/30：`entity_category=DIAGNOSTIC` 默认不算 in（synced 44），勾选→include_entities→effective 含它，仍可勾 |
| `test_missing_state_entity_is_not_default_included` | U-30：`hass.states` 缺失 → 不在默认 25（synced 44），仍在 45 可选项 |
| `test_area_sorting_uses_entity_area_or_device_area` | U-04：entity area（AAA区）与 device area 兜底（ZZZ区）都参与排序 |
| `test_disabled_and_foreign_filter_entries_are_preserved` | U-19/37：disabled zsh 的 include/exclude 条目、其它集成条目、include_domains 原样；hidden 按 §5.2 加 exclude |
| `test_check_removes_exclude_and_does_not_add_unneeded_include` | U-35：勾回被 exclude 的灯 → 移出 exclude；domain 已包含，不再多加 include_entities |
| `test_uncheck_removes_include_entity_and_adds_exclude` | U-36：取消 include_entities 里的灯 → 移出 include、加 exclude |
| `test_empty_filter_uncheck_writes_only_exclude` | U-25：空 filter（全包含）取消一盏 → 仅 `{"exclude_entities":[eid]}`，不乱写 include |
| `test_reopen_after_external_filter_change_sees_latest_defaults` | U-28/42：外部改 filter 后重新打开 → 默认选 34（仅 light） |
| `test_accessory_mode_ignored_and_default_mode_is_bridge` | U-21：options mode=accessory（data mode=bridge）不算 bridge → missing；无 mode 默认 bridge（不硬编码 entry_id） |
| `test_malformed_filter_variants_go_error_without_writing` | U-27：`include_entities:[123]` / `exclude_entities:"x"` / `exclude_entities:None` → homekit_sync_error、不写 |
| `test_invalid_selection_non_string_and_select_all_priority` | U-13/10：`[123]` / `[None]` / `{...}` → invalid_selection；`select_all=True` 忽略垃圾 → 全 26（含 hidden、不含 disabled） |
| `test_update_once_homekit_zsh_untouched_and_repeat_is_noop` | U-39/40/38：homekit 只 update 1 次、zsh options/data deep-equal、不 schedule zsh reload；同选择第二次 0 update |
| `test_open_and_abort_is_read_only` | U-12/31：打开/abort 不改 hk options/zsh options/entity registry，不触发 listener |
| `test_homekit_sync_form_schema_is_serializable` | 真实 HA HTTP 层要求：`voluptuous_serialize.convert(r["data_schema"], cv.custom_serializer)` + json.dumps（含 `_HomeKitSyncSelectSelector` 子类；invalid 重显也过）；26 options、multiple/list |
| `test_string_include_entities_filter_is_rejected_or_saved_cleanly` | **U-27 边界失败留证**（见 §4） |

设计断言质量评估（桥栈 17 项）：

- 优点：真 45 实体/19 disabled/1 hidden 场景、26/25/19/1 计数；默认选择；labels/排序/hidden 中文标签；
  勾选/取消/hidden/域未包含/全选/空选/非法（字符串、disabled、非 list）；missing/multiple/unloaded/bad filter；
  提交重读最新 filter；无改动不写；异常 catch；listener 一次、zsh 未 reload；entity 身份不变。
- 缺口（本轮 16 项补上）：默认 25 的域构成；`entity_category` 与 `state` 缺失的 HomeKit 规则；
  area（entity→device 兜底）排序；disabled/其它集成既有 filter 条目是否被保留；勾回 exclude 的最小改动；
  取消 include_entities 的路径；空 filter 的取消路径；外部 filter 改动后重新打开；accessory 模式过滤/默认 mode；
  malformed filter 更多形态；非字符串 invalid；update 调用次数与 zsh options deep-equal；只读 open/abort；
  HomeKit 表单 serializer；`include_entities` 单字符串边界（发现缺陷）。

---

## 4. 缺陷列表（历史留证；U-27 已由桥栈修复）

### P2 · U-27 边界 — HA 接受的单字符串 `include_entities` 被按字符迭代，默认提交报 `Entity ID l` 无效

- **验收条**：U-27「filter 的结构非法（非 dict / 值不是 list）→ `homekit_filter_invalid` /
  `homekit_sync_error`；不写。」另 U-33/34 期望 filter 值列表按原样保留。
- **复现**：
  ```bash
  /tmp/ha_test_venv/bin/python -m pytest -q \
    tests/test_homekit_sync_gaps.py::test_string_include_entities_filter_is_rejected_or_saved_cleanly
  ```
  场景：hk filter = `{"include_domains": ["light"], "include_entities": "<某 light eid>"}`（字符串，非 list）。
  - HA `FILTER_SCHEMA` 用 `cv.entity_ids`（`ensure_list`）**接受**它，页面正常打开、synced=34、该 eid 默认已勾。
  - 不改选择直接提交 → `homekit_sync_error`：`Entity ID l is an invalid entity ID for dictionary value @
    data['include_entities']`，未写 hk（filter 保持原字符串）。
- **原因**：`_homekit_target_filter` 直接对 raw_filter 做
  `f[key] = [x for x in f[key] if x not in sel]`；当 `include_entities`（或 `exclude_entities`）是字符串时，
  迭代的是字符 `'l','i','g','h','t','.'...` → FILTER_SCHEMA 把 `'l'` 当 entity id → 抛 `MultipleInvalid`。
  而打开路径只用 `FILTER_SCHEMA(raw)`（会隐式 ensure_list）判断，未把 raw 规范化，也未像 U-27 要求的那样
  拒绝非 list 值。
- **影响**：HA 自带 HomeKit options 一般写 list；但 HA 自己接受的单字符串 filter（手改/旧数据）会让页面能开、
  任何提交都 error（只能去 HomeKit 自带 UI 改 filter 才能恢复）。无数据损坏。
- **建议**（任一）：
  1) 在 `_homekit_raw_filter` 里按 `FILTER_SCHEMA` 的语义把 `include_entities`/`exclude_entities` 等
     `ensure_list` 成 list 再算（并保留 include_domains 等其它结构）；或
  2) 按 U-27 显式校验这些值必须是 list，不是 → `homekit_sync_error`（在打开时就返回）。
  改后请补：字符串 `include_entities` / `exclude_entities` 两例：要么 error 不留状态，要么能正常 no-op 保存；
  并确认 list 正常路径与 `_effective_ids == wanted` 不变。
- **状态**：**已修（桥栈，2026-12-29）** —— `_homekit_checked_filter` 在读 filter 时校验 6 个已知 list key（缺省可；值非 list / None → `ValueError` → `homekit_sync_error`、不写）；原失败用例转绿，gap 16 passed、全量 308 passed。

---

## 5. 50 条 U 覆盖归类（U-01 … U-50）

统计：**50/50 已归类 → 自动化 46（修复后 46 通过）· 静态/文档 4 · 未验证 0**。
关键 10 条全部通过。

> `h` = `tests/test_homekit_sync.py`（桥栈），`hg` = `tests/test_homekit_sync_gaps.py`（桥测新增）。

| 条 | 主要证据 | 结果 |
|---|---|---|
| U-01 | `h test_homekit_sync_translations_and_menu_contract`；旧菜单断言（init menu 6 工作项） | 通过 |
| U-02 | `h test_form_lists_26_selectable_defaults_25_and_labels`（FORM / step_id / 两字段） | 通过 |
| U-03 | 同上（26 options、25 default、disabled 不在值里、value=eid） | 通过 |
| U-04 | 同上 + `hg breakdown` + `hg area_sorting…`（排序/area 兜底/hidden 标签） | 通过 |
| U-05 | `h test_select_all_selects_26…` | 通过 |
| U-06 | `h form_lists…`（ph 45/25/19/1/26 + hk_title + disabled_list） | 通过 |
| U-07 | 译文静态审（只改 include/exclude 等说明）；`hg` 行为验证不改 domains/midea | 静态 |
| U-08 | 译文静态审（HomeKit reload/身份/最新 filter 说明） | 静态 |
| U-09 | `hg update_once…`（zsh options deep-equal / 无新顶层字段）；`h` | 通过 |
| U-10 | `h empty_selection_is_valid…`；`hg invalid_selection_non_string_and_select_all_priority` | 通过 |
| U-11 | `h update_listener_once…`；`hg update_once…`（homekit 1 次、zsh 0 调度） | 通过 |
| U-12 | `hg test_open_and_abort_is_read_only` | 通过 |
| U-13 | `h invalid_selection_redisplays…`；`hg invalid_selection_non_string…` | 通过 |
| U-14 | `h` options 26 集合 == platform zsh 的 non-disabled；`_zsh_entries` helper | 通过 |
| U-15 | 实现用 `FILTER_SCHEMA`；`h`/`hg` 行为（default = `_effective_ids` 独立复算） | 通过 |
| U-16 | `h` hidden；`hg entity_category…` + `hg missing_state…` | 通过 |
| U-17 | `hg default_25_breakdown…`（14/6/4/1） | 通过 |
| U-18 | `h hidden_check_adds_include…` | 通过 |
| U-19 | `h select_all…`；`hg disabled_and_foreign_filter_entries…` | 通过 |
| U-20 | `h domain_not_included…` | 通过 |
| U-21 | `h multiple_bridges…`；`hg accessory_mode_ignored_and_default_mode_is_bridge` | 通过 |
| U-22 | `h missing_homekit_bridge…` | 通过 |
| U-23 | `h multiple_bridges…` | 通过 |
| U-24 | `h unloaded_bridge_and_invalid_filter…` | 通过 |
| U-25 | `h empty_filter_means_all_45…`；`hg empty_filter_uncheck…` | 通过 |
| U-26 | `h` base filter includes/midea；`hg disabled_and_foreign…` | 通过 |
| U-27 | `h bad filter`；`hg malformed_filter_variants…`；`hg string_include_entities…`（桥栈修复后通过） | 通过 |
| U-28 | `h submit_re_reads_latest_filter…`；`hg reopen_after_external…` | 通过 |
| U-29 | `h form_lists…`（占位符+数字）; `hg breakdown` | 通过 |
| U-30 | `hg entity_category…`; `hg missing_state…` | 通过 |
| U-31 | `hg test_open_and_abort_is_read_only` | 通过 |
| U-32 | `h submit_re_reads_latest_filter_and_preserves_it` | 通过 |
| U-33 | `h uncheck_writes_exclude_and_preserves…`；`hg disabled_and_foreign…` | 通过 |
| U-34 | `h` 各用例 `_effective_ids == wanted`；`hg` 同 | 通过 |
| U-35 | `h domain_not_included…`；`hg check_removes_exclude…` | 通过 |
| U-36 | `h uncheck_writes_exclude…`；`hg uncheck_removes_include…` | 通过 |
| U-37 | `h` midea 12/13 保留；`hg disabled_and_foreign_filter_entries…` | 通过 |
| U-38 | `h default_save…` second save noop；`hg update_once…` nondefault noop | 通过 |
| U-39 | `h update_listener_once…`（seen 一次、async_reload 无调用）；`hg` calls homekit==1 | 通过 |
| U-40 | `hg update_once…` zsh options/data deep-equal、scheduled==[] | 通过 |
| U-41 | `h` 后 block 后 hk.options 更新；`hg` filters | 通过 |
| U-42 | `h default_save…` default2；`hg reopen_after_external…` | 通过 |
| U-43 | `h update_exception_returns_error…` | 通过 |
| U-44 | `h default_save…` no rewrite（seen==[]）；`hg` noop | 通过 |
| U-45 | `h update_listener_once…` 45 实体 identity；`hg` options/deep；全量 grouping/invert 回归 | 通过 |
| U-46 | `h submit_re_reads_latest_filter_and_preserves_it` | 通过 |
| U-47 | 全量 308（manifest/旧功能回归） | 通过 |
| U-48 | README 已更新 308 + HomeKit 同步说明（静态 grep） | 静态 |
| U-49 | tests/README 新节 + 308；docs/design.md 引用；本报告 | 静态 |
| U-50 | 全量 308 项：308 passed（U-27 修复后）；旧 118/59/54/64/56/50/48 语义回归通过 | 通过 |

---

## 6. 未覆盖 / 未验证（环境级）

- 真实 homekit 组件未加载（venv 无 pyhap）：没有跑真正的 HomeKit bridge `async_configure_accessories` 与
  accessory 重建；只验证了 `FILTER_SCHEMA`/`explicitly_included` 的语义 + fake HomeKit MockConfigEntry。
- 真机 HomeKit update listener 实际 `async_reload(hk)` 的调用次数 / 重启后配件数（只通过 fake listener
  验证「update_entry 只触发一次 listener、不手动 reload」）。
- 真机 hidden 的 `include_entities` 是否真的让 Apple 家庭出现，以及取消后是否从家庭移除。
- 与 HA 自带 HomeKit options UI 的实时联动（同一 `options.filter` 双向）、多窗口并发保存的 last-writer 情形。
- 三个 HK filter 字段含字符串类型时（本报告 P2）之外，UI 对 `_HomeKitSyncSelectSelector(custom_value=True)`
  的呈现；HA 前端真实 SelectSelector LIST 观感。
- Docker/HACS/hassfest、真实 6668 并发、其它既有未验证项。

---

## 7. 改动文件（桥测侧）

- 新增 `tests/test_homekit_sync_gaps.py`（16 项）。
- 新增本报告 `docs/test-report-homekit-sync.md`。
- 改 `tests/README.md`（顶部 308 计数 + 追加桥测补测段）。
- 未改产品代码、未改 `docs/design-homekit-sync.md`、未 commit / push。
