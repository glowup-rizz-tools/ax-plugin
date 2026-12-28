"""ax-tool.py 시험. 가짜 railway 명령과 임시 폴더만 쓴다(실제 계정·설정은 건드리지 않는다).
실행: python3 test/test_ax_tool.py"""
import base64, hashlib, http.server, io, json, os, pathlib, platform, re, shutil, subprocess, sys, tempfile, threading, unicodedata, unittest, urllib.parse, zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "scripts" / "ax-tool.py"
POOLER = "postgresql://postgres.abcd:FIXTUREpw123@aws-0-ap-northeast-2.pooler.supabase.com:%d/postgres"
FAKE = r'''#!%s
import json, os, sys
a = sys.argv[1:]; log = os.environ["FAKE_LOG"]; st = os.environ["FAKE_STATE"]
if a[:1] == ["whoami"]: print(os.environ.get("FAKE_WHOAMI", "{}")); sys.exit(int(os.environ.get("FAKE_LOGGED_OUT", "0")))
if a[:2] == ["variable", "set"]:
    open(log, "a").write(json.dumps({"args": a, "stdin": sys.stdin.read()}) + "\n"); sys.exit(0)
rec = lambda: open(log + ".rw", "a").write(json.dumps(a) + "\n")
made = open(log + ".rw").read() if os.path.exists(log + ".rw") else ""
if a[:1] == ["list"]:
    names = [x for x in os.environ.get("FAKE_PROJECTS", "").split(",") if x] + (["ax-demo-tool"] if '["init"' in made else [])
    svc = [{"node": {"id": "s1", "name": os.environ.get("FAKE_SERVICE", "ax-demo-tool")}}] if '["add"' in made or "FAKE_PROJECTS" in os.environ else []
    ws = {"name": os.environ.get("FAKE_WORKSPACE", "developerrizz's Projects")}
    print(json.dumps([{"id": "p1", "name": "demo", "workspace": ws}] + [{"id": "q" + str(i), "name": n, "workspace": ws, "services": {"edges": svc}} for i, n in enumerate(names)])); sys.exit(0)
if a[:2] == ["environment", "config"]: print(open(log + ".health").read() if os.path.exists(log + ".health") else '{"services": {}}'); sys.exit(0)
if a[:2] == ["environment", "edit"]:
    t = sys.stdin.read().strip(); ok = bool(t) and "FAKE_NO_COMMIT" not in os.environ; rec()
    if ok: open(log + ".health", "w").write(t)
    print(json.dumps({"staged": ok, "committed": ok})); sys.exit(0)
if a[:1] in (["init"], ["add"], ["link"]) or (a[:1] == ["domain"] and "--port" in a):
    if a[0] == os.environ.get("FAKE_RW_FAIL"): sys.exit(1)
    rec(); print('{"domain": "https://demo.up.railway.app"}' if a[0] == "domain" else "{}"); sys.exit(0)
if a[:2] == ["variable", "list"]: print(os.environ.get("FAKE_VARS") or ('{"TOOL_ID": "ax-demo-tool"}' if os.path.exists(log) and '"TOOL_ID"' in open(log).read() else "{}")); sys.exit(0)
if a[:2] == ["deployment", "list"]:
    rows = json.load(open(st)); print(json.dumps(rows))
    if rows and rows[0]["status"] == "BUILDING": rows[0]["status"] = os.environ.get("FAKE_END", "SUCCESS"); json.dump(rows, open(st, "w"))
    sys.exit(0)
if a[:1] == ["up"]:
    rows = json.load(open(st)); rows.insert(0, {"id": "new" + str(len(rows)), "status": "BUILDING"}); json.dump(rows, open(st, "w")); sys.exit(0)
if a[:2] == ["domain", "list"]: print(os.environ.get("FAKE_DOMAINS") or json.dumps({"domains": [{"domain": "demo.up.railway.app", "serviceDomainSuffix": "up.railway.app"}] if '["domain"' in made else []})); sys.exit(0)
sys.exit(1)
''' % sys.executable
FAKE_PNPM = r'''#!%s
import os, sys, time
if sys.argv[1] == "--version": sys.exit(not os.path.exists("package.json"))      # pnpm 은 실행한 폴더의 버전 고정을 따른다
name = sys.argv[1] if sys.argv[1] == "install" else sys.argv[-1]
open(os.environ["FAKE_LOG"] + ".pnpm", "a").write(os.path.basename(os.getcwd()) + ": " + " ".join(sys.argv[1:]) + "\n")
if name == os.environ.get("FAKE_PNPM_HANG"): time.sleep(20)
if name in os.environ.get("FAKE_PNPM_FAIL", "").split(): print("FAKE-%%s-ERROR" %% name); sys.exit(1)
''' % sys.executable


