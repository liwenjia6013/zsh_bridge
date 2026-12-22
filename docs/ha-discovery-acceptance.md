# zsh_bridge HA 集成 · 扫描网关 Zigbee 设备并批量添加灯 · 最终验收报告

- 验收人：桥验（阶段 4 · 验收）
- 日期：2026-12-22
- 基线：`git fd45768`（未 commit / 未 push；工作区改动：custom_components 扫描实现 + translations + README + tests_ha + 文档）
- 契约：用户需求 + `docs/ha-discovery.md` §11 的 59 条验收清单（S-01…S-59；A15 · B16 · C15 · D13）
- **结论：通过。P0 = 0，P1 = 0，P2 = 0。** 59 条全部满足（自动 57 · 静态/代码审 2：S-37、S-59）；环境级未验证见 §6。

## 0. 覆盖统计（59 条）

| 证据级别 | 条数 | 说明 |
|---|---:|---|
| 自动化断言（117 项 pytest / hass fixture） | 57 | 既有 84 + 桥栈 15（test_discovery_flow）+ 桥测 18（test_discovery_gaps） |
| 静态 / 代码审 | 2 | S-37（normalize_device 调用链，无专门失败用例）、S-59（文档口径） |
| 未验证（59 条范围内） | 0 | — |
| **不通过** | **0** | — |
| **合计** | **59** | |

关键 12 条（S-01、S-02、S-18、S-19、S-21、S-25、S-28、S-32、S-38、S-39、S-49、S-52）全部有自动化断言；
S-39 另做代码审（无 async_reload / 无 add_update_listener）。

## 1. 复核命令与实测输出

```text
$ /tmp/ha_test_venv/bin/python -m pytest -q tests_ha
........................................................................ [ 61%]
.............................................                            [100%]
117 passed in 9.61s
EXIT=0

$ .venv/bin/python -m unittest discover -s tests
Ran 153 tests in 65.082s
OK
EXIT=0

$ grep -c '^- \[ \] \*\*S-' docs/ha-discovery.md
59

$ grep -rniE 'bemfa|paho|小爱|米家|巴法云|zhsh' custom_components/zsh_bridge hacs.json | wc -l
0

$ git status --short
 M README.md
 M custom_components/zsh_bridge/__init__.py
 M custom_components/zsh_bridge/config_flow.py
 M custom_components/zsh_bridge/strings.json
 M custom_components/zsh_bridge/translations/en.json
 M custom_components/zsh_bridge/translations/zh-Hans.json
 M tests_ha/README.md
 M tests_ha/fakes.py
 M tests_ha/test_options_flow.py
?? custom_components/zsh_bridge/discovery.py
?? docs/ha-discovery-test-report.md
?? docs/ha-discovery.md
?? tests_ha/test_discovery_flow.py
?? tests_ha/test_discovery_gaps.py
$ git diff --check        # 无输出
```

桥验另做的核对（一次性脚本/读码，不入库）：
- 逐项按 59 个 S-ID 建表：脚本断言 ID 集合与 docs/ha-discovery.md 完全一致（118 → 本轮 59，无缺无重）。
- 文件与测试数：新增 `test_discovery_flow.py` 15 项 + `test_discovery_gaps.py` 18 项 = 33；84 + 33 = **117**。
- 读 diff：discovery.py（289 行）、config_flow.py 扫描段、`__init__` 的 scan_in_progress 字段、三份翻译、README。
- 抽查断言：15/16/26/25/1 真机数字、`[1.5,1.5]` sleep、deadline=start+60、33 实体 Counter、两真实 Options flow stale。
- 静态：无 `async_reload`/`add_update_listener`；manifest 仍 `["tinytuya==1.22.0"]`；未改旧 `zsh_bridge/`；无新依赖/构建；未 commit（HEAD fd45768）。

## 2. 用户需求逐项核对

