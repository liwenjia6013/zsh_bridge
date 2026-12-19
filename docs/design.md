# zsh_bridge Web 控制台 · 改版设计 v1

> 阶段 1 设计交付 · 2026-12-19 · 桥设（UI 设计）
> 范围：设计文档 + Ardot 设计稿 + 预览 PNG。**不含实现**（由桥栈按本文与验收清单落地）。
> 唯一入口文件仍是 `zsh_bridge/webui.py` 的 `PAGE` 常量；无框架、无构建步骤、无新增依赖。

## 0. 设计稿与预览

**Ardot 设计文件**

<https://ardot.tencent.com/file/705482391446319?node_id=820%3A1>

文件内页面：`zsh_bridge · 控制台改版 v1`（page id `820:1`）。文件是一个已有共享设计文件，本任务**只新增了一页**，未改其他页面。
Ardot 变量集：`zsh`（19 个色彩变量 + 12 个圆角/字号浮点变量）。

| Ardot 顶层 frame | node id | 预览 PNG（2880 px 宽，2×） |
|---|---|---|
| 01 · 现状查看 · Desktop 1440 | `820:35` | [`docs/design/01-overview.png`](design/01-overview.png) · 2880×3072 |
| 02 · 扫描设备 · Desktop 1440 | `820:513` | [`docs/design/02-scan.png`](design/02-scan.png) · 2880×2012 |
| 02b · 扫描设备 · 状态板 | `820:751` | [`docs/design/02-scan-states.png`](design/02-scan-states.png) · 2880×820 |
| 03 · 桥接设置 · Desktop 1440 | `820:831` | [`docs/design/03-bridges.png`](design/03-bridges.png) · 2880×1956 |
| 03b · 桥接设置 · 状态与反馈 | `820:1492` | [`docs/design/03-bridges-states.png`](design/03-bridges-states.png) · 2880×1040 |
| 04 · 巴法云主题 · Desktop 1440 | `820:1086` | [`docs/design/04-bemfa.png`](design/04-bemfa.png) · 2880×1372 |
| 04b · 巴法云主题 · 状态与反馈 | `820:1566` | [`docs/design/04-bemfa-states.png`](design/04-bemfa-states.png) · 2880×1056 |
| 05 · 参数设置 · Desktop 1440 | `820:1267` | [`docs/design/05-settings.png`](design/05-settings.png) · 2880×1692 |
| 06 · 窄屏 · 390px | `820:1635` | [`docs/design/06-mobile-390.png`](design/06-mobile-390.png) · 2880×2072 |
| 07 · 设计令牌 · zsh-bridge 控制台 | `820:1985` | [`docs/design/07-tokens.png`](design/07-tokens.png) · 2880×2612 |

**PNG 生成方式**：Ardot MCP 的 `export_nodes` **PNG 格式在本机 300 s 超时**（`capture_screenshot` 也 30 s `ADAPTER_TIMEOUT`）；改用同工具的 **`format:"svg"`** 导出成功（矢量，文字已转轮廓）。10 张 PNG 就是这 10 个 Ardot frame 的 SVG 导出经本机 WKWebView 以 `devicePixelRatio=2` 栅格化的结果（宽 2880 px）。短 frame 曾因 `hug_contents` 在导出时被读成 900 高而多出白边：已把 02b/03b/04/04b/05/07 的 frame 高度固定为实测内容高度（410 / 520 / 686 / 528 / 846 / 1306）后重导并裁到内容底，PNG 无多余白边。**Ardot 画布是 source of truth**；无额外 HTML 副本。

设计稿里的示例数据（8 台设备、9 条扫描结果、3 个主题）是**演示数据**，不是对实际网关数据的断言。

### 用到的 emil-skills

按索引选择并读完了 **`emil-design-eng`**（Emil Kowalski / design engineering）。本文把它落成以下可检查的约束：

| 判据（来自 emil-design-eng） | 落到本设计 |
|---|---|
| 高频操作（每 3 秒刷新、日志）不加动效；键盘触发的动作不做动画 | 3 秒轮询更新无 transition；日志追加不闪动；只有短暂反馈动效 |
| 每次动画先回答「为什么」；用 ease-out，不用 ease-in | `--ease-out: cubic-bezier(.23,1,.32,1)`，150–200 ms |
| 按钮按下立即有反馈 | `:active { transform: scale(.97) }`，150–160 ms |
| 不要 `transition: all`；只动 transform / opacity | 设计令牌与验收写死「transition 属性白名单」 |
| 不要从 scale(0) 出现；弹层从触发点开始 | 本设计弹层为居中 modal（保持居中），toast 用 `translateY(8px)+opacity`，不从 0 开始 |
| hover 只在 `(hover:hover) and (pointer:fine)` 生效 | 验收 G-09；触屏不触发假 hover |
| `prefers-reduced-motion` 减少而不是清零 | 关掉位移/缩放，保留颜色与不透明度变化 |
| 高频 hover/列表导航减少或去掉动效 | 表格行、导航项不做位移动画 |
| 触屏目标与 iOS 输入缩放 | 窄屏触控目标 ≥44 px，输入字号 16px（防 iOS 自动放大） |
| 反馈用内联/贴边的状态，不用 alert | 全部 `alert()` 移除，换内联错误/横幅/toast（验收 G-13） |

---

## 1. 设计目标与原则

1. **一套控制台、五个视图**：现状查看 → 扫描设备 → 桥接设置 → 巴法云主题 → 参数设置。所有改动都回到「保存 → 重启容器后生效」这一条主线。
2. **先收敛，不另起一套**：沿用现有 PAGE 的 slate 深色 + 天青强调色（`#0f172a / #1e293b / #38bdf8`），把它们收成 19 个颜色令牌，并补齐字号/间距/圆角/动效；不再散落 hex。
3. **只在内网**：无登录、无外链字体、无 CDN；所有资源在 PAGE 里同源返回。侧栏常驻「仅内网使用 · 无登录鉴权」。
4. **状态要能互相区分**：加载、空、错误、部分成功、只读、冲突、保存成功、待重启——每种都用「颜色 + 图标 + 文案」表达，不只靠颜色。
5. **改动立刻有回音**：点击后按钮变「发送中…」并禁用该设备所有控制；成功 toast；失败卡片内联提示；保存后持久横幅提醒「重启容器后生效」。
6. **不假装知道**：KNX 在线状态未知就写「未知」，不写「离线」；扫描不猜 dp 语义；不明进度不画百分比；未验证的接口形状在本文最后列明。

---

## 2. 信息架构

### 2.1 导航（5 个一级视图）

| 视图 | hash 路由 | 一句话 | 主要接口 |
|---|---|---|---|
| 现状 | `#/overview` | 链路状态 + 设备控制 + 运行日志 | `GET /api/status`、`POST /api/cmd` |
| 扫描设备 | `#/scan` | 已接入网关的 Zigbee 子设备 + KNX 模块，标已桥接/未桥接 | `GET/POST /api/scan`（按需） |
| 桥接设置 | `#/bridges` | `config.devices` 增删改 | `GET/POST /api/config`（section=devices） |
| 巴法云主题 | `#/bemfa` | `bemfa.topics` 增删改 | `GET/POST /api/config`（section=topics） + `topic.last` 来自 status |
| 参数设置 | `#/settings` | 10 个白名单参数；凭据只读 | `GET/POST /api/config`（section=params） |

导航顺序与文案固定为：**现状 → 扫描设备 → 桥接设置 → 巴法云主题 → 参数设置**。

- **≥1024 px**：左侧 232 px 侧栏（品牌 + 5 项 + 底部运行信息块）。当前项：`--c-accent-weak` 底 + `--c-accent` 文字与图标。
- **720–1023 px**：侧栏收为 72 px 图标列（可加 title 提示）。
- **<720 px**：侧栏隐藏，改为固定底部 5 项标签栏（高 60 px + `env(safe-area-inset-bottom)`）。标签文字缩为：现状 / 扫描 / 桥接 / 巴法云 / 参数。
- 页面骨架：页头（28/36 600 标题 + 13 muted 副标 + 右侧实时胶囊/刷新）→ 内容。侧栏底块：`● 运行中`、运行时长、`仅内网使用 · 无登录鉴权`。
- 深链：hash 路由支持刷新/书签。从扫描带来的预填只走 **客户端状态**，不落盘：`#/bridges?prefill=1&kind=zigbee&id=<cid>`；不改变配置，直到点击保存。

### 2.2 全局刷新规则（重要）

- `GET /api/status`：只在「现状」每 3 秒刷新（以及主题页的 `topic.last` 可复用同一 poll）。
- **`GET /api/scan` 不进 3 秒轮询**：只有点击「开始扫描 / 重新扫描」才 `POST /api/scan`；`status === running` 时每 **1000 ms** 读一次 `GET /api/scan`；其余时刻不动。离开页面不取消扫描（服务端后台线程会继续），回来读快照。
- 配置页（桥接/主题/参数）**不做 3 秒覆盖式刷新**。只有进入页面、保存成功、409 后重新载入时才读 `GET /api/config`。
- 3 秒刷新**不得覆盖**：正在聚焦/已改动的输入、打开的对话框、日志滚动位置、当前筛选、当前设备选择。

### 2.3 全局组件

