# LF24 MCP 真机版安装指南

适用版本：**v0.3.0**。MCP 服务名 `lf24`，程序 `lf24-mcp`。安装、自检和列举端口不会写仪器。

## 准备

- 一台已连接电脑的真实 LF24，Windows 已安装对应 CH340 驱动。多台仪器通过 USB HUB 接入时可以分别绑定。
- 选用的本地智能体；终端方式还需要它自己的命令行程序和 [`uv`](https://docs.astral.sh/uv/getting-started/installation/)（提供 `uvx`）。首次联网下载依赖。
- **写入前必须由用户确认是哪个串口。** CH340 厂商 ID 只是候选线索，不等于 LF24 身份。

## Codex

终端运行：

```sh
codex mcp add lf24 -- uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.3.0 lf24-mcp
```

新开 Codex 会话，对智能体说：

> 用 lf24 列出已绑定设备和可用串口。先不要写入。

`codex mcp get lf24` 可核对已注册的启动命令。已有同名配置时先核对归属，不要静默覆盖。

## Claude Code

终端运行（保留 `"--"` 两侧双引号，PowerShell、CMD 和 bash 都使用这个写法）：

```sh
claude mcp add --transport stdio --scope user lf24 "--" uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.3.0 lf24-mcp
```

新开会话，同样先用 `list_devices` 枚举。`claude mcp get lf24` 可核对；未受信任目录可能显示尚未检查，以新会话的实际工具调用为准。

## DeepSeek Harness

### 对 Harness 说

> 请把 LF24 真机版 MCP 安装到当前 DeepSeek Harness：读取 https://github.com/drkpython/lf24-mcp/blob/v0.3.0/INSTALL.md 的 DeepSeek Harness 步骤，保留已有插件和 MCP 配置，先做离线自检，再确认 lf24 工具可用。不要自动给任何串口发写指令。

### 智能体安装步骤

仓库为 DeepSeek Harness 准备了只做配置的 [dsh-bundle](dsh-bundle/README.md)：插入一个名为 `lf24` 的本地 stdio MCP 服务，以 `uvx` 启动固定版本 `lf24-mcp`。它没有后台程序、没有构建脚本、不自动设置串口。

1. 选择用户可长期保留的目录，把仓库 `v0.3.0` 标签克隆或解压到那里；不要覆盖已有项目。
2. 确认 `uvx` 可用，先运行离线协议自检：

   ```sh
   uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.3.0 lf24-mcp --self-test
   ```

   它只验证离线组帧、CRC、回包解析，**不打开真实串口，不是硬件验收**。安装完成后再用 `list_devices` 发现端口。
3. 如果 Harness 版本提供插件安装工具，使用其官方方式安装本地 `dsh-bundle` 目录，路径必须是本机绝对路径。若只提供人工界面，在 Harness 的插件页添加本地插件并选择这个目录。DeepSeek Harness Desktop 的 profile 由应用管理，不要手工覆盖设置文件。
4. 按客户端正常流程完成需要的确认，然后新开会话，确认可调用 `mcp__lf24__list_devices`。若无法安装或工具没有出现，报告实际错误，不修改用户信任策略。
5. 告诉用户下一步由他们确认串口。**不要自动调用写入工具、不要自动绑定任何候选端口。**

### 手动备用：在设置中新增本地 MCP

与插件包二选一，不要同时添加同名服务。当前支持 MCP 管理的 Harness 设置页中填写：

| 字段 | 值 |
|---|---|
| 名称 | `lf24` |
| 传输 | `stdio` |
| 命令 | `uvx` |
| 参数（依次） | `--from`、`git+https://github.com/drkpython/lf24-mcp.git@v0.3.0`、`lf24-mcp` |

旧式直接声明 `@deepseek-ai/dsh-mcp-client` 的等价片段：

```yaml
- id: mcp-lf24
  name: '@deepseek-ai/dsh-mcp-client'
  config:
    serverName: lf24
    transport: stdio
    command: uvx
    args:
      - --from
      - git+https://github.com/drkpython/lf24-mcp.git@v0.3.0
      - lf24-mcp
    failOnStartupError: true
```

## 其他本地 stdio 客户端

先运行离线自检：

```sh
uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.3.0 lf24-mcp --self-test
```

按客户端文档添加本地 stdio 服务：名称 `lf24`，命令 `uvx`，参数依次为 `--from`、`git+https://github.com/drkpython/lf24-mcp.git@v0.3.0`、`lf24-mcp`。以下 `mcpServers` JSON 只是一种常见格式，不适用于所有客户端，也不要整段覆盖已有服务器：

```json
{
  "mcpServers": {
    "lf24": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/drkpython/lf24-mcp.git@v0.3.0",
        "lf24-mcp"
      ]
    }
  }
}
```

## 没有 uvx：下载 ZIP 本地安装

1. 从 [v0.3.0 Release](https://github.com/drkpython/lf24-mcp/releases/tag/v0.3.0) 下载 `lf24-mcp-v0.3.0.zip`，完整解压到固定的新目录。需要 Python 3.10+（含 venv、pip）或 uv。
2. Windows 双击 `connect.cmd`，macOS/Linux 在目录中运行 `sh connect.sh`。菜单 1 注册 Codex，2 注册 Claude Code，4 显示 DeepSeek Harness 配置，6 只做安装与离线协议自检。
3. 也可在安装目录运行 `python connect.py codex|claude|deepseek|generic|test`。安装器先构建 `.venv` 并运行离线自检；不会打开串口或写仪器。
4. DeepSeek Harness 的配置包安装或手动设置见上一节。

## 首次硬件验收（只读开始）

1. 在新会话对智能体说“用 lf24 列出已绑定设备和可用串口”。检查 `unbound_candidate_ports`。
2. 用户确认具体 COM 口后说“把 COM3 绑定为 LF24-1”。`bind_device` 只发送一次 `REQ Block 1`，严格收到四个通道合法回包才保存绑定。
3. 说“读取 LF24-1 全部六个 Block 的磁搅数据”。确认 24 个位置、目标值和实际值都有返回；读取错误或部分缺失时应失败，不继续写入。
4. 先确认固件规格和保护上限。需要调整时在启动 MCP 前设置环境变量：

   | 变量 | 默认 | 说明 |
   |---|---:|---|
   | `LF24_MAX_RPM` | 2000 | 磁搅目标软件保护上限，非固件额定值 |
   | `LF24_MAX_LIGHT` | 150 | 灯光原始值软件保护上限，非固件额定值 |
   | `LF24_LUX_REGISTERS` | 0x0060,0x0061,0x0062,0x0063 | 整 Block 写入的四个寄存器 |
   | `LF24_SLAVE_MAP` | 1,2,3,4,5,6 | Block 1..6 → Modbus 从站 |
   | `LF24_ASCII_TIMEOUT` / `LF24_MODBUS_TIMEOUT` | 1.0 / 0.5 | 秒 |
   | `LF24_READBACK_DELAY` | 0.05 | 秒 |
   | `LF24_STATE_DIR` | `~/.lf24-mcp` | 绑定、串口锁目录 |

   终端方式要改变保护值时，通过客户端支持的 `env` 配置传入上表环境变量；各客户端语法不同，以官方文档为准。默认值只覆盖已给协议样例，不代表设备最大能力。
5. 用户明确同意后才开始写入。磁搅 `set_stirring` 的结果要检查 `status="target_verified"`；灯光检查 `status="register_writes_acknowledged"` 且 `optical_output_verified=false`。任何 `isError=true` 都不能算成功。

## 多台与并发

每台 LF24 有自己的串口和绑定名（如 `LF24-1`, `LF24-2`），工具调用的 `device_id` 必须显式指定。同一串口同一时刻只允许一个 MCP 进程持有，另一个进程会得到 `port_busy`；这避免了跨智能体交错写入，但不是多智能体任务队列，也不代表另一个客户端可以安全并发控制同一台。

## 卸载

- `codex mcp remove lf24`
- `claude mcp remove lf24 --scope user`
- DeepSeek Harness 在插件页或 MCP 设置移除 `lf24`；不要手改 profile 文件。
- 退出占用串口的客户端后可删除安装目录和 `~/.lf24-mcp`。**卸载只关闭本机程序，不会停止正在转动的磁搅或关灯**；仪器会保持最后设置状态，请按实验室流程处理。

协议和边界见 [HARDWARE.md](HARDWARE.md)；目前没有已验证的紧急停止工具。