| 用户要求 | 结果 | 证据 |
|---|---|---|
| Options 里加「扫描网关设备」 | 满足 | init menu 5 项 = params/devices/scan/yaml/close；`扫描网关设备` 文案 |
| 扫网关已接入的 Zigbee 子设备（subdev_query） | 满足 | `discovery.async_scan` 调 `tuya.online_nodes_detailed`；15 online → 16 cid |
| 已配置 cid（sfdd灯，不在 online）也要补查 | 满足 | `cids = sorted(set(online) \| set(configured))` → 16；a4c… 的 24/25 进入通道（26） |
| 列 dp24–27 继电器通道 | 满足 | 键 ∈ {24,25,26,27} 即算（值 None/0/"false" 也算）；按 (cid,int(dp)) 排序 |
| 勾选 / 全选 → 批量添加为 light | 满足 | scan_select：channels multiple LIST + select_all Boolean；全选 25 → devices 8→33，33 实体 = 6 climate + 1 fan + 26 light |
| subdev_query 无响应要重试，不能一次失败当空了 | 满足 | 重试 3 次（sleep 1.5×2）；3 次失败仍用已配置 cid 补查；有候选 → partial scan_result；无 → scan_error |
| 不重复添加 | 满足 | is_added 看 dp/state_dp（任意 type）；stale_selection；select_all 重复提交 stale；重扫 → scan_all_added |
| 不动已有 8 台设备 | 满足 | 新 devices[:8] 深等、顺序不变；entry.data 不变；轮询参数不变 |
| 扫描只读、用户勾选确认后才改 options | 满足 | 扫描前后 entry.options/data、coordinator _state/_poll_index 深比较不变；只有 submit 才 async_create_entry |
| 不新增依赖 / 无 bemfa/paho / 不改旧 zsh_bridge | 满足 | manifest 仍仅 tinytuya==1.22.0；banned 词 0；旧包无 diff |
| 不 commit / 不 push | 满足 | HEAD 仍 fd45768；全部在工作区 |

## 3. 重点审阅

### 3.1 扫描源与数据规则（discovery.py）
- `cids = sorted(set(online_cids) | set(configured_cids))`（discovery.py 213-220），configured 从 `devices` 的所有非空 cid 取，去重后 sorted。
- 通道识别只认键：`str(dp) in RELAY_DPS`（24-27），**值不参与**；`channels.sort(key=(cid,int(dp)))`；同 cid 多 dp 不去重。✓
- `is_added`：同 cid 且 `dp` 或 `state_dp` 命中，**任意 type**；`split_channels` 给 addable/added；added 项带 name/aid 供 description。✓
- `ignored` = 有 dps 但无 24-27；`failed` = cid 不在 dps → 取 errors 原文（`dps 读取失败` / `扫描超时`）→ `_scan_issues` 分行列出。✓
- 真机数字（Chief 实读 → fixture）：online 15（7 面板 24 通道 + 4 AC + 4 读失败）= cids 16 → channels 26 / addable 25 / added 1；`d7b4487a75` 24/25/26；AC 4 进 ignored。✓

### 3.2 重试 / 预算 / deadline（discovery.py 180-289）
- subdev：`SUBDEV_ATTEMPTS=3`、`SUBDEV_RETRY_DELAY=1.5`，`await asyncio.sleep`（不占 executor），`ok` 即 break；异常/Err/格式 一视同仁重试，最后错误原文保留。3 次全失败 → `subdev_ok=False`，不返回空成功。✓
- 预算：`started=time.monotonic(); deadline=started+60`，`scan_status(cids, deadline=deadline)`；补读 `missing` 仅当 `(deadline-now) >= TUYA_TIMEOUT(4s)`，只补 1 次（`SCAN_STATUS_RETRY=1`）。✓
- `scan_status` 的 errors 被保留进 failed/issues（不用会丢 errors 的 status_many）。✓
- 异常兜底：scan_status 抛错 → 全部 DPS_FAILED；`_async_run_scan` 捕获未知异常 → `_scan_error` → scan_error 菜单。✓
- 扫描只走 `runtime.tuya`（同一个 TuyaLocal，`_io_lock` 共用），不新建 6668 会话；不动 coordinator state/_poll_index。✓（真实 6668 并发仍见 §6）

