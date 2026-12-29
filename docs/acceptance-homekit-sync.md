# zsh_bridge HA 集成 · Options「HomeKit 同步」清单 · 最终验收报告

- 验收人：桥验（阶段 4 · 验收）
- 日期：2026-12-29
- 基线：`git 3b5ef59`（未 commit / 未 push；实现+测试 17 文件已 staged，无 unstaged / untracked；本验收文档为新增 untracked）
- 契约：用户需求 + `docs/design-homekit-sync.md` §8 的 50 条 U-01…U-50（A13 · B18 · C15 · D4）
- **结论：通过。P0 = 0，P1 = 0，P2 = 0。** 50 条全部满足（自动 46 · 静态/文档 4：U-07、U-08、U-48、U-49）；环境级未验证见 §6。
- 上一轮发现的 P2（U-27：单字符串 filter list 值）已由桥栈修复并复验通过（见 §5）。

## 0. 覆盖统计（50 条）

| 证据级别 | 条数 | 说明 |
|---|---:|---|
| 自动化断言（308 项 pytest / hass fixture + fake HomeKit entry） | 46 | 基线 275 → 桥栈 `test_homekit_sync.py` 17 → 292；桥测 `test_homekit_sync_gaps.py` 16 → 308 |
| 静态 / 文档 | 4 | U-07、U-08、U-48、U-49 |
| 未验证（50 条范围内） | 0 | 环境级未验证另列 §6 |
| **不通过** | **0** | — |
| **合计** | **50** | |

关键 10 条：U-01、U-03、U-15、U-16、U-21、U-33、U-34、U-39、U-40、U-48 —— 9 条自动化 + U-48 静态均通过。

## 1. 复核命令与实测输出

```text
$ /tmp/ha_test_venv/bin/python -m pytest -q tests
308 passed in 17.44s
EXIT=0
$ /tmp/ha_test_venv/bin/python -m pytest --collect-only -q tests | tail -1
308 tests collected in 1.09s
$ /tmp/ha_test_venv/bin/python -m pytest --collect-only -q tests/test_homekit_sync.py tests/test_homekit_sync_gaps.py
33 tests collected in 0.30s
$ grep -c '^- \[ \] \*\*U-' docs/design-homekit-sync.md
50   # U-01…U-50 连续；旧 118/59/54/64/56/50/48 计数未变
$ git diff --cached --shortstat
17 files changed, 2476 insertions(+), 16 deletions(-)
$ git log --oneline -1
3b5ef59 docs: 窗帘反向真机验证（4 帘 invert 生效；device_edit 500 修复 0fe1c15）
$ git diff --cached --check   # 无输出 / exit 0
$ python -m compileall -q custom_components/zsh_bridge tests   # OK
$ grep -rniE 'bemfa|paho|小爱|米家|巴法云' custom_components/zsh_bridge | wc -l
0
$ 5× pytest -q tests/test_discovery_flow.py::test_scan_result_then_select_channels_subset
1 passed in 0.29s / 0.27s / 0.26s / 0.26s / 0.26s   # 未复现上报的 teardown flake
```

桥验另做的独立核对（一次性脚本 / 读码，不入库）：
- 独立解析 U 清单：50 条、首 U-01、末 U-50、连续；旧 59/54/64/56/50 与 design.md 118 条计数未变。
- 三份翻译扁平化比对：key 集相等、占位符 0 不一致、`strings.json == en.json`；homekit 相关 key 17 个。
- 读 diff：`config_flow.py` +380/−1（homekit_sync 段：`_homekit_checked_filter` / `_homekit_snapshot` / `_homekit_target_filter` / `async_step_homekit_sync` / missing/multiple/error 步骤 + init 菜单 1 行）；三份翻译各 +34/−1；tests 2 新文件 33 项；旧测试只改 4 处菜单断言 + 1 处静态计数 308。
- 确认未改旧设计文档（除 design.md addendum）；`manifest.json` 未改；无新依赖。

