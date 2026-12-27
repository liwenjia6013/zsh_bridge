# zsh_bridge HA 集成 · 设备与网关一致：按物理模块合并 · 阶段 3 测试报告

> 2026-12-27 · 桥测（测试）· 契约 `docs/design-device-grouping.md`（377 行 / 50 条 U-01…U-50，关键 10 条）
> 基线：桥栈实现 + `tests/test_device_grouping.py`（13 项），全量 230 passed。
> 环境：`/tmp/ha_test_venv`（Python 3.14.11 临时重建后 · homeassistant 2026.8.3 ·
> pytest-homeassistant-custom-component 0.13.357 · pytest 9.0.3 · tinytuya==1.22.0）。
> 全部用 HA test fixture + fake 网关/Tuya；不连真网关。
> 桥测只改 `tests/` 与报告文档，未改产品代码，未 commit / push。

---

## 1. 结论

- 桥栈基线复跑：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **230 passed in 23.22s**。
- 桥测新增 **7 项**：`tests/test_device_grouping_gaps.py`。
- 补测后全量 → **237 passed in 18.83s**（230 + 7；另一次 46.56s，同一 237 全绿），**0 failed**。
- **缺陷：P0 0 / P1 0 / P2 0**（本轮未发现新缺陷）。
- 50 条 U 覆盖：**自动化 47 · 静态/文档 3（U-12 / U-28 / U-50）· 未验证 0**；
  关键 10 条（U-01、U-03、U-04、U-06、U-15、U-19、U-29、U-35、U-42、U-44）全部自动化通过。
- **已知背景 flake（非本轮引入，按 Chief 说明）**：
  `tests/test_discovery2_gaps.py::test_new_four_way_same_cid_warning_is_logged` 偶发 teardown
  `Lingering timer`（DataUpdateCoordinator.__wrap_handle_refresh_interval 未取消）。Chief 在改动前
  HEAD worktree 也复现（2/15），改后 3/15 → 属既有 flake。本轮 2 次全量未复现；不计新缺陷。
- 结论：**阶段 3 测试通过**（限本报告自动化范围；真机级未验证见 §6）。

---

## 2. 可复现命令与实测输出

```bash
cd /Users/liaobuqi/project/zsh_bridge

# 基线（桥栈 230 项）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 230 passed in 23.22s

# 桥测新增 7 项
/tmp/ha_test_venv/bin/python -m pytest -q tests/test_device_grouping_gaps.py
# 7 passed in 2.96s

# 全量（230 + 7 = 237）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 237 passed in 18.83s（另跑 46.56s 同 237 passed）

# 契约计数
grep -c '^- \[ \] \*\*U-' docs/design-device-grouping.md   # 50
```

---

## 3. 本轮新增测试（7 项，`tests/test_device_grouping_gaps.py`）

| 测试函数 | 覆盖（U 条）与要点 |
|---|---|
| `test_area_tie_break_by_smallest_dp_and_no_area_left_none` | U-42：同 cid 旧灯 area 2:2 并列时取 dp 最小的（两种情况：A 含 dp24 → A；B 含 dp24 → B）；无 area 的 group 保持 None；冲突 WARNING 带 cid |
| `test_existing_name_by_user_area_labels_are_not_overwritten` | U-42/43：group 已有 name_by_user 不被旧设备名覆盖；labels 并集；空 area 继承旧 area；用户之后改 area/name_by_user/labels → reload 不被覆盖 |
| `test_migration_preserves_entity_fields_knx_curtain_and_states` | U-04/22/25/26/27：light entity 的 name/area/labels/icon/aliases 原样（只 device_id 变）；KNX 与 curtain device 的 identifier/name/area/labels 不变、via=None；迁移后 45 个状态都在、改名实体的 friendly_name 是用户名 |
| `test_removal_hard_gate_and_via_cleared_before_hub` | U-30/31/34：spy `async_remove_device` 调用瞬间 device 上 entity 必须为空（含 disabled/hidden）；via 清理发生在 hub 删除之前；删后 21 设备、全 via=None |
| `test_midway_removal_failure_is_nonfatal_and_reload_resumes` | U-33/44：第一次 remove 抛 RuntimeError（已迁部分 entity）→ setup 仍 LOADED、ERROR 日志、45 实体 identity 不变、旧设备残留 >21；再次 reload 补完到 21、entity (id, unique_id) 集合不变 |
| `test_manual_resync_does_not_touch_states_or_coordinator` | U-45/11：21 状态下再直接调 `_sync_device_groups` → device id、entity↔device、45 个 hass.states（state+attrs）、tuya_coord.data、knx.data、`_poll_index`、options 全不变 |
| `test_grouping_static_contract_and_docs` | U-12/47/50：entity.py 无 `via_device=` / 无 `gateway_hub_identifier`；`HUB_MODEL` 不再用于 __init__；50/56/64/59/54 文档计数不变；manifest 仍只 `tinytuya==1.22.0` |

