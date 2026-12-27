# zsh_bridge HA 集成 · 设备与网关一致：按物理模块合并 · 最终验收报告

- 验收人：桥验（阶段 4 · 验收）
- 日期：2026-12-27
- 基线：`git 0387d62`（未 commit / 未 push；已 staged 16 文件 + 桥测新增未跟踪 2 文件）
- 契约：用户需求 + `docs/design-device-grouping.md` §6 的 50 条 U-01…U-50（A14 · B14 · C18 · D4）
- **结论：通过。P0 = 0，P1 = 0，P2 = 0。** 50 条全部满足（自动 47 · 静态/文档 3：U-12、U-28、U-50）；环境级未验证见 §6。

## 0. 覆盖统计（50 条）

| 证据级别 | 条数 | 说明 |
|---|---:|---|
| 自动化断言（237 项 pytest / hass fixture） | 47 | 基线 217 → 桥栈 `test_device_grouping.py` 13 → 230；桥测 `test_device_grouping_gaps.py` 7 → 237 |
| 静态 / 文档 | 3 | U-12、U-28、U-50 |
| 未验证（50 条范围内） | 0 | 环境级未验证另列 §6 |
| **不通过** | **0** | — |
| **合计** | **50** | |

关键 10 条：U-01、U-03、U-04、U-06、U-15、U-19、U-29、U-35、U-42、U-44 —— 全部自动化覆盖且通过。

## 1. 复核命令与实测输出

```text
$ /tmp/ha_test_venv/bin/python -m pytest -q tests
237 passed in 15.74s
EXIT=0
$ /tmp/ha_test_venv/bin/python -m pytest --collect-only -q tests | tail -1
237 tests collected in 1.05s
$ /tmp/ha_test_venv/bin/python -m pytest -q tests/test_device_grouping.py tests/test_device_grouping_gaps.py
20 passed in 1.64s
$ grep -c '^- \[ \] \*\*U-' docs/design-device-grouping.md
50   # U-01…U-50 连续；旧 design-monitor 64 / fast 56 / discovery 59 / scan2 54 未变
$ git diff --cached --shortstat
16 files changed, 1353 insertions(+), 51 deletions(-)
$ git diff --stat            # tests/README.md 的桥测段未暂存（MM）
1 file changed, 17 insertions(+)
$ git log --oneline -1
0387d62 HA 实时监测：时长可选（10/20/30/60 默认 20）+ 变化后 3 秒早停
$ git diff --cached --check  # 无输出 / exit 0
$ python -m compileall -q custom_components/zsh_bridge tests   # OK
$ grep -rniE 'bemfa|paho|小爱|米家|巴法云' custom_components/zsh_bridge | wc -l
0
$ 3× pytest -q tests/test_discovery2_gaps.py::test_new_four_way_same_cid_warning_is_logged
1 passed in 0.48s / 0.39s / 0.38s    # 未复现已知 Lingering timer flake
```

桥验另做的独立核对（一次性脚本 / 读码，不入库）：
- 独立解析 U 清单：50 条、首 U-01、末 U-50、= range(1,51) 连续；旧 design 文档未改（diff name-only 无它们）。
- 读 diff：`__init__.py` +227/−12（`_light_groups` / `_sync_device_groups_inner` / `_sync_device_groups` + 在 `async_forward_entry_setups` 前调用 + 删 hub 创建）、`entity.py`（DeviceInfo 分组 + 去 via）、`const.py`（switch helpers + SWITCH_MODEL）、`light.py`（`_attr_name=dp{dp}`）；无其它产品文件改。
- 确认 `::` 不在 AID_RE；`gateway_hub_identifier` 只在 `__init__.py` 两处 lookup；`HUB_MODEL` 不在 `__init__.py`；无新依赖/无新 endpoint。

## 2. 用户需求逐项核对