| 组件 | 规格 |
|---|---|
| 主按钮 | 高 36（窄屏 44），padding 0 14，圆角 8，`--c-accent` 底 + `--c-accent-ink` 字，13/18 600 |
| 次按钮 | 同上，`--c-surface-2` 底 + `--c-line` 1px 描边 + `--c-text` 字 |
| 文本按钮 | 无底，`--c-accent` 字（危险为 `--c-err`） |
| 状态胶囊 | 高 24，圆角 999，padding 0 8，11/16 500，**圆点 6px + 文字** |
| 字段 | 标签 12/16 500 + 路径代码 10 mono 靠右 + 输入框 36 高（窄屏 44）+ 圆角 8；`--c-surface-2` 底 + `--c-line` 描边；错误：`--c-err` 描边 + `--c-err-weak` 底 + 下方 11px 原因 |
| 卡片 | 圆角 12，`--c-surface` 底，`--c-line` 1px，padding 16（大卡 20–32 外层） |
| 横幅 | 圆角 8–10，padding 10–12，图标 16 + 12/18 文案；成功 `--c-ok-weak`；警告 `--c-warn-weak`；错误 `--c-err-weak` |
| 对话框 | 桌面 480 宽居中，圆角 14；标题 16/24 600；正文 13/20；底部右对齐 [取消][确认]；窄屏 bottom sheet 全宽。打开时遮罩 `rgba(7,12,22,.64)`，焦点锁在框内，Esc 关闭，关闭后焦点回到触发元素 |
| Toast | 固定在右上（窄屏底部居中），`--c-surface-2` 底 + 1px line；图标 + 13px 文字；进入 `translateY(8px)+opacity` 200ms ease-out；3000ms 自动消失；`aria-live="polite"` |
| 分段控件 | 容器 `--c-surface-2`，圆角 8，内 2px padding；选中项 `--c-accent` 底 + `--c-accent-ink`（轻量场景用 accentWeak/accent） |
| 筛选 chip | 胶囊 28 高，选中 `--c-accent-weak` 底 + accent 字 |
| 骨架加载 | 与真实卡片同尺寸的静态占位块（无 shimmer 动画）；`aria-busy="true"`；首次响应后替换 |
| 分隔线 | 1px `--c-line`（表格用 div 线，不靠 border 抖动） |

---

## 3. 设计令牌（Design tokens）

写进 `PAGE` 的 `:root`，实现时只能 `var(--…)`（验收 G-01）。Ardot 变量集 `zsh` 中变量名是去 `--c-` 前缀后的名字（`bg`、`surface`、`faint`…）。

### 3.1 颜色

```css
:root{
  --c-bg:#0B1220; --c-surface:#111C2E; --c-surface-2:#17263B;
  --c-line:#25364B; --c-line-strong:#3A5168; --c-code:#08101D;
  --c-text:#E8EFF8; --c-text-muted:#93A4BA; --c-text-faint:#7C90A6; --c-disabled:#56687E;
  --c-accent:#38BDF8; --c-accent-weak:#0E2E41; --c-accent-ink:#05121D;
  --c-ok:#34D399; --c-ok-weak:#0D2B22;
  --c-warn:#FBBF24; --c-warn-weak:#33270A;
  --c-err:#F87171; --c-err-weak:#35181B;
}
```

| 变量 | 值 | 用途 |
|---|---|---|
| `--c-bg` | `#0B1220` | 页面底 |
| `--c-surface` | `#111C2E` | 卡片、侧栏 |
| `--c-surface-2` | `#17263B` | 输入框、次按钮、标签底 |
| `--c-line` | `#25364B` | 分隔线、1px 描边 |
| `--c-line-strong` | `#3A5168` | 强调描边、hover 描边 |
| `--c-code` | `#08101D` | 日志、代码块底 |
| `--c-text` | `#E8EFF8` | 主文字 |
| `--c-text-muted` | `#93A4BA` | 次要文字 |
| `--c-text-faint` | `#7C90A6` | 三级文字（≥4.5:1） |
| `--c-disabled` | `#56687E` | 禁用文字（WCAG 对禁用控件豁免） |
| `--c-accent` | `#38BDF8` | 主按钮、链接、选中 |
| `--c-accent-weak` | `#0E2E41` | 选中底/轻按钮底 |
| `--c-accent-ink` | `#05121D` | accent 上的文字 |
| `--c-ok` / `--c-ok-weak` | `#34D399` / `#0D2B22` | 成功、在线 |
| `--c-warn` / `--c-warn-weak` | `#FBBF24` / `#33270A` | 警告、未知、未保存 |
| `--c-err` / `--c-err-weak` | `#F87171` / `#35181B` | 错误、删除 |

对比度（WCAG 2.1，按 sRGB 相对亮度计算）：text on surface **14.75**，muted on surface **6.72**，faint on surface-2 **4.65**，accent on surface **7.97**，ok on surface **8.89**，warn on surface **10.23**，err on surface **6.18**；accent on accent-weak **6.60**，ok on ok-weak **7.88**，warn on warn-weak **8.76**，err on err-weak **5.85**，accent-ink on accent **8.83**。→ 正文/语义文字全部 ≥ AA。

### 3.2 字体与字号

```css
:root{
  --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI",
               "Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
  --font-mono: ui-monospace, "SF Mono", "JetBrains Mono", Menlo, Consolas, monospace;
  --fs-11:11px; --fs-12:12px; --fs-13:13px; --fs-14:14px;
  --fs-16:16px; --fs-20:20px; --fs-22:22px; --fs-26:26px; --fs-28:28px;
}
```

| 角色 | 字号/行高 | 字重 | 示例 |
|---|---|---|---|
| Display | 28 / 36 | 600 | 页面标题「现状」 |
| H2 | 20 / 28 | 600 | 编辑设备名「空调1」 |
| Section | 16 / 24 | 600 | 「设备与状态」 |
| Metric | 26 / 30 | 600 | 设定温度「26°C」 |
| Body | 14 / 22 | 400 | 说明文字 |
| Body-sm | 13 / 20 | 400 | 副标题、表格主文 |
| Label | 12 / 18 | 500 | 字段标签、筛选 |
| Caption | 11 / 16 | 400 | 脚注、计数 |
| Mono | 12 / 18 或 11 / 16 | 400/500 | cid、dp、日志 |

数字用 `font-variant-numeric: tabular-nums`；字体只走系统栈，不加载 webfont。

### 3.3 间距、圆角、布局、动效

```css
:root{
  --sp-1:4px; --sp-2:8px; --sp-3:12px; --sp-4:16px;
  --sp-5:20px; --sp-6:24px; --sp-8:32px; --sp-10:40px;
  --r-sm:6px; --r-md:10px; --r-lg:14px; --r-full:999px;
  --sidebar-w:232px; --content-w:1144px; --page-pad:32px; --page-pad-sm:16px;
  --control-h:36px; --control-h-sm:30px; --touch-min:44px;
  --dur-fast:150ms; --dur-base:200ms;
  --ease-out:cubic-bezier(0.23,1,0.32,1);
  --bp-mobile:720px; --bp-compact:1024px; --tabbar-h:60px;
}
```

- 间距 4 px 基准：4 / 8 / 12 / 16 / 20 / 24 / 32 / 40。卡片内边距 14–20；区块间距 14–24；页面左右 32（窄屏 16）。
- 圆角：`--r-sm` 6（chip/小控件）、`--r-md` 10（横幅/小卡）、`--r-lg` 14（大卡/编辑器）、`--r-full` 999（胶囊）。
- 断点：`1024`（侧栏满宽/紧凑）、`720`（切底部标签栏）。
- 动效：UI ≤200 ms，按压缩放 150 ms；只动 `transform` / `opacity`；`@media (prefers-reduced-motion: reduce)` 时去除位移/缩放，仅保留颜色与不透明度。

---

## 4. 逐页规格

> 以下「文案」是验收用的**精确文案**（与设计稿一致）。`{…}` 是变量占位。

### 4.1 现状查看 `#/overview`

**结构（从上到下）**

1. 页头：`现状`（28/36 600）；副标题 `网关、MQTT 与设备的运行状态，每 3 秒自动刷新。`
   右上：实时胶囊 `实时 · HH:MM:SS`（6px 绿点 + 12 mono muted）+ 30×30 刷新按钮（仅图标，需 `aria-label="立即刷新"`）。
2. 标题 `链路状态` + `5 条链路` → 5 张卡，**固定顺序**：`中枢网关`、`本地 MQTT`、`巴法云`、`涂鸦本地 Zigbee`、`KNX 轮询`。每卡：16px 图标 + 12px 名称 + 6px 状态点 + 16/22 600 状态值 + 11px 说明。
   - 中枢网关：`已登录` / `未连接`；说明 `{host} · 最近 {HH:MM:SS}`（无则 `尚未登录成功`）。
   - 本地 MQTT：`已连接` / `未连接`；说明 `{host}:{port} · 发现 {n} 个实体`。
   - 巴法云：`已连接` / `未连接` / `未启用`（`enabled=false`）；说明 `订阅 {n} 个主题`，disabled 时 `BEMFA_UID 为空`。
   - 涂鸦本地 Zigbee：`轮询正常` / `无设备` / `等待轮询` / `轮询失败`；说明 `{n} 台子设备 · 最近 {HH:MM:SS}`。
   - KNX 轮询：`正常` / `等待` / `失败`；说明 `最近 {HH:MM:SS} · 模块 {module}`。
