# zsh_bridge HA 集成 · loadModules 补全扫描（8 灯 + 4 帘电机）· 最终验收报告

- 验收人：桥验（阶段 4 · 验收）
- 日期：2026-12-22
- 基线：`git bcdaea8`（未 commit / 未 push；工作区改动：custom_components 扫描扩展 + translations + README + tests + 文档）
- 契约：用户需求 + `docs/design-scan2.md` §9 的 54 条验收清单（T-01…T-54；A13 · B11 · C12 · D10 · E8）
- **结论：通过。P0 = 0，P1 = 0，P2 = 0。** 54 条全部满足（自动 52 · 静态/代码审 2：T-53、T-54）；环境级未验证见 §6。

## 0. 覆盖统计（54 条）

| 证据级别 | 条数 | 说明 |
|---|---:|---|
| 自动化断言（149 项 pytest / hass fixture） | 52 | 既有 117 + 桥栈 `test_discovery2_flow.py` 15 + 桥测 `test_discovery2_gaps.py` 17 |
| 静态 / 代码审 | 2 | T-53（合同静态）、T-54（文档：经 Chief 授权的 1 行链接例外） |
| 未验证（54 条范围内） | 0 | — |
| **不通过** | **0** | — |
| **合计** | **54** | |

关键 12 条：T-03、T-04、T-07、T-08、T-14、T-15、T-17、T-25、T-30、T-38、T-41、T-43 —— 全部自动化覆盖且通过。

## 1. 复核命令与实测输出

```text
$ /tmp/ha_test_venv/bin/python -m pytest -q tests
........................................................................ [ 48%]
........................................................................ [ 96%]
.....                                                                    [100%]
149 passed in 10.24s
EXIT=0

$ /tmp/ha_test_venv/bin/python -m pytest -q tests --collect-only | tail -1
149 tests collected in 0.08s

$ grep -c '^- \[ \] \*\*T-' docs/design-scan2.md
54

$ grep -rniE 'bemfa|paho|小爱|米家|巴法云|zhsh' custom_components/zsh_bridge hacs.json | wc -l
0

$ git diff --cached --check   # 无输出；git diff --check 同样无输出
$ git log --oneline -1
bcdaea8 zsh-bridge: 仓库整理 —— 删除旧 standalone，收敛 HA 集成与文档
$ git diff --cached --shortstat
15 files changed, 1701 insertions(+), 173 deletions(-)
# 另有 2 个未跟踪文件（桥测新增）：docs/test-report-scan2.md、tests/test_discovery2_gaps.py；tests/README.md 为 MM（部分 staging）。
```

桥验另做的核对（一次性脚本/读码，不入库）：
- 逐条按 54 个 T-ID 建表：脚本断言 ID 集合与 docs/design-scan2.md 完全一致（54 个，无缺无重）。
- 新测试数：`test_discovery2_flow.py` 15 + `test_discovery2_gaps.py` 17 = 32；117 + 32 = **149**。
- 读 diff：`gateway.py`（+5 字段）、`discovery.py`（loadModules 源/分类/candidates/summarize/deadline guard）、
  `config_flow.py`（占位符、kind-aware 选择/保存、error/attempts）、三份翻译、README、测试与设计/报告。
- 读 T-19 修复：`discovery.py:361-364`（load retry 入口）、`420-423`（subdev retry 入口）、`464-466`（scan_status 前）、
  `479-484`（补读前）均检查 deadline；`config_flow._attempts_suffix` 用实际 attempts，0 次→「预算用尽，未发起」。
- 确认 manifest/translation/hacs 未损；无 bemfa/paho；未改旧行为测试（修改的旧测试只是适配新占位符/新 candidate 形状）。

## 2. 用户需求逐项核对