### 3.3 Options Flow 状态机 / 校验（config_flow.py 482-806）
- init → scan → `async_show_progress(progress_action="scanning", progress_task=task)` → done → scan_result；`scan` 重入时 task None→新起、未完成→继续 progress、done→取结果；每次新扫清 outcome、重计 60s。
- 分流：addable>0 → scan_result(scan_select/scan/init)；subdev 失败且无 addable → scan_error；有通道全已添加 → scan_all_added；否则 scan_empty；无 Tuya → scan_no_tuya（只 init）；`scan_in_progress` → scan_busy（不排队）。
- `async_step_scan_{empty,all_added,error,busy,no_tuya}` 是菜单落点（重入回 scan_result/原菜单），各菜单给去路 scan/init。
- scan_select 表单：`channels`（SelectSelector multiple LIST sort=False）+ `select_all`（Boolean，默认 False），只放 addable；已添加只在 description 的「已添加」段。✓
- 提交再校验：**重新 `self._devices()`**；select_all → outcome.addable；否则解析 `channels` 值（失败/不在 outcome.channels → invalid_selection）；chosen 空 → no_selection；任一 is_added → stale_selection 且刷新 options/计数；全过 → `_build_scan_devices` → `_options()` + devices → `async_create_entry`（直接结束流程，一次 reload）。
- 并发：`scan_in_progress` 起 task 前置 True，`_async_run_scan` finally 复位；取消（async_abort）由 HA 取消 progress_task，测试 flag 回 False、options 不变；不同 entry 独立。✓
- 双 flow：两个真实 Options flow 各扫一次，A 先保存 → B 提交 `stale_selection` 不写；aid/(cid,dp) 无重复。✓

### 3.4 添加 / aid / name / 持久化 / 实体
- aid：`light_{clean cid}_{dp}`；非法字符剔除；base >48 或非法 → `light_{sha1(cid)[:8]}_{dp}`；冲突（不区分大小写，含本批）追加 `_2..`；不改旧 aid。✓
- name：`灯 {cid} · dp{dp}`；重名 ` (2)`；>64 先缩 cid[:8]；不猜房间；不按节点名。✓
- 新记录恰 6 键：aid/name/type=light/cid/dp/state_dp（dp==state_dp==通道号）；过后 `validators.normalize_device`；problems→invalid_selection。✓
- 保存只改 `options["devices"] = 原 8 + 新（(cid,int(dp)) 升序）`；旧 8 原样、轮询参数、entry.data、其它 options 均不变。✓
- reload 后：33 主实体（6 climate + 1 fan + 26 light）；旧 8 unique_id 不变；新 light 的 unique_id=`{entry_id}_{aid}`、DeviceInfo/ via_device 沿用、ONOFF、turn_on/off 写 state_dp；同 cid 多 aid 仅 warning；首屏 unknown → 下轮 Tuya poll 出状态。✓

### 3.5 必查三项
- **同类交互一致性：通过。** 新增扫描走既有 Options 菜单/表单/翻译体系；错误走 `errors.base` + translations；设备生成复用 `validators.normalize_device`（同 validator）；菜单文案/占位符三份翻译一致。
- **重复实现收敛：通过（有 P3 建议）。** 通道逻辑集中在 discovery.py（is_added / split_channels / make_aid / make_default_name）；flow 只做状态机。
  小重复：同 cid warning 的 `Counter + _LOGGER.warning` 在 `_process_device_submit` 与 `async_step_scan_select` 各一份（P3-1）。
- **无硬编码设计令牌：通过。** 无自定义 CSS/<style>/--c-/font-family/前端 bundle；全部 HA 原生 menu/progress/SelectSelector/BooleanSelector；文案走 strings + translations（静态测试）。

