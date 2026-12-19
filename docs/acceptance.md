# zsh_bridge Web 控制台改版 + 网关设备扫描 · 最终验收报告

- 验收人：桥验（阶段 4 · 验收）
- 日期：2026-12-19
- 基线：`git 845a3c2`（未 commit / 未 push，所有改动留在工作区）
- 验收依据：用户需求 + `docs/design.md` §7 的 116 条可判定验收清单
- **结论：通过。P0 = 0，P1 = 0。** 遗留 P2/P3 与未验证项见 §6 / §7（不阻断本轮）。

两种已裁决口径按群内记录执行：G-01 以 §3.1 的 19 个 `--c-*` 为准（「20 个」是笔误，文档已勘误）；
S-17 按服务端内存快照语义（刷新浏览器/重入 #/scan 仍读同一份快照）。

## 0. 覆盖统计（116 条）

| 证据级别 | 条数 | 说明 |
|---|---:|---|
| 自动化断言（`tests/` 153 项内） | 33 | test_page_static / test_http_api / test_frontend_wk / test_config_store / test_scanner 等直接断言 |
| 桥验本次 WKWebView / HTTP 抽查 | 29 | 桥验临时脚本（未入库）：桥接改删、主题对话框、partial 态、设温校验、宽度等 |
| 代码 / 静态审 | 54 | 逐条对码与静态检查；未单独实机触发（已在 §7 如实标注） |
| **不通过 / 未实现** | **0** | — |
| **合计** | **116** | G15 + O20 + S20 + B21 + M15 + P13 + R12 |

关键 21 条（G-01、G-05、G-06、G-11、G-13、G-14、O-08、O-11、O-18、O-19、S-01、S-03、S-07、S-11、S-13、
B-09、B-10、B-11、B-13、M-07、P-04）全部满足；其中 15 条有自动化/抽查实测，6 条为代码与静态审（见 §5 表）。

## 1. 复核命令与结果

```text
$ .venv/bin/python -m unittest discover -s tests -v
...
Ran 153 tests in 63.064s

OK
EXIT=0
```

分模块数：config_store 57 · scanner 26 · parsers 23 · http_api 24 · page_static 13 · delivery_guards 5 · frontend_wk 5 = **153**。

```text
$ grep -c '^- \[ \] \*\*[A-Z]' docs/design.md
116
$ git diff --check
（无输出）
$ git status --short
 M .gitignore
 M README.md
 M docker-compose.yml
 M zsh_bridge/__main__.py
 M zsh_bridge/gateway.py
 M zsh_bridge/tuya_local.py
 M zsh_bridge/webui.py
?? docs/ tests/ zsh_bridge/config_store.py zsh_bridge/scanner.py
$ git log --oneline -1
845a3c2 zsh-bridge: 纯 NAS 本地桥 (KNX + Tuya LAN v3.5 + HA MQTT + 巴法云 + Web 控制台)
```

桥验额外做的检查（一次性脚本，未写入仓库）：

1. **PAGE 令牌复扫**：`:root` 外裸 hex = 0；`:hover` 在 hover media 外 = 0；`transition: all` = 0。
2. **对比度复算**：12 组 sRGB 对比度与 §3.1 数值完全一致（14.75 / 6.72 / 4.65 / 7.97 / 8.89 / 10.23 / 6.18 / 6.60 / 7.88 / 8.76 / 5.85 / 8.83）。
3. **启动 smoke（临时 CONFIG_DIR、假地址、无 secrets）**：`python -m zsh_bridge` 启动，日志「zsh-bridge 启动完成」；`GET /` 200、`GET /api/status` 200 JSON。
4. **WKWebView 抽查**（1440×1000；复用 tests/wk_runner）：桥接改名→提示→确认→保存→文件落盘/`.bak`；
   传输切换取消/确认；撤销；主题对话框非法 topic/后缀警告/新增/保存；partial 扫描状态；设温 99/空/27 的禁用与文案；
   筛选计数；宽度 1208 − 2×32 = 1144、sidebar 232；CSSOM hover 复核。
5. 读 diff：gateway / tuya_local 解析重构、scanner 并发与超时、config_store 原子写、webui XSS / 3s 刷新 / 保存反馈已逐段审阅。

## 2. 必查三项

### 2.1 同类交互一致性 —— 通过
- 三个配置页的保存流程共享 `confirmModal`、`postConfig`、`bannerHTML`、`apiJson`：首次确认文案同一常量 `SAVE_CONFIRM_BODY`，
  保存中 `保存中…` + disabled，成功 toast + 持久横幅 + 新 rev，409 冲突禁用保存并要求重新载入，400 summary、500 readonly、
  IO 失败 [重试] 的文案与结构一致（webui.py:741-767、1879-1899、2461-2476、2870-2888）。
- 表单状态同样用 baseline/dirty/saving/conflict/writable；`撤销` 都回 baseline；无改动时保存都 disabled。
- 差异符合设计：桥接「保存更改」/ 主题「保存更改」/ 参数「保存参数」；参数页用 sticky 底部条 n 项计数，符合 §4.5。
- 小残留：三段 `*NoticeHTML` 与保存结果分支仍是同构拷贝（见 P3-1），**行为一致**，不影响验收。

### 2.2 重复实现收敛 —— 通过（有 P3 建议）
- 新功能复用既有 `esc()` / `apiJson` / banner / dialog / 图标集；`config_store` 只在服务端一份校验（前端仅做即时提示，不造第二套后端规则）。
- `parse_load_modules_data` / `_parse_online_tokens` 各只有一份；`gateway.load_modules_detailed` 与 Tuya `online_nodes_detailed` 输出统一。
- 可收敛：三套 `*NoticeHTML`、三套保存结果分支、两处 toast 成功文案重复（P3-1，不影响行为）。

