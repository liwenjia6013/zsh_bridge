# zsh_bridge HA 集成 · loadModules 补全扫描（8 灯 + 4 帘电机）· 阶段 3 测试报告

> 2026-12-22 · 桥测（测试）· 契约 `docs/design-scan2.md`（523 行 / 54 条 T-01…T-54，关键 12 条）
> 基线：桥栈实现 + 自测 `tests/test_discovery2_flow.py`（15 项），全量 132 passed。
> 环境：`/tmp/ha_test_venv`（Python 3.14.2 · homeassistant 2026.8.3 ·
> pytest-homeassistant-custom-component 0.13.357 · pytest 9.0.3 · tinytuya==1.22.0）。
> 测试全部用 fake/stub（`tests/fakes.py` 的 FakeGateway/FakeTuya + 本地假时钟）；不连真网关。
> 桥测只改 `tests/` 与报告文档，未改产品代码，未 commit / push。

---

## 1. 结论

- 桥栈基线复跑：`/tmp/ha_test_venv/bin/python -m pytest -q tests` → **132 passed in 9.87s**。
- 桥测新增 **17 项**：`tests/test_discovery2_gaps.py`。补测后全量 → **1 failed, 148 passed in 10.38s**
  （总数 149 = 原 132 + 新增 17）。
- 新增 17 项中 **16 通过 / 1 失败**。失败的 1 项是**新发现的产品缺陷（P2）**，已原样留证：
  **T-19 — 60 秒预算到点后仍发起新的 cid 读取**（`scan_status` 在 deadline 之后被调用）。
- 54 条均有测试断言覆盖：自动化 52（51 通过 + 1 失败留证 T-19）· 静态 2（T-53/T-54）· 未验证 0。
- **缺陷汇总：P0 0 / P1 0 / P2 1（T-19）**；修后复验 **149 passed**（T-19 已修）。
- 结论：**阶段 3 测试发现 1 个 P2 缺陷，需桥栈修复后复跑转绿**（其余扫描/curtain 行为通过）。
- 未覆盖（环境级）见 §6。

---

## 2. 可复现命令与实测输出

```bash
cd /Users/liaobuqi/project/zsh_bridge

# 基线（桥栈 132 项；补测前）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 132 passed in 9.87s

# 桥测新增 17 项（单独跑；1 失败是 T-19 缺陷留证）
/tmp/ha_test_venv/bin/python -m pytest -q tests/test_discovery2_gaps.py
# 1 failed, 16 passed in 0.59s

# 全量（132 + 17 = 149）
/tmp/ha_test_venv/bin/python -m pytest -q tests
# 1 failed, 148 passed in 10.38s

# 复现失败用例（T-19）
/tmp/ha_test_venv/bin/python -m pytest -q \
  tests/test_discovery2_gaps.py::test_deadline_exhausted_stops_new_source_attempts

# 契约计数
grep -c '^- \[ \] \*\*T-' docs/design-scan2.md   # 54
grep -c '^- \[ \] \*\*S-' docs/design-discovery.md # 59
```

失败输出（原样）：

```
FAILED tests/test_discovery2_gaps.py::test_deadline_exhausted_stops_new_source_attempts
E       AssertionError: [{'cids': ['cidX'], 'deadline': 160.0}]
E       assert [{'cids': ['c...line': 160.0}] == []
```

失败用例的建立（假时钟 `time.monotonic` + 可控 `asyncio.sleep`，非真实计时）：

- t=100 起扫，deadline=160；
- `load_modules_detailed()` 3 次失败，每次 18s（按 6s timeout 的最坏路径量级），+ 2×1.5s 重试 sleep
  → t=157，`load_attempts=3`（仍在预算内）；
- `online_nodes_detailed()` 第 1 次从 t=157 开始、18s 后 t=175 > deadline，`subdev_attempts=1`；
- 随后 `tuya.scan_status(cids, deadline=160.0)` **仍被调用** → `scan_status_calls ==
  [{'cids': ['cidX'], 'deadline': 160.0}]`（应为空）。

