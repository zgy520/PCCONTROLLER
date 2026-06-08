# Phone PC Controller (Phone CMD)

Phone PC Controller (简称 Phone CMD) 是一个专为 Windows 系统设计的**轻量级手机远程命令行控制中心**。通过 Python 后端与现代化的 WebSPA 前端（借助 WebSocket），允许用户在手机浏览器上以极低延迟操作电脑终端、监控系统状态以及执行快捷的系统级别指令。

---

## 📸 核心特性

### 1. 双重终端控制模式
- **PTY 独立终端 (Default Mode)**：基于 `winpty` 创建完全隔离的伪终端环境（默认 `cmd.exe`）。通过 Windows Job Object 进行进程生命周期管理，支持执行交互式命令和中断操作。
- **Attach 外部终端接管 (Console Interception)**：独特的控制台接管技术。通过 Windows Win32 API（`AttachConsole` 和 `ReadConsoleOutputCharacterW`），可以直接劫持并交互当前电脑上已打开的控制台（如 Windows Terminal/Cascadia 中的 PowerShell 或 cmd.exe），实时读取屏幕缓冲区内容并向其发送按键指令。

### 2. 快捷系统控制面板
集成了无需在命令行输入即可直接通过手机按钮触发的系统行为：
- 🔒 **锁定系统** (Windows LockWorkStation API)
- 🖥️ **打开任务管理器**
- 🔌 **延时关机 / 延时重启** (支持自定义倒计时并可随时取消关机计划)

### 3. 系统指标实时监控
- 通过 WebSocket 实时将主机的 **CPU 使用率、内存占用率、磁盘空间、开机运行时间** 等数据推送到手机端，方便状态监控。
- 包含命令执行时长计时器，直观展示正在运行的脚本/命令消耗的时间。

### 4. 极致的前端交互体验 (Web SPA)
- **现代美学设计**：采用暗色调 (Dark Theme) 玻璃拟态 (Glassmorphism) 风格、柔和的背景渐变 (Glow elements) 和平滑的微动画。
- **全功能终端渲染**：集成 `xterm.js`，保证在手机触屏上也能获得完美的等宽字体显示及流畅的命令行滚动。
- **触控优化快捷键**：特设 Tab、Esc、方向键（↑ ↓ ← →）、Ctrl+C、Y/N 等手机键盘不便输入的物理按键。
- **隐藏式历史命令抽屉**：抽屉式布局收集过往的指令历史，支持一键复制或重新执行。

### 5. 安全的连接与配对机制
- **动态配对码**：启动时电脑控制台会展示 6 位数字配对码，默认每 120 秒自动更新。手机首次连接时需输入配对码。
- **身份校验与控制锁**：
  - 成功配对后颁发基于 HttpOnly/SameSite 的安全会话 Cookie。
  - 默认开启**独占控制模式 (Single Controller)**：第一台连接的设备拥有控制权，后续设备作为“旁观者 (Viewer)”仅能查看屏幕而无法发送指令或操作终端。

---

## 🛠️ 技术栈

- **后端**: Python 3.8+, `aiohttp` (Web/WebSocket 服务), `pywinpty` (PTY 伪终端), `psutil` (系统监控与进程遍历), `pydantic` & `pyyaml` (配置解析), `ctypes` (Win32 API 调用)
- **前端**: HTML5, Vanilla CSS, Vanilla JavaScript, `xterm.js` (及其 Fit 插件), FontAwesome 6.4.0, Google Fonts (Outfit & Space Grotesk)

---

## 🚀 快速开始

### 1. 环境依赖
本项目目前**仅支持 Windows 操作系统**（由于涉及 Win32 API 控制台劫持以及 `winpty`）。
确保安装了 Python 3.8 或更高版本。

### 2. 安装依赖
克隆项目后，在项目根目录下建议创建虚拟环境并安装相关依赖：

```bash
# 创建虚拟环境
python -m venv .venv

# 激活虚拟环境
.venv\Scripts\activate

# 安装依赖项
pip install -r src/phone_cmd_control.egg-info/requires.txt
```

### 3. 配置
拷贝样例配置文件并进行个性化修改：
```bash
copy config.example.yaml config.yaml
```
主要可配置项：
- `network`: 运行模式 (`lan` 或 `tailscale`)、端口号（默认 `8765`）。
- `terminal`: 默认 Shell (`cmd.exe`)、终端列宽行高、超时限制等。
- `auth`: 会话 TTL、配对码 TTL、配对尝试频次限制等。

### 4. 运行
通过根目录的 `Makefile` 或直接用 Python 启动：

```bash
# 使用 Makefile 运行
make run

# 或者使用 Python 模块启动
python -m phone_cmd_control
```

启动后，控制台将输出服务地址和动态配对码：
```
==================================================
         PHONE REMOTE PC CONTROL AGENT
==================================================
Network Mode: LAN
Access URLs from your mobile browser:
  Local:   http://localhost:8765
  LAN IP:  http://192.168.1.100:8765
--------------------------------------------------
  PAIRING CODE:  [ 582194 ]
  Expires in:    120 seconds
==================================================
```

### 5. 连接使用
1. 在手机浏览器中输入电脑端显示的 `LAN IP` 链接。
2. 输入配对页面所需的 **设备名称** (可选，如 "我的手机") 以及电脑屏幕上显示的 **6位配对码**。
3. 点击 **立即配对连接** 即可进入终端控制台页面。

---

## 📁 目录结构

```
PCCONTROLLER/
├── config.example.yaml      # 配置模板文件
├── Makefile                 # 快捷指令脚本 (启动/查询/停止)
├── src/
│   └── phone_cmd_control/   # 后端源码主目录
│       ├── actions/         # 内置系统快捷指令（锁屏、关机等）
│       ├── auth/            # 配对机制、会话管理和中间件校验
│       ├── monitoring/      # 系统资源监控和指标获取
│       ├── security/        # 跨域/请求来源安全性校验
│       ├── terminal/        # 伪终端生命周期、Windows JobObject 绑定、外部窗口 attach 核心实现
│       └── web/             # Web 路由、API 接口和双 WebSocket 通道（控制/终端）
├── static/                  # 前端静态网页资源
│   ├── assets/              # xterm.js 核心库、全局 CSS (styles.css)、业务逻辑 JS (app.js)
│   └── index.html           # 前端单页面应用
└── tests/                   # 功能测试与调试工具集
```

---

## ⚙️ 快捷开发命令

在根目录下，你可以使用以下 `make` 指令：

- `make run` - 启动应用程序。
- `make kill` - 终止所有后台运行的 `phone_cmd_control` 代理进程（或通过 `make kill PID=xxxx` 终止指定进程）。
- `make ps` - 查看当前所有运行中的 Python 服务进程以及可以被接管的外部控制台窗口。