### 2.3 禁止硬编码设计令牌 —— 通过（G-01 严过）
- `:root` 恰 19 个 `--c-*`，值与 §3.1 一致；root 以外 **0 裸 hex**（测试 + 桥验复扫）。图标全 `currentColor`。
- 语义色全部 `var(--c-*)`；字号/间距/圆角等 token 也在用。
- 3 处 `rgba()` 小残留（dialog/toast 阴影 + backdrop，webui.py:262/263/270）：backdrop 的 `rgba(7,12,22,.64)` 是设计原值，
  两处 shadow 值设计未定义 token → 记 P3-2；不违反 G-01 的明文口径。

## 3. 重点代码审阅（正确性 / 回归风险 / 边界）

### 3.1 gateway.py / tuya_local.py 解析重构 —— 通过（不破坏旧控制/轮询）
- `Gateway.load_modules()` 现在返回规范化的 `[{module,name,online}]`；旧调用点全项目 0 个（原实现无调用），无回归。
  `post_api` / `login` / `control_knx` / `query_knx` 未改签名与行为。
- `TuyaLocal.status/status_many/set_dp` 逻辑保持不变，只是包上 `_io_lock`；`status_many(cids)` 仍返回 `cid→dps` 的 dict。
  `scan_status(cids, deadline)` 新接口：逐 cid 读，deadline 后剩余标「扫描超时」，异常不向外抛（返回 errors）。
- 解析失败与空结果已区分：`parse_load_modules_data` 对空 `[]` → ok/空，对未知对象/坏 JSON → 明确 error；
  `_parse_online_tokens` 对 `online: []` → ok 空，对缺失/格式 → error。别名键覆盖 list/wrapper/children/mapping/JSON 串。
- 微观察：`Gateway.session` 仍是共享 `requests.Session`，扫描线程与 core 轮询/HTTP 控制并发无锁（P2-2）。

### 3.2 scanner 并发 / 超时 —— 通过（含 P2 风险）
- 状态机 idle→running→done|partial|error；`start()` 持锁判断，running 期间重复 POST 不重开线程（测试覆盖）；
  `snapshot()` deepcopy，不触 I/O。`_state` 只在 `_lock` 下换整个对象，读 paths 无部分写。
- 只读：不动 `core.state` / 不改 config / 不动 last_*poll（测试 `test_scan_does_not_touch_core_state_or_poll_timestamps`）。
- 超时：`SCAN_BUDGET_S=50`；对每 cid 读之前检查 `time.monotonic()`；`inspect.signature` 检查 deadline 关键字，
  老实现回退 `status_many` / 逐 cid `status` 超时循环（有测试）。`online_nodes_detailed` 与 `_make` 均设 4s socket timeout。
- 并发风险：`TuyaLocal._io_lock` 把「扫描」「轮询」「/api/cmd」串行化——扫描（最多 ~50s）会阻塞主循环 `poll_tuya`
  与 tuya 控制，前端 12s 超时先报失败（P2-3，未实测真实时长）。`Gateway` 未加锁（P2-2）。
- 错误语义：knx 失败且 zigbee 成功 → partial；两边都失败 → error；dps 逐项失败 → partial 且保留该行。

### 3.3 config_store 原子写 / 备份 / rev / readonly —— 通过
- `rev` = 原文件字节 sha256；`save` 在 `with self.lock` 内读→校验→写，过期 rev → 409（并发同 rev 一胜一冲突，有测试）。
- 校验：10 个参数白名单（越界/非法拒绝）、devices/topics 字段与跨表（topics.device 必须存在；改 aid 被主题引用 → 阻断并给 old aid 提示）、
  字符串规范、数值归一、warning（cid 重复、后缀 mismatch、HA 前缀/web.port 变更）。
- 写：同目录 mkstemp → fsync → chmod(old mode) → 写 .bak → 原子 `os.replace(tmp, config.yaml)` → dir fsync；
  失败保留旧文件并清理临时文件（有 io_error 测试）。写前 `_writable()`（文件+目录），只读 → 500 `readonly` + 指路文案。
- 安全：GET 只回 params/devices/topics/rev/writable/shadowed；不读不写 secrets.env；`shadowed` 只含 GW_HOST/MQTT_HOST/MQTT_PORT；
  API 不接受客户端路径。测试断言响应无凭据、保存不动 secrets.env、不修改 runtime cfg。
- 改名 warning 已按身份指纹唯一配对（removed/added 指纹集合唯一才报），删除/重排/无关新增不再误报；153 项含 8 条回归。
- 小点：`_shadowed` 首次 GET 后缓存（测试明确覆盖、可接受）；未知设备字段在保存时会被规范化丢弃（设计未列，非阻塞）。

### 3.4 webui：XSS / 3s 刷新 / 保存反馈 —— 通过
- XSS：`esc()` 转义 &<>"'；所有接口字符串进 innerHTML 前均 esc（topic/name/aid/cid/error/dps/模式 chips 等）；
  `bannerHTML` 的 body 由调用方用 esc 或可信常量；`textContent` 用于 pill/状态/日志等。无 `innerHTML` 整页重绘覆盖焦点。
- 3s `/api/status` 只 `paintOverview` 的细粒度同步：devSig 未变→`syncDeviceCards`（不重建节点）；输入聚焦或有 tempEdits 时不覆盖；
  筛选项在 state；日志贴底才滚、否则保留 scrollTop；bemfa 的 3s 只写 `[data-bm-last]`，不碰 dialog 输入。
