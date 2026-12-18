# DeepSeek Harness 配置包

这是一个只做配置的 DSH bundle。`cordis.patch.yml` 向 Harness 插入一条本地 `dsh-mcp-client` 配置，以 `uvx` 启动 LF24 模拟器。它没有自己的模型、服务器、后台任务或硬件代码，也没有安装脚本。

请按仓库 [INSTALL.md](../INSTALL.md#deepseek-harness) 安装。这个目录本身不是独立 Python 包；不要用 pip 安装它。服务需要的 Python 包在仓库根目录的 `pyproject.toml` 中，版本固定为 `v0.2.0`。

若 Harness 当前版本提供插件安装工具，可把此目录的绝对本机路径交给它；若只能人工操作，在插件页添加本地插件目录即可。不要同时手动添加同名 MCP 服务。
