# 更新记录

## v0.7.0

新增只提示、不自动替换的软件版本检查，并把安装入口切换为 `uvx` 的最新发布通道。

- **分发方式核实**：本项目未发布 npm 包，实际是 Python 包，通过 `uvx` 从 GitHub 运行，另有 Release ZIP/离线安装。README/INSTALL 的默认 uvx 命令改为 `git+https://github.com/drkpython/lf24-mcp.git@main`；`@main` 表示每次启动解析远程 main，用于“下次启动取最新”。需要锁定/离线/复现时保留固定 tag（当前 `v0.7.0`，例如 `@v0.7.0`）与 ZIP 方式；`@main` 启动要求能访问 GitHub，不建议在常驻命令用 `--refresh`。
- **服务端检查**：新增 `version_check.py`。`configure()` 启动一个守护线程，向 GitHub Releases API `/repos/drkpython/lf24-mcp/releases/latest` 发一次 GET，短超时 **2.5 秒**；网络失败、超时、限流、异常 JSON、非法 tag 全部静默为 `unavailable`，不阻塞启动或任何工具调用。只比较 `x.y.z`（兼容 v 前缀/预发布），只有严格更新才提示。
- **只读状态**：新增 `get_version_info`（`[LOCAL INFO]`，不访问串口/不写日志/不改硬件），返回 current/latest/update_available/check_status/checked_at/update_message/check_timeout_s/automatic_update=false；检查仍在进行时显示 `pending`，不等待网络。
- **不刷屏提示**：新版本已知时，本次服务会话的第一个成功工具响应附带一次 `update_available`、`latest_version`、`current_version`、`update_message`；之后不再出现。无更新或失败时不加字段。文案：“检测到 LF24 MCP 新版本 x.y.z，当前版本 v0.7.0。可重新运行安装指令更新，不影响当前实验。”
- **绝不自动更新**：不下载、不安装、不替换、不重启、不改配置；不打断正在写入或实验，不重试写入、不改回读确认/GetRPM 警示/冷却/功率/通道说明。禁用开关 `LF24_UPDATE_CHECK=0`；内部镜像/测试可用 `LF24_UPDATE_ENDPOINT` 覆盖为兼容 Releases API JSON 的端点。
- 版本常量统一到 `version_check.CURRENT_VERSION`（`__init__.__version__`、MCP `serverInfo.version`、文档与安装入口统一为 v0.7.0）；`dsh-bundle` 启动参数改为 `@main`，包版本 0.7.0。新增离线单元/MCP 集成/文档测试；未操作真实仪器。官网当前没有 MCP 安装页面，本次无法修改官网，完整安装文案见 README/INSTALL。

## v0.6.0

以文档和错误提示为主，不改线协议、校验规则、成功状态、超时、PID 或写入重试策略。

- HARDWARE.md 新增“触摸屏上位机 GetRPM 与通讯争用（现场必读）”：说明主机盒触摸屏 GetRPM 持续轮询磁搅时与 MCP 争用同一通讯链路、上位机优先级更高；MCP 的线程/文件锁只协调自己，无法检测/抢占/关闭/修改 GetRPM。补充直接给用户的话、串板/乱码/CRC/部分失败与完全无回包的排障表、以及“停写→用户选择控制权→用户处理冲突→只读完整复查→只有干净回读才继续”的恢复顺序；磁搅目标回读瞬时不符（回包合法）与 PID/回读延迟区分，不自动重发。
- README.md、INSTALL.md 第一屏/首次验收/并发/DeepSeek Harness 提示加入简短 GetRPM 警示与 HARDWARE.md 现场必读链接；卸载/日志说明不变。
- AGENT_WORKFLOW.md 增加 H 节操作口诀：遇串板/乱码/CRC/部分读数先说明可能是同链路其他轮询者、首要怀疑 GetRPM、先问用户，不先认定硬件损坏；用户未明确同意停用 GetRPM 不竞争，用户保留则只说明不能并发控制，用户同意则请用户自己关闭 GetRPM 与其他轮询程序后只读复查；禁止自动操作触摸屏/驱动/插件或重试抢口，写入未知不重发，不宣称全机关停成功，无已验证全局急停。
- 新增 `hints.py` 与 `get_device_guide().getrpm_contention`；`invalid_response`/`checksum_mismatch`/`modbus_echo_mismatch`/有部分字节的坏帧/完全无回包/并发读取 partial/failed/target_mismatch/写入未确认等结果带中性 `hint`/`next_step`。无回包先提示连接/电源/端口/驱动/波特率/无线链路，不固定归因 GetRPM；相关判断使用“可能/不能确诊”等措辞。
- MCP server instructions 与工具提示同步 GetRPM 边界；新增离线测试覆盖指南、错误提示、文档警示与链接。不新增自动仲裁、轮询循环或任何真实仪器连接。

