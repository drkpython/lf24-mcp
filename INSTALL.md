# LF24 模拟版安装说明

适用版本：**v0.2.0**。服务名 `lf24_demo`，命令 `lf24-demo`。仅模拟两台虚拟 LF24，不包含 USB、串口或真机驱动。

## 给智能体的一句话操作规则

先确认用户要用哪个客户端、安装在这台电脑上。只改用户指定的客户端，保留其他 MCP 和同名已有配置，不要求管理员权限，不改信任策略。先验证，再注册，最后在新会话调用一次 `lf24_demo`。任何一步失败都报告实际错误和尚未验证的部分，不要声称安装完成。

推荐直接按下面“Codex、Claude Code、DeepSeek Harness、其他客户端”中对应的方式。终端方式需要 `git` 和 [`uv`](https://docs.astral.sh/uv/getting-started/installation/)（提供 `uvx`）；首次需联网。`uvx` 会下载固定版本源码及依赖，不需要先克隆仓库。

## Codex

在用户终端运行：

```sh
codex mcp add lf24_demo -- uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.2.0 lf24-demo --shared-demo
```

然后让用户**新开 Codex 会话**，或让 Codex 在新会话中调用 `list_devices`。检查：

```sh
codex mcp get lf24_demo
```

应显示由 `uvx` 启动、最后两个参数为 `lf24-demo --shared-demo`。已有同名配置时不要强制覆盖，先核对它是否指向本仓库。

## Claude Code

在用户终端运行：

```sh
claude mcp add --transport stdio --scope user lf24_demo "--" uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.2.0 lf24-demo --shared-demo
```

请保留 `"--"` 两侧的双引号，以便 PowerShell、CMD 和 bash 都正确解析参数。

再用 `claude mcp get lf24_demo` 核对，重新打开会话或让客户端重新连接。未受信任目录可能只显示“尚未检查”；以新会话中实际可调用为准。

## DeepSeek Harness

### 推荐：把下面整句发给 Harness

> 请把 LF24 模拟版 MCP 安装到当前 DeepSeek Harness：读取 https://github.com/drkpython/lf24-mcp/blob/v0.2.0/INSTALL.md 的 DeepSeek Harness 步骤，保留已有插件和 MCP 配置，先自检，再确认 lf24_demo 能列出两台虚拟设备。只模拟，不接真机。

### Harness 智能体照这个做

仓库为 DeepSeek Harness 准备了一个**只做配置的插件包**：[dsh-bundle](dsh-bundle/README.md)。它插入一条本地 stdio MCP 配置；没有自己的后台程序、没有构建脚本，也不访问硬件。

1. 确定一个用户可长期保留的安装目录，把本仓库的 `v0.2.0` 标签克隆到那里（若文件已由用户解压，直接使用解压目录）。不要覆盖用户的仓库或已有插件目录。
2. 先确认 `uvx` 可用。可用下面这条只验证内存模拟器的命令，不改任何配置：

   ```sh
   uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.2.0 lf24-demo --self-test
   ```

   应得到 `PASS | 5 tools, 2 simulated LF24s. No physical I/O.`。若 `uvx` 不存在，请先按官方文档安装 uv。
3. 如果当前版本提供插件安装工具，使用它的官方方式安装仓库中的 `dsh-bundle` 目录（本机路径，不是修改设置文件）。若装的是官方 `@deepseek-ai/dsh` CLI 的非 Desktop profile，也可由用户在该 profile 用 `dsh plugin --profile <profile> add <本地 dsh-bundle 路径>`。**DeepSeek Harness Desktop 的 profile 由应用管理，不要用终端直接改它的配置文件。**
4. 对界面用户：在 Harness 的插件页选择添加本地插件，选中 `dsh-bundle` 目录；若客户端提示需要重启或信任，按客户端正常流程让用户确认。不要为了测试改安全策略。
5. 重新打开会话，确认出现 `mcp__lf24_demo__list_devices` 并能返回 `SIM-A`、`SIM-B`、`simulation: true`。能发现 5 个工具才算连接成功。

只安装一种方式：插件包或设置里的手动 MCP 项二选一，两者同名会冲突。

### 人工备用：在 Harness 设置里手动添加本机 MCP

若插件的安装入口与上面描述的版本不同，可在支持 MCP 管理的 Harness 设置页新增一条本地 stdio 服务：

| 字段 | 值 |
|---|---|
| 名称 | `lf24_demo` |
| 传输 | `stdio`（本地进程） |
| 命令 | `uvx` |
| 参数 | `--from`、`git+https://github.com/drkpython/lf24-mcp.git@v0.2.0`、`lf24-demo`、`--shared-demo`（依次四个参数） |

旧式或直接声明 `@deepseek-ai/dsh-mcp-client` 的配置写法如下，仅作核对；有 MCP 管理器时用上面的设置或配置包，不要重复添加：

```yaml
- id: mcp-lf24-demo
  name: '@deepseek-ai/dsh-mcp-client'
  config:
    serverName: lf24_demo
    transport: stdio
    command: uvx
    args:
      - --from
      - git+https://github.com/drkpython/lf24-mcp.git@v0.2.0
      - lf24-demo
      - --shared-demo
    failOnStartupError: true
```

Harness 会先启动探测进程再启动服务进程；本模拟器启动时不访问 USB，未调用工具前不创建共享数据库。

## 其他本地 stdio 客户端

先运行自检：

```sh
uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.2.0 lf24-demo --self-test
```

再按该客户端的 MCP 文档添加本地 stdio 服务。通用字段是命令 `uvx`，参数依次为 `--from`、`git+https://github.com/drkpython/lf24-mcp.git@v0.2.0`、`lf24-demo`、`--shared-demo`，服务名可用 `lf24_demo`。以下 `mcpServers` JSON 只是一种常见格式，**不是所有客户端都接受**；不要把它整段覆盖已有的服务器字典：

```json
{
  "mcpServers": {
    "lf24_demo": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/drkpython/lf24-mcp.git@v0.2.0",
        "lf24-demo",
        "--shared-demo"
      ]
    }
  }
}
```

## 没有 uvx：下载 ZIP 或本地安装

1. 从 [v0.2.0 Release](https://github.com/drkpython/lf24-mcp/releases/tag/v0.2.0) 下载 `lf24-mcp-v0.2.0.zip`，或从该标签下载源码，完整解压到固定的新目录。不要把它解压到其他项目里，也不要使用管理员权限。
2. 需要 Python 3.10+（含 venv、pip）或 uv。Windows 双击 `connect.cmd`；macOS/Linux 在该目录运行 `sh connect.sh`。菜单里选 1 是 Codex、2 是 Claude Code、6 是仅自检。
3. 在项目目录可运行 `python connect.py codex`、`python connect.py claude`、`python connect.py deepseek`、`python connect.py generic`、`python connect.py test`。脚本先在 `.venv` 安装本包并运行自检，成功后才尝试注册。已有同名客户端配置会保留。
4. `deepseek` 菜单用于打印或核对配置，不直接写入 Harness profile；DeepSeek Harness 请按上一节安装插件包或手动添加。

验证命令（安装后，在任意目录；不需要共享模拟数据）：

```sh
uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.2.0 lf24-demo --self-test
```

也会在安装目录的 `.venv` 中由 `python connect.py test` 执行同样的内存自检。内存自检不读写 `~/.lf24-mcp-demo/simulation.sqlite3`。

## 验证安装

- `list_devices` 返回两台虚拟设备，并含 `simulation: true`、`hardware_access: false`。
- `read_stirring` 的 `device_id=SIM-A, block=all` 返回 24 个位置；设完 6 个 CH1 为 800 后，SIM-A 恰好 6 个位置为 800，SIM-B 不跟着变。
- `set_block_light` 收到单个 `ch`、未知设备、超出模拟范围的数值时会返回错误。
- 退出并重新打开客户端再调用一次，确认重启后工具仍然可用。
- 终端显示“已注册”后，还需要在新会话中实际调用一次。

## 卸载

- Codex：`codex mcp remove lf24_demo`。
- Claude Code：`claude mcp remove lf24_demo --scope user`。
- DeepSeek Harness：在插件页移除 LF24 插件，或在 MCP 设置中删除 `lf24_demo`；不要让用户手工改 profile 文件。
- 退出相关进程后可删除插件/源码目录及模拟数据库 `~/.lf24-mcp-demo/simulation.sqlite3`。若不需要保留模拟数据，删除数据库前可先备份。

## 版本与边界

本安装说明只适用于 LF24 模拟版。真实硬件尚未接入，设计边界见 [HARDWARE.md](HARDWARE.md)。
