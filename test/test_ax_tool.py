"""ax-tool.py 시험. 가짜 railway 명령과 임시 폴더만 쓴다(실제 계정·설정은 건드리지 않는다).
실행: python3 test/test_ax_tool.py"""
import http.server, json, os, pathlib, subprocess, sys, tempfile, threading, unittest, urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "scripts" / "ax-tool.py"
POOLER = "postgresql://postgres.abcd:FIXTUREpw123@aws-0-ap-northeast-2.pooler.supabase.com:%d/postgres"
FAKE = r'''#!%s
import json, os, sys
a = sys.argv[1:]; log = os.environ["FAKE_LOG"]; st = os.environ["FAKE_STATE"]
if a[:1] == ["whoami"]: print(os.environ.get("FAKE_WHOAMI", "{}")); sys.exit(int(os.environ.get("FAKE_LOGGED_OUT", "0")))
if a[:2] == ["variable", "set"]:
    open(log, "a").write(json.dumps({"args": a, "stdin": sys.stdin.read()}) + "\n"); sys.exit(0)
if a[:1] == ["list"]: print(json.dumps([{"id": "p1", "workspace": {"name": os.environ.get("FAKE_WORKSPACE", "developerrizz's Projects")}}])); sys.exit(0)
if a[:2] == ["variable", "list"]: print(os.environ.get("FAKE_VARS", "{}")); sys.exit(0)
if a[:2] == ["deployment", "list"]:
    rows = json.load(open(st)); print(json.dumps(rows))
    if rows and rows[0]["status"] == "BUILDING": rows[0]["status"] = os.environ.get("FAKE_END", "SUCCESS"); json.dump(rows, open(st, "w"))
    sys.exit(0)
if a[:1] == ["up"]:
    rows = json.load(open(st)); rows.insert(0, {"id": "new", "status": "BUILDING"}); json.dump(rows, open(st, "w")); sys.exit(0)
if a[:2] == ["domain", "list"]: print("{}"); sys.exit(0)
sys.exit(1)
''' % sys.executable


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.d = pathlib.Path(self.tmp.name).resolve()
        b = self.d / "bin"; b.mkdir(); (b / "railway").write_text(FAKE); (b / "railway").chmod(0o755)
        (self.d / "state.json").write_text("[]")
        self.env = {**os.environ, "PATH": "%s%s%s" % (b, os.pathsep, os.environ["PATH"]), "AX_RAILWAY_CONFIG": str(self.d / "rw.json"), "AX_NOTICE_FILE": str(self.d / "notice.json"),
                    "FAKE_LOG": str(self.d / "log"), "FAKE_STATE": str(self.d / "state.json"), "AX_POLL_SECONDS": "0.01", "AX_START_FILE": str(self.d / "start.json")}

    def tearDown(self): self.tmp.cleanup()

    def run_tool(self, *a, inp=None, **env):
        r = subprocess.run([sys.executable, str(TOOL), *map(str, a)], cwd=self.d, input=inp, capture_output=True, text=True, encoding="utf-8", env={**self.env, **env})
        self.assertNotIn("Traceback", r.stderr); self.assertNotIn("FIXTUREpw", r.stdout + r.stderr)
        return r.returncode, r.stdout + r.stderr

    def make(self, name, files):
        p = self.d / name
        for k, v in files.items(): (p / k).parent.mkdir(parents=True, exist_ok=True); (p / k).write_text(v, encoding="utf-8")
        return p

    def created(self):
        c, o = self.run_tool("create", "ax-demo-tool", "--owner", "Kim@Example.com"); self.assertEqual(c, 0, o)
        p = self.d / "ax-demo-tool"; j = p / "ax-tool.json"
        j.write_text(j.read_text(encoding="utf-8").replace("TODO: ", ""), encoding="utf-8")
        t = json.loads(j.read_text(encoding="utf-8")); t["purpose"] = "가격 비교"; t["dept"] = "영업"; j.write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")
        return p

    def link(self, p): (self.d / "rw.json").write_text(json.dumps({"projects": {str(p): {"name": "demo", "project": "p1", "service": "s"}}}))

    def check(self, p, *a, **env):
        c, o = self.run_tool("check", p, "--json", *a, **env); self.assertEqual(c, 0, o); return json.loads(o)

    # ---- 만들기
    def test_create(self):
        p = self.created(); all_text = "".join(f.read_text(encoding="utf-8", errors="ignore") for f in p.rglob("*") if f.is_file())
        self.assertNotIn("__TOOL_ID__", all_text); self.assertNotIn("__OWNER__", all_text)
        c, o = self.run_tool("create", "ax-demo-tool", "--owner", "a@b.co"); self.assertEqual(c, 1); self.assertIn("이미 같은 이름", o)
        s = self.check(p, "--offline")["stack"]; self.assertEqual((s["level"], s["framework"], s["stores"]), ("ok", "Vite + React + Express", ["PostgreSQL"]), s)
        self.assertEqual(self.run_tool("create", "Bad Name", "--owner", "a@b.co")[0], 1)
        self.assertEqual(self.run_tool("create", "ax-no-owner")[0], 1)

    # ---- 점검
    def test_stack_detection(self):
        cases = [
            ({"requirements.txt": "streamlit\nopenpyxl\n", "app.py": "import streamlit, openpyxl, sqlite3\n"}, "Python", "Streamlit", {"SQLite", "엑셀·CSV 파일"}),
            ({"package.json": '{"dependencies":{"express":"4","mysql2":"3"}}', "a.js": "x"}, "JavaScript", "Express", {"MySQL"}),
            ({"index.html": "<script>localStorage.setItem('a',1)</script>"}, "HTML 파일", None, {"브라우저 저장소(localStorage)"}),
            ({"appsscript.json": "{}", "a.gs": "SpreadsheetApp.getActive()"}, "Google Apps Script", None, {"구글 시트"}),
        ]
        for i, (files, lang, fw, stores) in enumerate(cases):
            s = self.check(self.make("c%d" % i, files), "--offline")["stack"]
            self.assertEqual((s["language"], s["framework"], set(s["stores"]), s["level"]), (lang, fw, stores, "convert"))

    def test_supabase_api_only_is_adjust(self):
        s = self.check(self.make("s", {"package.json": '{"dependencies":{"react":"19","vite":"8","express":"5","@supabase/supabase-js":"2"},"devDependencies":{"typescript":"5"}}'}), "--offline")["stack"]
        self.assertEqual(s["level"], "adjust")

    def test_other_frameworks_need_conversion(self):
        for i, (deps, want) in enumerate(((["next", "pg"], ["화면 틀: Next.js", "서버 틀: Next.js"]), (["react", "vite", "pg"], ["서버 틀: 없음"]), (["fastify", "pg"], ["서버 틀: Fastify"]), (["react", "react-scripts", "express", "pg"], ["화면 틀: Create React App"]))):
            s = self.check(self.make("f%d" % i, {"package.json": json.dumps({"dependencies": {k: "1" for k in deps}, "devDependencies": {"typescript": "5"}})}), "--offline")["stack"]
            self.assertEqual([x.split(" → ")[0] for x in s["convert"]], want)

    def test_railway_and_supabase_state(self):
        p = self.make("t", {"index.html": "x"})
        r = self.check(p)["railway"]; self.assertFalse(r["linked"]); self.assertFalse(r["deployed"]); self.assertIn("연결돼 있지 않습니다", r["note"])
        r = self.check(p, FAKE_LOGGED_OUT="1")["railway"]; self.assertIsNone(r["deployed"]); self.assertIn("로그인", r["note"])
        self.link(p); (self.d / "state.json").write_text('[{"id":"2","status":"FAILED"},{"id":"1","status":"SUCCESS"}]')
        r = self.check(p, FAKE_VARS=json.dumps({"DB": POOLER % 6543})); self.assertTrue(r["railway"]["deployed"]); self.assertEqual(r["railway"]["status"], "FAILED")
        self.assertEqual(r["supabase"]["deployed_app_uses"], "supabase-transaction")
        self.assertIn("6543", self.run_tool("check", p, FAKE_VARS=json.dumps({"DB": POOLER % 6543}))[1])

    def test_find_skips_noise(self):
        self.make("w/a", {"package.json": "{}"}); self.make("w/a/sub", {"package.json": "{}"}); self.make("w/node_modules/x", {"package.json": "{}"}); self.make("w/.h/x", {"package.json": "{}"})
        self.assertEqual(self.run_tool("find", self.d / "w")[1].split(), [str(self.d / "w" / "a")])

    # ---- 배포 준비와 배포
    def test_env_flow(self):
        p = self.created(); f = p / ".env.local"
        c, o = self.run_tool("env-init", p); self.assertEqual(c, 1); self.assertIn("DATABASE_URL 이 비어", o)
        self.assertIn("LOGIN_ISSUER 가 비어", o)
        if os.name != "nt": self.assertEqual(f.stat().st_mode & 0o777, 0o600)
        base = f.read_text(); self.run_tool("env-init", p); self.assertEqual(f.read_text(), base)
        f.write_text(base.replace("LOGIN_ISSUER=", "LOGIN_ISSUER=http://sso.example")); self.assertIn("https://", self.run_tool("env-check", p)[1])
        base = base.replace("LOGIN_ISSUER=", "LOGIN_ISSUER=https://sso.example/realms/x")
        fill = lambda url: f.write_text(base.replace("DATABASE_URL=", "DATABASE_URL=" + url))
        for url, msg in ((POOLER % 6543, "6543"), ("postgresql://postgres:FIXTUREpw@db.abcd.supabase.co:5432/postgres", "Direct"),
                         ("postgresql://postgres.a:[YOUR-PASSWORD]@aws-0-x.pooler.supabase.com:5432/postgres", "비밀번호 자리"), ("mysql://a:FIXTUREpw@h/d", "PostgreSQL")):
            fill(url); c, o = self.run_tool("env-check", p); self.assertEqual(c, 1, url); self.assertIn(msg, o)
            self.assertEqual(self.run_tool("env-push", p, "--service", "s")[0], 1)
        self.assertFalse((self.d / "log").exists())
        self.link(p); fill(POOLER % 5432); self.assertEqual(self.run_tool("env-check", p)[0], 0)
        c, o = self.run_tool("env-push", p, "--service", "s"); self.assertEqual(c, 0, o); self.assertNotIn("FIXTUREpw", o)
        rows = [json.loads(l) for l in (self.d / "log").read_text().splitlines()]; got = {r["args"][2]: r["stdin"] for r in rows}
        self.assertEqual(got["DATABASE_URL"], POOLER % 5432); self.assertEqual(got["LOGIN_ISSUER"], "https://sso.example/realms/x"); self.assertEqual(got["PORT"], "3000"); self.assertEqual(got["TOOL_ID"], "ax-demo-tool")
        self.assertNotIn("FIXTUREpw", json.dumps([r["args"] for r in rows]))

    def test_env_encode(self):
        p = self.created(); f = p / ".env.local"; self.run_tool("env-init", p)
        head, tail = (POOLER % 5432).split("FIXTUREpw123"); base = f.read_bytes().decode("utf-8").replace("LOGIN_ISSUER=", "LOGIN_ISSUER=https://sso.example/realms/x")
        fill = lambda url: f.write_bytes((base.replace("DATABASE_URL=", "DATABASE_URL=" + url) + "OTHER=a@b\r\n").encode("utf-8"))
        def value():
            text = f.read_bytes().decode("utf-8"); self.assertTrue(text.endswith("OTHER=a@b\r\n"))      # 다른 줄과 줄바꿈은 그대로다
            return next(l for l in text.splitlines() if l.startswith("DATABASE_URL="))[13:]
        for pw in ("FIXTUREpw@1", "FIXTUREpw:/?#[]", "@x.com:1/FIXTUREpw", "FIXTUREpw 1$&=+", "100%FIXTUREpw", "FIXTUREpw가!*'\"", "a%40@FIXTUREpw", "FIXTUREpw]"):
            fill(head + pw + tail); self.assertIn("env-encode", self.run_tool("env-check", p)[1], pw)
            c, o = self.run_tool("env-encode", p); self.assertEqual(c, 0, o); got = value()
            u = urllib.parse.urlsplit(got); self.assertEqual((urllib.parse.unquote(u.password), u.hostname, u.port), (pw, "aws-0-ap-northeast-2.pooler.supabase.com", 5432))
            self.assertEqual(self.run_tool("env-check", p)[0], 0); self.assertEqual(self.run_tool("env-encode", p)[0], 0); self.assertEqual(value(), got)      # 두 번 해도 같다
        fill('"' + head + "FIXTUREpw@1" + tail + '"'); self.assertEqual(self.run_tool("env-encode", p)[0], 0); self.assertEqual(value(), head + "FIXTUREpw%401" + tail)
        for url, msg in (("", "비어"), (head + "[YOUR-DATABASE-PASSWORD]" + tail, "비밀번호 자리"), (head + "[YOUR-PASSWORD]" + tail, "비밀번호 자리"), (head + "[FIXTUREpw]" + tail, "대괄호"),
                         (head + "FIXTUREpw@1", "주소의 일부"), ((POOLER % 5432) * 2, "두 번"), ("mysql://a:FIXTUREpw@h/d", "PostgreSQL")):
            fill(url); before = f.read_bytes(); c, o = self.run_tool("env-encode", p); self.assertEqual(c, 1, msg); self.assertIn(msg, o); self.assertEqual(f.read_bytes(), before)
        fill(head + "[FIXTUREpw]" + tail); self.assertEqual(self.run_tool("env-encode", p, "--keep-brackets")[0], 0); self.assertIn("%5BFIXTUREpw%5D", value())
        if os.name != "nt": self.assertEqual(f.stat().st_mode & 0o777, 0o600)

    def test_deploy(self):
        p = self.created()
        c, o = self.run_tool("deploy", p, "--service", "s"); self.assertEqual(c, 1); self.assertIn("연결돼 있지", o); self.link(p)
        c, o = self.run_tool("deploy", p, "--service", "s", FAKE_WORKSPACE="someone's Projects"); self.assertEqual(c, 1); self.assertIn("다른 작업 공간", o)
        self.assertEqual((self.d / "state.json").read_text(), "[]")      # 거부하면 아무것도 올리지 않는다
        c, o = self.run_tool("deploy", p, "--service", "s"); self.assertEqual(c, 0, o); self.assertIn("배포 완료", o)
        (self.d / "state.json").write_text('[{"id":"old","status":"SUCCESS"}]')
        c, o = self.run_tool("deploy", p, "--service", "s", FAKE_END="FAILED"); self.assertEqual(c, 1); self.assertIn("배포가 실패", o)
        (p / "db/migrations/002_bad.sql").write_text("CREATE TABLE a (b bigint REFERENCES c(id));")
        c, o = self.run_tool("deploy", p, "--service", "s"); self.assertEqual(c, 1); self.assertIn("R10", o)
        (p / "platform/gate.mjs").unlink(); c, o = self.run_tool("deploy", p, "--service", "s"); self.assertEqual(c, 1); self.assertIn("접속 잠금", o)

    def test_verify(self):
        p = self.created(); issuer = lambda v: (p / ".env.local").write_text("LOGIN_ISSUER=%s\n" % v)
        class H(http.server.BaseHTTPRequestHandler):
            locked = registered = True
            def log_message(self, *a): pass
            def do_GET(self):
                if self.path.startswith("/sso/"): self.send_response(200 if H.registered else 400)
                elif self.path == "/healthz" or not H.locked: self.send_response(200)
                else: self.send_response(303); self.send_header("Location", url + "/sso/auth?client_id=x")
                self.end_headers()
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%d" % s.server_port; verify = lambda: self.run_tool("verify", p, "--url", url)
        try:
            issuer(url + "/sso"); c, o = verify(); self.assertEqual(c, 0, o)
            H.registered = False; c, o = verify(); self.assertEqual(c, 1); self.assertIn("등록을 확인", o)
            H.registered = True; issuer("https://other.example"); self.assertEqual(verify()[0], 1)      # 엉뚱한 곳으로 보내면 실패
            issuer(url + "/sso"); H.locked = False; c, o = verify(); self.assertEqual(c, 1); self.assertIn("누구나", o)
        finally: s.shutdown(); s.server_close()
        self.assertEqual(self.run_tool("verify", p, "--url", "http://example.com")[0], 1)

    # ---- 화면만 있는 도구, 이원화, DB 구조
    def test_ui_only_split_and_schema(self):
        st = lambda n, f: self.check(self.make(n, f), "--offline")["stack"]
        s = st("ui1", {"index.html": "<table></table><script>const mockOrders = [{id:1}]</script>"})
        self.assertTrue(s["ui_only"]); self.assertTrue(s["mock_data"]); self.assertIn("저장 기능 없음", " ".join(s["convert"]))
        s = st("ui2", {"package.json": '{"dependencies":{"next":"16"},"devDependencies":{"typescript":"5"}}', "a.tsx": "export const A = 1"}); self.assertTrue(s["ui_only"]); self.assertFalse(s["mock_data"]); self.assertEqual(s["level"], "convert")
        s = st("two", {"requirements.txt": "streamlit\nopenpyxl\npsycopg2\n", "app.py": "import openpyxl, psycopg2"})
        self.assertTrue(s["split_data"]); self.assertFalse(s["ui_only"]); self.assertIn("데이터 이원화", " ".join(s["convert"]))
        for i, f in enumerate(({"s.sql": "CREATE TABLE a (id serial PRIMARY KEY, b_id int REFERENCES b(id));"}, {"schema.prisma": "id Int @id @default(autoincrement())\nb B @relation(fields: [bId], references: [id])"},
                               {"m.py": "b = db.Column(ForeignKey('b.id'))\nx = 'INTEGER PRIMARY KEY AUTOINCREMENT'"})):
            self.assertEqual(len(st("sc%d" % i, {"app.py": "x", **f})["schema"]), 2, f)
        self.assertEqual(st("sc9", {"app.py": "serial = 1  # references", "s.sql": "-- 물리 FOREIGN KEY 금지\nCREATE TABLE a (id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY);"})["schema"], [])
        for i, sql in enumerate(("id uuid PRIMARY KEY", "id serial PRIMARY KEY", '"id" integer NOT NULL')): self.assertEqual(st("id%d" % i, {"s.sql": "CREATE TABLE a (%s);" % sql, "app.py": "x"})["schema"], ["DB ID: uuid·int → bigint 순번"])

    # ---- 저장소에 저장
    def test_access(self):
        gh = self.d / "bin" / "gh"
        gh.write_text("""#!%s
import os, sys
if sys.argv[1:3] == ["auth", "status"]: sys.exit(int(os.environ.get("FAKE_GH_OUT", "0")))
if sys.argv[2] != "user/memberships/orgs/Glowup-Rizz-Official": sys.exit(9)
o = os.environ.get("FAKE_MEMBER", ""); print(o); sys.exit(0 if "state" in o else 1)
""" % sys.executable); gh.chmod(0o755)
        spaces = lambda *n: json.dumps({"workspaces": [{"id": "1", "name": x} for x in n]}); mine = spaces("me", "developerrizz's Projects"); active = '{"state":"active"}'
        def access(**e):
            c, o = self.run_tool("access", **{"FAKE_WHOAMI": mine, "FAKE_MEMBER": active, **e}); rows = o.splitlines(); self.assertEqual(len(rows), 3, o); return c, rows[0], rows[1], rows[2]
        c, g, r, s = access(); self.assertEqual(c, 0); self.assertIn("[됨]", g); self.assertIn("[됨]", r); self.assertIn("DevloperRizz", s)
        for env, i, msg in (({"FAKE_GH_OUT": "1"}, 1, "로그인이 필요"), ({"FAKE_MEMBER": '{"state":"pending"}'}, 1, "수락"), ({"FAKE_MEMBER": '{"message":"Not Found","status":"404"}'}, 1, "[초대 필요]"),
                            ({"FAKE_MEMBER": '{"message":"x","status":"403"}'}, 1, "[확인 못 함]"), ({"FAKE_MEMBER": ""}, 1, "[확인 못 함]"),
                            ({"FAKE_LOGGED_OUT": "1"}, 2, "로그인이 필요"), ({"FAKE_WHOAMI": spaces("me")}, 2, "[초대 필요]"), ({"FAKE_WHOAMI": "?"}, 2, "[확인 못 함]")):
            got = access(**env); self.assertEqual(got[0], 1, env); self.assertIn(msg, got[i])
        # 안내에 적힌 이름과 실제로 확인하는 이름이 같다
        for name in ("ax-start", "ax-deploy"):
            text = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            for x in ("developerrizz's Projects", "DevloperRizz"): self.assertIn(x, text)

    def test_save(self):
        gh, state, bare = self.d / "bin" / "gh", self.d / "repo.json", self.d / "remote.git"
        gh.write_text(r'''#!%s
import json, os, subprocess, sys
a = sys.argv[1:]; st, bare = %r, %r
if os.environ.get("FAKE_GH_OUT"): sys.exit(1)
if a[:2] == ["api", "user"]: print('{"login":"tester","id":7}'); sys.exit(0)
if a[:2] == ["repo", "view"]:
    if not os.path.exists(st): sys.exit(1)
    print(open(st).read()); sys.exit(0)
if a[:2] == ["repo", "create"]:
    if os.environ.get("FAKE_NO_ORG") or "--private" not in a: sys.exit(1)
    subprocess.run(["git", "init", "-q", "--bare", bare], check=True); open(st, "w").write('{"isPrivate": true}')
    sys.exit(subprocess.run(["git", "remote", "add", "origin", "https://github.com/" + a[2] + ".git"]).returncode)
sys.exit(0)
''' % (sys.executable, str(state), str(bare))); gh.chmod(0o755)
        cfg = self.d / "gitconfig"; cfg.write_text('[url "%s"]\n\tinsteadOf = https://github.com/test-org/ax-demo-tool.git\n' % bare)
        self.assertIn("`Glowup-Rizz-Official`", (ROOT / "skills/ax-save/SKILL.md").read_text(encoding="utf-8")); self.assertIn('"AX_GITHUB_ORG", "Glowup-Rizz-Official"', (ROOT / "scripts/ax-tool.py").read_text(encoding="utf-8"))  # 안내와 실제 저장 위치가 같다
        self.env.update(GIT_CONFIG_GLOBAL=str(cfg), GIT_CONFIG_NOSYSTEM="1", AX_GITHUB_ORG="test-org")
        g = lambda d, *a: subprocess.run(["git", *a], cwd=d, env=self.env, capture_output=True, text=True).stdout
        save = lambda *a, **e: self.run_tool("save", p, *a, **e)

        self.assertIn("ax-convert", self.run_tool("save", self.make("plain", {"index.html": "x"}))[1])
        p = self.created(); self.assertIn("로그인", save(FAKE_GH_OUT="1")[1])
        (p / ".env.local").write_text("DB_PASSWORD=FIXTUREpw-local\n")
        for name, text, msg in (("client_secret_1.json", "{}", "비밀 설정"), ("orders.xlsx", "x", "데이터 파일"), ("docs/x.md", POOLER % 5432, "DB 접속 주소"), ("docs/y.md", "AKIA" + "A" * 16, "서비스 키")):
            (p / name).write_text(text); c, o = save(); self.assertEqual(c, 1, name); self.assertIn(msg, o); self.assertNotIn("AKIA", o); (p / name).unlink()
        self.assertFalse(bare.exists()); c, o = save(FAKE_NO_ORG="1"); self.assertEqual(c, 1); self.assertIn("초대", o)
        c, o = save(); self.assertEqual(c, 0, o); self.assertIn("https://github.com/test-org/ax-demo-tool", o)
        files = g(bare, "ls-tree", "-r", "--name-only", "main").split(); self.assertIn("ax-tool.json", files); self.assertNotIn(".env.local", files)
        self.assertIn("7+tester@users.noreply.github.com", g(bare, "log", "main", "--format=%ae"))
        (p / "README.md").write_text("# 바뀜\n"); c, o = save("--message", "설명 고침"); self.assertEqual(c, 0, o); self.assertEqual(g(bare, "log", "main", "-1", "--format=%s").strip(), "설명 고침")
        self.assertEqual(save()[0], 0)                                   # 바뀐 것이 없어도 실패하지 않는다
        state.write_text('{"isPrivate": false}'); self.assertIn("비공개 저장소가 아니", save()[1]); state.write_text('{"isPrivate": true}')
        # 지운 비밀값도 예전 기록에 있으면 막는다
        (p / "docs/z.md").write_text(POOLER % 5432); g(p, "add", "-A"); g(p, "commit", "-qm", "a"); (p / "docs/z.md").unlink()
        c, o = save(); self.assertEqual(c, 1); self.assertIn("예전 기록", o)
        g(p, "reset", "-q", "--hard", "HEAD~1"); g(p, "remote", "set-url", "origin", "https://github.com/other/repo.git"); self.assertIn("다른 저장소", save()[1])
        g(p, "remote", "remove", "origin"); self.assertIn("같은 이름", save()[1])

    # ---- 첫 질문
    def test_first_question(self):
        hook = lambda d: self.run_tool("hook", inp=json.dumps({"cwd": str(d)})); f = self.d / "start.json"
        old = self.make("old", {"app.py": "import flask"})
        c, o = hook(self.d); self.assertEqual(c, 0); self.assertIn("만들어 둔 도구가 있나요", o)
        self.assertEqual(hook(self.d), (0, "")); f.write_text('{"asked": 1}'); self.assertIn("만들어 둔 도구", hook(self.d)[1])
        self.assertEqual(self.run_tool("answer", "maybe")[0], 1)
        self.assertEqual(self.run_tool("answer", "no")[0], 0); self.assertEqual(hook(self.d), (0, "")); self.assertEqual(hook(old), (0, ""))
        self.run_tool("answer", "yes"); self.assertEqual(hook(self.d), (0, "")); self.assertIn("AX 도구 점검", hook(old)[1])

    # ---- 세션 시작 알림
    def test_hook(self):
        self.run_tool("answer", "yes")
        hook = lambda d: self.run_tool("hook", inp=json.dumps({"cwd": str(d)}))
        p = self.make("old", {"app.py": "import flask"}); before = sorted(x.name for x in p.iterdir())
        c, o = hook(p); self.assertEqual(c, 0); self.assertIn("Python → TypeScript", o); self.assertIn("Railway", o)
        self.assertEqual(hook(p), (0, "")); self.assertEqual(sorted(x.name for x in p.iterdir()), before)
        self.assertEqual(hook(self.make("docs", {"a.txt": "x"})), (0, ""))
        g = self.make("repo", {"app.py": "x"}); subprocess.run(["git", "init", "-q"], cwd=g); subprocess.run(["git", "remote", "add", "origin", "https://example.com/x"], cwd=g)
        self.assertEqual(hook(g), (0, ""))
        ok = self.created(); self.link(ok); self.assertEqual(hook(ok), (0, ""))
        self.assertEqual(self.run_tool("hook", inp="not json")[0], 0)


if __name__ == "__main__": unittest.main()
