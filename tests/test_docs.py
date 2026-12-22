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


if __name__ == "__main__":
    unittest.main()