- 保存反馈：三页同构（见 §2.1）；按钮防重入（saving / scanStarting / busy）；保存成功不重启。
- 旧接口兼容：`/api/status` 顶层与 links/devices/topics 字段不变；`/api/cmd` 仍回 `{ok,aid,dp,value}` 且 bool→字符串（http_api 24 测试覆盖）。
- `X-` 注意：status 请求有 seq 守卫（statusToken，避免乱序回填）；scan GET 轮询没有（P3-5）。

### 3.5 约束复核
- 无新增 Python 依赖（requirements.txt 未改，test_no_new_python_dependencies），PAGE 无外链/CDN/@import/字体，无构建步骤（单页内嵌）。
- `config/config.yaml`、`config/secrets.env` 未入库/未改；.gitignore 新增 `config/config.yaml.bak`、`config/.config.yaml.*`；
  git status 无这两个文件；PAGE 无密码框、无 `_secrets` 引用；/api/config 不透传 runtime cfg。
- docker-compose 的 ./config:/config 改为可写（设计批准）；`__main__` 以 config_dir 注入 WebUI，有 GW_LOCAL_KEY 即建 TuyaLocal（空设备也能扫）。
- 未 push、未 commit（HEAD 仍 845a3c2）；改动都在工作区。

## 4. 桥验补充抽查（WKWebView，非 153 项内）

- **桥接**：加载 8 台（摘要「8 台 · 5 空调 · 1 地暖 · 1 新风 · 1 灯」，4 段编辑区，KNX 4 行）；清空名称保存 → 「保存失败：请修正 1 个字段。」+ 字段下「请填写设备名称。」（不发 POST、不弹确认）；
  撤销 → 选 ac2 → 改名 ac2x → aid 提示显示 → 保存确认（title `保存并重写 config.yaml？`，正文含两段确认语）→ 成功横幅 + toast + 文件 ac2 变 ac2x + bak 存在；
  传输切换：取消保留 knx，确认后 cid 编辑器 + knx 行清零；`已从扫描带入` 已由 WK 测试覆盖。
- **巴法云**：列头 6 列、脚注、last pill（on / —）；添加主题对话框 4 字段 + 6 kind；`bad topic` 报 exact 文案；`NEW002`+ac 出「后缀 002 表示灯…」警告、改 light 后隐藏；
  save → 3 行 → 保存确认 → 成功 → config.yaml 中出现 NEW002。
- **扫描 partial**：`gw.error="loadModules 请求失败"` → 横幅「部分结果：KNX 读取失败 — …。Zigbee 的结果仍然可用。」+ 2 行 + 计数 全部 2/未桥接 1/已桥接 1 + 搜索无匹配提示 + 重新扫描全部。
- **现状**：筛选 `全部 8 / 空调 5 / 地暖 · 新风 2 / 灯 · 窗帘 1`，点空调可见 5；设温 99 → 「温度需在 16–32°C 之间」+禁用，空 → 「请输入温度」，27 → 可点；ac1 pill 已开启、读数 26°C、chips 制冷/中风。
- **宽度**：1440 下 `.page` 1208 / padding 32 / 内容 1144 / sidebar 232；hover 规则全在 media 内；dialog 有 role=dialog aria-modal=true。
- 未完成：合成 KeyboardEvent Escape 不触发原生 dialog 关闭（WK 非受信事件），Esc/键盘焦点返回仍按原生规范+代码审（见 §7）。

## 5. 116 条逐条结果

> 结论列「满足（自动）」= 153 项内有断言；「满足（桥验抽查）」= 桥验本轮 WK/HTTP 手测；「满足（代码/静态审）」= 对码与静态证据。
> 116 条全部满足；无「不通过」。

### A. 全局与令牌（15）

