# zsh_bridge 自动化测试

阶段 3（测试）从零建立。只用标准库 `unittest` + 项目已有依赖；**不新增依赖、不改业务代码**。
全部用例用 `config/config.example.yaml` 的临时副本 + fake gateway/tuya/HA/巴法云；**不碰**
`config/config.yaml` / `config/secrets.env`，不连真网关。HTTP 测试起真实 `WebUI`，端口用
临时端口（内存里把 `web.port` 改成 0，不改磁盘配置）。

## 怎么跑

在项目根目录：

```bash
# 全量（含 WKWebView 前端关键路径；macOS 约 65 s）
.venv/bin/python -m unittest discover -s tests -v

# 分模块
.venv/bin/python -m unittest tests.test_config_store -v   # 57
.venv/bin/python -m unittest tests.test_scanner -v         # 26
.venv/bin/python -m unittest tests.test_parsers -v         # 23
.venv/bin/python -m unittest tests.test_http_api -v        # 24
.venv/bin/python -m unittest tests.test_page_static -v     # 13
.venv/bin/python -m unittest tests.test_delivery_guards -v # 5
.venv/bin/python -m unittest tests.test_frontend_wk -v     # 5（约 50 s）
```

2026-12-19 阶段 3 实测：**Ran 145 tests in 62.373s — OK**（exit 0）。
P2 回归补 8 条后：**Ran 153 tests in 63.382s — OK**（改名 warning 两轮修复后全量复跑；`docs/acceptance.md` 记录 63.064s OK）。

- `test_frontend_wk` 需要 macOS + clang（用系统自带 WebKit 编译 `tests/wk_runner.m` 到临时目录）。
  非 macOS / 没有 clang 时整类 `skip`，不报失败。
- `test_page_static` 的 JS 语法检查用系统自带 JavaScriptCore `jsc`；
  找不到 `jsc` 时该条 `skip`。
- chmod 444 / 555 的 readonly 用例在 root 下自动 `skip`（root 仍能写，无法模拟只读）。

## 各文件覆盖

| 文件 | 覆盖 |
|---|---|
| `support.py` | 临时 config、fake gateway/tuya/HA/巴法云、内嵌 HTTP 客户端、`start_ui_server` |
| `test_config_store.py` | 含 8 条 `AidRenameWarningRegressionTests`；`params` 10 白名单字段边界；devices 校验（aid 格式/唯一、name、type、KNX 映射/addr/type/state_dp/temp_dp/温度区间/重复 DP、cid/dp/state_dp）；topics 校验（topic 唯一/非法字符、device 存在、6 种 kind、dp 可选、后缀 warning）；400 逐字段 errors、409 stale rev、未知 section；成功保存后 rev 变化、`.bak` 字节等于旧文件、新 YAML 有效、其它 section 保留、泄漏临时文件清理；io_error（mock os.replace）；并发同 rev 一胜一冲突；chmod 444/555 readonly；`shadowed`（env/secrets.env/缓存）；JSON 不泄漏凭据；不改内存 cfg / 不动 secrets.env |
| `test_scanner.py` | idle → running → done；partial（source 失败 / 逐项 dps 失败）、error；running 重复 start 不重开（只调一次网关）；`online:null` 原样保留（与 False 区分）；cid/module → aids 匹配（同 cid 多 aid）；未桥接排前；name 回退；snapshot deepcopy 且不产生 I/O；不写 `core.state` / 不动 `last_knx_poll` / `last_tuya_poll`；deadline 透传、fallback `status` 循环超时标「扫描超时」、`budget_s=0`；旧接口 `load_modules()` / `online_nodes()` 回退；`json_safe` |
| `test_parsers.py` | `parse_load_modules_data` 防御式解析（list/wrapper/children/mapping/JSON 串/别名键/坏格式报错 ≠ 空结果）；`_parse_online_tokens`；`TuyaLocal.scan_status` 的 deadline/异常结果（注入假 tinytuya，不走网络） |
| `test_http_api.py` | `GET /` 是新 UI；`/api/status` 旧顶层键与 links/devices/topics 字段；`/api/cmd` 旧 `{ok,aid,dp,value}` 与布尔字符串化；`/api/scan` idle/GET 不触 I/O/POST 202/重复 200→done/partial/error、扫描不动 config 与 core.state；`/api/config` GET 形状与 rev；POST params/devices/topics 成功、400、409、500 readonly、未知 section、坏 JSON、>512KB body、客户端 path 被忽略；响应不含 secrets |
| `test_page_static.py` | `:root` 恰好 19 个 `--c-*`（按 §3.1 裁决，原「20」是笔误）且值匹配设计；`:root` 外无裸 hex；其余设计令牌齐全；无 `alert(`/`confirm(`；无外链资源；无密码输入框/`_secrets`；5 个导航顺序与短标签；关键文案锚点；a11y 标记；JS 语法用 `jsc` 编译通过 |
| `test_delivery_guards.py` | `docker-compose.yml` 的 `./config:/config` 已可写（无 `:ro`）；`.gitignore` 覆盖 `.bak`/临时文件；README 写了 `/api/scan` `/api/config` 与保存行为；未新增 Python 依赖；`__main__` 传 `config_dir` 且按 `gw_local_key` 建 TuyaLocal |
| `test_frontend_wk.py` | 真 WKWebView（1440×1000）跑：现状 8 卡 / 5 链路 / 侧栏 232 / 无横滚 → 聚焦设温输入改 28 后等 3.6 s 仍是 28（3 秒轮询不覆盖）→ 点导航进扫描（进入不自动 POST）→ 点开始扫描（running 按钮禁用、计时 `mm:ss`、约 1 s 轮询）→ done（5/3/2 摘要、3 在线 2 未知 0 离线、筛选计数）→ 「去桥接」带入页（横幅、cid 只读、dp 空、候选 dps、未填 aid 保存禁用、带入前无 POST）→ 设置页 10 字段、7 凭据名、无 secret、前端校验、首次保存确认 → 成功横幅/toast/落盘/`.bak` → 409 冲突横幅/保存禁用/重新载入 → 500 readonly 横幅（该分支用 page 内替换 fetch 模拟）→ 390 手机（侧栏隐藏、tabbar 60、5 短标签、输入 16px/≥44、无横滚）→ 360/390/768/1024/1440 五宽度五视图无横向滚动、侧栏 232/72/隐藏。`wk_runner.m` 在页面 document-start 注入 `window.__fetchLog` 记录 fetch 方法与时间 |