## 2. 用户需求逐项核对

| 用户要求 | 结果 | 证据 |
|---|---|---|
| Options 里加「HomeKit 同步」一页清单，逐个勾选 | 满足 | U-01/02/03：init 第 5 项 → homekit_sync 表单；26 可选项 / 默认 25 |
| 唯一真源 = HomeKit filter，不给 zsh 加存储字段 | 满足 | U-09/15/16：读 HK options.filter + FILTER_SCHEMA；zsh options/data 不变 |
| 只改 zsh 实体的 include/exclude，不动 include_domains / 美的 | 满足 | U-33/35/36/37：13 域、13 midea exclude 原样；最小改动算法 |
| hidden 1 在列表带标注默认不勾；disabled 19 不可勾只列名 | 满足 | U-18/19/06：hidden 勾上写 include_entities；disabled 不进 options |
| 保存由 HomeKit listener reload，不双重 reload | 满足 | U-39：listener 1 次、无手动 async_reload；不 schedule zsh reload（U-40） |
| 无桥/多桥/未 loaded/filter 坏 → 只提示不写 | 满足 | U-22/23/24/27：missing/multiple/error 步骤；无写入断言 |
| 无新依赖；不改 identity / 设备合并 / 38 通道 / 轮询 | 满足 | U-45/47：45 entity 身份、21 设备、38 通道旧测试全绿 |
| 文档计数一致（308） | 满足 | U-48/49：README 308 两处、tests/README 308、docs/test-report 308 行 |

## 3. 50 条逐条验收（U-01 … U-50）

### A. 入口与页面（U-01 … U-13）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-01** | 满足 | 自动 — init 菜单 6 工作项 + close，顺序 params/devices/scan/monitor/**homekit_sync**/yaml/close（旧 4 处菜单断言同步）；zh「HomeKit 同步」/ en「HomeKit sync」（`test_homekit_sync_translations_and_menu_contract`）。 |
| **U-02** | 满足 | 自动 — `test_form_lists_26_selectable_defaults_25_and_labels`：FORM / step_id homekit_sync / title HomeKit 同步 / 两字段 `sync_entities`+`select_all`；代码只读（无 create_task/网络）。 |
| **U-03** | 满足 | 自动 — 同上：`SelectSelector` multiple=True / mode=list / sort=False；options 恰 26 个（非 disabled zsh 实体）value=entity_id；default 25 = in_now；19 disabled 不在 options。 |
| **U-04** | 满足 | 自动 — 同上 + gaps `test_area_sorting…` / `default_25_breakdown`：label `{domain} · {name} · {entity_id}`；域序 light→climate→cover→fan；域内 area→name→eid；hidden 末尾带（已隐藏）；26 label 不重。 |
| **U-05** | 满足 | 自动 — `test_select_all_selects_26_including_hidden_excluding_disabled`：BooleanSelector default False；True → wanted=全部 26（含 hidden，不含 disabled），忽略 sync_entities。 |
| **U-06** | 满足 | 自动 — `test_form_lists…`：placeholders == 45/25/19/1/26 + hk_title=HASS Bridge:21064 + disabled_list 19 项（en `, ` / zh `、`，`test_zh_runtime_labels…`）。 |
| **U-07** | 满足 | 静态＋自动 — 译文/README 写明只改 include_entities/exclude_entities、不改 include_domains、不动美的/设备表/轮询；gaps `disabled_and_foreign…` 行为验证 include_domains 与 midea 原样。 |
| **U-08** | 满足 | 静态 — zh/en description 写明保存后 HomeKit 桥会重建配件（可能几秒断）、HA 自带 HomeKit 改完回来后按最新 filter 显示；不改 entity_id/unique_id。 |
| **U-09** | 满足 | 自动 — gaps `update_once_homekit_zsh_untouched…`：zsh options / entry.data deep-equal、无新顶层字段；唯一真源=HK options.filter（代码无新增 zsh 存储）。 |
| **U-10** | 满足 | 自动 — `test_empty_selection_is_valid_and_excludes_all_selectable`（空 [] 合法 → 26 全 exclude）；gaps `invalid_selection_non_string_and_select_all_priority`（select_all 优先忽略垃圾值）。 |
| **U-11** | 满足 | 自动 — 成功 → `async_create_entry(title="", data=self._options())`（data 与旧 options 同）→ 不 schedule zsh reload；无新 toast（gaps `update_once…`）。 |
| **U-12** | 满足 | 自动 — gaps `test_open_and_abort_is_read_only`：打开 + abort 不改 hk options / zsh options / entity registry，不触发 listener。 |
| **U-13** | 满足 | 自动 — `test_invalid_selection_redisplays_form_without_writing`（未知 eid / disabled eid / 非 list）→ 同表单 errors.sync_entities=invalid_selection + suggested 保留；不写；gaps 补 [123]/[None]/dict。 |

