# 更新记录

## v0.3.0 — 真机版

首个面向真实 LF24 的版本。与 v0.2.0 模拟版是两个不同用途的发布：**安装 v0.3.0 不会进入模拟模式，也不会自动向任何串口发送指令。**

### 硬件模型与工具

- 包名 `lf24-mcp`，MCP 服务名 `lf24`，进程启动时不打开串口。
- 显式绑定真实 CH340 串口：`bind_device` 先发一次只读 REQ，严格验证 Block 1 四通道回包后才保存；`list_devices` 不发送串口指令。
- 一台 LF24 = 6 张 Block 控制板 × 每板 4 个磁搅通道 = 24 个位置。`read_stirring` 读取目标与实际 RPM。
- `set_stirring` 发送真实 ASCII SET（无 ACK），再发 REQ 回读受影响位置。只有全部目标相符才返回 `target_verified`；另外明确区分 `sent_unverified`、`target_mismatch`、`outcome_unknown`，失败时设置 MCP `isError=true`。
- `set_block_light(device_id, block, value)` 只允许整 Block 调光。按配置的从站/寄存器映射写入，要求 Modbus `0x06` 响应与每次请求逐字节一致；错板、缺项、重复/未知通道、错寄存器/值/功能码、坏 CRC 均拒绝。`optical_output_verified` 始终为 false。
- 未确认的 `block=all, ch=all` 两种 `all` 组合会被拒绝；改用已确认的板内广播或跨板同通道形式。

### 设备安全

- USB 身份指纹绑定、COM 名称变化后按已保存的 USB serial/location 重新匹配；身份变化、拔出或 I/O 异常时关闭旧句柄，不自动重发结果未知的写入。
- 进程内串口锁 + 跨进程文件锁，同一串口只允许一个 MCP 进程持有；第二进程得到 `port_busy`。
- 软件保护上限：默认 RPM 2000、灯光原始值 150，均可配置但不是固件额定值。寄存器映射、从站映射和超时也可通过环境变量配置。
- 不提供任意串口写入或所谓急停工具；卸载不等于停止仪器。详见 [HARDWARE.md](HARDWARE.md)。

### 安装与智能体理解

- Codex、Claude Code 提供直接注册命令；DeepSeek Harness 有本地配置包和其他 stdio 客户端模板。
- MCP 初始化 instructions 与工具描述包含真实硬件规则、24 位模型、灯光整板限制、无 ACK 语义和写入安全；每个结果用状态字段和 `isError` 明确区分确认、部分完成和结果未知。
- 离线自检覆盖协议组帧、样例 CRC、回包严格校验；它不打开串口，也不能代替真机验收。

## v0.2.0 — 模拟预览版（已归档）

只提供两台虚拟 LF24（SIM-A、SIM-B），不访问 USB 或串口。用于体验客户端安装、MCP 工具发现和共享模拟状态。真机版 `v0.3.0` 不继承其模拟量或工具名称；需要真机控制时请安装本版本。

## v0.1.0-rc.1 — 模拟预览版

首个模拟器原型，已由 v0.2.0 和真机版 v0.3.0 取代。