| 用户要求 | 结果 | 证据 |
|---|---|---|
| 扫描源 = loadModules Zigbee ∪ subdev_query online ∪ 已配置 cid | 满足 | discovery.py:458 `cids = sorted(set(online) ∪ set(configured) ∪ set(zigbee))` → 真机 18 |
| 补上漏掉的 2 块四路面板 8 个灯通道 | 满足 | `a4c138af97774bfb`、`a4c1385d4b65544f` 不在 online，经 loadModules 进入 → 8 addable light |
| 4 个开合帘电机 → curtain→cover 候选 | 满足 | 4 个 cid 各 1 条 `kind=curtain, dp=1, state_dp=1`；全选后 4 个 cover 实体 |
| 候选带上网关类型/名字 | 满足 | `type_short_label`（ZA8_ 去掉）→ label/name：`四路复合开关 {cid} · dp24` / `开合帘电机 {cid}`；不猜房间、不带 `zg_` |
| 不改已有 33 台设备的 aid/名称/配置 | 满足 | `new_devices[:33] == before["devices"]` deep-equal；轮询参数/entry.data/其它 options 不变 |
| 只追加新候选 | 满足 | 全选 → 33→45；`select_all` 取 12 addable |
| 只扫网关已接入设备，不配网 | 满足 | 只调 load_modules_detailed / online_nodes_detailed / scan_status；不调 query_knx / control_knx / set_dp |
| 扫描只读直到用户确认 | 满足 | 扫描前后 entry.options/data、coordinator state/_poll_index 深比较不变；提交才 async_create_entry |
| 无 bemfa/paho、无新依赖 | 满足 | banned 词 0；manifest 仅 `tinytuya==1.22.0`；requirements 无改 |
| 旧包已删、不改旧包；不 commit/push | 满足 | HEAD 仍 bcdaea8；工作区未 commit |

## 3. 重点审阅

### 3.1 gateway / loadModules 字段
- `_module_attr` 以别名兜底（`type` / `moduleType` / `module_type`，`productType` / `product_type`，`pType` / `p_type`，`room_name` / `roomName`，`position`），缺失 → None。
- `_module_dict` 与原 3 字段并存；`_walk_module_rows` 的 str/int 分支也补齐 8 个 key 的 None 结构；21 条一条不丢（7 KNX + 14 Zigbee）。
- `load_modules_detailed()` 仍走原 `load_modules()` → post_api；未被改写坏（旧 gateway 行为测试仍过）。

### 3.2 discovery：三源合并、过滤、分类
- Zigbee 过滤：productType（upper）=="ZIGBEE" → True；非空非 ZIGBEE → False；缺 productType → pType=="1" 且 name 末尾 16hex。
- cid：`([0-9a-fA-F]{16})\s*$` 取 name 末尾 → lower；type 解析 cid 仍不行；同 cid 重复只留第一条；无法解析 → `load_unparsed` issue。
- 分类：`复合开关`→light（只 dp24–27，值不参与）；`开合帘`/`帘`→curtain（每 cid 1 条，必须 dps 有 "1"，否则 `curtain_no_dp1`）；未知/缺 type → 旧 light 兜底（type_label None）。
- 排序 light(0) → curtain(1)、cid、int(dp)；value 仍 `cid:dp`；curtain 是 `cid:1`；kind 用 candidate 反查。
- `is_added` kind-aware：light 用 cid+dp|state_dp 任意 type；curtain 用 cid+type==curtain（不看 dp）。
- 真机：load_zigbee 14 / online 15 / cids 18 / light 34（8 addable + 26 added）/ curtain 4（4 addable + 0 added）/ addable 12 / added 26。
- `channels` 属性为 `candidates` 的向后兼容别名；旧 `split_channels` 也保留别名（旧测试沿用）。

