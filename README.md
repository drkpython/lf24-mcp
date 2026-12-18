# LF24 MCP · 真机版

**v0.3.0**　让 Codex、Claude Code、DeepSeek Harness 通过本地 MCP 安全地读取和设置真实 LF24。

> [!CAUTION]
> **这是真机控制程序。** `set_stirring` 会启动或改变磁搅，`set_block_light` 会写入灯光寄存器。仅在获得授权的仪器上使用，并在第一次写入前确认串口、设备身份、目标通道和数值。默认保护上限不是固件额定值。当前没有已验证的紧急停止工具，不要让智能体把“已发送”当成“已停止”或“已达到”。

## 一分钟接入

选择你的智能体，复制对应内容。**本程序不访问虚拟设备。**

### Codex

在终端运行：

```sh
codex mcp add lf24 -- uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.3.0 lf24-mcp
```

### Claude Code

在终端运行（请保留 `"--"` 两侧的双引号）：

```sh
claude mcp add --transport stdio --scope user lf24 "--" uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.3.0 lf24-mcp
```

### DeepSeek Harness

新开一个会话，把这句话发给 Harness：

> 请把 LF24 真机版 MCP 安装到当前 DeepSeek Harness：读取 https://github.com/drkpython/lf24-mcp/blob/v0.3.0/INSTALL.md 的 DeepSeek Harness 步骤，保留已有插件和 MCP 配置，先做离线自检，再确认 lf24 工具可用。不要自动给任何串口发写指令。

### 其他本地 stdio 客户端

把这句话发给智能体：

> 请读取 https://github.com/drkpython/lf24-mcp/blob/v0.3.0/INSTALL.md，按“其他本地 stdio 客户端”一节安装 LF24 真机版 MCP。先离线自检；不要自动猜测串口或写入硬件。

终端方式需要已安装 `uv`（提供 `uvx`）和对应的客户端命令，首次运行需联网。Windows 使用 CH340 时请先安装驱动，LF24 接到电脑的 USB 口。

## 第一次连接：由你确认串口，不自动猜

程序**不会因为某个端口是 CH340 就自动向它写入**。绑定只发送一次只读 `REQ`，严格核对 Block 1 的四个通道后保存本机绑定；不会改磁搅目标或灯光。

1. 打开客户端的新会话，对智能体说：

   > 用 lf24 列出已绑定设备和可用串口。

   `list_devices` 会返回 `devices` 和 `unbound_candidate_ports`。候选只表示 WCH/CH340 厂商 ID，**不代表已经确认是 LF24**。

2. 在设备管理器确认哪个 COM 口是这台 LF24（拔插一次看端口变化最直观）。然后明确告诉智能体：

   > 把 COM3 绑定为 LF24-1。

   智能体调用 `bind_device(port="COM3", name="LF24-1")`。若没有收到严格合法的 LF24 回包，绑定失败且不会保存。

3. 先只读核对设备：

   > 用 lf24 读取 LF24-1 的 1 到 6 号 Block 的全部磁搅数据。

   应得到 24 个位置，每个位置有 `target_rpm` 和 `actual_rpm`。这一步不会改转速。

4. 用户明确要求后才写入。例如：

   > 把 LF24-1 的 Block 1 全部四个磁搅通道设为 1500 RPM，然后回读确认目标值。实际转速以回读为准。

   也可以逐位或跨板同通道设置：`block="1", ch="0"`、`block="all", ch="1"`。同时 `block="all", ch="all"` 尚未确认，工具会拒绝；请分板发送已确认的板内 `all`。

5. 灯光只能整 Block 调整。用户明确要求后才说：

   > 把 LF24-1 的 Block 2 灯光原始值设为 150。

## LF24 是什么：给智能体和用户的硬件事实

- 一台 **LF24** 有 **6 个 Block**，每个 Block 对应一张真实控制板。Block 用 `"1"`–`"6"` 标识，不是反应孔编号或软件虚拟分区。
- 每张板有 **4 个独立磁搅通道** `CH0`–`CH3`，所以一台 LF24 有 **24 个磁搅位**。磁搅可以按单个位置设置，也可以使用整板 `ch="all"` 或跨板同通道 `block="all"`。
- **灯光只能整 Block 调整**，没有单孔/单路灯光接口。`set_block_light` 的 `block="1"` 表示整张板；`block="all"` 表示这台 LF24 的六张板。传入 `ch` 等未定义参数会被协议层拒绝。
- 每个 LF24 是单独的 USB-CH340 串口；接 USB HUB 后，每台仪器分别绑定，例如 `LF24-1 → COM3`、`LF24-2 → COM5`。一个绑定只对应一台；`block="all"` 绝不包括其他已绑定仪器。
- 串口参数 **115200 8N1**；CH340/下位机硬件自动处理 RS-485 收发方向，软件不操作方向脚。
- 磁搅是 ASCII 协议，例如 `7E:SET:CJ:1:0:1500:E8`、`7E:REQ:CJ:1:E8`。**SET 没有 ACK**。发送成功只返回 `command_sent=true`，随后程序主动 `REQ` 回读：只有指定主板、四个通道完整且目标值匹配，才是 `target_verified=true`。`actual_at_target_now` 只是这次回读时实际值等于目标值的瞬时判断，不是电机机械稳态认证。
- 灯光是 Modbus RTU 功能码 `0x06`。正常响应必须与本次请求 **8 字节完全一致**，异常只接受匹配本次请求的 `0x86`。`register_write_verified=true` 只说明寄存器写被固件回复确认；**不是实测光强**，程序没有光学读回，`optical_output_verified` 永远是 `false`。
- 没有成功后重试写入的机制。超时、回显不符、串口 I/O 中断或 `outcome_unknown=true` 表示结果不确定；此时先只读检查，不要自动重发。

