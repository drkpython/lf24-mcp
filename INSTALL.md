# LF24 MCP 安装指南

适用版本：**v0.7.0**。MCP 服务名 `lf24`，程序 `lf24-mcp`。安装、自检和列举端口不会写仪器。把论文或实验目标转成工具调用前，先读 [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md)：哪些能复刻、哪些只能近似、哪些接口没提供，以及必须人工确认和不能怎样宣称。用户用“第几排第几个眼/整个 Block”等口语时，按 [PHYSICAL_LAYOUT.md](PHYSICAL_LAYOUT.md) 的实体布局解析；第一排第五个眼是 Block3/CH1，不是 Block2/CH1。

> **现场必读（第一次写入前）：** LF24 主机盒触摸屏上位机的 **GetRPM** 开启时会持续轮询磁搅，与 MCP 争用通讯通道，且上位机优先级更高。MCP 无法检测或关闭它。看到串板、乱码、CRC 错误或只读到部分 Block，请先停止写入，核对触摸屏是否开着 GetRPM，并让用户决定保留哪个控制端；用户要让出给 MCP 时，先由用户暂停/关闭 GetRPM 及其他轮询程序，再只读复查。完整边界、排障表和恢复顺序见 [HARDWARE.md · GetRPM 通讯争用](HARDWARE.md#六触摸屏上位机-getrpm-与通讯争用现场必读)。

## 准备

- 一台已连接电脑的真实 LF24，Windows 已安装对应 CH340 驱动。多台仪器通过 USB HUB 接入时可以分别绑定。
- 选用的本地智能体；终端方式还需要它自己的命令行程序和 [`uv`](https://docs.astral.sh/uv/getting-started/installation/)（提供 `uvx`）。首次联网下载依赖。
- **分发方式：** LF24 MCP 是一个 Python 包，通过 `uvx` 从 GitHub 运行，另有 Release ZIP 离线包；**没有发布 npm 包**，请使用 `uvx`。本页默认命令使用 `git+…@main` 最新发布线；固定版本、离线安装和更新检查见下节。
- **写入前必须先完成只读扫描识别。** `scan_ports` 扫描所有串口；CH340 厂商 ID 只是候选线索，不等于 LF24 身份，只有严格磁搅回包才会自动绑定。

## Codex

终端运行：

```sh
codex mcp add lf24 -- uvx --from git+https://github.com/drkpython/lf24-mcp.git@main lf24-mcp
```

新开 Codex 会话，对智能体说：

> 用 lf24 扫描串口，找到并绑定 LF24。先不要写入。

`codex mcp get lf24` 可核对已注册的启动命令。已有同名配置时先核对归属，不要静默覆盖。

## Claude Code

终端运行（保留 `"--"` 两侧双引号，PowerShell、CMD 和 bash 都使用这个写法）：

```sh
claude mcp add --transport stdio --scope user lf24 "--" uvx --from git+https://github.com/drkpython/lf24-mcp.git@main lf24-mcp
```

新开会话，同样先用 `scan_ports` 扫描识别。`claude mcp get lf24` 可核对；未受信任目录可能显示尚未检查，以新会话的实际工具调用为准。

## DeepSeek Harness

### 对 Harness 说

> 请把 LF24 MCP 安装到当前 DeepSeek Harness：读取 https://github.com/drkpython/lf24-mcp/blob/main/INSTALL.md 的 DeepSeek Harness 步骤，保留已有插件和 MCP 配置，先做离线自检，再确认 lf24 工具可用。不要自动给任何串口发写指令；第一次硬件操作前先读 GetRPM 通讯争用警示，并让用户确认主机盒触摸屏 GetRPM 已暂停/关闭。

### 智能体安装步骤

仓库为 DeepSeek Harness 准备了只做配置的 [dsh-bundle](dsh-bundle/README.md)：插入一个名为 `lf24` 的本地 stdio MCP 服务，以 `uvx` 从 `main` 最新发布线启动 `lf24-mcp`（需要锁定时可在 `cordis.patch.yml` 换成具体 tag）。它没有后台程序、没有构建脚本、不自动设置串口。

1. 选择用户可长期保留的目录，把仓库 `main` 克隆或解压 `v0.7.0` 发布包到那里；不要覆盖已有项目。手动安装的本地 bundle 文件不会自动刷新，但其中配置的 `uvx` 命令会在每次启动时从 `main` 取最新代码。
2. 确认 `uvx` 可用，先运行离线协议自检：

   ```sh
   uvx --from git+https://github.com/drkpython/lf24-mcp.git@main lf24-mcp --self-test
   ```

   它只验证离线组帧、CRC、回包解析，**不打开真实串口，不是硬件验收**。安装完成后由用户触发 `scan_ports` 只读扫描。
3. 如果 Harness 版本提供插件安装工具，使用其官方方式安装本地 `dsh-bundle` 目录，路径必须是本机绝对路径。若只提供人工界面，在 Harness 的插件页添加本地插件并选择这个目录。DeepSeek Harness Desktop 的 profile 由应用管理，不要手工覆盖设置文件。
4. 按客户端正常流程完成需要的确认，然后新开会话，确认可调用 `mcp__lf24__scan_ports` / `mcp__lf24__get_device_guide`。若无法安装或工具没有出现，报告实际错误，不修改用户信任策略。
5. 告诉用户下一步先调用 `scan_ports(probe=true)`：只读探测所有串口，严格识别 LF24 后按端口名自动绑定（COM3→LF24-COM3）。**不要在安装过程中自动写入磁搅或灯光。**

### 手动备用：在设置中新增本地 MCP

与插件包二选一，不要同时添加同名服务。当前支持 MCP 管理的 Harness 设置页中填写：

| 字段 | 值 |
|---|---|
| 名称 | `lf24` |
| 传输 | `stdio` |
| 命令 | `uvx` |
| 参数（依次） | `--from`、`git+https://github.com/drkpython/lf24-mcp.git@main`、`lf24-mcp` |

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
      - git+https://github.com/drkpython/lf24-mcp.git@main
      - lf24-mcp
    failOnStartupError: true
```

## 其他本地 stdio 客户端

先运行离线自检：

```sh
uvx --from git+https://github.com/drkpython/lf24-mcp.git@main lf24-mcp --self-test
```

按客户端文档添加本地 stdio 服务：名称 `lf24`，命令 `uvx`，参数依次为 `--from`、`git+https://github.com/drkpython/lf24-mcp.git@main`、`lf24-mcp`。以下 `mcpServers` JSON 只是一种常见格式，不适用于所有客户端，也不要整段覆盖已有服务器：

```json
{
  "mcpServers": {
    "lf24": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/drkpython/lf24-mcp.git@main",
        "lf24-mcp"
      ]
    }
  }
}
```

## 没有 uvx：下载 ZIP 本地安装

1. 从 [最新 Release](https://github.com/drkpython/lf24-mcp/releases/latest) 下载 `lf24-mcp-v0.7.0.zip`，完整解压到固定的新目录。需要 Python 3.10+（含 venv、pip）或 uv。
2. Windows 双击 `connect.cmd`，macOS/Linux 在目录中运行 `sh connect.sh`。菜单 1 注册 Codex，2 注册 Claude Code，4 显示 DeepSeek Harness 配置，6 只做安装与离线协议自检。
3. 也可在安装目录运行 `python connect.py codex|claude|deepseek|generic|test`。安装器先构建 `.venv` 并运行离线自检；不会打开串口或写仪器。
4. DeepSeek Harness 的配置包安装或手动设置见上一节。

## 更新与版本检查

### 实际分发方式与“下次启动取最新”

本项目不是 npm 分发包，**未发布 npm 包**；实际安装入口是 `uvx --from git+https://github.com/drkpython/lf24-mcp.git@main lf24-mcp`（README、Codex、Claude Code、DeepSeek Harness、通用 JSON 均已统一使用它，当前版本 v0.7.0）。

- **默认最新渠道 `@main`——每次启动解析最新**：本仓库以 `main` 为发布主线。`uvx --from …@main` 会在每次 MCP 重启时向远程解析 `main` 的最新提交；有新发布时，新进程会运行最新版本，而不是一直使用旧缓存。这是本项目的“下次启动取最新”方案；`uvx` 没有 npm 式的最新版本后缀。
- **`@main` 需要启动时能访问 GitHub**。它不锁定版本，不适合离线/气隙环境、实验关键现场或需要严格复现的场景。
- **可复现渠道：固定 tag `@v0.7.0`——锁定版本**：把命令中的 `@main` 换成 `@v0.7.0`，例如：

  ```sh
  uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.7.0 lf24-mcp --self-test
  ```

  固定 tag 不会随重启变化，适合复现实验；它能正常启动时不需要访问 GitHub 解析最新版本，但服务端仍会提示有新版本。**`@main`（每次启动取最新）与固定 tag（锁定 v0.7.0）用途不同，二选一，不要在同一条安装命令或同一份长期配置里混用。** Release ZIP 也是锁定版本的离线选项。
- 不需要给常驻命令加 `--refresh`：它会强制刷新所有依赖，网络不可用时可能导致服务无法启动。日常使用保持 `@main` 或固定 tag 即可。
- 手动克隆 `dsh-bundle` 时，本地 bundle 文件不会自动刷新；但其中配置的 `uvx` 参数指向 `@main`，因此 MCP 服务每次启动仍会取最新代码。需要锁定 bundle 自身版本时，把 `cordis.patch.yml` 的 `@main` 改为对应 tag。

### 服务端启动检查（只提示，不自动替换）

- 服务端在**启动时**启动一个守护线程，向 GitHub Releases API（`releases/latest`）做一次版本查询；单次网络超时为 **2.5 秒**。检查在后台执行、不等待网络完成，不会阻塞启动或工具调用。网络失败、GitHub 限流、超时、返回结构异常都会静默归为 `check_status="unavailable"`，不影响启动、工具调用或 USB 串口通讯。
- 版本比较语义为 `x.y.z`（允许 `v` 前缀/预发布后缀）；只有远端 latest 严格更新才提示。当前运行版本是 **v0.7.0**。
- 只读工具 `get_version_info()`（`[LOCAL INFO]`，不访问串口）返回：`current_version`、`latest_version`、`update_available`、`check_status`（`pending` / `up_to_date` / `update_available` / `unavailable` / `disabled`）、`checked_at`、`update_message`、`check_timeout_s`、`automatic_update=false`。它不会等待网络完成；第一次调用时可能仍是 `pending`，稍后重读即可。
- 当新版本已知时，本次 MCP 服务会话中**第一次成功的工具响应**会附带可选字段：`update_available=true`、`latest_version`、`current_version`、`update_message`，每个进程/会话**至多提示一次**，不会每次调用刷屏。没有更新或检查失败时不会附加任何提示字段。
- 提示文案固定为：**“检测到 LF24 MCP 新版本 x.y.z，当前版本 v0.7.0。可重新运行安装指令更新，不影响当前实验。”**
- **只提示**：不会自动下载、安装、替换、重启或修改任何配置；不会中断/重试写入、回读或实验步骤，也不影响 GetRPM 争用警示、写入前确认、回读确认和日志逻辑。要更新时，在方便时重新运行最新安装命令并重启 MCP 客户端即可；当前运行中的服务不会被替换。
- 可选环境变量：`LF24_UPDATE_CHECK=0` 完全关闭启动检查（气隙/离线环境推荐，此时 `check_status="disabled"`）；`LF24_UPDATE_ENDPOINT` 可指向兼容 GitHub Releases API JSON（含 `tag_name`）的内部镜像端点。未设置时默认使用官方 GitHub API。两个变量只影响版本元数据，不涉及串口/硬件。

## 首次硬件验收（只读开始）

1. **先请用户确认主机盒触摸屏上位机的 GetRPM 已暂停/关闭**，并关闭触摸中控、串口调试助手等其他轮询程序。若用户要保留 GetRPM，MCP 不应并发使用；若用户同意交给 MCP，也由用户操作，不要让智能体去关设置或重启驱动。然后新会话对智能体说“用 lf24 扫描串口，找到并绑定 LF24。先不要写入”，智能体调用 `scan_ports(probe=true)`：扫描**所有**串口，只发只读 REQ/Modbus0x03，不发任何写指令。
2. 看返回的 `auto_bound` 和每个端口的 `device_id`。COM3 上合法识别的 LF24 会自动成为 `LF24-COM3`（Linux `/dev/ttyUSB0 → LF24-ttyUSB0`）。仅返回普通 Modbus 数据不会自动绑定。
3. 说“读取 LF24-COM3 的全部状态”。`get_status(device_id="LF24-COM3")` 只读全机磁搅+灯光；磁搅24位，每通道公共名称 CH1–CH4（底层 CJ CH0–CH3 已换算），灯光六从站四路寄存器。任何读取错误或部分缺失返回 `isError=true`，不继续写入；查看返回的 `hint`/`next_step`，若为串板/乱码/CRC/部分失败，先按上面的 GetRPM 争用步骤停写并请用户确认。
4. 设备范围：磁搅 `rpm=0` 为停机，运行范围 **200–3000 RPM**（1–199 不接受）；灯光原始值 0–255，可单写 `CH1..CH4` 或 `channel="all"` 整板/整机。Block 1..6 依次对应 Modbus 从站 1..6，灯通道寄存器 `0x0060..0x0063`。目前提供的数据可能只是电功率（如最大5W/5000mW级，以客户 BOM 为准），不是光功率或辐照度；不得把电功率当光功率测量。客户定制波长/实际 BOM 数据由该客户配置说明提供。磁搅 ASCII 命令线上以 CRLF 结束，允许回包前有板子启动文字；相邻指令至少间隔200ms由传输层自动执行。外接水冷不能由 MCP 控制，写入前需操作者确认。通讯时序和本地状态可用环境变量调整：

   | 变量 | 默认 | 说明 |
   |---|---:|---|
   | `LF24_ASCII_TIMEOUT` / `LF24_MODBUS_TIMEOUT` | 1.5 / 0.8 | 秒 |
   | `LF24_READBACK_DELAY` | 0.25 | 秒 |
   | `LF24_STATE_DIR` | `~/.lf24-mcp` | 绑定、串口锁、实验日志（`journal/`）目录 |
   | `LF24_UPDATE_CHECK` | 1 | `0` 关闭启动时的 GitHub 版本检查（无网络/离线） |
   | `LF24_UPDATE_ENDPOINT` | GitHub latest API | 可选：兼容 Releases API JSON 的镜像地址 |

   终端方式需要调整时，通过客户端支持的 `env` 配置传入环境变量；各客户端语法不同，以官方文档为准。
5. 用户明确同意后才开始写入。磁搅用 `set_stirrer(device_id, block, channel=1..4或all, rpm)`，检查 `status="target_verified"`。灯光用 `get_lights(device_id, slave=1..6或all)` 读；`set_lights(device_id, slave, channel="CH1".."CH4"或"all", value)` 写，成功必须 `status="register_values_verified"` 且 `optical_output_verified=false`。`set_channel(device_id, block, channel=1..4, rpm, brightness)` 先磁搅回读确认，成功后才写同编号灯；`apply_all(device_id, rpm, brightness)` 先全磁搅确认再全灯。后一步失败不回滚前一步，整体 `isError=true`。任何 `isError=true` 都不能算成功。

## 实验日志

MCP 会自动把实际工具调用写入本地追加式 JSONL 日志：默认 `<LF24_STATE_DIR>/journal/YYYYMMDD.jsonl`（默认 `~/.lf24-mcp/journal/`）。写入工具会先记 `tool_intent`，结果写 `tool_result`；读/查询工具写结果；失败调用也有记录；智能体还可通过 `append_journal_note` 写自由文本备注。时间字段以 UTC RFC3339 记录，并用单调时钟记录耗时和会话经过时间；详细字段见 [HARDWARE.md](HARDWARE.md)。

- 让智能体在开始/恢复会话时调用 `read_journal(limit=20)` 找回真实历史，再用自己的方式记笔记或汇总。
- `append_journal_note(text, tags?, device_id?)` 只写日志，不访问串口、不改设备。
- 这是 MCP 交互的原始记录，不是认证 ELN/GLP 系统；看不到中控或其他程序造成的变化，备注是智能体自述。给科研人员的正式记录请由智能体/研究人员整理并保存到自己的科研记录系统。
- **卸载前先备份日志**：日志在 `~/.lf24-mcp/journal`；删除状态目录会删掉实验记录，特别是实际反应数据。日志不会自动上传云端。

## 多台与并发

每台 LF24 有自己的串口和按端口名生成的 ID（如 `LF24-COM3`, `LF24-COM5`）；工具调用的 `device_id` 必须显式指定，没有全局 select_port。重新 `scan_ports` 可按当前 COM 重新识别绑定；ID 跟 COM 名走，换口可能换ID。每次工具调用打开串口并在调用结束时关闭，空闲的 MCP 进程不占用 COM 口；调用期间有线程锁和跨进程文件锁，另一个并发调用会得到 `port_busy`/`registry_busy`，不会交错发送。这不是多智能体任务队列。

**触摸屏 GetRPM 例外：** 主机盒触摸屏上位机的 GetRPM 优先级高于 MCP，且**不参与 MCP 的线程锁/文件锁**。它开启并轮询磁搅时，与 MCP 共用通讯链路会产生串板、乱码、CRC 错误或部分块失败。MCP 不能检测或关闭它；请用户先确认是否开启，并决定保留上位机还是把控制暂交 MCP。发生后按 [HARDWARE.md 的恢复顺序](HARDWARE.md#六触摸屏上位机-getrpm-与通讯争用现场必读) 处理：停写 → 用户选择控制权 → 用户关闭冲突轮询 → 只读完整复查 → 只有干净有效的回读才继续。

## 卸载

- `codex mcp remove lf24`
- `claude mcp remove lf24 --scope user`
- DeepSeek Harness 在插件页或 MCP 设置移除 `lf24`；不要手改 profile 文件。
- 退出占用串口的客户端后可删除安装目录。若要删除 `~/.lf24-mcp`，**先关闭客户端并备份其中的 `journal` 日志**；它包含实际实验记录。**卸载只关闭本机程序，不会停止正在转动的磁搅或关灯**；仪器会保持最后设置状态，请按实验室流程处理。

协议和边界见 [HARDWARE.md](HARDWARE.md)。`rpm=0` 只对指定磁搅通道执行停机设定；没有另外验证的全局急停/复位命令，关闭客户端或卸载不会停止仪器。