### 3.3 重试 / 预算 / 失败态
- loadModules：3 次、1.5s（asyncio.sleep），成功 break，`load_attempts` 实际；3 次失败 → load_ok=False 继续 online∪configured。
- subdev：3 次、1.5s 不变；两源都有 deadline 入口 guard + sleep 前预算判断；`scan_status` 前 time>=deadline → 全部记「扫描超时」不调用；补读同样 now<deadline 且剩余≥4s。
- 分流：addable>0 → scan_result；有 candidates → scan_all_added；无候选且 load_ok/subdev_ok 任一 false → scan_error；都 ok → scan_empty。
- issue 文案：load 失败/online 失败都带 `_attempts_suffix` 实际次数；`load_unparsed` / `curtain_no_dp1` 行；scan_error 的 error 含两个源；`_scan_issues` 的 failed 分「dps 读取失败」「扫描超时」两行。

### 3.4 选择/添加/实体
- scan_select：单 channels 多选（候选 12）+ select_all；options labels 为 candidate_label；提交后 `by_key` 反查 kind、
  去重、排序、stale（kind-aware is_added）、normalize_device、`options["devices"] = 原33 + new`。
- light：aid `light_{cid}_{dp}`（冲突 `_2`、长 cid sha1）；name 带 type 短名或旧 `灯 …`；6 键。
- curtain：aid `curtain_{cid}`（冲突 `_2`、sha1 兜底）；name `开合帘电机 {cid}`；dp=state_dp="1"；6 键；
  existing `cover.py` 的 curtain device_class/features 复用；4 个 cover 实体 + 旧 33 unique_id 不变。
- 保存：`async_create_entry(title="", data=options)` → OptionsFlowWithReload，无手动 reload、无 update listener。
- 全选 → devices 45，entities 45 = 6 climate + 1 fan + 34 light + 4 cover；再扫 scan_all_added（34/4/38/0）。

### 3.5 必查三项
- **同类交互一致性：通过。** 继续同一 Options→progress→scan_result→scan_select→create_entry 流程与同一组菜单/错误 key；
  light 与 curtain 走同一个多选列表 + select_all；同 validator `normalize_device`；三份翻译同 key 同占位符。
- **重复实现收敛：通过。** 分类/标签/计数/已添加判定集中在 discovery.py（classify_type/type_short_label/
  candidate_label/summarize/is_added/split_candidates）；flow 不复制判定。
  （沿用上轮 P3：同 cid warning 计数块仍在 `_process_device_submit` 与 `scan_select` 两处抄一遍，未阻断。）
- **无硬编码设计令牌：通过。** 无 CSS/<style>/字体/前端资源；全为 HA 原生 menu/progress/SelectSelector/BooleanSelector；文案走 3 份 JSON。

### 3.6 约束复核
- 无 bemfa/paho 命中（0）；manifest requirements 仍 `["tinytuya==1.22.0"]`；无新依赖/构建；未改旧集成其它功能（149 项含旧 117 全过）。
- `docs/design-discovery.md` 只加 1 行链接（Chief 授权）；`docs/design-scan2.md` 54 条保留；`docs/design.md` 未改。
- `git diff --cached --check` 干净；`git diff --check` 干净；HEAD bcdaea8；未 commit / 未 push。
- 提交注意：`docs/test-report-scan2.md`、`tests/test_discovery2_gaps.py` 目前 untracked，`tests/README.md` 有部分未 staged —— 提交前需 `git add -A`（不是缺陷，提醒）。

## 4. 54 条逐条结果

> 结论列：满足（自动）= 149 项 pytest 断言；满足（静态/代码审）= 静态测试/代码/文档证据；不通过 0。

### A. loadModules 来源与解析（T-01 … T-13）

