"""ax-aside.py 시험. 진짜 설정 파일과 Aside는 건드리지 않고, 임시 폴더와 가짜 aside 실행 파일을 쓴다. 사용: python3 -I test/test_aside.py"""
import json, os, pathlib, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PY = str(ROOT / "scripts" / "ax-aside.py")
FAKE = """#!/bin/sh
echo "$@" >> "$FAKE_LOG"
case "$1" in
  --version) echo "9.9.9";;
  settings) if [ "$2" = get ]; then echo '{"computerUse": false, "saveSessions": false}'; else echo "ok $@"; fi;;
esac
"""

class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory(); d = pathlib.Path(self.d.name)
        self.bin = d / "aside"; self.bin.write_text(FAKE); self.bin.chmod(0o755)
        self.log = d / "log"; self.cj = d / "claude.json"; self.dc = d / "desk.json"
        self.env = dict(os.environ, AX_ASIDE_BIN=str(self.bin), AX_CLAUDE_JSON=str(self.cj),
                        AX_DESKTOP_CONFIG=str(self.dc), FAKE_LOG=str(self.log))
    def tearDown(self): self.d.cleanup()
    def run_(self, *a, env=None):
        r = subprocess.run([sys.executable, "-I", PY, *a], capture_output=True, text=True, encoding="utf-8", env=env or self.env)
        return r.returncode, r.stdout + r.stderr
    def calls(self): return self.log.read_text() if self.log.exists() else ""

    def test_01_check_changes_nothing(self):
        self.cj.write_text('{"other": 1}')
        rc, out = self.run_("check")
        self.assertEqual(rc, 1); self.assertIn("없음", out)
        self.assertEqual(self.cj.read_text(), '{"other": 1}')
        self.assertNotIn("enable", self.calls())

    def test_02_register_keeps_existing_and_backs_up(self):
        self.cj.write_text(json.dumps({"projects": {"a": 1}, "mcpServers": {"x": {"command": "y"}}}))
        rc, out = self.run_("register")
        self.assertEqual(rc, 0, out)
        d = json.loads(self.cj.read_text())
        self.assertEqual(d["projects"], {"a": 1}); self.assertIn("x", d["mcpServers"])
        self.assertEqual(d["mcpServers"]["aside"]["args"], ["mcp"])
        self.assertNotIn("aside-computer", d["mcpServers"])
        self.assertTrue((self.cj.parent / "claude.json.ax-backup").exists())
        self.assertFalse(self.dc.exists())

    def test_03_register_idempotent(self):
        self.run_("register"); first = self.cj.read_text()
        rc, out = self.run_("register")
        self.assertEqual(rc, 0); self.assertEqual(self.cj.read_text(), first); self.assertIn("이미 등록", out)
        self.assertEqual(self.run_("check")[0], 0)

    def test_04_computer_use_and_desktop_only_when_asked(self):
        rc, out = self.run_("register", "--computer-use", "--desktop-app")
        self.assertEqual(rc, 0, out)
        d = json.loads(self.dc.read_text())["mcpServers"]
        self.assertEqual(d["aside-computer"]["args"], ["mcp", "--computer-use"])
        self.assertNotIn("type", d["aside"])
        self.assertNotIn("computer-use", self.calls())      # Aside 설정은 바꾸지 않는다

    def test_05_never_overwrites_different_entry(self):
        self.cj.write_text(json.dumps({"mcpServers": {"aside": {"command": "mine", "args": ["custom"]}}}))
        rc, out = self.run_("register")
        self.assertEqual(json.loads(self.cj.read_text())["mcpServers"]["aside"]["command"], "mine")
        self.assertIn("덮어쓰지", out)

    def test_06_broken_json_untouched(self):
        self.cj.write_text("{not json")
        rc, out = self.run_("register")
        self.assertEqual(rc, 1); self.assertEqual(self.cj.read_text(), "{not json"); self.assertIn("중단", out)

    def test_07_no_aside_cli(self):
        env = dict(self.env, AX_ASIDE_BIN=str(self.bin) + "-missing")
        rc, out = self.run_("register", env=env)
        self.assertEqual(rc, 1); self.assertFalse(self.cj.exists())

    def test_08_save_sessions_and_args(self):
        self.assertEqual(self.run_("save-sessions", "on")[0], 0)
        self.assertIn("save-sessions enable", self.calls())
        self.assertEqual(self.run_("save-sessions", "maybe")[0], 2)

    def test_09_guard_and_help(self):
        rc, out = self.run_("guard"); self.assertEqual(rc, 0); self.assertIn("항상 허용", out)
        self.assertEqual(self.run_("nope")[0], 2)

    # ---- 다른 운영체제에서 깨질 수 있는 부분(이 컴퓨터에서 가정을 흉내 내 확인) ----
    def test_10_bom_config_is_read_and_preserved(self):
        self.cj.write_bytes("\ufeff".encode("utf-8") + json.dumps({"mine": "값"}, ensure_ascii=False).encode("utf-8"))
        rc, out = self.run_("register"); self.assertEqual(rc, 0, out)
        d = json.loads(self.cj.read_text(encoding="utf-8")); self.assertEqual(d["mine"], "값"); self.assertIn("aside", d["mcpServers"])

    def test_11_symlinked_config_stays_a_link(self):
        if os.name == "nt": self.skipTest("링크 만들기 권한이 필요하다")
        real = self.cj.parent / "dotfiles.json"; real.write_text('{"keep": 1}', encoding="utf-8"); os.symlink(real, self.cj)
        rc, out = self.run_("register"); self.assertEqual(rc, 0, out)
        self.assertTrue(self.cj.is_symlink()); self.assertIn("aside", json.loads(real.read_text(encoding="utf-8"))["mcpServers"])

    def test_12_unwritable_config_fails_politely_and_keeps_original(self):
        if os.name == "nt" or os.geteuid() == 0: self.skipTest("권한 흉내를 낼 수 없다")
        sub = self.cj.parent / "ro"; sub.mkdir(); cfg = sub / "c.json"; cfg.write_text('{"a": 1}', encoding="utf-8"); sub.chmod(0o555)
        try:
            env = dict(self.env, AX_CLAUDE_JSON=str(cfg)); rc, out = self.run_("register", env=env)
        finally: sub.chmod(0o755)
        self.assertEqual(rc, 1); self.assertNotIn("Traceback", out); self.assertEqual(cfg.read_text(encoding="utf-8"), '{"a": 1}')

    def test_13_claude_config_dir_is_honored(self):
        d = self.cj.parent / "cfgdir"; env = dict(self.env); env.pop("AX_CLAUDE_JSON"); env["CLAUDE_CONFIG_DIR"] = str(d)
        rc, out = self.run_("register", env=env); self.assertEqual(rc, 0, out); self.assertTrue((d / ".claude.json").exists())

if __name__ == "__main__":
    unittest.main()
