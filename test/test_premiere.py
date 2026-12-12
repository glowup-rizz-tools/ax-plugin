"""ax-premiere.py 시험. 진짜 Premiere·설정 파일은 건드리지 않고 임시 폴더를 쓴다. 사용: python3 -I test/test_premiere.py"""
import json, os, pathlib, plistlib, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PY = str(ROOT / "scripts" / "ax-premiere.py")


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.d = pathlib.Path(self.t.name)
        self.cj = self.d / "claude.json"
    def tearDown(self): self.t.cleanup()
    def app(self, name, ver):
        a = self.d / name; (a / "Contents").mkdir(parents=True)
        with open(a / "Contents" / "Info.plist", "wb") as f:
            plistlib.dump({"CFBundleShortVersionString": ver}, f)
        return a
    def run_(self, prem="", uxp="", only_darwin=True):
        env = dict(os.environ, AX_PREMIERE_GLOBS=prem, AX_UXP_GLOBS=uxp, AX_CLAUDE_JSON=str(self.cj))
        r = subprocess.run([sys.executable, "-I", PY, "check"], capture_output=True, text=True, encoding="utf-8", env=env)
        return r.returncode, r.stdout + r.stderr

    def test_01_not_installed_still_runs_and_guides(self):
        rc, out = self.run_()
        self.assertEqual(rc, 1); self.assertIn("설치돼 있지 않습니다", out); self.assertIn("다음 할 일", out)
        self.assertIn("docs/13-premiere.md", out)

    def test_02_new_version_ok(self):
        a = self.app("Adobe Premiere Pro 2026.app", "26.0.1")
        rc, out = self.run_(prem=str(a))
        self.assertEqual(rc, 0, out); self.assertIn("UXP 연결 가능", out); self.assertNotIn("업데이트가 필요", out)

    def test_03_old_version_asks_update(self):
        a = self.app("Adobe Premiere Pro 2024.app", "24.2.0")
        rc, out = self.run_(prem=str(a))
        self.assertEqual(rc, 0); self.assertIn("업데이트가 필요", out)

    def test_04_boundary_25_6(self):
        a = self.app("Adobe Premiere Pro 2025.app", "25.6.0")
        _, out = self.run_(prem=str(a))
        self.assertIn("UXP 연결 가능", out)
        b = self.app("Adobe Premiere Pro 2025b.app", "25.5.9")
        _, out = self.run_(prem=str(b))
        self.assertIn("업데이트가 필요", out)

    def test_05_unreadable_version_is_not_claimed_ok(self):
        a = self.d / "Adobe Premiere Pro.exe"; a.write_text("x")
        _, out = self.run_(prem=str(a))
        self.assertIn("버전을 읽지 못했습니다", out); self.assertNotIn("UXP 연결 가능", out)

    def test_06_aside_registration_detected(self):
        self.cj.write_text(json.dumps({"mcpServers": {"aside": {}, "aside-computer": {}}}))
        _, out = self.run_()
        self.assertIn("Claude Code에 등록됨", out); self.assertIn("컴퓨터 사용 항목: 등록됨", out)

    def test_07_changes_nothing(self):
        self.cj.write_text('{"mcpServers": {}}')
        before = sorted(p.name for p in self.d.iterdir()); self.run_()
        self.assertEqual(self.cj.read_text(), '{"mcpServers": {}}')
        self.assertEqual(before, sorted(p.name for p in self.d.iterdir()))

    def test_08_no_args_shows_usage(self):
        r = subprocess.run([sys.executable, "-I", PY], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 2); self.assertIn("check", r.stdout)


if __name__ == "__main__":
    unittest.main()
