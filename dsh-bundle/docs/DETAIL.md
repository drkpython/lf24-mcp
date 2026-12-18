# LF24 MCP

为本机 DeepSeek Harness 添加一个名为 `lf24` 的 stdio MCP 服务，用于读取和设置真实 LF24。

LF24 有 6 个 Block，每块含 1 张磁搅板和 1 张光源板，各4通道；对外名称统一 CH1–CH4。磁搅输入 channel 为数字1–4或all，底层自动换算CJ的CH0–CH3；灯光可单路、整板同值或整机设置，并可回读寄存器。

## 安全

- 安装本包不会自动写入仪器。先调用 `scan_ports(probe=true)` 扫描所有串口：只发只读 REQ/Modbus0x03，严格识别LF24后按端口名自动绑定（COM3→LF24-COM3）。之后每个操作都必须带 device_id。
- `set_stirrer` 会改变真实磁搅。SET 没有 ACK；只有回读目标相符才返回 `target_verified`。`actual_at_target_now` 只是瞬时读数，不代表已稳定。相邻串口命令至少间隔200ms。
- `set_lights` 写入要求 Modbus 精确回显，并用 0x03 回读确认寄存器值；这不等于实际光输出测量。磁搅 `rpm=0` 是停机设定；没有另外验证的全局急停命令，卸载不会停止仪器。
- 自动日志记录实际 MCP 调用和智能体自由备注，可用 `read_journal` 取回；`append_journal_note` 不访问硬件。日志在 `~/.lf24-mcp/journal`，卸载或清理前请备份；不是认证 ELN/GLP，也看不到中控或其他程序造成的变化。
- 磁搅 0 为停机，运行 200–3000 RPM（1–199 不接受）；灯光原始值 0–255。当前数据可能只有电功率（如5W/5000mW级），不等于光功率或辐照度，不能直接换算；实际波长/配置以客户 BOM 为准。外接水冷不由 MCP 控制，操作者需自行确认。Block 1..6 对应从站 1..6，四路灯光寄存器 0x0060..0x0063。

安装、权限与卸载见仓库 `INSTALL.md`，协议和边界见 `HARDWARE.md`。
