# LF24 MCP

## Codex

```sh
codex mcp add lf24 -- uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.4.0 lf24-mcp
```

新会话发送：

> 用 lf24 扫描串口，找到并绑定 LF24。先不要写入。

## Claude Code

```sh
claude mcp add --transport stdio --scope user lf24 "--" uvx --from git+https://github.com/drkpython/lf24-mcp.git@v0.4.0 lf24-mcp
```

新会话发送：

> 用 lf24 扫描串口，找到并绑定 LF24。先不要写入。

## DeepSeek Harness

把这句话发给 Harness：

> 请把 LF24 MCP 安装到当前 DeepSeek Harness：读取 https://github.com/drkpython/lf24-mcp/blob/v0.4.0/INSTALL.md 的 DeepSeek Harness 步骤，保留已有配置，先自检，再用 lf24 扫描串口、找到并绑定 LF24。先不要写入。

## 其他智能体

> 请读取 https://github.com/drkpython/lf24-mcp/blob/v0.4.0/INSTALL.md，按“其他本地 stdio 客户端”一节安装 LF24 MCP。先用 lf24 扫描串口、找到并绑定 LF24，先不要写入。
