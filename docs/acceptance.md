# zsh_bridge → Home Assistant 自定义集成（HACS）· 最终验收报告

> 仓库整理注（2026-12-22）：本文是仓库整理前的阶段验收历史记录；其中提及的旧 standalone 包、旧测试与 legacy README 已在整理中删除，当前结构见 README。

- 验收人：桥验（阶段 4 · 验收）
- 日期：2026-12-22
- 基线：`git f58343c`（未 commit / 未 push；工作区改动：README.md + 新增 custom_components/、hacs.json、docs/design.md、docs/test-report.md、tests/）
- 契约：用户需求 + `docs/design.md` §12 的 118 条验收清单（A10 · B20 · C8 · D22 · E22 · F14 · H14 · R8）
- **结论：通过。P0 = 0，P1 = 0。** 118 条中 115 条有满足证据、3 条未验证（A-02、A-08、F-02）；遗留 P2/P3 不阻断本轮。

## 0. 覆盖统计（118 条）

| 证据级别 | 条数 | 说明 |
|---|---:|---|
| 自动化断言（84 项 pytest / hass fixture） | 83 | 真实 HA 2026.8.3 内核 + 只 mock Gateway / TuyaLocal 边界 |
| 静态 / 代码审 / 文档审 | 32 | 对码、对文档、静态合同测试 |
| 未验证 | 3 | 真实 HACS 安装（A-02）、依赖安装失败（A-08）、60s 真实计时（F-02） |
| **不通过** | **0** | — |
| **合计** | **118** | |

> 桥测报告记 85 自动 / 30 静态 / 3 未验证；桥验复核把偏「实机安装」的 A-03、A-04 从自动化降为静态证据（hass loader 可发现 + 静态合同，但无真实重启安装），
> 故本表为 83 / 32 / 3。不影响任何一条的满足结论。

关键 20 条（A-06、B-04、B-09、B-12、B-17、B-18、C-06、D-04、D-08、D-13、D-17、E-01、E-06、E-11、E-13、E-18、F-02、F-05、F-11、H-04）：
自动 16 条、静态 3 条、未验证 1 条（F-02，仅计时未实测；轮转逻辑已自动验证）。

## 1. 复核命令与实测输出

```text
$ /tmp/ha_test_venv/bin/python -m pytest -q tests
........................................................................ [ 85%]
............                                                             [100%]
84 passed in 2.62s
EXIT=0

$ .venv/bin/python -m unittest discover -s tests
Ran 153 tests in 61.575s
OK
EXIT=0

$ grep -c '^- \[ \] \*\*[A-Z]' docs/design.md
118

$ grep -rniE 'bemfa|paho|小爱|米家|巴法云|zhsh' custom_components/zsh_bridge hacs.json | wc -l
0

$ git status --short
 M README.md
?? custom_components/
?? docs/design.md
?? docs/test-report.md
?? hacs.json
?? tests/
$ git status --short config        # 空：config.yaml / secrets.env 未被改
$ git diff --check                 # 无输出
```

桥验另外做的检查（一次性脚本/直接读取，不入库）：
- manifest/hacs.json JSON 合法；manifest.requirements == `["tinytuya==1.22.0"]`；hacs.json `name=zsh_bridge`、`homeassistant=2026.8.3`。
- 逐条对照 118 条进行归类（本报告 §4 表；脚本断言 118 个 ID 与 design 完全一致、无缺无重）。
- 抽查 tests 的断言（setup 8 实体/9 device、flow 错误/取消、reauth、options、reload、executor/lock、cover stop、fan.turn_on）确为真 HA 内核行为断言。
- 直接调用 `validators.parse_import_yaml` 验证导入边界（发现 P2-1，见 §5）。
- 扫描字符串：validators.MESSAGES 与 zh-Hans 错误文案逐条比对（除 `{...}` 转义外一致）；翻译 key 对齐。

## 2. 用户需求逐项核对

| 用户要求 | 结果 | 证据 |
|---|---|---|
| HACS 可装的自定义集成（不是 Add-on） | 满足 | hacs.json + `custom_components/zsh_bridge/` + manifest（config_flow、version 1.0.0、hub、local_polling）；`async_get_integration` 可发现 |
| HA 2026.8.3（Docker，无 Add-on） | 满足（fixture 级） | `/tmp/ha_test_venv` 为 Python 3.14.2 + homeassistant 2026.8.3 + phacc 0.13.357；84 项真 HA 测试通过；Docker 实跑未验证 |
| 8 台设备实体出现（空调/地暖/新风/灯/窗帘） | 满足 | 当前 8 台 → climate×6（5 ac + dinuan）+ fan×1（xinfeng）+ light×1（light1）；curtain→cover 已测；无重复实体 |
| 沿用 KNX HTTP 网关 | 满足 | Gateway.login_checked/control_knx/query_knx；KnxCoordinator 8s 轮转 module；测试断言 controlKnx 地址 |
| 沿用 Tuya 6668 本地协议 | 满足 | tuya_local 拷贝旧实现；TuyaCoordinator 20s status_many + set_dp；`_io_lock` 保留；无云 |
| 不要巴法云 / 小爱 / 米家 / UID / 主题 / paho | **满足** | 集成代码/翻译/hacs 中 bemfa/paho/小爱/米家/巴法云/zhsh 命中 0；无 mqtt 客户端/无 Thread；manifest 无 MQTT 依赖；`mqtt` 只出现在「导入时忽略 mqtt、web」译文 |
| 旧独立 Web 不再作为主路径 | 满足 | README 主路径已切到 HA；集成无 8080/旧 API；旧 zsh_bridge 包不被 import（已在仓库整理中删除） |
| 不新增不必要依赖 / 构建 | 满足 | requirements 仅 tinytuya==1.22.0；无 npm/bundle；无 custom CSS |
| 未 push / 未 commit | 满足 | HEAD 仍 f58343c；工作区未 commit |

