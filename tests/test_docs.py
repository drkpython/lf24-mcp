from pathlib import Path
import unittest

from lf24_mcp.hints import GETRPM_USER_MESSAGE


ROOT = Path(__file__).resolve().parents[1]
ANCHOR = "HARDWARE.md#六触摸屏上位机-getrpm-与通讯争用现场必读"


def text(name):
    return (ROOT / name).read_text(encoding="utf-8")


class GetRpmDocumentationTests(unittest.TestCase):
    def test_readme_and_install_warn_early_and_link_to_hardware_section(self):
        for name in ("README.md", "INSTALL.md"):
            content = text(name)
            self.assertIn("GetRPM", content[:1500], name)
            self.assertIn(ANCHOR, content, name)
            self.assertIn("MCP 无法检测或关闭", content, name)
            self.assertIn("串板", content, name)
            self.assertIn("CRC", content, name)

    def test_hardware_section_has_exact_user_message_triage_and_recovery_order(self):
        content = text("HARDWARE.md")
        self.assertIn("## 六、触摸屏上位机 GetRPM 与通讯争用（现场必读）", content)
        self.assertIn(GETRPM_USER_MESSAGE, content)
        for phrase in (
            "不能锁定、抢占、检测、关闭或修改",
            "用户要**保留上位机 GetRPM**",
            "由用户先暂停/关闭 GetRPM",
            "完全无回包",
            "先查设备连接、电源、端口、驱动、波特率或 LoRa/无线链路",
            "不能仅凭乱码就 100% 确诊",
            "不要把它报告为已确认的仪器、线缆或 MCP 损坏",
            "写入结果未知时禁止自动重发 SET",
            "PID 调节",
            "只有干净有效的回读才继续操作",
            "没有已验证的全局急停",
            "hint`/`next_step",
        ):
            self.assertIn(phrase, content, phrase)

    def test_agent_workflow_has_mnemonic_and_user_choice_rules(self):
        content = text("AGENT_WORKFLOW.md")
        for phrase in (
            "先停、先问、先让用户选",
            "首要怀疑 LF24 主机盒触摸屏上位机的 **GetRPM**",
            "不要先认定仪器/线缆/MCP 损坏",
            "用户没有明确同意暂停/关闭 GetRPM 前",
            "不要以 MCP 写入与其竞争",
            "用户自己暂停/关闭 GetRPM",
            "只读完整复查",
            "禁止自动重发 SET",
            "不能宣称全机关停成功",
            "串口重置、关闭软件、卸载或禁用插件都不会代替停机",
            "回读延迟或 PID",
        ):
            self.assertIn(phrase, content, phrase)


class VersionDocumentationTests(unittest.TestCase):
    def test_readme_and_install_describe_actual_uvx_distribution_and_latest_channel(self):
        readme = text("README.md")
        self.assertIn("未发布 npm 包", readme)
        self.assertIn("当前版本：**v0.7.0**", readme)
        self.assertIn("git+https://github.com/drkpython/lf24-mcp.git@main", readme)
        self.assertIn("@v0.7.0", readme)
        self.assertIn("更新与版本检查", readme)
        self.assertNotIn("@v0.6.0", readme)

        install = text("INSTALL.md")
        self.assertIn("没有发布 npm 包", install)
        self.assertIn("适用版本：**v0.7.0**", install)
        self.assertIn("git+https://github.com/drkpython/lf24-mcp.git@main", install)
        self.assertGreaterEqual(install.count("git+https://github.com/drkpython/lf24-mcp.git@main"), 5)
        self.assertIn("git+https://github.com/drkpython/lf24-mcp.git@v0.7.0", install)
        self.assertNotIn("git+https://github.com/drkpython/lf24-mcp.git@v0.6.0", install)
        self.assertIn("## 更新与版本检查", install)
        for phrase in ("每次启动解析最新", "锁定版本", "用途不同", "二选一"):
            self.assertIn(phrase, install, phrase)

    def test_no_npm_latest_command_is_advertised(self):
        for name in ("README.md", "INSTALL.md", "HARDWARE.md", "CHANGELOG.md", "AGENT_WORKFLOW.md", "AGENTS.md"):
            content = text(name)
            self.assertNotIn("@" + "latest", content, name)
            self.assertNotIn("np" + "x ", content, name)

    def test_install_documents_nonblocking_check_timeout_and_no_auto_update(self):
        install = text("INSTALL.md")
        for phrase in (
            "GitHub Releases API",
            "2.5 秒",
            "静默",
            "不会阻塞",
            "get_version_info()",
            "update_available=true",
            "至多提示一次",
            "不会自动下载、安装、替换、重启",
            "LF24_UPDATE_CHECK=0",
            "LF24_UPDATE_ENDPOINT",
            "当前运行版本是 **v0.7.0**",
        ):
            self.assertIn(phrase, install, phrase)

    def test_agent_and_hardware_docs_describe_update_notice_as_informational(self):
        workflow = text("AGENT_WORKFLOW.md")
        hardware = text("HARDWARE.md")
        for phrase in ("### I. 版本更新提示：只告知，不自动做任何事", "automatic_update", "不要自动下载、安装、替换、重启", "不会自动更新"):
            self.assertIn(phrase, workflow, phrase)
        for phrase in ("## 十、软件版本检查与更新提示（只提示，不自动更新）", "2.5s", "自动更新", "get_version_info", "LF24_UPDATE_CHECK=0", "没有 npm 包"):
            self.assertIn(phrase, hardware, phrase)


if __name__ == "__main__":
    unittest.main()
