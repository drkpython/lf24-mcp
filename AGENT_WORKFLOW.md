# From literature to LF24: operating workflow and claim boundaries

This guide is for an LLM/agent that intends to turn a paper or an experimental goal into real LF24 operations. It is a usage doctrine, not a description of extra automation inside the MCP server.

For colloquial positions (“第一排第五个眼”, “整个 Block”, “左边那排”), first apply the user-confirmed physical layout in [PHYSICAL_LAYOUT.md](PHYSICAL_LAYOUT.md). Match the physical eye row and column to an exact `Block + CH`, distinguish a single eye from a whole Block/row/machine, and echo both descriptions before writing. Do not infer a row/column arrangement from Block numbers alone and never invent CH5.

> **现场口诀——先停、先问、先让用户选：** 遇到串板、乱码、CRC 错误或部分读数时，先说明这可能是同一通讯链路还有其他轮询者，首要怀疑 LF24 主机盒触摸屏上位机的 **GetRPM**；先问用户它是否开启，不要先认定硬件坏了。用户没有明确同意停用 GetRPM 时，不要用 MCP 写入与其竞争；用户同意交给 MCP 时，由用户先暂停/关闭 GetRPM 及其他串口轮询程序，再做只读完整复查。MCP 不自动操作触摸屏、不重置驱动、不自动重发写入。详见 H 节和 [HARDWARE.md](HARDWARE.md) 的现场必读。

## 1. Who does what

**Implemented and enforced by the LF24 MCP server**

- Exposes the LF24 capabilities as typed tools; every hardware operation requires an explicit `device_id`.
- Discovers ports with read-only probes and auto-binds strictly identified devices as `LF24-<port-name>`.
- Validates ranges: stirrer RPM `0` or `200..3000`; light raw value `0..255`.
- Writes real ASCII stirrer frames / Modbus light registers over the bound serial port.
- Reads targets and actual RPM back after stirrer SET; reads light registers back after light writes.
- Enforces a 200 ms minimum gap between serial commands within one MCP process and per-call port exclusion across MCP processes (not a cross-software arbiter).
- Returns structured success, partial, mismatch, timeout and outcome-unknown states with MCP `isError=true` when not confirmed.
- Auto-appends durable local JSONL journal events for validated MCP calls and supports agent free-text notes via `read_journal`/`append_journal_note`; write tools record intent before sending.
- Runs one non-blocking GitHub Releases version check at server startup (2.5 s timeout, failures silent) and may attach a once-per-session update notice to a successful tool response; `get_version_info` exposes cached status. This is software metadata only.

**Must be done by the agent, not assumed to be inside the MCP server**

- Searching/reading the paper, validating its DOI/PMID/version and extracting conditions with provenance.
- Judging whether a paper condition is present, ambiguous, or absent from the device capabilities.
- Converting a scientific goal into a proposed tool plan and explaining approximations.
- Asking the user to choose when a physical requirement is unsupported, ambiguous or risky.
- Reporting only what the tools actually confirmed; interpreting experimental results is outside this server.

**Not implemented by this repository**

- Literature retrieval, DOI validation, paper summarisation, scientific planning or autonomous hypothesis generation.
- Photometric measurement, wavelength/spectrum sensing, optical uniformity or optical-power/irradiance calibration. Only electrical power data may be supplied; electrical power and optical power are different quantities.
- External chiller/coolant control or flow/temperature interlock. High-power configurations may require external water cooling; the MCP cannot verify it. Timed start/stop, temperature/pH/atmosphere control, sample analysis or feedback-driven optimisation are also not implemented.
- A certified ELN/GLP system with signatures, approval workflow, provenance attestation or external-state capture. The raw local journal records actual MCP interactions and free-text notes (see G below) but is not a validated compliance record.
- Unattended end-to-end scientific discovery. Current operation is agent-assisted, human-confirmed execution of the capabilities exposed by the tools.

## 2. Evidence-first workflow

### A. Confirm the source before trusting its numbers

- Resolve the paper from a stable source; check that DOI, PMID, title/authors/year refer to the same article. If the user supplies inconsistent identifiers, report the conflict and use a verified record or ask which record is intended.
- Do not claim the paper was fully read if the relevant section could not be retrieved. Distinguish "not stated in retrieved text" from "the experiment did not use it".
- Quote or point to the exact experimental section/table for each operational value you intend to map. Keep units and whether a value is target, measured, nominal or calculated.

### B. Extract a condition table before calling any write tool

Record at least:

| Dimension | What to capture from the paper |
|---|---|
| Stirring | setpoint and unit, whether each channel/position differs, ramp/steady state if stated |
| Light | per-channel on/off, wavelength/spectrum, irradiance or power and its measurement basis, any time profile |
| Vessel/channel mapping | which paper reactor corresponds to which LF24 Block/public channel; do not silently assume equal numbering |
| Duration and sampling | when to start/stop and when to take samples; not currently automated by this MCP |
| Other environment | temperature, pH, atmosphere, volume, catalyst and anything outside LF24 tool capabilities |

### C. Compare against what LF24 MCP can actually control

| Paper condition | What the current interface can say | Safe wording |
|---|---|---|
| Stirring setpoint | `set_stirrer(device_id, block, channel=1..4/"all", rpm)` accepts `0` or `200..3000`; `get_stirrer` returns target and actual RPM, with public channels CH1–CH4 mapped from hardware CJ CH0–CH3 | "Set target RPM and read back target/actual" — not "motor has reached steady state" unless repeated readings show it |
| Light channel level | Each light slave has CH1–CH4 registers 0–255; `get_lights` reads current settings, `set_lights` writes and reads back | "Set raw brightness register to N and read it back" — register value is not a measured optical power |
| Wavelength / spectrum | The MCP itself exposes no wavelength/spectrum parameter or readback. For an agent-enabled order, use the customer-specific BOM/configuration profile supplied for that exact instrument (theoretical electrical data, wavelength table, actual wavelength distribution per Block). If no profile is loaded or a value is missing, report unknown; do not infer it from "white", raw brightness, electrical rating or another customer's configuration | "Configured wavelength per customer BOM = ..." only from that profile; otherwise "not known from the MCP interface, needs customer-specific BOM/engineer confirmation" |
| Electrical power / irradiance / optical uniformity | The supplied rating may be **electrical power** only (for example max electrical power per source), not optical power or irradiance. Do not equate electrical power with optical power or convert it to mW/cm². If the customer BOM gives optical/irradiance calibration, use those values and their stated vessel/height conditions; otherwise optical output is unknown and unverified | "Set raw level / electrical drive fraction approximately; optical power and irradiance are not measured or verified" |
| Timing / repeated dosing / automated stop | No timer, profile or closed-loop schedule tool exists. Normal `set_stirrer(..., rpm=0)` or `set_lights(..., value=0)` are manual writes | "Not automated by this MCP"; never promise a future automatic stop that was not scheduled |
| Temperature, pH, atmosphere, sampling, external cooling | Not exposed or controlled by these tools. High-power configurations may require an external chiller; the MCP cannot verify coolant flow/temperature. The operator must confirm cooling readiness before high brightness or long runs according to the customer BOM | "Outside LF24 MCP; operator must verify separately" |

### D. Classify each dimension explicitly

For every condition, label it as one of:

1. **Directly controllable and read back** — for example RPM target after a successful stirrer readback, or raw light register setting after 0x03 readback.
2. **Set as an approximation** — for example a raw brightness number proposed for a paper's light power, without wavelength or calibrated irradiance equivalence. Say what is unknown.
3. **Not available / not verified** — for example paper wavelength/spectrum, absolute irradiance, timed dosing, reaction outcome. Say so before any write.

Aim to answer "which parts of the paper can this instrument actually reproduce?" Do not compress unknowns into a success claim.

### E. Present a read-only plan and ask the user to choose

Before the first write, show:

- `device_id` and physical port, plus the paper-to-channel mapping you propose.
- Exact blocks/channels/value to set, what each is based on, and which conditions cannot be mapped.
- Any current state needed to interpret the plan (for example whether lights are on).
- At least these distinct choices when optical conditions do not match:
  1. **Mechanical-only subset:** set the matched stirring channels; if the plan also requires lights off, read the current light registers, set the intended channels to `0` and confirm readback. Use the one common order: stirring first, lights after (the product does not require lights-off before stirring). `set_stirrer` alone never changes lights and does not guarantee existing lights are off. If only some channels should change, do not touch the others.
  2. **Approximate light setting:** use a user-provided raw value 0..255, clearly labelled as not matching the paper's wavelength/irradiance.
  3. **No hardware write:** provide comparison/plan only.

Do not start the reaction from a general "reproduce this paper" instruction if the paper has unknown or incompatible optical requirements. Ask the user which option they authorize. Do not imply that option 1 reproduced the paper's photocatalysis: it is a mechanical condition subset only.

### F. Execute only the confirmed choice, then report facts