3. `设备与状态` + 计数胶囊 `{n} 台`；右侧筛选 chips：`全部 {n}`、`空调 {n}`、`地暖 · 新风 {n}`、`灯 · 窗帘 {n}`（按实际类型计数，0 项可保留但不显示为选中）。
4. 设备卡网格：**桌面 2 列**（gap 14），**<720 单列**。每卡（padding 16，圆角 12）：
   - 顶行：32×32 类型图标（surface-2 底）+ 名称 16/22 600 + 副标 11 mono faint `aid {aid} · KNX · 模块 {module}` / `aid {aid} · Zigbee · {cid}`；右侧状态胶囊 `已开启`（ok）或 `已关闭`（muted）。
   - 读数：`设定温度` 11 muted + `26°C`（26/30 600，数字 Inter）+ 只读 chips（如 `制冷` `中风`，来自 state 的 4/5 的派生显示，不可点）。无 `temp_dp` 的设备显示 11 muted 状态标签 + 主状态（开 / 关 / 风挡）。
   - 控制行：`开`/`关` 分段（各 40×26，选中 40×26 `--c-accent` 底）→ 温度步进 `− [26] +`（30 高）→ `设温` 按钮（30 高，accent-weak 底 + accent 字）。
   - 底行：11 mono faint 原始状态 `dp 1=true · 2=26 · 4=3 · 5=3`（仅 `st` 非空时显示）。
   - 窗帘类（`type: curtain`）把分段换成 `开` / `停` / `关`，分别发送 `open` / `stop` / `close`。
5. `运行日志` + `最近 150 条 · 3 秒自动刷新`；右侧 `全部` / `警告以上` 筛选 chip + `复制` 按钮。
   - 日志面板：`--c-code` 底、1px line、圆角 12、padding 12/16、mono 12/18。
   - 行格式：`HH:MM:SS`（宽 56，faint）+ `INFO|WARN|ERROR`（宽 38；INFO accent、WARN warn、ERROR err）+ `module`（宽 62，muted）+ message（fill）。
   - `暂无日志` 空文案。`全部` 显示 150 条；`警告以上` 只显示 WARN/ERROR。
   - 自动滚动：仅当用户距底部 ≤20 px 才滚到底；离开底部时不跳，并在右下角出现 `回到最新` 按钮；点击回到底并恢复自动滚动。复制 = 复制当前筛选后的文本。
6. 脚注 11 faint：`自动滚动到最新；向上翻看时暂停滚动，并在右下角显示「回到最新」按钮。`

**交互细节 / 反馈**

- 点击 `开`/`关` → `POST /api/cmd {aid, dp: state_dp, value: "true"|"false"}`。点击 `设温` → `{aid, dp: temp_dp, value: "<数字字符串>"}`。
- 发送中：**该设备**所有控制 disabled；被点按钮文字 `发送中…`；重复点击被忽略。成功：toast `已发送：{name} 开` / `已发送：{name} 关` / `已发送：{name} 设温 {n}°C`，随后立刻 `GET /api/status` 一次，并恢复可用。
- 失败（`ok:false` 或网络异常）：在卡片底部出现内联错误，`--c-err`，文案 `操作失败：网关未响应，请稍后重试`（有后端 `msg` 用后端文案）；不修改状态、不用 alert；控制恢复。
- 温度输入：初始 `state[temp_dp]`；`−`/`+` 步进 1 且 clamp 到 `[temp_min, temp_max]`；不合法（空/超范围）时 `设温` 禁用并显示 `温度需在 {min}–{max}°C 之间`（空为 `请输入温度`）。输入获得焦点后 3 秒刷新**不覆盖**用户改过的值。
- 首次加载：3 张骨架卡（同尺寸静态块）+ `aria-busy`；显示 `加载中…` 文字。
- 请求错误：顶部横幅 `无法连接控制台，正在重试…（上次成功 HH:MM:SS）` + [重试]；**保留最后一次数据**（不清空），3 秒后自动重试。
- 空设备：`还没有设备` + `去扫描设备，或手动添加一台。` + [扫描设备] [添加设备]。
- 状态缺失：主状态显示 `—`，读数显示 `—`；不崩溃、不把 `undefined` 渲染出来。
- 筛选切换不请求网络；只过滤当前数据；筛选计数必须等于过滤后条数。

**数据映射（对 /api/status）**

`links.gateway{ok,host,last_ok_ts}`；`links.mqtt{ok,host,port,discovery_count}`；`links.bemfa{enabled,ok,topic_count}`；`links.tuya{ok,devices,last_ts}`；`links.knx_poll{ok,ts,module}`；`devices[]{aid,name,type,transport,state,state_dp,temp_dp,temp_min,temp_max,module,cid}`；`topics[]{topic,device,kind,dp,last}`；`logs[]`；`uptime_s`。

### 4.2 扫描设备 `#/scan`（新功能）

**入口与触发**

- 进页面不发请求触发的扫描：读 `GET /api/scan` 得到快照。`status: idle` → 显示「尚未扫描」空态与 [开始扫描]。
- 点击开始 → `POST /api/scan`（202 或 200 已在跑）→ 进入 `running`。此后每 **1000 ms** `GET /api/scan`，直到 `done / partial / error`；`running` 时按钮禁用，文字 `扫描中…`。
- 扫描可能 45–60 秒：显示已用时（由 `started_at` 推），不画百分比/假进度条；`离开本页不影响扫描`（服务端后台线程），返回时读到快照。
- **不走 3 秒自动刷新**；`POST` 只在点击按钮时发；不自动定时扫。
- 刷新浏览器、重新打开 `#/scan` 或切页回来：都读同一份服务端内存的最近快照（`GET /api/scan`）；只有重启服务才回 `idle`。

**状态机（与桥栈一致）**：`idle → running → done | partial | error`；空结果也是一种 `done`。

**扫描完成（done）布局**

1. 页头：`扫描设备` + `发现已接入中枢网关的 Zigbee 子设备与 KNX 模块，并与桥接表比对。`
   右上：`● 扫描完成 · HH:MM:SS`。
2. 只读提示条：`只读扫描：不修改配置，不会发起 Zigbee 配网，也不会扫描 KNX 总线。`
3. 结果动作区：`扫描结果` + 12 faint `上次扫描 {HH:MM:SS} · 用时 {x.x} 秒 · 仅保存在内存，重启后清空`；右侧 `重新扫描` 主按钮（36 高，refresh 图标）。
4. 摘要卡（padding 16）：三组数字 `已接入设备` / `已桥接` / `未桥接`（28/34 600；未桥接用 accent）；右侧两行来源：`● Zigbee · {n} 个 · 读取正常`（ok 点）与 `● KNX · {n} 个 · 在线状态未知`（warn 点）。`sources.*.ok=false` 时对应行改成错误文案。
5. 筛选：`全部 {n}` / `未桥接 {n}` / `已桥接 {n}`（默认 `全部`，未桥接排前）＋ 搜索框（260×34，placeholder `搜索 cid、模块或名称`，匹配 cid/module/name，大小写不敏感）。
6. 结果表（桌面）：表头 36 高，行 56 高，列 **设备 / 在线 / 桥接 / DPS 读数 / 操作**：
   - 设备：名称 14/20 500 + 11 mono faint 的 `Zigbee · {cid}` 或 `KNX · 模块 {module}`。名称空时 `未命名子设备` / `未命名模块`。
   - 在线：圆点 + 文字；`true → 在线`（ok）、`false → 离线`、**`null → 未知`（warn，绝不写离线）**。
   - 桥接：`已桥接 · {aid}` 或 `已桥接 · {aid1、aid2}`（accent 胶囊）／ `未桥接`（surface-2 胶囊）。
   - DPS 读数：`24=false · 25=true`（11 mono）；无 → `—`；`device.error`/读 dps 失败 → `dps 读取失败`（err 色，但该行保留）。
   - 操作：未桥接 = `去桥接 →`（accent）；已桥接 = `查看 →`（muted）。
7. 脚注：`在线 = 网关明确回报；KNX 未返回在线字段时显示「未知」，不按离线处理。DPS 只展示读数，不猜语义。`
8. 其余状态（与 02b 状态板一一对应）：
   - **idle 尚未扫描**：标题 `尚未扫描`，正文 `点击开始扫描，查看网关里已经接入的 Zigbee 子设备与 KNX 模块。`，提示 `只读 · 不会修改配置`，按钮 `开始扫描`。
   - **running 正在扫描…**：正文 `依次读取 KNX 模块与 Zigbee 子设备。预计 45–60 秒，可离开本页。`，计时 `00:12`，按钮 `扫描中…`（禁用）。
   - **partial 部分结果**：警告横幅 `部分结果：{source} 读取失败 — {error}。{另一源} 的结果仍然可用。`；仍显示成功源的结果并可筛选；按钮 `重新扫描全部`。顶部 `errors[]` 可展开。
   - **error 扫描失败**：`网关无响应，或返回内容无法识别。请检查参数设置里的 gateway.host。` + [重试]。
   - **done 空**：`没有发现已接入的设备`；`网关已响应，但没有 Zigbee 子设备或 KNX 模块。确认设备已接入网关后再试。` + [重新扫描]。
   - **读快照失败（网络）**：顶部 `读取扫描结果失败，正在重试…` 横幅 + [重试]，保留上一次结果。