## 3. 重点审阅

### 3.1 Config Flow（config_flow.py 133-430）
- 首屏 `async_show_menu(user → manual/import_yaml)`；gateway 3 字段（username 默认 admin、password 密码框）、title 1/2、tuya 2/2、confirm。
- **invalid_host**：`v.check_host` 先于 login；带 scheme/port/path/空/超长即 `errors.host=invalid_host`，无网络请求。
  **cannot_connect / invalid_auth / unknown**：`_async_check_login` 在 executor 调 Gateway.login_checked，按 GatewayAuthError / GatewayConnectionError 分类（gateway.py 172-210）。
- **host 归一**：`check_host` 后 `host.lower()` 用于 login / `async_set_unique_id` / `_abort_if_unique_id_configured` / data（config_flow.py 216-239）。
  `test_host_uniqueness_is_case_insensitive` 证明 MyHost.local 与 myhost.local 去重。
- 导入：`import_yaml` → `import_summary`（摘要 + warnings）→ gateway（预填 host）→ tuya → confirm。`parse_import_yaml` 与 Options 共用。
  失败保留输入（add_suggested_values_to_schema）；`read_import_file` 读 /config/zsh_bridge_import.yaml。
- **不连 6668**：flow 期间不创建 TuyaLocal（只有 setup 才建）；confirm 后才 `async_create_entry(title=含 host, data, options)`。
- **reauth**：只问密码（用户名只读 placeholder）；成功 `async_update_reload_and_abort(data=new)`，旧 options 保留。
  **reconfigure**：host 不列为字段（只读占位），username/gw_dev 预填，password/local_key 留空=保持；login 验证后才写 data；失败不覆盖。
- 安全：`_LOGGER` 不打印密码/localKey；`errors` 不回显输入值；测试 `test_passwords_not_in_flow_errors_or_logs`。

### 3.2 Options（config_flow.py 441-876）
- `OptionsFlowWithReload`，无 `__init__` 存 entry，直接用 `self.config_entry`；全流程无 add_update_listener（grep 0）→ 只有一次 reload。
- 菜单 init → params / devices / yaml / close。params 只有 2 个间隔（2–3600 校验）；devices 选择器 8 台 + 新增；
  device_edit 共用 `normalize_device` 校验（无 aid 字段 = aid 不可改）；transport 切换先 confirm，确认后另一侧清空；
  删除有确认步；`_prune_stale_entities` 在 setup 清掉旧平台实体（类型变化也处理）。
- YAML：`parse_import_yaml` → `compare_summary` 预览 → confirm → 整体替换；导出仅 devices+2 参数。
- 校验沿用 validators 的同一批 key；错误保留输入。
- 小偏差见 P2-1（导入轮询区间错误文案）、P2-2（同 cid warning 只落日志）、P3-1（每次保存后结束 Options 流程，设计说可回菜单）。

### 3.3 Coordinator（coordinator.py）
- `KnxCoordinator._async_update_data`：一个 8s tick 只查 `_modules[_poll_index]` 并轮转；`query_knx` None → UpdateFailed；
  GatewayConnectionError → UpdateFailed；GatewayAuthError → ConfigEntryAuthFailed。
- `TuyaCoordinator._async_update_data`：20s 一次 `status_many(sorted cids)`；空 → UpdateFailed；逐 dp 按类型归一（type0→bool，1/2→int；curtain 字符串）。
- 所有阻塞 I/O 走 `hass.async_add_executor_job`；`asyncio.Lock`（每 transport）包住 executor call；Tuya 内 `_io_lock` 仍保留；executor/lock 有测试（线程 id 与并发 max=1）。
- 失败：单次 query None → 实体 unavailable → 下次成功恢复（测试）；auth 失败 → ConfigEntryAuthFailed / reauth；
  写失败 → HomeAssistantError；不乐观写 state（写成功才 `_set_state` + async_update_listeners）。
- 启动：`async_config_entry_first_refresh` → 失败 ConfigEntryNotReady；reload/unload：`async_shutdown` + `gateway.session.close`（executor）+ runtime_data=None。
- 轮询压力：每个 module 每 8s 一次；Tuya 20s 一次；无 per-entity polling；命令后不新增 timer。