- Use canonical tools and pass the confirmed `device_id` on every call.
- Prefer `set_channel` when the user authorized the same-numbered stirrer and light channel together: it sets/confirms stirring first and only then sets/reads the light.
- Use `apply_all` only if the user explicitly authorized all stirring channels AND all lights; it is sequential, not atomic. If stirring fails, lights are not touched; if light phase fails after stirring is confirmed, the stirring change remains and the overall result is `isError=true`.
- Use one ordering everywhere: set and confirm stirrers first, then set and confirm lights. This matches `set_channel`/`apply_all`; for a separate mechanical-only + lights-off plan, do `set_stirrer` then `set_lights(0)` as well (the product treats lights-off/stirring order as not safety-significant). Do not let the two calls overlap; the server serializes any calls on one device. Report the actual order and any partial failure.
- Inspect returned status fields. Magnet: `target_verified=true` and `isError=false` for target confirmation; actual speed is `actual_rpm`/`actual_at_target_now`, not guaranteed settled. Lights: only `status="register_values_verified"` is success; `optical_output_verified` is always false.
- On `isError=true`, do not continue dependent steps or automatically resend. Report the completed/partial/unknown portion with the returned error codes and evidence. A transport timeout can leave hardware state unknown.

### G. Keep a real lab record in the journal

- The MCP server automatically appends actual MCP calls to its local JSONL journal (default `<state_dir>/journal/YYYYMMDD.jsonl`): UTC timestamps, session elapsed time, tool, arguments, result/isError, duration, and per-action timestamps where returned. For hardware writes, a `tool_intent` event is written before sending; the matching `tool_result` uses the same `call_id`. If the intent cannot be written, the write is refused. This is the raw record of what the agent actually did, not what it remembers doing.
- On starting a session or after losing context, call `read_journal(limit=..., device_id=...)` to recover actual recent operations and notes. Page older with `next_before_event_id`. You may use any notebook structure you like; the MCP does not dictate one.
- Use `append_journal_note(text, tags?, device_id?)` for your own free-text observations, plans, citations, assumptions, sample labels, or conclusions. It never touches hardware. Clearly distinguish your note from a tool-observed fact.
- Time: quote `ts_utc` in UTC (or convert for display with an explicit zone); use `duration_ms`/`session_elapsed_ms` for elapsed intervals, not subtraction of wall-clock strings. For sequential `set_lights`/`apply_all`, cite the per-write `sent_at_utc`/`echo_at_utc`/`observed_at_utc` fields if you need to explain staggered actuator start times. Do not claim simultaneous starts if the timestamps show a stagger.
- The journal sees only this MCP process's calls and notes. It is not a certified ELN/GLP record and cannot observe changes made by an on-device HMI, another program, or the physical world. Notes are self-declared, not verified. A researcher-facing record should state its source (MCP event, agent note, or external measurement).

### H. 触摸屏 GetRPM / 串口争用：先停、先问、先让用户选

- **看到串板、非 ASCII/乱码、CRC/校验错误、缺帧/部分 Block 读取失败，或同一 `get_status` 有的 Block 正常、有的失败：** 先向用户说明这可能是同一通讯链路上还有其他轮询者，首要怀疑 LF24 主机盒触摸屏上位机的 **GetRPM**。不要先认定仪器/线缆/MCP 损坏，也不要把乱码当 100% 确诊（连接、干扰、端口/驱动、波特率、无线/LoRa 也可能造成）。
- **完全无回包：** 先请用户检查连接、电源、端口/驱动、波特率和 LoRa/无线链路，不要一律归因于 GetRPM。
- **先停写、先问用户：** 询问触摸屏 GetRPM 是否开启，以及用户要保留上位机 GetRPM 还是暂时把控制交给 MCP。用户没有明确同意暂停/关闭 GetRPM 前，**不要以 MCP 写入与其竞争**；用户要保留 GetRPM 时，只说明 MCP 不能与其并发控制。
- **用户同意交给 MCP：** 请用户自己暂停/关闭 GetRPM 以及触摸中控、串口调试助手等其他轮询程序；然后才能用 `get_status`/`get_stirrer`/`get_lights` 做只读完整复查。MCP 不需要、也不可自动操作触摸屏、改设置、禁用 DSH 插件、重置串口驱动、拔插设备或反复重试来抢通道。
- **只有干净、完整、合法的回读才继续：** 区分已完成/部分完成/结果未知；未确认的回读或写入不得报成功。遇到写入结果未知：**禁止自动重发 SET**，不能宣称全机关停成功。
- **没有已验证的全局急停：** 串口重置、关闭软件、卸载或禁用插件都不会代替停机；`rpm=0` 只是对指定磁搅通道的正常写入，需回读确认。
- **瞬时目标回读不一致且回包合法**（没有串板/乱码/CRC 错误）：可能是回读延迟或 PID 调节，不是串口占用乱码。等待后用 `get_stirrer` 只读复查；不要盲目重发 SET，也不要改 PID、超时或重试策略。
- 机器的错误结果带 `hint`/`next_step`，`get_device_guide().getrpm_contention` 和 [HARDWARE.md](HARDWARE.md) 的“现场必读”有完整用户话术、排障表和恢复顺序。不得把这页内容解释为“MCP 能检测/关闭 GetRPM”。