### B. 状态来源 / 发现 HomeKit 桥（U-14 … U-31）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-14** | 满足 | 自动 — `_homekit_zsh_entries` = `er.async_entries_for_config_entry(ord.entry_id)` 且 platform==zsh_bridge → 45；options 26 集合 == 非 disabled zsh 实体（`test_form_lists…`）。 |
| **U-15** | 满足 | 自动＋代码审 — 用 `FILTER_SCHEMA` / `ef(eid)` / `ef.explicitly_included(eid)`，无自写 filter 语义；行为与 `_effective_ids` 独立复算一致（h/hg 多测）。 |
| **U-16** | 满足 | 自动 — in_now = disabled_by None 且 hass.states 存在 且 ef(eid) 且（无 entity_category/hidden 阻挡或 explicitly_included）；gaps `entity_category…`、`missing_state…`。 |
| **U-17** | 满足 | 自动 — gaps `test_default_25_breakdown…`：默认 25 = 14 light + 6 climate + 4 cover + 1 fan；synced 25。 |
| **U-18** | 满足 | 自动 — `test_hidden_check_adds_include_and_uncheck_adds_exclude`：hidden 在 26 选项、label 带（已隐藏）、默认不勾；勾上 → include_entities → effective。 |
| **U-19** | 满足 | 自动 — `select_all…` / gaps `disabled_and_foreign…`：19 disabled 不在 options、select_all 不含、description 列数量+名单；disabled 既有 include/exclude 条目不动。 |
| **U-20** | 满足 | 自动 — `test_domain_not_included_is_unchecked_and_check_adds_include`：域不在 include_domains → 默认不勾、label（域未包含）、勾上只写 include_entities（不改 include_domains）。 |
| **U-21** | 满足 | 自动 — `test_multiple_bridges_uses_unique_matching_filter_else_refuses` + gaps `accessory_mode_ignored_and_default_mode_is_bridge`：`async_entries("homekit")` + mode=bridge（options/data 缺省 bridge）；不硬编码 id；accessory 忽略。 |
| **U-22** | 满足 | 自动 — `test_missing_homekit_bridge_shows_menu_and_goes_back_to_init`：无 homekit entry → homekit_sync_missing（menu / init），不写。 |
| **U-23** | 满足 | 自动 — 多 bridge 无法唯一 → homekit_sync_multiple + titles 占位符；不写。 |
| **U-24** | 满足 | 自动 — `test_unloaded_bridge_and_invalid_filter_show_error_step`：state != LOADED → homekit_sync_error；异常（filter 读取）→ error；不写。 |
| **U-25** | 满足 | 自动 — `test_empty_filter_means_all_45_and_submitting_defaults_writes_nothing`：filter 缺失 → FILTER_SCHEMA({}) 全包含，45/45，默认提交不写；gaps `empty_filter_uncheck…`。 |
| **U-26** | 满足 | 自动 — `_base_filter` include_domains 13 + midea 13 不计入可选项；gaps `disabled_and_foreign…` 逐项确认原样（含顺序）。 |
| **U-27** | 满足 | 自动 — `unloaded_bridge_and_invalid_filter…`（filter 非 dict）+ gaps `malformed_filter_variants…`（[123] / 单字符串 / None × 3）→ homekit_sync_error、不写；P2 修复后字符串 include_entities 也走 error（`string_include_entities…` 通过）。 |
| **U-28** | 满足 | 自动 — 每次打开重读 registry + filter（无缓存）：gaps `reopen_after_external_filter_change…` 外部改 filter 后重开默认 34（只 light）。 |
| **U-29** | 满足 | 自动 — counts 与 options 数/default 数一致（45/25/19/1/26）；description 全占位符（`test_homekit_sync_translations…` ph 集 == 7 名）。 |
| **U-30** | 满足 | 自动 — gaps `entity_category…`（默认 not in，勾选→include→effective）+ `missing_state…`（无 state → 不在 25，仍可勾）。 |
| **U-31** | 满足 | 自动 — gaps `open_and_abort_is_read_only`：只读打开/放弃，无 update_entry / registry 写。 |

