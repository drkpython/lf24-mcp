"""Install and check the software-only demo, then register only selected clients."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv-lf24-demo"
BIN = ENV / ("Scripts" if os.name == "nt" else "bin")
EXE = str(BIN / ("lf24-demo.exe" if os.name == "nt" else "lf24-demo"))
PYTHON = str(BIN / ("python.exe" if os.name == "nt" else "python"))
NAME = "lf24_demo"
ARGS = ["--shared-demo"]


def check(cmd, **kwargs):
    subprocess.run(cmd, cwd=ROOT, check=True, **kwargs)


def install():
    if ENV.is_symlink() or (ENV.exists() and not (ENV / "pyvenv.cfg").is_file()):
        raise SystemExit("请使用独立的解压目录，当前安装路径已被占用。")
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
    check([EXE, "--self-test"])


def register(client):
    command = shutil.which(client)
    if not command:
        print(f"未找到 {client} 命令。已完成模拟器自检，可使用下方通用配置。")
        return False
    if client == "codex":
        existing = subprocess.run([command,"mcp","list","--json"], check=True,
                                  capture_output=True, cwd=ROOT)
        servers = json.loads(existing.stdout)
        if not isinstance(servers, list):
            raise RuntimeError("无法检查 Codex 现有配置")
        if any(row.get("name") == NAME for row in servers):
            print("Codex 已有同名配置，保留原配置。请用 codex mcp get lf24_demo 核对路径。")
            return True
        options = []
    else:
        exists = subprocess.run([command, "mcp", "get", NAME], cwd=ROOT, capture_output=True)
        if exists.returncode == 0:
            print("Claude Code 已有同名配置，保留原配置。请用 claude mcp get lf24_demo 核对路径。")
            return True
        options = ["--transport", "stdio", "--scope", "user"]
    check([command, "mcp", "add", *options, NAME, "--", EXE, *ARGS])
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("target", nargs="?", choices=["codex","claude","both","deepseek","generic","test"])
    target = ap.parse_args().target
    print("LF24 模拟版 · 仅使用虚拟设备。安装目录为", ENV, flush=True)
    if not target:
        print("将安装依赖并自检。选择 1 到 3 会调用对应 CLI 注册用户级 MCP。")
        print("1  Codex     2  Claude Code     3  两者都注册")
        print("4  DeepSeek Harness 配置     5  通用配置     6  仅自检     0  退出")
        target = {"1":"codex","2":"claude","3":"both","4":"deepseek","5":"generic","6":"test"}.get(input("> ").strip())
        if not target:
            return
    install()
    if target == "test":
        return
    failed = False
    for name in ["codex","claude"]:
        if target in (name,"both"):
            try:
                failed |= not register(name)
            except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as e:
                print(f"{name} 注册未完成，请检查现有配置或路径。{e}", file=sys.stderr)
                failed = True
    if target in ("deepseek","generic") or failed:
        print(f"DeepSeek Harness 设置中添加本地 MCP，名称 {NAME}，传输 stdio")
        print("命令", EXE)
        print("参数", ARGS[0])
        print("通用 mcpServers 配置片段")
        print(json.dumps({"mcpServers":{NAME:{"command":EXE,"args":ARGS}}},indent=2,ensure_ascii=False))
    print("在新会话中试一下「用 lf24_demo 列出虚拟设备，并查询 SIM-A 的全部磁搅位」。")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    if sys.version_info < (3,10):
        raise SystemExit("Python 3.10+ or uv required.")
    main()