### 3.4 实体（entity.py / climate.py / fan.py / light.py / cover.py）
- 8 台：5 ac + dinuan → climate（HVAC 6 模式 / thermostat off+heat），xinfeng → fan（preset low/med/high），light1 → light（ONOFF），curtain → cover。
- DeviceInfo：identifiers {entry_id}_{aid}、name、manufacturer 智好生活、model 类型标签、via_device hub、sw_version；hub = {entry_id}_gateway；registry 8+1。
- unique_id = {entry_id}_{aid}，has_entity_name + name=None；name 变化不改 unique_id；entity_id 不硬编码。
- 状态归一沿用旧 core 语义（truthy / 数值 dp 集合 / curtain 字符串）；缺 dp 保留上次，首次 unknown（不伪造 0/false）；current_temperature=None。
- 服务：climate.set_temperature/ set_hvac_mode / set_fan_mode / turn_on/off；fan.turn_on(percentage,preset_mode,**kwargs) 修复后与 HA 调用签名一致；
  light on/off；cover open/close/stop；错误文案与 ServiceValidationError 覆盖。
- cover stop 用 `_last_is_closed` 保留最近状态（修复后测试 open→stop→close→stop→open）。

### 3.5 必查三项
- **同类交互一致性：通过。** Config Flow 与 Options 的导入路径共用 `parse_import_yaml` / `validate_devices` / 同一 error key；
  device 校验共用 `normalize_device`；文案走 translations，zh/en 两份 key 对齐；两个入口（首次导入 / Options 导入）同一套规则。
- **重复实现收敛：通过（有 P3 建议）。** validators 为唯一校验源；`gateway` / `tuya_local` 是旧代码按设计拷贝（允许）；
  `validators.MESSAGES` 与 zh-Hans 译文同文本双份（给 detail 拼串用，当前一致，但靠人工同步 → P3-2）。
- **无硬编码设计令牌：通过。** HA 原生表单/对话框；无 <style>、无 `--c-`、无 font-family、无 style=、无自定义 CSS（静态测试）。
  所有标签/错误走 translations（zh-Hans / en / strings）。

### 3.6 约束复核
- 无 bemfa / paho / 小爱 / 米家 / 巴法云 / zhsh 字符串（新集成范围 0）；无 MQTT 客户端、无 paho 依赖、无后台 Thread。
- manifest.requirements 只有 `tinytuya==1.22.0`，不列 requests/PyYAML；无 build/前端；hacs.json 合规。
- 旧 `zsh_bridge/` 包不被引（已在仓库整理中删除）；旧 config/secrets 未改；README 顶部主路径已切到 HA（legacy 段随后删除）。
- 未 commit / 未 push（HEAD f58343c）。

## 4. 118 条逐条结果

> 结论列：满足（自动）= 84 项 pytest 断言；满足（静态/代码审）= 静态测试/代码/文档证据；未验证 = 本轮环境无法验证。
> 118 条全部有归类；不通过 0。

### A. 安装与入口（10）

| 编号 | 结论 | 证据 |
|---|---|---|
| **A-01** | 满足（自动） | `test_manifest_and_hacs_json_shape` / `test_manifest_and_minimal_entry`：domain/name/version 1.0.0/documentation/issue_tracker/codeowners/config_flow/integration_type=hub/iot_class=local_polling 齐全；hacs.json name + homeassistant。`v1.0.0` tag 未打（推荐项，未 push）。 |
| **A-02** | 未验证 | HACS 真实端到端安装 / 列表搜索：本机无真实 HA+HACS 实例，仅 hacs.json 结构 + 仓库路径符合。未验证。 |
| **A-03** | 满足（静态/代码审） | `custom_components/zsh_bridge/` 结构 + `hass` fixture 的 `async_get_integration` 能发现并加载（test_smoke）；真实 HA 手动拷入路径/重启未实机。 |
| **A-04** | 满足（静态/代码审） | contract 静态：无 8080 / webui / aiohttp / HTTPServer 残留，manifest 无 MQTT 依赖；一个 host 一个 entry（唯一性测试）。真实重启未实机。 |
| **A-05** | 满足（静态/代码审） | PAGE 之外的旧接口不再存在：无 api/status、api/cmd、api/scan、api/config、无 webui、无 8080；集成不 import 顶层 zsh_bridge 包（静态测试）。 |
| **A-06** | 满足（自动） | `test_manifest_and_hacs_json_shape`：requirements == ['tinytuya==1.22.0'] 精确 pin；不含 requests / PyYAML；无其它依赖、无构建。 |
| **A-07** | 满足（自动） | `test_zh_translations_load_in_ha` + `test_translations_parity_and_no_missing_error_keys`：zh-Hans / en 可被 HA 读入；error key 覆盖、对齐，中文文案。 |
| **A-08** | 未验证 | 依赖安装失败时 HA 日志/半加载状态：未真实模拟（需破坏 manifest 安装环境），未验证。 |
| **A-09** | 满足（自动） | `test_host_uniqueness_is_case_insensitive`：同一 host（含大小写变体）重复添加 → abort already_configured；不创建第二 entry。 |
| **A-10** | 满足（静态/代码审） | 流程只用 Config Flow 的 entry.data/options；`git status config` 无改动（config.yaml / secrets.env 未触）；旧配置只读导入。 |