9. 带入桥接：点击未桥接行的 `去桥接 →` → 跳到 `#/bridges` 并展示顶部横幅
   `已从扫描带入 {Zigbee cid | KNX module} {id}`；`cid`/`module` 输入只读带入；`dps` 作为候选 chips 展示（如 `24=false`、`25=true`），**不自动映射到 dp**；`aid`/`name` 留空由用户填写；KNX 的 `knx` 地址/type 必须手填。只有点击保存才会写 `config.devices`。
   点击 `查看 →` → 跳到桥接设置并选中对应 aid 的设备（搜索该 aid）。

**窄屏（<720）**：表格变卡片（一列）：名称 + `未桥接` 胶囊 → `Zigbee · cid` mono → `在线` 与 dp 行 → 全宽 36+ 高的 `去桥接 →` 按钮；顶部摘要改 2 行；筛选 chips 可横向滑动不换行；不出现横向滚动条。

### 4.3 桥接设置 `#/bridges`

**数据源**：`GET /api/config` 的 `devices`（**不是** `/api/status` 的 devices；后者缺 `dp` 与 `knx`，不能编辑）。`rev` 共享给三个配置页。

**布局（≥1024）**：左列表 300 宽 + 右编辑器（fill，padding 20，圆角 14）。
- 左：`设备列表`（+ 计数）、`添加设备` 轻量按钮（plus 图标）；搜索框（placeholder `搜索 aid 或名称`）；列表（每项 46 高：名称 + `aid · KNX|Zigbee`，选中项 accentWeak 底）；底部 `8 台 · 5 空调 · 1 地暖 · 1 新风 · 1 灯`。
- 右编辑器：
  1. 顶行：设备名 20/26 600；副标 `aid ac1 · KNX · 模块 255`；右侧 `删除设备`（err 文本按钮）。
  2. `基本信息`：`名称`、`aid`；`类型`（下拉：空调 ac / 地暖 thermostat / 新风 freshair / 灯 light / 窗帘 curtain）；`传输`（分段 KNX / Zigbee）。
  3. `状态与温度`：`state_dp`、`temp_dp`、`temp_min`、`temp_max`（4 个字段一行）。
  4. `KNX 映射`（仅 KNX）：计数 `n 条`；表头 `DP / KNX 地址 / 类型`；每行是 3 个输入（DP 44 宽、地址 fill、类型 140 宽含下拉）＋ 删除 ×；`+ 添加映射`；说明 `type：0 开关 · 1 枚举 · 2 数值。addr 格式：12/1/0（段/段/段）。`
  5. Zigbee 设备把第 4 段换成 `cid`、`dp` 字段（`state_dp` 默认 = dp）。
  6. 底部（分隔线后）：`● 有未保存的更改`（warn）＋ `撤销` 文本按钮 ＋ `保存更改` 主按钮。
- 顶部保存成功横幅（持久，右 `知道了`）：`已保存 config.yaml，并备份为 config.yaml.bak。重启容器后生效。`
- 脚注：`保存前会确认：YAML 注释与排版会丢失（已自动备份 config.yaml.bak）。修改 aid 会改变 HA 实体 topic；保存后需重启容器生效。`

**增 / 删 / 改**

- `添加设备`：在列表加一行草稿并选中编辑器（不清空别处的未保存修改之前先确认）；新建默认 `传输 = Zigbee`；`aid`、`name` 为空。未保存前不请求。
- 改变 `传输`：弹确认 `切换传输会清空另一侧的映射字段。`；确认后清空另一侧字段（knx ↔ cid/dp），取消则不变。
- `删除设备`：确认对话框；如果 `topics[].device` 还引用它 → **阻止删除**：`该设备仍被 {n} 个巴法云主题引用（{topic1、topic2}）。请先改绑或删除这些主题。`，附 [去巴法云主题]。无引用 → `删除 空调1（ac1）？` [取消] [删除]。
- `撤销`：把编辑器重置为“最后一次载入/保存的值”，清除 dirty 状态。

**校验（前端即时 + 后端 400 → `errors[].field` 映射到字段下方）**

| 字段 | 规则 | 文案（错误） |
|---|---|---|
| aid | 必填、唯一，`^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$` | `aid 只能包含字母、数字、- 和 _，且不能包含空格（最长 48 位）。` |
| name | 必填 | `请填写设备名称。` |
| state_dp | KNX 时必须是 knx 的键；Zigbee 默认 = dp | `state_dp 必须是 KNX 映射里的 DP 键。` |
| temp_dp | 可选；有值时必须是 knx 的键 | `temp_dp 必须是 KNX 映射里的 DP 键。` |
| temp_min / temp_max | 有 temp_dp 时 0 ≤ min < max ≤ 50 | `温度范围需满足 0 ≤ 最低 < 最高 ≤ 50。` |
| KNX | 至少一条映射；dp 不重复；addr 形如 `10/1/2`；type 0/1/2 | `请至少添加一条 KNX 映射。` / `DP 重复：{dp}。` / `KNX 地址格式应为「段/段/段」，例如 12/1/0。` |
| cid | Zigbee 必填 | `请填写 cid（Zigbee 节点 id）。` |
| dp | Zigbee 必填，数字字符串 | `dp 必须是数字字符串，例如 25。` |
| 改 aid 被主题引用 | 若 `topics[].device` = 旧 aid | `主题 {topic} 还绑定着旧 aid，请先到巴法云主题改绑。` |
| 警告（可保存） | 同 cid 被多个 aid 使用 | 黄色内联 `同一 cid 已被 {n} 个 aid 使用，确认是否多回路。` |
| 改 aid | 影响 HA 实体 topic | 字段下提示 `修改 aid 会改变 HA 实体 topic。` |

**保存流程（devices / topics / params 三页同构，复用同一组件）**

1. `有未保存的更改` 时 `保存` 可点；无改动时 `保存` 禁用（opacity 0.5）。
2. 本页会话**第一次保存**：确认对话框 `保存并重写 config.yaml？` 正文 `YAML 注释与原有排版会丢失。旧文件会备份为 config.yaml.bak。保存后需重启容器生效。` [取消] [确认保存]。
3. 保存中：按钮文字 `保存中…`、disabled；禁止重复提交。
4. 成功 → `toast：已保存 config.yaml，重启容器后生效。` + 顶部持久横幅 `已保存 config.yaml，并备份为 config.yaml.bak。重启容器后生效。`（有 `知道了`）；使用返回的新 `rev`，清 dirty，用返回值刷新表单。
5. **409 conflict** → 顶部警告横幅 `配置已被其他页面修改，你的更改未保存。` + [重新载入最新配置]（点击前确认放弃本地更改）；重新载入后更新 rev，**保存按钮在重新载入前保持禁用**。
6. **400 validation** → 字段下红字 + 字段红描边；顶部 summary `保存失败：请修正 N 个字段。`；不清空已填内容。
7. **500 readonly** → 错误横幅 `config.yaml 当前不可写：请把 docker-compose.yml 的 ./config:/config:ro 改成 :rw 后重建容器。`
8. **IO error / 网络错误** → 横幅 `保存失败：请求发送失败，你的更改仍在表单里。` + [重试]，输入保留。
9. 成功保存后**绝不**自动重启容器；页面只负责提示「重启容器后生效」。
10. 未保存离开（点其它设备/导航/刷新）：确认框 `放弃未保存的更改？`；`beforeunload` 监听。

**「从扫描带入」态**（03b 状态板第一张）：顶部 accent 横幅 `已从扫描带入 Zigbee 设备 {cid}`（或 KNX module）；`cid`/`module` 只读；候选 dps 仅展示；这时 `aid` 为空，保存按钮在必填补齐前禁用。KNX 带入只填 `module`，其余靠手填。

**窄屏**：列表折叠为设备选择器（select 或可搜索面板）；编辑器变整屏；字段纵向堆叠；底部 sticky 保存条（`有未保存的更改` + 44 高 `保存更改`）；页面左右 16。输入 44 高、16px 字。

### 4.4 巴法云主题 `#/bemfa`

- 页头：`巴法云主题` + `小爱 / 米家通过巴法云主题控制设备。主题名最后三位必须是设备类型。` 右上胶囊：`● mqtt.bemfa.com:9501 · 已连接`（或 `未启用`）。
- 凭据提示条：`BEMFA_UID 已配置（不显示）。凭据在 config/secrets.env 中手改，这里只读。`（锁图标 15）。
- 主体：左侧主题表卡片（fill）+ 右侧 300 宽 3 张说明卡。
- 表：`主题映射` + `{n} 条` + 右上 `添加主题`（accent，plus）。列：**主题 (110) / 绑定设备 (fill) / 类型 (100) / DP (40) / 最近消息 (92) / 操作 (84)**；行高 60；行间 1px line。
  - 主题 mono 13；绑定设备 `名称` + 11 mono `aid`；类型胶囊文案如 `空调 ac`；DP mono 12；最近消息胶囊 `on`（okWeak/ok）`off`（okWeak/ok，或同色系）`—`（surface2/faint）；操作 `编辑`（accent）/ `删除`（err）。
  - 底部脚注 `{n} 个主题 · {m} 条已有最近消息 · 最近消息来自巴法云，on / off 为回写状态。`