---

## 3. 本轮新增测试（17 项，`tests/test_discovery2_gaps.py`）

| 测试函数 | 主要覆盖（T 条） |
|---|---|
| `test_zigbee_filter_and_cid_regex_edge_cases` | T-03/T-04：product_type 大小写、标准KNX 即使 pType=1 也排除、pType 缺 product_type 兜底、cid 大小写/空白/边界 |
| `test_zigbee_type_distribution_6_4_2_4` | T-01/T-09：21 条 → 14 Zigbee；类型分布 6 四路/2 三路/2 二路/4 开合帘；分类 light 10/curtain 4 |
| `test_real2_outcome_union_candidates_and_labels` | T-06/T-10/T-30/T-32/T-33：真机 18 cid 并集、不在 online 的 3 个 cid、34 light + 4 curtain / addable 12 / added 26、排序、38 个去重 label、无 `zg_`/KNX 字样 |
| `test_scan_uses_load_modules_detailed_not_legacy` | T-02：只调 `load_modules_detailed()`，不调 `load_modules()`（桩调用即抛） |
| `test_load_modules_parse_failure_is_retried_with_sleep` | T-14/T-20：解析失败 ok=False 也 3 次重试、2 次 1.5s sleep、load_error 含「无法识别」 |
| `test_load_modules_ok_with_zero_zigbee_is_not_failure` | T-20：ok=True 但 0 Zigbee 不算失败，旧 dp24–27 兜底，不出 loadModules 失败 issue |
| `test_deadline_exhausted_stops_new_source_attempts` | **T-19（失败留证）**：预算过 60s 后仍调 scan_status |
| `test_curtain_never_emits_light_and_relay_ignores_dp1` | T-25：帘只出 1 条 curtain（不出 light 24/25）；复合开关的 dp1 不参与 |
| `test_curtain_missing_dps_goes_failed_not_candidate` | T-23/T-26：帘读不到 dps → failed `dps 读取失败`，不产候选、不入 curtain_no_dp1 |
| `test_curtain_aid_case_insensitive_conflicts_and_exhaustive_names` | T-39/T-40：curtain aid 大小写不敏感 `_2`/`_3`；12 个默认 name 全不同、≤64 |
| `test_scan_select_invalid_normalized_device_is_not_written` | T-45：`normalize_device` 报问题 → errors.base=invalid_selection，options.devices 不变 |
| `test_new_four_way_same_cid_warning_is_logged` | T-46：新四路同 cid 选 2 通道 → warning `同一 cid 已被 2 个 aid 使用` + cid |
| `test_added_list_26_lines_and_scanned_curtain_entities` | T-35/T-44：added_list 26 行；4 个 cover 的 unique_id / DeviceInfo / via_device / device_class / OPEN+CLOSE+STOP / 无 position；open/close/stop 控制与 stop 保状态 |
| `test_after_all_added_rescan_counts_and_no_duplicates` | T-49/T-50/T-41：45 台（34 light + 4 curtain 无重复 aid 与 (cid,dp)）；重扫 scan_all_added；summarize light_added 34 / curtain_added 4 / addable 0 |
| `test_load_modules_fail_with_33_devices_no_curtain_and_all_added` | T-16/T-24：loadModules 全失败 + 33 台 → scan_all_added、curtain_total=0、已有 33 不变、菜单 scan/init |
| `test_scan2_translations_placeholders_and_menu_text` | T-51/T-52：三份翻译 scan2 占位符一致（load_zigbee/light_*/curtain_*/…）、菜单文案 `选择要添加的灯 / 窗帘…`、en 同义 |
| `test_scan2_contract_static_and_doc_link` | T-54/T-53：54 条 T 与 59 条 S 计数；旧文仅 1 行 Chief 要求的 design-scan2 链接；manifest 仅 tinytuya==1.22.0；discovery.py 无 query_knx/control_knx/set_dp/paho/bemfa |

设计断言质量评估（桥栈 15 项）：