### B. Config Flow 首次配置（20）

| 编号 | 结论 | 证据 |
|---|---|---|
| **B-01** | 满足（自动） | `test_manual_flow_errors_and_create`：user 菜单 options = manual / import_yaml。 |
| **B-02** | 满足（自动） | gateway step schema：host / username（默认 admin）/ password（TextSelector PASSWORD）；title 文案 `1/2 · 网关连接`。 |
| **B-03** | 满足（自动） | invalid_host：check_host 在 login 前拒绝，`_async_check_login` 不被调用（测试断言）。 |
| **B-04** | 满足（自动） | `cannot_connect` 文案「无法连接网关。请确认 HA 能访问这个地址，且网关已上电。」；停在 gateway 步骤。 |
| **B-05** | 满足（自动） | `invalid_auth` 文案「网关登录失败：用户名或密码不正确。」；停原步骤（测试）。 |
| **B-06** | 满足（自动） | 正确凭据 → gateway.login_checked 通过 → 进入 tuya step；flow 内不建 TuyaLocal / 不连 6668（代码 + 测试）。 |
| **B-07** | 满足（自动） | tuya step 3 字段；开启时缺 gw_dev / local_key 分别报 `gw_dev_required` / `local_key_required`。 |
| **B-08** | 满足（自动） | `test_tuya_disabled_flow_creates_no_tuya_coordinator`：关闭开关跳过必填、不建 TuyaCoordinator、无 6668 请求。 |
| **B-09** | 满足（静态/代码审） | flow 步骤序列 选择方式→gateway→tuya→confirm；无第三凭据/云 MQTT/UID 步骤（源码 + flow 测试的 step 序列）。 |
| **B-10** | 满足（静态/代码审） | translations / flow / DOM 无云 MQTT 文案（banned 静态扫描 0）；确认前只差网关+Tuya 凭据。 |
| **B-11** | 满足（静态/代码审） | 无 paho/mqtt import、无客户端、无 `Thread(`；requirements 无 MQTT（`test_no_background_thread_or_mqtt_client_created`）。 |
| **B-12** | 满足（自动） | `test_import_flow_creates_8_devices`：粘贴 config.yaml → 摘要 8 台 + 8/20 秒 → gateway host 预填 → 创建 8 台。 |
| **B-13** | 满足（自动） | `test_import_errors_keep_flow_alive`：invalid_yaml / invalid_import / invalid_devices，输入保留（suggested values）。 |
| **B-14** | 满足（自动） | `test_import_from_file_path`：/config/zsh_bridge_import.yaml 勾选读取与粘贴等价。 |
| **B-15** | 满足（自动） | 空设备 confirm placeholder「设备表为空：…」；0 设备可创建 entry（confirm 测试）。 |
| **B-16** | 满足（自动） | confirm placeholders：网关 host、登录通过、zigbee 已启用（gw_dev 末 4 位）/未启用、设备数 KNX/Zigbee 拆分；`test_confirm_placeholders_do_not_leak_password_or_localkey`。 |
| **B-17** | 满足（自动） | confirm → async_create_entry；setup 调 async_config_entry_first_refresh；失败 → ConfigEntryNotReady（test_first_refresh_failure_not_ready）。 |
| **B-18** | 满足（自动） | `test_setup_8_devices_and_services`：8 台 + hub；实体 Counter == {climate:6, fan:1, light:1}。 |
| **B-19** | 满足（自动） | `test_cancel_flow_leaves_no_entry_or_leftover`：取消不建 entry、无残留 coordinator/session。 |
| **B-20** | 满足（自动） | `test_translations_have_all_error_keys` + static：所有 error key 在 zh-Hans/en 存在。 |

### C. Reconfigure / Reauth（8）

| 编号 | 结论 | 证据 |
|---|---|---|
| **C-01** | 满足（自动） | `test_reconfigure_prefill_and_blank_keeps_values`：reconfigure 回填 username/gw_dev，host 只读占位，password/localKey 不显示（留空保持）。 |
| **C-02** | 满足（自动） | reconfigure 改密码 → login 成功 → async_update_reload_and_abort(data=new) → reload；轮询恢复（test_flow_gaps）。 |
| **C-03** | 满足（自动） | `test_reconfigure_wrong_auth_keeps_entities`：invalid_auth 留表单，旧 data 不覆盖，实体不动。 |
| **C-04** | 满足（自动） | reconfigure schema 无 host 字段（占位显示 host）；unique_id=host；同 host 重复添加 abort。 |
| **C-05** | 满足（自动） | `test_reconfigure_enables_tuya_and_creates_light_entity`：补 local_key/gw_dev → reload 后 TuyaCoordinator + light 实体、可控制。 |
| **C-06** | 满足（自动） | `test_auth_failure_reauth_success_reloads_and_keeps_options`：reauth 只有密码输入（用户名占位）；成功后 reload，输错留 reauth。 |
| **C-07** | 满足（自动） | reauth/reconfigure 后 options 保留（同用例断言）；data 更新。 |
| **C-08** | 满足（自动） | `test_passwords_not_in_flow_errors_or_logs` + caplog 检查：错误/日志不含密码/localKey。 |