| 编号 | 结论 | 证据 |
|---|---|---|
| **T-01** | 满足（自动） | `gateway._module_dict` 增 type/product_type/p_type/room_name/position（别名容错）；`parse_load_modules_data` 21 条全保留（7 KNX + 14 Zigbee）；`test_gateway_load_modules_fields_and_helpers`、g2 类型分布测试。 |
| **T-02** | 满足（自动） | config_flow 传 `runtime.gateway` → discovery 调 `load_modules_detailed`（不是 `load_modules`）；g2 `test_scan_uses_load_modules_detailed_not_legacy` 把旧方法设成调用即抛；load_ok/attempts/error 同源。 |
| **T-03** | 满足（自动） | `is_zigbee_module`: productType（不分大小写）=ZIGBEE → 14；标准KNX 7 排除；product_type 缺时 pType==1 + name 末尾 cid 兜底；g2 filter edge + 21→14。 |
| **T-04** | 满足（自动） | `cid_from_name` 正则 `([0-9a-fA-F]{16})\s*$` → lower；`zg_ZA8_四路复合开关_a4c138af97774bfb` → `a4c138af97774bfb`；不从 type 解析（g2 边界测试）。 |
| **T-05** | 满足（自动） | `load_unparsed` → `_scan_issues` 输出「loadModules 有 N 条 Zigbee 条目无法解析 cid（已忽略）」；g2 `test_unparsed_zigbee_cid_is_ignored_with_issue`。 |
| **T-06** | 满足（自动） | `cids = sorted(set(online) ∪ set(configured) ∪ set(zigbee))`（discovery.py:458）；真机 → 18 cid，含不在 online 的 3 个；g2 real2 outcome。 |
| **T-07** | 满足（自动） | 两块新四路 `a4c138af97774bfb` / `a4c1385d4b65544f` 各 dp24–27 → 8 个 light addable（main flow 12 options、opts[0..7]）。 |
| **T-08** | 满足（自动） | 4 个开合帘电机各 1 条 curtain 候选：kind=curtain、dp=1（main flow `curtain_a4c1384d4d57ab50` 等 4 条）。 |
| **T-09** | 满足（自动） | 类型分布 6 四路 / 2 三路 / 2 二路 / 4 开合帘；light 34 = 24+6+4；`type_short_label(ZA8_四路复合开关)=四路复合开关`（g2 分布测试）。 |
| **T-10** | 满足（自动） | label/name 只用 type 短名 + cid，无 zg_、无 KNX name/position、无 room_name；g2 real2 labels 断言。 |
| **T-11** | 满足（自动） | 仍不调 query_knx / control_knx（discovery 静态断言、旧 read-only 测试）；7 KNX 不成候选；manifest 仅 tinytuya==1.22.0；无 bemfa/paho。 |
| **T-12** | 满足（自动） | 扫描到提交前只读：`test_scan_read_only_coordinator_state_unchanged`（_state/_poll_index/last_success/options/data 深比较）仍通过；新流程同样只在 submit 后 create_entry。 |
| **T-13** | 满足（自动） | `_async_run_scan` 取 `runtime.knx._io_lock` 传 `lock=`；`_run_locked` 用它包 executor 的 load_modules_detailed；`test_scan_reuses_knx_io_lock`；knx None→lock=None。 |

### B. 重试 / 预算 / 部分失败（T-14 … T-24）

