# DeepSeek Harness 配置包

这是一个只做配置的 DSH bundle。`cordis.patch.yml` 向 Harness 插入一条本地 `dsh-mcp-client` 配置，以 `uvx` 启动 `lf24-mcp`。它没有自己的模型、后台服务或串口驱动代码，也没有安装脚本。

按仓库 [INSTALL.md](../INSTALL.md#deepseek-harness) 安装。目录本身不是独立 Python 包，请不要用 pip 安装。启动程序通过 `uvx` 从仓库 `main` 发布线获取（当前 v0.7.0）；需要锁定版本时可把 `cordis.patch.yml` 中的 `@main` 换成对应 tag。

安装在 Harness 的插件页添加本地目录即可；若 Harness 提供插件工具，则把此目录的绝对本机路径交给它。服务名是 `lf24`。不要同时手动添加同名 MCP 服务。安装不会自动打开串口或写入仪器。