### 3.6 约束复核
- 无 bemfa / paho / 小爱 / 米家 / 巴法云 / zhsh 命中；无 MQTT 客户端；manifest requirements 仍为 `["tinytuya==1.22.0"]`；无新依赖/构建。
- 未改旧 `zsh_bridge/` 包与 `config/`；README 加扫描说明；`docs/ha-design.md` 未改（按设计 S-59：S-01 取代 D-01 菜单项数）。
- `git diff --check` 无输出；HEAD fd45768，未 commit / 未 push。

## 4. 59 条逐条结果

> 结论列：满足（自动）= 117 项 pytest 断言；满足（静态/代码审）= 静态测试/代码/文档证据；不通过 0。

### A. 入口、流程与文案（S-01 … S-15）

| 编号 | 结论 | 证据 |
|---|---|---|
| **S-01** | 满足（自动） | `test_real_data_scan_select_all_add_and_reload` 断言 init menu_options == [params, devices, scan, yaml, close]；zh `扫描网关设备`；翻译一致测试确认无第 6 项。 |
| **S-02** | 满足（自动） | 同测试断言 SHOW_PROGRESS / step_id=scan / progress_action=scanning；`options.progress.scanning` 含「正在扫描网关的 Zigbee 子设备」与「最多约 60 秒」；不是表单内 await。 |
| **S-03** | 满足（自动） | 测试断言 scan_result、menu_options=[scan_select, scan, init]、title 与 description 占位符 (online cids configured channels addable added)。 |
| **S-04** | 满足（自动） | 测试断言 scan_select schema 字段恰 {channels, select_all}；channels multiple=True / mode=list / sort=False；select_all 默认 False。 |
| **S-05** | 满足（自动） | `test_scan_select_options_sorted_and_select_all_default`：25 个 options 排序、value 为 `{cid}:{dp}`、label 为 `{cid} · dp{dp}`；第一项 169fd3c47d · dp24。 |
| **S-06** | 满足（自动） | 25 个 options 不含已添加的 a4c1389f8a38d578·dp25；description 的 added_list 含 `… · dp25 → sfdd灯（sfdd_deng）`。 |
| **S-07** | 满足（自动） | 翻译合同测试断言 scan_select.description 含「同一节点多通道 → 同一 cid 多个 aid，属正常。」 |
| **S-08** | 满足（自动） | `test_scan_empty_when_no_relay_channels`：step scan_empty、菜单 [scan,init]、cids=1、无 scan_select。 |
| **S-09** | 满足（自动） | 选全 25 后重扫 → scan_all_added、channels=26、added=26（主流程测试）。 |
| **S-10** | 满足（自动） | `test_scan_subdev_all_fail_no_candidate_goes_error`：scan_error 菜单 [scan,init]、error 占位=`subdev_query 无响应`、非 scan_empty。 |
| **S-11** | 满足（自动） | `test_scan_no_tuya_when_no_credentials`：step scan_no_tuya、菜单仅 [init]、文案含 GW_DEV/localKey（翻译断言）。 |
| **S-12** | 满足（自动） | `test_scan_busy_when_in_progress`：scan_in_progress=True → scan_busy 菜单 [scan,init]；不排队不异常。 |
| **S-13** | 满足（自动） | `test_scan_menu_navigation_rescan_and_init`：scan_result→init / →scan 重扫 / scan_empty→init、scan。 |
| **S-14** | 满足（自动） | 主流程 select_all 提交返回 CREATE_ENTRY（无二次确认页）。 |
| **S-15** | 满足（自动） | `test_scan_issue_text_in_flow_partial`：subdev 全失败 + 已配置 cid 有候选 → scan_result，issues 含 在线设备列表读取失败 / 已重试 3 次。 |

### B. 扫描数据规则（S-16 … S-31）