### C. 保存 / filter 算法（U-32 … U-46）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-32** | 满足 | 自动 — `test_submit_re_reads_latest_homekit_filter_and_preserves_it`：表单打开后 hk filter 被改 → 提交基于最新 filter 计算（不是打开时 snapshot）。 |
| **U-33** | 满足 | 自动 — `test_uncheck_writes_exclude_and_preserves_domains_midea_options`：include_domains 13 逐项+顺序不变；exclude_domains / include_entity_globs / entity_config 等其它 options 原样；13 美的 exclude 原样。 |
| **U-34** | 满足 | 自动 — h 多测 `_effective_ids(hass, entry, new) == wanted`（26 项逐项，独立按 FILTER_SCHEMA + hidden 规则复算）；gaps 同。 |
| **U-35** | 满足 | 自动 — `test_domain_not_included…`（加 include_entities）；gaps `check_removes_exclude_and_does_not_add_unneeded_include`（勾回被 exclude 的：移出 exclude，不多写 include）。 |
| **U-36** | 满足 | 自动 — `test_uncheck_writes_exclude…`（取消 → exclude）；gaps `uncheck_removes_include_entity_and_adds_exclude`（从 include_entities 移除）。 |
| **U-37** | 满足 | 自动 — 多测断言 midea / disabled 19 / 非 zsh 条目原样；gaps `disabled_and_foreign_filter_entries_are_preserved`（前缀顺序也保留）；无重复。 |
| **U-38** | 满足 | 自动 — `test_default_save… 第二次 is noop`（seen==[]，options 相同）；gaps `update_once…` 同选择第二次 0 update。 |
| **U-39** | 满足 | 自动 — `test_update_listener_once_entities_unchanged_and_zsh_not_reloaded`：hk 的 update listener 被调 1 次、`async_reload` 没被手动调（reloads==[]）；gaps calls homekit==1。 |
| **U-40** | 满足 | 自动 — gaps `update_once…`：zsh options/data deep-equal、`async_schedule_reload` scheduled==[]。 |
| **U-41** | 满足 | 自动 — h 各保存用例 `await hass.async_block_till_done()` 后 hk.options.filter 已是新值。 |
| **U-42** | 满足 | 自动 — `test_default_save… default2 == default`；gaps `reopen_after_external…`、`update_once…` 重开 default = wanted。 |
| **U-43** | 满足 | 自动 — `test_update_exception_returns_error_and_changes_nothing`：async_update_entry 抛 → homekit_sync_error + error 文案；hk options / zsh options 不变。 |
| **U-44** | 满足 | 自动 — `test_empty_filter_means_all_45…` 默认提交不写（seen==[]）；`default_save` 第二次 noop；gaps repeat noop。 |
| **U-45** | 满足 | 自动 — `update_listener_once…` 45 个 (entity_id, unique_id, device_id) 不变；全量 grouping/invert/monitor 回归绿；不新建 entity。 |
| **U-46** | 满足 | 自动 — `test_submit_re_reads_latest_homekit_filter…`：另一个窗口改过 filter 后提交，保留其 include_domains 等改动，只动 zsh sel ids；`reopen_after_external…` 亦验。 |

