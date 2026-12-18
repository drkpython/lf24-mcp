# LF24 硬件模型与协议

这份文档是 LF24 MCP v0.3.2 的技术说明。MCP 初始化的 instructions 和工具描述包含同一套规则的智能体版本。协议依据：工程师提供的 `serial_ctl.py`、`lf24_light.py` 和 `lf24-mcp` bundle，以及设备负责人确认的量程/映射。

## 物理模型

- LF24 是一台并联光化学反应器。磁搅和光源两个子系统**共用同一条 USB-CH340 串口**，串口参数 **115200 8N1**。RS-485 方向由硬件自动处理，软件不操作方向脚。
- 磁搅有 6 张控制主板，称为 Block 1..6；每板 4 个磁搅通道 CH0..CH3，共 24 个位置。Block 是实际控制板，不是软件虚拟组。
- 光源有 6 个 Modbus RTU 从站，对应 Block/slave 1..6。每个从站有 4 路灯光 **CH1..CH4**，保持寄存器 `0x0060..0x0063`，原始值 0–255（0 关、255 最大）。
- 一台 LF24 对应一个 USB 串口；USB HUB 上多台表现为多个串口。`block="all"` 只指当前绑定的这一台 LF24，不跨设备。

## 磁搅 ASCII 协议

线上每一帧都必须以 **CRLF** 结束：`7E:...:E8\r\n`。代码里的 builder 返回不含换行的可读帧，由串口层统一追加 `\r\n`；工具结果的 `sent_frame` 展示帧内容，`wire_bytes_hex` 给出真实线上字节（包括 `0d 0a`）。

| 用途 | 命令内容（线上末尾还有 `\r\n`） |
|---|---|
| 单点设为 1500 RPM | `7E:SET:CJ:1:0:1500:E8` |
| 所有 Block 的 CH1 设为 800 RPM | `7E:SET:CJ:all:1:800:E8` |
| Block 1 四个通道都设为 1500 RPM | `7E:SET:CJ:1:all:1500:E8` |
| 全部 6 张板 × 4 个通道都设为 800 RPM | `7E:SET:CJ:all:all:800:E8` |
| 读 Block 1 | `7E:REQ:CJ:1:E8` |
| 正常 RES 示例 | `7E:RES:1:CH0:1500:1495:CH1:800:795:CH2:0:0:CH3:2000:2000:E8` |

### RPM 范围

- **0 = 停机。**
- **150–3000 RPM = 运行范围，含端点。**
- **1–149 和大于 3000 不接受。** 在打开串口前由参数校验拒绝。
- 工程师参考 bundle 中 `MAX_RPM=10000` 是未校准的宽松值；这里按设备负责人确认的 3000 上限和 150 最低运行转速执行。

RES 中每通道 `TGT` 是目标 RPM，`RPM` 是实际回读 RPM。1500/1495 说明目标确认和实际到速是不同状态。

### 发送、读回与状态

`SET` **没有 ACK**。`set_stirring` 固定顺序：

1. 校验输入，打开已绑定且身份相符的串口。
2. 发一帧 `SET...E8\r\n` 并 flush；此时仅 `command_sent=true`。
3. 不重发 SET。等待 `LF24_READBACK_DELAY`（默认 0.25 秒）后，对受影响的每张板发 `REQ...E8\r\n`；`all/all` 是单帧设置后逐板回读。
4. 串口可能混入板子启动文字（例如 `AT32F421 FreeModbus RTU ... System Ready!`）。接收层在最多 4096 字节缓冲中寻找真正的 `7E:RES:` 起点和 `:E8` 终点；前导杂讯被忽略，**RES 本身仍严格校验**：16 个字段、板号等于请求板、CH0–CH3 各恰好一次（不依赖排列顺序）、TGT/RPM 是非负十进制整数。串板、缺项、重复、未知通道、截断仍拒绝。
5. 所有预期位置的回读目标等于请求值时：`status="target_verified"`、`target_verified=true`、`isError=false`。`actual_at_target_now` 只表示本次读到的实际值恰好等于请求 RPM，是瞬时比较，不是机械稳态保证；不虚构容差或稳定时间。
6. 目标不一致 → `target_mismatch`；发送成功但回读缺失、超时或串口错误 → `sent_unverified`；发送阶段可能已发出一部分 → `outcome_unknown`。都是 `ok=false`、`isError=true`。超时、错板或错误回显不会自动重发。

`REQ` 仅支持单板。`read_stirring(block="all")` 由封装层执行六次单板 REQ；任一项失败保留已读数据并返回失败。

## 灯光 Modbus RTU

两个功能码均由工程师脚本确认：

- **`0x03` 读保持寄存器**：读某从站从 `0x0060` 起连续 3 个保持寄存器（4 个灯通道）。请求 `01 03 00 60 00 04 44 17`（CRC 低字节在前）；正常响应 13 字节：slave、03、byte count 08、8 字节数据、2 字节 CRC。必须核对从站、功能码、字节数、长度和 CRC；异常只接受匹配从站的 `0x83` 合法异常帧。
- **`0x06` 写单个保持寄存器**：示例写从站 1/CH2（寄存器 `0x0061`）=150：
  ```text
  01 06 00 61 00 96 58 7A
  ```
  正常响应必须与本次 8 字节请求逐字节相同；异常只接受从站匹配、`0x86`、CRC 合法。错寄存器/值/功能码/旧回显/坏 CRC 都不是成功。