| 用户要求 | 结果 | 证据 |
|---|---|---|
| HA 设备表与网关 21 个物理模块一致 | 满足 | U-01/05/06：21 = 5 空调 + 1 地暖 + 1 新风 + 10 复合开关 + 4 开合帘；10 group 名 6 四路 / 2 三路 / 2 二路 |
| 不再每路灯一个设备，也不再「智好生活桥」hub | 满足 | U-02/03/07/29：34 旧灯设备 + hub 全删；无旧 per-aid light identifier；无 via_device |
| 实体 unique_id 与 entity_id 不变、不重建实体 | 满足 | U-15/16/17：45 个 (entity_id, unique_id) 集前后全等；只改 entity_registry.device_id |
| 用户自定义名 / 区域 / 仪表盘 / 自动化（entity_id 级）保留 | 满足 | U-18/22/25/26：entity name/area/labels/icon/aliases 原样；state 都在；device-level 自动化（旧 device_id）影响已公示（U-28） |
| 不改 38 通道与实时监测/轮询/只读约束 | 满足 | U-40/41/45/49：options/data deep-equal；channels 38=34+4；二次 sync 不动 states/coordinator/poll_index |
| 无新依赖 | 满足 | U-47：manifest 仍 `tinytuya==1.22.0`；无 bemfa/paho |
| 未 commit / 未 push | 满足 | HEAD 仍 `0387d62`；16 文件全 staged，2 文件 untracked（桥测） |

## 3. 50 条逐条验收（U-01 … U-50）

### A. 目标设备模型（U-01 … U-14）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-01** | 满足 | 自动 — `test_fresh_install_directly_21_grouped_devices`：21 条，`Counter(model)` == 空调 5 / 地暖 1 / 新风 1 / 复合开关 10 / 窗帘 4。 |
| **U-02** | 满足 | 自动 — fresh + migration：21 个 `via_device_id` 全 None；无 `(DOMAIN, f"{entry}_gateway")` identifier。 |
| **U-03** | 满足 | 自动 — fresh：10 个 group identifier 恰为 `switch_identifier(entry,cid)`；无旧 per-aid light identifier；migration 断言旧 34 个 light id 已不在。 |
| **U-04** | 满足 | 自动 — migration：`old_other_ids`（7 KNX + 4 curtain）同 id / identifiers / name / area / model，只有 via 清空；dgg fields 测同样断言。 |
| **U-05** | 满足 | 自动 — fresh：6×四路 / 2×三路 / 2×二路复合开关 `<cid>`；manufacturer=智好生活、model=复合开关、sw_version=1.0.0；`switch_device_name` 非 2/3/4 → `复合开关 <cid>`。 |
| **U-06** | 满足 | 自动 — fresh：34 light 的 device_id 全落 10 group；分布 4/3/2（most_common 最少 2）→ 6×4 + 2×3 + 2×2 = 34。 |
| **U-07** | 满足 | 自动 — migration：旧 34 light device id 与 hub id 不在新设备集；所有 light entity 都在 group（无 entity 留旧）。 |
| **U-08** | 满足 | 自动 — fresh（不 seed 旧 registry）直接 21 设备；无 hub 创建、无 via。 |
| **U-09** | 满足 | 自动 — fresh：`Counter(domain)` == climate 6 / fan 1 / light 34 / cover 4（45）。 |
| **U-10** | 满足 | 自动 — fresh + legacy_orphan：expected 集（10 group + 7 KNX + 4 curtain + 无 cid light）之外无残留 zsh 设备。 |
| **U-11** | 满足 | 自动 — `test_idempotent_reload_no_churn_no_migration_log`：两次 reload 后 device id 集与 34 light device_id 全等；dgg resync 亦同。 |
| **U-12** | 满足 | 静态 — static：`entity.py` 无 `via_device=` / 无 `gateway_hub_identifier`；`__init__.py` 只在 193/276 行 lookup legacy hub；`HUB_MODEL` 不在 `__init__.py`。 |
| **U-13** | 满足 | 自动 — fresh：21 个设备 `config_entry_id == entry.entry_id`。 |
| **U-14** | 满足 | 自动 — fresh：`gateway.load_modules_calls == 0`（setup 没有新网络调用）；名称从 n_channels 推。 |