- 右侧卡 1 `巴法云连接`：`● 已连接`、`mqtt.bemfa.com:9501`、`🔒 BEMFA_UID 已配置`、`凭据在 config/secrets.env 中手动修改，不在 Web 中显示或编辑。`
- 右侧卡 2 `主题名后缀规则`：`001 插座` `002 灯` `005 空调` `006 开关` `009 窗帘` + `后缀与类型不匹配时保存前给出警告。`
- 右侧卡 3 `固定行为`：`空调（ac）：开 / 关与设温固定走 dp 1 / 2。` / `窗帘（curtain）：dp 填 1，值 open / close / stop。` / `dp 留空：使用设备的主状态 DP（state_dp）。`

**添加 / 编辑对话框**（04b 状态板）：标题 `添加主题` / `编辑主题`。
字段：`主题`（例如 `BEDROOM002`，mono）、`绑定设备`（下拉，显示 `示例灯 · light1`）、`类型`（下拉：空调 ac / 灯 light / 开关 switch / 插座 socket / 窗帘 curtain / 场景 scene）、`dp（可选）`（placeholder `留空 = 设备主状态 dp`）；提示 `主题名后缀：001 插座 · 002 灯 · 005 空调 · 006 开关 · 009 窗帘。`；按钮 [取消] [保存]。

**校验**

- topic：非空、唯一、不得含空白或 `/ + #` → `主题不能为空、不能包含空白或 / + #，且不能重复。`
- device 必须是现有 aid → `绑定的设备不存在，请重新选择。`
- suffix 与 kind 不一致（warning，不阻断）→ 黄条 `后缀 {last3} 表示{类型名}，与当前类型「{kind}」不一致。仍可保存，但会先提示。`
- dp 可留空；填了必须数字 → `dp 必须是数字字符串或留空。`
- 删除确认：`删除 {topic} 后，小爱 / 米家将不再能控制 {name}。保存并重启容器后生效。` [取消] [删除]。
- 空态：`还没有巴法云主题` / `添加主题后，小爱 / 米家就能通过巴法云控制设备。` / [添加主题]。
- `BEMFA_UID` 为空：`巴法云未启用：BEMFA_UID 为空。请到 config/secrets.env 里填写后重启容器。`（只读，不出现输入框）。
- 保存 / 冲突 / 校验错误 / 只读 / 成功流程与 4.3 完全一致（`section: "topics"`，同一 `rev`）。
- `最近消息` 来自 `/api/status` 的 `topics[].last`，随 3 秒刷新更新，但不覆盖打开的对话框。

### 4.5 参数设置 `#/settings`

- 页头 `参数设置` + `config.yaml 中的网络与轮询参数。凭据不在这里显示或修改。` 右上胶囊 `可写字段 10 项`。
- 只允许下面 **10 个白名单字段**（顺序即界面顺序）：

| 卡片 | 字段 | 单位/约束 | 界面文案 |
|---|---|---|---|
| 网关 | `gateway.host` | host；非空、无 `http://`/端口/路径、≤253 | 网关地址 |
| 网关 | `gateway.poll_interval` | 整数 2–3600 秒 | KNX 轮询间隔 |
| Zigbee 轮询 | `tuya.poll_interval` | 整数 2–3600 秒 | 轮询间隔 |
| Web 控制台 | `web.port` | 1–65535；提示 ≥1024 | 监听端口 |
| MQTT | `mqtt.host` | host（允许 compose 服务名） | 主机 |
| MQTT | `mqtt.port` | 1–65535 | 端口 |
| MQTT | `mqtt.base_topic` | 非空 `[A-Za-z0-9_.-]+` | base_topic |
| MQTT | `mqtt.discovery_prefix` | 同上 | discovery_prefix |
| 巴法云 | `bemfa.server` | host | 服务器 |
| 巴法云 | `bemfa.port` | 1–65535 | 端口 |

- 布局：左表单 fill（4 段卡：`网关` → `Zigbee 轮询` + `Web 控制台` 并排 → `本地 MQTT / Home Assistant` → `巴法云`）；右 300 宽：`凭据（只读）` 卡 + `保存与生效` 卡。
- 每个字段：标签行（中文标签 + 右侧 10 mono 字段路径），输入框（36，surface-2），单位在框内右侧（如 `秒`）。字段多的一行 4 个：`mqtt.host`（fill）`mqtt.port` 92、`base_topic` 136、`discovery_prefix` 186。
- **`shadowed`**（被环境变量/secrets 覆盖）：字段下方一行黄色提示，例 `被 GW_HOST 覆盖：保存后不生效（仍使用 192.168.1.90）。` —— 只要 API 的 `shadowed` 含该字段就显示；不得让用户以为保存生效。
- 凭据卡：标题 `凭据（只读）`（锁图标）；说明 `不显示值，也不可通过 Web 修改。在 config/secrets.env 中手动编辑。`；列 7 个名字（无值、无输入框）：`GW_USER` `GW_PASS` `GW_DEV` `GW_LOCAL_KEY` `BEMFA_UID` `MQTT_USER` `MQTT_PASS`。
- 保存与生效卡：`保存只写这 10 个白名单字段；首次保存会确认 YAML 注释将丢失，并自动备份 config.yaml.bak。` + 代码块 `docker compose restart zsh-bridge` + `保存后固定提示「重启容器后生效」。`
- 底部 sticky 保存条：`● 有 {n} 项未保存的更改` + `撤销` + `保存参数`（主按钮 34 高）。
- 保存 / 冲突 / 400 / 只读 / 成功 / `重启容器后生效` 流程同 4.3（`section:"params"`）。
- 校验文案：host → `主机地址不能包含 http://、端口或路径。`；端口 → `端口需在 1–65535 之间。`；轮询 → `轮询间隔需为 2–3600 的整数。`；topic 前缀 → `只能使用字母、数字、_ . -，且不能为空。`
- `web.port` 字段说明：`改端口后需同步 docker-compose.yml 的 ports 映射。`
- **凭据绝不进入 DOM**：`GET /api/config` 响应不得带 secrets；`POST` 请求也只带上面 10 个字段；界面没有任何密码输入框。
- 无改动时 `保存参数` 禁用；背景轮询不覆盖当前编辑值。

---

## 5. 响应式 / 无障碍 / 动效

- 断点：`≥1024` 桌面（侧栏 232、有表格）；`720–1023` 紧凑（侧栏 72 图标、卡 2 列）；`<720` 手机（底部标签栏 60、单列、表格替卡片）。
- 手机：页面左右 16；标题 22/28；输入和按钮 44 高；输入字号 16px（防 iOS zoom）；页面底部留出 `tabbar + env(safe-area-inset-bottom)` 的内边距；弹层改 bottom sheet。
- 不出现横向滚动：`min-width:0` 的 flex 子项 + `overflow-wrap:anywhere`；cid/地址在窄屏折行。
- 触屏无 hover 依赖：所有 hover 只在 `@media (hover:hover) and (pointer:fine)` 里；隐藏信息不靠 hover。
- 键盘：Tab 顺序与视觉一致；所有 icon-only 按钮有 aria-label（`刷新`、`删除映射`、`关闭` 等）；对话框焦点捕获、Esc 关闭、关闭后回焦；`<button>` 实体；表格用语义 `<table>` 或 role=table。
- `aria-live="polite"`：toast、保存/失败摘要；`aria-busy`：加载态。
- `prefers-reduced-motion: reduce`：去位移/缩放，保留 opacity/color。
- 对比度：正文与语义文字全部 AA（见 §3.1 数字）；禁用文字豁免。

---

## 6. 对接口可行性意见的纳入（桥栈）

| 桥栈约束 | 本设计的落点 |
|---|---|
| `/api/scan` 用 `POST` 触发、`GET` 读快照；状态 idle/running/done/partial/error；45–60 秒所以异步 | §4.2 全部状态、1s 轮询、禁用按钮、计时；状态板 02b |
| 扫描不进 3 秒轮询；结果只在服务端内存（重启清空） | §2.2、S-16；文案「仅保存在内存，重启后清空」 |
| KNX `online:null` 显示「未知」，不能显示离线 | 表格在线列与 S-07、脚注 |
| 扫描结果可预填桥接表单（kind/cid/module、dps 仅候选） | §4.2.9；03b 第一张卡；S-11、B-19 |
| `GET/POST /api/config`、`rev` 冲突、字段级 errors、`.bak`、原子写；400/409/500 | §4.3 保存流程 1–10；03b 第 2–4 卡 |
| 10 个白名单参数、`shadowed`、凭据不读不写 | §4.5 全表；`shadowed` 提示行；凭据卡只列名 |
| `docker-compose.yml` 的 `:ro` 必须改 `:rw` | 只读错误文案直接点名 `./config:/config:ro` → `:rw`（接受 E-13）；未替用户改 compose（不在 UI 范围内） |
| 保存丢 YAML 注释；需 `.bak` 与确认 | 首次保存确认对话框；保存成功横幅提 `config.yaml.bak` |
| 修改 aid / base_topic 会改 HA 实体 topic | 字段提示 + 脚注 + B-20 |
| 不能 dump `self.cfg`/secrets | 验收 S-a：设计仅约定 `/api/config` 字段；DOM 中不存在任何 secrets 值 |
| 配置可写状态 | `writable:false` 时顶部只读横幅（03b D 卡）+ 禁用保存按钮 |