完整报文与状态机约定见 [HARDWARE.md](HARDWARE.md)。MCP 服务在初始化时也会把这些硬件规则作为 instructions 交给智能体，工具描述带有 `[REAL HARDWARE]` 标识。

## 工具

| 工具 | 实际作用 | 会不会改变仪器 |
|---|---|---|
| `list_devices` | 列出已绑定设备的在线/离线状态和未绑定的 CH340 候选端口 | 否，不发串口指令 |
| `bind_device` | 把用户确认的端口绑定为 `LF24-1` 等，并用一次只读 REQ 验证 | 不改目标/灯光；会发只读查询 |
| `unbind_device` | 删除本机绑定并关闭句柄 | 不发送停止指令 |
| `read_stirring` | 读一个 Block 或全部 6 个 Block 的 `target_rpm`、`actual_rpm` | 只读查询 |
| `set_stirring` | 发送真实 ASCII SET，然后回读受影响位置并验证目标 | **是，改变物理磁搅** |
| `set_block_light` | 对整 Block 写灯光寄存器，并要求每次写入回显匹配 | **是，改变物理灯光** |

绑定保存在当前用户的 `~/.lf24-mcp/devices.json`。同一串口同一时刻只允许一个 MCP 进程持有；第二个会话会得到 `port_busy`，不会与它交错写入。拔线、换 USB 位置或串口出现不同身份时，不会自动向新设备写入；必要时重新核对并绑定。

## 软件保护上限与固件参数

以下值是为了避免误操作而设的**软件保护值，不是 LF24 固件额定规格**。目前公开协议资料只给出了样例，部署前请由设备工程师按实际固件确认；需要调整时在客户端启动服务前设置环境变量：

| 环境变量 | 默认值 | 含义 |
|---|---:|---|
| `LF24_MAX_RPM` | `2000` | 允许写入的磁搅目标上限（保护值） |
| `LF24_MAX_LIGHT` | `150` | 允许写入的灯光原始值上限（保护值） |
| `LF24_LUX_REGISTERS` | `0x0060,0x0061,0x0062,0x0063` | 一个 Block 的四个灯光寄存器；整板写入会对四个寄存器写同一值 |
| `LF24_SLAVE_MAP` | `1,2,3,4,5,6` | Block 1..6 对应 Modbus 从站地址 |
| `LF24_ASCII_TIMEOUT` | `1.0` | 磁搅 REQ 回读超时（秒） |
| `LF24_MODBUS_TIMEOUT` | `0.5` | Modbus 响应超时（秒） |
| `LF24_READBACK_DELAY` | `0.05` | SET 后、目标回读前的短暂等待（秒） |
| `LF24_STATE_DIR` | `~/.lf24-mcp` | 绑定文件和进程锁目录 |

磁搅的 RPM、灯光的物理单位/量程、整板四个寄存器的实际含义，都需要固件资料确认；不要从工具保护上限推断设备能力。

## 常见问题

**这是真机还是模拟器？**

当前仓库是 **真机版 v0.3.0**，会访问真实串口。它不包含模拟器。旧版 `v0.2.0` Release 是已归档的软件模拟器，与这个版本不能混用；从 v0.3.0 起命令是 `lf24-mcp`，MCP 服务名是 `lf24`。

**能在 cmd 里直接操作吗？**

它仍然是给智能体用的本地 MCP 服务，不是人工 GUI。终端用于安装和离线协议自检：`uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.3.0 lf24-mcp --self-test`。自检只检查组帧、CRC、严格回包解析，**不打开串口、不代表真机验收**。实际读设备请通过智能体调用上面的工具。

**指令成功了吗？**

看返回结构：磁搅用 `status=target_verified` 表示目标值已由完整回读确认；`sent_unverified`、`target_mismatch`、`outcome_unknown` 都是失败/未确认并带 `isError=true`。灯光用 `register_writes_acknowledged` 表示所有回显匹配；它不是光强测量。工具失败时不得继续依赖该步骤的后续实验。

**怎么卸载？**

`codex mcp remove lf24` 或 `claude mcp remove lf24 --scope user`。Harness 在插件或 MCP 设置中移除 `lf24`。退出占用串口的客户端后可删除 `~/.lf24-mcp`；卸载程序不会停止仪器，设备保持最后写入状态。

详细安装与配置见 [INSTALL.md](INSTALL.md)，版本记录见 [CHANGELOG.md](CHANGELOG.md)。