| 编号 | 结论 | 证据（测试 / 抽查 / 代码） |
|---|---|---|
| **G-01** | 满足（A） | `test_page_static`：`:root` 恰 19 个 `--c-*`、值与 §3.1 一致、root 外无裸 hex；桥验独立扫描 PAGE：root 外 hex 0 命中。 |
| **G-02** | 满足（A） | `test_no_external_resource`、`test_no_new_python_dependencies`（requirements.txt 无 diff）；桥验临时 CONFIG_DIR 跑 `python -m zsh_bridge`：`/` 200、`/api/status` 有 JSON、日志「zsh-bridge 启动完成」。 |
| **G-03** | 满足（A） | WK `navLabels`=现状/扫描设备/桥接设置/巴法云主题/参数设置；`buildNav` 5 项固定顺序；当前项 `.active`=accentWeak 底 + accent 字（CSS）。 |
| **G-04** | 满足（A） | WK 1440：sidebar 232；桥验实测 `.page` 宽 1208 − 32×2 = 内容 1144；五宽度测试 overflow ≤ 0。 |
| **G-05** | 满足（A） | WK 390：sidebar display none、tabbar display flex/position fixed/高 60、短标签；360/390 五视图 overflow ≤ 0；CSS page padding 16（`--page-pad-sm`）。 |
| **G-06** | 满足（B） | WK 390 settings：输入 16px/44、保存按钮 44、可见按钮没有 <44 的；`@media ≤719` 对 .btn/.chip/.seg-btn/.scan-action 等统一 min-height 44；桌面 .btn 36、.icon-btn 30（chip 按设计 §2.3 为 28）。 |
| **G-07** | 满足（C） | `:disabled` 走 `--c-disabled` 颜色，不依赖 opacity；保存/扫描/控制分支都有 JS 守卫；WK 断言 saveDisabled 与 running disabled。 |
| **G-08** | 满足（C） | 全局 `:focus-visible{outline:2px solid var(--c-accent);outline-offset:2px}`；键盘实机未测（见 §7）。 |
| **G-09** | 满足（C） | `:hover` 全部在 `@media (hover:hover) and (pointer:fine)` 内；桥验 CSSOM 复核，media 外的 :hover 规则 0 条。 |
| **G-10** | 满足（C） | grep `transition: all` = 0；transition 只列 transform/opacity/color/background-color/border-color；`.btn:active` transform:scale(.97)，150ms + --ease-out。 |
| **G-11** | 满足（C） | 链路卡、状态胶囊、扫描在线列、桥接胶囊、筛选等状态均 6px `.dot` + 文字，不只靠颜色。 |
| **G-12** | 满足（C） | `#toasts` 有 aria-live=polite，`toast()` 3000ms 移除；错误另有 role=alert 常驻 banner 或卡片内联 `.dev-error`，不只靠 toast。 |
| **G-13** | 满足（A） | `test_no_alert_or_confirm_calls`：PAGE 内 alert(/confirm( 0 命中。 |
| **G-14** | 满足（A） | WK：聚焦设温输入改成 28，3.6s 后仍 28、同一节点、焦点仍在；筛选在 state.ov.filter 保留；日志只贴底才滚；bemfa 3s 刷新不碰 #dlg 内表单。 |
| **G-15** | 满足（C） | 所有 fetch 走 apiJson 且调用处 try/catch；失败出 `statusErr`/`scanErr`/页面 error 横幅 + [重试]，并保留 state.status / state.scan 旧数据。 |

### B. 现状查看（20）

| 编号 | 结论 | 证据（测试 / 抽查 / 代码） |
|---|---|---|
| **O-01** | 满足（C） | `overviewMarkup()` 标题「现状」+ 副标题逐字一致（28/36 600）；右上 `实时 · HH:MM:SS` + 30×30 `#ovRefresh`（aria-label=立即刷新）。 |
| **O-02** | 满足（A） | WK linkNames = 中枢网关 → 本地 MQTT → 巴法云 → 涂鸦本地 Zigbee → KNX 轮询；每张 `ovLinkCard` 有 icon+name+dot+value+desc。 |
| **O-03** | 满足（C） | `ovLinkCards`：enabled=false → 未启用（uid_mask 为空时说明 BEMFA_UID 为空）；enabled 且 ok=false → 未连接。注：uid 有值但无主题时显示「无订阅主题」（见 P3-3）。 |
| **O-04** | 满足（B） | 桥验抽测：筛选文案 `全部 8 / 空调 5 / 地暖 · 新风 2 / 灯 · 窗帘 1`，点空调后可见 5 张；`ovFilterCounts/ovFilterMatch` 同口径。 |
| **O-05** | 满足（C） | `ovDevSub()` 输出 `aid … · KNX · 模块 …` / `aid … · Zigbee · …`；`.dev-sub` 11 mono，`.dev-name` 16/22 600。 |
| **O-06** | 满足（B） | 抽测 ac1：state[1]=true → 胶囊「已开启」+ ok 色；`ovMainState` 缺 state 时显示「—」，无 undefined。 |
| **O-07** | 满足（B） | 抽测 ac1：read-value `26°C`、label 设定温度；无 temp_dp 走 `ovReadInfo` 主状态分支，不调用 `ovTempCtlHTML`。 |
| **O-08** | 满足（C） | `ovSendCommand`：cmd 用 `String(d.state_dp)`，value 原样 'true'/'false'；设温 dp=String(d.temp_dp)，value=String(Number(raw))；JSON 仅 aid,dp,value 三键（webui.py:1249）。 |
| **O-09** | 满足（C） | `state.ov.busy[aid]` 存在即 return（重复点击忽略）；`ovApplyBusy` 将该卡全部 button/input disabled，被点按钮文字「发送中…」。 |
| **O-10** | 满足（C） | 三种 toast 文案齐全（开/关/设温 n°C）；成功后 `await fetchStatus()` 调一次 GET /api/status。 |
| **O-11** | 满足（C） | 失败：`devErr='操作失败：'+(后端 msg 或 '网关未响应，请稍后重试')`；不乐观改 state；delete busy 恢复控件。 |
| **O-12** | 满足（B） | 抽测：99 → `温度需在 16–32°C 之间` 且设温 disabled；空 → `请输入温度`；27 → enabled；± 以 ovTempNumbers clamp。 |
| **O-13** | 满足（A） | WK `test_overview_poll_does_not_override_focused_input`：focus 输入 26→28，3.6s 轮询后仍 28。 |
| **O-14** | 满足（C） | `ovSegBtns` 对 curtain 输出 open/stop/close 三键，`ovSendCommand` 原样发 val；示例配置无 curtain 设备，未实机触发。 |
| **O-15** | 满足（C） | `overviewMarkup` 初始 3 张 `.skel-card` + aria-busy=true + 加载中…；失败显示 `无法连接控制台，正在重试…（上次成功 HH:MM:SS）` + [重试]，state.status 不清空。 |
| **O-16** | 满足（C） | 空设备：`还没有设备`+`去扫描设备，或手动添加一台。`+[扫描设备][添加设备]（#/scan、#/bridges?add=1）。 |
| **O-17** | 满足（C） | 日志标题行「运行日志」「最近 150 条 · 3 秒自动刷新」+ 全部/警告以上 chip + 复制；`ovLogs` warn 分支只留 WARN/ERROR。 |
| **O-18** | 满足（C） | CSS 宽 56/38/62、mono 12/18；lv-info/warn/err；空显示「暂无日志」。 |
| **O-19** | 满足（C） | `handleLogScroll` 阈值 20；state.ov.logStick 控制滚底/保留 scrollTop；`#logLatest` 显隐；log-copy 用 `ovLogs(logs).join('\n')`。 |
| **O-20** | 满足（C） | @media ≤719：link-card 行式三列、dev-grid 1 列、seg/step/temp-input 44 高；390 五视图无横滚（WK）。 |

### C. 扫描设备（20）

| 编号 | 结论 | 证据（测试 / 抽查 / 代码） |
|---|---|---|
| **S-01** | 满足（A） | WK：进 #/scan 前 POST /api/scan 计数为 0；idle 显示「尚未扫描」+ 说明 + [开始扫描]。 |
| **S-02** | 满足（A） | WK：点击后 running 按钮 disabled、文案「扫描中…」；`scanStarting` 守卫 + state.scan.status 判断挡住重复；POST 只点击时发。 |
| **S-03** | 满足（A） | WK 实测轮询间隔 600–1600ms（实现 1000ms setInterval）；计时 `mm:ss` 由 started_at 推；无百分比。 |
| **S-04** | 满足（A） | WK 摘要 [5,3,2]（devices / bridged=true / 未桥接）；`scanDoneHTML` 按 devices 计数。 |
| **S-05** | 满足（B） | partial 抽测显示 `Zigbee · 2 个 · 读取正常`、`KNX · 读取失败 · loadModules 请求失败`；done 状态 go 分支为 `在线状态未知`。 |
| **S-06** | 满足（B） | 抽测表头 = 设备 / 在线 / 桥接 / DPS 读数 / 操作；CSS 行高 56、表头 36；≤720 转卡片 grid。 |
| **S-07** | 满足（A） | WK onlineCounts {unknown:2, online:3, offline:0}，不出现「离线」文字；`scanOnlineHTML(null)` → 未知 warn 点。 |
| **S-08** | 满足（B） | 抽测 `已桥接 · light1` / `未桥接`；`scanBridgeHTML` aids.join('、')。 |
| **S-09** | 满足（B） | 抽测 `24=false · 25=true`；无读数「—」；d.error → `dps 读取失败` err 色且该行保留。 |
| **S-10** | 满足（A） | WK 未桥接 2 行 / 全部 5 行；抽测 全部 2 / 未桥接 1 / 已桥接 1；默认 all；按 bridged 再 kind 再 id 排序；搜索大小写不敏感。 |
| **S-11** | 满足（A） | WK：去桥接→ #/bridges?prefill=1…，横幅「已从扫描带入 Zigbee 设备 a4c138f2b9c0001」、cid 只读、aid/name/dp 空、候选 24=false/25=true、保存禁用、带入前 POST 0。 |
| **S-12** | 满足（C） | `scanActionHref` → `#/bridges?select=<aid>`；`bridgeApplyQuery` findIndex(aid) 选中，不改数据。 |
| **S-13** | 满足（B） | 抽测 partial：警告横幅带来源+error，成功源结果保留可筛，按钮「重新扫描全部」，有可展开 errors。 |
| **S-14** | 满足（C） | `paintScan` error 分支：标题「扫描失败」+ `网关无响应，或返回内容无法识别。请检查参数设置里的 gateway.host。` + [重试]。 |
| **S-15** | 满足（C） | `scanDoneHTML` 空数组：`没有发现已接入的设备` + 说明 + [重新扫描]。 |
| **S-16** | 满足（A） | WK postScanBeforeClick=0；overview 代码未设任何 /api/scan 计时器（只在 initScan / running 轮询）。 |
| **S-17** | 满足（C） | 扫描快照只在 ScanManager 内存（deepcopy snapshot）；initScan 每次只 GET /api/scan；测试 `test_new_manager_is_idle` 证明只有重启才回 idle。 |
| **S-18** | 满足（C） | `scan-rescan` 按钮 → startScan()（同 POST 路径，scanStarting 守卫）→ running 视图；与 S-02 同代码。 |
| **S-19** | 满足（C） | `scanFetchSnapshot` catch：`读取扫描结果失败，正在重试…` + [重试]（scan-reload）且不清 state.scan；2s 自动重试。 |
| **S-20** | 满足（C） | ≤719：scan-table 转 grid 卡片（dev/bridge/online/dps/action），`.scan-action` min-height 44、全宽。 |

### D. 桥接设置（21）

| 编号 | 结论 | 证据（测试 / 抽查 / 代码） |
|---|---|---|
| **B-01** | 满足（C） | `bridgeLoadConfig` 只 GET /api/config 的 devices（含 knx/dp）；http_api 断言 GET shape 保留 knx/dp、无 transport 派生字段。 |
| **B-02** | 满足（B） | 抽测列表 8 项、摘要 `8 台 · 5 空调 · 1 地暖 · 1 新风 · 1 灯`、标题/副标；搜索是纯本地 filter（bridgeListItemsHTML）。 |
| **B-03** | 满足（C） | `bridgeAdd`：push 默认 transport=zigbee 草稿并选中；未调用任何写入接口（dirty 由桥验看有）。 |
| **B-04** | 满足（B） | 抽测编辑区 h3：基本信息/状态与温度/网关模块/KNX 映射 4 条；KNX 行 DP/地址/类型/删除 + 添加映射；Zigbee 为 cid/dp。 |
| **B-05** | 满足（B） | 抽测：点 Zigbee → confirm 标题「切换传输会清空另一侧的映射字段。」；取消后 .knx-row 仍在；确认后变 cid 编辑器且 .knx-row 0 条。 |
| **B-06** | 满足（C） | `bridgeValidateAll` 逐条文案：请至少添加一条 KNX 映射。 / DP 重复：{dp}。 / KNX 地址格式应为「段/段/段」，例如 12/1/0。 |
| **B-07** | 满足（B） | 抽测清空 name → 「请填写设备名称。」+ summary `保存失败：请修正 1 个字段。`；aid/cid/dp/state_dp/temp 区间校验在 bridgeValidateAll 同表。 |
| **B-08** | 满足（B） | 抽测初始 saveDisabled=true；改名后 `● 有未保存的更改` 且按钮 enabled。 |
| **B-09** | 满足（B） | 抽测确认框 title `保存并重写 config.yaml？`，body 含「YAML 注释与原有排版会丢失」「config.yaml.bak」；取消/确认。 |
| **B-10** | 满足（B） | 抽测 保存后 success 横幅/toast 文案一致、rev 更新、表单值 ac2x、文件确有 ac2x 且 .bak 生成；POST body 为 {section:'devices',rev,data}。 |
| **B-11** | 满足（A） | WK settings 走同一 postConfig：409 → 横幅 + 重新载入 + 保存禁用 → 重载后 rev 更新可再保存。bridge 的 conflict 分支同构（bridgeReloadConflict）。 |
| **B-12** | 满足（B） | 抽测客户端 400 形态有 summary + 字段字；`bridgeMapServerErrors` 把 devices[i].字段 映射到字段（KNX 行错误聚合到表下，见 P3-4）。 |
| **B-13** | 满足（A） | WK settings readonly 横幅 + saveDisabled（页面内替换 fetch 模拟 500）；bridge 同样走 `readonly` 分支并设 b.writable=false。 |
| **B-14** | 满足（C） | bridge/bemfa/st 的 io 分支：横幅 `保存失败：请求发送失败，你的更改仍在表单里。` + [重试] 按钮（data-action *-retry-save）。 |
| **B-15** | 满足（C） | `bridgeDelete`：topics 有引用→ confirmModal 「该设备仍被 N 个巴法云主题引用（…）」+ [去巴法云主题] 阻止删除；无引用才确认。 |
| **B-16** | 满足（C） | `tryNavigate` + `bridgeTrySelect`/bridgeAdd 有 dirty confirm「放弃未保存的更改？」；beforeunload 调 isDirty()。 |
| **B-17** | 满足（B） | 抽测点撤销后可无 confirm 切设备（dirty 清）；`bridgeUndo` 用 baseline deepCopy 并清 touched/notice。 |
| **B-18** | 满足（C） | 代码无 restart/重启请求；成功文案固定含「重启容器后生效」；`restart_required:true`。 |
| **B-19** | 满足（A） | WK 校验 prefill 态（banner/cid readonly/候选/保存禁用）；补 aid+name 才可保存（bridgeUpdateChrome prefillBlocked）。 |
| **B-20** | 满足（B） | 抽测改 ac2 为 ac2x → `brAidHint` 显示；改被引用 ac1 → 客户端 errors 给「主题 AC005 还绑定着旧 aid，请先到巴法云主题改绑。」并阻止保存。 |
| **B-21** | 满足（C） | @media ≤719：.br-aside 隐藏、手机选择器显示、编辑器整屏、底部 sticky（bottom=tabbar+safe+8）、输入 44/16、保存按钮 min-height 44。 |

### E. 巴法云主题（15）

| 编号 | 结论 | 证据（测试 / 抽查 / 代码） |
|---|---|---|
| **M-01** | 满足（B） | 抽测表头六列正确；topics 来自 /api/config，last 拼 /api/status.topics[].last（bemfaLastMap）。 |
| **M-02** | 满足（B） | 抽测顶行 `mqtt.bemfa.com:9501 · 已连接`；未启用 → 未启用（pill），未连接 → 未连接。 |
| **M-03** | 满足（B） | 抽测凭据条文案与要求一致（BEMFA_UID 已配置（不显示）…）；http_api 测响应/页面无任何 secret 值。 |
| **M-04** | 满足（C） | `bemfaSideHTML` 三卡：巴法云连接 / 主题名后缀规则 5 行 / 固定行为 3 条。 |
| **M-05** | 满足（B） | 抽测对话框「添加主题」；标签 主题/绑定设备/类型/dp（可选）；6 种 kind；placeholder `留空 = 设备主状态 dp` 在 HTML。 |
| **M-06** | 满足（B） | 抽测非法 topic → `主题不能为空、不能包含空白或 / + #，且不能重复。`；device/dp 规则在 `bemfaValidateValues`。 |
| **M-07** | 满足（B） | 抽测 NEW002+ac → 警告「后缀 002 表示灯，与当前类型「ac」不一致。仍可保存，但会先提示。」，kind 改 light 后消失；仍能保存。 |
| **M-08** | 满足（B） | 抽测 添加→保存→confirm→成功横幅；conflict/readonly/validation 分支与 devices 同构（postConfig 共享）。 |
| **M-09** | 满足（C） | 删除确认文案 `删除 {topic} 后，小爱 / 米家将不再能控制 {name}。保存并重启容器后生效。` 与 [取消][删除]。 |
| **M-10** | 满足（C） | 空态 `还没有巴法云主题`+说明+[添加主题]；bemfaCredHTML 在 UID 空时显示未启用提示，无输入框。 |
| **M-11** | 满足（B） | 抽测最近消息 pills `on`/`—`；3s status → bemfaApplyStatusBits 更新 [data-bm-last]，不触碰 #dlg。 |
| **M-12** | 满足（C） | 编辑数据行按钮 → openTopicDialog(index) 回填同一表单（topic/device/kind/dp），保存替换 state.bm.topics[index]。 |
| **M-13** | 满足（B） | 抽测 kind 下拉选项 = 空调 ac / 灯 light / 开关 switch / 插座 socket / 窗帘 curtain / 场景 scene，与 BEMFA_KINDS 一致。 |
| **M-14** | 满足（C） | `dpHtml`：dp 缺省/空显示「使用设备主状态 DP」；bemfaSave 空 dp 不发该键；validate_topics 也不要求。 |
| **M-15** | 满足（C） | ≤719：.bm-table thead 隐藏、tr 卡片化，操作按钮 44、无横滚（390 WK）。 |

### F. 参数设置（13）

| 编号 | 结论 | 证据（测试 / 抽查 / 代码） |
|---|---|---|
| **P-01** | 满足（A） | WK：`#page-settings [data-st-path]` 恰 10 个，顺序/路径 = §4.5 表；无其他可写 input。 |
| **P-02** | 满足（A） | WK 断言 credNames = 7 名；仅文本名 + 锁图标，无 value/input；说明含 config/secrets.env。 |
| **P-03** | 满足（A） | WK 断言 POST body 顶层 keys = {gateway,tuya,web,mqtt,bemfa}，且 bodyHasSecret=false（只含 10 个白名单字段）。 |
| **P-04** | 满足（C） | `stFieldHTML` 当 shadowed[path] 有 → 黄色 `被 {env} 覆盖：保存后不生效（仍使用 {value}）。`；http_api/shadowed 测试有数据。 |
| **P-05** | 满足（A） | WK 客户端校验 host → `主机地址不能包含 http://、端口或路径。`；port/interval/prefix 文案在 `stFieldError` 与设计逐字一致。 |
| **P-06** | 满足（C） | stFieldHTML 为 web.port 插 extra hint `改端口后需同步 docker-compose.yml 的 ports 映射。`（另 p-desc 也写）。 |
| **P-07** | 满足（A） | WK：保存确认 → 成功 → 409 冲突 + 重载 → readonly；与 §4.3 同构（postConfig 共享）。 |
| **P-08** | 满足（A） | WK 成功横幅含「重启容器后生效」；settingsSideHTML 代码块 `docker compose restart zsh-bridge`。 |
| **P-09** | 满足（A） | WK：初始保存禁用；改一项 → `有 1 项未保存的更改` 且按钮可用；成功后再禁用。 |
| **P-10** | 满足（C） | settings 页不装 status 定时器（config 页都不 3s 刷）；`stUndo` 恢复 baseline 并清 touched。 |
| **P-11** | 满足（A） | WK fields 列表断言 10 项；标签行右 .field-path 10px mono（gateway.host…），带单位「秒」的 input-wrap。 |
| **P-12** | 满足（C） | PAGE 无重启/热更新按钮或请求；无 /api/restart 之类端点。 |
| **P-13** | 满足（A） | WK 390：字段单列（grid-template 1fr）、savebar sticky、input 16px/44、保存按钮 44。 |

### G. 响应式 / 无障碍 / 动效（12）

| 编号 | 结论 | 证据（测试 / 抽查 / 代码） |
|---|---|---|
| **R-01** | 满足（A） | WK `test_no_horizontal_scroll_five_widths`：360/390/768/1024/1440 × 5 视图 scrollWidth ≤ innerWidth。 |
| **R-02** | 满足（A） | WK 390：5 个 tab 等宽 flex:1、短标签、icon 18、高 60、position fixed；page 底部 padding 含 tabbar+safe-area。 |
| **R-03** | 满足（A） | WK 390：`inputFontSizes=['16px']`、无 <44 的 input。 |
| **R-04** | 满足（C） | ≤719 CSS：.dialog width 100%、margin:auto 0 0、radius 16 16 0 0、max-height 90vh；可关闭（native dialog + 取消/Esc）。 |
| **R-05** | 满足（A） | test_page_static accessibility markers：icon 按钮 aria-label、#toasts aria-live、dialog role=dialog aria-modal=true；桥验 grep 复核 aria-live 3 处。 |
| **R-06** | 满足（C） | 所有控件原生 button/a/input（Tab 顺序随 DOM）；dialog 原生 modal；confirmModal close 后回焦（prev.focus()）；Esc 为原生 dialog 行为。未做键盘实机（§7）。 |
| **R-07** | 满足（C） | @media (prefers-reduced-motion: reduce)：animation none + 关 transform（含 :active），保留颜色/opacity transition。 |
| **R-08** | 满足（C） | 桥验按 sRGB 相对亮度复算 12 组对比度，与 §3.1 数值一致（text 14.75 / muted 6.72 / faint-on-surface2 4.65 …）；状态另有文字/点。 |
| **R-09** | 满足（C） | grep transition:all=0；UI transition 150/200ms；toast 入场 200ms（无出场位移动画）。 |
| **R-10** | 满足（C） | hover-only 信息不存在（所有功能有常驻可见控件）；≤719 触控布局（WK 390 操作可用）。 |
| **R-11** | 满足（C） | aria-busy 只出现在 overviewMarkup 初始 true，renderDeviceCards/失败/加载完都设 false；其它视图无 aria-busy。 |
| **R-12** | 满足（C） | hhmmss()/nowSS() 本地 24h HH:MM:SS；fmtDur → `N 天 HH:MM`；fmtElapsed → mm:ss；无「刚刚」。 |

## 6. 遗留 P2 / P3（均不阻断本轮；P0/P1 = 0）

### P2（建议本轮提交前/下一轮处理）
1. **P2-1 文档残留（tests/README.md 过期）** — `tests/README.md:26-27, 75-96` 仍写「Ran 153 tests … FAILED (failures=1)」「残留…」，
   而桥栈 P2 修复后全量已 153 OK（本轮复跑 63.064s OK）。建议改为 OK 并把该段移到已修列表。仅文档，不影响产品。
   **（已处理：Chief 在 commit 前已把 tests/README.md 更新为 153 OK，并把「残留」段改为「已修（第二次）· 设备指纹配对」。）**
2. **P2-2 Gateway 共享 Session 无锁（并发风险）** — `zsh_bridge/gateway.py:145,169-185`；扫描线程 `scanner.py:133-163` 调
   `load_modules` 与主循环 `core.py:156` query_knx、HTTP 线程 control_knx 并发使用同一 requests.Session；
   Tuya 已加 `_io_lock`，Gateway 未加。建议对 Gateway 的 post_api/login 也加同一把 RLock（或按调用新建 session），并补并发测试。
   真实并发未复现/未实测。
3. **P2-3 扫描持 Tuya 锁期间阻塞轮询/控制** — `tuya_local.py:77,114-171` 的 `_io_lock` 在整个 `scan_status`（最多约 50s）内持有；
   `__main__.py:67-82` 主循环 `poll_tuya` 会阻塞（连带 KNX 轮询顺延），HTTP `/api/cmd`（`webui.py:1249` 客户端 12s 超时）对 Tuya 控制可能超时先报
   「操作失败」而服务端稍后才执行。建议按 cid 分段释放锁 / 控制用 `lock.acquire(timeout)` 返回忙 / 或拆短预算。真实时长未实测。

### P3（记录，后续可收敛）
1. **P3-1 三份同构 notice/保存分支未收敛**：`webui.py:1879`、`2461`、`2870` 的 `*NoticeHTML` 与 `2185-`/`2584-`/`2994-` 保存结果分支结构重复，建议抽公共 helper（当前行为一致）。
2. **P3-2 3 处 rgba 未 token 化**：`webui.py:262,263,270`（dialog/toast shadow + backdrop）；设计未定义 shadow token，backdrop 值是设计原值。
3. **P3-3 enabled=false 的文案偏差**：`webui.py:826` 在有 UID 无主题时显示「无订阅主题」而非清单字面「BEMFA_UID 为空」（语义更准确）。建议设计措辞勘误或对齐。
4. **P3-4 KNX 映射错误聚合在表下**：`webui.py:1828,2049-2050`，`errors[].field` 的 knx 行错误统一进 `#brKnxErrors`，未逐输入高亮；文案齐全。
5. **P3-5 扫描 GET 轮询无 seq 守卫**：`webui.py:1600-1635` 用 setInterval 1s，慢响应乱序时旧快照可能覆盖新快照；可仿 `statusToken`（1186-1190）加序号。
6. **P3-6 键盘/焦点未实机**：见 §7，不是缺陷，只是证据级别。

## 7. 未验证清单（如实标注，不写「已验证」）

- **真实网关形状**：`loadModules` 的真实 data 结构、`subdev_query().data.online` 的真实条目形状/字段（本轮按多别名防御式解析 + fake；未连真机）。
- **真实 6668 并发/时长**：真实 tinytuya 连接上扫描与 20s 轮询并发、`_io_lock` 排队、扫描真实 45–60s 时长；本轮只验证 deadline 机制（fake clock）。
- **真实 NAS / Docker**：compose `./config:/config` rw 挂载的 UID/权限是否可写、容器重启后生效、只读挂载的真实 500 路径
  （本轮用 chmod 444 与页面内替换 fetch 模拟，未见真容器）。
- **真机 Safari / iOS / 触屏 / 读屏 / 完整键盘 Tab/Esc 焦点返回**：本轮只有 macOS WKWebView（1440/390/360/768/1024）；
  G-08、R-06 的键盘行为是按 CSS/原生 dialog 规范 + 代码审，未实机。
- **真实 HA discovery / 巴法云 MQTT 端到端**：本轮未改协议，未连真实 broker/HA。
- **真实设备全量控制**：本轮 fake core/gateway/tuya；示例 config 无 curtain 设备，O-14 只有代码证据。
- **Ardot PNG 与 SVG 的像素级一致性**：design §9 保留的未验证项（本轮未重导）。
- **未实机触发的 UI 分支（仅代码审）**：O-14 curtain 三键、S-14/S-15 error/空态渲染、B-15 删除引用阻断、B-16 离开确认、
  B-14 IO 失败重试、M-09 删除确认、P-04 shadowed 行展示；多数在 153 项中由单元/HTTP/静态覆盖或本轮 WK 抽查，但未全部上屏点过。
- **`python -m zsh_bridge` 真实联调**：本轮只在临时 CONFIG_DIR、假地址、无 secrets 下做了启动 smoke（/ 200、/api/status 200），
  未连通真实网关/MQTT。

## 8. 结论

**通过（P0 = 0，P1 = 0）。** 116/116 条验收项有实现证据；153 项自动化测试全绿（63.064s，EXIT=0）；
桥验补充的 WKWebView 抽查与启动 smoke 均通过；必查三项（同类交互一致、重复实现收敛、无硬编码设计令牌）通过；
约束（无新依赖/无构建、secrets 未入库、旧接口兼容、未 push）均满足。

遗留 P2 3 项、P3 6 项与 §7 未验证项已如实列出，均不阻断本轮验收；建议 P2-1 在统一 commit 前更新 tests/README.md，
P2-2/P2-3 记为下一轮并发硬化项（真机并发仍属未验证）。