## v0.5.0

新增可供智能体与科研人员读取的本地实验日志；按工程师最新说明撤回不实的“复位清零”文档内容。

- **实验日志 Journal**：MCP 自动把所有经 schema 校验的工具调用追加写入 `<LF24_STATE_DIR>/journal/YYYYMMDD.jsonl`（默认 `~/.lf24-mcp/journal/`）。每行一个自包含 JSON，`fsync` 落盘、FileLock 串行；包含工具名/参数/结果/isError/status、UTC 时间戳、会话经过时间、调用耗时，以及发送/回显/回读时间。
- **写入先记意图**：所有实际改硬件输出的写工具先追加 `tool_intent`，执行后追加 `tool_result`，共享 `call_id`；intent 写不进日志就不会执行写操作（`journal_unavailable`）。若操作后结果日志写入失败，保留真实硬件结果并在返回中加 `journal_warning`，不会谎称日志已完整。
- **读取/自由记录**：新增 `read_journal(limit, before_event_id, device_id, include_results)`，按追加顺序返回最近事件并支持向前翻页；新增 `append_journal_note(text, tags, device_id)` 让智能体自由记录计划、观察、文献信息等，不访问硬件。MCP 不规定智能体/科研人员怎样做自己的实验记录本，只提供可读的真实交互底账。
- **时间语义**：`ts_utc` UTC RFC3339、`ts_unix_ns` 纳秒整数；`session_elapsed_ms`/`duration_ms` 用单调时钟，不受墙钟调整影响；`event_id` 时间前缀可引用，读取顺序为 JSONL 追加顺序；`started_at_utc`/`finished_at_utc`/`sent_at_utc`/`echo_at_utc`/`observed_at_utc`/`attempted_at_utc` 明确是 MCP 主机观测/发送时间，不是硬件时钟；不假装同时启动。
- **边界**：日志只覆盖 MCP 调用与该 MCP 的 agent 备注，看不到中控/其他软件的状态改变；不是认证 ELN/GLP，没有签名/审批/防篡改；无自动清理/保留策略。`append_journal_note` 的备注是自述，不是已验证设备事实。卸载/清理 `~/.lf24-mcp` 前必须备份 `journal`。
- **更正**：工程师澄清参考 README 中“复位清零/所有数值归零”为不准确信息，实际为物理复位按钮；移除 HARDWARE/instructions 中 v0.4.4 添加的“复位后可能归零”警告。按用户决定，本版不设计/不实现 MCP、APP、中控屏同时使用时的仲裁器；文档改为明确“不支持与其它软件并发访问同一设备”。
- 新增 `journal.py`、`tests/test_journal.py` 与 MCP 日志集成测试；当前 96 项测试通过。通道映射、工具参数与硬件控制行为未改（仅新增日志与返回中的时间戳字段）。

## v0.4.4

按设备负责人确认，统一文档与运行时说明中的功率、冷却、写入顺序和异常边界；不改变通道映射与硬件控制逻辑。

- **统一写入顺序**：所有组合写入（`set_channel`、`apply_all` 以及整块双系统）统一为“先磁搅设置并确认，后灯光设置并确认”。删除此前“灯灭必须先于搅拌”的特殊规则；产品认为该先后没有安全差别，关键是串口命令串行、不互相挤占。分步调用也沿用同一顺序。
- **区分电功率与光功率**：当前提供给智能体的可能只有电功率（如5W/5000mW级，实际以客户BOM为准）；不得当作光功率、辐照度或校准值，不得把电功率换算成光功率。“一半亮度”默认按“最大电功率/驱动档位的一半≈128/255”理解并回显，但明确是口语假设、不写死；有客户 BOM/标定则按该台配置。
- **客户定制 BOM**：说明波长、实际波长分布、电参数和光学校准应按客户所订购仪器的 BOM/配置提供给智能体；未提供或缺失时标未知，不套用其他客户或“白光/5000mW”的猜测。
- **外接水冷不在 MCP 控制范围**：高功率档可能需要外接冷水机；MCP 不能控制或读取流量/温度，也不能替操作者确认水冷就绪。写入前必须由操作者按该设备 BOM 确认冷却条件。
- **异常与共存说明**：补入 MCP 文件锁只协调 MCP 进程，不防厂商软件/串口助手/触摸中控；v0.5.0 已修正此项措辞，并撤回后来被工程师澄清为不实的复位清零说法。
- 运行时 `instructions`、`get_device_guide` 与 AGENTS/AGENT_WORKFLOW/HARDWARE/PHYSICAL_LAYOUT/INSTALL 同步以上口径。

## v0.4.3

物理灯眼布局与自然语言定位文档，不改通道映射代码和硬件行为。