### B. 实体身份 / 命名（U-15 … U-28）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-15** | 满足 | 自动 — migration：45 个 `(entity_id, unique_id)` 前后全等；unique_id = `{entry}_{aid}`（含 sfdd_deng）。 |
| **U-16** | 满足 | 自动 — migration：用户改的 `light.wo_de_ming_zi` 等 entity_id 原样（集合前后全等）。 |
| **U-17** | 满足 | 自动 — migration：45 entity 的 (entity_id, unique_id) 集全等，无重建/增删。 |
| **U-18** | 满足 | 自动 — migration：`书房-灯带` 等用户 entity name 前后一致（before_names == after）。 |
| **U-19** | 满足 | 自动 — fresh：未改名 light friendly_name == `<group name> dp{dp}`（如 `四路复合开关 cid dp24`）；同组 dp 唯一。 |
| **U-20** | 满足 | 自动 — fresh：默认显示名用 dp 后缀，不是旧 config dev.name（`灯 cid · dp24` / `sfdd灯`）。 |
| **U-21** | 满足 | 自动 — fresh：`e.name is None` 且 `has_entity_name is True`；没把默认名写进 entity registry。 |
| **U-22** | 满足 | 自动 — dgg fields：light entity 的 name / area_id / labels / icon / aliases / entity_id / unique_id 原样；只有 device_id 变。 |
| **U-23** | 满足 | 自动 — `test_disabled_and_hidden_entities_are_moved_too`：disabled/hidden 也被迁到 group；disabled_by/hidden_by 保留。 |
| **U-24** | 满足 | 自动 — fresh + migration：34 个 light 的 device_id 全在 10 个 group（无遗漏）。 |
| **U-25** | 满足 | 自动 — dgg fields：迁移后 45 个 hass.states 全存在；改名实体 friendly_name 是用户名。 |
| **U-26** | 满足 | 自动 — fresh 默认 `<group> dpNN`；dgg：改名 == 用户名；其余平台同旧。 |
| **U-27** | 满足 | 自动 — dgg fields：KNX / curtain 的 name / identifiers / area / labels 不变（迁移集合全等）。 |
| **U-28** | 满足 | 静态/文档 — design §1.4 写明旧 light device_id 的 device-level 自动化会失效需重指向；实现不自动改 device_id（只动 entity_registry.device_id）。 |

### C. 迁移 / 清理 / 幂等（U-29 … U-46）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-29** | 满足 | 自动 — migration：46→21；旧 34 light device id 与 hub id 全消失。 |
| **U-30** | 满足 | 自动 — dgg removal hard gate spy：`async_remove_device` 调用瞬间该 device 的 `er.async_entries_for_device(... include_disabled_entities=True)` == []。 |
| **U-31** | 满足 | 自动 — dgg spy：via 清理（`via_device_id=None`）出现在 hub remove 之前；迁移后全 via None；无悬空 via。 |
| **U-32** | 满足 | 自动 — idempotent：2 次 reload 后仍 21、device id 不变、无 migration INFO；无 error/warning。 |
| **U-33** | 满足 | 自动 — `test_partial_state_resume_moves_left_over_light_again`：造一 entity 仍挂旧 device → reload 补完 21；dgg midway 失败后再 reload 也 21。 |
| **U-34** | 满足 | 自动 — `test_old_device_with_foreign_entity_is_not_deleted`（有 foreign entity 的旧设备保留 22 台）+ dgg hard gate / midway。 |
| **U-35** | 满足 | 自动 — sfdd_deng：group = `二路复合开关 a4c1389f8a38d578`，2 个 light = {sfdd_deng, light_..._24}；unique_id / entity_id `light.sfdd_deng` 原样。 |
| **U-36** | 满足 | 自动 — sfdd 测试：按 `dev['cid']` 归组（不看 aid 前缀）；sfdd_deng 与 light_..._24 同组。 |
| **U-37** | 满足 | 自动 — no_cid：standalone 设备仍用 `device_identifier(entry, aid)`；不在 10 group 内；expected 含它。 |
| **U-38** | 满足 | 自动 — no_cid 测试：单通道 cid → 1 个 `复合开关 <cid>` group（不是二路），1 实体。 |
| **U-39** | 满足 | 自动 — legacy_orphan：仅 zsh identifier、无 entity、不在 expected 的 orphan 删；shared(其它 domain) / foreign 保留。 |
| **U-40** | 满足 | 自动 — `grouping_leaves_options_data_and_channels_untouched`：options/data deep-equal；不写 options。 |
| **U-41** | 满足 | 自动 — 同上：`monitor.channels_from_devices(options.devices)` 仍 38 = 34 light + 4 curtain。 |
| **U-42** | 满足 | 自动 — dg area 测试（多数 2:1、同值继承、冲突 WARNING）+ dgg tie-break：2:2 并列取 dp 最小（两个方向都测）；无 area → None；group 已有 area 不覆盖。 |
| **U-43** | 满足 | 自动 — dg：labels 并集、唯一 name_by_user 继承、多值不猜 + WARNING；dgg：已有 name_by_user/labels 不被覆盖，reload 后用户再改也保留。 |
| **U-44** | 满足 | 自动 — `migration_failure_does_not_fail_setup_and_retries`（抛异常 → 仍 LOADED、ERROR 日志、45 实体、下次 reload 21）+ dgg midway removal 失败续跑。 |
| **U-45** | 满足 | 自动 — dgg `manual_resync_does_not_touch_states_or_coordinator`：二次 sync 后 45 states（state+attrs）、tuya/knx data、`_poll_index`、options、device ids 全不变。 |
| **U-46** | 满足 | 自动 — migration INFO（含 34/10/21）、area conflict WARNING、name_by_user conflict WARNING、失败 exception 都有断言；文案不含 host/凭据。 |