- CRC-16/Modbus：初值 `0xFFFF`、多项式 `0xA001`，线上低字节在前。示例写 CRC=`0x7A58`，帧尾 `58 7A`；读请求 CRC=`0x1744`，帧尾 `44 17`。

### 通道、Block 与写入语义

- **Block 1..6 ↔ Modbus 从站 1..6**。
- 每个从站四个独立灯通道：`CH1=0x0060`、`CH2=0x0061`、`CH3=0x0062`、`CH4=0x0063`；原始值范围 **0–255**。
- `read_lights(device_id, block)` 使用 `0x03` 读一个或全部六个从站的四路寄存器，返回每路实际设定值。这是寄存器设定回读，不是光强计/photometric measurement。
- `set_lights(device_id, block, channel, value)`：
  - `channel="CH1".."CH4"`：只写选定通道的单个寄存器；可配合 `block="all"` 写六个从站的同一通道。
  - `channel="all"` 且 `block` 为单板：整 Block 调光，四个寄存器都写同一个值。
  - `block="all", channel="all"`：全部 24 路灯写同一个值。
  - `set_block_light(device_id, block, value)` 是 `channel="all"` 的便捷别名，只做整 Block 调光。
- 顺序执行每次 `0x06` 写并核对本次精确回显；任一写入失败/超时立即停止后续写入，保留已完成列表、失败项与 `outcome_unknown`。
- 全部写回显成功后，用 `0x03` 读回每个受影响从站的四个寄存器，核对本次写入的通道值是否等于请求值。
  - 全部匹配：`status="register_values_verified"`、`ok=true`、`isError=false`；`register_write_verified=true`、`register_readback_verified=true`。
  - 回显成功但回读不一致 → `readback_mismatch`、`ok=false`、`isError=true`。
  - 回显成功但回读超时/缺失 → `readback_failed`、`ok=false`、`isError=true`；不会自动重发写入。
- `optical_output_verified` **始终为 false**：寄存器回读/回显只证明设定值，不证明实际 LED 光强、波长、均匀性或稳定状态；本服务没有光强计测量。

## 串口生命周期、超时与锁

- **每次工具调用打开串口、完成整次事务、随后关闭。** 空闲的 MCP 进程不长期占用 COM3；工程师的脚本或其它授权工具在调用间隙可以使用同一串口。一次调用内的多步 SET+回读或多寄存器写+回读保持同一个打开句柄。
- `LF24_ASCII_TIMEOUT` 默认 **1.5 秒**；`LF24_MODBUS_TIMEOUT` 默认 **0.8 秒**；`LF24_READBACK_DELAY` 默认 **0.25 秒**；`LF24_STATE_DIR` 默认 `~/.lf24-mcp`。这些是通讯时序/本地状态设置。
- 每串口在单次调用期间持线程锁+跨进程文件锁；不同调用或进程不会交错写同一串口。获取不到的进程返回 `port_busy`/`registry_busy`，不会并发访问。文件锁在跨线程关闭时能正确释放。
- 超时、回显错误、身份变化不会自动重发结果未知的写入；先只读检查。

## 设备发现、绑定与身份

- 只有用户明确绑定过的端口才能读/写。`list_devices` 只枚举端口、匹配绑定指纹，不发串口指令。
- `bind_device(port, name)` 只针对用户指定端口；先确认 USB 厂商为 WCH/CH340（`VID=0x1A86` 只是候选线索，不是 LF24 证书），然后只发一次只读 `REQ Block 1`（带 CRLF），收到严格合法四通道 RES 才保存绑定，不改目标/灯光。
- 绑定保存 VID、PID、USB serial number、location。身份比较对称：绑定时某字段为空，之后出现非空不同值也算身份变化，不当通配符。只有 serial 与 location 绑定/当前都非空且相符，才允许 COM 改名后重新关联；缺少任一稳定字段时 COM 改名需重新绑定。
- 每次调用前重读绑定文件并枚举端口。拔出、身份变化或 I/O 异常不会向替代设备发指令。
- 绑定文件 `devices.json` 用独立跨进程锁串行修改，每次操作在锁内重读磁盘、原子写入（fsync+replace）；保存失败不把未保存状态当成功。另一进程删除绑定后，旧进程下一次调用重新读取并拒绝。若外部程序持有端口 guard，`unbind_device` 返回 `port_busy`，不会假称解绑成功。

## 停止与边界

- `rpm=0` 是已确认的磁搅停机设定，仍走正常 SET + 回读目标确认；`0` 灯光为关闭，写入后回读确认。没有单独验证的全局急停/复位命令。
- `unbind_device`、退出客户端、卸载只关闭本机句柄，不发送停止指令；磁搅可能继续转，灯可能保持最后设置。实际安全停机由实验室流程负责。
- 没有任意帧/原始串口工具；没有自动写入重试。MCP 写工具不是幂等操作，annotations 中 `idempotentHint=false`。
- 真实仪器的长时间转速稳定、启动噪声频率、断路/复位后的物理行为按具体仪器和实验室规程验收。