| 编号 | 结论 | 证据 |
|---|---|---|
| **S-16** | 满足（自动） | `test_real_data_scan_outcome_details`：cids == sorted(set(online_cids) ∪ {SFDD_CID})，15 online ∪ 1 configured → 16。 |
| **S-17** | 满足（自动） | 同测试：online 15、cids 16、ignored 4（AC）、failed 4 个 cid 均如实。 |
| **S-18** | 满足（自动） | `test_scan_retries_subdev_three_times_with_sleep`：attempts=3、sleeps==[1.5,1.5]（asyncio.sleep，不是阻塞）；ok 即 break（real data attempts=1）。 |
| **S-19** | 满足（自动） | subdev 3 次全失败 → subdev_ok False、不返回 scan_empty：有候选→scan_result（partial），无→scan_error（两测试）。 |
| **S-20** | 满足（自动） | `test_partial_scan_adds_configured_candidate_controls_light`：partial 下仍可勾选补查候选并保存。 |
| **S-21** | 满足（自动） | `test_real_data_scan_outcome_details` 断言 scan_status 的 deadline 参数 == started_at+60；`test_scan_dps_read_failure_and_timeout_issues` 验证 errors 原文进 failed。 |
| **S-22** | 满足（自动） | `test_deadline_budget_blocks_missing_cid_retry`：剩余预算 <4s 不补读；扫描超时保留 timed_out 与 issues 行。 |
| **S-23** | 满足（自动） | `test_scan_missing_dps_retried_once`：缺 dps 的 cid 补读一次（2 次 scan_status 调用），cids==missing；仍无→DPS_FAILED。 |
| **S-24** | 满足（自动） | `test_channel_detection_by_keys_only_and_sorted`：None/0/"false" 也计；非 24–27 不参与；按 (cid,int(dp)) 排序；同 cid 多 dp 各一条。 |
| **S-25** | 满足（自动） | real data：channels 26、addable 25、added 1；7 面板 3+3+4+2+4+4+4 与 a4c 的 24/25；options 25 个。 |
| **S-26** | 满足（自动） | 同测试：ignored == sorted(AC_DPS)（4 个 0-… 空调类）；不计入候选/已添加/失败。 |
| **S-27** | 满足（自动） | failed 含 bad-1..4 → issues `dps 读取失败 4 个 cid：…`；非空候选时不走 scan_empty。 |
| **S-28** | 满足（自动） | `test_is_added_uses_dp_or_state_dp_any_type`：state_dp/dp 任一命中、任意 type、int 归一；real data sfdd 25 已添加、24 未添加。 |
| **S-29** | 满足（自动） | real data 断言 d7b4487a75 的 dp24/25/26 三条独立通道；同 cid 不去重。 |
| **S-30** | 满足（自动） | `test_scan_read_only_coordinator_state_unchanged`：扫描前后 knx/tuya _state、_poll_index、last_update_success、options、data 深比较不变。 |
| **S-31** | 满足（自动） | `test_discovery_contract_static`：discovery.py 无 query_knx/control_knx/load_modules/set_dp/paho/bemfa；manifest 仍仅 tinytuya==1.22.0。 |

### C. 添加 / aid / name / 持久化（S-32 … S-46）