## 没覆盖 / 未验证（如实标注）

- **真实设备**：真实网关 `loadModules` / `subdev_query` 的返回形状与耗时、真实 Tuya 6668 并发锁、
  真实 KNX 控制/轮询、真实 HA discovery / 巴法云 MQTT —— 全程 fake，**未验证**。
- **真实 NAS / Docker**：compose `:rw` 挂载、文件属主/权限（NAS 用户 UID 是否可写）、容器重启后生效 —— **未验证**。
- **真实浏览器**：只在 macOS WKWebView 上自动跑（桌面 1440、手机 390、360/768/1024）；
  真手机 Safari、触屏手势、读屏软件、完整键盘 Tab 顺序 —— **未验证**。
- **前端未自动化分支**：桥接设置完整增删改/传输切换/删除引用阻止、巴法云主题 CRUD/对话框、
  现状页设备控制失败内联错误/温度步进/日志滚动与筛选/3 秒刷新不覆盖输入等、
  scan 的 partial/error UI 态（后端状态与 HTTP 已测，页面分支未跑）、
  服务端 400 `errors[].field` 映射到字段下方（客户端校验已跑）、IO/网络失败横幅、只读首屏横幅。
  这些由桥栈先前 WK 自测覆盖过，但**本次自动化未覆盖，不算本次已验证**。
- **扫描时间**：45–60 秒真实预算只验证了 deadline 机制（0 预算、假 clock），未实测真实耗时。
- **并发**：只测了 config_store 同 rev 并发与 scanner 重复 start；真实 6668 并发未测。
- **全部 116 条验收**：本次只按分工测扫描接口、config 读写、旧 API 兼容、新 UI 关键路径；
  116 条全量由阶段 4 桥验执行。
- **root 用户下 readonly 用例**自动 skip（本机非 root 已跑）。

## 本轮发现的问题（未改产品代码）

### 已修：`validate_devices`「改 aid」warning 按数组下标比较导致删除/重排误报（P2）

桥栈已改为 aid 集合差（removed × added）配对。回归用例见
`AidRenameWarningRegressionTests`（8 条）：删除 ac5 → `[]`；倒序/中间项挪到最前 → `[]`；
真改名 ac2→ac2x → 正确 exact 文案；重排+改名 → 只报真改名；两处改名 → 两对都正确；
新增设备（append / 插到最前）→ `[]`；改名+删除（删的在改的后面）→ 正确。

### 已修（第二次）：改名 + 删除同时的配对误报（P2 边界）

第一版修复（aid 集合差 + 顺序 zip）在「删除 ac5 且 xinfeng→xin2」时仍会把已删的 ac5 配给 xin2。
桥栈随即改为**设备指纹**配对：KNX 用 `module + sorted(knx dp → addr,type)`，Zigbee 用 `cid + dp`；
指纹在 removed 或 added 中不唯一时不配对（宁可不报，不误配）。

验证：删除 ac5 → `[]`；倒序/中间项挪最前 → `[]`；真改名 ac2→ac2x → 正确文案；
重排+改名 → 只报真改名；两处改名 → 两对正确；新增设备 → `[]`；
**删除 ac5 + xinfeng→xin2 → `['aid xinfeng → xin2：修改 aid 会改变 HA 实体 topic。']`**；
删除 + 新增无关设备 → `[]`。
用例见 `AidRenameWarningRegressionTests`（8 条）；P2 修复后全量 153 项 OK。
