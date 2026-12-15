"""ax-archive.sh / ax-share.sh(수정 권한) / ax-pull·ax-deploy·ax-create 오류 안내 시험. 회사 서버 대신 이 파일 안의 임시 서버를 쓴다.
임시 서버는 criteria의 '계약'(보관·수정 권한·한도) 초안을 흉내 낸 것이라 실제 서버와의 연동은 이 시험으로 확인되지 않는다.
사용: python3 -I test/test_tool.py"""
import base64, json, os, pathlib, re, shutil, subprocess, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
S = lambda n: str(ROOT / "scripts" / n)
TOK = {"t-owner": "owner@x.com", "t-editor": "editor@x.com", "t-user": "user@x.com", "t-other": "other@x.com"}
LIMIT = 2                      # 시험용 사람당 한도(운영 값은 서버 설정)
DB = {}                        # tool_id -> {owner, status, users, editors, files}
CALLS = []


def role(t, e):
    return "owner" if t["owner"] == e else "editor" if e in t["editors"] else "user" if e in t["users"] else None


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def go(self, m):
        email = TOK.get(self.headers.get("Authorization", "").replace("Bearer ", ""))
        if not email: return self.send(401, {})
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode() if n else ""
        body = json.loads(raw) if raw else {}
        p = self.path.split("?")[0].strip("/").split("/")
        CALLS.append((m, "/" + "/".join(p), body))
        mine = lambda: sum(1 for t in DB.values() if t["owner"] == email and t["status"] != "archived")
        limits = lambda: {"per_user": LIMIT, "per_dept": 50, "mine": mine(), "dept": 0}
        if p == ["tools"] and m == "GET":
            rows = [{"tool_id": k, "owner_id": t["owner"], "status": t["status"], "my_role": role(t, email)} for k, t in DB.items() if role(t, email) in ("owner", "editor")]
            return self.send(200, {"tools": rows, "limits": limits()})
        if p == ["tools"] and m == "POST":
            if mine() >= LIMIT: return self.send(429, {"error": "limit_exceeded", "which": "user", "mine": mine(), "dept": 0, "per_user": LIMIT, "per_dept": 50, "hint": "서버 안내"})
            DB[body["tool_id"]] = {"owner": email, "status": "provisioning", "users": [], "editors": [], "files": []}
            return self.send(201, {})
        if len(p) >= 2 and p[0] == "tools":
            t = DB.get(p[1]); r = role(t, email) if t else None
            if r == "user": r = None          # 사용 권한만 있는 사람에게는 도구가 보이지 않는다(404)
            if not r: return self.send(404, {"error": "not_found"})
            rest = p[2:]
            if rest == ["status"] and m == "POST":
                if r != "owner": return self.send(403, {"error": "owner_only"})
                new = body["status"]
                if new == "archived" and t["status"] != "archived": t["status"] = "archived"; return self.send(200, {"status": "archived"})
                if new == "active" and t["status"] == "archived":
                    if mine() >= LIMIT: return self.send(429, {"error": "limit_exceeded", "which": "user", "action": "unarchive", "mine": mine(), "per_user": LIMIT, "hint": "서버 안내"})
                    t["status"] = "active"; return self.send(200, {"status": "active"})
                return self.send(409, {"error": "invalid_transition", "from": t["status"], "to": new})
            if rest == ["share"]:
                if r != "owner": return self.send(403, {"error": "forbidden"})
                if m == "PUT":
                    if t["status"] == "archived": return self.send(409, {"error": "archived"})
                    t["editors"] = body.get("editors", t["editors"]); t["users"] = body["emails"]
                return self.send(200, {"emails": t["users"], "editors": t["editors"]})
            if rest in (["source"], ["deploy"]) or rest[:1] == ["deploys"] or rest == ["link"]:
                if t["status"] == "archived": return self.send(409, {"error": "archived"})
                if r not in ("owner", "editor"): return self.send(403, {"error": "forbidden"})
                if rest == ["source"] and m == "GET": return self.send(200, {"commit": "c1", "files": t["files"]})
                if rest == ["source"] and m == "PUT": t["files"] = body["files"]; return self.send(200, {"commit": "c2"})
                if rest == ["deploy"]: return self.send(202, {"deploy_id": "d1"})
                if rest[:1] == ["deploys"]: return self.send(200, {"status": "done", "link": "https://x.test/" + p[1]})
                if rest == ["link"]: return self.send(200, {"link": "https://x.test/" + p[1]})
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
        DB.clear(); CALLS.clear()
        self.tmp = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.tmp, True)
        for i, o in (("ax-verify-a", "owner@x.com"), ("ax-verify-b", "owner@x.com"), ("ax-verify-c", "other@x.com")):
            DB[i] = {"owner": o, "status": "active", "users": [], "editors": [], "files": [{"path": "a.txt", "content_base64": base64.b64encode(b"hi").decode()}]}

    def run_sh(self, who, script, *args, cwd=None):
        e = dict(os.environ, AX_API_URL=self.url, AX_API_TOKEN="t-" + who, AX_USER_EMAIL=who + "@x.com", AX_POLL_INTERVAL="0")
        r = subprocess.run(["bash", S(script), *args], capture_output=True, text=True, encoding="utf-8", env=e, cwd=cwd or self.tmp)
        return r.returncode, r.stdout + r.stderr

    # ---- 보관 ----
    def test_01_list_shows_only_mine_with_counts(self):
        rc, out = self.run_sh("owner", "ax-archive.sh", "list")
        self.assertEqual(rc, 0, out)
        self.assertIn("ax-verify-a", out); self.assertIn("ax-verify-b", out); self.assertNotIn("ax-verify-c", out)
        self.assertIn("2개 / 최대 2개", out)

    def test_02_archive_asks_first_and_changes_nothing(self):
        rc, out = self.run_sh("owner", "ax-archive.sh", "archive", "ax-verify-a")
        self.assertEqual(rc, 2); self.assertIn("링크 접속이 막히고 개수에서 빠집니다. 데이터는 남습니다", out)
        self.assertEqual(DB["ax-verify-a"]["status"], "active")
        self.assertFalse([c for c in CALLS if c[0] == "POST"])

    def test_03_archive_then_unarchive_and_limit(self):
        rc, out = self.run_sh("owner", "ax-archive.sh", "archive", "ax-verify-a", "--yes")
        self.assertEqual(rc, 0, out); self.assertEqual(DB["ax-verify-a"]["status"], "archived"); self.assertIn("데이터는 그대로", out)
        self.assertIn("보관됨", self.run_sh("owner", "ax-archive.sh", "list")[1])
        DB["ax-verify-d"] = {"owner": "owner@x.com", "status": "active", "users": [], "editors": [], "files": []}   # 한도를 다시 채운다
        rc, out = self.run_sh("owner", "ax-archive.sh", "unarchive", "ax-verify-a")
        self.assertNotEqual(rc, 0); self.assertIn("2개까지", out); self.assertIn("ax-archive", out)
        self.assertEqual(DB["ax-verify-a"]["status"], "archived")
        DB["ax-verify-d"]["status"] = "archived"
        rc, out = self.run_sh("owner", "ax-archive.sh", "unarchive", "ax-verify-a")
        self.assertEqual(rc, 0, out); self.assertEqual(DB["ax-verify-a"]["status"], "active")

    def test_04_archive_errors_in_plain_words(self):
        rc, out = self.run_sh("owner", "ax-archive.sh", "archive", "ax-verify-c", "--yes")      # 남의 도구
        self.assertNotEqual(rc, 0); self.assertIn("내 도구가 아니거나 없는 도구", out); self.assertEqual(DB["ax-verify-c"]["status"], "active")
        rc, out = self.run_sh("owner", "ax-archive.sh", "archive", "ax-verify-none", "--yes")   # 없는 도구
        self.assertNotEqual(rc, 0); self.assertIn("없는 도구", out)
        rc, out = self.run_sh("owner", "ax-archive.sh", "archive", "bad name", "--yes"); self.assertNotEqual(rc, 0)
        self.run_sh("owner", "ax-archive.sh", "archive", "ax-verify-a", "--yes")
        rc, out = self.run_sh("owner", "ax-archive.sh", "archive", "ax-verify-a", "--yes"); self.assertEqual(rc, 0); self.assertIn("이미 보관", out)
        rc, out = self.run_sh("owner", "ax-archive.sh", "unarchive", "ax-verify-b"); self.assertEqual(rc, 0); self.assertIn("이미 쓰는 중", out)

    def test_05_editor_cannot_archive_and_no_delete_command(self):
        DB["ax-verify-a"]["editors"] = ["editor@x.com"]
        rc, out = self.run_sh("editor", "ax-archive.sh", "archive", "ax-verify-a", "--yes")
        self.assertNotEqual(rc, 0); self.assertIn("만든 사람만", out); self.assertEqual(DB["ax-verify-a"]["status"], "active")
        rc, out = self.run_sh("owner", "ax-archive.sh", "delete", "ax-verify-a"); self.assertNotEqual(rc, 0)
        self.assertFalse([c for c in CALLS if c[0] == "DELETE" or "/data" in c[1]])
        txt = (ROOT / "skills/ax-archive/SKILL.md").read_text(encoding="utf-8")
        body = txt.split("직원에게 S3, DB, API 같은 말을 하지 않는다.", 1)[1]
        self.assertIsNone(re.search(r"S3|DB|API|버킷|엔드포인트|DELETE", body))   # 직원 말만 쓴다(데이터 삭제 기능도 안내하지 않는다)

    # ---- 수정 권한 ----
    def test_10_edit_requires_confirmation_then_grants(self):
        rc, out = self.run_sh("owner", "ax-share.sh", "ax-verify-a", "edit", "editor@x.com")
        self.assertEqual(rc, 2); self.assertIn("모든 사람의 화면과 동작을 바꿀 수 있습니다", out); self.assertEqual(DB["ax-verify-a"]["editors"], [])
        rc, out = self.run_sh("owner", "ax-share.sh", "ax-verify-a", "edit", "editor@x.com", "--yes")
        self.assertEqual(rc, 0, out); self.assertEqual(DB["ax-verify-a"]["editors"], ["editor@x.com"]); self.assertNotIn("모든 사람의 화면", out)
        self.assertIn("editor@x.com", self.run_sh("owner", "ax-share.sh", "ax-verify-a", "list")[1])
        self.assertIn("수정 권한(1명", self.run_sh("owner", "ax-share.sh", "ax-verify-a", "list")[1])

    def test_11_use_mode_compatible_and_unedit_keeps_use(self):
        self.assertEqual(self.run_sh("owner", "ax-share.sh", "ax-verify-a", "add", "user@x.com")[0], 0)
        self.assertEqual(DB["ax-verify-a"]["users"], ["user@x.com"]); self.assertEqual(DB["ax-verify-a"]["editors"], [])
        self.run_sh("owner", "ax-share.sh", "ax-verify-a", "edit", "editor@x.com", "--yes")
        rc, out = self.run_sh("owner", "ax-share.sh", "ax-verify-a", "unedit", "editor@x.com"); self.assertEqual(rc, 0, out)
        self.assertEqual(DB["ax-verify-a"]["editors"], []); self.assertIn("editor@x.com", DB["ax-verify-a"]["users"])
        rc, out = self.run_sh("owner", "ax-share.sh", "ax-verify-a", "remove", "editor@x.com", "user@x.com"); self.assertEqual(rc, 0, out)
        self.assertEqual(DB["ax-verify-a"]["users"], [])

    def test_12_share_errors_in_plain_words(self):
        DB["ax-verify-a"]["editors"] = ["editor@x.com"]
        rc, out = self.run_sh("editor", "ax-share.sh", "ax-verify-a", "edit", "user@x.com", "--yes")   # 수정 권한자는 줄 수 없다
        self.assertNotEqual(rc, 0); self.assertIn("도구를 만든 사람만 바꿀 수 있습니다", out)
        rc, out = self.run_sh("owner", "ax-share.sh", "ax-verify-a", "edit", "not-an-email", "--yes")
        self.assertNotEqual(rc, 0); self.assertIn("이메일 형식이 아닙니다", out)
        self.assertFalse([c for c in CALLS if c[0] == "PUT"])
        self.run_sh("owner", "ax-archive.sh", "archive", "ax-verify-b", "--yes")
        rc, out = self.run_sh("owner", "ax-share.sh", "ax-verify-b", "add", "user@x.com"); self.assertNotEqual(rc, 0); self.assertIn("보관된 도구", out)

    # ---- 수정 권한자의 받기·올리기·배포, 오류 문구 ----
    def test_20_editor_pull_and_deploy_user_cannot(self):
        DB["ax-verify-a"]["editors"] = ["editor@x.com"]; DB["ax-verify-a"]["users"] = ["user@x.com"]
        rc, out = self.run_sh("editor", "ax-pull.sh", "ax-verify-a"); self.assertEqual(rc, 0, out)
        self.assertTrue(pathlib.Path(self.tmp, "ax-verify-a", "a.txt").exists())
        rc, out = self.run_sh("editor", "ax-deploy.sh", "ax-verify-a"); self.assertEqual(rc, 0, out); self.assertIn("https://x.test/ax-verify-a", out)
        rc, out = self.run_sh("user", "ax-pull.sh", "ax-verify-a"); self.assertNotEqual(rc, 0); self.assertIn("수정 권한을 요청하세요", out)
        shutil.copytree(pathlib.Path(self.tmp, "ax-verify-a"), pathlib.Path(self.tmp, "u", "ax-verify-a"))
        rc, out = self.run_sh("user", "ax-deploy.sh", "ax-verify-a", cwd=str(pathlib.Path(self.tmp, "u")))
        self.assertNotEqual(rc, 0); self.assertIn("수정 권한을 요청하세요", out)

    def test_21_archived_tool_message(self):
        DB["ax-verify-a"]["editors"] = ["editor@x.com"]; DB["ax-verify-a"]["status"] = "archived"
        rc, out = self.run_sh("editor", "ax-pull.sh", "ax-verify-a"); self.assertNotEqual(rc, 0); self.assertIn("보관된 도구라서 쓸 수 없습니다", out)
        os.makedirs(pathlib.Path(self.tmp, "ax-verify-a"))
        rc, out = self.run_sh("editor", "ax-deploy.sh", "ax-verify-a"); self.assertNotEqual(rc, 0); self.assertIn("보관된 도구라서 쓸 수 없습니다", out); self.assertIn("ax-archive", out)

    def test_22_create_limit_message_explains_count_and_archive(self):
        rc, out = self.run_sh("owner", "ax-create.sh", "ax-verify-new")
        self.assertNotEqual(rc, 0); self.assertIn("2개까지", out); self.assertIn("ax-archive", out); self.assertIn("데이터는 남습니다", out)
        self.assertNotIn("limit_exceeded", out)

    # ---- SKILL 문구가 스크립트와 어긋나지 않는지 ----
    def test_30_skills_reference_existing_scripts_and_flags(self):
        for sk in (ROOT / "skills").glob("*/SKILL.md"):
            txt = sk.read_text(encoding="utf-8")
            for name in re.findall(r"scripts/([\w.-]+\.(?:sh|py))", txt):
                self.assertTrue((ROOT / "scripts" / name).exists(), "%s → %s" % (sk, name))
        arch = (ROOT / "skills/ax-archive/SKILL.md").read_text(encoding="utf-8")
        for w in ("list", "archive <tool_id> --yes", "unarchive <tool_id>", "링크 접속이 막히고 개수에서 빠집니다. 데이터는 남습니다"):
            self.assertIn(w, arch)
        share = (ROOT / "skills/ax-share/SKILL.md").read_text(encoding="utf-8")
        for w in ("edit <이메일> [이메일...] --yes", "unedit", "모든 사람의 화면과 동작을 바꿀 수 있습니다"):
            self.assertIn(w, share)
        sh = (ROOT / "scripts/ax-share.sh").read_text(encoding="utf-8")
        for w in ("list|add|edit|unedit|remove|clear",): self.assertIn(w, sh)


if __name__ == "__main__":
    unittest.main(verbosity=2)