- 新增 [PHYSICAL_LAYOUT.md](PHYSICAL_LAYOUT.md)：按用户确认的实体布局，2 个 Block 排×每排3个 Block；后排（第一排）左起 Block1–3，前排（第二排）左起 Block4–6；每个 Block 四眼 2×2，左上CH1、右上CH2、左下CH3、右下CH4。24 个眼形成4个物理眼排×6列。
- 纠正旧示例口径：**“第一排第五个眼”＝Block3/CH1，不是 Block2/CH1**；第一眼排只有6个眼，不能把四个通道误当成横排一行。
- 明确“眼排”与“Block排”区别、整块 Block 的 `channel="all"` 用法、整排/整机范围、`set_channel` 只做单眼、不能用 `apply_all` 只改一排。所有写入前回显物理位置和标准 Block/CH。
- 补充自然语言数值建议：1500转直接作为 rpm；“一半亮度”按原始档位约128/255并说明不是实测光强一半；0/255分别关/满档，不能量化的说法应询问。
- 仅文档和版本号变更；`src/lf24_mcp` 的通道换算、工具 schema 与硬件逻辑未改。

## v0.4.2

新增智能体科研工作流与声明边界，不改变硬件控制行为。

- 新增 [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md)：把文献条件转成 LF24 工具调用时，先核验来源/DOI/PMID、提取条件并保留出处；对每个条件分为“可直接控制并回读”“只能近似设定”“接口未提供/未验证”；在写入前展示映射和不确定性，由用户明确选择机械子集、近似灯光或只读对照。
- 明确不可把机械条件子集或原始灯光寄存器设定称为论文完整复刻；当前是“文献辅助规划→物理边界判断→人工确认→受控执行”，不是无人自主科学发现/完整干湿优化闭环。论文检索、DOI核验、规划本身属于外部智能体，不是 MCP 服务器。
- 补齐关闭灯光的执行顺序：若方案要求灯灭，先用 `get_lights` 查当前寄存器，再用 `set_lights(..., value=0)` 并确认回读后再启动磁搅；不要用先磁搅后灯光的 `set_channel`/`apply_all` 去处理“当前灯可能亮着且必须先关灯”的方案。
- MCP 初始化 `instructions`、`get_device_guide`、AGENTS/HARDWARE/INSTALL 都加入该工作计划和表述边界；记录未来方向（审计日志、实验清单、定时、结果反馈）为未实现路线，不当作现有能力。

## v0.4.1

文档一致性修正版，无硬件行为变化。

- INSTALL 中遗留的“列出设备/list_devices”提示统一改为 `scan_ports` 自动扫描识别与 `LF24-COM3` 绑定流程。
- HARDWARE 补充 `scan_ports` 返回字段、`light_only_candidate`、`get_stirrer/get_lights` 的 partial/failed 语义，并修正串口句柄生命周期描述：单次读写事务使用一个句柄，`set_channel/apply_all` 的磁搅和灯光阶段各自开关一次、仍按同一调用顺序执行。
- AGENTS 明确自动绑定会移除同端口或同 USB 指纹的旧绑定，并写入新的按端口名 ID 与指纹；同 COM 换机会重新绑定该端口名。

## v0.4.0

