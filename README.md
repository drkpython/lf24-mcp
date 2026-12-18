# LF24 MCP

**v0.2.0 · 模拟版**　让智能体用自然语言操作两台虚拟 LF24，体验 24 位磁搅与整板灯光控制。

> [!IMPORTANT]
> **仅用于模拟和客户端接入体验，不连接真机。** 本版本不访问 USB、串口或 CH340，不包含下位机驱动。返回的转速、灯光和 `ascii_preview` 帧都是软件模拟值，不会向仪器发送任何指令。

## 一分钟接入

选择你正在使用的智能体，复制对应内容。**只需一次**，之后直接在聊天里说人话。

### Codex

在终端运行：

```sh
codex mcp add lf24_demo -- uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.2.0 lf24-demo --shared-demo
```

重新打开 Codex 会话，发送：

> 用 lf24_demo 列出虚拟设备。

### Claude Code

在终端运行（请保留 `"--"` 两侧的双引号）：

```sh
claude mcp add --transport stdio --scope user lf24_demo "--" uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.2.0 lf24-demo --shared-demo
```

新开一个 Claude Code 会话，发送：

> 用 lf24_demo 列出虚拟设备。

### DeepSeek Harness

新开一个会话，把这句话发给 Harness：

> 请把 LF24 模拟版 MCP 安装到当前 DeepSeek Harness：读取 https://github.com/drkpython/lf24-mcp/blob/v0.2.0/INSTALL.md 的 DeepSeek Harness 步骤，保留已有插件和 MCP 配置，先自检，再确认 lf24_demo 能列出两台虚拟设备。只模拟，不接真机。

安装后直接对 Harness 说“用 lf24_demo 列出虚拟设备”。仓库内含可直接安装的 Harness 配置包，详见 [INSTALL.md](INSTALL.md#deepseek-harness)。

### 其他本地 stdio 客户端

把下面这句发给智能体：

> 请读取 https://github.com/drkpython/lf24-mcp/blob/v0.2.0/INSTALL.md，按“其他本地 stdio 客户端”一节为当前智能体安装 LF24 模拟版 MCP，保留已有配置，先自检，再用 lf24_demo 列出两台虚拟设备。只模拟，不接真机。

## 安装后可以说什么

用自然语言直接描述实验条件即可，不需要调用工具名或记参数。例如：

> 用 lf24_demo 把 SIM-A 所有 Block 的 CH1 设为 800 RPM，再读回 SIM-A 和 SIM-B 的全部磁搅位，注明这些是模拟数据。

预期结果：

- `list_devices` 返回两台虚拟设备：**SIM-A**、**SIM-B**，每台 6 个 Block、24 个磁搅位。
- SIM-A 的 6 个 CH1 为 800 RPM，其他通道为 0；SIM-B 不受影响。
- 返回中包含 `simulation: true`、`hardware_access: false`。

## 功能

| 工具 | 作用 |
|---|---|
| `list_devices` | 列出 SIM-A、SIM-B 两台虚拟设备 |
| `read_stirring` | 读取一个 Block 或整机的目标转速与模拟转速 |
| `set_stirring` | 设置虚拟磁搅：单点、整板、跨板同通道或全机，返回模拟结果与 `ascii_preview` |
| `set_block_light` | 按整 Block 设置模拟灯光原始值；传入单路 `ch` 会被拒绝 |
| `read_demo_lights` | 读取模拟器保存的灯光值 |

模拟范围为转速 **0–2000 RPM**、灯光原始值 **0–150**，只用于软件测试，**不是 LF24 真机量程**。所有工具都拒绝未定义的多余参数。服务以 `--shared-demo` 启动时，同一系统账号下的不同客户端共享模拟状态（`~/.lf24-mcp-demo/simulation.sqlite3`）；不带此参数时每次启动使用独立内存。

## 前置条件与排查

- 终端方式需要电脑已安装对应的 `codex` 或 `claude` 命令，以及 [`uv`](https://docs.astral.sh/uv/getting-started/installation/)（随包提供 `uvx`）。首次运行需联网下载依赖。
- 注册后请**新开会话**；若工具未出现，按客户端提示确认信任或重新连接。
- 想不通过智能体检查安装，可在终端运行自检：

  ```sh
  uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.2.0 lf24-demo --self-test
  ```

  正常会输出 `MCP ... | PASS | 5 tools, 2 simulated LF24s. No physical I/O.`。自检只在内存中运行，不修改共享模拟数据。
- 不想使用终端：从 [v0.2.0 Release](https://github.com/drkpython/lf24-mcp/releases/tag/v0.2.0) 下载 `lf24-mcp-v0.2.0.zip`，解压到固定目录，Windows 双击 `connect.cmd` 按菜单操作；macOS / Linux 运行 `sh connect.sh`。需要 uv 或 Python 3.10+。完整步骤见 [INSTALL.md](INSTALL.md)。
- 卸载：`codex mcp remove lf24_demo`、`claude mcp remove lf24_demo --scope user`；Harness 在插件或 MCP 设置中移除对应项。退出相关程序后可删除安装目录和模拟数据库。

## 常见问题

**MCP 是给智能体用的，还是给人用的命令行工具？**

MCP 是智能体连接外部工具的协议，这个仓库是给智能体用的本地 MCP 服务。你在 Codex、Claude Code 或 Harness 里正常说人话，智能体负责调用 `lf24_demo`。上面的终端命令只是安装入口。

**能在 cmd 里直接操作设备吗？**

不能。直接运行 `lf24-demo` 会等待 MCP 消息，它不是带菜单或仪表盘的命令行程序。人工检查请用 `--self-test` 或 `connect.cmd` 安装菜单。

**这是真机驱动吗？**

不是。本版本只做模拟器与客户端接入，尚不包含真机驱动。真实 LF24 的控制边界和后续设计见 [HARDWARE.md](HARDWARE.md)。

详细安装、卸载和手动配置见 [INSTALL.md](INSTALL.md)，版本记录见 [CHANGELOG.md](CHANGELOG.md)。
