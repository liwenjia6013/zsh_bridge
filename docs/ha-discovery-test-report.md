# HA 集成 · 扫描网关 Zigbee 设备并批量添加灯 · 阶段 3 测试报告

> 2026-12-22 · 桥测（测试）· 契约 `docs/ha-discovery.md`（598 行 / 59 条 S-01…S-59）
> 环境：`/tmp/ha_test_venv`（Python 3.14.2 · homeassistant 2026.8.3 ·
> pytest-homeassistant-custom-component 0.13.357 · pytest 9.0.3）。

## 1. 结论

- 桥栈基线（原 99 项）：**99 passed in 3.37s**。
- 桥测独立补测：新增 **`tests_ha/test_discovery_gaps.py` 18 项** → **117 passed in 9.63s**（0 failed）。
- 旧 standalone `tests/`：**Ran 153 tests in 63.432s — OK**（无回归）。
- 59 条验收全部归类：**自动化 57 · 静态/代码审 2（S-37、S-59）· 未验证 0**。
- **未发现新缺陷**（P0 0 / P1 0 / P2 0）；2 条观察见 §5，不阻断。
- 只新增 `tests_ha/test_discovery_gaps.py`、更新 `tests_ha/README.md` 与本文档；
  **未改产品代码**，未 commit / push。

## 2. 复现命令与实测输出

```bash
cd /Users/liaobuqi/project/zsh_bridge

# 全量 tests_ha（桥栈 99 + 桥测新增 18 = 117 项）
/tmp/ha_test_venv/bin/python -m pytest -q tests_ha
# 117 passed in 9.63s

# 只跑桥测新增文件
/tmp/ha_test_venv/bin/python -m pytest -q tests_ha/test_discovery_gaps.py
# 18 passed in 6.73s

# 旧 standalone unittest 套件
.venv/bin/python -m unittest discover -s tests
# Ran 153 tests in 63.432s
# OK
```

静态核对：`grep -c '^- \[ \] \*\*S-' docs/ha-discovery.md` → `59`；
`discovery.py` 无 `query_knx / control_knx / load_modules / set_dp / paho / bemfa`；
`manifest.requirements == ["tinytuya==1.22.0"]`。

## 3. 桥栈 15 项扫描测试的质量评估

- **扎实的部分**：用真实 HA 2026.8.3 `hass` fixture + OptionsFlow（`async_show_progress` →
  `scan_result` → `scan_select` → `CREATE_ENTRY` → reload），不是只测纯函数；
  Tuya 边界 fake 只替换 `online_nodes_detailed / scan_status`，不改 HA 内核；
  真机数据 15/16/26/25/1 全量流程、重试 sleep 断言、3 次失败 partial/error、
  已添加 state_dp 之外的大多数流程、stale/invalid/no_selection、取消 flag 复位都有真断言。
- **缺口**（已由 §4 的新增 18 项补上）：
  - 未断言菜单/进度/状态 title、description 文案与 zh/en/strings 三处翻译占位符一致；
  - 未测 scan_result → init / 重新扫描、scan_empty → init / scan 等导航；
  - 未断言 25 个 channels options 的完整排序与 `select_all` 默认 False；
  - 未直接断言 ignored/failed 列表、7 面板逐条通道、deadline == start+60 与预算不足不补读；
  - 未测值 None/0/字符串的通道识别、is_added 的 state_dp 命中 / 任意 type；
  - 未测 partial 后真正「勾选补查候选 → 保存 → 新 light 可控」；
  - 未测新 light 首屏 unknown → 下一次 Tuya poll 出状态；
  - 未测同一 entry 两个真实 Options flow 的 stale、重复提交、aid 与已有大小写冲突、
    同 cid 多 aid warning、扫描前后 coordinator state 深比较；
  - `test_aid_name_generation_conflicts_and_fallbacks` 有一句 `... or True` 是恒真断言
    （第 512 行），对大小写冲突没有真正断言（桥测在新增用例中已真断言）。
