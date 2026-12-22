# HA 2026.8.3 集成自测（桥栈）

**环境**：`/tmp/ha_test_venv`
（Python 3.14.2 · homeassistant 2026.8.3 · pytest-homeassistant-custom-component 0.13.357 ·
pytest 9.0.3 · habluetooth 6.26.5；`tinytuya==1.22.0`）

**运行**（在仓库根）：

```bash
/tmp/ha_test_venv/bin/python -m pytest -q tests_ha
# 32 passed in ~1.1s
```

`tests_ha/pytest.ini` 设 `asyncio_mode = auto`；`conftest.py` 把仓库根加入 `sys.path`、
启用 `enable_custom_integrations`。全部网络用 fake（`fakes.py`）——不连真网关。

## 覆盖

| 文件 | 内容 |
|---|---|
| `test_smoke.py` | manifest/version/requirements；HA 加载集成；空设备 entry 可 setup/unload；中文 `config` / `options` 翻译运行期可加载 |
| `test_validators.py` | config.example 8 台设备规范化；`parse_import_yaml`（正常 / invalid_yaml / invalid_import / invalid_devices / 忽略 mqtt+web）；导出→导入往返；KNX YAML 往返 + 非法 addr/type/DP/重复 DP；轮询边界 2–3600；host 校验；state_dp/temp 校验；同 cid warning 不阻断 |
| `test_config_flow.py` | user 菜单；手动 flow 全程（invalid_host 不发请求 / cannot_connect / invalid_auth / tuya 缺字段 / confirm / create_entry）；同 host abort already_configured；粘贴导入（摘要、host 预填、8 devices/8/20、无 bemfa 字段）；三类导入错误保输入；读 `/config/zsh_bridge_import.yaml`；reconfigure（host 只读占位、错误不写入、成功更新 data 保留 options）；reauth 只问密码；所有用到的 error key 在 zh/en 翻译中存在 |
| `test_setup_entities.py` | 8 台设备 setup：6 climate / 1 fan / 1 light；device registry 9 条（8 + hub）via_device；unique_id；首次刷新只查 module 255；ac1 状态来自 dp；`climate.set_temperature` → `controlKnx(12/4/0,2,27)`；set_hvac_mode / set_fan_mode / 越界温度不请求；6 次 refresh 轮完 7 个 module 再回 255；fan preset → dp102；dinuan；light → set_dp `25`；unload 关 session；UpdateFailed → unavailable → 恢复；首次刷新失败 → SETUP_RETRY（ConfigEntryNotReady）；只有 Tuya 设备时无 KNX coordinator；cover open/close/stop + device_class；auth 失败触发 reauth flow；写命令失败抛 HomeAssistantError 不改状态 |
| `test_options_flow.py` | init 菜单 4 项；params 校验 + 保存后 reload 生效（间隔 11/25）；设备表选择器 + 新增 Tuya 设备（重复 aid / 坏 dp 报错 → 成功 → reload → 新实体）；编辑 ac1（坏 addr / state_dp 不在映射报错 → 改名成功）；删除设备确认 → 实体从注册表消失；YAML 导出（无凭据、字段只 devices+2 参数）→ 改轮询导入 → 摘要 → 确认；非法 YAML 留表单；切换传输确认（取消 / 确认后清空旧侧字段再填 KNX）；close 不改 options |

## 未覆盖（如实）

- 真实 HACS 安装、真实 HA UI 的前端渲染/DOM、真实翻译在浏览器的显示（仅验证后端翻译加载）。
- 真实网关的 `loadModules` / `queryKnx` / `subdev_query` 形状、真实 6668、真实并发 / reload 时序。
- Docker HA 网络到网关 80 / 6668；Docker daemon 本机未运行。
- HA 内置 hassfest/HACS 校验动作；只有 manifest/translations JSON 的本地断言。
- 真实 60 秒计时轮询（只验证了每 refresh 只查一个 module 且按 module 轮转）。

## 桥测独立补测（阶段 3，52 项）

桥栈原 32 项之外，桥测新增 5 个文件（共 52 项）：
`test_contract_static.py`、`test_flow_gaps.py`、`test_options_gaps.py`、
`test_entity_gaps.py`、`test_protocol_gaps.py`。

```bash
/tmp/ha_test_venv/bin/python -m pytest -q tests_ha
# 84 passed（桥栈修复 3 缺陷后复验）
```

首轮实测发现的 3 个缺陷（曾作为失败用例留证，桥栈修复后已全部转绿；未改产品代码）：
`test_fan_turn_on_service`（P1 · ZshFanEntity.async_turn_on 签名与 HA 2026.8.3 不兼容）、
`test_cover_stop_keeps_last_state`（P2 · stop 后状态 unknown）、
`test_host_uniqueness_is_case_insensitive`（P2 · host unique_id 未 lower）。
完整证据与 118 条覆盖归类：`docs/ha-test-report.md`。
