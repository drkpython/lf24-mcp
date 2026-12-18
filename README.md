# LF24 MCP · 模拟预览版

**v0.1.0-rc.1 · 仅限模拟。** 在 Codex、Claude Code 或 DeepSeek Harness 中体验两台虚拟 LF24。每台设备有 6 个 Block、24 个磁搅位。可逐位调节磁搅，灯光只支持整 Block 调整。无需连接设备。

本版本不访问 USB，不包含硬件驱动。所有读数均为模拟数据。

## 让智能体安装

把本仓库的 GitHub 链接和下面这段话发给可在本机执行命令的智能体。

> 请按该仓库 v0.1.0-rc.1 的 INSTALL.md 把 LF24 模拟版安装到当前客户端。保留其他 MCP 配置，先做自检，安装后列出虚拟设备并读回 SIM-A 的 24 个磁搅位。报告实际验证结果。

[安装说明](INSTALL.md) 包含自动注册、手动配置、检查和卸载步骤。若智能体运行在远程容器中，请在实际需要使用 MCP 的电脑上完成本地安装。

## 自己安装

先准备 [uv](https://docs.astral.sh/uv/getting-started/installation/) 或 Python 3.10 及以上版本。首次使用需要联网下载依赖。在仓库的 Releases 页选择 v0.1.0-rc.1，下载源代码 ZIP，完整解压到固定的位置。

- **Windows** 双击 `connect.cmd`，按菜单选择客户端。
- **macOS / Linux** 在解压目录执行 `sh connect.sh`。
- **只做自检** 在安装目录运行 `python connect.py test`，不会写入客户端配置。

Codex 和 Claude Code 使用各自的命令行注册。DeepSeek Harness 选择菜单 4，按输出填写设置里的本地 MCP 项。注册后在新会话中验证。

## 试一次跨板设置

> 用 lf24_demo 把 SIM-A 上所有 Block 的 CH1 设为 800 RPM，读回该设备所有位置。仅列出这次指令涉及的孔位，明确标注模拟结果。

应看到 6 个位置，每张板各 1 个。SIM-B 不受影响。两款客户端在同一电脑、同一系统账号下使用 `--shared-demo` 时，可以在一个客户端写入模拟目标，在另一个客户端回读。

| 工具 | 用途 |
|---|---|
| `list_devices` | 列出 SIM-A 和 SIM-B |
| `read_stirring` | 读取指定主板或整台虚拟设备的目标和模拟转速 |
| `set_stirring` | 调整单个磁搅位、整板、跨板同通道或整机 |
| `set_block_light` | 设置一整板或全机的模拟灯光值，传入 ch 会报错 |
| `read_demo_lights` | 读取模拟器保存的灯光设定 |

`device_id` 必须明确指定。主板号 `block` 取字符串 "1" 至 "6" 或 "all"，磁搅通道 `ch` 取字符串 "0" 至 "3" 或 "all"。模拟转速范围 0–2000 RPM，模拟灯光原始值范围 0–150。模拟转速瞬时等于目标值。上述设定仅用于测试软件，请勿据此推算真机参数。

[版本说明](CHANGELOG.md) · [安装、验证与卸载](INSTALL.md)