### D. 限定 / 文档 / 测试（U-47 … U-50）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-47** | 满足 | 自动＋静态 — manifest 未动（仍 tinytuya==1.22.0）；无新 entity/轮询/coordinator 改动；只 config_flow + 翻译（diff 范围）。 |
| **U-48** | 满足 | 静态 — README 加「HomeKit 同步」第 5 项说明（不写死 25/19/1/45 → 文档描述 + design）；两处 275→308（`README.md:145,156`）。 |
| **U-49** | 满足 | 静态/文档 — tests/README 新节 + 308；本验收文档 + tests/test-report-homekit-sync；docs/design.md addendum（6 工作项）不改旧 118 条编号。 |
| **U-50** | 满足 | 自动 — 全量 308 passed（275+17+16）；旧 118/59/54/64/56/50/48 计数与语义未破；未验证项在 design §9 与本报告 §6 列明。 |

## 4. 重点审阅

### 4.1 入口 / 状态 / 读取
- `async_step_init` 菜单 6 工作项 + close；`async_step_homekit_sync` 是 `async_show_form`（非 menu），只有两个字段 `sync_entities` / `select_all`。
- `_homekit_zsh_entries`：`er.async_entries_for_config_entry(reg, entry_id)` 且 `platform == DOMAIN`（45 个 zsh 实体）；不列 midea / 其它集成。
- `_homekit_bridge`：`hass.config_entries.async_entries("homekit")` → `mode == bridge`（options/data 缺省 bridge）→ 1 个直接用；多个按 `ef(eid)` 匹配 zsh → 唯一用 / 否则 `homekit_sync_multiple`；不硬编码 entry_id / title。
- filter：`_homekit_checked_filter` 校验 6 个 list key 必须真是 list（None/字符串 → ValueError），非 dict 也 error → `homekit_sync_error`；缺失 filter = `{}` → FILTER_SCHEMA 全包含。
- `_homekit_snapshot`：`in_now = disabled_by is None and states.get(eid) is not None and ef(eid) and not (entity_category/hidden and not explicitly_included)`；`synced` 只算 selectable；sort 域序 + area（entity→device 兜底）+ name + entity_id。

### 4.2 保存 / filter 算法 / reload
- `_homekit_target_filter`：深拷贝 raw filter；把 26 个 sel 从 include_entities/exclude_entities 移除 → `FILTER_SCHEMA(f)` 算 base_in（含 hidden 规则）→ wanted 且 base_in 不足 → 追加 include_entities；not wanted 且 ef 放行 → 追加 exclude_entities；最后用 `FILTER_SCHEMA(f)` + hidden 规则对 26 个 sel 逐项 `effective == wanted` 复核（不符 raise）。
- 只在 `new_filter != raw_filter` 时 `async_update_entry(hk, options=new_options)`（options 其它 key 原样）；不手动 reload（交给 HomeKit update listener）；随后 `async_create_entry(title="", data=self._options())`（zsh options 未变 → 不 reload zsh）。
- 提交时整个 step 重跑 → 重新取 `hk` / `raw_filter` / `snap`（最新），不依赖打开表单时的 snapshot（U-32/46）。
- 无变更 → 不调 async_update_entry（同上对比）；第二次相同选择 noop。

