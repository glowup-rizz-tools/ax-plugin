"""ax-skill.sh / ax-skill-pack.py 시험. 회사 서버 대신 이 파일 안의 임시 서버(권한 규칙만 흉내)를 쓴다.
실제 서버와의 연동은 이 시험으로 확인되지 않는다. 사용: python3 -I test/test_skill.py"""
import base64, json, os, pathlib, shutil, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SH = str(ROOT / "scripts" / "ax-skill.sh")
PACK = str(ROOT / "scripts" / "ax-skill-pack.py")
TOK = {"t-owner": "owner@x.com", "t-editor": "editor@x.com", "t-user": "user@x.com", "t-other": "other@x.com"}
SECRET = "sk-" + "A1b2C3d4E5f6G7h8I9j0K1l2"          # 합성 값(실제 키 아님)
RRN = "900101-" + "1234567"                          # 합성 값
DB = {}                                              # skill_id -> {owner, desc, ver, files, users, editors}
SEEN = []                                            # 서버가 받은 요청 본문(비밀값이 새는지 확인용)


def role(s, email):
    if s["owner"] == email: return "owner"
    if email in s["editors"]: return "editor"
    if email in s["users"]: return "user"
    return None


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def go(self, method):
        email = TOK.get(self.headers.get("Authorization", "").replace("Bearer ", ""))
        if not email: return self.send(401, {})
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode() if n else ""
        SEEN.append(raw)
        body = json.loads(raw) if raw else {}
        p = self.path.split("?")[0].strip("/").split("/")
        if p == ["skills"] and method == "GET":
            rows = [{"skill_id": k, "description": s["desc"], "owner": s["owner"], "role": role(s, email), "version": s["ver"]}
                    for k, s in DB.items() if role(s, email)]
            return self.send(200, {"skills": rows})
        if p == ["skills"] and method == "POST":
            sid = body["skill_id"]
            if sid in DB: return self.send(409, {"error": "exists"})
            DB[sid] = {"owner": email, "desc": body["description"], "ver": "v0", "files": [], "users": [], "editors": []}
            return self.send(201, {})
        if len(p) >= 2 and p[0] == "skills":
            s = DB.get(p[1]); r = role(s, email) if s else None
            if not r: return self.send(404, {})
            if len(p) == 2 and method == "GET":
                return self.send(200, {"skill_id": p[1], "owner": s["owner"], "role": r, "version": s["ver"]})
            if p[2:] == ["source"] and method == "GET":
                return self.send(200, {"version": s["ver"], "files": s["files"]})
            if p[2:] == ["source"] and method == "PUT":
                if r not in ("owner", "editor"): return self.send(403, {})
                if body.get("base_version") and body["base_version"] != s["ver"] and not body.get("force"):
                    return self.send(409, {"error": "source_changed"})
                s["files"] = body["files"]; s["ver"] = "v%d" % (int(s["ver"][1:]) + 1)
                return self.send(200, {"version": s["ver"]})
            if p[2:] == ["share"]:
                if r != "owner": return self.send(403, {})
                if method == "PUT":
                    ed = body.get("editors", []); s["editors"] = ed; s["users"] = [u for u in body.get("users", []) if u not in ed]
                return self.send(200, {"users": s["users"], "editors": s["editors"]})
        self.send(404, {})

    def do_GET(self): self.go("GET")
    def do_POST(self): self.go("POST")
    def do_PUT(self): self.go("PUT")


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.srv.server_port

    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()

    def setUp(self):
        DB.clear(); SEEN.clear()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def sh(self, who, *args, env=None, home=None):
        e = dict(os.environ, AX_API_URL=self.url, AX_API_TOKEN="t-" + who, AX_SKILLS_DIR=home or os.path.join(self.tmp, who))
        e.update(env or {})
        r = subprocess.run(["bash", SH, *args], capture_output=True, text=True, encoding="utf-8", env=e)
        return r.returncode, r.stdout + r.stderr

    def make(self, who, sid, extra=None, desc="테스트 스킬입니다"):
        d = pathlib.Path(self.tmp, who, sid); d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text("---\nname: %s\ndescription: %s\n---\n\n# 본문\n" % (sid, desc), encoding="utf-8")
        for k, v in (extra or {}).items(): (d / k).write_text(v, encoding="utf-8")
        return d

    def test_01_owner_push_registers_and_stores(self):
        self.make("owner", "sk-demo")
        rc, out = self.sh("owner", "push", "sk-demo")
        self.assertEqual(rc, 0, out)
        self.assertEqual(DB["sk-demo"]["owner"], "owner@x.com")
        self.assertEqual([f["path"] for f in DB["sk-demo"]["files"]], ["SKILL.md"])
        listing = self.sh("owner", "list")[1]
        self.assertIn("sk-demo", listing)
        self.assertNotIn("vv", listing)   # 서버가 'v1' 꼴 버전을 주면 v를 또 붙이지 않는다

    def test_02_secret_and_pii_blocked_before_sending(self):
        for label, content in (("비밀키", "키: " + SECRET), ("주민번호", "예시 " + RRN)):
            with self.subTest(label):
                DB.clear(); SEEN.clear()
                self.make("owner", "sk-bad", {"note.md": content})
                rc, out = self.sh("owner", "push", "sk-bad")
                self.assertNotEqual(rc, 0)
                self.assertNotIn(SECRET, out); self.assertNotIn(RRN, out)       # 값은 출력하지 않는다
                self.assertIn("note.md", out)                                    # 위치는 알려 준다
                self.assertFalse(any(SECRET in s or RRN in s for s in SEEN))     # 서버로 가지 않았다
                self.assertNotIn("sk-bad", DB)

    def test_03_name_mismatch_and_missing_skill_md(self):
        d = self.make("owner", "sk-demo"); (d / "SKILL.md").write_text("---\nname: sk-other\ndescription: x\n---\n", encoding="utf-8")
        self.assertNotEqual(self.sh("owner", "push", "sk-demo")[0], 0)
        (d / "SKILL.md").unlink()
        self.assertNotEqual(self.sh("owner", "push", "sk-demo")[0], 0)
        self.assertNotIn("sk-demo", DB)

    def test_04_permissions_owner_editor_user_other(self):
        self.make("owner", "sk-demo"); self.assertEqual(self.sh("owner", "push", "sk-demo")[0], 0)
        self.assertEqual(self.sh("owner", "share", "sk-demo", "use", "user@x.com")[0], 0)
        self.assertEqual(self.sh("owner", "share", "sk-demo", "edit", "editor@x.com")[0], 0)
        self.assertEqual((DB["sk-demo"]["users"], DB["sk-demo"]["editors"]), (["user@x.com"], ["editor@x.com"]))
        # 사용 권한: 받기 가능, 올리기 불가
        rc, out = self.sh("user", "pull", "sk-demo"); self.assertEqual(rc, 0, out)
        self.assertTrue(pathlib.Path(self.tmp, "user", "sk-demo", "SKILL.md").exists())
        rc, out = self.sh("user", "push", "sk-demo"); self.assertNotEqual(rc, 0); self.assertIn("사용 권한만", out)
        # 수정 권한: 받아서 고치고 올리기 가능, 공유 변경 불가
        self.assertEqual(self.sh("editor", "pull", "sk-demo")[0], 0)
        pathlib.Path(self.tmp, "editor", "sk-demo", "SKILL.md").write_text("---\nname: sk-demo\ndescription: 수정본\n---\n", encoding="utf-8")
        rc, out = self.sh("editor", "push", "sk-demo"); self.assertEqual(rc, 0, out)
        rc, out = self.sh("editor", "share", "sk-demo", "use", "other@x.com"); self.assertNotEqual(rc, 0)
        self.assertEqual(DB["sk-demo"]["users"], ["user@x.com"])
        # 공유 안 받은 사람: 못 받음
        rc, out = self.sh("other", "pull", "sk-demo"); self.assertNotEqual(rc, 0); self.assertFalse(pathlib.Path(self.tmp, "other", "sk-demo").exists())

    def test_05_edit_replaces_use_and_remove(self):
        self.make("owner", "sk-demo"); self.sh("owner", "push", "sk-demo")
        self.sh("owner", "share", "sk-demo", "use", "user@x.com")
        self.sh("owner", "share", "sk-demo", "edit", "user@x.com")
        self.assertEqual((DB["sk-demo"]["users"], DB["sk-demo"]["editors"]), ([], ["user@x.com"]))
        self.sh("owner", "share", "sk-demo", "use", "user@x.com")                    # 수정 권한자를 사용 권한으로 내리지 않는다
        self.assertEqual(DB["sk-demo"]["editors"], ["user@x.com"])
        self.sh("owner", "share", "sk-demo", "remove", "user@x.com")
        self.assertEqual((DB["sk-demo"]["users"], DB["sk-demo"]["editors"]), ([], []))
        self.assertNotEqual(self.sh("owner", "share", "sk-demo", "use", "이메일아님")[0], 0)

    def test_06_stale_push_is_rejected(self):
        self.make("owner", "sk-demo"); self.sh("owner", "push", "sk-demo")
        self.sh("owner", "share", "sk-demo", "edit", "editor@x.com")
        self.sh("editor", "pull", "sk-demo")
        DB["sk-demo"]["ver"] = "v9"                                                  # 그 사이 다른 곳에서 올림
        rc, out = self.sh("editor", "push", "sk-demo")
        self.assertNotEqual(rc, 0); self.assertIn("덮어쓰지 않았습니다", out); self.assertEqual(DB["sk-demo"]["ver"], "v9")

    def test_07_pull_keeps_local_edits(self):
        self.make("owner", "sk-demo"); self.sh("owner", "push", "sk-demo")
        self.sh("owner", "share", "sk-demo", "use", "user@x.com")
        self.assertEqual(self.sh("user", "pull", "sk-demo")[0], 0)
        f = pathlib.Path(self.tmp, "user", "sk-demo", "SKILL.md"); mine = f.read_text(encoding="utf-8") + "\n내 메모\n"
        f.write_text(mine, encoding="utf-8")
        rc, out = self.sh("user", "pull", "sk-demo"); self.assertNotEqual(rc, 0); self.assertEqual(f.read_text(encoding="utf-8"), mine)
        rc, out = self.sh("user", "pull", "sk-demo", env={"AX_FORCE": "1"}); self.assertEqual(rc, 0, out)
        self.assertNotIn("내 메모", f.read_text(encoding="utf-8"))
        self.assertIn("내 메모", pathlib.Path(self.tmp, "user", "sk-demo.ax-backup", "SKILL.md").read_text(encoding="utf-8"))

    def test_08_pull_refuses_foreign_folder(self):
        self.make("owner", "sk-demo"); self.sh("owner", "push", "sk-demo"); self.sh("owner", "share", "sk-demo", "use", "user@x.com")
        self.make("user", "sk-demo", desc="내가 따로 만든 것")                        # 회사에서 받은 게 아닌 같은 이름 폴더
        rc, out = self.sh("user", "pull", "sk-demo"); self.assertNotEqual(rc, 0)
        self.assertIn("내가 따로 만든 것", pathlib.Path(self.tmp, "user", "sk-demo", "SKILL.md").read_text(encoding="utf-8"))

    def test_09_unpack_rejects_path_traversal(self):
        for bad in ("../evil.md", "/etc/x", "a/../../x", "a\\b"):
            with self.subTest(bad):
                src = pathlib.Path(self.tmp, "r.json")
                files = [{"path": "SKILL.md", "content_base64": base64.b64encode(b"x").decode()},
                         {"path": bad, "content_base64": base64.b64encode(b"x").decode()}]
                src.write_text(json.dumps({"version": "v1", "files": files}), encoding="utf-8")
                dest = pathlib.Path(self.tmp, "out", "sk-demo")
                r = subprocess.run([sys.executable, "-I", PACK, "unpack", str(src), str(dest), "sk-demo"], capture_output=True, text=True, encoding="utf-8")
                self.assertNotEqual(r.returncode, 0); self.assertFalse(dest.exists())
                self.assertFalse(pathlib.Path(self.tmp, "evil.md").exists())

    def test_10_pulled_skill_with_scripts_gets_warning(self):
        self.make("owner", "sk-demo", {"run.sh": "echo hi\n"}); self.sh("owner", "push", "sk-demo"); self.sh("owner", "share", "sk-demo", "use", "user@x.com")
        rc, out = self.sh("user", "pull", "sk-demo"); self.assertEqual(rc, 0, out); self.assertIn("run.sh", out); self.assertIn("주의", out)

    def test_11_unauthenticated_is_rejected(self):
        e = dict(os.environ, AX_API_URL=self.url, AX_API_TOKEN="bad", AX_SKILLS_DIR=self.tmp)
        r = subprocess.run(["bash", SH, "list"], capture_output=True, text=True, encoding="utf-8", env=e)
        self.assertNotEqual(r.returncode, 0); self.assertIn("로그인", r.stdout + r.stderr)


    # ---- 다른 운영체제(Windows 등)에서 깨질 수 있는 부분. 이 컴퓨터(macOS)에서 가정을 흉내 내 확인한 것이다 ----
    def unpack(self, files, dest=None, extra=()):
        src = pathlib.Path(self.tmp, "r.json")
        src.write_text(json.dumps({"version": "v1", "files": [{"path": p, "content_base64": base64.b64encode(b"x").decode()} for p in files]}), encoding="utf-8")
        dest = dest or str(pathlib.Path(self.tmp, "out", "sk-demo"))
        r = subprocess.run([sys.executable, "-I", PACK, "unpack", str(src), dest, "sk-demo", *extra], capture_output=True, text=True, encoding="utf-8")
        return r, dest

    def test_12_unpack_rejects_windows_unsafe_names(self):
        for bad in ("a:b.md", "CON.md", "nul", "x.", "a b /c.md", "q?.md", "a|b.md", "lpt1.txt", "d/aux.md"):
            with self.subTest(bad):
                r, dest = self.unpack(["SKILL.md", bad]); self.assertNotEqual(r.returncode, 0); self.assertFalse(os.path.exists(dest))

    def test_13_unpack_rejects_case_collision(self):
        r, dest = self.unpack(["SKILL.md", "notes.md", "Notes.md"]); self.assertNotEqual(r.returncode, 0); self.assertFalse(os.path.exists(dest))

    def test_14_push_rejects_names_other_oses_cannot_receive(self):
        d = self.make("owner", "sk-demo", {"a:b.md": "x"} if os.name != "nt" else {})
        if os.name == "nt": self.skipTest("Windows에서는 ':' 이름 파일을 만들 수 없다")
        rc, out = self.sh("owner", "push", "sk-demo"); self.assertNotEqual(rc, 0); self.assertIn("a:b.md", out); self.assertEqual(DB, {})

    def test_15_skill_md_with_bom_and_crlf_is_accepted(self):
        d = self.make("owner", "sk-demo")
        (d / "SKILL.md").write_bytes("\ufeff---\r\nname: sk-demo\r\ndescription: 메모장으로 만든 스킬\r\n---\r\n본문\r\n".encode("utf-8"))
        rc, out = self.sh("owner", "push", "sk-demo"); self.assertEqual(rc, 0, out)

    def test_16_os_junk_files_are_not_uploaded(self):
        d = self.make("owner", "sk-demo"); (d / "Thumbs.db").write_bytes(b"\x00\xff\xfe"); (d / ".DS_Store").write_bytes(b"\x00\xff")
        (d / "desktop.ini").write_bytes(b"\xff\xfe\x00")
        rc, out = self.sh("owner", "push", "sk-demo"); self.assertEqual(rc, 0, out)

    def test_17_unpack_handles_trailing_separator_and_keeps_old_on_replace(self):
        r, dest = self.unpack(["SKILL.md"], dest=str(pathlib.Path(self.tmp, "out", "sk-demo")) + "/"); self.assertEqual(r.returncode, 0, r.stderr)
        d = pathlib.Path(self.tmp, "out", "sk-demo"); self.assertTrue((d / "SKILL.md").exists()); self.assertFalse(pathlib.Path(self.tmp, "out", "sk-demo.ax-tmp").exists())
        (d / "SKILL.md").chmod(0o444)          # 읽기 전용이어도 바꿔 끼울 수 있어야 한다(Windows의 읽기 전용 속성 대비)
        r, _ = self.unpack(["SKILL.md", "b.md"], dest=str(d), extra=("force",)); self.assertEqual(r.returncode, 0, r.stderr)
        r, _ = self.unpack(["SKILL.md", "c.md"], dest=str(d), extra=("force",)); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((d / "c.md").exists()); self.assertTrue(pathlib.Path(self.tmp, "out", "sk-demo.ax-backup", "b.md").exists())

    def test_18_stale_tmp_link_is_not_followed(self):
        if os.name == "nt": self.skipTest("링크 만들기 권한이 필요하다")
        out = pathlib.Path(self.tmp, "out"); out.mkdir(); victim = pathlib.Path(self.tmp, "victim"); victim.mkdir(); (victim / "keep.txt").write_text("k")
        os.symlink(victim, out / "sk-demo.ax-tmp")
        r, dest = self.unpack(["SKILL.md"]); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((victim / "keep.txt").exists()); self.assertFalse((victim / "SKILL.md").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
