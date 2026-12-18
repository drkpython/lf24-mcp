# LF24 MCP — instructions for coding and operating agents

This repository controls a **real LF24 laboratory instrument** over USB-CH340 serial. It is not a simulator. Read [HARDWARE.md](HARDWARE.md) before changing wire formats, device state, or safety behavior.

## Hardware facts you must preserve

- One LF24 has six physical control boards called Blocks, `"1"` through `"6"`. Each Block has four magnetic-stirring channels `CH0`–`CH3`: 24 positions total.
- Magnetic stirring and lighting are different protocols. Stirring uses ASCII `SET`/`REQ`/`RES` frames at 115200 8N1. **SET has no ACK.**
- Stirring RPM is `0` (stop) or `150..3000` inclusive; `1..149` is invalid. `block=all, ch=all` is the confirmed frame `7E:SET:CJ:all:all:{rpm}:E8`.
- `command_sent` only means bytes were written. `target_verified` requires a complete, strict, matching-board readback. `actual_at_target_now` is an instantaneous readback comparison, not proof of mechanical settling.
- Lighting is **whole Block only**. Never add a per-channel lighting tool. Confirmed: Blocks 1..6 map to Modbus slaves 1..6, raw value `0..255`, and a whole-block setting writes the same value to registers `0x0060..0x0063`. A Modbus `0x06` echo confirms a register write, not actual optical output.
- Only operate a user-confirmed, bound USB port. A WCH/CH340 VID is a discovery hint, never instrument identity. Never auto-bind or guess a port.
- Never retry a write whose outcome is unknown. Re-read state instead. Do not claim success from the existence of an error dict; propagate `isError=true` for any failed or unconfirmed operation.
- `REQ` is per board; all-device reads are six explicit REQs.
- `rpm=0` is the normal stop setting for targeted stirring channels. There is no separate verified global emergency-stop command. Unbinding/closing the port does not stop the instrument.
- Tool annotations must not mark writes/bind/unbind as idempotent: clients could then auto-retry an outcome-unknown write.

## Development

```sh
uv sync --locked --no-editable
python -m unittest discover -s tests -t . -v
python -m lf24_mcp --self-test
```

The test suite uses fake serial transports and isolated state directories. It never opens a real COM port. `--self-test` checks wire formats only. Real serial behavior requires controlled validation on the actual instrument; do not add a test that transmits to an arbitrary serial port.

Keep MCP `instructions` in `src/lf24_mcp/server.py`, tool descriptions, [README.md](README.md), and [HARDWARE.md](HARDWARE.md) consistent.