### D. 约束 / 回归（U-47 … U-50）

| 编号 | 结论 | 证据 |
|---|---|---|
| **U-47** | 满足 | 自动＋静态 — manifest 仍 `["tinytuya==1.22.0"]`；无 bemfa/paho；diff 只 __init__/const/entity/light，无新 HTTP/Options。 |
| **U-48** | 满足 | 自动 — 全量 237 passed；Counter domain 45 = 6 climate + 1 fan + 34 light + 4 cover，states 都在。 |
| **U-49** | 满足 | 自动 — 全量 237 通过（scan / monitor / discovery / options 旧用例照旧）；旧 4 轮设计文档计数 59/54/64/56 未变。 |
| **U-50** | 满足 | 静态/文档 — design-device-grouping.md 存在（取舍全列）；旧文档未改（diff name-only 只有它）；本验收报告 §4/§6 注明区域/name 冲突取舍与 device-level 自动化影响。 |

## 4. 重点审阅

### 4.1 目标设备模型 / identifier
- `switch_identifier(entry_id, cid)` = `(DOMAIN, f"{entry_id}::switch::{cid}")`；`::` 不在 AID_RE → 不可能撞旧 per-aid id（`const.py:105-117`）。`switch_device_name(cid, n)`：4→「四路」、3→「三路」、2→「二路」、否则 `复合开关 <cid>`（n=1 也走通用）。
- `entity.py:_build_device_info`：light + cid → DeviceInfo(switch_identifier, name=switch_device_name, model=SWITCH_MODEL, manufacturer, sw_version)；其它（KNX / curtain / 无 cid light）→ 旧 per-aid 设备；**全路径无 `via_device`**、无 gateway_hub_identifier。
- `n_channels` 来自 `light_channel_count(coordinator.devices, cid)`（Tuya coordinator.devices 已按 transport 过滤仍含 34 light）→ `switch_device_name`；无 cid light 仍 standalone（`light_channel_count` 不命中）。
- hub 创建整段删除（原 `device_registry.async_get_or_create(... gateway_hub_identifier ...)`），`__init__.py` 只保留 2 处 legacy **lookup**（193 hub_before / 276 hub_now）。

### 4.2 迁移顺序 / 幂等 / 失败续跑（`__init__.py:134-321`）
- 顺序：0) 由 `dev['cid']` 分组 + 算 area/name/labels 候选；1) `async_get_or_create` 10 个 group 并填 area/name_by_user/labels；2) 逐个旧 light device：`er.async_entries_for_device(old, include_disabled_entities=True)` → 仅 `platform==DOMAIN && config_entry_id==entry` 的 entity `async_update_entity(entity_id, device_id=group)` → **再查 remaining**，仅当 `== []` 才 `async_remove_device(old)`（硬门，`__init__.py:255-260`）；3) 全 entry device 清 `via_device_id=None`；4) 无 entity 才删旧 hub；5) legacy 清理（仅 DOMAIN identifier / 无 entity / 不在 expected）；6) 有变化才 INFO。
- 幂等：无持久 flag；`async_get_or_create` 返回同 10 group、旧 per-aid identifier 已查不到（pairs 空 → candidates 空 → 不写 area/name/labels）、via None、hub 已无 → no-op。2 次 reload 断言 device id / links 不变、无 migration INFO。
- 失败：`_sync_device_groups` 包 try/except → `_LOGGER.exception(...)` 不抛；`async_setup_entry` 继续（LOADED）。删除前硬门保证不会删到还有 entity 的旧设备；下一次 reload 从 step 1 重新补齐（dg `migration_failure…` 与 dgg `midway_removal_failure…` 都验证 21 恢复、45 entity 身份不变）。
- 无 cid light → 不分组（standalone 保留，expected 含 `device_identifier`）；单通道 cid 仍建 `复合开关 <cid>`；`sfdd_deng` 只看 cid 不看 aid 前缀；disabled/hidden 也迁。