| 编号 | 结论 | 证据 |
|---|---|---|
| **T-14** | 满足（自动） | loadModules 重试 3 次×1.5s（`LOAD_ATTEMPTS/LOAD_RETRY_DELAY`），ok 即 break，记录 load_attempts；d2 `test_load_modules_retry_three_times`。 |
| **T-15** | 满足（自动） | loadModules 3 次全失败 → load_ok=False + load_error，不中断；继续 online∪configured → 仍 scan_result + issue「loadModules 读取失败…已重试 3 次」；d2/g2 测试。 |
| **T-16** | 满足（自动） | loadModules 全失败无 type → 不产 curtain；g2 `test_load_modules_fail_with_33_devices_no_curtain_and_all_added`（curtain_total=0，33 不变）。 |
| **T-17** | 满足（自动） | subdev 失败 + loadModules 成功 → 仍 scan_result（8 light + 4 curtain = 12）；issue 含在线设备列表读取失败；d2 `test_subdev_fail_but_load_modules_gives_12`。 |
| **T-18** | 满足（自动） | 双源都失败且无候选 → scan_error；`{error}` 含两源错误（带实际 attempts）；d2 `test_both_sources_fail_no_candidate_goes_scan_error`。 |
| **T-19** | 满足（自动） | 预算 60s（started monotonic + 60，含 retry/sleep）；两个 retry 循环入口与 scan_status 调用前都有 `time.monotonic() >= deadline` guard（discovery.py:361-364,420-423,464-466）；到点后不发起新请求；g2 `test_deadline_exhausted_stops_new_source_attempts` 修后通过。 |
| **T-20** | 满足（自动） | loadModules 解析失败（ok=False）也重试；ok=True 但 0 Zigbee 不算失败（load_zigbee=0、走旧规则）；g2 两测试。 |
| **T-21** | 满足（自动） | 分流：addable>0→scan_result；candidates 存在→scan_all_added；无候选且任一源失败→scan_error；都 ok→scan_empty（config_flow:666-702）。 |
| **T-22** | 满足（自动） | loadModules 失败 + subdev 成功 + 33 台全已添加 → scan_all_added 带 issues（d2 `test_load_modules_fail_with_all_added_is_scan_all_added`）。 |
| **T-23** | 满足（自动） | 部分 cid 无 dps → failed / issues（dps 读取失败 / 扫描超时）；g2 `test_curtain_missing_dps_goes_failed_not_candidate` + 旧 dps 失败测试。 |
| **T-24** | 满足（自动） | 任一源失败不删改已有 33（d2/g2 断言 options 不变、33 不动）；失败态菜单 scan/init（d2 test both fail 等）。 |

### C. 候选与「已添加」（T-25 … T-36）

| 编号 | 结论 | 证据 |
|---|---|---|
| **T-25** | 满足（自动） | type 含复合开关→仅 dp24–27 light；含开合帘/帘→每 cid 只 1 条 curtain，不再出 light；g2 `test_curtain_never_emits_light_and_relay_ignores_dp1`。 |
| **T-26** | 满足（自动） | curtain 要求 dps 有 "1" 键，否则 `curtain_no_dp1` → issue「dps 里没有 dp1」；读不到 dps → failed 不产候选（d2/g2）。 |
| **T-27** | 满足（自动） | 未知/缺 type/cid 不在 loadModules → 旧 dp24–27→light 兜底，type_label=None；d2 `test_unknown_type_falls_back_to_light_dp24_27`。 |
| **T-28** | 满足（自动） | light 只看 dps 键 24–27（false/0/null 也算）；旧 `test_channel_detection_by_keys_only_and_sorted` 仍通过。 |
| **T-29** | 满足（自动） | light 沿用 is_added(cid, dp 或 state_dp, 任意 type)；curtain 用 cid + type=="curtain"（不看 dp）；d2 `test_curtain_is_added_uses_cid_and_type`、g2。 |
| **T-30** | 满足（自动） | 真机：light_total 34 / light_addable 8 / light_added 26；curtain 4/4/0；addable 12；cids 18；load_zigbee 14（main flow ph 断言）。 |
| **T-31** | 满足（自动） | scan_select channels options 恰 12 个（8 light + 4 curtain）；26 已添加 light + 0 已添加 curtain 不入选项。 |
| **T-32** | 满足（自动） | label：light →「四路复合开关 {cid} · dp24」、curtain →「开合帘电机 {cid}」、未知 type 无前缀；main flow opts 断言。 |
| **T-33** | 满足（自动） | 排序 light 前（cid,int(dp) 升序）、curtain 后（cid 升序）、sort=False；main flow 及 g2 断言。 |
| **T-34** | 满足（自动） | value 仍 `{cid}:{dp}`（curtain `{cid}:1`）；kind 用 `(cid,dp)` 反查 candidate，不靠 dp 猜。 |
| **T-35** | 满足（自动） | added_list 26 条已添加 light（同一 label 格式），无 curtain 已添加项；g2 `test_added_list_26_lines_and_scanned_curtain_entities`。 |
| **T-36** | 满足（自动） | curtain_added 按 cid+type 独立算，不被同 cid light 已添加影响；curtain_added=0（main flow）；d2 is_added 测试。 |