- 优点：真实 HA flow / options flow / entity+device registry / coordinator 级断言，只 mock 网关与 Tuya
  边界；真机数字（33→45、12 候选、8 light + 4 curtain）和 retry/partial/error 分支覆盖较扎实。
- 缺口（由本轮 17 项补上）：T-02 未断言「只用 detailed、不用 legacy load_modules」；T-06/T-09 未逐项核对
  并集与类型分布；T-16 未显式断言「无 curtain」；T-19 只验证 sleep 序列，未验证「到点后不再发起」；
  T-39 未测 `_3`；T-44 只数 entity 数量，未验 cover 的 DeviceInfo/features/控制；T-45/T-46/T-35 未测；
  T-51/T-52 新占位符集合未逐项核对。以上均已补为断言。

---

## 4. 缺陷列表（原样留证 → 待桥栈修）

### P2 · T-19 — 60 秒预算到点后仍发起新的 cid 读取（`scan_status` 被调用）

- **验收条**：T-19「总预算仍 60 秒（从 scan 起点 monotonic 起算，含两个源的 retry/sleep）；
  **到点后不再发起新尝试 / 新 cid 读取**；未读 cid 记 `扫描超时`。」
- **复现**：
  ```bash
  /tmp/ha_test_venv/bin/python -m pytest -q \
    tests/test_discovery2_gaps.py::test_deadline_exhausted_stops_new_source_attempts
  ```
  假时钟：loadModules 3 次失败（每次 18s）+ 2×1.5s sleep → t=157；subdev 第 1 次从 t=157 起、18s 后
  t=175；此时 `time.monotonic() > deadline=160.0`，代码仍调用
  `tuya.scan_status(cids, deadline=160.0)`。
- **实际**：`tuya.scan_status_calls == [{'cids': ['cidX'], 'deadline': 160.0}]`。
  **期望**：`== []`（到点后不应再读 cid）。
- **原因（代码定位）**：`custom_components/zsh_bridge/discovery.py` 的 `async_scan` 只在
  retry sleep 前和「缺 cid 补读」前检查 `deadline`；两个源的重试循环入口、以及调用
  `tuya.scan_status(...)` 之前没有 `time.monotonic() >= deadline` 的 guard。
  `TuyaLocal.scan_status` 也会在逐 cid 的 deadline 检查之前先 `_make()` 建 6668 会话。
- **影响**：只在源请求很慢（接近 timeout 上限）时触发；会越过 60s 预算、在预算外新开 Tuya 会话
  （可能推迟 20s 轮询），且未读 cid 不会按「扫描超时」出 issue（走 `dps 读取失败`）。无数据损坏。
- **建议**：两个 `for attempt in range(...)` 入口与 `tuya.scan_status(...)` 调用前加
  `if time.monotonic() >= deadline: break`（并把剩余 cids 记 `扫描超时`）；`scan_status` 在 `_make()` 前先
  检查 deadline。另：deadline 路径下 `load_attempts/subdev_attempts` 可能 <3，但 `_scan_issues` /
  `_scan_source_error` 仍硬编码「已重试 3 次」，建议改用实际 attempts（附带观察，未单列测试）。
- **状态**：已修（桥栈补 deadline guard + attempts 文案后复验 149 passed；该失败用例已转绿）。

---

## 5. 54 条 T 覆盖归类

统计：**54/54 已归类 → 自动化断言 52（51 通过 + 1 失败 = T-19）· 静态断言 2（T-53、T-54）· 未验证 0**。
关键 12 条（T-03、T-04、T-07、T-08、T-14、T-15、T-17、T-25、T-30、T-38、T-41、T-43）全部自动化通过。

> 表中 `d2_` = `tests/test_discovery2_flow.py`（桥栈），`g2_` = `tests/test_discovery2_gaps.py`（桥测新增），
> 其余为 `tests/test_discovery_flow.py` / `tests/test_discovery_gaps.py` 等既有文件中的测试函数。

