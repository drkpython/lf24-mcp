# LF24 模拟版安装指南

服务名为 `lf24_demo`，启动程序为 `lf24-demo`，版本标签为 `v0.1.0-rc.1`。无硬件访问。首次下载需要网络。

## 由智能体安装

1. 确认用户指定的客户端与运行位置，使用用户提供的仓库地址。如果用户只授权当前客户端，不要注册到其他客户端。
2. 下载该仓库 `v0.1.0-rc.1` 对应的源代码 ZIP，或使用 Git 克隆这一标签。在固定的新目录中解压或克隆。保留本目录供客户端下次启动使用。
3. 进入该目录，查看 `connect.py` 和依赖声明。优先使用 uv 和锁文件，或使用 Python 3.10+、venv 和 pip。不要用管理员权限，不要更改用户的信任策略。
4. 根据下表选择一种方式。安装程序先在项目的 `.venv-lf24-demo` 环境安装并完成内存自检，之后才尝试注册。已有同名服务应先核对归属及路径。不要卸载或覆盖用户的其他配置。
5. 核对实际注册路径，在客户端的新会话中调用 `list_devices`。若需要用户确认信任、重启客户端或手动添加配置，请明确说明尚未验证的部分。

| 客户端 | 在项目根目录执行 |
|---|---|
| Codex | `python connect.py codex` |
| Claude Code | `python connect.py claude` |
| DeepSeek Harness | `python connect.py deepseek` |
| 其他本地 stdio 客户端 | `python connect.py generic` |
| 单独自检 | `python connect.py test` |

若系统命令为 python3 或 py -3，请相应替换 python。仅有 uv 时可运行 `uv run --no-project --python 3.12 python connect.py test`，将最后一个参数改成目标客户端即可。uv 路径使用 uv.lock，pip 回退路径按 pyproject.toml 解析依赖。

### 客户端差异

- Codex 需要能找到 codex 命令。运行 `codex mcp get lf24_demo` 检查路径。
- Claude Code 需要能找到 claude 命令。运行 `claude mcp get lf24_demo` 检查连接。未信任目录中客户端可能仅显示已配置。
- DeepSeek Harness 选择设置中的 MCP 服务并新增本地 stdio 项。名称填 `lf24_demo`，命令填安装器打印的可执行文件绝对路径，参数列表仅含 `--shared-demo`。保留其他服务器。不同版本的设置入口可能有差异。
- 通用客户端只需提取输出 JSON 中的 command 和 args，按客户端文档合并到现有配置中。

## Git 直接运行

已有 Git 和 uvx 时也可跳过本地注册脚本。使用以下模板时，将 `REPOSITORY_URL` 替换为本仓库的 HTTPS 克隆地址，`COMMIT_SHA` 替换为已核对的标签所指完整提交。不要使用浮动的 main 分支。GitHub 预发布页提供替换后的命令。

```bash
uvx --from git+REPOSITORY_URL@COMMIT_SHA lf24-demo --self-test
codex mcp add lf24_demo -- uvx --from git+REPOSITORY_URL@COMMIT_SHA lf24-demo --shared-demo
claude mcp add --transport stdio --scope user lf24_demo -- uvx --from git+REPOSITORY_URL@COMMIT_SHA lf24-demo --shared-demo
```

第一行自检，后两行按目标客户端二选一。DeepSeek Harness 的命令为 uvx，参数依次为 --from、同一 Git 源、lf24-demo、--shared-demo。配置仅选一种安装方式。Git 直接运行按项目依赖声明解析依赖，如需锁定全部依赖请使用上述本地 uv 安装流程。

## 如何验证

- 内存自检应报告 5 个工具与 2 台模拟设备。内存自检不会修改原有模拟状态。
- 查询整机可调用 `read_stirring`，参数为 `{"device_id":"SIM-A","block":"all"}`。结果中应有 24 条记录和 `simulation=true`。
- 以 `--shared-demo` 启动的本地进程会共享当前系统用户的 `~/.lf24-mcp-demo/simulation.sqlite3`。不带该参数时，每个进程各自使用内存，退出即清空。

## 卸载

先核对服务路径确实属于本项目。在注册过的客户端执行 `codex mcp remove lf24_demo` 或 `claude mcp remove lf24_demo --scope user`。DeepSeek Harness 在设置中移除对应项。退出进程后可删除安装目录。若不再需要历史模拟数据，可另行删除上述模拟数据库。

[Codex 文档](https://developers.openai.com/codex/mcp/) · [Claude Code 文档](https://code.claude.com/docs/en/mcp) · [DeepSeek Harness 客户端](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/mcp-client/README.md) · [uv 文档](https://docs.astral.sh/uv/guides/tools/)