### I. 版本更新提示：只告知，不自动做任何事

- 服务端启动时在后台做一次 GitHub Releases API 查询（超时 2.5 秒）；失败/离线静默，不影响启动和当前实验。`get_version_info` 可随时只读查询 `current_version`、`latest_version`、`update_available`、`check_status`、`checked_at`、`update_message`；`automatic_update` 始终为 false。
- 如果已知新版本，本次服务会话中最多一次成功工具响应会附带 `update_available`、`latest_version`、`current_version`、`update_message`。提示是信息，不是命令：不要因此停止/重试写入、改变回读确认、改变 GetRPM 规则或打断实验。
- 若要告知用户，可说：“检测到 LF24 MCP 新版本 x.y.z，当前版本 v0.7.0。可在方便时重新运行安装指令并重启客户端；不会自动更新，也不影响当前实验。”
- 不要自动下载、安装、替换、重启，也不要因为看到更新而改变任何硬件目标或重新执行实验步骤。只有用户明确要在方便时更新时，才给出 `INSTALL.md#更新与版本检查` 的安装命令。网络失败不是错误，也不要报告为故障。

## 3. Reporting boundary: what you may say

**Accurate:** "The agent identified the paper's conflicting identifiers, extracted the stated stirring conditions, mapped the supported subset to LF24's four public channels, flagged that wavelength/irradiance could not be matched by the available light controls, presented options, and after user confirmation set and read back the mechanical targets."

**Not justified without separate evidence:**

- "The paper experiment was fully reproduced" when wavelength/spectrum, irradiance, timing or other conditions were not matched or measured.
- "Fully autonomous/unattended closed loop" when a human chose the option or when there is no result feedback/adaptive next round. The current path is **literature-assisted planning → physical constraint check → human confirmation → controlled execution**. It is not an autonomous scientist and not a verified dry-wet optimisation loop.
- "Brightness 255 means the paper received exactly 5000 mW" or "50% brightness means half the optical power" — the supplied rating may be electrical power only; it is not a measured optical output, irradiance or calibrated linear scale. A percentage/“一半” can be treated as an approximate electrical-drive/raw-setting fraction for conversation, but label it as an assumption and check the customer BOM rather than hard-coding a physical equivalence.
- "Reaction succeeded/performance improved" from host setpoints alone. MCP returns control settings, not chemical results.
- "The journal is a complete/certified lab record" — it logs actual MCP calls and self-declared notes locally; it is not a signed ELN/GLP system and cannot see changes outside this MCP process.
- "All agents were tested" unless that actual client session was run. The protocol is MCP stdio and has compatibility checks; report only tested clients/versions as tested.
- "The device identifies its own serial number/spectrum/temperature" — no such readback is exposed here. Identity is software bound to port/USB descriptors.

## 4. Useful next capabilities (not implemented yet)

These are legitimate future directions if the project grows from controlled execution to a reproducible autonomous workflow; they are roadmap, not current claims:

1. **Structured experiment manifest** — source identifiers, extracted conditions with provenance/citations, device-to-paper channel map, chosen option, requested values, readbacks, operator and timestamps. The raw journal is implemented; an enforced experiment schema is not.
2. **Certified ELN/GLP export/signing** — the raw local journal is implemented; signing, approval, retention policy, customer BOM provenance attestation and external-HMI state capture are not.
3. **Capability manifest with explicit unknowns** — per-device firmware, wavelength/spectrum, calibrated optical ranges, allowed timing, identity readback; never inferred from marketing names.
4. **Timing/profile execution** — only after hardware and emergency-stop behavior are validated and explicitly exposed.
5. **Result feedback and next-round planning** — requires external analytical data ingestion and validation; not part of the current control protocol.
6. **Multi-experiment scheduling** — requires a durable queue/ownership model beyond the current per-call port lock.

Write these in a roadmap or design document and label them as unimplemented. Do not put them in tool descriptions as if available, and do not let an LLM promise them to a user.