**设计依赖的接口约定（按桥栈草案，不新增）**

```text
GET  /api/scan  → { status, started_at, finished_at, duration_ms,
                    sources:{knx:{ok,count,error}, zigbee:{ok,count,error}},
                    devices:[{kind,id,cid,module,name,online,bridged,aids,dps,error}],
                    errors:[] }
POST /api/scan  → 202/200 + 当前快照（running 时重复 POST 不重开）
GET  /api/config → { ok, rev, writable, params, devices, topics, shadowed }
POST /api/config ← { section:"params"|"devices"|"topics", rev, data }
                  → 200 {ok,rev,saved_at,backup,restart_required:true,warnings[]}
                  → 400 {ok:false,code:"validation",errors:[{field,msg}]}
                  → 409 {ok:false,code:"conflict"}
                  → 500 {ok:false,code:"readonly"|"io_error",msg}
```

`params` 的精确形状由实现定；界面按 §4.5 的 10 个点读/写。`devices[]` 要含 `knx` 映射与 `dp`（来自 raw config，不含 `transport` 派生字段）——设计以“GET /api/config 的 devices 可直接编辑”为准。

---

## 7. 可判定验收清单

> 每条均可用「看 DOM / 操作 / 查网络请求」判定。`<=` 表示窄屏条件。**共 116 条**。未通过项直接退回实现。

### A. 全局与令牌（G-01 … G-15）

- [ ] **G-01** `:root` 恰好含 §3.1 的 19 个 `--c-*` 变量；`PAGE` 里 `:root` 以外的 CSS/HTML/JS 不出现裸 hex 颜色（`grep -E '#[0-9a-fA-F]{3,8}'` 只命中 token 块；SVG 图标用 `currentColor`）。
- [ ] **G-02** 不引用任何外部资源：无 `<link>` 到 CDN/字体、无 `@import`、无新依赖/构建步骤。改后 `python -m zsh_bridge` 直接启动，页面可打开。
- [ ] **G-03** 左侧/底部导航恰 5 项，顺序文案 = 现状、扫描设备、桥接设置、巴法云主题、参数设置；当前项 = accentWeak 底 + accent 文字/图标。
- [ ] **G-04** ≥1024px：侧栏宽 232，内容左右 padding 32；1440 视口下内容区宽 1144；无横向滚动。
- [ ] **G-05** ≤720px：侧栏隐藏，底部标签栏显示且高 60 + `env(safe-area-inset-bottom)`；页面左右 padding 16；无横向滚动（360px 检查）。
- [ ] **G-06** ≤720px 所有可点目标 ≥44px 高；桌面主按钮/输入 36 高、小控件 ≥30 高。
- [ ] **G-07** 禁用态：`disabled` + 视觉 disabled 色（不能只靠透明）；点击无网络请求。
- [ ] **G-08** 键盘 focus 有 2px accent 可见环（`:focus-visible`）；鼠标点击不强制出现。
- [ ] **G-09** hover 样式均包在 `@media (hover:hover) and (pointer:fine)` 里。
- [ ] **G-10** 按下态：`:active {transform:scale(.97)}`，150–160ms `--ease-out`；不存在 `transition: all`；transition 只列 transform/opacity/color/background-color/border-color。
- [ ] **G-11** 任何状态（在线/失败/已桥接等）都有 6px 圆点 + 文字，不以颜色为唯一线索。
- [ ] **G-12** toast 用 `aria-live="polite"`，3000ms 自动消失；错误不会只出现在 toast（必须同时在原位持久显示）。
- [ ] **G-13** `PAGE` 中不再出现 `alert(` 或 `confirm(`（改内联错误/对话框）。
- [ ] **G-14** 3 秒 `/api/status` 刷新不覆盖聚焦/已改的输入、不关闭已打开对话框、不改变日志滚动位置和当前筛选；刷新后滚动条不回顶。
- [ ] **G-15** 所有 `fetch` 有 try/catch；失败时出现可见文案 + [重试]，且保留上一次的数据（不清屏）。

### B. 现状查看（O-01 … O-20）

- [ ] **O-01** 页头文案精确：标题「现状」28/36 600；副标题「网关、MQTT 与设备的运行状态，每 3 秒自动刷新。」；右上「实时 · HH:MM:SS」+ 30×30 刷新按钮（aria-label 立即刷新）。
- [ ] **O-02** 5 张链路卡顺序为 中枢网关 → 本地 MQTT → 巴法云 → 涂鸦本地 Zigbee → KNX 轮询；每张有图标、名称、状态点、状态值、说明。
- [ ] **O-03** `bemfa.enabled=false` 时显示「未启用」+ 说明「BEMFA_UID 为空」；enabled 且 ok=false 显示「未连接」。
- [ ] **O-04** 设备计数为 devices.length；筛选 chip 计数 = 实际类型计数：`全部 n`、`空调 n`、`地暖 · 新风 n`、`灯 · 窗帘 n`；点击后可见条数等于 chip 数字。
- [ ] **O-05** 设备卡副标为 11 mono：`aid {aid} · KNX · 模块 {module}` 或 `aid {aid} · Zigbee · {cid}`；名称 16/22 600。
- [ ] **O-06** 状态胶囊由 `state[state_dp]` 真假决定：真 →「已开启」+ ok 色；假 →「已关闭」+ muted；缺 state → 显示「—」，不得出现 `undefined`。
- [ ] **O-07** 有 temp_dp 的卡显示「设定温度」+ `state[temp_dp]°C`（26/30 600）；无 temp_dp 的卡显示主状态（开/关或风挡），不显示设温控件。
- [ ] **O-08** 点「开」发 `POST /api/cmd` body 恰为 `{aid, dp:state_dp, value:"true"}`；点「关」`value:"false"`。点「设温」发 `dp:temp_dp` 与数字字符串 value。
- [ ] **O-09** 请求中该设备控制全部 disabled；按钮显示「发送中…」；重复点击不产生第二条请求。
- [ ] **O-10** 成功 toast 文案 `已发送：{name} 开` / `已发送：{name} 关` / `已发送：{name} 设温 {n}°C`；随后发出一次 `GET /api/status`。
- [ ] **O-11** 失败时卡片内出现 `操作失败：网关未响应，请稍后重试`（或后端 msg）err 文案，状态不被乐观改写，控制恢复可用。
- [ ] **O-12** 温度输入：点 −/+ 步进 1 且不越界 [temp_min, temp_max]；超出范围时「设温」禁用并显示 `温度需在 {min}–{max}°C 之间`；空值显示 `请输入温度`。
- [ ] **O-13** 输入框聚焦且用户已改值后，3 秒刷新不得把值改回 state 值；若未编辑则跟随 state 更新。
- [ ] **O-14** curtain 类型显示 开/停/关 三按钮，分别发送 open/stop/close（`/api/cmd` value 对应）。
- [ ] **O-15** 首次加载显示 3 张同尺寸骨架 + `aria-busy`；加载失败显示 `无法连接控制台，正在重试…（上次成功 HH:MM:SS）` + [重试]，且保留旧数据。
- [ ] **O-16** 无设备时显示 `还没有设备` + `去扫描设备，或手动添加一台。` + [扫描设备] [添加设备]（可跳到对应视图）。
- [ ] **O-17** 日志面板标题行有「运行日志」+「最近 150 条 · 3 秒自动刷新」+ 全部/警告以上 筛选 + 复制；「警告以上」只显示 WARN/ERROR 行。
- [ ] **O-18** 日志行 = HH:MM:SS（宽 56）+ 级别（宽 38）+ module（宽 62）+ 消息，mono 12/18；INFO=accent、WARN=warn、ERROR=err；空显示「暂无日志」。
- [ ] **O-19** 日志自动滚动仅当距底部 ≤20px；向上滚动后不出新跳转，右下出现「回到最新」按钮；点击回到底并恢复自动滚动。复制=当前筛选文本。
- [ ] **O-20** 窄屏：链路卡改列表行（6px 点 + 名称 + 状态），设备卡单列，`开/关`与步进 44 高，不横向滚动。

### C. 扫描设备（S-01 … S-20）