设计断言质量评估（桥栈 13 项）：

- 优点：真实 HA device/entity registry；46 旧 registry 种子（34 灯 + hub + 7 KNX + 4 curtain）的完整迁移路径；
  身份保留（unique_id / entity_id / 用户改名）、sfdd_deng 按 cid、无 cid standalone、单通道 group、disabled/hidden、
  foreign entity 不删、legacy 孤儿/共享/foreign、幂等 reload、area/name/labels、失败不阻断 setup、options/data 只读。
- 缺口（本轮 7 项补上）：area 并列按最小 dp 的平局规则与无 area；group 已有 name_by_user 不覆盖（只有 area 覆盖测试）；
  迁移后 entity 的 area/labels/icon/aliases 与 KNX/curtain area 保留、hass.states 存在与改名 friendly_name；
  「删设备时 device 上无 entity」硬门 spy 与 via 清理→删 hub 的顺序；迁移**中途**失败（而不是一上来就失败）的续跑；
  直接二次 `_sync_device_groups` 不动 states/coordinator/poll_index；静态无 hub 创建 / 文档计数。
- 桥栈 tests 数量从 217→230 是本轮新增 `test_device_grouping.py` 13；旧测试三处轻量适配（device 数 9→8 等）已看，
  未见产品行为放宽。另外 `test_monitor_fast_gaps` 3 处 flaky 的假时钟收尾按 Chief 说明补了 block/结果读取。

---

## 4. 缺陷 / 观察

**无缺陷（P0 0 / P1 0 / P2 0）。**

观察（非缺陷，按设计取舍记录）：
- 迁移 `_sync_device_groups_inner` 对「group 已有 area」直接跳过冲突 WARNING（只有 `group.area_id is None` 且
  冲突才 warning）；符合「group 已有 area 不覆盖」的主约束，属设计未强制的边界。
- 旧设备 `name_by_user` 多个不同值 → 不继承且 WARNING；唯一值继承。符合 U-43。
- 迁移只改 `entity_registry.device_id`；旧 light `device_id` 的 device-level 自动化会失效（设计 §1.4 已写明，**不是缺陷**）。
- 回滚到旧代码（重新生成 34 灯设备 + hub）未自动化验证：设计只说明 entity_id/unique_id 仍可对齐、建议走备份；
  本次只验证「失败不删有 entity 的旧设备，下次重载续跑」。
- 已知 flake 见 §1（既有，非本轮引入）。

---

## 5. 50 条 U 覆盖归类（U-01 … U-50）

统计：**50/50 → 自动化 47 · 静态/文档 3（U-12 / U-28 / U-50）· 未验证 0**；
关键 10 条全部自动化通过。
> `dg` = `tests/test_device_grouping.py`（桥栈）；`dgg` = `tests/test_device_grouping_gaps.py`（桥测新增）。

