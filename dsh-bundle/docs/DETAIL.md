# LF24 MCP

为本机 DeepSeek Harness 添加一个名为 `lf24` 的 stdio MCP 服务，用于读取和设置真实 LF24。

LF24 有 6 张 Block 控制板，每张板 4 个磁搅位 CH0–CH3，共 24 位。磁搅可逐位或整板/跨板同通道设置；灯光有 CH1–CH4 四路，可单路、整板同值或整机设置，并可回读寄存器。

## 安全

- 安装本包不会自动选择串口或写入仪器。先调用 `list_devices`，由用户明确确认端口后再 `bind_device`。
- `set_stirring` 会改变真实磁搅。SET 没有 ACK；只有回读目标相符才返回 `target_verified`。`actual_at_target_now` 只是瞬时读数，不代表已稳定。
- `set_lights` 写入要求 Modbus 精确回显，并用 0x03 回读确认寄存器值；这不等于实际光输出测量。磁搅 `rpm=0` 是停机设定；没有另外验证的全局急停命令，卸载不会停止仪器。
- 磁搅 0 为停机，运行 150–3000 RPM（1–149 不接受）；灯光原始值 0–255。Block 1..6 对应从站 1..6，四路灯光寄存器 0x0060..0x0063。

安装、权限与卸载见仓库 `INSTALL.md`，协议和边界见 `HARDWARE.md`。
