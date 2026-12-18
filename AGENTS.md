# LF24 MCP — instructions for coding and operating agents

This repository controls a **real LF24 parallel photochemical reactor** over USB-CH340 serial. It is not a simulator. Read [HARDWARE.md](HARDWARE.md) before changing wire formats, device state, or safety behavior. Read [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md) before turning a paper or experimental goal into tool calls; that file defines evidence, human-confirmation and claim boundaries. Read [PHYSICAL_LAYOUT.md](PHYSICAL_LAYOUT.md) before resolving any colloquial “row / eye / left / whole block” location into Block/CH.

## Hardware and public interface facts you must preserve

- One LF24 has 6 Blocks. Each Block has one magnetic-stirrer board and one light control board. Both have 4 channels, publicly named CH1..CH4. Blocks map to light Modbus slaves 1..6.
- Physical layout (operator-facing front): two Block rows of three Blocks. Rear row left-to-right is Block1,2,3; front row left-to-right is Block4,5,6. Inside each Block the four eyes are 2×2: top-left=CH1, top-right=CH2, bottom-left=CH3, bottom-right=CH4. Thus the 24 eyes form four physical eye rows of six columns; do not assume four channels of one Block are a horizontal row. “First eye row, 5th eye” = Block3/CH1, not Block2/CH1. There is no CH5. See PHYSICAL_LAYOUT.md for the full table and safe natural-language parsing.
- A whole Block means CH1–CH4 together: `set_stirrer(block=N, channel="all", rpm=...)` for its four stirrers or `set_lights(slave=N, channel="all", value=...)` for its four lights. `set_channel` is only one Block+one CH. There is no single whole-block two-subsystem call; use the two explicit calls in order and report both results. There is no Block-list parameter for a subset row: never use `apply_all` to mean “just the first block row”. Resolve ambiguous “第N排” (eye row vs Block row) before writing; for a lights-off whole-block plan verify lights are 0 before starting stirrers.
- Magnetic CJ frames on the wire use hardware CH0..CH3. Public stirrer channel is numeric 1..4 (or "all"); CH1 maps to hardware CH0, ..., CH4 maps hardware CH3. Public reply labels/output must be CH1..CH4. Light channel inputs are strings "CH1".."CH4" (or "all").
- Stirrer RPM: 0 (stop) or 200..3000 inclusive; 1..199 and >3000 are invalid. Light raw value: 0..255; 0 off, 255 maximum setting (~5000 mW per source, approximate linear context only, not calibrated measurement).
- Stirrer ASCII frames must end with CRLF on the wire (`...:E8\r\n`). SET has no ACK. The receive path tolerates boot text before a genuine `7E:RES:...:E8`; the frame itself still requires matching requested board and each CH0..CH3 exactly once (order independent). `block=all, ch=all` is supported.
- Stirrer and lights share one serial port. At least 200 ms between consecutive serial commands; transport enforces pacing. Open the port for each tool call and close when that call finishes; never hold it while idle.
- `command_sent` only means bytes were written. `target_verified` requires complete target readback. `actual_at_target_now` is only an instantaneous actual==target check, not mechanical settling.
- Lights: Modbus 0x03 reads four registers; 0x06 writes one register with exact echo. After writes, read affected registers with 0x03 and require values equal request before success. Register readback is not photometric measurement; `optical_output_verified` stays false.
- `scan_ports` defaults to scanning all serial ports using only read-only probes and auto-binds strictly identified LF24 as `LF24-<port-name>` (`COM3 -> LF24-COM3`, `/dev/ttyUSB0 -> LF24-ttyUSB0`). Only a strict stirrer reply identifies LF24; a generic Modbus response alone is not enough. Auto-binding removes an existing binding for the same port or USB fingerprint before adding the port-named ID, so an old v0.3 binding such as LF24-1 migrates; a different unit on the same COM is re-bound to the same port-named ID with its new fingerprint. `probe=false` sends nothing. There is no global select_port.
- Every hardware tool must require an explicit `device_id`; never silently pick a "current" device. Canonical tool names follow the engineer's naming: get_device_guide, scan_ports, get_status, get_stirrer, set_stirrer, get_lights, set_lights, set_channel, apply_all, plus our explicit binding management and v0.3 aliases.
- Never retry a write whose outcome is unknown. Propagate `isError=true` for failed/partial/unconfirmed operations. Tools are not atomic transactions across phases: stirrer first and lights only if stirrer confirmed; never rollback silently or claim full success after partial failure.
- The MCP server does not read papers, validate DOI/PMID or plan experiments; those are external agent responsibilities. Never equate a setpoint/register readback with full literature replication. Wavelength/spectrum, calibrated irradiance, timed profiles, temperature/pH and reaction results are not exposed here. Classify supported vs approximate vs unavailable, obtain explicit user choice, and never claim an autonomous/full dry-wet discovery loop from partial control. For a lights-off plan, verify intended light registers are 0 before starting stirrers; `set_channel`/`apply_all` start stirrers before writing lights.
- `rpm=0` stops targeted stirrers; light value 0 turns targeted lights off. No separate verified global emergency-stop/reset command. Unbind/uninstall/close does not stop the instrument.
- Tool annotations must not mark writes/bind/unbind as idempotent. Only read operations can be safely retried.

## Development

```sh
uv sync --locked --no-editable
python -m unittest discover -s tests -t . -v
python -m lf24_mcp --self-test
```

The test suite uses fake serial transports and isolated state directories; it never opens a real COM port. `--self-test` checks wire formats only. Real serial behavior requires controlled validation on the actual instrument; never add an automatic test that transmits to an arbitrary real serial port. Keep MCP `instructions` in `src/lf24_mcp/server.py`, tool descriptions, [README.md](README.md), and [HARDWARE.md](HARDWARE.md) consistent.