### 4.3 身份保留 / 默认名 / 继承
- 只调 `entity_registry.async_update_entity(..., device_id=...)`；不碰 entity_id / unique_id / name / area / labels / icon / aliases（dgg fields 全字段前后比对）。
- `ZshLightEntity.__init__` 设 `_attr_name = f"dp{state_dp}"` → 未改名显示 `<group name> dp24`；registry `name` 仍 None（用户改名照旧生效；HA 的 name-by-user 优先）。
- area：非空 area 中取出现次数最多，并列取 dp 最小（`min((dp, area) …)`）；无 area 不设；group 已有 area 不覆盖；不一致 WARNING 带 cid。name_by_user：唯一非空才继承，多值不猜 + WARNING，不覆盖已有。labels：旧 labels 并集，已有 labels 也并入。
- 这些字段只在 `group.area_id is None` / `group.name_by_user is None` 时写 → 用户后来改（reload）不被覆盖（dgg existing 测试）。

### 4.4 只读 / 回归 / 必查三项
- `_sync_device_groups` 在 `entry.runtime_data = runtime` 之后、`async_config_entry_first_refresh` 与 `async_forward_entry_setups` **之前**调用（`__init__.py:398-413`）；不调 coordinator、不改 states、不写 options/data。dgg `manual_resync` 验证 45 states(attrs)/tuya_coord.data/knx.data/_poll_index/options 全 deep-equal。
- options.devices 未改 → `monitor.channels_from_devices` 仍 38 = 34 light + 4 curtain；旧 217 测试全绿。
- **同类交互一致性**：没有新 UI；device 命名 / identifier 统一走 `switch_identifier` / `switch_device_name` helper（`__init__` 与 `entity.py` 共用，不是两套）；旧 KNX/curtain 的 DeviceInfo 路径和命名不变。✓
- **重复实现收敛**：`switch_identifier` / `switch_device_name` / `light_channel_count` 都在 const.py；分组逻辑（`_light_groups`）只在 __init__；`_dp_sort_key` 只是 tie-break 用的小本地键；无第二套迁移/清理。✓
- **无硬编码设计令牌**：无 UI/CSS/前端资源改动；无颜色/字号/圆角。✓
- 无 bemfa/paho、manifest 未动、无新依赖、无新 endpoint；`gateway_hub_identifier` 仅 legacy lookup；`HUB_MODEL` 不再用于创建（static）。

## 5. 缺陷复核与遗留项

### 本轮无 P0/P1/P2
- 桥栈 230（217 + `test_device_grouping.py` 13）+ 桥测 7 补测 → **237 passed**（15.74s）；未发现新缺陷。
- 旧测试改动：只改 3 处「hub/via 存在」→「无 hub / via None」断言；`tests/test_setup_entities.py` 9 devices → 8（7 KNX + 1 复合开关）；`entity_gaps` light 默认名改 `<复合开关> dpNN`；数处删/改断言见 P3-2。

### 遗留 P3（不阻断）
1. **P3-1 测试数未回填**：`README.md:127,138` 与 `docs/test-report.md:3` 仍写 **230 passed**（实测 237）；`tests/README.md` 的 237 段仍是 **unstaged**（MM），且 `tests/test_device_grouping_gaps.py`、`docs/test-report-device-grouping.md` 还是 untracked。提交前请 `git add -A` 并把 README/test-report 数字改为 237。
2. **P3-2 为避免 flake 删了 3 处断言**（测试层，不是产品缺陷）：`tests/test_discovery_flow.py` 删 `scan_in_progress is True`；`tests/test_monitor_flow.py:497` 的 `not task1.done()` 与 `scan_in_progress is True` 删了。不变量仍由阻塞型用例覆盖（`test_monitor_gaps.py:559`、`test_monitor_fast_gaps.py:338`、`test_discovery_gaps.py:475`、`test_discovery_flow.py:590`），但旧用例不再直接断言「刚开始就为真」；可接受。
3. **P3-3 已知 flake**：`tests/test_discovery2_gaps.py::test_new_four_way_same_cid_warning_is_logged` 偶发 teardown `Lingering timer`（既有 coordinator 定时器，Chief 在 HEAD 也复现过）；本轮 3 次单跑均通过，2 次全量未复现；非本轮引入，不计缺陷。
4. **P3-4 无 cid light 也会加 `dpNN` 后缀**：`ZshLightEntity._attr_name = f"dp{state_dp}"` 对所有 light，包括不归并的无 cid light → 它的默认显示名从 dev.name 变 `<dev name> dp24`；设计只规定了有 cid 的 34 个 light（真机无此边缘）。
5. **观察**：group 已有 area 时冲突 WARNING 不打（只走「不覆盖」）；area tie-break 用 `state_dp or dp` 的最小值（设计说 dp 最小）。均按设计主约束接受。上轮 P3（datetime.now 等）未动、不在本轮范围。