SHEETJS = "/*! xlsx.js (C) 2013-present SheetJS -- http://sheetjs.com */\nfunction w(e,t){f.writeFileSync(e,t);return Deno.writeFileSync(e,t)}"
RW_ME = json.dumps({"workspaces": [{"id": "1", "name": "developerrizz's Projects"}]})


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.d = pathlib.Path(self.tmp.name).resolve()
        b = self.d / "bin"; b.mkdir(); (b / "railway").write_text(FAKE); (b / "railway").chmod(0o755); (b / "pnpm").write_text(FAKE_PNPM); (b / "pnpm").chmod(0o755)
        (self.d / "state.json").write_text("[]")
        self.env = {**os.environ, "PATH": "%s%s%s" % (b, os.pathsep, os.environ["PATH"]), "AX_RAILWAY_CONFIG": str(self.d / "rw.json"), "AX_NOTICE_FILE": str(self.d / "notice.json"),
                    "FAKE_LOG": str(self.d / "log"), "FAKE_STATE": str(self.d / "state.json"), "AX_POLL_SECONDS": "0.01", "AX_START_FILE": str(self.d / "start.json"), "AX_DB_FILE": str(self.d / "db.env"),
                    "PYTHONDONTWRITEBYTECODE": "1"}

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
        j = p / "ax-tool.json"; t = json.loads(j.read_text(encoding="utf-8")); j.write_text(json.dumps({**t, "tool_id": "ax-todo-list", "purpose": "팀 Todo 관리"}, ensure_ascii=False), encoding="utf-8"); self.assertEqual(self.check(p, "--offline")["stack"]["level"], "ok")
        self.assertEqual(self.run_tool("create", "Bad Name", "--owner", "a@b.co")[0], 1)
        self.assertEqual(self.run_tool("create", "ax-no-owner")[0], 1)
        c, o = self.run_tool("create", "ax-later", "--owner", "TODO"); self.assertEqual(c, 0, o); c, o = self.run_tool("check", self.d / "ax-later"); self.assertIn("[R3]", o)      # 로그인을 기다리며 먼저 만들되 배포는 막는다

    # ---- 점검
    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, "권한으로 막을 수 없는 환경")
    def test_unreadable_folder_is_not_judged(self):
        p = self.make("locked", {"app.py": "import flask"}); p.chmod(0o100)
        try: c, o = self.run_tool("check", p, "--offline")
        finally: p.chmod(0o700)
        self.assertEqual(c, 1, o); self.assertIn("읽을 권한이 없습니다", o); self.assertNotIn("[표준]", o)

    def test_aside_guard_asks_for_permission_not_install(self):
        home = str(self.d / ".aside/runtime/home"); p = self.make("tool", {"app.py": "import flask"})
        for cmd in (("access",), ("save", p, "--name", "ax-guard"), ("merge", p), ("deploy", p, "--service", "web")):
            c, o = self.run_tool(*cmd, HOME=home, USERPROFILE=home); self.assertEqual(c, 1, o); self.assertIn("모두 허용", o); self.assertNotIn("설치해야", o)
            for w in ("이미 '모두 허용'", "새 작업", "Claude Code"): self.assertIn(w, o)
        self.assertFalse((p / ".git").exists())
        c, o = self.run_tool("check", p, HOME=home, USERPROFILE=home); self.assertIn("전환 필요", o); self.assertIn("폴더 연결: 확인 못 함", o); self.assertIn("모두 허용", o); self.assertIn("되돌리", o); self.assertNotIn("로그인이 필요", o)

    def test_create_refuses_aside_settings_folder(self):
        here = self.d / ".aside/u/3"; here.mkdir(parents=True)
        r = subprocess.run([sys.executable, str(TOOL), "create", "ax-hidden", "--owner", "a@example.com"], cwd=here, env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 1); self.assertIn("문서 폴더", r.stderr); self.assertEqual(list(here.iterdir()), [])
        c, o = self.run_tool("create", "ax-seen", "--owner", "a@example.com"); self.assertIn(str(self.d / "ax-seen"), o)

    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, "권한으로 막을 수 없는 환경")
    def test_find_continues_past_unreadable_folder(self):
        locked = self.make("locked", {"app.py": "import flask"}); tool = self.make("tool", {"app.py": "import flask"}); locked.chmod(0o100)
        try: c, o = self.run_tool("find", locked, tool)
        finally: locked.chmod(0o700)
        self.assertEqual(c, 0, o); self.assertIn(str(tool), o); self.assertIn("읽을 권한이 없습니다", o)
        inner = self.make("work/locked", {"app.py": "import flask"}); near = self.make("work/tool", {"app.py": "import flask"}); inner.chmod(0)
        try: c, o = self.run_tool("find", inner.parent)
        finally: inner.chmod(0o700)
        self.assertEqual(c, 0, o); self.assertIn(str(near), o)

    def test_broken_pnpm_is_reported_as_reinstall(self):
        p = self.created(); self.link(p); (self.d / "bin/pnpm").write_text("exec node pnpm.mjs\n")   # 설치 스크립트가 막힌 pnpm 은 첫 줄에 #! 가 없다
        r = subprocess.run([sys.executable, "-c", "import importlib.util,sys;s=importlib.util.spec_from_file_location('t',sys.argv[1]);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);import pathlib;print(m.code_problems(pathlib.Path(sys.argv[2])))", str(TOOL), str(p)], env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertIn("--allow-scripts=pnpm pnpm@12", r.stdout, r.stderr); self.assertNotIn("5분", r.stdout)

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

    def test_converted_tool_is_not_sent_back(self):
        p = self.created(); st = lambda: self.check(p, "--offline")["stack"]
        put = lambda f, t: ((p / f).parent.mkdir(parents=True, exist_ok=True), (p / f).write_text(t, encoding="utf-8"))
        put("scripts/import-legacy.mjs", "import { DatabaseSync } from 'node:sqlite';\n")       # ax-convert 가 만들라고 하는 옮기기 스크립트
        put("test/helpers/old.ts", "import { DatabaseSync } from 'node:sqlite';\nexport const sampleRows = [{ id: 1, db: DatabaseSync }];\n")
        put("test/order.test.ts", "const sampleOrders = [{ id: 1 }];\nexport default sampleOrders;\n")
        put("web/entities/memo/ui/MemoList.test.tsx", "const mockMemos = [{ id: 1 }];\nexport default mockMemos;\n")
        put("scripts/push-sales.py", "import openpyxl, sqlite3\n")      # 다른 컴퓨터에서 값을 보내는 프로그램
        s = st(); self.assertEqual((s["level"], s["stores"], s["review"]), ("ok", ["PostgreSQL"], []), s)
        put("web/shared/lib/theme.ts", "export const keep = (v: string) => localStorage.setItem('theme', v);\n")
        put("server/adapters/sheet.ts", "export const url = (id: string) => `https://sheets.googleapis.com/v4/spreadsheets.values/${id}`;\n")
        s = st(); self.assertEqual((s["level"], s["split_data"], len(s["review"])), ("ok", False, 2), s)
        put("server/services/export.ts", "import { writeFile } from 'node:fs/promises';\nimport ExcelJS from 'exceljs';\nexport const out = (b: string) => writeFile('/tmp/a.csv', b + ExcelJS);\n")
        s = st(); self.assertEqual((s["level"], len(s["review"])), ("ok", 3), s); (p / "server/services/export.ts").unlink()      # 표준 도구가 파일로 내보내는 것은 전환할 일이 아니다
        c, o = self.run_tool("check", p, "--offline"); self.assertIn("맞음", o); self.assertIn("직접 확인: 브라우저 저장소", o); self.assertNotIn("이원화", o)
        self.run_tool("answer", "yes"); self.link(p); self.assertEqual(self.run_tool("hook", inp=json.dumps({"cwd": str(p)})), (0, ""))
        (p / "pnpm-lock.yaml").unlink(); put("package-lock.json", "{}")                          # 표준 틀이면 점검에 걸려도 전환이 아니라 고칠 것으로 알린다
        s = st(); self.assertEqual((s["level"], len(s["review"]), s["adjust"]), ("adjust", 2, ["표준 점검 위반 2건"]), s)
        c, o = self.run_tool("check", p, "--offline"); self.assertIn("일부 고쳐야 함", o); self.assertIn("[R1] 필수 파일이 없습니다: pnpm-lock.yaml", o)
        gate = (p / "platform/gate.mjs").read_text(encoding="utf-8"); (p / "platform/gate.mjs").unlink(); self.assertEqual(st()["level"], "convert"); put("platform/gate.mjs", gate)      # 표준 틀이 아니면 예전처럼 알린다
        (p / "package-lock.json").unlink(); put("pnpm-lock.yaml", "x"); self.assertEqual(st()["level"], "ok"); put("server/repositories/old.ts", "import { DatabaseSync } from 'node:sqlite';\nexport const db = DatabaseSync;\n")
        s = st(); self.assertEqual(s["level"], "convert"); self.assertIn("데이터 이원화", " ".join(s["convert"]))      # 앱이 실제로 쓰면 그대로 잡는다
        (p / "server/repositories/old.ts").unlink()
        for f in ("server/repositories/import-old.ts", "server/repositories/test/old.ts"):      # 이름만 비슷한 앱 코드
            put(f, "import { DatabaseSync } from 'node:sqlite';\nexport const db = DatabaseSync;\n"); self.assertEqual(st()["level"], "convert", f); (p / f).unlink()
        pkg = json.loads((p / "package.json").read_text(encoding="utf-8")); del pkg["dependencies"]["pg"]; put("package.json", json.dumps(pkg))
        s = st(); self.assertEqual(s["level"], "convert", s); self.assertIn("저장 방식: 구글 시트", " ".join(s["convert"]))      # PostgreSQL 없이 시트에만 저장하면 전환 대상이다

    def test_unfinished_standard_check_is_not_ok(self):
        p = self.created(); empty = self.d / "empty"; empty.mkdir()
        self.assertIn("Node.js", " ".join(self.check(p, "--offline", PATH=str(empty))["stack"]["review"]))      # 점검하지 못한 것을 숨기지 않는다
        old = (p / "tsconfig.json").read_text(encoding="utf-8"); (p / "tsconfig.json").write_text("// 주석\n" + old, encoding="utf-8")
        s = self.check(p, "--offline")["stack"]; self.assertEqual((s["level"], len(s["violations"])), ("adjust", 1), s); self.assertIn("tsconfig.json", s["violations"][0])
        (p / "tsconfig.json").write_text(old, encoding="utf-8"); (p / "OWNERS").unlink(); (p / "OWNERS").mkdir()
        s = self.check(p, "--offline")["stack"]; self.assertEqual((s["level"], s["adjust"]), ("adjust", ["표준 점검이 중간에 멈춤"]), s)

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

    def test_find_html_tools(self):
        self.make("Documents", {"index.html": "x", "주문관리.html": "x", "a.txt": "x"}); self.make("Documents/정산", {"정산표.html": "x"}); self.make("Documents/저장한 글_files", {"frame.html": "x"}); self.make("Documents/사진", {"a.png": "x"})
        got = self.run_tool("find", self.d / "Documents")[1].splitlines(); root = self.d / "Documents"
        self.assertEqual([unicodedata.normalize("NFC", x) for x in got], [str(root / x) for x in ("index.html", "주문관리.html", "정산")])      # 문서 폴더 자체는 도구가 아니다
        self.make("업무", {"회의록 저장.html": "x"}); self.make("업무/ax-order", {"package.json": "{}"})
        self.assertEqual([unicodedata.normalize("NFC", x) for x in self.run_tool("find", self.d / "업무")[1].splitlines()], [str(self.d / "업무"), str(self.d / "업무/ax-order")])      # HTML 이 하나 있어도 안쪽 도구를 놓치지 않는다

    # ---- 배포 준비와 배포
    def test_env_flow(self):
        p = self.created(); f = p / ".env.local"
        c, o = self.run_tool("env-init", p); self.assertEqual(c, 1); self.assertIn("DATABASE_URL 이 비어", o)
        self.assertNotIn("LOGIN_ISSUER", o)      # 로그인 등록은 배포한 뒤 개발팀이 한다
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
        for v, msg in (({"TOOL_ID": "ax-other"}, "덮어쓰지"), ({"TOOL_ID": "ax-demo-tool", "DATABASE_URL": "other"}, "--replace-db")): c, o = self.run_tool("env-push", p, "--service", "s", FAKE_VARS=json.dumps(v)); self.assertEqual(c, 1, o); self.assertIn(msg, o); self.assertFalse((self.d / "log").exists())
        same = POOLER % 5432; other = lambda url: self.run_tool("env-push", p, "--service", "s", FAKE_VARS=json.dumps({"TOOL_ID": "ax-demo-tool", "DATABASE_URL": url}))
        for url in (same.replace("postgres.abcd", "postgres.efgh"), same.replace("ap-northeast-2", "us-east-1"), same + "2", same.replace("postgres.abcd", "postgres")): c, o = other(url); self.assertEqual(c, 1, url); self.assertIn("--replace-db", o); self.assertFalse((self.d / "log").exists())
        for url in (same.replace("FIXTUREpw123", "FIXTUREpw-old"), same.replace("FIXTUREpw123", "FIXTUREpw@:/1")): c, o = other(url); self.assertEqual(c, 0, o); self.assertIn("DATABASE_URL", o); (self.d / "log").unlink()      # 비밀번호만 바뀌었으면 묻지 않는다
        self.env["FAKE_PNPM_FAIL"] = "db:check"; c, o = other(same.replace("FIXTUREpw123", "FIXTUREpw-new")); self.assertEqual(c, 1, o); self.assertIn("부서 DB 에 연결하지 못해", o); self.assertFalse((self.d / "log").exists())      # 이 컴퓨터에 옛 비밀번호가 남아 있다
        c, o = other(same); self.assertEqual(c, 0, o); (self.d / "log").unlink(); del self.env["FAKE_PNPM_FAIL"]
        pnpm = self.d / "bin/pnpm"; keep = pnpm.read_text(); pnpm.write_text("#!/nonexistent/pnpm\n"); c, o = other(same.replace("FIXTUREpw123", "FIXTUREpw-new")); self.assertEqual(c, 1, o); self.assertIn("pnpm", o); self.assertNotIn("비밀번호를 다시", o); self.assertFalse((self.d / "log").exists()); pnpm.write_text(keep)
        c, o = self.run_tool("env-push", p, "--service", "s"); self.assertEqual(c, 0, o); self.assertNotIn("FIXTUREpw", o)
        rows = [json.loads(l) for l in (self.d / "log").read_text().splitlines()]; got = {r["args"][2]: r["stdin"] for r in rows}
        self.assertEqual(got["DATABASE_URL"], POOLER % 5432); self.assertEqual(got["LOGIN_ISSUER"], "https://sso.example/realms/x"); self.assertEqual(got["PORT"], "3000"); self.assertEqual(got["TOOL_ID"], "ax-demo-tool")
        self.assertNotIn("FIXTUREpw", json.dumps([r["args"] for r in rows]))

    def test_link_is_found_in_korean_folder(self):
        old, new = (unicodedata.normalize(x, "업무도구") for x in ("NFD", "NFC")); (self.d / old).mkdir()
        if not (self.d / new).exists(): self.skipTest("표기가 다르면 다른 폴더인 컴퓨터")
        shutil.move(str(self.created()), str(self.d / old)); f = self.d / old / "ax-demo-tool/.env.local"; f.write_text("DATABASE_URL=" + POOLER % 5432)
        for a, b in ((old, new), (new, old)): self.link(self.d / a / "ax-demo-tool"); c, o = self.run_tool("env-push", self.d / b / "ax-demo-tool", "--service", "s"); self.assertEqual(c, 0, o)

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
        only = self.d / "only"; only.mkdir()
        for x in ("node", "railway"): (only / x).symlink_to(shutil.which(x, path=self.env["PATH"]))
        c, o = self.run_tool("deploy", p, "--service", "s", PATH=str(only)); self.assertEqual(c, 1); self.assertIn("pnpm 이 없거나 실행되지 않습니다", o)
        for name, msg in (("install", "설치"), ("typecheck", "타입 검사"), ("test", "테스트")):
            c, o = self.run_tool("deploy", p, "--service", "s", FAKE_PNPM_FAIL=name); self.assertEqual(c, 1, o); self.assertIn(msg, o); self.assertIn("FAKE-%s-ERROR" % name, o)
        c, o = self.run_tool("deploy", p, "--service", "s", FAKE_PNPM_HANG="test", AX_CHECK_SECONDS="1"); self.assertEqual(c, 1, o); self.assertIn("끝나지 않았습니다", o)
        self.assertEqual((self.d / "state.json").read_text(), "[]")      # 거부하면 아무것도 올리지 않는다
        log = self.d / "log.pnpm"; log.unlink(); c, o = self.run_tool("deploy", p, "--service", "s"); self.assertEqual(c, 0, o); self.assertIn("배포 완료", o)
        self.assertEqual(log.read_text().splitlines(), ["ax-demo-tool: " + x for x in ("install --frozen-lockfile", "run --silent typecheck", "run --silent test")])      # 이미지와 똑같이 설치해 본다
        self.assertIn("RUN pnpm install --frozen-lockfile\n", (p / "Dockerfile").read_text(encoding="utf-8"))
        (self.d / "state.json").write_text('[{"id":"old","status":"SUCCESS"}]')
        c, o = self.run_tool("deploy", p, "--service", "s"); self.assertEqual(c, 1); self.assertIn("덮어쓰지 않았습니다", o)      # 이 도구의 서비스인지 알 수 없다
        c, o = self.run_tool("deploy", p, "--service", "s", FAKE_END="FAILED", FAKE_VARS='{"TOOL_ID": "ax-demo-tool"}'); self.assertEqual(c, 1); self.assertIn("배포가 실패", o)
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
        self.assertTrue(s["ui_only"]); self.assertTrue(s["mock_data"]); self.assertIn("저장하는 코드를 찾지 못함", " ".join(s["convert"])); self.assertNotIn("엑셀", " ".join(s["convert"]))
        s = st("ui2", {"package.json": '{"dependencies":{"next":"16"},"devDependencies":{"typescript":"5"}}', "a.tsx": "export const A = 1"}); self.assertTrue(s["ui_only"]); self.assertFalse(s["mock_data"]); self.assertEqual(s["level"], "convert")
        far = "<script>" + "x" * 300_000 + "\nlocalStorage.setItem('a', 1)</script>"      # 저장하는 코드가 큰 파일의 뒤쪽에 있다
        for n, files, store in (("far", {"index.html": far}, "브라우저 저장소(localStorage)"), ("json1", {"package.json": '{"dependencies":{"express":"5"}}', "server.js": "import { writeFileSync } from 'fs';\nwriteFileSync('orders.json', JSON.stringify(rows))"}, "JSON 파일"),
                                ("json2", {"app.py": "import streamlit, json\njson.dump(rows, f)"}, "JSON 파일"), ("csv", {"app.py": "import streamlit, csv\ncsv.writer(f).writerow(r)"}, "엑셀·CSV 파일")):
            s = st(n, files); self.assertEqual((s["stores"], s["ui_only"]), ([store], False), n)
        for n, files in (("x1", {"app.py": "import streamlit\ndf = pd.read_excel('a.xlsx')\nprint(json.dumps(df))"}), ("x2", {"index.html": "<script src='xlsx.full.min.js'></script><script>XLSX.writeFile(book, 'a.xlsx')</script>", "xlsx.full.min.js": SHEETJS}), ("x3", {"index.html": "<script>%s</script><script>XLSX.writeFile(book, 'a.xlsx')</script>" % SHEETJS})):
            s = st(n, files); self.assertTrue(s["ui_only"], n); self.assertIn("엑셀이나 CSV 를 읽거나 내보내는 코드는 있음", " ".join(s["convert"]))      # 저장하는 것이 아닐 수 있으므로 단정하지 않는다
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
if sys.argv[1] == "auth": sys.exit(1)   # 쓰지 않는 계정 하나만 만료돼도 gh auth status 는 1로 끝난다
if os.environ.get("FAKE_GH_OUT"): sys.exit(4)
if sys.argv[2] != "user/memberships/orgs/Glowup-Rizz-Official": sys.exit(9)
o = os.environ.get("FAKE_MEMBER", ""); print(o); sys.exit(0 if "state" in o else 1)
""" % sys.executable); gh.chmod(0o755)
        spaces = lambda *n: json.dumps({"workspaces": [{"id": "1", "name": x} for x in n]}); mine = spaces("me", "developerrizz's Projects")
        run = lambda **e: self.run_tool("access", **{"FAKE_WHOAMI": mine, "FAKE_MEMBER": '{"state":"active"}', **e})
        github = (({"FAKE_GH_OUT": "1"}, "로그인이 필요"), ({"FAKE_MEMBER": '{"message":"Bad credentials","status":"401"}'}, "로그인이 필요"), ({"FAKE_MEMBER": '{"state":"pending"}'}, "수락"),
                  ({"FAKE_MEMBER": '{"message":"Not Found","status":"404"}'}, "[다른 계정]"), ({"FAKE_MEMBER": '{"message":"Not Found","status":"404"}'}, "Join"), ({"FAKE_MEMBER": '{"message":"Not Found","status":"404"}'}, "개인 계정"),
                  ({"FAKE_MEMBER": '{"state":"?"}'}, "[확인 못 함]"), ({"FAKE_MEMBER": '{"message":"x","status":"403"}'}, "[확인 못 함]"), ({"FAKE_MEMBER": ""}, "[확인 못 함]"))
        db = self.d / "db.env"; db.write_text("DATABASE_URL=" + POOLER % 5432)
        c, o = run(FAKE_MEMBER='{"state":"active","user":{"login":"dept-shared"}}'); self.assertEqual(c, 0, o); self.assertIn("dept-shared", o); self.assertIn("개인 계정", o)      # 예전에 쓰던 공통 계정도 회사 조직의 멤버다
        c, o = run(); self.assertEqual(c, 0, o); self.assertEqual(o.count("[됨]"), 3, o); self.assertNotIn("FIXTURE", o); self.assertNotIn("postgres", o)
        for e, msg in github: c, o = run(**e); self.assertEqual(c, 1, e); self.assertIn(msg, o); self.assertNotIn("초대를 요청", o); self.assertNotIn("초대되지 않은", o)      # 초대는 끝난 것으로 본다
        for e, msg in (({"FAKE_LOGGED_OUT": "1"}, "Log in using email"), ({"FAKE_WHOAMI": spaces("me")}, "[다른 계정]"), ({"FAKE_WHOAMI": "?"}, "[확인 못 함]")):
            c, o = run(**e); self.assertEqual(c, 1, e); self.assertIn(msg, o.splitlines()[1])
        db.unlink(); c, o = run(); self.assertEqual(c, 1, o); self.assertIn("부서 DB", o.splitlines()[2])
        # 안내에 적힌 이름과 실제로 확인하는 이름이 같다
        text = (ROOT / "skills/ax-deploy/SKILL.md").read_text(encoding="utf-8")
        for x in ("developerrizz's Projects", "DevloperRizz"): self.assertIn(x, text)
        for s in (ROOT / "skills").glob("*/SKILL.md"): self.assertNotRegex(s.read_text(encoding="utf-8"), r"초대해 주세요|초대를 요청하는 글을 만들어|초대 요청 글을 만들어|초대가 없으면", s)

    def test_version_is_a_date(self):
        a = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"]; b = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))["plugins"][0]["version"]
        self.assertEqual(a, b); self.assertRegex(a, r"^[2-9]\d\.([1-9]|1[0-2])\.[1-9]\d*$")      # 연도.월.그달 순번

    def test_skills_tell_aside_how_to_find_programs(self):
        for f in sorted((ROOT / "skills").glob("*/SKILL.md")):
            t = f.read_text(encoding="utf-8")
            if f.parent.name != "ax-aside" and any(x in t for x in ("CLAUDE_PLUGIN_ROOT", "`pnpm ", "`railway ", "`gh ")): self.assertIn("/scripts/env.sh", t, f)

    def test_words_for_employees_stay_plain(self):
        skills = sorted((ROOT / "skills").glob("*/SKILL.md")); readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for f in skills:
            if f.parent.name != "ax-aside": self.assertIn("`COMMON.md`", f.read_text(encoding="utf-8"), f)
        self.assertIn("스킬 개수(%d개)" % len(skills), readme)
        for text in (readme, (ROOT / "docs/05-troubleshooting.md").read_text(encoding="utf-8")):
            top = text.split("\n---\n")[0]; self.assertNotEqual(top, text)
            for word in ("repo", "저장소", "브랜치", "커밋", "빌드", "스키마", "마이그레이션", "환경 변수", "표준 점검", "타입 검사", "토큰", "DB"): self.assertNotIn(word, re.sub(r"https?://\S+", "", top), word)

    def test_first_run_waits_only_for_login(self):
        read = lambda n: (ROOT / "skills" / n / "SKILL.md").read_text(encoding="utf-8")
        for f in (ROOT / "skills").glob("*/SKILL.md"): self.assertNotIn("처음에 한꺼번에 묻기", f.read_text(encoding="utf-8"), f)
        self.assertIn("직원이 하는 일은 로그인뿐", read("ax-start")); self.assertIn("**본인만.**", read("ax-convert"))
        self.assertIn("쓰는 분들에게 바로 반영할까요?", read("ax-create"))      # 이미 쓰는 도구는 동료 화면이 바뀌므로 묻는다

    @unittest.skipIf(os.name == "nt", "Windows 의 경로는 다르다")
    def test_programs_are_found_with_aside_path(self):
        b = self.d / ".local" / "bin"; b.mkdir(parents=True)
        for n in ("gh", "railway"): (b / n).write_text("#!/bin/sh\nexit 4\n"); (b / n).chmod(0o755)
        env = {**self.env, "HOME": str(self.d), "PATH": "/usr/bin:/bin"}
        r = subprocess.run(["/bin/bash", str(ROOT / "scripts/run-py.sh"), "ax-tool.py", "access"], env=env, capture_output=True, text=True)
        self.assertNotIn("설치해야 합니다", r.stdout, r.stderr); self.assertEqual(r.stdout.count("로그인이 필요합니다"), 2, r.stdout)
        # 셸마다 source 한 파일의 위치를 아는 방법이 다르다. 원래 PATH 가 앞에 남아 Aside 의 Node 가 먼저 잡힌다
        for sh in filter(shutil.which, ("bash", "zsh")):
            r = subprocess.run([shutil.which(sh), "-c", '. "$1" && printf "%s\n%s" "$CLAUDE_PLUGIN_ROOT" "$PATH"', sh, str(ROOT / "scripts/env.sh")], env=env, cwd="/", capture_output=True, text=True)
            root, path = r.stdout.split("\n"); self.assertEqual(root, str(ROOT), sh); self.assertTrue(path.startswith("/usr/bin:/bin:" + str(b)), path)

    @unittest.skipIf(os.name == "nt", "Windows 의 경로는 다르다")
    def test_newly_installed_pnpm_is_used_first(self):
        old, npm, mine, guard = self.d / "old", self.d / ".aside/runtime/bin", self.d / ".local/bin", self.d / ".aside/runtime/home/.local/bin"
        def put(d, *names):
            d.mkdir(parents=True, exist_ok=True)
            for n in names: (d / n).write_text("#!/bin/sh\n"); (d / n).chmod(0o755)
        def show(*path):      # 두 번 불러와도 PATH 가 늘지 않는다
            r = subprocess.run(["/bin/bash", "-euc", '. "$1"; a=$PATH; . "$1"; [ "$a" = "$PATH" ]; echo "$PATH"; echo "${NPM_CONFIG_PREFIX-}"; command -v pnpm; command -v node', "x", str(ROOT / "scripts/env.sh")],
                               env={"HOME": str(self.d), "PATH": ":".join(map(str, path)) + ":/usr/bin:/bin"}, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr); return r.stdout.splitlines()
        put(old, "pnpm", "npm", "node"); put(npm, "npm", "node")
        path, prefix, pnpm, node = show(npm, old); self.assertEqual((prefix, pnpm, node), (str(self.d / ".local"), str(old / "pnpm"), str(npm / "node")))
        self.assertIn(str(mine), path.split(":"))      # 아직 없는 폴더도 넣어야 설치한 바로 그 명령에서 찾는다
        put(guard, "pnpm"); self.assertEqual(show(npm, old)[2], str(guard / "pnpm"))      # '확인받기' 권한에서 설치한 것
        put(mine, "pnpm"); self.assertEqual(show(npm, old)[2:], [str(mine / "pnpm"), str(npm / "node")])
        path, prefix, pnpm, node = show(old); self.assertEqual((prefix, pnpm, node), ("", str(mine / "pnpm"), str(old / "node")))      # Aside 가 아닐 때

    def fake_github(self, name):
        """가짜 gh 와, github.com/test-org 를 대신하는 임시 폴더. (저장소 상태 파일, 원격 저장소, git 실행 함수)를 돌려준다."""
        gh, state, remotes = self.d / "bin" / "gh", self.d / "repo.json", self.d / "remotes"
        gh.write_text(r'''#!%s
import json, os, subprocess, sys
a = sys.argv[1:]; st, remotes = %r, %r
if os.environ.get("FAKE_GH_OUT"): sys.exit(1)
if a[:2] == ["api", "user"]: print('{"login":"tester","id":7}'); sys.exit(0)
log = lambda name: open(st + "." + name, "a").write(json.dumps(a, ensure_ascii=False) + "\n")
opt = lambda n: a[a.index(n) + 1]
seen = lambda name: os.path.exists(st + "." + name)
def sh(*c):
    r = subprocess.run(["git", "--git-dir", bare(), *c], capture_output=True, text=True)
    if r.returncode: sys.exit(1)
    return r.stdout.strip()
def bare(): return remotes + "/" + opt("--repo").split("/")[1] + ".git"
if a[:3] == ["api", "--paginate", "user/teams"] and os.environ.get("FAKE_NO_TEAMS"): sys.exit(1)
if a[:3] == ["api", "--paginate", "user/teams"]: print(os.environ.get("FAKE_TEAMS", "sales")); sys.exit(0)
if a[0] == "api" and "/teams/" in " ".join(a):
    if "PUT" not in a: sys.exit(0 if seen("team") and a[-1] in open(st + ".team").read() else 1)
    if os.environ.get("FAKE_NO_TEAM"): sys.exit(1)
    log("team"); sys.exit(0)
if a[:2] == ["pr", "list"]: print("7" if seen("pr") else ""); sys.exit(0)
if a[:2] == ["pr", "create"]: log("pr"); sys.exit(0)
if a[:2] == ["pr", "merge"]:
    if os.environ.get("FAKE_NO_MERGE"): sys.exit(1)
    head = sh("rev-parse", "refs/heads/" + "work"); assert "--merge" in a and opt("--match-head-commit") == head
    new = sh("-c", "user.name=gh", "-c", "user.email=g@h", "commit-tree", "-p", "refs/heads/main", "-p", head, "-m", "merge", head + "^{tree}")
    sh("update-ref", "refs/heads/main", new); os.rename(st + ".pr", st + ".merged"); sys.exit(0)
if a[:2] == ["run", "list"]:
    if os.environ.get("FAKE_RUN") == "offline": sys.exit(1)
    log("run"); ends = os.environ.get("FAKE_RUN", "success"); n = len(open(st + ".run").read().splitlines())
    tries = 1 + (len(open(st + ".rerun").read().splitlines()) if seen("rerun") else 0)
    if seen("lag"): os.remove(st + ".lag"); tries -= 1
    elif tries > 1: ends = os.environ.get("FAKE_RERUN", ends)
    going = n %% 2 and "FAKE_RUN_DONE" not in os.environ
    print(json.dumps([] if ends == "none" else [{"databaseId": 5, "attempt": tries, "url": "https://github.com/x/actions/runs/5", "status": "in_progress" if going else "completed", "conclusion": "" if going else ends}])); sys.exit(0)
if a[:2] == ["run", "rerun"]: log("rerun"); open(st + ".lag", "w").close(); sys.exit(0)
if a[:2] == ["run", "view"]: print("FAKE-DEPLOY-ERROR"); sys.exit(0)
if a[:2] == ["issue", "list"]: print(open(st + ".issues").read() if seen("issues") else "[]"); sys.exit(0)
if a[:2] == ["issue", "create"]:
    if os.environ.get("FAKE_NO_ISSUE"): sys.exit(1)
    log("issue"); open(st + ".issues", "w").write(json.dumps([{"title": opt("--title"), "url": "https://github.com/x/issues/1", "state": "OPEN"}])); print("https://github.com/x/issues/1"); sys.exit(0)
if a[:2] in (["issue", "comment"], ["issue", "reopen"]): log("answer"); sys.exit(0)
if a[:2] == ["repo", "edit"]: log("edit"); sys.exit(0)
if a[:2] == ["repo", "view"]:
    if not os.path.exists(st): sys.exit(1)
    print(open(st).read()); sys.exit(0)
if a[:2] == ["repo", "create"]:
    if os.environ.get("FAKE_NO_ORG") or "--private" not in a: sys.exit(1)
    subprocess.run(["git", "init", "-q", "--bare", remotes + "/" + a[2].split("/")[1] + ".git"], check=True); open(st, "w").write('{"isPrivate": true}')
    sys.exit(subprocess.run(["git", "remote", "add", "origin", "https://github.com/" + a[2] + ".git"]).returncode)
sys.exit(0)
''' % (sys.executable, str(state), str(remotes))); gh.chmod(0o755)
        cfg = self.d / "gitconfig"; cfg.write_text('[url "%s/"]\n\tinsteadOf = https://github.com/test-org/\n' % remotes)
        self.env.update(GIT_CONFIG_GLOBAL=str(cfg), GIT_CONFIG_NOSYSTEM="1", AX_GITHUB_ORG="test-org")
        return state, remotes / (name + ".git"), lambda d, *a: subprocess.run(["git", *a], cwd=d, env=self.env, capture_output=True, text=True).stdout

    def test_save(self):
        self.assertIn("`Glowup-Rizz-Official`", (ROOT / "skills/ax-save/SKILL.md").read_text(encoding="utf-8")); self.assertIn('"AX_GITHUB_ORG", "Glowup-Rizz-Official"', (ROOT / "scripts/ax-tool.py").read_text(encoding="utf-8"))  # 안내와 실제 저장 위치가 같다
        state, bare, g = self.fake_github("ax-demo-tool"); save = lambda *a, **e: self.run_tool("save", p, *a, **e)

        p = self.created(); self.assertIn("로그인", save(FAKE_GH_OUT="1")[1])
        (p / ".env.local").write_text("DB_PASSWORD=FIXTUREpw-local\n")
        for name, text, msg in (("client_secret_1.json", "{}", "비밀 설정"), ("orders.xlsx", "x", "데이터 파일"), ("browser-data-localhost-1.json", "{}", "데이터 파일"), ("docs/x.md", POOLER % 5432, "DB 접속 주소"), ("docs/y.md", "AKIA" + "A" * 16, "서비스 키")):
            (p / name).write_text(text); c, o = save(); self.assertEqual(c, 1, name); self.assertIn(msg, o); self.assertNotIn("AKIA", o); (p / name).unlink()
        c, o = save("--name", "ax-other"); self.assertEqual(c, 1); self.assertIn("ax-tool.json", o)      # 적은 이름을 말없이 무시하지 않는다
        self.assertFalse(bare.exists()); c, o = save(FAKE_NO_ORG="1"); self.assertEqual(c, 1); self.assertIn("access", o); self.assertIn("개발팀", o)
        c, o = save(); self.assertEqual(c, 0, o); self.assertIn("https://github.com/test-org/ax-demo-tool", o); self.assertNotIn("주의", o)
        team = pathlib.Path(str(state) + ".team"); self.assertIn("teams/dev/", team.read_text()); self.assertIn("orgs/test-org/teams/sales/repos/test-org/ax-demo-tool", team.read_text()); self.assertIn("permission=push", team.read_text())      # 같은 팀 동료도 연다
        c, o = save(FAKE_NO_TEAM="1"); self.assertEqual(c, 0, o); self.assertNotIn("주의", o); self.assertEqual(len(team.read_text().splitlines()), 1 + 1)      # 이미 열려 있으면 권한을 다시 쓰지 않는다
        team.unlink(); c, o = save(FAKE_NO_TEAM="1"); self.assertEqual(c, 0, o); self.assertIn("팀(dev, sales)", o); self.assertIn("부서 팀", save(FAKE_NO_TEAMS="1")[1]); self.assertIn("개발팀", o)
        team.unlink(missing_ok=True); c, o = save(FAKE_TEAMS=""); self.assertEqual(c, 0, o); self.assertNotIn("주의", o)      # 팀이 없는 사람도 저장한다
        team.unlink(); c, o = save(FAKE_TEAMS="sales\npb\ndev"); self.assertEqual(c, 0, o); self.assertNotIn("sales", team.read_text()); self.assertNotIn("pb", team.read_text())      # 개발팀 계정은 여러 팀에 들어 있어 저장할 때마다 전 부서에 열리면 안 된다
        self.assertEqual(g(bare, "ls-tree", "-r", "--name-only", "main"), "")      # 저장만으로는 배포하는 곳(main)에 들어가지 않는다
        files = g(bare, "ls-tree", "-r", "--name-only", "work").split(); self.assertIn("ax-tool.json", files); self.assertNotIn(".env.local", files)
        self.assertEqual(set(g(bare, "log", "work", "--format=%ae").split()), {"7+tester@users.noreply.github.com"})
        (p / "README.md").write_text("# 바뀜\n"); c, o = save("--message", "설명 고침"); self.assertEqual(c, 0, o); self.assertEqual(g(bare, "log", "work", "-1", "--format=%s").strip(), "설명 고침")
        c, o = save(); self.assertEqual(c, 0); self.assertNotIn("주의", o)      # 바뀐 것이 없어도 실패하지 않는다
        (p / "README.md").write_text("# 또 바뀜\n"); c, o = save("--message", "고치는 중", FAKE_PNPM_FAIL="typecheck test"); self.assertEqual(c, 0, o)      # 저장은 막지 않고 알린다
        self.assertIn("주의", o); self.assertIn("타입 검사", o); self.assertIn("테스트", o); self.assertEqual(g(bare, "log", "work", "-1", "--format=%s").strip(), "고치는 중")
        (p / "OWNERS").unlink(); c, o = save("--message", "담당자 없음"); self.assertEqual(c, 0, o); self.assertIn("주의", o); self.assertIn("[R1]", o)      # 표준 점검에 실패해도 저장한다
        self.assertEqual(g(bare, "log", "work", "-1", "--format=%s").strip(), "담당자 없음")
        state.write_text('{"isPrivate": false}'); self.assertIn("비공개 저장소가 아니", save()[1]); state.write_text('{"isPrivate": true}')
        # 지운 비밀값도 예전 기록에 있으면 막는다
        (p / "docs/z.md").write_text(POOLER % 5432); g(p, "add", "-A"); g(p, "commit", "-qm", "a"); (p / "docs/z.md").unlink()
        c, o = save(); self.assertEqual(c, 1); self.assertIn("예전 기록", o)
        g(p, "reset", "-q", "--hard", "HEAD~1"); g(p, "remote", "set-url", "origin", "https://github.com/other/repo.git"); self.assertIn("다른 저장소", save()[1])
        g(p, "remote", "set-url", "origin", "https://github.com/test-org/ax-demo-tool.git"); g(p, "config", "remote.origin.pushurl", "https://github.com/other/repo.git"); self.assertIn("다른 저장소", save()[1])      # 올리는 주소만 다른 경우
        g(p, "remote", "remove", "origin"); self.assertIn("같은 이름", save()[1])

    def filled(self, p):
        f = p / "docs/DEPLOY.md"; f.write_text(f.read_text(encoding="utf-8").replace("(채우기)", "없음"), encoding="utf-8"); return p

    def connect(self, bare, g, p):
        """개발팀이 main 에 자동 배포 파일을 넣은 것과 같게 만든다."""
        w = self.d / "dev"; g(self.d, "clone", "-q", "-b", "main", str(bare), str(w)); f = w / ".github/workflows/ax-deploy.yml"; f.parent.mkdir(parents=True)
        shutil.copy(ROOT / "templates/auto-deploy.yml", f); (w / "docs/RUNBOOK.md").write_text((w / "docs/RUNBOOK.md").read_text(encoding="utf-8") + "\n주소는 개발팀이 적음\n", encoding="utf-8")
        g(w, "add", "-A"); g(w, "-c", "user.name=dev", "-c", "user.email=d@e.f", "commit", "-qm", "자동 배포 연결"); g(w, "push", "-q", "origin", "main"); return w

    def direct(self, p, *a, status=503, **env):
        """주소의 응답만 가짜로 두고 merge 를 실행한다."""
        code = ("import importlib.util as u, os, sys; s = u.spec_from_file_location('ax', sys.argv[1]); m = u.module_from_spec(s); s.loader.exec_module(m)\n"
                "m.http_status = lambda url: 200 if url.endswith('/healthz') else int(os.environ['FAKE_STATUS'])\nsys.exit(m.main(sys.argv[2:]))")
        r = subprocess.run([sys.executable, "-c", code, str(ROOT / "scripts/ax-tool.py"), "merge", str(p), *a], env={**self.env, "FAKE_WHOAMI": RW_ME, "FAKE_STATUS": str(status), **env}, capture_output=True, text=True, encoding="utf-8")
        return r.returncode, r.stdout + r.stderr

    def test_merge_deploys_from_this_computer(self):
        state, bare, g = self.fake_github("ax-demo-tool"); p = self.filled(self.created()); log = lambda n: pathlib.Path(str(state) + "." + n); rw = self.d / "log.rw"; pn = self.d / "log.pnpm"
        for e, msg in (({"FAKE_LOGGED_OUT": "1"}, "Log in using email"), ({}, "부서 DB 주소가 필요")):      # 오래 걸리는 검사 전에 알린다
            c, o = self.direct(p, **e); self.assertEqual(c, 1, o); self.assertIn(msg, o); self.assertFalse(pn.exists()); self.assertFalse(rw.exists()); self.assertFalse(log("pr").exists())
        self.run_tool("env-init", p); f = p / ".env.local"; f.write_text(f.read_text().replace("DATABASE_URL=", "DATABASE_URL=" + POOLER % 5432)); self.assertEqual(self.run_tool("env-check", p)[0], 0)
        shared = self.d / "db.env"; self.assertIn("5432", shared.read_text())      # 다음 도구부터 묻지 않는다
        if os.name != "nt": self.assertEqual(shared.stat().st_mode & 0o777, 0o600)
        f.unlink(); c, o = self.direct(p, FAKE_RW_FAIL="add"); self.assertEqual(c, 1, o); self.assertIn("이어서", o); self.link_id(p, "q0")
        c, o = self.direct(p); self.assertEqual(c, 0, o); self.assertIn("배포 완료: https://demo.up.railway.app", o); self.assertIn("로그인 등록을 요청", o); self.assertNotIn("FIXTURE", o)
        calls = rw.read_text(); self.assertEqual(calls.count('["init"'), 1); self.assertIn("db:check", pn.read_text()); self.assertIn("developerrizz's Projects", calls)
        health = self.d / "log.health"; self.assertEqual(json.loads(health.read_text()), {"services": {"s1": {"deploy": {"healthcheckPath": "/healthz"}}}}); self.assertNotIn("주의", o)      # 새 버전이 켜지지 않으면 전 버전이 남는다
        sent = {json.loads(l)["args"][2]: json.loads(l) for l in (self.d / "log").read_text().splitlines()}; self.assertIn("5432", sent["DATABASE_URL"]["stdin"]); self.assertNotIn("FIXTURE", " ".join(sent["DATABASE_URL"]["args"])); self.assertEqual(sent["TOOL_ID"]["stdin"], "ax-demo-tool")
        self.assertIn("- 주소: https://demo.up.railway.app / Railway 프로젝트·서비스: ax-demo-tool / Supabase 프로젝트: abcd\n", g(bare, "show", "work:docs/RUNBOOK.md")); issue = log("issue").read_text(); self.assertIn("[로그인 등록 요청] ax-demo-tool", issue); self.assertIn("들어올 사람", issue); self.assertNotIn("FIXTURE", issue)
        # 다시 배포: 쓰던 DB 를 바꾸지 않고, 같은 내용은 다시 검사하지 않고, 요청도 다시 보내지 않는다
        (self.d / "log").unlink(); have = {"FAKE_VARS": json.dumps({"TOOL_ID": "ax-demo-tool", "PORT": "3000", "DATABASE_URL": "other"})}
        c, o = self.direct(p, **have); self.assertEqual(c, 0, o); self.assertFalse(log("answer").exists()); self.assertNotIn("db:check", pn.read_text().splitlines()[-1]); pn.unlink(); c, o = self.direct(p, **have); self.assertEqual(c, 0, o); self.assertFalse(pn.exists()); self.assertFalse((self.d / "log").exists()); self.assertEqual(log("issue").read_text(), issue); self.assertIn("기다리는 중", o)
        c, o = self.direct(p, status=200, **have); self.assertEqual(c, 1, o); self.assertIn("누구나", o)
        c, o = self.direct(p, FAKE_END="FAILED", **have); self.assertEqual(c, 1, o); self.assertIn("배포가 실패", o)
        new = json.loads((self.d / "state.json").read_text())[0]["id"]; self.assertIn("railway logs --deployment %s" % new, o)      # 번호가 없으면 전 버전의 기록이 나온다
        self.assertEqual(rw.read_text().count('["environment", "edit"'), 1)      # 이미 들어 있으면 다시 넣지 않는다
        health.unlink(); c, o = self.direct(p, FAKE_NO_COMMIT="1", **have); self.assertEqual(c, 0, o); self.assertIn("주의: 상태 확인", o)

    def test_old_tool_changes_are_carried_over(self):
        self.fake_github("ax-demo-tool"); p = self.filled(self.created()); (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432); self.env["AX_ORIGINAL_DIR"] = str(self.d / "original")
        o = self.d / "옛 도구"; (o / "js").mkdir(parents=True); page = o / "index.html"; page.write_text("<h1>1</h1>"); (o / "js/a.js").write_text("1"); (o / ".env").write_text("K=1"); (o / "orders.json").write_text("[]")
        c, out = self.run_tool("original", p); self.assertEqual(c, 0, out); self.assertIn("이 컴퓨터에 없습니다", out)
        f = p / "docs/ARCHITECTURE.md"; f.write_text(f.read_text(encoding="utf-8") + "\n**원본 폴더:** `%s`\n실제 자료: 없음\n\n| 기능 | 상태 |\n|---|---|\n| 목록 | 확인함 |\n" % o, encoding="utf-8")
        c, out = self.run_tool("original", p); self.assertEqual(c, 1, out); self.assertIn("기준이 없어", out)
        c, out = self.direct(p); self.assertEqual(c, 0, out); self.assertIn("확인할 기준이 없습니다", out)
        self.assertEqual(self.run_tool("original", p, "--save")[0], 0); self.assertEqual(sorted(x.name for x in (self.d / "original").rglob("*") if x.is_file()), ["a.js", "index.html"])
        (o / "orders.json").write_text("[1]"); c, out = self.run_tool("original", p); self.assertEqual(c, 0, out)      # 매일 쌓이는 자료는 소스가 바뀐 것이 아니다
        page.write_text("<h1>2</h1>"); (o / "js/a.js").unlink(); (o / "b.css").write_text("b")
        c, out = self.direct(p); self.assertEqual(c, 1, out); self.assertNotIn("배포 완료", out)
        for x in ("수정: index.html", "삭제: js/a.js", "추가: b.css"): self.assertIn(x, out)
        self.assertEqual(self.run_tool("original", p, "--save")[0], 0); self.assertEqual(self.run_tool("original", p)[0], 0); c, out = self.direct(p); self.assertEqual(c, 0, out)
        shutil.rmtree(o); c, out = self.direct(p); self.assertEqual(c, 0, out); self.assertNotIn("옛 도구", out)      # 동료 컴퓨터에는 옛 폴더가 없다

    def test_deploy_address_follows_railway(self):
        state, bare, g = self.fake_github("ax-demo-tool"); p = self.filled(self.created()); (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432); self.assertEqual(self.direct(p)[0], 0)
        book = lambda: (p / "docs/RUNBOOK.md").read_text(encoding="utf-8"); answer = pathlib.Path(str(state) + ".answer"); made = lambda: (self.d / "log.rw").read_text().count('"--port"'); now = lambda *x: json.dumps({"domains": [{"domain": d, "serviceDomainSuffix": "up.railway.app"} for d in x]})
        have = {"TOOL_ID": "ax-demo-tool", "DATABASE_URL": "other"}; login = {**have, "LOGIN_ISSUER": "https://sso.example"}
        c, o = self.direct(p, FAKE_VARS=json.dumps(have), FAKE_DOMAINS=now("renamed.up.railway.app")); self.assertEqual(c, 0, o); self.assertIn("배포 완료: https://renamed.up.railway.app", o)
        self.assertIn("- 주소: https://renamed.up.railway.app / ", book()); self.assertIn("https://renamed.up.railway.app", answer.read_text()); self.assertEqual(made(), 1)      # 기다리는 요청에도 새 주소를 알린다
        c, o = self.direct(p, FAKE_VARS=json.dumps(login), FAKE_DOMAINS=now()); self.assertEqual(c, 0, o); self.assertEqual(made(), 2); self.assertIn("- 주소: https://demo.up.railway.app / ", book()); self.assertIn("주소 변경", o)      # 내린 주소는 새로 만든다
        (p / "docs/RUNBOOK.md").write_text(book().replace("https://demo.up.railway.app", "https://order.example.com"), encoding="utf-8")
        c, o = self.direct(p, FAKE_VARS=json.dumps(login), FAKE_DOMAINS=now("demo.up.railway.app", "order.example.com")); self.assertEqual(c, 0, o); self.assertIn("배포 완료: https://order.example.com", o); self.assertNotIn("주소 변경", o); self.assertEqual(made(), 2)      # 회사 도메인은 그대로 쓴다

    def test_runbook_follows_the_database(self):
        self.fake_github("ax-demo-tool"); p = self.filled(self.created()); (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432); self.assertEqual(self.direct(p)[0], 0); book = p / "docs/RUNBOOK.md"
        for noted, want in (("a" * 20, "b" * 20), ("yogo", "yogo")):      # 사람이 적은 이름은 지우지 않는다
            book.write_text(re.sub(r"(/ Supabase 프로젝트: )\w+", r"\g<1>" + noted, book.read_text(encoding="utf-8")) + "- 예전 Supabase 프로젝트: %s\n" % ("c" * 20), encoding="utf-8")
            c, o = self.direct(p, FAKE_VARS=json.dumps({"TOOL_ID": "ax-demo-tool", "DATABASE_URL": (POOLER % 5432).replace("postgres.abcd", "postgres." + "b" * 20)})); self.assertEqual(c, 0, o); self.assertIn("/ Supabase 프로젝트: %s\n" % want, book.read_text(encoding="utf-8")); self.assertNotIn("예전 Supabase 프로젝트: b", book.read_text(encoding="utf-8"))

    def test_table_change_needs_the_new_health_check(self):
        self.fake_github("ax-demo-tool"); p = self.filled(self.created()); (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432); app = p / "server/app.ts"; new = app.read_text(encoding="utf-8"); self.assertEqual(self.direct(p)[0], 0)
        app.write_text("app.get('/healthz', (_req, res) => { res.json({ ok: true }); });\n", encoding="utf-8"); c, o = self.direct(p); self.assertEqual(c, 0, o)      # 표를 바꾸지 않으면 막지 않는다
        (p / "db/migrations/002_x.sql").write_text("ALTER TABLE memo ADD COLUMN note text;\n"); c, o = self.direct(p); self.assertEqual(c, 1, o); self.assertIn("/healthz", o); self.assertNotIn("합쳤습니다", o)
        app.write_text(new, encoding="utf-8"); c, o = self.direct(p); self.assertEqual(c, 0, o)

    def test_closed_request_is_sent_again(self):
        state, bare, g = self.fake_github("ax-demo-tool"); p = self.filled(self.created()); (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432); self.assertEqual(self.direct(p)[0], 0)
        issues = pathlib.Path(str(state) + ".issues"); issues.write_text(issues.read_text().replace("OPEN", "CLOSED")); sent = pathlib.Path(str(state) + ".issue").read_text()
        c, o = self.direct(p); self.assertEqual(c, 0, o); self.assertNotIn("기다리는 중", o); self.assertIn("다시 요청", o); answer = pathlib.Path(str(state) + ".answer").read_text()
        self.assertIn('"reopen", "https://github.com/x/issues/1"', answer); self.assertIn("https://demo.up.railway.app", answer); self.assertEqual(pathlib.Path(str(state) + ".issue").read_text(), sent)

    def test_registered_tool_is_not_asked_for_the_form(self):
        state, bare, g = self.fake_github("ax-demo-tool"); p = self.created(); (p / "docs/DEPLOY.md").unlink(); have = {"TOOL_ID": "ax-demo-tool", "DATABASE_URL": "other"}
        c, o = self.direct(p, FAKE_PROJECTS="ax-demo-tool", FAKE_VARS=json.dumps(have)); self.assertEqual(c, 1, o); self.assertIn("docs/DEPLOY.md", o); (p / "docs/DEPLOY.md").unlink()
        c, o = self.direct(p, FAKE_PROJECTS="ax-demo-tool", FAKE_VARS=json.dumps({**have, "LOGIN_ISSUER": "https://sso.example"})); self.assertEqual(c, 0, o); self.assertIn("배포 완료", o); self.assertFalse((p / "docs/DEPLOY.md").exists()); self.assertFalse(pathlib.Path(str(state) + ".issue").exists())

    def test_deploy_survives_lost_link_and_short_failure(self):
        self.fake_github("ax-demo-tool"); p = self.filled(self.created()); (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432); self.link_id(p, "gone")      # 지워진 프로젝트와 연결된 폴더
        c, o = self.direct(p, FAKE_RW_FAIL="init"); self.assertEqual(c, 1, o); self.assertIn("다시 하면 이어서", o); self.assertNotIn("Member", o)
        c, o = self.direct(p); self.assertEqual(c, 0, o); self.assertIn("배포 완료", o)

    def test_direct_deploy_never_overwrites_another_tool(self):
        self.fake_github("ax-demo-tool"); p = self.filled(self.created()); (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432); (self.d / "state.json").write_text('[{"id":"old","status":"SUCCESS"}]')
        for v in ("{}", '{"TOOL_ID": "ax-other"}'): c, o = self.direct(p, FAKE_PROJECTS="ax-demo-tool", FAKE_VARS=v); self.assertEqual(c, 1, o); self.assertIn("덮어쓰지 않았습니다", o)
        c, o = self.direct(p, FAKE_PROJECTS="ax-demo-tool,ax-demo-tool"); self.assertEqual(c, 1, o); self.assertIn("여러 개", o)
        c, o = self.direct(p, FAKE_PROJECTS="ax-demo-tool", FAKE_SERVICE="web"); self.assertEqual(c, 1, o); self.assertIn("서비스가 정해지지", o)
        bad = {"FAKE_PNPM_FAIL": "db:check"}; c, o = self.direct(p, **bad); self.assertEqual(c, 1, o); self.assertIn("부서 DB 에 연결하지 못해", o); self.assertNotIn("합쳤습니다", o)
        (p / ".env.local").write_text("DATABASE_URL=" + POOLER % 6543); c, o = self.direct(p); self.assertEqual(c, 1, o); self.assertIn("6543", o); (p / ".env.local").unlink()      # 다른 DB 로 조용히 바꾸지 않는다
        b = p / "docs/RUNBOOK.md"; b.write_text(b.read_text(encoding="utf-8").replace("- 주소: (채우기)", "- 주소: https://old.example.com"), encoding="utf-8")
        c, o = self.direct(p); self.assertEqual(c, 1, o); self.assertIn("이미 배포한 도구", o); self.assertNotIn('"up"', (self.d / "log.rw").read_text() if (self.d / "log.rw").exists() else "")
        self.assertEqual(json.loads((self.d / "state.json").read_text())[0]["id"], "old")

    def link_id(self, p, pid): (self.d / "rw.json").write_text(json.dumps({"projects": {str(p): {"name": "demo", "project": pid, "service": None}}}))

    def test_merge(self):
        state, bare, g = self.fake_github("ax-demo-tool"); p = self.created(); log = lambda n: pathlib.Path(str(state) + "." + n)
        (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432); merge = lambda *a, **e: self.direct(p, *a, **e); main = lambda: g(bare, "rev-parse", "main").strip()
        # 처음: 배포에 필요한 정보가 비어 있으면 합치지 않는다. 저장은 끝나 있다
        c, o = merge(); self.assertEqual(c, 1, o); self.assertIn("docs/DEPLOY.md", o); self.assertFalse(log("pr").exists()); self.assertIn("ax-tool.json", g(bare, "ls-tree", "-r", "--name-only", "work")); start = main()
        text = (p / "docs/DEPLOY.md").read_text(encoding="utf-8"); (p / "docs/DEPLOY.md").unlink(); c, o = merge(); self.assertEqual(c, 1, o); self.assertEqual((p / "docs/DEPLOY.md").read_text(encoding="utf-8"), text)      # 옛 틀로 만든 도구에는 양식을 넣어 준다
        self.filled(p)
        for e, msg in (({"FAKE_PNPM_FAIL": "typecheck"}, "타입 검사"), ({"FAKE_PNPM_FAIL": "test"}, "테스트")): c, o = merge(**e); self.assertEqual(c, 1, o); self.assertIn(msg, o); self.assertEqual(main(), start)
        (p / "OWNERS").rename(p / "O"); c, o = merge(); self.assertEqual(c, 1, o); self.assertIn("[R1]", o); self.assertEqual(main(), start); (p / "O").rename(p / "OWNERS")
        c, o = merge(FAKE_NO_MERGE="1"); self.assertEqual(c, 1, o); self.assertIn("합치지 못했습니다", o); self.assertEqual(main(), start)
        c, o = merge("--message", "첫 배포"); self.assertEqual(c, 0, o); self.assertEqual(len(log("merged").read_text().splitlines()), 1)      # 앞에서 만든 요청을 다시 쓴다
        self.assertIn("ax-tool.json", g(bare, "ls-tree", "-r", "--name-only", "main")); self.assertIn("로그인 등록을 요청", o); self.assertFalse(log("run").exists())
        # 개발팀이 연결한 뒤: 개발팀이 넣은 것을 함께 받아 합치고 배포 결과까지 본다
        self.connect(bare, g, p); (p / "README.md").write_text("# 고침\n"); before = main()
        c, o = merge("--message", "설명 고침"); self.assertEqual(c, 0, o); self.assertIn("배포 완료", o); self.assertNotEqual(main(), before)
        self.assertIn("개발팀이 적음", g(bare, "show", "main:docs/RUNBOOK.md")); self.assertEqual(g(bare, "show", "main:README.md"), "# 고침\n"); self.assertIn(main(), log("run").read_text()); self.assertIn("ax-deploy.yml", log("run").read_text())
        self.assertIn("ax-deploy.yml", g(p, "ls-files"))
        before = main(); c, o = merge(); self.assertEqual(c, 0, o); self.assertEqual(main(), before); self.assertIn("바뀐 내용이 없", o); self.assertIn("배포 완료", o)
        (p / "README.md").write_text("# 또\n"); c, o = merge(FAKE_RUN="failure"); self.assertEqual(c, 1, o); self.assertIn("FAKE-DEPLOY-ERROR", o); self.assertIn("전 버전", o)
        rerun = log("rerun"); self.assertFalse(rerun.exists())      # 방금 합친 것이 실패하면 고칠 것이 있다
        c, o = merge(FAKE_RUN="failure", FAKE_RUN_DONE="1", FAKE_RERUN="success"); self.assertEqual(c, 0, o); self.assertIn("배포 완료", o); self.assertEqual(json.loads(rerun.read_text())[:3], ["run", "rerun", "5"]); self.assertIn("--failed", rerun.read_text())      # 고칠 것 없이 다시 하면 전에 실패한 배포를 다시 돌린다
        rerun.unlink(); c, o = merge(FAKE_RUN="failure", FAKE_RUN_DONE="1"); self.assertEqual(c, 1, o); self.assertIn("FAKE-DEPLOY-ERROR", o); self.assertEqual(len(rerun.read_text().splitlines()), 1)      # 한 번만 다시 돌린다
        rerun.unlink(); c, o = merge(FAKE_RUN="none"); self.assertEqual(c, 1, o); self.assertIn("시작되지 않았습니다", o)
        c, o = merge(FAKE_RUN="offline"); self.assertEqual(c, 1, o); self.assertIn("확인하지 못했습니다", o); self.assertNotIn("시작되지", o)
        c, o = merge(FAKE_RUN="skipped"); self.assertEqual(c, 0, o); self.assertNotIn("배포 완료", o)
        log("team").unlink(); self.assertEqual(self.run_tool("save", p)[0], 0); self.assertNotIn("sales", log("team").read_text())      # 연결한 뒤에는 개발팀이 닫은 부서 팀을 다시 열지 않는다
        state.write_text('{"isPrivate": true, "defaultBranchRef": {"name": "master"}}'); self.assertEqual(self.run_tool("save", p)[0], 0); self.assertIn("--default-branch", log("edit").read_text())

    def test_merge_asks_before_sending_unfinished_work_of_others(self):
        state, bare, g = self.fake_github("ax-demo-tool"); p = self.filled(self.created()); (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432); self.assertEqual(self.direct(p)[0], 0); before = g(bare, "rev-parse", "main")
        (p / "README.md").write_text("# 동료\n"); g(p, "-c", "user.name=동료", "-c", "user.email=co@x.y", "commit", "-qam", "고치는 중")
        c, o = self.direct(p); self.assertEqual(c, 1, o); self.assertIn("동료: 고치는 중", o); self.assertEqual(g(bare, "rev-parse", "main"), before)
        c, o = self.direct(p, "--with-others"); self.assertEqual(c, 0, o); self.assertNotEqual(g(bare, "rev-parse", "main"), before)

    def test_first_question_is_not_asked_inside_a_tool(self):
        p = self.created(); c, o = self.run_tool("hook", inp=json.dumps({"cwd": str(p)})); self.assertEqual(c, 0); self.assertNotIn("[AX 첫 시작]", o)
        c, o = self.run_tool("hook", inp=json.dumps({"cwd": str(self.d)})); self.assertIn("[AX 첫 시작]", o)

    def test_undo_returns_to_the_version_before(self):
        state, bare, g = self.fake_github("ax-demo-tool"); p = self.filled(self.created()); (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432); self.assertEqual(self.direct(p)[0], 0)
        undo = lambda *a: self.run_tool("undo", p, *a); page = lambda: g(bare, "show", "main:README.md"); first = page()
        c, o = undo("--save"); self.assertEqual(c, 1, o); self.assertIn("처음 배포한 버전", o)
        sql = p / "db/migrations/002_add_note.sql"; (p / "README.md").write_text("# 잘못 고침\n"); (p / "docs/새 문서.md").write_text("x"); sql.write_text("ALTER TABLE memo ADD COLUMN note text;\n")
        c, o = undo(); self.assertEqual(c, 1, o); self.assertIn("저장하지 않은", o); self.assertEqual((p / "README.md").read_text(), "# 잘못 고침\n")
        c, o = self.direct(p, "--message", "검색칸 추가"); self.assertEqual(c, 0, o); self.assertEqual(page(), "# 잘못 고침\n"); before = g(bare, "rev-parse", "main")
        c, o = undo(); self.assertEqual(c, 0, o); self.assertIn("검색칸 추가", o); self.assertIn("표", o); self.assertEqual((p / "README.md").read_text(), "# 잘못 고침\n")      # 보기만 한다
        c, o = undo("--save"); self.assertEqual(c, 0, o); self.assertEqual(g(bare, "rev-parse", "main"), before)      # 배포는 따로 한다
        self.assertEqual((p / "README.md").read_text(encoding="utf-8"), first); self.assertFalse((p / "docs/새 문서.md").exists()); self.assertTrue(sql.exists()); self.assertIn("demo.up.railway.app", (p / "docs/RUNBOOK.md").read_text(encoding="utf-8"))
        c, o = undo("--save"); self.assertEqual(c, 1, o); self.assertIn("배포하지 않은 수정", o)      # 두 번 해도 다시 뒤집지 않는다
        c, o = self.direct(p); self.assertEqual(c, 0, o); self.assertEqual(page(), first); self.assertIn("002_add_note.sql", g(bare, "ls-tree", "-r", "--name-only", "main"))
        c, o = undo("--save"); self.assertEqual(c, 0, o); self.assertEqual((p / "README.md").read_text(), "# 잘못 고침\n"); self.assertEqual(g(p, "status", "--porcelain"), "")      # 되돌린 것을 다시 되돌린다

    def test_merge_stops_on_conflict_and_other_tools(self):
        state, bare, g = self.fake_github("ax-demo-tool"); p = self.filled(self.created()); (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432); self.assertEqual(self.direct(p)[0], 0)
        w = self.connect(bare, g, p); (w / "README.md").write_text("# 개발팀\n"); g(w, "-c", "user.name=dev", "-c", "user.email=d@e.f", "commit", "-qam", "고침"); g(w, "push", "-q", "origin", "main"); before = g(bare, "rev-parse", "main")
        (p / "README.md").write_text("# 직원\n"); c, o = self.direct(p); self.assertEqual(c, 1, o); self.assertIn("README.md", o); self.assertIn("겹칩니다", o)
        self.assertEqual((p / "README.md").read_text(), "# 직원\n"); self.assertEqual(g(p, "status", "--porcelain"), ""); self.assertEqual(g(bare, "rev-parse", "main"), before)
        g(p, "merge", before.strip())
        for c, o in (self.run_tool("save", p), self.direct(p)): self.assertEqual(c, 1, o); self.assertIn("겹친 파일", o)      # 겹침 표시가 든 채로 저장하지 않는다
        self.assertNotIn("<<<<", g(bare, "show", "work:README.md"))
        old = self.make("old", {"app.py": "import flask"}); c, o = self.direct(old); self.assertEqual(c, 1, o); self.assertIn("ax-convert", o); self.assertFalse((old / ".git").exists())

    def test_merge_reports_when_request_is_not_registered(self):
        self.fake_github("ax-demo-tool"); p = self.filled(self.created()); (self.d / "db.env").write_text("DATABASE_URL=" + POOLER % 5432)
        c, o = self.direct(p, FAKE_NO_ISSUE="1"); self.assertEqual(c, 1, o); self.assertIn("배포는 끝났습니다", o); self.assertIn("https://demo.up.railway.app", o)

    def test_auto_deploy_file(self):
        t = (ROOT / "templates/auto-deploy.yml").read_text(encoding="utf-8"); pkg = json.loads((ROOT / "templates/tool/package.json").read_text(encoding="utf-8"))
        self.assertIn(pkg["packageManager"], t); self.assertIn("node-version: 26", t); self.assertIn("branches: [main]", t)
        self.assertLess(max(t.index(x) for x in ("pnpm run lint", "pnpm run typecheck", "pnpm test")), t.index("railway up"))      # 검사를 통과해야 올린다
        self.assertIn("startsWith(github.event.head_commit.message, 'Merge pull request')", t); self.assertLess(t.index("railway up"), t.index("railway deployment list"))
        for line in t.splitlines():
            if "uses:" in line: self.assertRegex(line, r"@[0-9a-f]{40} # v\d")

    def test_save_any_tool(self):
        state, bare, g = self.fake_github("ax-old-orders"); save = lambda *a, **e: self.run_tool("save", p, *a, **e)
        p = self.make("주문 도구", {"app.py": "import streamlit, sqlite3\n", "venv/lib/a.pem": "x", "node_modules/b/c.csv": "x", "__pycache__/d.pyc": "x", ".claude/settings.local.json": "{}"})
        for bad in ((), ("--name", "주문"), ("--name", "other-repo")): c, o = save(*bad); self.assertEqual(c, 1, bad); self.assertIn("--name", o)
        self.assertFalse((p / ".git").exists())                          # 이름을 정하기 전에는 폴더를 건드리지 않는다
        for home in (self.d / "Desktop", self.d / "a" / "Documents", self.d / "문서", self.d / "b" / unicodedata.normalize("NFD", "바탕 화면")):
            home.mkdir(parents=True); c, o = self.run_tool("save", home, "--name", "ax-old-orders"); self.assertEqual(c, 1, home); self.assertIn("개인 파일", o); self.assertFalse((home / ".git").exists())
        for home in (p, p / "venv"):                                     # 홈 폴더와 그 위
            c, o = save("--name", "ax-old-orders", HOME=str(home), USERPROFILE=str(home)); self.assertEqual(c, 1); self.assertIn("개인 파일", o); self.assertFalse((p / ".git").exists())
        # 표준이 아닌 도구에 흔한 비밀 파일과 키
        jwt = lambda role: ".".join(base64.urlsafe_b64encode(x.encode()).decode().rstrip("=") for x in ('{"alg":"HS256"}', role, "signature-signature"))
        for name, text in ((".streamlit/secrets.toml", "x"), ("token.json", "{}"), ("token.pickle", "x"), (".clasprc.json", "{}"), (".netrc", "x"), (".aws/credentials", "x"), (".ssh/config", "x")):
            self.make("주문 도구", {name: text}); c, o = save("--name", "ax-old-orders"); self.assertEqual(c, 1, name); self.assertIn(name + ": 비밀 설정 파일", o); (p / name).unlink()
        keys = ["GOCSPX-" + "a" * 28, "https://hooks.slack.com/services/" + "T0000/B0000/" + "x" * 24, "ntn_" + "1" * 46] + [jwt('{%s"role":"service_role"}' % pad) for pad in ("", '"ab":1,', '"abc":1,')]
        urls = [x + "://" + y + "FIXTUREpw1@db.example.com/x" for x, y in (("postgresql+psycopg2", "a:"), ("mysql+pymysql", "a:"), ("mariadb", "a:"), ("mssql+pyodbc", "a:"), ("redis", ":"), ("rediss", "default:"))]
        for k, kind in [(k, "서비스 키") for k in keys] + [(u, "DB 접속 주소") for u in urls]:
            (p / "k.py").write_text("K = '%s'" % k); c, o = save("--name", "ax-old-orders"); self.assertEqual(c, 1, k); self.assertIn("k.py: " + kind, o); self.assertNotIn(k, o)
        for name in ("orders.db-wal", "orders.sqlite3-shm", "a.db-journal", "a.parquet", "a.accdb", "a.ods"):
            (p / name).write_text("x"); c, o = save("--name", "ax-old-orders"); self.assertEqual(c, 1, name); self.assertIn(name + ": 데이터 파일", o); (p / name).unlink()
        with open(p / "큰 파일.bin", "wb") as f: f.truncate(100 * 1024 * 1024 + 1)
        c, o = save("--name", "ax-old-orders"); self.assertEqual(c, 1); self.assertIn("큰 파일.bin: 100MB", o); (p / "큰 파일.bin").unlink(); self.assertEqual(g(p, "log", "--oneline"), "")      # 기록에 남기 전에 멈춘다
        (p / "k.py").write_text("K = '%s'  # https://hooks.slack.com/services/T00000000/B00000000/%s\nU = 'postgresql://%%(user)s:%%(password)s@%%(host)s/x'" % (jwt('{"role":"anon"}'), "X" * 24))      # 공개해도 되는 키와 자리 표시
        self.make("주문 도구", {".next/a.js": "x", "env/pyvenv.cfg": "x", "env/b.csv": "x", ".gitignore": ".env*.local\n", ".env": "A=1", ".env.sample": "A="})
        c, o = save("--name", "ax-old-orders"); self.assertEqual(c, 0, o); self.assertIn("https://github.com/test-org/ax-old-orders", o); self.assertIn("주의", o); self.assertIn("ax-convert", o)
        self.assertEqual(sorted(g(bare, "ls-tree", "-r", "--name-only", "main").split()), [".env.sample", ".gitignore", "app.py", "k.py"])
        (p / "app.py").write_text("import streamlit\n"); before = (p / ".gitignore").read_text(); c, o = save(); self.assertEqual(c, 0, o)      # 두 번째부터는 이름을 묻지 않는다
        self.assertEqual((p / ".gitignore").read_text(), before); self.assertEqual(g(bare, "show", "main:app.py"), "import streamlit\n")
        c, o = save("--name", "ax-other"); self.assertEqual(c, 1); self.assertIn("다른 저장소", o)
        for same in (unicodedata.normalize("NFD", str(p)), str(p).upper()):      # 맥과 윈도우에서는 표기가 달라도 같은 폴더다
            if os.path.exists(same): c, o = self.run_tool("save", same); self.assertEqual(c, 0, o)
        # 안쪽에 다른 저장소가 있으면 내용이 올라가지 않으므로 멈춘다
        web = self.make("주문 도구/web", {"a.js": "x"}); g(web, "init", "-q"); c, o = save(); self.assertEqual(c, 1); self.assertIn("web: 안에 다른 저장소", o)
        g(web, "add", "-A"); g(web, "-c", "user.name=a", "-c", "user.email=a@b.c", "commit", "-qm", "a"); self.assertIn("web: 안에 다른 저장소", save()[1])
        g(p, "add", "-A"); shutil.rmtree(web / ".git"); self.assertIn("web: 안에 다른 저장소", save()[1])      # 이미 연결로 기록된 경우
        g(p, "rm", "-qf", "--cached", "web"); c, o = save(); self.assertEqual(c, 0, o); self.assertIn("web/a.js", g(bare, "ls-tree", "-r", "--name-only", "main"))
        sub = p / "web"; c, o = self.run_tool("save", sub, "--name", "ax-old-orders"); self.assertEqual(c, 1); self.assertIn("다른 저장소 안에", o)
        g(p, "remote", "set-url", "origin", "https://github.com/test-org/other-repo.git"); c, o = save(); self.assertEqual(c, 1); self.assertIn("--name", o)      # 조직의 다른 저장소에는 올리지 않는다

    # ---- 첫 질문
    def test_first_question(self):
        hook = lambda d: self.run_tool("hook", inp=json.dumps({"cwd": str(d)})); f = self.d / "start.json"
        old = self.make("old", {"app.py": "import flask"})
        c, o = hook(self.d); self.assertEqual(c, 0); self.assertIn("만들어 둔 도구가 있나요", o); self.assertIn("ax-design", o)
        self.assertEqual(hook(self.d), (0, "")); f.write_text('{"asked": 1}'); self.assertIn("만들어 둔 도구", hook(self.d)[1])
        self.assertEqual(self.run_tool("answer", "maybe")[0], 1)
        self.assertEqual(self.run_tool("answer", "no")[0], 0); self.assertEqual(hook(self.d), (0, "")); self.assertEqual(hook(old), (0, ""))
        self.run_tool("answer", "yes"); self.assertEqual(hook(self.d), (0, "")); self.assertIn("AX 도구 점검", hook(old)[1])

    # ---- 세션 시작 알림
    def test_hook(self):
        self.run_tool("answer", "yes")
        hook = lambda d: self.run_tool("hook", inp=json.dumps({"cwd": str(d)}))
        p = self.make("old", {"app.py": "import flask"}); before = sorted(x.name for x in p.iterdir())
        c, o = hook(p); self.assertEqual(c, 0); self.assertIn("Python → TypeScript", o); self.assertNotIn("Railway", o); self.assertNotIn("연결", o)
        ok = self.created(); self.assertEqual(hook(ok), (0, ""))
        self.assertEqual(hook(p), (0, "")); self.assertEqual(sorted(x.name for x in p.iterdir()), before)
        self.assertEqual(hook(self.make("docs", {"a.txt": "x"})), (0, ""))
        g = self.make("repo", {"app.py": "x"}); subprocess.run(["git", "init", "-q"], cwd=g); subprocess.run(["git", "remote", "add", "origin", "https://example.com/x"], cwd=g)
        self.assertEqual(hook(g), (0, ""))
        # 저장만 한 도구는 전환할 때까지 계속 알리고, 조직의 다른 저장소에는 끼어들지 않는다
        self.env["AX_GITHUB_ORG"] = "test-org"; link = lambda repo: subprocess.run(["git", "remote", "set-url", "origin", "https://github.com/test-org/%s.git" % repo], cwd=g)
        link("other-repo"); self.assertEqual(hook(g), (0, "")); link("ax-old-orders"); self.assertIn("Python → TypeScript", hook(g)[1])
        self.link(ok); self.assertEqual(hook(ok), (0, ""))
        subprocess.run(["git", "init", "-q"], cwd=ok); subprocess.run(["git", "remote", "add", "origin", "https://github.com/test-org/ax-old-orders.git"], cwd=ok); self.assertEqual(hook(ok / "web"), (0, ""))
        self.assertEqual(self.run_tool("hook", inp="not json")[0], 0)

    @unittest.skipUnless(sys.platform == "darwin", "Mac 전용")
    def test_install_gh(self):
        top = "gh_9.9.9_macOS_" + ("arm64" if platform.machine() == "arm64" else "amd64"); buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z: z.writestr(top + "/bin/gh", "#!/bin/sh\necho 'gh version 9.9.9'\n"); z.writestr("../../evil", "x")
        zipped = buf.getvalue(); good = "%s  %s.zip\n" % (hashlib.sha256(zipped).hexdigest(), top); files = {}; cut = [0]
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/latest": self.send_response(302); self.send_header("Location", "/tag/v9.9.9"); self.end_headers(); return
                body = files.get(self.path); self.send_response(200 if body else 404); self.send_header("Content-Length", str(len(body or b"") + cut[0])); self.end_headers(); self.wfile.write(body or b"")
            def log_message(self, *a): pass
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close); self.addCleanup(s.shutdown)
        home = self.d / "home"; home.mkdir(); gh = home / ".local/bin/gh"
        go = lambda **e: self.run_tool("install-gh", **{"HOME": str(home), "AX_GH_RELEASES": "http://127.0.0.1:%d" % s.server_port, **e})
        self.assertEqual(go()[0], 1); self.assertFalse(gh.exists())                                       # 내려받지 못함
        files["/download/v9.9.9/%s.zip" % top] = zipped; files["/download/v9.9.9/gh_9.9.9_checksums.txt"] = good.replace(good[:4], "0000", 1).encode()
        c, o = go(); self.assertEqual(c, 1); self.assertIn("다릅니다", o); self.assertFalse(gh.exists())    # 내용이 공식 값과 다름
        files["/download/v9.9.9/gh_9.9.9_checksums.txt"] = good.encode()
        cut[0] = 9; c, o = go(); self.assertEqual(c, 1); self.assertIn("내려받지 못했습니다", o); cut[0] = 0      # 받다가 끊김
        gh.parent.mkdir(parents=True, exist_ok=True); gh.parent.chmod(0o500)
        try: c, o = go()
        finally: gh.parent.chmod(0o700)
        if os.geteuid(): self.assertEqual(c, 1); self.assertIn("쓸 수 없습니다", o)
        c, o = go(); self.assertEqual(c, 0, o); self.assertIn("9.9.9", o)
        self.assertEqual(subprocess.run([str(gh), "--version"], capture_output=True, text=True).stdout, "gh version 9.9.9\n")
        self.assertEqual([x.name for x in gh.parent.iterdir()], ["gh"])
        aside = self.d / ".aside/runtime/home"; aside.mkdir(parents=True)
        c, o = go(HOME=str(aside)); self.assertEqual(c, 1); self.assertIn("모두 허용", o); self.assertFalse((aside / ".local").exists())


if __name__ == "__main__": unittest.main()
