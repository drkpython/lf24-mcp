# LF24 MCP

> **现场必读：** LF24 主机盒触摸屏上位机的 **GetRPM** 开启时会持续轮询磁搅，与 MCP 争用通讯通道，且上位机优先级更高。若出现串板、乱码、CRC 错误或只读到部分 Block，请先停止写入并核对 GetRPM；MCP 无法检测或关闭它，也不会自动重试写入。详见 [HARDWARE.md · 触摸屏上位机 GetRPM 与通讯争用](HARDWARE.md#六触摸屏上位机-getrpm-与通讯争用现场必读)。

当前版本：**v0.7.0**。本项目是 Python 包，通过 `uvx` 从 [GitHub 仓库](https://github.com/drkpython/lf24-mcp) 获取，**未发布 npm 包**。下面默认命令使用 `@main`：每次启动由 `uvx` 重新解析远程 `main`，用于获取最新发布；需要锁定版本或离线时，改用固定 tag `@v0.7.0` 或 Release ZIP（可复现，不随重启变化）。**`@main` 与固定 tag 用途不同，二选一，不要混用。**更新只提示、不会在运行中自动替换；详见 [INSTALL.md · 更新与版本检查](INSTALL.md#更新与版本检查)。

## Codex

```sh
codex mcp add lf24 -- uvx --from git+https://github.com/drkpython/lf24-mcp.git@main lf24-mcp
```

新会话发送：

> 先确认 LF24 主机盒触摸屏上位机的 GetRPM 已暂停/关闭；用 lf24 扫描串口，找到并绑定 LF24。先不要写入。

## Claude Code

```sh
claude mcp add --transport stdio --scope user lf24 "--" uvx --from git+https://github.com/drkpython/lf24-mcp.git@main lf24-mcp
```

新会话发送：

> 先确认 LF24 主机盒触摸屏上位机的 GetRPM 已暂停/关闭；用 lf24 扫描串口，找到并绑定 LF24。先不要写入。

## DeepSeek Harness

把这句话发给 Harness：

> 请把 LF24 MCP 安装到当前 DeepSeek Harness：读取 https://github.com/drkpython/lf24-mcp/blob/main/INSTALL.md 的 DeepSeek Harness 步骤，保留已有配置，先自检；开始硬件操作前先读其中 GetRPM 通讯争用警示与更新说明。确认主机盒触摸屏 GetRPM 已暂停/关闭后，再用 lf24 扫描串口、找到并绑定 LF24。先不要写入。

## 其他智能体

> 请读取 https://github.com/drkpython/lf24-mcp/blob/main/INSTALL.md，按“其他本地 stdio 客户端”一节安装 LF24 MCP。开始硬件操作前先读其中的 GetRPM 通讯争用警示与更新说明；确认主机盒触摸屏 GetRPM 已暂停/关闭后，再用 lf24 扫描串口、找到并绑定 LF24，先不要写入。