### D. Options：参数 / 设备表（22）

| 编号 | 结论 | 证据 |
|---|---|---|
| **D-01** | 满足（自动） | options init menu = params / devices / yaml / close（测试流程进入各分支）；无云 MQTT 菜单。 |
| **D-02** | 满足（自动） | `test_params_validation_and_reload`：仅 gateway_poll_interval / tuya_poll_interval 两字段；无 mqtt/web/云字段。 |
| **D-03** | 满足（自动） | 轮询 1 / 3601 → 字段错误 `轮询间隔需为 2–3600 的整数。`（test_validators + options 测试）；无端口字段。 |
| **D-04** | 满足（自动） | `test_params_validation_and_reload`：保存后 option 更新并 reload，新 coordinator update_interval 生效。 |
| **D-05** | 满足（自动） | `test_device_selector_lists_all_devices_plus_new`：selector 8 台 + ➕ 新增设备；编辑表单含 aid/type/transport 摘要 placeholders。 |
| **D-06** | 满足（自动） | `test_add_device_tuya_then_edit_knx` 等：新增 Zigbee → reload 出实体，可控制。 |
| **D-07** | 满足（自动） | `test_add_knx_device_via_options`：填 name/aid/module/state_dp/temp_dp/min/max + 映射 YAML → 保存成功出实体。 |
| **D-08** | 满足（自动） | `test_knx_validation_errors_in_options`：DP 重复 / 空映射 / addr 非法等文案。 |
| **D-09** | 满足（自动） | state_dp / temp_dp 不在 knx 键、temp_min≥temp_max → 对应文案（options 测试）。 |
| **D-10** | 满足（自动） | 缺 cid / dp 非数字 → 对应文案；同 cid 多 aid → warning 不阻断（caplog 断言，仍保存 9 台）。注：warning 仅日志（P2-2）。 |
| **D-11** | 满足（自动） | `test_existing_device_has_no_aid_field`：已有设备无 aid 字段（占位显示）；重复 aid → `aid 已存在：{aid}。`。 |
| **D-12** | 满足（自动） | `test_transport_switch_requires_confirm_then_clears`：先 confirm step，确认后另一侧清空；取消回 devices 菜单不变。 |
| **D-13** | 满足（自动） | `test_delete_device_confirm_and_entity_removed`：确认步骤 → 删除 → reload 后实体消失；无主题引用分支。 |
| **D-14** | 满足（自动） | `test_import_flow_creates_8_devices` / validators：8 台原字段（module/state_dp/temp_*/knx 或 cid/dp）完整保留。 |
| **D-15** | 满足（静态/代码审） | `test_option_and_data_keys_are_exactly_the_minimal_set`：OPTION_KEYS 恰 3 个，DATA_KEYS 恰 5 个，无 topics/mqtt。 |
| **D-16** | 满足（静态/代码审） | 无云 MQTT 主题列表/表单/菜单；`topic` 不在 option keys，设备删除无主题引用逻辑。 |
| **D-17** | 满足（自动） | `test_yaml_preview_not_applied_until_confirm_and_abort_keeps_state`：先摘要（新增/修改/删除+轮询），确认才替换；取消不变。 |
| **D-18** | 满足（自动） | `test_export_roundtrip` / `test_yaml_export_and_import_confirm`：导出只含 devices + 2 参数；无凭据/topics；往返一致。 |
| **D-19** | 满足（自动） | `test_params_save_keeps_entity_ids` / `test_reload_rebuilds_runtime_and_keeps_entity_ids`：reload 后 entity_id 不变，新/删设备生效。 |
| **D-20** | 满足（自动） | `test_options_validation_keeps_typed_input`：校验错误字段下/表单 error，已填内容保留。 |
| **D-21** | 满足（静态/代码审） | options 各 step schema 无 password/local_key 字段；密码只在 reconfigure/reauth。 |
| **D-22** | 满足（自动） | `test_close_and_readonly_error_flow`：完成/关闭不改 options 结构；再开仍显示已保存值。 |

### E. 实体映射（22）