整合工程师最新 [DominicQin/LF24-MCP](https://github.com/DominicQin/LF24-MCP) 的硬件事实与工具习惯，同时保留我们的严格校验、显式设备身份和失败可见。

- **物理模型**：每个 Block = 1 块磁搅板 + 1 块光源板，两种板都4通道；对外通道统一为 CH1–CH4。磁搅输入 `channel=1..4`（或 `all`），底层 CJ 帧自动换成 CH0–CH3；灯光输入字符串 `"CH1".."CH4"`（或 `"all"`）。输出 stirrer 的 `channel` 统一 `"CH1".."CH4"`。
- **磁搅量程**：0 停机，运行 **200–3000 RPM**，1–199 拒绝（替换 v0.3.x 的150下限）。
- **节拍**：相邻串口指令至少间隔200ms，传输层对 SET/REQ/Modbus读写统一等待。
- **多设备软件识别**：`scan_ports(probe=true)` 扫描全部串口，只发只读 REQ/Modbus0x03；只有严格合法磁搅 RES 才算 LF24，通用 Modbus 响应仅作候选不自动绑定。识别成功后按端口名自动绑定：`COM3 → LF24-COM3`，`/dev/ttyUSB0 → LF24-ttyUSB0`；重复扫描复用，旧手动绑定同端口/同指纹可迁移。`probe=false`只列端口不发帧。没有全局 select_port，所有工具仍需显式 device_id。
- **工具名方案A**：新增/对齐 `get_device_guide`、`scan_ports`、`get_status`、`get_stirrer`、`set_stirrer`、`get_lights`、`set_lights`（slave参数）、`set_channel`、`apply_all`；保留我们的 `list_devices/bind_device/unbind_device` 及 v0.3 兼容别名。
- **组合写入**：`set_channel`/`apply_all` 分阶段：磁搅目标先全部确认，成功才写灯；磁搅失败完全不碰灯。后一步灯失败返回 isError=true 并保留已生效的磁搅，不回滚、不假称整机成功。
- **灯光说明**：每路额定最大约5000mW、255满功率设定；线性每级约19.6mW只是估算，不是光功率计测量。
- 测试更新到90项（工作树源码，fake serial），新增扫描识别/仅Modbus不自绑、COM-ID生成、迁移旧绑定、200ms节拍、公共通道映射、get_status、set_channel/apply_all分阶段成功与失败等。

## v0.3.2

按设备工程师提供的 `serial_ctl.py`、`lf24_light.py` 与 `lf24-mcp` 参考实现补齐真实协议：

- 磁搅 ASCII `SET`/`REQ` 线上帧统一追加 **CRLF**（`...:E8\r\n`）；回读允许 `AT32F421 ... System Ready!` 等启动杂讯在有效 RES 前，但帧内仍严格校验板号、四通道完整性和字段。
- 灯光新增 Modbus **0x03 读保持寄存器**（`read_lights`）并放开单路灯光 `set_lights(device_id, block, channel, value)`：`CH1..CH4` 单路、`channel="all"` 整板同值、`block="all"` 跨板/整机。`set_block_light` 保留为整板便捷别名。
- 灯光写入在每次 `0x06` 精确回显后，自动用 `0x03` 回读受影响灯寄存器；仅全部匹配才 `status="register_values_verified"`，回显成功但回读不等/失败均 `isError=true`。`optical_output_verified` 始终 false。
- 磁搅与灯光共用同一个绑定串口；改为**每次工具调用打开串口、事务结束即关闭**，空闲 MCP 不再长期占用 COM3；调用期间保持线程锁/跨进程文件/绑定锁。默认超时与工程师参考一致：ASCII 1.5s、Modbus 0.8s、SET 后回读等待 0.25s。
- 磁搅量程仍按设备负责人确认：`0` 或 `150–3000 RPM`；不采用工程师参考 server 中宽松的 `10000`。灯光范围 0–255、从站映射 1..6、四寄存器 `0x0060..0x0063` 保持不变。
- 测试更新为工作树 69 项（含 CRLF 字节、启动杂讯、0x03 校验、单路/整板/整机灯光写入与回读不符、每次调用开关串口等）。

## v0.3.1

- 磁搅规则按设备确认：`rpm=0` 为停机，运行范围 **150–3000 RPM**（含端点），1–149 不接受。支持已确认的全机广播 `7E:SET:CJ:all:all:{rpm}:E8`，并逐板回读。
- 灯光按设备确认：原始值 **0–255**；Block 1..6 依次对应 Modbus 从站 1..6；整 Block 调光对同一板的 `0x0060、0x0061、0x0062、0x0063` 四个寄存器写同一个值，每次写入均要求精确回显。
- 修正 USB 身份比较：绑定时缺失的 serial/location 不再当通配符；后续出现不同值或缺少稳定字段时要求重新确认绑定，避免替换设备被当作原设备。
- 绑定文件增加跨进程锁与每次操作前重读；绑定原子保存失败不污染内存；另一进程删除绑定后旧进程不能再操作。若串口由其它进程持有，解绑返回 `port_busy`，不会在可能仍有写入方时假称解绑成功。
- 跨线程关闭串口时正确释放文件锁。
- `set_stirring` 发送失败的结构统一包含 `ok=false`；参数 schema 校验错误现在也返回结构化 `error_code=invalid_request` 与 `ok=false`。
- 工具 annotations：仅 `list_devices`、`read_stirring` 为可安全重试的只读操作；两个写入工具及 bind/unbind 的 `idempotentHint=false`，避免客户端因标记自动重试写入。
- 测试改为显式加载工作树源码并补充回归用例；发布包包含离线测试。

## v0.3.0

首个真实硬件版本。采用 ASCII 磁搅 SET/REQ/RES 与 Modbus RTU 灯光写入；需要用户确认并绑定串口，磁搅 SET 无 ACK 时通过回读目标值确认，写入失败不自动重试。该版本已被 v0.3.1 取代。

## v0.2.0 — 模拟预览版（已归档）

只提供两台虚拟 LF24（SIM-A、SIM-B），不访问 USB 或串口，用于客户端接入体验。真实硬件请使用 v0.3.x。

## v0.1.0-rc.1 — 模拟预览版

首个模拟器原型，已由后续版本取代。