| 编号 | 结论 | 证据 |
|---|---|---|
| **S-32** | 满足（自动） | real data 断言新 aid `light_169fd3c47d_24` 等、全部匹配 AID_RE、33 个 aid 小写唯一；`light_a4c1389f8a38d578_24` 存在。 |
| **S-33** | 满足（自动） | `test_aid_name_generation_conflicts_and_fallbacks`：已有冲突 → `_2`；`test_aid_conflict_with_existing_uppercase_aid_in_flow`：已有 `LIGHT_…` 大写冲突 → `light_…_24_2`，旧 aid 未改。 |
| **S-34** | 满足（自动） | `test_aid_sha1_long_cid_exact_and_long_name`：80 字 cid → light_{sha1[:8]}_24（≤48、AID_RE），再冲突 `_2`；非法字符剔除。 |
| **S-35** | 满足（自动） | real data 默认 name `灯 169fd3c47d · dp24`；长名缩 cid 前 8；冲突 ` (2)`；≤64（new test）。 |
| **S-36** | 满足（自动） | 主流程断言每个新设备 set(d) == {aid,name,type,cid,dp,state_dp}；type=light，state_dp==dp。 |
| **S-37** | 满足（静态/代码审） | `_build_scan_devices` 调 `v.normalize_device(raw, None)`（不复制 validator）；problems → 返回 invalid_selection。无专门失败用例，代码审。 |
| **S-38** | 满足（自动） | 主流程 new_devices[:8] == before.devices（顺序/深等）；gateway_poll_interval=8 / tuya_poll_interval=20；entry.data 不变；options 只这 3 键。 |
| **S-39** | 满足（自动） | 主流程返回 CREATE_ENTRY；全流程无 async_reload / add_update_listener（grep 0），依赖 OptionsFlowWithReload。 |
| **S-40** | 满足（自动） | `test_partial_scan_adds_configured_candidate_controls_light`：旧 8 unique_id 不变，新 light 实体 + device、via_device、DeviceInfo 沿用；主流程 33 实体。 |
| **S-41** | 满足（自动） | 同测试：新 light 的 turn_on/turn_off 写 dp24（FakeTuya set_calls）；ColorMode.ONOFF 无副实体。 |
| **S-42** | 满足（自动） | 新测试 caplog 断言 `同一 cid 已被 %d 个 aid 使用` 出现且不阻断保存。 |
| **S-43** | 满足（自动） | 主流程：devices 8→33、entities 33=6 climate+1 fan+26 light；重扫 → scan_all_added，options 不重复。 |
| **S-44** | 满足（自动） | 同 S-30：不动 _state/_poll_index/last_update_success；无额外轮询（代码审）。 |
| **S-45** | 满足（自动） | `test_new_light_unknown_then_poll_populates`：首屏 unknown → 下一轮 Tuya refresh 出状态。 |
| **S-46** | 满足（自动） | 新测试断言新 light 的 DeviceInfo.name == 默认 name、via_device hub、unique_id 由 aid 得、无硬编码 entity_id。 |

### D. 重复 / 并发 / 错误（S-47 … S-59）

| 编号 | 结论 | 证据 |
|---|---|---|
| **S-47** | 满足（自动） | 主流程扫描中 flag True、完成后 False；`test_scan_flag_per_entry_and_reset_after_error`：per-entry 独立、error 后复位。 |
| **S-48** | 满足（自动） | `test_scan_cancel_resets_flag_without_writing`：async_abort 取消 → flag False、options/data 不变。 |
| **S-49** | 满足（自动） | `test_scan_select_validation_no_selection_invalid_stale` + 两个 flow 测试：已添加 → stale_selection、刷新 options/计数（24 或 0）。 |
| **S-50** | 满足（自动） | 同测试：channels=[not-a-channel] → invalid_selection；不在 outcome.channels 同样。 |
| **S-51** | 满足（自动） | 同测试：channels 空 + select_all False → no_selection 表单。 |
| **S-52** | 满足（自动） | 主流程 select_all=True、channels=[] → CREATE_ENTRY 33 台；`test_select_all_stale_refresh_and_reconfirm`。 |
| **S-53** | 满足（自动） | `test_duplicate_submit_rejected_and_no_second_write`：同 flow 再提交被拒、options 不多写；重扫 scan_all_added。 |
| **S-54** | 满足（自动） | `test_two_real_options_flows_second_gets_stale`：两个真实 Options flow，A 先提交，B 拿 stale_selection 不写。 |
| **S-55** | 满足（自动） | 同测试断言 aid 小写唯一、(cid,dp) 无重复；main flow 33 aid 唯一。 |
| **S-56** | 满足（自动） | 主流程重扫：channels 26 / added 26 / addable 0 → scan_all_added。 |
| **S-57** | 满足（自动） | `test_scan_translation_contract` + `test_scan_translations_load_runtime`：zh/en/strings key 与占位符一致、运行期加载。 |
| **S-58** | 满足（自动） | `test_discovery_contract_static` + contract 静态：无 <style>/--c-/CSS 令牌；仅 HA 原生 menu/progress/SelectSelector/BooleanSelector。 |
| **S-59** | 满足（静态/代码审） | docs/ha-discovery.md §1.4/§10 写明 S-01 取代 ha-design D-01 的菜单项数、扫描纳入范围；ha-design.md 未改（按设计）。 |