- 这些是**测试缺陷**而不是产品缺陷；新增 18 项均通过，未发现产品侧新问题。

## 4. 新增 18 项（`tests_ha/test_discovery_gaps.py`）

| 用例 | 对应验收 / 缺口 |
|---|---|
| `test_discovery_contract_static` | S-31/S-58：discovery.py 无 KNX 调用/set_dp/paho/bemfa，manifest 依赖、59 条计数、无 CSS/令牌 |
| `test_scan_translation_contract` | S-01/S-02/S-07/S-08–S-11/S-57：zh↔en↔strings key/占位符一致、title/description/data/error 文案 |
| `test_scan_translations_load_runtime` | S-57：HA 运行期加载 zh-Hans options 含扫描文案 |
| `test_scan_menu_navigation_rescan_and_init` | S-13：scan_result→init / init→scan / scan_result→scan 重新扫描；scan_empty→init/scan |
| `test_scan_select_options_sorted_and_select_all_default` | S-04/S-05：25 选项全排序、value/label 格式、select_all 默认 False |
| `test_real_data_scan_outcome_details` | S-16/S-17/S-25/S-26/S-27/S-29：真机 15/16/26/25/1、failed 4 个 cid、ignored 4 ac、7 面板 d7b 24/25/26、deadline=start+60、补读 4 个 cid |
| `test_channel_detection_by_keys_only_and_sorted` | S-24：None/0/"false" 的 dp 键仍算；非继电器、排序 (cid,int(dp)) |
| `test_is_added_uses_dp_or_state_dp_any_type` | S-28：state_dp 命中、任意 type、int dp、split_channels 的 added 字段 |
| `test_deadline_budget_blocks_missing_cid_retry` | S-21/S-22/S-23：剩余预算 2s < 4s 不补读；扫描超时保留；timed_out |
| `test_aid_sha1_long_cid_exact_and_long_name` | S-34/S-35：sha1 长 cid 精确兜底、冲突 `_2`、≤64 名、长 cid 缩 8 位 |
| `test_partial_scan_adds_configured_candidate_controls_light` | S-20/S-40/S-41/S-42/S-46：subdev 全失败用补查候选保存；旧 8 unique_id 不变；DeviceInfo/via_device；light turn_on/off 写 dp24；同 cid warning |
| `test_new_light_unknown_then_poll_populates` | S-45：新 light 首屏 unknown → 下一轮 Tuya refresh 出状态 |
| `test_scan_flag_per_entry_and_reset_after_error` | S-47/S-12：不同 entry flag 独立；busy 不再开扫描；error 后复位 |
| `test_select_all_stale_refresh_and_reconfirm` | S-49/S-52：select_all 后发生 stale → 24 选项刷新、再选可保存 |
| `test_duplicate_submit_rejected_and_no_second_write` | S-53：同 flow 再提交被拒（UnknownFlow）、options 不多写 |
| `test_aid_conflict_with_existing_uppercase_aid_in_flow` | S-32/S-33：已有 aid 大小写冲突 → `light_…_24_2`、aid 全局唯一 |
| `test_scan_read_only_coordinator_state_unchanged` | S-30/S-44：扫描前后 coordinator `_state`/`_poll_index`/last_update_success/options/data 深比较不变 |
| `test_two_real_options_flows_second_gets_stale` | S-54/S-55：真的开两个 Options flow 各扫一次，A 先提交，B 拿 stale_selection 不写；aid/(cid,dp) 无重复 |

## 5. 59 条验收覆盖统计

| 组 | 总数 | 自动化 | 静态/代码审 | 未验证 |
|---|---:|---:|---:|---:|
| A 入口、流程与文案（S-01–S-15） | 15 | 15 | 0 | 0 |
| B 扫描数据规则（S-16–S-31） | 16 | 16 | 0 | 0 |
| C 添加 / aid / name / 持久化（S-32–S-46） | 15 | 14 | 1 | 0 |
| D 重复 / 并发 / 错误（S-47–S-59） | 13 | 12 | 1 | 0 |
| **合计** | **59** | **57** | **2** | **0** |

