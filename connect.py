"""Install the LF24 hardware MCP and optionally register it with a local client.

Installation and the offline self-check never open a serial port.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
BIN = ENV / ("Scripts" if os.name == "nt" else "bin")
EXE = str(BIN / ("lf24-mcp.exe" if os.name == "nt" else "lf24-mcp"))
PYTHON = str(BIN / ("python.exe" if os.name == "nt" else "python"))
NAME = "lf24"


def check(cmd, **kwargs):
    subprocess.run(cmd, cwd=ROOT, check=True, **kwargs)


def install():
    uv = shutil.which("uv")
    if uv:
        env = os.environ.copy()
        env.pop("VIRTUAL_ENV", None)
        env["UV_PROJECT_ENVIRONMENT"] = str(ENV)
        check([uv, "sync", "--locked", "--no-editable", "--python", sys.executable], env=env)
    else:
        if not Path(PYTHON).is_file():
            check([sys.executable, "-m", "venv", str(ENV)])
        check([PYTHON, "-m", "pip", "install", "--disable-pip-version-check", str(ROOT)])
    # Offline protocol self-check only. Never probes or writes a serial device here.
    check([EXE, "--self-test"])


def register(client):
    command = shutil.which(client)
    if not command:
        print(f"未找到 {client} 命令。已完成离线安装，可使用下方手动配置。")
        return False
    if client == "codex":
        existing = subprocess.run(
            [command, "mcp", "list", "--json"], check=True, capture_output=True, cwd=ROOT
        )
        servers = json.loads(existing.stdout)
        if not isinstance(servers, list):
            raise RuntimeError("无法检查 Codex 现有配置")
        if any(row.get("name") == NAME for row in servers):
            print("Codex 已有同名配置，保留原配置。请用 codex mcp get lf24 核对路径。")
            return True
        options = []
    else:
        exists = subprocess.run([command, "mcp", "get", NAME], cwd=ROOT, capture_output=True)
        if exists.returncode == 0:
            print("Claude Code 已有同名配置，保留原配置。请用 claude mcp get lf24 核对路径。")
            return True
        options = ["--transport", "stdio", "--scope", "user"]
    check([command, "mcp", "add", *options, NAME, "--", EXE])
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("target", nargs="?", choices=["codex", "claude", "both", "deepseek", "generic", "test"])
    target = ap.parse_args().target
    print("LF24 MCP 真机版 · 安装不会打开串口", ENV, flush=True)
    if not target:
        print("选择客户端注册；安装后由用户明确指定串口再绑定：")
        print("1  Codex     2  Claude Code     3  两者都注册")
        print("4  DeepSeek Harness 配置     5  通用配置     6  仅离线自检     0  退出")
        target = {"1": "codex", "2": "claude", "3": "both", "4": "deepseek", "5": "generic", "6": "test"}.get(
            input("> ").strip()
        )
        if not target:
            return
    install()
    if target == "test":
        return
    failed = False
    for name in ["codex", "claude"]:
        if target in (name, "both"):
            try:
                failed |= not register(name)
            except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
                print(f"{name} 注册未完成：{exc}", file=sys.stderr)
                failed = True
    if target in ("deepseek", "generic") or failed:
        print(f"MCP 服务名 {NAME}，本地 stdio。")
        print("命令", EXE)
        print("参数（无）")
        print("通用 mcpServers 配置（仅适用于接受这种格式的客户端）")
        print(json.dumps({"mcpServers": {NAME: {"command": EXE}}}, indent=2, ensure_ascii=False))
    print("请新开客户端会话，让智能体先调用 list_devices；只有用户确认串口后才 bind_device。")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    if sys.version_info < (3, 10):
        raise SystemExit("Python 3.10+ or uv required.")
    main()