| 条 | 主要证据 | 结果 |
|---|---|---|
| T-01 | `test_gateway_load_modules_fields_and_helpers`；`g2 test_zigbee_type_distribution_6_4_2_4` | 通过 |
| T-02 | `g2 test_scan_uses_load_modules_detailed_not_legacy` | 通过 |
| T-03 | `test_gateway_load_modules_fields_and_helpers`；`g2 test_zigbee_filter_and_cid_regex_edge_cases` | 通过 |
| T-04 | 同上（cid 大小写/空白/16 hex 末尾） | 通过 |
| T-05 | `test_unparsed_zigbee_cid_is_ignored_with_issue` | 通过 |
| T-06 | `g2 test_real2_outcome_union_candidates_and_labels` | 通过 |
| T-07 | `test_real2_scan_counts_select_all_add_to_45` | 通过 |
| T-08 | 同上；`g2 test_curtain_never_emits_light_and_relay_ignores_dp1` | 通过 |
| T-09 | `g2 test_zigbee_type_distribution_6_4_2_4` | 通过 |
| T-10 | `g2 test_real2_outcome_union_candidates_and_labels`（无 `zg_`/knx 字样） | 通过 |
| T-11 | `test_scan_is_read_only_no_knx_no_set_dp`；`test_contract_static` | 通过 |
| T-12 | 同上；`test_scan_read_only_coordinator_state_unchanged` | 通过 |
| T-13 | `test_scan_reuses_knx_io_lock` | 通过 |
| T-14 | `d2 test_load_modules_retry_three_times` | 通过 |
| T-15 | `d2 test_load_modules_all_fail_partial_scan_result`；`g2 test_load_modules_parse_failure_is_retried_with_sleep` | 通过 |
| T-16 | `g2 test_load_modules_fail_with_33_devices_no_curtain_and_all_added` | 通过 |
| T-17 | `d2 test_subdev_fail_but_load_modules_gives_12` | 通过 |
| T-18 | `d2 test_both_sources_fail_no_candidate_goes_scan_error` | 通过 |
| T-19 | `g2 test_deadline_exhausted_stops_new_source_attempts` | **失败（P2 缺陷）** |
| T-20 | `g2 test_load_modules_parse_failure_is_retried_with_sleep`；`g2 test_load_modules_ok_with_zero_zigbee_is_not_failure` | 通过 |
| T-21 | `test_real2_scan_counts_…`；`d2 test_both_sources_fail_…`；`test_scan_empty_when_no_relay_channels` | 通过 |
| T-22 | `d2 test_load_modules_fail_with_all_added_is_scan_all_added` | 通过 |
| T-23 | `test_scan_dps_read_failure_and_timeout_issues`；`g2 test_curtain_missing_dps_goes_failed_not_candidate` | 通过 |
| T-24 | `g2 test_load_modules_fail_with_33_devices_no_curtain_and_all_added`；`test_scan_subdev_all_fail_no_candidate_goes_error`（menu） | 通过 |
| T-25 | `g2 test_curtain_never_emits_light_and_relay_ignores_dp1` | 通过 |
| T-26 | `d2 test_curtain_missing_dp1_is_issue_not_candidate`；`g2 test_curtain_missing_dps_goes_failed_not_candidate` | 通过 |
| T-27 | `d2 test_unknown_type_falls_back_to_light_dp24_27` | 通过 |
| T-28 | `test_channel_detection_by_keys_only_and_sorted` | 通过 |
| T-29 | `d2 test_curtain_is_added_uses_cid_and_type` | 通过 |
| T-30 | `test_real2_scan_counts_select_all_add_to_45`；`g2 test_real2_outcome_union_candidates_and_labels` | 通过 |
| T-31 | `test_real2_scan_counts_select_all_add_to_45`（12 options） | 通过 |
| T-32 | 同上；`g2 test_real2_outcome_union_candidates_and_labels` | 通过 |
| T-33 | 同上（light 前 curtain 后） | 通过 |
| T-34 | 同上（value=cid:dp） | 通过 |
| T-35 | `g2 test_added_list_26_lines_and_scanned_curtain_entities` | 通过 |
| T-36 | `d2 test_curtain_is_added_uses_cid_and_type` | 通过 |
| T-37 | `test_real2_scan_counts_select_all_add_to_45`（新 light 6 键 + type 前缀 name） | 通过 |
| T-38 | 同上（curtain 6 键 aid/name/type/cid/dp=1/state_dp=1） | 通过 |
| T-39 | `d2 test_curtain_aid_and_name_generation`；`g2 test_curtain_aid_case_insensitive_conflicts_and_exhaustive_names` | 通过 |
| T-40 | `g2 test_curtain_aid_case_insensitive_conflicts_and_exhaustive_names` | 通过 |
| T-41 | `test_real2_scan_counts_select_all_add_to_45`（33→45） | 通过 |
| T-42 | 同上（旧 33 deep-equal；poll/data 不变） | 通过 |
| T-43 | 同上（45 实体 = 6 climate + 1 fan + 34 light + 4 cover） | 通过 |
| T-44 | `g2 test_added_list_26_lines_and_scanned_curtain_entities`；`test_cover_curtain_and_attributes`；`test_cover_stop_keeps_last_state` | 通过 |
| T-45 | `g2 test_scan_select_invalid_normalized_device_is_not_written` | 通过 |
| T-46 | `g2 test_new_four_way_same_cid_warning_is_logged` | 通过 |
| T-47 | `test_real2_scan_counts_select_all_add_to_45`（select_all 12） | 通过 |
| T-48 | `d2 test_curtain_stale_selection_is_kind_aware`；旧 discovery 的 stale/no_selection/invalid 测试 | 通过 |
| T-49 | `g2 test_after_all_added_rescan_counts_and_no_duplicates` | 通过 |
| T-50 | `test_duplicate_submit_rejected_and_no_second_write`；`g2 test_after_all_added_…`（无重复） | 通过 |
| T-51 | `g2 test_scan2_translations_placeholders_and_menu_text` | 通过 |
| T-52 | 同上（文案/占位符/两源 error） | 通过 |
| T-53 | `test_contract_static`（无自定义 CSS/设计令牌，manifest 仅 tinytuya==1.22.0） | 静态通过 |
| T-54 | `g2 test_scan2_contract_static_and_doc_link` | 静态通过（见下方偏差） |