### D. 添加 / 实体 / 已有 33 不动（T-37 … T-46）

| 编号 | 结论 | 证据 |
|---|---|---|
| **T-37** | 满足（自动） | 新 light 6 键不变 + name 带 type 短名（`四路复合开关 … · dp24`）；旧 26 light name 不改（main flow added[0]）。 |
| **T-38** | 满足（自动） | 新 curtain 恰 6 键：aid=curtain_{cid}、name=开合帘电机 {cid}、type=curtain、cid、dp=1、state_dp=1（main flow added[8]）。 |
| **T-39** | 满足（自动） | curtain aid 冲突 _2/_3、≥48 位 sha1 兜底、大小写不敏感唯一；g2 `test_curtain_aid_case_insensitive_conflicts_and_exhaustive_names` + d2。 |
| **T-40** | 满足（自动） | name 重名 ` (2)`、≤64、18 个新 label/name 互不相同（g2 断言）；长 name 缩 cid。 |
| **T-41** | 满足（自动） | select_all → 追加 12（8 light 前 4 curtain 后）；devices 33→45（main flow）。 |
| **T-42** | 满足（自动） | 旧 33 条 deep-equal、顺序不变；两个 poll interval 及 options key、entry.data 不变（main flow 断言）。 |
| **T-43** | 满足（自动） | async_create_entry + OptionsFlowWithReload 自动 reload；无手动 async_reload/update listener；45 实体 = 6 climate+1 fan+34 light+4 cover。 |
| **T-44** | 满足（自动） | 4 个 cover 走 cover.py：device_class curtain、OPEN/CLOSE/STOP、无 position；unique_id=entry_id_aid、via_device 沿用；open/close/stop 已测（g2）。 |
| **T-45** | 满足（自动） | 新设备过 `validators.normalize_device()`；失败 → errors.base=invalid_selection 不写；g2 `test_scan_select_invalid_normalized_device_is_not_written`。 |
| **T-46** | 满足（自动） | 同 cid 多 aid warning 保留并抑制不阻断；新四路 8 通道 2 条 → warning caplog（g2 `test_new_four_way_same_cid_warning_is_logged`）；帘一 cid 一 aid 不触发。 |

### E. 重复 / 空态 / 文案（T-47 … T-54）

| 编号 | 结论 | 证据 |
|---|---|---|
| **T-47** | 满足（自动） | select_all=True → 灯+帘全部 addable（12）都选，忽略 channels；main flow（channels=[]，select_all=True → CREATE_ENTRY 45 台）。 |
| **T-48** | 满足（自动） | 提交前重读 devices，kind-aware：任一 chosen（light 或 curtain）已 added → stale_selection + 刷新；no_selection/invalid_selection 保留；d2 `test_curtain_stale_selection_is_kind_aware` + 旧测试。 |
| **T-49** | 满足（自动） | 全加后重扫 → scan_all_added: light_total 34/curtain_total 4/added 38/addable 0，无 scan_select、不重复（main flow + g2）。 |
| **T-50** | 满足（自动） | 重复提交/双窗口：同 flow 再提交被拒；后提交 stale_selection；无重复 aid/(cid,dp)（旧 duplicate 测试 + g2）。 |
| **T-51** | 满足（自动） | 三份翻译（strings/en/zh-Hans）同 key 同占位符；新占位符 load_zigbee/light_*/curtain_* 等已定义（g2 translations test）。 |
| **T-52** | 满足（自动） | scan_result/select/empty/all_added/error 文案按 §5 更新；14/15/18、34/8/26、4/4/0、12/26；loadModules 失败 issue 文案、scan_error 双源 error（g2 + main flow）。 |
| **T-53** | 满足（静态/代码审） | 无自定义 CSS/设计令牌，HA 原生 SelectSelector/BooleanSelector/menu/progress；manifest 仍仅 tinytuya==1.22.0；无 bemfa/paho（静态合同测试）。 |
| **T-54** | 满足（静态/代码审） | docs/design-discovery.md 仅加 1 行 design-scan2 增量链接（Chief 授权例外，其余正文未改）；design-scan2 §1.4 覆盖关系有落点；旧 59 条计数不变。 |