| 编号 | 结论 | 证据 |
|---|---|---|
| **E-01** | 满足（自动） | `test_setup_8_devices_and_services`：Counter {climate:6, fan:1, light:1}，无 number/switch/sensor 重复实体。 |
| **E-02** | 满足（自动） | device registry 8 + hub；identifiers {entry_id}_{aid}、name、manufacturer 智好生活、model 类型标签、via_device hub（测试断言）。 |
| **E-03** | 满足（自动） | all has_entity_name==True；_attr_name=None；unique_id=f'{entry_id}_{aid}'；改名不改 unique_id。 |
| **E-04** | 满足（自动） | CoordinatorEntity 默认 available=last_update_success；`test_update_failed_then_recover` / tuya failure → unavailable → 恢复。 |
| **E-05** | 满足（自动） | ac1 hvac_modes [off,auto,cool,dry,heat,fan_only]、fan_modes [low,medium,high]（测试断言）。 |
| **E-06** | 满足（自动） | climate.set_temperature → controlKnx 12/4/0, type 2, 26；state.temperature 26（测试断言）。 |
| **E-07** | 满足（自动） | set_hvac_mode cool → dp1 true + dp4=3；off → dp1 false；非法 mode 被拒（测试）。 |
| **E-08** | 满足（自动） | set_fan_mode('medium') → dp5=3；未知值 fan_mode=None 不报错。 |
| **E-09** | 满足（自动） | turn_on/off → dp1 true/false；超界 15/33 → ServiceValidationError 且无请求（类型来自 HA schema，文案为 HA 默认）。 |
| **E-10** | 满足（自动） | dinuan：hvac_modes off/heat；set_temperature → 11/0/18 type 2；min/max 5/35；无 fan_mode。 |
| **E-11** | 满足（自动） | xinfeng fan：dp39 on/off；preset_modes low/medium/high；set_preset_mode high→102=5、low→1、medium→3；turn_on 服务含 preset/无效 preset。 |
| **E-12** | 满足（自动） | light1：light.turn_on/off → cid dp25 true/false；无 brightness（color_mode ONOFF）。 |
| **E-13** | 满足（自动） | curtain → cover：open/close/stop → dp1 'open'/'close'/'stop'；device_class curtain（test_cover_curtain_and_attributes）。 |
| **E-14** | 满足（自动） | cover 无 position/tilt；stop 保持最近 open/closed（test_cover_stop_keeps_last_state：open→stop→close→stop→open）。 |
| **E-15** | 满足（自动） | 首次未 poll 的 ac2/ac3 为 unknown（test_initial_unknown_then_populated_by_rotation），不是 off。 |
| **E-16** | 满足（自动） | 改名 reload 后 friendly_name 新名，unique_id / entity_id 不变（test_rename_device_via_options_updates_friendly_name_only）。 |
| **E-17** | 满足（自动） | 删除后实体消失；重建同 aid → unique_id 相同（test_delete_and_readd_same_aid_keeps_unique_id）。 |
| **E-18** | 满足（静态/代码审） | 无 MQTT discovery / zhsh topic：banned 静态扫描 0、无 mqtt 依赖、无 ha_mqtt 文件。 |
| **E-19** | 满足（自动） | `test_entity_attributes_contain_no_raw_dps_or_secrets`：attrs 无 dps/zsh_dps、无密码/localKey。 |
| **E-20** | 满足（自动） | device registry：8 台 device + hub via_device，manufacturer/model 有值（test_setup_entities 断言）。 |
| **E-21** | 满足（自动） | 标准服务 climate/fan/light/cover 被测试调用（无自定义 service 依赖）。 |
| **E-22** | 满足（自动） | reload（test_reload_rebuilds_runtime_and_keeps_entity_ids）后 entity_id 集合/实体数一致；unique_id 稳定。 |

### F. 轮询 / 错误 / 并发（14）

| 编号 | 结论 | 证据 |
|---|---|---|
| **F-01** | 满足（自动） | KnxCoordinator / TuyaCoordinator 两个；update_interval 8 / 20s；仅 KNX 时无 Tuya coordinator，空 coordinator 不请求。 |
| **F-02** | 未验证 | 60 秒真实计时窗口未量（time-travel 不对真实 loop）；已验证每轮只查一个 module 并按序轮转 + interval 值。 |
| **F-03** | 满足（静态/代码审） | 所有实体继承 CoordinatorEntity，由 coordinator 一次刷新广播；无 per-entity polling（代码）。 |
| **F-04** | 满足（自动） | test_first_refresh_failure_not_ready：首轮失败 → ConfigEntryNotReady，无 unhandled exception。 |
| **F-05** | 满足（自动） | test_update_failed_then_recover：query_knx None → UpdateFailed → 实体 unavailable，下次成功恢复。 |
| **F-06** | 满足（自动） | test_auth_failure_starts_reauth：ConfigEntryAuthFailed → reauth 入口。 |
| **F-07** | 满足（自动） | test_write_failure_raises_home_assistant_error：写失败抛 HomeAssistantError，不改 state。 |
| **F-08** | 满足（静态/代码审） | 无额外 timer；命令成功只 _set_state + async_update_listeners；定时轮询仍 8s/20s。 |
| **F-09** | 满足（自动） | `test_executor_offload_and_async_lock_serializes_commands`：query 在 executor 线程 id；慢 control 下 event loop 未阻塞。 |
| **F-10** | 满足（自动） | 同 transport 的 asyncio.Lock：并发命令 active max==1（测试）；requests.Session / tinytuya 经 _run 串行。 |
| **F-11** | 满足（自动） | reload 用例：旧 gateway.session.closed≥1，旧 runtime 被替换；async_unload_entry 走 _async_cleanup + coordinator.async_shutdown。 |
| **F-12** | 满足（静态/代码审） | reload 走 async_unload_entry→async_setup_entry，旧 coordinator 先 shutdown；无 add_update_listener 双触发（grep 0）。 |
| **F-13** | 满足（自动） | 改 interval 保存 → reload 后 coordinator.update_interval 新值（test_params_validation_and_reload）。 |
| **F-14** | 满足（自动） | 只有 KNX 设备时 tuya_coord is None、无 Tuya 请求（test_only_knx_devices_no_tuya_coordinator_or_tuya_requests）。 |