| 条 | 主要证据 | 结果 |
|---|---|---|
| U-01 | `dg test_fresh_install_directly_21_grouped_devices` | 通过 |
| U-02 | 同上 + `dg migration_from_46…`（无 hub identifier、via 全 None） | 通过 |
| U-03 | 同上（group identifier 仅 `entry::switch::cid`，无旧 per-aid light id） | 通过 |
| U-04 | `dg migration_from_46…`；`dgg migration_preserves_entity_fields…`（KNX/curtain area/labels） | 通过 |
| U-05 | `dg fresh`（6 四路/2 三路/2 二路、model/manufacturer/sw_version） | 通过 |
| U-06 | 同上（34 light 分 4/3/2，10 group） | 通过 |
| U-07 | `dg migration_from_46…`（旧 34 id 不在新设备；entity 全在 group） | 通过 |
| U-08 | `dg fresh`（无旧 registry 直接 21、无 hub） | 通过 |
| U-09 | 同上（45=6 climate+1 fan+34 light+4 cover） | 通过 |
| U-10 | `dg fresh`；`dg legacy_orphan…`（expected + 旧孤儿清理） | 通过 |
| U-11 | `dg idempotent_reload…`；`dgg manual_resync…` | 通过 |
| U-12 | `dgg test_grouping_static_contract_and_docs` | 静态通过 |
| U-13 | `dg fresh`（所有 device config_entry_id==entry） | 通过 |
| U-14 | `dg fresh`（load_modules_calls==0） | 通过 |
| U-15 | `dg migration_from_46…`（45 个 (entity_id,unique_id) 集合前后相等） | 通过 |
| U-16 | 同上（含 `light.wo_de_ming_zi` 的用户改名 entity_id） | 通过 |
| U-17 | 同上（45 entity set 相等） | 通过 |
| U-18 | 同上（sfdd `书房-灯带` name 保留） | 通过 |
| U-19 | `dg fresh`（默认 `<复合开关名> dp24`，同组不重名） | 通过 |
| U-20 | 同上（不把旧 dev.name 当默认显示名） | 通过 |
| U-21 | 同上（has_entity_name、registry.name 仍 None） | 通过 |
| U-22 | `dgg migration_preserves_entity_fields…`（area/labels/icon/aliases 不变） | 通过 |
| U-23 | `dg disabled_and_hidden_entities…` | 通过 |
| U-24 | `dg fresh/migration`（34 light 全在 10 group） | 通过 |
| U-25 | `dgg migration_preserves_entity_fields…`（45 hass.states 存在） | 通过 |
| U-26 | `dg fresh`；`dgg migration_preserves_entity_fields…`（用户名/默认名） | 通过 |
| U-27 | `dgg migration_preserves_entity_fields…`（KNX/curtain 身份/area 等） | 通过 |
| U-28 | 设计 §1.4 已写明 device-level 自动化影响；非自动改 device_id | 静态/文档 |
| U-29 | `dg migration_from_46…`（46→21；旧 34 light id + hub 消失） | 通过 |
| U-30 | `dgg removal_hard_gate…`（remove 调用瞬间 entity 为空） | 通过 |
| U-31 | 同上（via 清理在 hub remove 前） | 通过 |
| U-32 | `dg idempotent_reload…`（两次 reload 21/id 不变、无迁移 INFO） | 通过 |
| U-33 | `dg partial_state_resume…`；`dgg midway_removal_failure…` | 通过 |
| U-34 | `dg old_device_with_foreign_entity…`；`dgg removal_hard_gate…/midway…` | 通过 |
| U-35 | `dg sfdd_deng_grouped_by_cid…`（2 实体同组、unique_id/entity_id 原样） | 通过 |
| U-36 | 同上（按 cid 而非 aid 前缀） | 通过 |
| U-37 | `dg no_cid_light_stays_standalone…`（standalone、不在 group） | 通过 |
| U-38 | 同上（单通道 cid → `复合开关 <cid>` group） | 通过 |
| U-39 | `dg legacy_orphan_removed_but_shared_or_foreign_kept` | 通过 |
| U-40 | `dg grouping_leaves_options_data_and_channels_untouched` | 通过 |
| U-41 | 同上（38=34 light+4 curtain） | 通过 |
| U-42 | `dg area_name_labels…`；`dgg area_tie_break_smallest_dp…`（并列 dp、无 area） | 通过 |
| U-43 | `dg area_name_labels…`；`dgg existing_name_by_user_area_labels…` | 通过 |
| U-44 | `dg migration_failure_does_not_fail_setup…`；`dgg midway_removal_failure…` | 通过 |
| U-45 | `dgg manual_resync_does_not_touch_states_or_coordinator` | 通过 |
| U-46 | `dg migration_from_46…`（INFO）、`area…`（WARNING）、`migration_failure…`（exception） | 通过 |
| U-47 | `dg grouping_leaves_options…`（manifest）；`dgg static` | 通过 |
| U-48 | 全量回归（217→237 全绿；6 climate/1 fan/34 light/4 cover） | 通过 |
| U-49 | 全量 237 passed（旧 scan/monitor/discovery/options 用例均过） | 通过 |
| U-50 | `dgg static` 计数；本报告 §4/§6；旧文档未改 | 静态/文档 |

---

## 6. 未覆盖 / 未验证（环境级）

- 真机 HA 2026.8.3 执行迁移：46→21 的实际 device registry 变更、用户真实区域/改名冲突分布、前端设备列表观感。
- 用旧 light `device_id` 的设备级自动化/device trigger 失效与手工重指向（设计 §1.4 已知影响）。
- 回滚到旧版本（旧代码重新按 per-aid 建 34 灯设备 + hub）没有自动化验证（走备份）。
- 多 entry 同时迁移 / 并发 reload、真机大量实体下的迁移耗时。
- HA 重启后 device/entity registry 的持久化与选择器/区域显示。
- 以上只做 hass fixture + fake 网关级验证。

---

## 7. 改动文件（桥测侧）

- 新增 `tests/test_device_grouping_gaps.py`（7 项）。
- 新增本报告 `docs/test-report-device-grouping.md`。
- 改 `tests/README.md`（追加桥测补测段）。
- 未改产品代码、未改 `docs/design-device-grouping.md`、未 commit / push。