## 5. 缺陷复核与遗留项

### T-19（P2）已修并复验通过
- 桥测首轮失败：`test_deadline_exhausted_stops_new_source_attempts` 报 `scan_status_calls == [{'cids':['cidX'],'deadline':160.0}]`
  （60s 预算到点仍发起新的 cid 读取）。
- 桥栈修复后：`discovery.py:361-364 / 420-423 / 464-466 / 479-484` 在 load retry 入口、subdev retry 入口、
  `scan_status` 调用前、补读前都做 `time.monotonic() >= deadline` 判断；到点未读 cid 记「扫描超时」；
  `config_flow._attempts_suffix` 改用实际 load_attempts/subdev_attempts（0 次→「预算用尽，未发起」）。
- 复跑：该用例通过；全量 149 passed（10.24s）。**P2 关闭，无新 P0/P1/P2。**

### 遗留 P3（不阻断）
1. **P3-1 测试文档未回填 T-19 修复**：`docs/test-report-scan2.md:15,104,130` 仍写 `1 failed / 148 passed`、T-19「未修（留给桥栈）」；
   `tests/README.md:11,117-118` 也仍写 `1 failed, 148 passed … 待桥栈修`。当前实测 **149 passed**，建议改为已修/149 后再提交。
2. **P3-2 几处旧计数**：`docs/test-report.md:3` 写「scan2 的 12 项自测…132 passed」（实际 `test_discovery2_flow.py` 15 项，当前 149）；
   `tests/README.md:92` 小节标题写「12 项」而紧接第 94 行写「15 项」。属文档数字笔误。
3. **P3-3 T-54 字面偏差（Chief 授权）**：`docs/design-discovery.md` T-54 字面「未被改」，实际文首加 1 行 design-scan2 链接；
   Chief 已授权，仅此 1 行，旧 59 条正文/计数未动 → 接受。
4. **P3-4 上一轮遗留**：同 cid warning 计数块仍有两处复制（旧 P3-1）；本轮未改。

## 6. 未验证（环境级，如实标注）

- 真实网关 `loadModules` 字段形状/耗时（21 条 / 14 Zigbee 来自 Chief 2026-12-22 实读，本轮用 fixture 复现，未重新实读）。
- 真实 60 秒预算/3×1.5s retry 的实际耗时（只用假时钟测试）。
- `loadModules` 与 `queryKnx` / `controlKnx` 共用 `runtime.knx._io_lock` 的真机并发串行表现（测试只断言同一锁传入）。
- 4 个开合帘电机 `open/close/stop` 的真实动作、首屏 ≤20s 出状态（只用 fake dps）。
- 真实 HA 前端 45 实体 / 12 个长 label 的 SelectSelector LIST 观感、progress 观感。
- 真实 6668 并发 / 20s 轮询被 `_io_lock` 推迟的实际表现；Docker 网络、HACS/hassfest 真机校验；真实浏览器多窗口 stale。
- 真实 `subdev_query` / `status` 形状（沿用 fake）。

## 7. 结论

**通过（P0 = 0，P1 = 0，P2 = 0）。** 54/54 条满足（自动 52 · 静态 2），关键 12 条全部自动化覆盖；
149 项 pytest 全绿（10.24s）；T-19 已修并复验通过；真机数字 14/15/18、34/8/26、4/4/0、12/26 与 33→45
全流程有自动断言；无 bemfa/paho、无新依赖、未 commit / 未 push。
遗留 P3 4 条（测试文档未回填 T-19 修复等）不阻断；§6 未验证项如实保留。