### H. 迁移 / 回滚（14）

| 编号 | 结论 | 证据 |
|---|---|---|
| **H-01** | 满足（静态/代码审） | design §10.1 映射表与实现 data/options 键一致（host/username/password/gw_dev/local_key；2 间隔 + devices；mqtt/web 丢弃）。 |
| **H-02** | 满足（自动） | test_import_flow_creates_8_devices：旧 config.yaml 直接粘贴导入 8 台，忽略 mqtt/web 段。 |
| **H-03** | 满足（自动） | options 中无 mqtt/web；export YAML 只含 gateway.poll_interval/tuya.poll_interval/devices。 |
| **H-04** | 满足（静态/代码审） | README / docs/design.md 写清顺序：装集成→停旧 bridge→建 entry→验证→清 discovery（README 顶部 + §10.2）。 |
| **H-05** | 满足（静态/代码审） | README 有两条路径的 stop 命令（docker compose stop / docker stop）、docker ps 确认、docker update --restart=no。 |
| **H-06** | 满足（静态/代码审） | README / design §10.4 写明同 localKey 双连风险与“先停旧”；写明旧 bridge 云入口随之停用。 |
| **H-07** | 满足（静态/代码审） | 文档写明清旧 MQTT discovery（MQTT 设备删 zhsh_* / retained），清完无 zhsh_* 旧实体。 |
| **H-08** | 满足（静态/代码审） | git status --short config → 空；旧 config.yaml / secrets.env 未改（本轮只读导入）。 |
| **H-09** | 满足（静态/代码审） | README/design 回滚步骤：删 entry → docker compose up -d zsh-bridge → 8080 与旧 discovery 恢复。 |
| **H-10** | 满足（静态/代码审） | 文档明确回滚后不要保留 HA zsh_bridge entry，避免双连。 |
| **H-11** | 满足（静态/代码审） | 文档写明安装集成后不建 entry → 停旧 → 建 entry → 实体出现（无需 scan）。 |
| **H-12** | 满足（静态/代码审） | 文档说明旧镜像/旧部署目录保留、不删，供回滚。 |
| **H-13** | 满足（静态/代码审） | design §9.3 / README 列明旧 Web 5 视图 / 扫描 / MQTT discovery / /api/* 不再使用，旧 116 条不再作为契约。 |
| **H-14** | 满足（静态/代码审） | README 有 docker exec -it <ha容器> sh -c 'nc -vz 192.168.1.2 6668' / wget 检查，并标为待用户验证。 |

### R. 通用约束（8）

| 编号 | 结论 | 证据 |
|---|---|---|
| **R-01** | 满足（自动） | manifest requirements 精确 `tinytuya==1.22.0`；无其它依赖、无 npm/前端 bundle/build（contracted 测试）。 |
| **R-02** | 满足（静态/代码审） | 阶段 1 只有 docs/design.md 变更（阶段记录）；本轮验收只写 docs/acceptance.md，未改产品代码、未 commit/push。 |
| **R-03** | 满足（静态/代码审） | 无云服务 / 无 MQTT 客户端 / 无主题映射；运行期只访问网关 HTTP 与 6668（静态扫描 + 无 mqtt 依赖）。 |
| **R-04** | 满足（自动） | 密码不进日志/错误（test_passwords_not_in_flow_errors_or_logs）；attrs 不含凭据（test_entity_attributes_contain_no_raw_dps_or_secrets）；导出无凭据。 |
| **R-05** | 满足（静态/代码审） | 集成代码无 `import zsh_bridge`（静态测试）；旧包只在仓库；HA loader 只加载 custom_components。 |
| **R-06** | 满足（静态/代码审） | 无 <style>/--c-/font-family/style=/CSS（静态测试）；全部走 HA 原生表单/对话框 + translations。 |
| **R-07** | 满足（静态/代码审） | validators 单一来源：Config Flow 导入与 Options 导入共用 parse_import_yaml / normalize_device / 同一错误 key；options 设备编辑同一 validator。 |
| **R-08** | 满足（静态/代码审） | design §13 / 本报告 §6 如实列未验证；README「未验证」段。 |

## 5. 复核中发现的问题

### P2（不阻断本轮；建议下一轮修）
1. **P2-1 导入时 poll_interval 缺失 / 越界 → 误导性的错误文案** — `custom_components/zsh_bridge/validators.py:421-431` 对 poll_interval 越界/缺失抛
   `ImportProblem("invalid_import", "轮询间隔需为 2–3600 的整数。")`；但 `translations/zh-Hans.json` 的 config.error.invalid_import 是
   「导入内容里没有 devices 列表（或不是列表）。请粘贴完整 config.yaml。」且没有 `{detail}` 占位 → 用户看到错误原因错位、detail 丢失（Config Flow 与 Options 导入同）。
   另外旧 config.load() 会给缺失的 poll_interval 补默认 8/20，而这里缺失会直接报错（老配置如果省略这两项就导不进来）。
   建议：给 config 增加 `invalid_interval` 错误 key（或复用 options 的）并带 detail；缺失时回落默认值 8/20 更贴近旧 config.load 语义。
   桥验探针（HA venv 直接调 `v.parse_import_yaml`）：删掉 config.example 的 gateway/tuya.poll_interval → `ImportProblem invalid_import | 轮询间隔需为 2–3600 的整数。`；
   `gateway.poll_interval=9999` → 同样 `invalid_import | 轮询间隔需为 2–3600 的整数。`。而 config 的 `invalid_import` 译文为「没有 devices 列表…」且不含 detail。
2. **P2-2 同一 cid 多 aid 的 warning 只在日志，不出现在 Options UI** — `config_flow.py:772-777` 仅 `_LOGGER.warning(...)`；
   design §7.3 把「同一 cid 已被 N 个 aid 使用，确认是否多回路。」列为 Options 校验文案，D-10 也要求 warning 但不阻断。
   建议把该 warning 放进表单 description_placeholders / 结果提示。功能上不阻断已满足（测试断言 caplog）。

### P3（记录，后续可收敛）
1. **P3-1 Options 每次保存即结束流程**：设计 §7.1 写「每次修改提交完成后回到菜单（HA OptionsFlow 可循环）」；实现各 step `async_create_entry` 直接结束，需重新点配置进入下一个编辑器。功能正确，非清单项。
2. **P3-2 validators.MESSAGES 与 zh-Hans 错误文案双份**（`validators.py:29-59` vs translations；除 `{...}` 转义外一致）——当前无漂移，建议加文本一致性测试或单一来源。
3. **P3-3 `invalid_devices` 文案少了设计的「（共 N 条）」**：`validators.py:419` 只带第一句；设计 §4.4 文本含总数。
4. **P3-4 `async_step_close` 用 `async_create_entry(data=self._options())`**：虽然值未变，但 OptionsFlowWithReload 会触发一次 reload（无害）。
5. **P3-5** A-01 的「version 与 tag 对齐（推荐 v1.0.0）」未打 tag（未 push，推荐项不阻塞）。
6. **P3-6** 设置失败后 `entry.runtime_data` 指向已 cleanup 的 runtime（HA 重试会覆盖）；仅观察项。

## 6. 未验证清单（如实标注）

- **A-02** HACS 真实端到端安装 / 列表搜索；**A-08** manifest 依赖安装失败的真实 HA 行为 —— 无真实 HA+HACS 实例。
- **F-02** 真实 60 秒计时窗口（只自动验证「每次只查 1 个 module + 轮转 + interval 值」）。
- **真实网关** `queryKnx` / `controlKnx` / `loadModules` / `subdev_query` 返回形状与耗时（沿用旧阶段未验证）；
  HA 2026.8.3 + Python 3.14.2 下的真实 KNX HTTP 操作。
- **真实 Tuya 6668 并发**、HA reload 时真实连接清理；tinytuya 1.22.0 在 HA 依赖下只验 import。
- **HA Docker 网络**到网关 80 / 6668 的连通性；Docker daemon 本机没跑。
- **hassfest / HACS action 真实校验**；真实 HA UI 渲染/浏览器翻译显示；exact entity_id 中文 slug。
- **旧 MQTT retained discovery 清理实况**；真实 HA 重启后实体数保持不变（只有 reload 测试）。
- 其它 design §13 所列：`current_temperature` 无 DP（不伪造）、`queryKnx` mode/fan DP 值语义来源 config 注释、动态设备表 UX 等。

## 7. 结论

**通过（P0 = 0，P1 = 0）。** 118 条清单：115 条有满足证据（自动 83 + 静态 32），3 条未验证（A-02 / A-08 / F-02）；不通过 0。
84 项 pytest 全绿（2.62s；当时测试目录，现 `tests/` 117 项）、旧 standalone 153 项 unittest 全绿（整理时已删）；无 bemfa / paho / MQTT 残留；manifest 仅 tinytuya==1.22.0；
必查三项通过；未 commit / 未 push。

遗留 P2 2 项（导入轮询区间错误文案、同 cid warning 不在 UI 展示）与 P3 6 项不阻断本轮；§6 未验证项如实保留。