- [ ] **S-01** 进 `#/scan` 不自动 `POST /api/scan`；`status=idle` 显示「尚未扫描」+ 说明 + [开始扫描]。
- [ ] **S-02** 点击 [开始扫描] 只发一次 `POST /api/scan`；`running` 时按钮 disabled 且文字「扫描中…」；重复点击不发第二个 POST。
- [ ] **S-03** `running` 时每 1000ms 调 `GET /api/scan`；显示 `正在扫描…` 与已用秒数（由 started_at 推）；没有百分比假进度条。
- [ ] **S-04** `done` 时显示 `已接入设备 {n}`、`已桥接 {n}`、`未桥接 {n}`，数字与 `devices` 中对应计数一致（bridged 计数 = `bridged=true` 数）。
- [ ] **S-05** 摘要卡右侧有 `Zigbee · {n} 个 · 读取正常` 与 `KNX · {n} 个 · 在线状态未知`（来源 ok 时）；`sources.*.ok=false` 时显示失败文案。
- [ ] **S-06** 表格列头精确为 设备 / 在线 / 桥接 / DPS 读数 / 操作；桌面行高 56，表头 36；≤720 变卡片，无横向滚动。
- [ ] **S-07** `online===null` 显示「未知」+ warn 点，绝不显示「离线」；true →「在线」；false →「离线」。
- [ ] **S-08** 桥接列：bridged=true 显示 `已桥接 · {aid(s)}`（多 aid 用 、），false 显示「未桥接」。
- [ ] **S-09** DPS：`dp {k}={v}` 用 ` · ` 连接；无读数 `—`；`error` 或 dps 缺失（且不是 KNX）显示 `dps 读取失败` err 色且该行仍存在。
- [ ] **S-10** 筛选 全部/未桥接/已桥接 的计数与结果一致；默认全部；未桥接排最前；搜索 cid/module/name，大小写不敏感。
- [ ] **S-11** 未桥接行点「去桥接 →」→ 桥接设置顶部出现 `已从扫描带入 …` 横幅，cid/module 已填且只读，候选 dps chips 展示，aid/name 为空，保存前不发 `/api/config`。
- [ ] **S-12** 已桥接行点「查看 →」→ 桥接设置选中该 aid 的设备；不改任何数据。
- [ ] **S-13** `partial` 显示含「部分结果」的警告横幅且带失败源与 error；成功源的结果仍可看可筛；有「重新扫描全部」。
- [ ] **S-14** `error` 显示 `扫描失败` + `网关无响应，或返回内容无法识别。请检查参数设置里的 gateway.host。` + [重试]。
- [ ] **S-15** 空结果显示 `没有发现已接入的设备` + 说明 + [重新扫描]。
- [ ] **S-16** 在「现状」停留 9 秒内不出现任何 `/api/scan` 请求；只有点击或 running 轮询时才有。
- [ ] **S-17** 切到别页再回来、刷新浏览器或重新打开 `#/scan`，都保留最近一次扫描状态/快照（服务端内存，进页面读 `GET /api/scan`）；只有重启服务才回 `idle`。
- [ ] **S-18** 完成后的「重新扫描」按钮同样只发一次 POST /api/scan，并回到 running 视觉。
- [ ] **S-19** 读快照网络失败时显示 `读取扫描结果失败，正在重试…` + [重试]，保留上一次结果。
- [ ] **S-20** 窄屏扫描卡片含 名称/`未桥接`、`Zigbee · cid`、在线与 dps、全宽「去桥接 →」，所有触控高 ≥44。

### D. 桥接设置（B-01 … B-21）

- [ ] **B-01** 页面数据来自 `GET /api/config` 的 `devices`（不是 `/api/status`）；用 `/api/status` 的 devices 不能编辑 knx/dp → 不满足即失败。
- [ ] **B-02** 左列表有计数、搜索（按 name/aid 过滤，纯本地）、`添加设备`；行副标含 aid 与 KNX|Zigbee；选中项为 accentWeak 底。
- [ ] **B-03** 点 `添加设备` 新增草稿（默认 Zigbee），编辑区可编辑，未保存前无写入请求。
- [ ] **B-04** KNX 设备编辑区包含 名称/aid/类型/传输 + module/state_dp/temp_dp/temp_min/temp_max + KNX 映射行（DP/地址/类型/删除）+ 添加映射；Zigbee 设备对应 cid/dp。
- [ ] **B-05** 切换「传输」弹确认（含「切换传输会清空另一侧的映射字段」）；确认后清空另一侧字段；取消不变。
- [ ] **B-06** KNX 映射：可加/删行；dp 重复报 `DP 重复：{dp}。`；空映射报 `请至少添加一条 KNX 映射。`；addr 不合法报 `KNX 地址格式应为「段/段/段」，例如 12/1/0。`
- [ ] **B-07** 校验错误文案与 §4.3 表一致：aid 格式、name 必填、state_dp 属于 knx、temp 区间、cid 必填、dp 数字。
- [ ] **B-08** 无改动时「保存更改」禁用；改动后出现 `● 有未保存的更改` 且按钮可用。
- [ ] **B-09** 本页第一次保存弹 `保存并重写 config.yaml？` 确认，正文包含「YAML 注释与原有排版会丢失」与「config.yaml.bak」；有 [取消] [确认保存]。
- [ ] **B-10** 保存时 `POST /api/config` 携带 section=devices、rev、devices；按钮变 `保存中…` 且禁用；成功显示 toast 与持久横幅 `已保存 config.yaml，并备份为 config.yaml.bak。重启容器后生效。`，并更新 rev。
- [ ] **B-11** 409：显示 `配置已被其他页面修改，你的更改未保存。` + [重新载入最新配置]；重新载入前保存按钮禁用；点击后重新 GET `config` 并获取新 rev。
- [ ] **B-12** 400：`errors[].field` 对应字段下方红字；顶部 `保存失败：请修正 N 个字段。`；已填内容保留。
- [ ] **B-13** 500 readonly：横幅含 `config.yaml 当前不可写` 与 `docker-compose.yml` 的 `./config:/config:ro` → `:rw` 指引。
- [ ] **B-14** 网络/IO 失败：横幅 `保存失败：请求发送失败，你的更改仍在表单里。` + [重试]，不清空输入。
- [ ] **B-15** 删除被主题引用的设备被阻止，提示包含 `该设备仍被 N 个巴法云主题引用` 与 [去巴法云主题]；无引用的删除有确认对话框。
- [ ] **B-16** 切换设备/离开页面且有改动时确认 `放弃未保存的更改？`；`beforeunload` 生效。
- [ ] **B-17** `撤销` 恢复到最后一次载入/保存的值并清除 dirty 提示。
- [ ] **B-18** 保存后不自动重启；文案固定含「重启容器后生效」。
- [ ] **B-19** 从扫描带入时：横幅、只读 cid/module、候选 dps 出现；未补 aid 前保存禁用；保存后才出现新设备。
- [ ] **B-20** 修改 aid 时字段下出现 `修改 aid 会改变 HA 实体 topic。`；若该 aid 被主题引用，则显示字段错误 `主题 {topic} 还绑定着旧 aid，请先到巴法云主题改绑。` 并阻止保存。
- [ ] **B-21** 窄屏：列表折叠为选择器、编辑区整屏、底部 sticky 44 高「保存更改」；输入 44 高、字号 16。

### E. 巴法云主题（M-01 … M-15）

- [ ] **M-01** 表格列头为 主题 / 绑定设备 / 类型 / DP / 最近消息 / 操作；数据来自 `/api/config.topics`，`last` 来自 `/api/status.topics[].last`。
- [ ] **M-02** 顶行胶囊 `mqtt.bemfa.com:9501 · 已连接`；未连接/未启用时文案切换（未启用时显示「未启用」）。
- [ ] **M-03** 凭据条文案 `BEMFA_UID 已配置（不显示）…`；页面 DOM 内不出现 UID 明文与任何 secrets 值。
- [ ] **M-04** 右侧 3 卡：巴法云连接、主题名后缀规则（5 行）、固定行为（ac/curtain/dp 留空 3 条）。
- [ ] **M-05** `添加主题` 打开对话框：主题、绑定设备、类型（6 个选项）、dp（可选，placeholder `留空 = 设备主状态 dp`）、[取消][保存]。
- [ ] **M-06** 重复/非法 topic 报 `主题不能为空、不能包含空白或 / + #，且不能重复。`；不存在设备报 `绑定的设备不存在，请重新选择。`；dp 非法报 `dp 必须是数字字符串或留空。`
- [ ] **M-07** 后缀与 kind 不一致时显示黄色 warning 且仍可保存（`仍可保存，但会先提示`）；文案包含 `后缀 {last3} 表示…`。
- [ ] **M-08** 保存/冲突/400/只读/成功流程与桥接相同（section=topics，同一 rev）；
- [ ] **M-09** 删除确认文案 `删除 {topic} 后，小爱 / 米家将不再能控制 {name}。保存并重启容器后生效。`
- [ ] **M-10** 空态 `还没有巴法云主题` + 说明 + [添加主题]；`BEMFA_UID` 空时显示未启用提示（不出现输入框）。
- [ ] **M-11** 最近消息 `on`/`off` 胶囊，缺省 `—`；随 3 秒刷新更新但不覆盖打开的对话框。
- [ ] **M-12** 主题行 `编辑`/`删除` 可点；编辑打开带当前值的同一对话框。
- [ ] **M-13** 类型下拉显示 空调 ac / 灯 light / 开关 switch / 插座 socket / 窗帘 curtain / 场景 scene（与 bemfa.py 分支一致）。
- [ ] **M-14** `dp 留空` 保存后在 `GET /api/config` 读回时仍为缺失或按核心归一（由实现）；界面在无 dp 时显示「使用设备主状态 DP」而不是空白误读。
- [ ] **M-15** 窄屏主题表变卡片（topic 胶囊 + 设备 + 类型/dp + 最近消息 + 编辑/删除），不横向滚动。

### F. 参数设置（P-01 … P-13）