**T-54 偏差（授权例外，不计缺陷）**：`docs/design-discovery.md` 旧 59 条正文未改，仅按 Chief 在阶段 2
的指令在文首加了 1 行 `design-scan2.md` 增量链接（`git diff --cached -- docs/design-discovery.md`
只有这一行）。字面上 T-54 写「未被改」，此处按 Chief 指令视为已满足，报告如实记录。

---

## 6. 未覆盖 / 未验证（环境级，沿用设计 §7）

- 真实网关 `loadModules` 的字段形状/耗时（21 条、14 Zigbee 取自 Chief 实读，本轮没重跑真机）。
- 真实 60 秒计时（只用假时钟验证预算逻辑与一个缺陷；真机 3×1.5s retry 实际耗时未验）。
- `loadModules` 与 `queryKnx` / `controlKnx` 共用 `runtime.knx._io_lock` 的真机并发串行表现
  （仅断言同一把 lock 传进去；真机并发未验）。
- 真机 4 个开合帘电机的 `open/close/stop` 实际动作与首屏 ≤20s 出状态（只用 fake dps）。
- 真实 HA 2026.8.3 实例里 45 实体 / 12 个长 label 的 SelectSelector LIST / progress 前端观感。
- 6668 并发下 20s Tuya 轮询被 `_io_lock` 推迟的实际表现；Docker 网络、HACS/hassfest 校验。
- 真实 `subdev_query`/`status` 形状（沿用 fake）；真实浏览器多窗口 stale 竞态。

---

## 7. 改动文件（桥测侧）

- 新增 `tests/test_discovery2_gaps.py`（17 项）。
- 新增本报告 `docs/test-report-scan2.md`。
- 改 `tests/README.md`（追加桥测补测段）。
- 未改产品代码、未改 `docs/design-scan2.md`、未 commit / push。