- **静态/代码审 2**：S-37（经 `validators.normalize_device` 校验的调用链是代码审，无「校验失败
  → invalid_selection」的专门用例）、S-59（文档口径更新，静态）。
- **自动化 57**：包含原有 15 项 + 新增 18 项 + 以前 84 项中仍有效的断言。工具同步：
  `test_options_flow.py` 的 init 菜单断言已包含 `scan`（桥栈改 1 行）。
- **关键 12 条**：S-01、S-02、S-18、S-19、S-21、S-25、S-28、S-32、S-38、S-39、S-49、S-52
  —— 全部自动化覆盖（S-39 另含代码审：不自己调 async_reload、不挂 update listener）。
- 逐条映射补充：
  - S-16/S-17/S-19/S-20/S-25/S-26/S-27/S-29 → `test_real_data_scan_outcome_details` + 原
    discovery 流程测试 + 新增 partial add；
  - S-18 → 原 `test_scan_retries_subdev_three_times_with_sleep`（attempts=3、sleeps [1.5,1.5]）；
  - S-21/S-22/S-23 → 原 `test_scan_missing_dps_retried_once`、`test_scan_dps_read_failure_and_timeout_issues`
    与新增 `test_deadline_budget_blocks_missing_cid_retry`；
  - S-30/S-44 → 原 `test_scan_is_read_only_no_knx_no_set_dp` 与新增状态深比较验证；
  - S-56 → 原主流程 rescan 26/26 `scan_all_added`；
  - S-57 → 新增翻译三文件一致 + 运行期加载；
  - S-58 → 新增静态 + 旧 `test_contract_static.py`；
  - S-59 → 静态审（`docs/ha-discovery.md` 59 条计数通过；ha-design 未改）。

**未验证环境级项（不属 59 条缺口，继承设计 §8）**
- 真实 HA 前端的 progress 对话框观感 / 60 秒计时刷新 / 25 个 LIST 选项滚动体验；
- 真实网关 subdev_query / status 的返回形状与耗时、真实 6668 并发（扫描持 `_io_lock` 时
  20s 轮询推迟最多约 60s 的真实表现）；
- Docker HA 到网关 80/6668 网络、HACS 安装、hassfest/HACS action；
- 真实多窗口竞态（本报告用两个真实 Options flow 在 HA 内核测试里覆盖了 stale 逻辑；
  浏览器真实并发仍属环境级未验证）。

## 6. 观察（非缺陷，不阻断）

1. `channels` 的 `SelectSelector` 设了 `custom_value=True`（桥栈已披露）——为了能让非法值
   进入 handler 触发 `errors.invalid_selection`（HA SelectSelector 没有 per-option disabled）。
   后果是 UI 多一个可输入自定义值的入口；options 仍只列 25 个 addable。
2. stale_selection 刷新后若**再次勾「全选」**，`chosen` 仍取扫描快照 `outcome.addable`（含已
   被别的窗口添加的通道）→ 再次 `stale_selection`；从刷新后的 channels 里重选可以成功保存
   （已由 `test_select_all_stale_refresh_and_reconfirm` 验证）。符合 §4.6「select_all → chosen
   = outcome.addable 的全部」的字面；提示可从「重新扫描」或手选继续。
3. `test_aid_name_generation_conflicts_and_fallbacks` 的原 `or True` 恒真断言已由新增
   `test_aid_sha1_long_cid_exact_and_long_name` 的严格断言补上（非产品缺陷）。

## 7. 改动文件

- 新增 `tests_ha/test_discovery_gaps.py`（18 项）
- 修改 `tests_ha/README.md`（补测段）
- 新增 `docs/ha-discovery-test-report.md`（本文件）

未修改 `custom_components/`（产品代码）、`docs/ha-discovery.md`、旧 `zsh_bridge/`、`config/`；
未 commit / push。
