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
        r = subprocess.run([sys.executable, "-I", PY, *a], capture_output=True, text=True, env=env or self.env)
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

if __name__ == "__main__":
    unittest.main()
