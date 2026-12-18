# 更新记录

## v0.2.0

LF24 MCP 模拟版的首个正式版本，仍仅在软件中模拟两台 LF24。

### 新增

- **按客户端的一句话接入**：Codex、Claude Code 使用各自的官方 MCP 注册命令，直接运行固定版本，无需先克隆仓库。
- **DeepSeek Harness 配置包** `dsh-bundle/`：向 Harness 添加本地 stdio MCP 服务，包含中英文名称、说明和图标；没有额外的后台程序或构建脚本。
- **其他本地 stdio 客户端的通用提示与配置模板**，见 [INSTALL.md](INSTALL.md)。
- `lf24-demo --self-test`：在内存中启动临时模拟器，通过真实 MCP 客户端会话验证五个工具与两台虚拟设备。
- 解读型文档：[HARDWARE.md](HARDWARE.md) 说明后续真机版的设备身份、回读确认、异常处理与多客户端串口边界。

### 功能

- 两台虚拟 LF24：`SIM-A`、`SIM-B`，每台 6 个 Block、24 个磁搅位。
- 磁搅可逐位、逐板、跨板同通道或全机设置；返回模拟转速、`simulation`、`hardware_access` 和 `ascii_preview`。
- 灯光只开放整 Block；传入单个 `ch`、未知设备、越界数值或多余参数会返回错误。
- 使用 `--shared-demo` 时，同一系统账号下的多个本地 MCP 客户端共享模拟状态。

### 改进

- Claude Code 安装命令使用 `"--"` 分隔 MCP 启动命令；在 PowerShell、CMD 和 bash 中均可直接复制。
- Claude Code 安装器保留已有同名配置；自检、自检输出和 Windows 批处理入口统一，ZIP 解压后可直接使用。
- 尚未提供真机串口驱动；转速与灯光范围、`ascii_preview` 均不是产品规格。

## v0.1.0-rc.1

首个模拟预览版。支持本地 MCP stdio、两台虚拟 LF24、独立磁搅位、整板灯光，以及本地客户端间的共享模拟状态。