## 5. 遗留 P2 / P3

### P2
**无。** 本轮未发现与 59 条验收冲突且需退回的缺陷；关键约束（不重复添加、不改 8 台、只读、重试不误判空）均有自动断言。

### P3（记录 / 后续可收敛；不阻断）
1. **P3-1 同 cid warning 计数块重复**：`config_flow.py::_process_device_submit` 与 `async_step_scan_select` 各有一份 `Counter + _LOGGER.warning("同一 cid 已被 %d 个 aid 使用…")`，建议抽小 helper。
2. **P3-2 全 cid dps 读取失败（subdev_ok）仍进 scan_empty**：`async_step_scan_result` 在 addable=0、subdev_ok=True、channels=[] 时直接 `scan_empty`；此时 issues 明确列出 `dps 读取失败 N 个 cid…`，符合 §6「带 issues」的措辞，但标题「没有发现继电器通道」略有误导；建议后续在 `failed` 覆盖全部 cid 时改走错误态或换 title。
3. **P3-3 「其中已配置补查 {configured} 个」= len(configured_cids)**（configured 全部，不是"不在 online 的那部分"）；真机数据同值（1），一般场景措辞略偏；建议改成 `len(set(configured)-set(online))` 或改文案。
4. **P3-4 subdev 重试循环未按剩余预算跳过 sleep**（§3.2 伪代码有「预算还有」）；实际每次 socket timeout 4s×3 + sleep 3s 远小于 60s，暂未见越界，建议补上判预算。
5. **P3-5 `channels` SelectSelector 设 `custom_value=True`**（桥栈已披露）：让无效值进入表单触发 invalid_selection；UI 多一个自定义输入口，options 仍只含 25 个 addable。属有意折衷，建议后续确认 HA 前端体验。
6. **P3-6 原测试 `test_aid_name_generation_conflicts_and_fallbacks` 仍有一句 `... or True` 恒真断言**（`tests_ha/test_discovery_flow.py:512`）；但新增 `test_aid_sha1_long_cid_exact_and_long_name` 与 `test_aid_conflict_with_existing_uppercase_aid_in_flow` 已作严格断言 → 不构成假通过，建议清掉旧恒真句子。

## 6. 未验证（环境级，如实标注）

- 真实 HA 2026.8.3 前端：progress 对话框观感、60 秒进度计时/刷新、25 项 LIST 选项滚动/交互（只有 hass fixture 的 Python 侧断言）。
- 真实网关 `subdev_query` / `status` 的返回形状与耗时（设计 §2 的 15/16/26/25/1 数字来自 Chief 2026-12-22 实读；桥验本轮用该 fixture 复现，未重新实读）。
- 真实 6668 并发：扫描期间持 `TuyaLocal._io_lock`（最多约 60s）导致 20s Tuya 轮询被推迟的真实表现；KNX 不受影响是由代码/测试确认。
- Docker HA 网络到网关 80/6668、HACS 安装、hassfest/HACS action。
- 真实浏览器多窗口竞态（HA 内核两个 Options flow 的 stale 已测）。
- 真实设备 `turn_on` 新 light 的端到端行为（仅 FakeTuya set_calls）；真实 `validators.normalize_device` 失败分支（S-37 仅代码审）。

## 7. 结论

**通过（P0 = 0，P1 = 0，P2 = 0）。** 59/59 条满足（自动 57 · 静态 2），关键 12 条全部自动化覆盖；
`tests_ha` 117 passed（9.61s）、旧 `tests/` 153 OK（65.082s）；真机数字 15/16/26/25/1、3 次重试、deadline、stale/重复防护、
只读与 8 台不动均有断言；无 bemfa/paho、无新依赖、旧 zsh_bridge 未动、未 commit / 未 push。
P3 6 条与 §6 未验证项如实保留，不阻断本轮。