### 4.3 边界与错误
- 非法 `sync_entities`（未知 eid / disabled eid / 非 str / 非 list / dict）→ 同表单 `errors.sync_entities=invalid_selection` + `add_suggested_values_to_schema(user_input)` 保留勾选，不写。
- `_HomeKitSyncSelectSelector(SelectSelector)` 覆盖 `__call__` 捕获 vol.Invalid 返回原值 → 让 U-13 的 error 表单可达；handler 自己重新做类型/集合校验（不是绕过校验）。
- 无桥 → missing；多桥不唯一 → multiple（titles）；未 loaded / filter 非法 / update 抛异常 → error step；均不写。
- 空选择合法（全 exclude）；select_all=True 忽略 sync_entities（含 hidden、不含 disabled）。

### 4.4 必查三项
- **同类交互一致性**：新页沿用既有 `_show_form` / SelectSelector（LIST multiple, sort=False, custom_value — 同 scan/monitor 折衷）/ BooleanSelector / 三份翻译 / `async_show_menu(...["init"])` error 菜单；与既有 options flow 一致。✓
- **重复实现收敛**：filter 语义直接复用 HA `FILTER_SCHEMA` / `ef()` / `explicitly_included()`（不自己写 include 规则）；entity 枚举与 entity registry 复用；无第二套 filter 计算（`_effective_ids` 只在测试里独立复算）。✓
- **无硬编码设计令牌**：纯 HA 原生 UI，无 CSS / 颜色 / 字号 / 圆角；文案全走三份 translations（hidden_tag / domain_missing_tag 也走翻译）。✓
- diff 范围：17 files / +2476 −16；产品只 `config_flow.py` + 3 翻译；其余为 docs / tests；无 coordinator/entity/monitor 等改动。

## 5. 缺陷复核（P2 U-27 已修）

- 桥测首轮发现：`include_entities` 为单字符串时（HA 的 FILTER_SCHEMA 用 cv.entity_ids accepts）页面可开，但 `_homekit_target_filter` 对 raw 字符串按字符迭代 → 提交得 `Entity ID l is an invalid entity ID ...`。
- 桥栈修复：新增 `_homekit_checked_filter(raw)`，读 filter 时校验 6 个 list key（缺省可；存在必须 list，None 也拒）→ 非法抛 ValueError → `homekit_sync_error`、不写。
- 复验：`test_string_include_entities_filter_is_rejected_or_saved_cleanly` 通过（现走 error 分支）；`test_malformed_filter_variants_go_error_without_writing` 3 变体通过；全量 308 passed。**P2 关闭，无新 P0/P1/P2。**

### 遗留 P3（不阻断）
1. **P3-1 未用的翻译 key**：`options.error.homekit_filter_invalid` 已在三份翻译里，但代码里没有引用（错误走 `homekit_sync_error` step + 内嵌 error 文本）；无害死 key，可删或改用。
2. **P3-2 error 详情文案硬编码中文**：`_show_homekit_sync_error(f"HomeKit filter 无效：{exc}")` / `「{hk.title}」未加载` 都是中文，en 界面会显示中文；step 标题/描述走翻译。动态 error 文案可接受，仅注记。
3. **P3-3 `sync_entities` 的 SelectSelector 开了 `custom_value=True`**（同 scan/monitor 折衷）：为 U-13 的 invalid_selection 可达；handler 校验集合，无效 → error。UI 可能露出自定义输入口。
4. **P3-4 `_HomeKitSyncSelectSelector.__call__` 吞掉所有 vol.Invalid**（返回原值）：本页 handler 会自己复核类型/成员；但该子类只在 homekit_sync 用，字段逻辑无其它副作用。
5. **P3-5 已知 flake（非本轮引入）**：桥测首轮全量曾报 1 个 teardown error：`tests/test_discovery_flow.py::test_scan_result_then_select_channels_subset`（疑似 Lingering timer；之后 6 次全量 + 67 次单跑只见 1 次，未抓到 traceback）；我本轮全量 308 passed + 该用例 5 次单跑全过，不是本轮 HomeKit 改动引入。
6. 观察：多桥候选按 `ef(eid)`「放行任意 zsh 实体」选唯一（未排除 disabled 的放行）；`_homekit_snapshot` 的 hidden 计数含 hidden+disabled（当前数据 1）；`async_get_translations` 在 step 里 await（只读）。不影响验收。