- [ ] **P-01** 页面恰好 10 个输入字段，路径与 §4.5 表一致；没有额外可写字段。
- [ ] **P-02** 凭据卡列 7 个名字（GW_USER/GW_PASS/GW_DEV/GW_LOCAL_KEY/BEMFA_UID/MQTT_USER/MQTT_PASS），无值、无输入框、只读说明含 `config/secrets.env`。
- [ ] **P-03** `POST /api/config` 的 `section=params` 请求体只包含 10 个白名单字段；不含任何 secret。
- [ ] **P-04** `shadowed` 含某字段时该字段下显示黄色 `被 {ENV} 覆盖：保存后不生效` 文案；样例可放 GW_HOST。
- [ ] **P-05** 校验：host 含 scheme/端口/路径报 `主机地址不能包含 http://、端口或路径。`；port 越界报 `端口需在 1–65535 之间。`；interval 越界报 `轮询间隔需为 2–3600 的整数。`；topic 前缀非法报 `只能使用字母、数字、_ . -，且不能为空。`
- [ ] **P-06** web.port 字段下有 `改端口后需同步 docker-compose.yml 的 ports 映射。`
- [ ] **P-07** 保存 / 冲突 / 400 / 500 / 成功流程同 §4.3（section=params）。
- [ ] **P-08** 保存成功后的持久提示含 `重启容器后生效`；「保存与生效」卡代码块含 `docker compose restart zsh-bridge`。
- [ ] **P-09** 无改动时 `保存参数` 禁用；底部条显示 `有 n 项未保存的更改`，n 随改动数变化。
- [ ] **P-10** 3 秒轮询不覆盖已改字段；`撤销` 恢复加载值。
- [ ] **P-11** 每个字段有中文标签；能放下的字段在标签行右侧显示 10px mono 字段路径（gateway.host / mqtt.host / mqtt.port / web.port / bemfa.server / bemfa.port / tuya.poll_interval）；窄字段用字段名本身作标签（base_topic、discovery_prefix）或仅中文标签（gateway.poll_interval），不得截断或溢出错位；单位「秒」在输入框内右侧。
- [ ] **P-12** 页面没有「立即重启」「热更新」按钮，也不发任何重启请求。
- [ ] **P-13** 窄屏字段单列、保存条 sticky、输入 44 高 16px 字。

### G. 响应式 / 无障碍 / 动效（R-01 … R-12）

- [ ] **R-01** 在 360、390、768、1024、1440 五个宽度均无横向滚动条（可 `document.documentElement.scrollWidth <= innerWidth`）。
- [ ] **R-02** 390 宽下 5 个底部标签等宽、文字不换行、图标 18、高度 60；标签栏 fixed 且不遮住最后内容（底部 padding 足够）。
- [ ] **R-03** 所有窄屏输入字号=16px（`getComputedStyle(input).fontSize`）、高度 ≥44。
- [ ] **R-04** 窄屏对话框为 bottom sheet（贴底、全宽、上圆角）且能关闭。
- [ ] **R-05** 图标按钮都有 aria-label；toast/alert 有 `aria-live`；dialog 有 `role="dialog" aria-modal="true"`。
- [ ] **R-06** 键盘 Tab 能走完导航、控件、对话框；Esc 关对话框；关闭后焦点回到触发按钮。
- [ ] **R-07** `prefers-reduced-motion: reduce` 下无 transform 动效，仍有颜色/opacity 变化。
- [ ] **R-08** 文本对比度：--c-text、--c-text-muted、--c-text-faint 在其实际底色上 ≥4.5:1（数值见 3.1）；状态文字不只靠颜色。
- [ ] **R-09** 页面无 `transition: all`；无超过 200ms 的 UI 位移动画（toast 也 ≤200ms 入、可无出场）。
- [ ] **R-10** 手机端 hover-only 信息不存在；触屏可完成所有操作（扫描、编辑、保存、筛选）。
- [ ] **R-11** 所有 `aria-busy` 只在加载中为 true，加载结束移除。
- [ ] **R-12** 所有日期/时间以本地时间 `HH:MM:SS` 24 小时制显示；时长为 `N 天 HH:MM` 形式；无「刚刚」等模糊文案。

**合计 116 条**：G 15 + O 20 + S 20 + B 21 + M 15 + P 13 + R 12 = 116。
核对命令：`grep -c '^- \[ \] \*\*[A-Z]' docs/design.md` → `116`。

### 关键 21 条（阶段验收优先抽查）

G-01、G-05、G-06、G-11、G-13、G-14、O-08、O-11、O-18、O-19、S-01、S-03、S-07、S-11、S-13、B-09、B-10、B-11、B-13、M-07、P-04。

---

## 8. 明确未覆盖（非目标）

- Zigbee 配网 / 新设备入网（「尚未接入网关」的设备无法扫描）；KNX 总线扫描；`exportConfig` 自动生成 KNX 地址映射；mDNS / UDP / 网段扫描。
- 修改 `secrets.env`；任何凭据的显示、编辑、验证；登录鉴权（沿用内网无鉴权）。
- 热更新、自动重启 / 看门狗 / systemd 操作；Docker 控制。
- 扫描进度百分比、分源单独重试、取消扫描；扫描结果落盘/跨重启保留；自动或定时扫描。
- 保留 YAML 注释/排版；多版本备份；配置版本历史 / 回滚。
- 修改 HA discovery 或 bemfa 协议；修改 `/api/status` 与 `/api/cmd` 的已有语义。
- 新增设备类型（除现有 5 类）；新增 bemfa kind（除 bemfa.py 现有 6 个分支）。
- 新增主题/暗色切换（本版固定深色）；国际化（仅中文）；图表/历史曲线。
- 保存后的立即撤销（只支持保存前的 `撤销`）；批量编辑 / 批量删除。
- 真实手机 / Safari / iOS 的实机验证（本轮仅有设计稿；由桥测按清单执行）。

## 9. 未验证 / 待确认

- `loadModules` 的真实返回形状、`subdev_query().data.online` 的条目形状 → **未验证**（桥栈已注明）；本设计只约定「解析失败 ≠ 空结果」，不依赖具体字段名。
- 扫描时与 20 秒 tuya 轮询并发访问 6668 的行为 → **未验证**（由实现处理锁/超时；本设计只做状态与文案）。
- 45–60 秒的扫描时长是桥栈估计，**未实测**；UI 已有计时，不承诺百分比。
- `GET /api/config` 的 `params` 精确嵌套形状待实现定；本设计只依赖 10 个字段语义。
- `shadowed` 的具体数据形状（数组与否）待实现定；本设计要求每个被覆盖字段都能给出提示。
- `type` 是否新增 switch/socket（设备类型）由桥栈定；本稿按 config.example 的 5 类出下拉。
- 设计稿的 3 秒刷新文案/时间等为演示值；实机时间以本地时钟为准。
- **Ardot → PNG 路径（未验证项）**：`export_nodes(format:"png")` 两次 `pending` 后 300 s 超时、`capture_screenshot` 30 s 超时；最终用 `export_nodes(format:"svg")` 成功导出 10 个 frame，并经本机 WKWebView 以 `devicePixelRatio=2` 栅格化成 PNG（宽 2880）。PNG 是 Ardot 导出 SVG 的栅格化结果（SVG 文字已转轮廓）。仅「SVG → PNG 的像素级差异」未做逐字节比对。另：`hug_contents` 的短 frame 在 SVG 导出中被读成 900 高（多白边），已把 6 个 frame 的 height 固定为实测内容高度后重导（见 §0）。

## 10. 交接给桥栈（实现提示）

- 只在 `zsh_bridge/webui.py` 的 `PAGE` 里改（HTML/CSS/JS 一段）；建议把 §3 的 `:root` 原样贴上，然后用 `var(--…)`。不要新依赖/构建。
- 页面切换建议用 `location.hash` + `hashchange`，渲染函数 per view；定时器：一个 3s `status` timer（仅现状/静默）、一个 1s `scan` timer（仅 running）。
- 用同一个 `saveConfig(section, data)` 与 `<dialog>`/自定义 dialog 组件给三张配置页复用（同构保存反馈、409、400、readonly）。
- `api()` 封装统一错误：非 2xx 读 `{code, errors, msg}`；`AbortController` 处理超时（建议 8–10s，扫描快照 GET 建议 5s）。
- 移除所有 `alert()`；日志/温度等渲染必须 `textContent` 或转义（当前 `esc()` 可复用）。任何从接口来的字符串都当不可信文本。
- 不要用 `innerHTML` 整页重绘后丢失输入焦点：现状页 3s 刷新用细粒度节点更新或跳过 focus 中的字段。
- 建议把「当前值 vs 上次保存值」做改动检测（dirty），无需后端支持。
- 需要 `/api/config` 的读接口**绝不**混入 `cfg["_secrets"]`、env 覆盖、`transport` 派生字段；设计里 devices 的 `knx`、`dp`、`cid` 必须原样可编辑。
- 扫描 `POST` 的并发保护、超时预算（45–60s）、`online:null` 的语义，见桥栈原稿。

---

*本文、设计稿与验收清单由桥设（UI 设计）在阶段 1 产出。实现由桥栈完成，测试/验收由桥测、桥验按群目标第 2–4 阶段执行。*