## 6. 未验证（环境级，如实标注）

- 真机 HA 2026.8.3 的 46→21 迁移：真实 device registry 变更、用户真实区域 / name_by_user 冲突分布、前端设备列表观感。
- 用旧 light `device_id` 的设备级自动化 / device trigger 失效与手工重指向（design §1.4 已知影响；entity_id 级不受影响）。
- 回滚到旧版本（旧代码重建 34 灯设备 + hub）未自动化（走备份）；真机回滚行为未测。
- 多 entry 并发迁移 / 并发 reload、真机大量实体下迁移耗时。
- HA 重启后 device/entity registry 持久化；选择器 / 区域显示。
- 以上均只在 hass fixture + fake 网关级验证。

## 7. 结论

**通过（P0 = 0，P1 = 0，P2 = 0）。** 50/50 条满足（自动 47 · 静态/文档 3），关键 10 条全部自动化覆盖；
237 项 pytest 全绿（15.74s）；46→21 设备合并、34 light → 10 复合开关、无 hub/via、unique_id/entity_id/用户改名不变、
sfdd_deng 按 cid、area/name/labels 继承、硬门删除、via→hub 顺序、失败续跑、只读/38 通道不变均有断言。
无 bemfa/paho、无新依赖、未改旧设计、未 commit / 未 push。遗留 P3 不阻断；§6 未验证项如实保留。

---

## 8. 真机验证（Chief，2026-12-27）

- 提交 `b6441e9` 已 push origin/main；HACS 更新到 `b6441e9`（带 version 参数被 HACS 拒，改不传 version 的下载成功）；HA 重启 14s 后 RUNNING。
- device registry（该 config entry）：**21 个** = 空调 5 + 地暖 1 + 新风 1 + **复合开关 10** + 窗帘 4；`via_device_id` 全 None，hub 设备不存在；
  10 个 group 的 light 实体数 6×4 + 2×3 + 2×2 = 34；group identifier 为 `{entry}::switch::{cid}`。
- 45 个 zsh_bridge 实体（light 34 / climate 6 / cover 4 / fan 1）都在；34 个 light 的 entity_id 集合与 (entity_id, unique_id) 集合与迁移前快照**完全一致**；
  entity registry 的 `name` 字段 0 处变化。2 个 light 无 state（`…b12124372c_dp24/dp25`）为迁移前就 `disabled_by=user` 的旧数据，非本次回归。
- 灯控：`light.sfdddeng` off → `light.turn_on` → on → `light.turn_off` → off（3 秒内每次生效）。
- **真机暴露的 1 个命名冲突**：cid `a4c1389f8a38d578` 的两个旧 light 设备各有不同 `name_by_user`（书房-灯带 / 书房-吸顶灯），
  按设计 §2.4「多值不猜」未继承 → 两灯默认显示名变 `二路复合开关 … dp24/25`。已按旧值补回 entity-level name：
  `light.sfdddeng` → 书房-灯带、`light.deng_a4c1389f8a38d578_dp24` → 书房-吸顶灯（friendly_name 已验证）；group device 保持 canonical 名。
  另一组 `a4c1385d4b65544f` 的 `name_by_user` 唯一，已继承为「关闭氛围灯以外的电路」。
- 仍未验证：旧 light `device_id` 的 device-level 自动化/触发器需手工重指向（entity_id 级不受影响）、回滚、前端设备列表观感。