## 6. 未验证（环境级，如实标注）

- 真实 homekit 组件未加载（venv 无 pyhap）：没跑真正 HomeKit bridge `async_configure_accessories` 与 accessory 重建，只验了 FILTER_SCHEMA/explicitly_included 语义 + fake HomeKit MockConfigEntry。
- 真机 HomeKit update listener 实际 async_reload(hk) 调用次数 / 重启后配件数（只 fake listener 证「update_entry 只触发一次 listener、无手动 reload」）。
- 真机 hidden 的 include_entities 是否真让 Apple「家庭」出现，以及取消后是否从家庭移除。
- 与 HA 自带 HomeKit options UI 的实时联动（同 options.filter 双向）、多窗口并发 last-writer。
- 前端 SelectSelector LIST 的真实观感（custom_value 是否露自定义输入口）、长 disabled_list 排版。
- Docker / HACS / hassfest、真实 6668 并发；既有未验证项沿用 docs/acceptance-*.md。

## 7. 结论

**通过（P0 = 0，P1 = 0，P2 = 0）。** 50/50 条满足（自动 46 · 静态/文档 4）；关键 10 条均有证据；
308 项 pytest 全绿（17.44s）；「唯一真源 = HomeKit filter」、26/25/19/1/45 计数、hidden/disabled、
最小改动 + 有效状态复核、include_domains/美的原样、listener 一次、不 reload zsh、只读/不改身份、
缺失/多桥/未加载/非法 filter、U-27 P2 已修并复验通过；无新依赖、未改旧设计/旧 identity、未 commit/push。
遗留 P3 不阻断；§6 未验证项如实保留。

---

## 8. 部署与真机验证（2026-12-29，Chief）

- **部署**：`b36f1a1`（HomeKit 同步清单）→ HACS `repository/download`（不传 version）→ HA 重启（~16s）→ HACS installed_version = `b36f1a1`。
- **真机打开清单页**（Options flow → `homekit_sync`）：菜单项存在（`params/devices/scan/monitor/homekit_sync/yaml/close`）；form `homekit_sync`：`sync_entities` 26 个可选项（15 light 含 hidden + 6 climate + 4 cover + 1 fan）、`select_all` false；default 25（14 light + 6 climate + 4 cover + 1 fan）；hidden 的 `light.deng_a4c138a31786cdc5_dp26` label 带「（已隐藏）」默认不勾。placeholders：total 45 / synced 25 / disabled 19 / hidden 1 / selectable 26 + disabled_list 19 条。
- **真机切换验证**（临时取消 1 盏灯的同步再恢复）：
  - 取消 `light.deng_a4c138a31786cdc5_dp25`（主卧-吸顶灯）→ submit → 200 create_entry → HomeKit diagnostics accessories **27 → 26**，`filter.exclude_entities` 多出该 eid，`include_domains` 未变。
  - 重开清单页：default 24，该 eid 未勾（状态实时读到）。
  - 勾回提交 → accessories **26 → 27**，该 eid 已不在 exclude_entities，恢复原来在 HomeKit 的状态。
  - 备注：取消那一次按设计把 hidden 的 `light.deng_a4c138a31786cdc5_dp26` 写进了 `exclude_entities`（「未勾且 filter 仍放行」→ 显式排除）；恢复后仍在 exclude（本来被 hidden 挡住，效果不变，仍是不同步）。list default 仍 25。
- **未验证**：hidden 的 `include_entities` 真机是否进「家庭」App；与 HA 自带 HomeKit options UI 的实时联动（只验证了 filter 是同一份数据）；前端 SelectSelector LIST 观感。
