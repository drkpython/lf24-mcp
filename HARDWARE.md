# LF24 硬件模型、协议与工具约定

LF24 MCP v0.7.0 的技术说明。MCP 初始化 `instructions`、工具描述、[AGENTS.md](AGENTS.md) 和本文使用同一套规则。协议依据设备工程师的 `serial_ctl.py`、`lf24_light.py` 与 [DominicQin/LF24-MCP](https://github.com/DominicQin/LF24-MCP) 最新版，以及设备负责人确认的量程与多设备绑定方案。

把论文条件转成设备调用时，还必须遵守 [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md)：区分可直接控制并回读的条件、只能近似的条件、以及接口未提供/未验证的条件；不能把机械条件或灯光寄存器设定称为论文完整复刻，也不能把人在回路执行称为无人自主闭环。

用户用“第几排第几个眼、左上角、整个 Block”等口语描述位置时，必须遵守 [PHYSICAL_LAYOUT.md](PHYSICAL_LAYOUT.md) 的实体布局和澄清规则。对外通道是 CH1–CH4，不存在 CH5；物理坐标只用于把口语定位换算成一个 `Block + CH` 或一个明确的 Block 范围，不改变任何底层映射代码。

## 一、物理模型

- LF24 是并联光化学反应器，磁搅和光源共用同一条 USB-CH340 串口：**115200 8N1**。RS-485 方向由硬件自动处理。
- **6 个 Block（1–6）**。每个 Block 包含 **1 块磁搅板 + 1 块光源控制板**。
- **实体排布（操作者正面）**：2 个 Block 排 ×每排3个 Block；靠后第一排从左到右 Block1–3，靠前第二排从左到右 Block4–6。每个 Block 四眼为 2×2：左上 CH1、右上 CH2、左下 CH3、右下 CH4。24 个眼因此形成4个横向眼排、每排6眼；口语“第一排第五个眼”= Block3/CH1，不是 Block2/CH1。完整表、整块语义和口语解析见 [PHYSICAL_LAYOUT.md](PHYSICAL_LAYOUT.md)。
- 两种板都有 4 个通道。**所有面向智能体的通道统一叫 CH1–CH4**。
  - 光源 Modbus：`CH1..CH4` 对应保持寄存器 `0x0060..0x0063`。
  - 磁搅板底层 CJ 协议使用 `CH0..CH3`；MCP 转换：`MCP CH1 = 硬件 CH0`、`CH2=CH1`、`CH3=CH2`、`CH4=CH3`。
- 对磁搅工具：`channel` 参数是**整数 1..4 或字符串 `all`**；对灯光工具：`channel` 是**字符串 `"CH1".."CH4"` 或 `"all"`**。这是两套协议各自的参数约定，不混用。
- 光源从站号 = Block 号（1..6）；每个从站四路独立灯光。每路 255 级，`0` 关、`255` 满驱动设定。目前提供给智能体的数据可能只有**电功率**（例如每路最大 5 W/5000 mW 级，具体以客户 BOM 为准），它不是光功率或辐照度；不得把电功率直接换算成光功率/光强。若客户提供 BOM/标定，则按该台实际配置说明。
- 一台 LF24 对应一个串口；USB HUB 上多台就是多个串口。**所有工具都显式带 `device_id`，没有全局“当前串口”。**

## 二、自动扫描与设备 ID

- `scan_ports(probe=true)` 默认扫描**所有可见串口**（不只 CH340）：
  1. 每个端口只发送只读探测：`7E:REQ:CJ:1:E8\r\n` 和 Modbus `0x03` 读从站 1 的 `0x0060..0x0063`。**不发送 SET/0x06 写。**
  2. 严格解析磁搅 RES（板号/四通道完整性/数值等）；有合法 CJ RES 才把该口识别为 LF24。仅返回通用 Modbus 数据不算 LF24，只标 `light_only_candidate`，不自动绑定。
  3. 识别成功后按端口名生成 ID 并保存：`COM3 → LF24-COM3`；Linux `/dev/ttyUSB0 → LF24-ttyUSB0`。重复扫描会复用它；旧的名字（如 v0.3 的 `LF24-1`）若对应同端口/同指纹，会被迁移成新的端口名 ID。
  4. 同一 COM 换了一台 LF24 时，重新 `scan_ports` 会按端口名重新绑定新的 USB 指纹。软件层无法在无硬件唯一序列号时区分“同一物理机的两个板子互换 COM 号”；**ID 跟 COM 名称走**，这是软件方案的边界。
- `scan_ports(probe=false)` 只列端口，不发任何帧、不绑定。
- `list_devices` 只看已保存绑定和未绑定 CH340 候选，不发串口帧。
- `bind_device(port,name)` 可手动绑定用户指定端口，只做一次严格只读 REQ；`unbind_device(device_id)` 只删本机绑定，不发停止指令。
- 每次读写前重新枚举并核对绑定指纹。USB 身份比较对称，缺少稳定字段不会当通配；COM 改名/同口换机要重新扫描或绑定。
- 串口在同一调用内用线程锁+跨进程文件锁独占；每次工具调用打开，结束就关闭，空闲 MCP 不占用 COM。绑定文件 `devices.json` 独立跨进程锁、原子写入。并发调用可能得到 `port_busy`/`registry_busy`，不会交错写入。**这些锁只协调本 MCP 的进程**；厂商上位机、串口调试助手、触摸中控或其他脚本不参与该锁。本版不支持与其它软件并发访问同一设备；同一台电脑上使用 MCP 时应关闭其他打开同一 COM 的程序，不把文件锁当作跨软件仲裁器。

## 三、磁搅 CJ ASCII

线上每帧以 **CRLF** 结束：`...:E8\r\n`。`sent_frame` 给人看可读帧，`wire_bytes_hex` 含 `0d 0a`。

| 用途 | 硬件命令（末尾还有 CRLF） |
|---|---|
| 设 Block1 的公共 CH1（硬件 CH0）1500 | `7E:SET:CJ:1:0:1500:E8` |
| 设所有 Block 的公共 CH2（硬件 CH1）800 | `7E:SET:CJ:all:1:800:E8` |
| Block1 全部硬件通道 1500 | `7E:SET:CJ:1:all:1500:E8` |
| 全部 Block×全部通道 800 | `7E:SET:CJ:all:all:800:E8` |
| 读 Block1 | `7E:REQ:CJ:1:E8` |
| RES 示例 | `7E:RES:1:CH0:1500:1495:CH1:800:795:CH2:0:0:CH3:2000:2000:E8` |

- **RPM 范围：0（停机）或 200–3000 RPM（含端点）；1–199 和大于3000 拒绝。** 采用工程师最新仓库的200下限（v0.3.x 的150已废弃）。
- RES 底层通道键 CH0..CH3，工具输出映射为 `channel: "CH1".."CH4"`。1500/1495说明目标确认和实际速度不同。
- `SET` **无 ACK**。`set_stirrer`/`set_stirring` 写一帧 SET 后发 REQ 回读：`command_sent=true` 仅表示发出；全部请求通道目标匹配才 `status="target_verified"`、`target_verified=true`、`isError=false`。`actual_at_target_now`只是该次实际值等于目标的瞬时判断，不是稳定时间/容差保证。
- 回包前允许有启动杂讯（如 `AT32F421 FreeModbus RTU ... System Ready!`）：在最多4096字节缓冲区寻找 `7E:RES:` 到 `:E8`，取真正帧。帧内仍严格：16字段、请求板号相同、CH0..CH3各恰好一次（可任意顺序）、TGT/RPM非负十进制。串板/缺/重/未知/截断都拒绝。
- 超时/目标不一致/发送部分未知分别 `sent_unverified`/`target_mismatch`/`outcome_unknown`，均 `ok=false`、`isError=true`，不会自动重发。`rpm=0` 是常用停机设定；没有另外验证的全局急停。

## 四、光源 Modbus RTU

- **`0x03` 读保持寄存器**：从站读取起始 `0x0060` 连续4个寄存器（8字节数据）。完整正常响应13字节；核对长度、CRC、从站、功能码0x03、byte count=8。请求示例 `01 03 00 60 00 04 44 17`。异常只接受匹配从站、功能码0x83、合法CRC的5字节帧。
- **`0x06` 写单个保持寄存器**：示例从站1/CH2(`0x0061`)=150：`01 06 00 61 00 96 58 7A`。正常响应必须与本次8字节请求逐字节相同；只接受匹配的合法0x86异常。
- CRC16/Modbus初值0xFFFF、多项式0xA001、低字节在线；写示例CRC=0x7A58，读请求CRC=0x1744。
- `get_lights(device_id,slave=1..6/"all")` 用0x03读取并返回每从站 `{"CH1":..,"CH2":..,"CH3":..,"CH4":..}`。
- `set_lights(device_id,slave,channel,value=0..255)`：`channel="CH1".."CH4"`单路，`channel="all"`写该从站四个寄存器同值；`slave="all"`作用于六从站。每写0x06精确回显，全部成功后0x03回读，本次写的目标通道均等于请求值才 `status="register_values_verified"`、`ok=true`、`isError=false`。回显确认 `register_write_verified`，回读确认 `register_readback_verified`；`optical_output_verified`永远false，因为没有光功率计测量。
- 写失败/超时立即停后续并标记 partial/outcome_unknown/failed；回显成功但回读不等 `readback_mismatch`，回读缺失 `readback_failed`，都 `isError=true`。不会自动重发。

## 五、串口节拍

- **同一 MCP 进程内相邻两条串口指令至少间隔200 ms**。传输层记录每条命令结束的单调时间，下一条命令发送前自动等待；SET/REQ/Modbus读写全部适用。跨 MCP 进程由文件锁串行，但节拍计时不共享；跨软件访问不支持/不保证。
- 默认超时 `LF24_ASCII_TIMEOUT=1.5s`、`LF24_MODBUS_TIMEOUT=0.8s`；`LF24_READBACK_DELAY=0.25s`为额外 SET→回读等待（实际至少也满足200ms）。`LF24_STATE_DIR`默认 `~/.lf24-mcp`。
- 每个串口事务打开句柄、完成读写后关闭，空闲 MCP 不占有串口。单次读取或写入在一个句柄内完成全部收发；`set_channel`/`apply_all` 的磁搅阶段和灯光阶段各自开关一次，但仍在同一工具调用内按相同顺序和全局节拍执行。
- `scan_ports` 返回每个端口的 `probe.stirrer/light/lf24/errors`、识别后的 `device_id`/`auto_bound`，以及 `auto_bound`/`removed_old_ids` 汇总。`probe.stirrer=true` 是自动绑定的必要条件；`light=true` 但 `stirrer=false` 只给 `light_only_candidate=true`。
- `get_stirrer`/`get_lights` 的 `ok=true` 仅在全部请求块成功时出现；部分块失败为 `partial`、全部失败为 `failed`，均 `isError=true` 并保留已读结果和 `errors`。

## 六、触摸屏上位机 GetRPM 与通讯争用（现场必读）

### 事实与边界

- LF24 主机盒上的触摸屏/上位机有一个 **GetRPM** 功能。开启后，它会持续主动轮询磁搅，**与外部 MCP 争用通讯通道**；该上位机的优先级高于外部智能体发起的 MCP 访问。
- **MCP 的线程锁、文件锁和每次调用关闭串口只协调 MCP 自己**。MCP 不能锁定、抢占、检测、关闭或修改机上触摸屏/上位机的 GetRPM，也不能禁用 DSH 插件、重置串口驱动、拔插设备或反复重试来“抢”串口。
- 操作权以用户选择为准。智能体不得擅自关闭、重启、重配触摸屏，不得禁用插件、重置串口驱动、拔插设备或反复重试来抢通道。
  - 用户要**保留上位机 GetRPM**：MCP 必须让出控制，不并发轮询或写入；只说明不能同时用 MCP 控制。
  - 用户愿意**暂时把控制交给 MCP**：由用户先暂停/关闭 GetRPM 以及触摸中控、串口调试助手等其他轮询者，再由 MCP 重新做只读完整复查。
- 收到字节但出现**串板**（例如请求 Block 1 收到 Board 4、请求 Block 4 收到 Board 6）、非 ASCII/乱码、CRC/校验错误、只读回部分 Block，或同一 `get_status` 里有的 Block 正常、有的失败：**应优先怀疑同一条通讯链路还有其他轮询者，尤其是主机盒触摸屏的 GetRPM**；但不能仅凭乱码就 100% 确诊；不要把它报告为已确认的仪器、线缆或 MCP 损坏。连接/干扰/端口/驱动/波特率/无线链路也可能造成类似异常。
- **完全无回包**也可能只是断电、断开、端口/驱动、波特率或 LoRa/无线链路问题；先查连接、电源、端口、驱动和无线链路，不可一律归因于 GetRPM。
- 发生乱码/串板时不要慌，不要把它报告为已确认的仪器损坏、线缆故障或 MCP 损坏。应停止依赖后续写入，区分“已完成”“部分完成”“结果未知”，不要把未确认的回读或写入说成成功。**写入结果未知时禁止自动重发 SET**；先由用户处理通道占用，再只读检查设备状态。
- 如果矛盾出现在磁搅目标写入后的**瞬时回读**（回包合法、没有串板/乱码/CRC 错误，只是目标值未立即对上），这属于回读延迟或 PID 调节，**不要与串口占用乱码混为一谈**。应等待后用 `get_stirrer` 只读复查，不能盲目重发写入；本次不更改 PID、超时或写入重试策略。

### 给用户的话（可直接照此说）

> LF24 主机盒触摸屏上位机的 GetRPM 功能开启时会持续轮询磁搅，与 MCP 争用通讯通道。此时 MCP 可能读到串板、乱码、校验错误或部分缺失的数据，不一定是仪器或线缆损坏。请先停止进一步写入，核对触摸屏是否开着 GetRPM。若你要保持上位机的 GetRPM，请不要同时使用 MCP 控制；若你同意暂时交给 MCP，请先暂停/关闭 GetRPM 及其他轮询程序，再重新只读检查。MCP 无法检测或关闭上位机功能，也不会自动重发写入。

### 先看现象再判断

| 现象 | 优先核对 | 行动 |
|---|---|---|
| 收到字节，但串板（如请求 Block1 收到 Board4）、非 ASCII/乱码、CRC 错误、部分 Block 缺失，或同一 `get_status` 有的块正常有的失败 | 先核对同一通讯链路上是否还有其他轮询者，尤其主机盒触摸屏上位机 GetRPM；同时不排除连接/干扰/端口/驱动/波特率/无线链路 | 停止依赖这些读数的后续写入；询问用户 GetRPM 是否开启、由用户决定控制端；不要认定仪器/线缆/MCP 已损坏 |
| 完全无回包（超时且一个字节未收到） | **先查设备连接、电源、端口、驱动、波特率或 LoRa/无线链路**；不可一律归因于 GetRPM | 停止写入，请用户确认设备状态后再只读复查；若此前已发出写入而结果未知，禁止自动重发 |
| 磁搅 SET 后目标回读暂时不符，但回包合法（无串板/乱码/CRC 错误） | 可能是回读延迟或 PID 调节尚未稳定，不等同于通讯争用 | 等待后用 `get_stirrer` 只读复查；不要自动重发 SET，不要改 PID/超时/重试策略 |

### 发生异常后的恢复顺序

1. **停写**：停止依赖异常读数的后续写入，不自动重发结果未知的 SET；不把未确认的回读或写入报成成功。
2. **核对并让用户选择控制权**：询问主机盒触摸屏 GetRPM 是否开启；用户要保留就不要再并发用 MCP，用户同意交给 MCP 才继续。
3. **用户处理冲突来源**：请用户先暂停/关闭 GetRPM 以及触摸中控、串口调试助手等其他轮询程序。MCP 不自动操作触摸屏、不修改设置、不重启串口驱动、不反复重试。
4. **只读完整复查**：冲突来源处理后，用 `get_status`（或具体 `get_stirrer`/`get_lights`）重新完整读取；确认回包完整、合法、未串板、CRC 正确。
5. **只有干净有效的回读才继续操作**：区分已完成、部分完成、结果未知；只有状态明确且用户授权后再下一步。没有已验证的全局急停——串口重置、关闭软件、卸载或禁用插件都不会代替停机；`rpm=0` 只是对指定磁搅通道的正常写入并需回读确认。

相关读取/校验错误会带中性的 `hint`/`next_step` 字段（例如串板/非法响应/CRC 错误优先提示核对 GetRPM 与用户选择；完全无回包先提示连接、电源、端口、驱动、波特率或无线链路；磁搅目标暂时不符提示等待后只读复查），用于提醒下一步而不替代上面的完整规则。

## 七、对外工具（v0.7.0，方案A）

标准工具名向工程师习惯对齐，但**所有设备相关工具必须有 `device_id`**：

| 工具 | 作用 |
|---|---|
| `get_device_guide()` | 只读文本说明：拓扑、通道、范围、节拍、工具、流程、安全 |
| `scan_ports(probe=true)` | 扫描全部串口；只读探测+严格识别，自动按端口名绑定。probe=false只列端口 |
| `list_devices()` | 查看已保存绑定，不发串口帧 |
| `bind_device(port,name?)` / `unbind_device(device_id)` | 手动绑定/删绑定；不写仪器状态 |
| `get_status(device_id)` | 读全机磁搅+灯光；任一子系统失败则整体 isError=true |
| `get_stirrer(device_id,block=1..6/"all")` | 读数；输出公共 CH1..CH4 |
| `set_stirrer(device_id,block,channel=1..4/"all",rpm)` | 设磁搅目标并严格回读；`all/all`合法 |
| `get_lights(device_id,slave=1..6/"all")` | 0x03读四路灯光寄存器 |
| `set_lights(device_id,slave,channel=CH1..4/"all",value=0..255)` | 写单路或整板灯，0x06回显+0x03回读 |
| `set_channel(device_id,block,channel=1..4,rpm,brightness)` | 先磁搅确认，成功才写同编号灯并回读；否则灯不碰 |
| `apply_all(device_id,rpm,brightness)` | 先全磁搅确认，成功才全灯写入并回读；否则灯不碰 |
| `read_journal(limit=20,before_event_id?,device_id?,include_results=true)` | 只读本地实验日志；最近事件按时间正序返回，支持向前翻页和按设备过滤 |
| `append_journal_note(text,tags?,device_id?)` | 智能体写自由文本备注/计划/观察到日志；不访问硬件，不是设备验证结果 |
| `get_version_info()` | 只读软件版本/缓存更新检查状态；不访问串口、不修改硬件、不下载或安装 |

旧版兼容别名：`read_stirring`→`get_stirrer`，`read_lights`→`get_lights`；`set_stirring`仍只接受旧式硬件 `ch="0".."3"/"all"`并映射到公共 CH1..CH4；`set_block_light`仍是整板灯别名。新代码应使用标准名。

### 组合写入不是原子事务

- `set_channel`：先完整执行磁搅设置和回读；失败或未确认 → `status="stirrer_not_verified"`, `light_attempted=false`，绝不写灯。磁搅成功后才写同Block同编号灯并回读；若灯失败 → `status="light_failed_after_stirrer"`, `ok=false`, `isError=true`；此前磁搅已生效，**不回滚**。
- `apply_all`：先全机磁搅设置并确认；失败 → `status="stirrers_not_verified"`, `light_attempted=false`。成功后才全灯写入回读；灯失败 → `status="lights_failed_after_stirrers"`, `isError=true`，磁搅保持已设置状态。
- 返回值都保存两阶段完整结果，调用方在看 `isError=true` 后必须停止依赖步骤；不能把第一阶段成功宣传为整机成功。

## 八、安全边界

- 写入会改变真实物理动作和光源。用户明确确认目标后才可写；不得把电功率额定值/线性估算当成光功率或光功率计测量。外接冷水机与高功率档水冷不能由 MCP 控制或读取；操作者必须按客户 BOM/硬件要求在写入前确认冷却就绪，MCP 的成功回读不代表冷却或散热安全。
- 没有任意帧/原始串口工具；没有自动写入重试；写/绑定/解绑 annotations `idempotentHint=false`。
- 自动扫描仅发送只读 REQ/0x03，不发写；但用户应知道它会访问所有串口。仅返回 Modbus 数据的端口不会被当作已确认 LF24。
- `rpm=0`/亮灯0只在指定通道/灯上执行正常写入并回读；`unbind_device`、卸载、关闭句柄不是停止指令，设备可能保持最后状态。实验室仍需实体急停/断电流程。
- 本机没有真实 CH340/LF24，离线测试与真实 CLI 注册不能替代实际硬件验收；真机输出或时序如有不同，保存原始交互并与工程师对照更新。

## 九、本地实验日志（Journal）

### 自动记录

- 独立的本地日志模块 `journal.py`，目录默认 `<LF24_STATE_DIR>/journal`（默认 `~/.lf24-mcp/journal`），按 UTC 日期写 `YYYYMMDD.jsonl`，每行一个自包含 JSON 事件，追加写+`fsync`。写入用独立 FileLock 串行；读取也用同一锁取一致视图。
- 除 `get_device_guide`、`get_version_info` 和日志工具自身外，所有通过 schema 校验的 MCP 工具调用都会记录。工具调用发生错误（如 `device_not_bound`）也会记录 `is_error=true` 与结果。无效 schema 请求不进入设备，也不记入实验日志。
- 写入类工具（`set_stirrer/set_stirring/set_lights/set_block_light/set_channel/apply_all`）先追加 `kind="tool_intent"` 再发硬件命令；命令返回后追加 `kind="tool_result"`，两者共用 `call_id`。若 intent 无法写入，服务器直接拒绝该写操作并返回 `journal_unavailable`（不会产生无记录的实际写入）。若结果事件写入失败，硬件结果仍按原样返回并在 payload 加 `journal_warning`，不篡改已确认的硬件状态。
- 读/查询类调用没有 `tool_intent`，只记 `tool_result`。`read_journal` 不记录自身，避免读取噪声自增长。
- 工具结果记录 `started_at_utc`、`finished_at_utc`、`duration_ms`、`session_elapsed_ms`、`session_id`、`call_id`、工具名、参数、`ok`/`is_error`/`status` 与完整 `result`。硬件操作结果还带更细的时间字段：磁搅 `sent_at_utc`、位置 `observed_at_utc`；灯光每个寄存器有 `attempted_at_utc`、`sent_at_utc`、`echo_at_utc`；回读块有 `observed_at_utc`。这些时间来自 MCP 主机墙钟，发送时间是在调用串口写函数前后采样的，不是硬件时间戳。
- 时间设计：`ts_utc` 是 UTC RFC3339（纳秒位小数），`ts_unix_ns` 是同一时刻的整数纳秒；`event_id` 以 UTC 纳秒时间开头并带随机后缀，用于引用；`session_elapsed_ms`、`duration_ms` 用 `time.monotonic_ns()` 计算，不受 NTP/手动改表影响（仅同一主机同一次运行可比）；排序以 JSONL 追加顺序为准，不依赖墙钟是否回拨。`session_id` 在 MCP 进程启动时生成，重启后更换。
- 已确认时间戳字段是 MCP 观测/发送时间，并非经外部认证的计量时间；跨机器/跨系统时间对齐需自行有可靠时钟同步。

### 读取与自由记录

- `read_journal(limit=20, before_event_id?, device_id?, include_results=true)`：返回最近匹配事件（按时间正序）、`has_more` 与 `next_before_event_id` 供继续向前翻页；`include_results=false` 可只读轻量元数据；错误游标返回 `journal_error`，不静默给空页。返回 `journal_dir`、`total_matching`、`malformed_lines`、`time_basis`。
- `append_journal_note(text, tags?, device_id?)`：智能体写自由文本备注/计划/观察，记 `kind="note"`，标记 `source="agent"`、`session_id`、时间。它**不访问串口/硬件**，不会改变设备状态，也不是设备验证结果；科研记录采用什么本子结构由智能体/科研人员决定，MCP 不强制格式。
- 日志是真实 MCP 交互的只追加原始记录：包含工具参数、返回结构、失败/部分状态和实际回读时间，而不是模型事后回忆。它**不是认证 ELN/GLP 系统**，没有签名、审批、版本签章；看不到 MCP 之外（例如触摸中控/其他软件）对设备的状态改变；note 是智能体自述，普通工具结果也只是 MCP 当时的观测。科研人员若需要合规记录，应导出/使用自己的 ELN 流程。
- 目前没有自动清理/轮转保留策略；日志文件按日期累积。需要长期留存的由使用者备份 `journal` 目录；涉及客户数据/实验隐私时按公司制度管理。

## 十、软件版本检查与更新提示（只提示，不自动更新）

- 分发方式：LF24 MCP 是 Python 包，通过 `uvx` 从 GitHub 仓库运行，并有 Release ZIP 离线包；**没有 npm 包**。`@main` 是 `uvx` 的最新发布跟踪渠道（每次启动解析远程 main），固定 tag 与离线包用于锁定版本/离线场景；两者用途不同、二选一。详见 `INSTALL.md` 的“更新与版本检查”。官网当前没有 MCP 安装页，不应编造 npm 安装命令。
- 服务端启动时在守护线程中做一次轻量 GitHub Releases API（latest）检查，`timeout=2.5s`；不阻塞启动、不进入 USB 串口/工具调用路径、不触碰硬件。网络不可用、超时、限流、JSON/版本不合法均静默归为 `check_status="unavailable"`，不报错。
- `get_version_info`（`[LOCAL INFO]`，只读、无串口、不写日志）返回 `current_version`、`latest_version`、`update_available`、`check_status`、`checked_at`、`update_message`、`check_timeout_s`、`automatic_update=false`。首次查询时检查可能仍 `pending`，稍后重读。
- 仅当远端版本严格新于当前版本时才提示；提示在本次服务会话中**最多附加一次**到第一个成功的工具响应（非 error）：`update_available=true`、`latest_version`、`current_version`、`update_message`。没有更新/检查失败/已提示过之后不出现字段。提示文案：**“检测到 LF24 MCP 新版本 x.y.z，当前版本 v0.7.0。可重新运行安装指令更新，不影响当前实验。”**
- **只提示**：不自动下载、安装、替换、重启或改配置；不中断/重试任何写入、回读或实验步骤；不影响 GetRPM 争用警示、确认流程、日志、水冷/功率/通道说明。要更新时，由用户在方便时重新运行最新安装指令并重启客户端。
- `LF24_UPDATE_CHECK=0` 关闭启动检查（气隙/离线）；`LF24_UPDATE_ENDPOINT` 可指向兼容 GitHub Releases API JSON（含 `tag_name`）的镜像端点。二者仅影响版本元数据。
