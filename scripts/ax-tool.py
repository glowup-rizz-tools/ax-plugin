"""도구 만들기·점검·저장·배포 도우미. 표준 라이브러리만 쓴다. 비밀값(주소·비밀번호)은 어떤 명령도 출력하지 않는다.
  ax-tool.py find [폴더...]                          만들어 둔 도구로 보이는 폴더를 찾는다(기본: 지금 폴더)
  ax-tool.py check <폴더> [--json] [--offline]       기술 스택, DB, Railway·Supabase 연결 상태를 점검한다(아무것도 바꾸지 않는다)
  ax-tool.py create <이름> --owner <이메일>  표준 틀로 새 도구 폴더를 만든다(덮어쓰지 않는다)
  ax-tool.py env-init <폴더>                         .env.local 을 준비한다(로그인 서버와 DB 주소 칸은 비워 둔다)
  ax-tool.py env-check <폴더>                        .env.local 이 채워졌는지, DB 주소 종류가 맞는지 본다
  ax-tool.py env-encode <폴더> [--keep-brackets]     DB 비밀번호에 든 기호를 주소에 쓸 수 있게 바꾼다(@ → %40). 여러 번 실행해도 같다
  ax-tool.py env-push <폴더> --service <이름>        .env.local 의 값을 Railway 변수로 넣는다
  ax-tool.py deploy <폴더> --service <이름>          표준 점검 뒤 Railway 에 올리고 끝날 때까지 기다린다
  ax-tool.py verify <폴더> --url <https 주소>        켜져 있는지, 로그인 없이는 막히는지, 로그인 서버에 등록됐는지 확인한다
  ax-tool.py save <폴더> [--message <설명>]          표준 점검과 비밀값 검사 뒤 회사 GitHub 비공개 저장소에 저장한다
  ax-tool.py access                                  GitHub 와 Railway 에 로그인했는지, 회사 공간에 초대받았는지 본다(아무것도 바꾸지 않는다)
  ax-tool.py answer <yes|no>                         "만들어 둔 도구가 있나요?"의 답을 기록한다(no 면 다시 묻지 않는다)
  ax-tool.py hook                                    (세션 시작 훅) 처음이면 첫 질문을, 그 뒤에는 표준과 다른 도구를 알린다
"""
import hashlib, json, os, pathlib, re, shutil, stat, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOME = pathlib.Path.home()
RAILWAY_CONFIG = pathlib.Path(os.environ.get("AX_RAILWAY_CONFIG", str(HOME / ".railway" / "config.json")))
NOTICE = pathlib.Path(os.environ.get("AX_NOTICE_FILE", str(HOME / ".ax" / "notice.json")))
NOTICE_DAYS = 7
START = pathlib.Path(os.environ.get("AX_START_FILE", str(HOME / ".ax" / "start.json")))
WORKSPACE = os.environ.get("AX_RAILWAY_WORKSPACE", "developerrizz's Projects")   # 도구를 올리는 Railway 작업 공간. 다른 곳에는 올리지 않는다
ORG = os.environ.get("AX_GITHUB_ORG", "Glowup-Rizz-Official")   # 도구 소스를 저장하는 조직(플러그인 저장소의 조직과 다르다)
MARKERS = ("package.json", "requirements.txt", "pyproject.toml", "Pipfile", "app.py", "main.py", "go.mod", "pom.xml", "build.gradle",
           "build.gradle.kts", "composer.json", "Gemfile", "appsscript.json", ".clasp.json", "index.html")
SKIP = {"node_modules", "Library", "AppData", "Applications", "venv", "env", "dist", "build", "out", "target", "vendor", "__pycache__", "site-packages"}
CODE = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".py", ".html", ".vue", ".svelte", ".php", ".rb", ".go", ".java", ".kt", ".gs"}
ENV_SAMPLE = re.compile(r"(example|sample|template)$", re.I)
LIVE = {"SUCCESS", "SLEEPING"}
ENDED_BAD = {"FAILED", "CRASHED", "REMOVED", "SKIPPED"}


def die(msg, code=1):
    print("오류: " + msg, file=sys.stderr); sys.exit(code)


def read(p, limit=400_000):
    try:
        with open(p, encoding="utf-8", errors="ignore") as f: return f.read(limit)
    except OSError: return ""


def load_text(t):
    try: v = json.loads(t)
    except ValueError: return {}
    return v if isinstance(v, dict) else {}


def load_json(p): return load_text(read(p, 5_000_000))


def save_state(p, v):
    try: p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(v), encoding="utf-8"); return True
    except OSError: return False


def run(args, cwd=None, inp=None, timeout=60):
    """(종료 코드, 표준 출력). 명령이 없거나 시간이 지나면 (None, "")."""
    exe = shutil.which(args[0])
    if not exe: return None, ""
    try:
        r = subprocess.run([exe] + args[1:], cwd=cwd, input=inp, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, encoding="utf-8", errors="replace")
        return r.returncode, r.stdout
    except (OSError, subprocess.TimeoutExpired): return None, ""


def folder(arg):
    d = pathlib.Path(arg).expanduser().resolve()
    if not d.is_dir(): die("폴더가 없습니다: %s" % arg)
    return d


# ---------- 찾기
def is_tool_dir(d):
    return any((d / m).is_file() for m in MARKERS)


def find(roots, depth=4):
    found = []
    def walk(d, n):
        if is_tool_dir(d): found.append(d); return
        if n == 0: return
        try: kids = sorted(x for x in d.iterdir() if x.is_dir() and not x.is_symlink())
        except OSError: return
        for k in kids:
            if k.name.startswith(".") or k.name in SKIP: continue
            walk(k, n - 1)
    for r in roots: walk(r, depth)
    return found


# ---------- 환경 변수 파일
def parse_env(text):
    out = {}
    for line in text.splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
        if not m: continue
        v = m.group(2)
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'": v = v[1:-1]
        out[m.group(1)] = v
    return out


# 비밀번호에 @ : / 가 있어도 찾도록, 앞은 첫 번째 ':' 까지, 뒤는 마지막 '@서버주소' 부터로 본다
DB_URL = re.compile(r"(postgres(?:ql)?://[^:/@\s]+:)(.*)(@[A-Za-z0-9.-]+(?::\d+)?/[\w-]+(?:\?[^@]*)?)")
PLACEHOLDER = re.compile(r"\[?YOUR[-_ ]?(DATABASE[-_ ]?)?PASSWORD\]?", re.I)
URL_SAFE = re.compile(r"(?:[A-Za-z0-9._~-]|%[0-9A-Fa-f]{2})*")


def db_encode(url):
    """비밀번호 부분만 주소용 표기(@ → %40)로 바꾼 주소. 이미 바꿨거나 나눌 수 없으면 그대로 돌려준다."""
    m = DB_URL.fullmatch(url)
    if not m or URL_SAFE.fullmatch(m.group(2)): return url
    return m.group(1) + urllib.parse.quote(m.group(2), safe="") + m.group(3)


def db_kind(url):
    """DB 주소의 종류만 돌려준다(주소 자체는 밖으로 내보내지 않는다)."""
    if PLACEHOLDER.search(url): return "no-password"
    url = db_encode(url)
    try:
        u = urllib.parse.urlsplit(url); host = (u.hostname or "").lower(); port = u.port or 5432
    except ValueError: return "invalid"
    if u.scheme not in ("postgres", "postgresql"): return "not-postgres"
    if not u.password: return "no-password"
    if not DB_URL.fullmatch(url): return "invalid"
    if host.endswith(".pooler.supabase.com"): return "supabase-session" if port == 5432 else "supabase-transaction"
    if host.endswith(".supabase.co"): return "supabase-direct"
    if host in ("localhost", "127.0.0.1"): return "local"
    return "other-postgres"


def supabase_hint(values):
    """환경 변수 값들에서 Supabase 사용 여부를 본다. 반환: DB 연결 종류 또는 'api' 또는 None"""
    kinds = [db_kind(v) for v in values if re.match(r"postgres(ql)?://", v)]
    for k in kinds:
        if k.startswith("supabase"): return k
    return "api" if any(re.match(r"https://[a-z0-9]+\.supabase\.co", v) for v in values) else None


def env_files(d):
    return [p for p in sorted(d.glob(".env*")) if p.is_file() and not ENV_SAMPLE.search(p.name)]


# ---------- Railway
def railway_link(d):
    projects = load_json(RAILWAY_CONFIG).get("projects") or {}
    best = None
    for k, v in projects.items():
        try: p = pathlib.Path(k).resolve()
        except OSError: continue
        if (p == d or p in d.parents) and p != HOME and (best is None or len(p.parts) > len(best[0].parts)): best = (p, v)
    return best


def railway_state(d, offline):
    r = {"linked": False, "deployed": None, "status": None, "project": None, "domains": [], "open_to_anyone": None, "supabase": None, "note": ""}
    link = railway_link(d)
    if link: r["linked"] = True; r["project"] = link[1].get("name")
    if offline: return r
    if not shutil.which("railway"): r["note"] = "Railway 명령 도구가 없어 배포 여부를 직접 확인하지 못했습니다"; return r
    if run(["railway", "whoami"])[0] != 0: r["note"] = "Railway 로그인이 필요해 배포 여부를 직접 확인하지 못했습니다"; return r
    if not link: r["deployed"] = False; r["note"] = "이 폴더는 Railway 와 연결돼 있지 않습니다(다른 컴퓨터나 GitHub 로 배포했을 수 있으니 직원에게 묻기)"; return r
    rows = deployments(d)
    if rows is None: r["note"] = "Railway 서비스가 정해지지 않았거나 조회하지 못했습니다"; return r
    r["status"] = rows[0]["status"] if rows else None
    r["deployed"] = any(x["status"] in LIVE for x in rows)
    out = run(["railway", "domain", "list", "--json"], cwd=d)[1]
    r["domains"] = sorted(set(re.findall(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.up\.railway\.app", out)))
    vals = [v for v in load_vars(d).values() if isinstance(v, str)]
    r["supabase"] = supabase_hint(vals)
    if r["deployed"] and r["domains"]: r["open_to_anyone"] = http_status("https://%s/" % r["domains"][0]) == 200
    return r


def svc(service): return ["-s", service] if service else []


def deployments(d, service=None):
    code, out = run(["railway", "deployment", "list", "--json", "--limit", "10"] + svc(service), cwd=d)
    if code != 0: return None
    try: rows = json.loads(out)
    except ValueError: return None
    return [{"id": x.get("id"), "status": x.get("status")} for x in rows] if isinstance(rows, list) else None


def load_vars(d):
    code, out = run(["railway", "variable", "list", "--json"], cwd=d)
    try: v = json.loads(out) if code == 0 else {}
    except ValueError: v = {}
    return v if isinstance(v, dict) else {}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a): return None      # 로그인 화면으로 보내는지 직접 본다


def http_open(url):
    """(응답 코드, 보내는 주소). 연결하지 못하면 (None, "")."""
    req = urllib.request.Request(url, headers={"User-Agent": "ax-tool", "Accept": "text/html"})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=20) as r: return r.status, ""
    except urllib.error.HTTPError as e: return e.code, e.headers.get("Location") or ""
    except (urllib.error.URLError, OSError, ValueError): return None, ""


def http_status(url): return http_open(url)[0]


def safe_url(url):
    try: u = urllib.parse.urlsplit(url); host = u.hostname
    except ValueError: return False
    return bool(host) and (u.scheme == "https" or (u.scheme == "http" and host in ("127.0.0.1", "localhost")))


# ---------- 기술 스택
def scan_code(d, max_files=400):
    text, exts, n = [], {}, 0
    for base, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in SKIP]
        for f in files:
            e = os.path.splitext(f)[1].lower()
            if e in CODE and f != "check-standards.mjs":   # 점검기 안의 금지 목록을 사용 흔적으로 보지 않는다
                exts[e] = exts.get(e, 0) + 1; n += 1
                if n <= max_files: text.append(read(os.path.join(base, f), 60_000))
    return "\n".join(text), exts


DB_SIGNS = [
    ("SQLite", r"better-sqlite3|\bsqlite3\b|node:sqlite|sqlite://"), ("MySQL", r"\bmysql2?\b['\"/:]|pymysql|mysqlclient|mysql://"),
    ("MongoDB", r"\bmongoose\b|['\"]mongodb['\"]|pymongo|mongodb(\+srv)?://"), ("Firebase", r"firebase(-admin)?/|firebase_admin|['\"]firebase['\"]"),
    ("구글 시트", r"SpreadsheetApp|spreadsheets\.values|\bgspread\b"), ("엑셀·CSV 파일", r"\bopenpyxl\b|\.to_csv\(|\.to_excel\("),
    ("브라우저 저장소(localStorage)", r"localStorage\.setItem|indexedDB\.open"),
]


# 표준 틀이 아닌 도구의 DB 구조에서 꼭 고쳐야 하는 것. SQL 파일, Prisma, ORM 코드를 함께 본다
SCHEMA_SIGNS = [
    ("DB 관계: 물리 외래 키 → 논리 FK(필수)", r"\bREFERENCES\s+[\"`\[\w]|\bFOREIGN\s+KEY\b|\bForeignKey\(|\.references\(\s*\(|@relation\([^)]*fields"),
    ("DB ID: uuid·int → bigint 순번", r"(?i)\bid[\"`\]]?\s+(?:uuid|int|integer|smallint|serial|int4)\b|\b(?:uuid|int|integer|serial)\s+(?:not\s+null\s+)?(?:auto_?increment\s+)?primary\s+key|@default\((?:uuid|cuid)\(|\b(?:uuid|serial|integer)\(\s*['\"]id['\"]|Column\(\s*(?:Integer|UUID)\b[^)\n]*primary_key"),
]


MOCK_SIGN = r"\b(?:mock|dummy|fake|sample)[A-Za-z_]*\s*(?::[^=\n]{1,80})?=\s*[\[{]|from\s+['\"][^'\"]*(?:mock|dummy|fixtures?)[^'\"]*['\"]"


STD_FRONT = "Vite + React"


def schema_issues(d):
    text = []
    for base, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in SKIP | {"test", "tests", "__tests__"}]
        if pathlib.Path(base) == d / "db" and "migrations" in dirs: dirs.remove("migrations")   # 표준 점검(R10)이 본다
        for f in files:
            e = os.path.splitext(f)[1].lower()
            if f.startswith("check-") or e not in CODE | {".sql", ".prisma"}: continue
            t = read(os.path.join(base, f), 200_000)
            text.append(re.sub(r"/\*.*?\*/|--[^\n]*", " ", t, flags=re.S) if e == ".sql" else t)
    hay = "\n".join(text)
    return [n for n, p in SCHEMA_SIGNS if re.search(p, hay)]


def stack_state(d):
    pkg = load_json(d / "package.json"); deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
    text, exts = scan_code(d)
    pyreq = read(d / "requirements.txt") + read(d / "pyproject.toml")
    hay = text + "\n" + "\n".join("'%s'" % k for k in deps) + "\n" + pyreq
    ts = "typescript" in deps or (d / "tsconfig.json").exists()
    if (d / "appsscript.json").exists() or (d / ".clasp.json").exists(): lang = "Google Apps Script"
    elif pkg: lang = "TypeScript" if ts else "JavaScript"
    elif exts.get(".py") or pyreq.strip(): lang = "Python"
    elif exts.get(".html"): lang = "HTML 파일"
    else: lang = next((n for e, n in ((".php", "PHP"), (".rb", "Ruby"), (".go", "Go"), (".kt", "Kotlin"), (".java", "Java")) if exts.get(e)), "알 수 없음")
    pick = lambda pairs: next((n for k, n in pairs if k in deps), None)
    front = pick((("next", "Next.js"), ("nuxt", "Nuxt"), ("@sveltejs/kit", "SvelteKit"), ("svelte", "Svelte"), ("vue", "Vue"), ("@angular/core", "Angular"), ("react-scripts", "Create React App")))
    if not front and "react" in deps: front = STD_FRONT if "vite" in deps else "React"
    if not front and "vite" in deps: front = "Vite"
    back = pick((("express", "Express"), ("fastify", "Fastify"), ("@nestjs/core", "NestJS"), ("koa", "Koa"), ("hono", "Hono")))
    web = " + ".join(x for x in (front, back) if x) or None
    if not web and lang == "Python":
        web = next((n for k, n in (("streamlit", "Streamlit"), ("django", "Django"), ("flask", "Flask"), ("fastapi", "FastAPI"), ("gradio", "Gradio")) if re.search(r"\b%s\b" % k, hay, re.I)), None)
    stores = [n for n, p in DB_SIGNS if re.search(p, hay)]
    if "pg" in deps or re.search(r"psycopg|asyncpg|['\"]postgres['\"]", hay): stores.insert(0, "PostgreSQL")
    if "@supabase/supabase-js" in deps or re.search(r"\bfrom supabase\b|supabase\.createClient", hay): stores.insert(0, "Supabase API")

    convert, adjust = [], []
    if lang != "TypeScript": convert.append("언어: %s → TypeScript(Node.js 22 이상)" % lang)
    if lang in ("TypeScript", "JavaScript"):
        if front and front != STD_FRONT: convert.append("화면 틀: %s → %s" % (front, STD_FRONT))
        if back != "Express" and (back or front): convert.append("서버 틀: %s → Express" % (back or ("Next.js" if front == "Next.js" else "없음")))
    for s in stores:
        if s not in ("PostgreSQL", "Supabase API"): convert.append("저장 방식: %s → PostgreSQL(Supabase)" % s)
    if "Supabase API" in stores: adjust.append("화면이나 코드에서 Supabase 를 직접 부름 → 서버의 저장소 계층에서 PostgreSQL 로 접속")
    places = list(dict.fromkeys("PostgreSQL" if x == "Supabase API" else x for x in stores))
    if len(places) > 1: convert.append("데이터 이원화: %s 에 나뉘어 저장됨 → PostgreSQL 한 곳으로 합치기(필수)" % ", ".join(places))
    screen = bool(front or web in ("Streamlit", "Gradio") or exts.get(".html") or exts.get(".jsx") or exts.get(".tsx"))
    mock = bool(re.search(MOCK_SIGN, text, re.I)); ui_only = screen and not stores
    if ui_only: convert.append("저장 기능 없음: 화면만 있는 도구로 보임%s → 화면을 분석해 표를 설계하고 실제 저장으로 연결" % ("(예시 데이터 사용)" if mock else ""))
    elif mock: adjust.append("예시 데이터(mock)가 코드에 남아 있음 → 실제 저장된 데이터로 교체")
    schema = schema_issues(d); adjust += schema
    gate = read(d / "platform" / "gate.mjs")
    if "LOGIN_ISSUER" not in gate: adjust.append("접속 잠금이 %s" % ("옛 방식입니다 → 회사 로그인으로 교체" if "AX_ALB_ARN" in gate or "TOOL_PASSWORD" in gate else "없습니다 → 회사 로그인 추가"))
    if lang == "TypeScript":
        code, out = run_checker(d)
        if code not in (0, None): adjust.append("표준 점검 위반 %d건" % len(re.findall(r"^ - \[R", out, re.M)))
    level = "convert" if convert else "adjust" if adjust else "ok"
    return {"level": level, "language": lang, "framework": web, "stores": stores, "ui_only": ui_only, "mock_data": mock, "split_data": len(places) > 1, "schema": schema, "convert": convert, "adjust": adjust}


def run_checker(d):
    exe = shutil.which("node")
    if not exe: return None, ""
    try:
        r = subprocess.run([exe, str(ROOT / "templates" / "tool" / "scripts" / "check-standards.mjs"), str(d)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60, encoding="utf-8", errors="replace")
        return r.returncode, r.stdout
    except (OSError, subprocess.TimeoutExpired): return None, ""


def other_hosts(d):
    marks = (("Vercel", ("vercel.json", ".vercel")), ("Netlify", ("netlify.toml", ".netlify")), ("Fly.io", ("fly.toml",)), ("Render", ("render.yaml",)), ("Firebase Hosting", ("firebase.json",)))
    return [n for n, fs in marks if any((d / f).exists() for f in fs)]


def inspect(d, offline=False):
    vals = [v for p in env_files(d) for v in parse_env(read(p)).values()]
    rail = railway_state(d, offline)
    local = supabase_hint(vals)
    project = (d / "supabase" / "config.toml").exists() or (d / "supabase" / ".temp" / "project-ref").exists()
    tracked = [x for x in run(["git", "ls-files", "--", ".env*"], cwd=d)[1].splitlines() if x and not ENV_SAMPLE.search(x)]
    return {"path": str(d), "name": d.name, "stack": stack_state(d), "railway": rail,
            "supabase": {"deployed_app_uses": rail.pop("supabase"), "local_env": local, "project_folder": project},
            "other_hosts": other_hosts(d), "secret_files_in_git": tracked}


def cmd_check(d, as_json, offline):
    r = inspect(d, offline)
    if as_json: print(json.dumps(r, ensure_ascii=False, indent=2)); return 0
    s, rw, sb = r["stack"], r["railway"], r["supabase"]
    yn = lambda v: {True: "예", False: "아니오", None: "확인 못 함"}[v]
    print("[도구] %s" % r["name"])
    print("[기술] %s%s / 저장: %s" % (s["language"], " + " + s["framework"] if s["framework"] else "", ", ".join(s["stores"]) or "찾지 못함"))
    print("[표준] " + {"ok": "맞음", "adjust": "일부 고쳐야 함", "convert": "전환 필요"}[s["level"]])
    for x in s["convert"] + s["adjust"]: print("  - " + x)
    print("[Railway] 폴더 연결: %s / 배포됨: %s%s" % (yn(rw["linked"]), yn(rw["deployed"]), " (최근 상태 %s)" % rw["status"] if rw["status"] else ""))
    for x in rw["domains"]: print("  - 주소: https://" + x)
    if rw["note"]: print("  - " + rw["note"])
    if rw["open_to_anyone"]: print("  - 주의: 로그인 없이 누구나 열 수 있습니다")
    names = {"supabase-session": "연결됨", "supabase-transaction": "연결됨(6543 주소라 바꿔야 함)", "supabase-direct": "연결됨(Direct 주소라 바꿔야 함)", "api": "API 로만 사용"}
    print("[Supabase] 배포된 앱: %s / 이 컴퓨터 설정: %s" % (names.get(sb["deployed_app_uses"], "확인되지 않음"), names.get(sb["local_env"], "없음")))
    if r["other_hosts"]: print("[다른 배포 흔적] " + ", ".join(r["other_hosts"]))
    if r["secret_files_in_git"]: print("[주의] 비밀 설정 파일이 저장소에 올라가 있습니다: " + ", ".join(r["secret_files_in_git"]))
    return 0


# ---------- 만들기
def cmd_create(name, owner):
    if not re.fullmatch(r"ax-[a-z0-9-]{2,40}", name): die("이름은 'ax-'로 시작하는 소문자·숫자·하이픈 5~43자여야 합니다: %s" % name)
    if not owner or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", owner): die("담당자 이메일이 필요합니다(--owner 이메일)")
    dest = pathlib.Path.cwd() / name
    if dest.exists(): die("이미 같은 이름의 폴더가 있어 그대로 둡니다: ./%s" % name)
    shutil.copytree(ROOT / "templates" / "tool", dest, ignore=shutil.ignore_patterns("node_modules", "dist", ".env.local"))
    for p in dest.rglob("*"):
        if not p.is_file(): continue
        try:
            with open(p, encoding="utf-8", newline="") as f: s = f.read()
        except (UnicodeDecodeError, OSError): continue
        n = s.replace("__TOOL_ID__", name).replace("__OWNER__", owner.lower())
        if n != s:
            with open(p, "w", encoding="utf-8", newline="") as f: f.write(n)   # Windows 에서 줄바꿈이 바뀌지 않게
    print("도구 폴더를 만들었습니다: ./%s" % name)
    print("다음: ax-tool.json 의 purpose(하는 일)와 dept(부서)를 채우고, 폴더 안에서 npm ci 를 실행하세요.")
    return 0


# ---------- 배포 준비
def env_local(d): return d / ".env.local"


def ensure_ignored(d):
    ignored = any(re.fullmatch(r"\.env(\*|\.\*|\.local|\*\.local|\.\*\.local)", l.strip()) for l in read(d / ".gitignore").splitlines())
    if not ignored:
        with open(d / ".gitignore", "a", encoding="utf-8", newline="") as f: f.write("\n.env*\n!.env.example\n")
        print(".gitignore 에 비밀 설정 파일을 올리지 않는 줄을 추가했습니다")


def cmd_env_init(d):
    p = env_local(d); ensure_ignored(d)
    cur = parse_env(read(p)); tool = load_json(d / "ax-tool.json").get("tool_id") or d.name
    add = []
    if not cur.get("TOOL_ID"): add.append("TOOL_ID=" + tool)
    if "LOGIN_ISSUER" not in cur: add.append("# 회사 로그인 서버 주소. 개발팀이 도구를 등록하고 알려 줍니다(비밀값 아님)\nLOGIN_ISSUER=")
    if "DATABASE_URL" not in cur: add.append("# Supabase > Connect > Session pooler 주소를 = 뒤에 붙여 넣으세요. [YOUR-DATABASE-PASSWORD] 자리에는 대괄호까지 지우고 DB 비밀번호를 넣습니다\nDATABASE_URL=")
    if add:
        old = read(p)
        # 처음부터 본인만 읽을 수 있게 만든다
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8", newline="") as f: f.write(("\n" if old and not old.endswith("\n") else "") + "\n".join(add) + "\n")
    try: os.chmod(p, stat.S_IRUSR | stat.S_IWUSR)
    except OSError: pass
    print("준비했습니다: %s" % p)
    return cmd_env_check(d)


KIND_MSG = {
    "supabase-session": None, "local": "이 컴퓨터의 DB 주소입니다. 배포하려면 Supabase 의 Session pooler 주소가 필요합니다",
    "supabase-transaction": "Transaction pooler(6543) 주소입니다. Session pooler(5432) 주소로 바꾸세요",
    "supabase-direct": "Direct 주소입니다. Railway 에서 연결되지 않을 수 있으니 Session pooler 주소로 바꾸세요",
    "no-password": "비밀번호 자리([YOUR-DATABASE-PASSWORD])에 DB 비밀번호가 들어가지 않았습니다", "not-postgres": "PostgreSQL 주소가 아닙니다(postgresql:// 로 시작해야 합니다)",
    "invalid": "주소의 일부가 빠졌거나 두 번 들어간 것 같습니다. Session pooler 주소를 다시 복사해 넣으세요", "other-postgres": "Supabase 주소가 아닙니다",
}


def env_problems(d):
    e = parse_env(read(env_local(d))); bad = []
    login = e.get("LOGIN_ISSUER", "")
    if not login: bad.append("LOGIN_ISSUER 가 비어 있습니다. 개발팀에 도구 등록을 요청하고 로그인 서버 주소를 받으세요")
    elif not safe_url(login): bad.append("LOGIN_ISSUER 는 https:// 로 시작하는 주소여야 합니다")
    url = e.get("DATABASE_URL", "")
    if not url: bad.append("DATABASE_URL 이 비어 있습니다")
    elif KIND_MSG[db_kind(url)]: bad.append("DATABASE_URL: " + KIND_MSG[db_kind(url)])
    elif db_encode(url) != url: bad.append("DATABASE_URL: 비밀번호에 기호가 있습니다. env-encode 로 주소에 맞게 바꾸세요")
    return e, bad


def cmd_env_encode(d, keep):
    """DATABASE_URL 의 비밀번호 부분만 주소용 표기로 바꾼다. 확실하지 않으면 파일을 바꾸지 않는다. 값은 출력하지 않는다."""
    p = env_local(d)
    try:
        with open(p, encoding="utf-8", newline="") as f: text = f.read()
    except (OSError, UnicodeDecodeError): die("설정 파일을 읽지 못했습니다. 먼저 env-init 을 실행하세요")
    rows = list(re.finditer(r"^([ \t]*(?:export[ \t]+)?DATABASE_URL[ \t]*=)([^\r\n]*)", text, re.M))
    if len(rows) != 1: die("설정 파일에 DATABASE_URL 줄이 하나만 있어야 합니다(지금 %d개)" % len(rows))
    m = rows[0]; url = parse_env(m.group(0)).get("DATABASE_URL", "")
    if not url: die("바꾸지 않았습니다. DATABASE_URL 이 비어 있습니다")
    kind = db_kind(url); part = DB_URL.fullmatch(url)
    if kind in ("no-password", "not-postgres", "invalid") or not part or "://" in part.group(2): die("바꾸지 않았습니다. " + (KIND_MSG[kind] or KIND_MSG["invalid"]))
    pw = part.group(2)
    if pw[0] == "[" and pw[-1] == "]" and not keep: die("바꾸지 않았습니다. 비밀번호가 대괄호로 싸여 있습니다. 안내 글자의 대괄호가 남은 것이면 지우고, 정말 비밀번호의 일부면 --keep-brackets 를 붙여 다시 하세요")
    new = db_encode(url)
    if new == url: print("바꿀 기호가 없습니다(이미 바꿨거나 글자와 숫자만 있음)"); return 0
    try:
        with open(p, "r+", encoding="utf-8", newline="") as f: f.write(text[:m.start(2)] + new + text[m.end(2):]); f.truncate()
    except OSError: die("설정 파일에 쓰지 못했습니다")
    print("비밀번호의 기호를 주소에 맞게 바꿨습니다. 실제 DB 비밀번호는 그대로입니다"); return 0


def cmd_env_check(d):
    _, bad = env_problems(d)
    for x in bad: print(" - " + x)
    print("채울 것이 남았습니다" if bad else "설정이 모두 채워졌습니다")
    return 1 if bad else 0


def need_railway(d):
    if not shutil.which("railway"): die("Railway 명령 도구가 없습니다")
    if run(["railway", "whoami"])[0] != 0: die("Railway 로그인이 필요합니다(railway login)")
    link = railway_link(d); pid = link and link[1].get("project")
    if not pid: die("이 폴더가 Railway 프로젝트와 연결돼 있지 않습니다. 회사 작업 공간(%s)에 프로젝트를 만들거나 연결하세요" % WORKSPACE)
    code, out = run(["railway", "list", "--json"], cwd=d)
    try: rows = json.loads(out) if code == 0 else None
    except ValueError: rows = None
    if not isinstance(rows, list): die("프로젝트가 어느 작업 공간에 있는지 확인하지 못해 멈췄습니다. 잠시 뒤 다시 하세요")
    # 확인되지 않으면 올리지 않는다
    if not any(x.get("id") == pid and (x.get("workspace") or {}).get("name") == WORKSPACE for x in rows):
        die("회사 작업 공간(%s)의 프로젝트가 아니어서 멈췄습니다. 다른 작업 공간에는 올리지 않습니다" % WORKSPACE)


def cmd_env_push(d, service):
    e, bad = env_problems(d)
    if bad: die("먼저 채워 주세요:\n - " + "\n - ".join(bad))
    need_railway(d)
    e["PORT"] = "3000"; e["TOOL_ID"] = load_json(d / "ax-tool.json").get("tool_id") or e.get("TOOL_ID") or d.name
    for k, v in sorted(e.items()):
        if not v or k == "NODE_ENV" or k.startswith("RAILWAY_"): continue
        # 값은 명령줄이 아니라 표준 입력으로 넘긴다(프로세스 목록·기록에 남지 않게)
        if run(["railway", "variable", "set", k, "--stdin", "--skip-deploys"] + svc(service), cwd=d, inp=v)[0] != 0: die("Railway 변수를 넣지 못했습니다: %s" % k)
        print(" - 넣음: " + k)
    return 0


def cmd_deploy(d, service, timeout=900):
    if "LOGIN_ISSUER" not in read(d / "platform" / "gate.mjs"): die("접속 잠금(platform/gate.mjs)이 없거나 옛 방식이라 올리지 않습니다. 먼저 ax-convert 로 전환하세요")
    if "platform/gate.mjs" not in read(d / "Dockerfile"): die("Dockerfile 이 접속 잠금을 거치지 않습니다. 표준 틀의 Dockerfile 을 쓰세요")
    code, out = run_checker(d)
    if code is None: die("Node.js 22 이상이 필요합니다")
    if code != 0: die("표준 점검을 통과하지 못했습니다\n" + out)
    need_railway(d)
    before = {x["id"] for x in (deployments(d, service) or [])}
    if run(["railway", "up", "--detach"] + svc(service), cwd=d, timeout=300)[0] != 0: die("Railway 에 올리지 못했습니다. railway status 로 프로젝트와 서비스를 확인하세요")
    print("올렸습니다. 빌드를 기다립니다(보통 몇 분)", flush=True)
    end = time.time() + timeout; last = None
    while time.time() < end:
        new = [x for x in (deployments(d, service) or []) if x["id"] not in before]
        st = new[0]["status"] if new else None
        if st != last: print(" - 상태: %s" % st, flush=True); last = st
        if st in LIVE: print("배포 완료"); return 0
        if st in ENDED_BAD: die("배포가 실패했습니다(%s). railway logs --build 와 railway logs 를 확인하세요" % st)
        time.sleep(float(os.environ.get("AX_POLL_SECONDS", "8")))
    die("시간 안에 끝나지 않았습니다. railway deployment list 로 확인하세요")


def cmd_verify(d, url):
    if not safe_url(url): die("https 주소만 확인합니다")
    u = urllib.parse.urlsplit(url); base = "%s://%s" % (u.scheme, u.netloc)
    issuer = parse_env(read(env_local(d))).get("LOGIN_ISSUER", "").rstrip("/")
    health = http_status(base + "/healthz"); anon, to = http_open(base + "/")
    locked = anon == 303 and bool(issuer) and to.startswith(issuer + "/")
    # 등록되지 않은 도구나 주소면 로그인 서버가 400 으로 거절한다
    login = http_status(to) if locked else None
    ok = [health == 200, locked, login is not None and 200 <= login < 400]
    for good, text, got in zip(ok, ("앱이 켜져 있음", "로그인 없이는 막힘", "로그인 서버에 이 도구와 주소가 등록됨"), (health, anon, login)):
        print(" - %s: %s (응답 %s)" % (text, "확인" if good else "실패", got if got is not None else "없음"))
    if anon == 200: print("주의: 로그인 없이 누구나 열 수 있습니다. railway domain delete 로 주소를 바로 내리세요")
    if locked and not ok[2]: print("개발팀에 도구 이름과 주소를 보내 등록을 확인하세요: %s" % base)
    if all(ok): print("남은 확인: 권한이 있는 사람이 직접 로그인해 열어 보기")
    return 0 if all(ok) else 1


# ---------- 세션 시작 알림(인터넷을 쓰지 않고, 파일도 도구 폴더에는 쓰지 않는다)
# ---------- 저장소에 저장
SECRET_NAME = re.compile(r"(^|/)(\.env(\..+)?|client_secret[^/]*|credentials[^/]*\.json|service[-_]?account[^/]*\.json|id_(rsa|ed25519)|[^/]+\.(pem|p12|pfx|key))$|(^|/)secrets/", re.I)
DATA_NAME = re.compile(r"\.(xlsx?|xlsm|csv|tsv|sqlite3?|db|dump|bak)$", re.I)
SECRET_TEXT = [
    ("DB 접속 주소", re.compile(r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?)://[^\s:/@\"'`<>${}]+:(?!\[|\$|<|\{)[^\s@\"'`<>]{6,}@(?!localhost|127\.0\.0\.1)", re.I)),
    ("비공개 키", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")),
    ("서비스 키", re.compile(r"\b(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36}|github_pat_\w{40,}|xox[abprs]-[A-Za-z0-9-]{20,}|sk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}|AIza[\w-]{35}|sb_secret_[\w-]{20,}|sbp_[0-9a-f]{40})")),
]


def git(d, *a, timeout=60): return run(["git"] + list(a), cwd=d, timeout=timeout)


def secret_kinds(text): return [n for n, p in SECRET_TEXT if p.search(text)]


def is_secret_file(f): return bool(SECRET_NAME.search(f)) and not ENV_SAMPLE.search(f)


def save_blockers(d):
    """올리면 안 되는 것. 값은 돌려주지 않고 파일 이름과 종류만 돌려준다."""
    code, listed = git(d, "ls-files", "-z", "-co", "--exclude-standard")
    if code != 0: return ["파일 목록을 확인하지 못했습니다"]
    out = []
    for f in sorted(set(x for x in listed.split("\0") if x)):
        if is_secret_file(f): out.append("%s: 비밀 설정 파일" % f)
        elif DATA_NAME.search(f): out.append("%s: 데이터 파일(실제 업무 자료일 수 있음)" % f)
        elif (d / f).is_file(): out += ["%s: %s" % (f, k) for k in secret_kinds(read(d / f, 5_000_000))]
    if git(d, "rev-parse", "-q", "--verify", "HEAD")[0] == 0:
        # 지금은 지웠어도 예전 기록에 남아 있으면 함께 올라간다
        code, names = git(d, "-c", "core.quotePath=false", "log", "--name-only", "--format=", "HEAD")
        code2, patch = git(d, "log", "-p", "--no-color", "--no-ext-diff", "--format=", "HEAD", timeout=120)
        if code != 0 or code2 != 0: return out + ["예전 기록을 확인하지 못했습니다"]
        out += ["예전 기록의 %s" % f for f in sorted(set(names.splitlines())) if is_secret_file(f) or DATA_NAME.search(f)]
        if not out: out += ["예전 기록 속 %s" % k for k in secret_kinds(patch)]
    return out


def cmd_save(d, message):
    tool = load_json(d / "ax-tool.json").get("tool_id")
    if not tool or not re.fullmatch(r"ax-[a-z0-9-]{2,40}", tool): die("회사 표준 도구가 아닙니다. 먼저 ax-convert 로 전환하세요")
    code, out = run_checker(d)
    if code is None: die("Node.js 22 이상이 필요합니다")
    if code != 0: die("표준 점검을 통과하지 못했습니다\n" + out)
    if not shutil.which("git"): die("Git 이 없습니다")
    if not shutil.which("gh"): die("GitHub 명령 도구(gh)가 없습니다")
    me = load_text(run(["gh", "api", "user"])[1])
    if not me.get("login"): die("GitHub 로그인이 필요합니다(gh auth login)")

    code, top = git(d, "rev-parse", "--show-toplevel")
    if code == 0 and pathlib.Path(top.strip()).resolve() != d: die("다른 저장소 안에 있는 폴더입니다. 도구 폴더를 그 저장소 밖으로 옮기세요")
    if code != 0 and (git(d, "init", "-q")[0] != 0 or git(d, "symbolic-ref", "HEAD", "refs/heads/main")[0] != 0): die("저장소를 준비하지 못했습니다")
    ensure_ignored(d)
    repo = "%s/%s" % (ORG, tool); origin = git(d, "config", "--get", "remote.origin.url")[1].strip()
    if origin and not re.search(r"github\.com[:/]%s(\.git)?/?$" % re.escape(repo), origin, re.I): die("이미 다른 저장소와 연결돼 있어 바꾸지 않았습니다. 개발팀에 문의하세요")
    if git(d, "symbolic-ref", "-q", "HEAD")[0] != 0: die("작업 중인 브랜치가 없습니다. 개발팀에 문의하세요")
    bad = save_blockers(d)
    if bad: die("올리면 안 되는 내용이 있어 저장하지 않았습니다:\n - " + "\n - ".join(bad))

    code, out = run(["gh", "repo", "view", repo, "--json", "isPrivate"])
    exists = code == 0
    if exists and load_text(out).get("isPrivate") is not True: die("비공개 저장소가 아니어서 올리지 않았습니다: " + repo)
    if exists and not origin: die("같은 이름의 저장소가 이미 있습니다: %s. 같은 도구라면 내려받아 이어서 고치고, 다른 도구라면 이름을 바꾸세요" % repo)
    if origin and not exists: die("연결된 저장소를 열 수 없습니다: %s. 관리자에게 권한을 요청하세요" % repo)

    if not git(d, "config", "user.email")[1].strip():
        # 이 폴더에만 적용한다. 개인 이메일 대신 GitHub 이 주는 주소를 쓴다
        git(d, "config", "user.name", me["login"]); git(d, "config", "user.email", "%s+%s@users.noreply.github.com" % (me["id"], me["login"]))
    if git(d, "status", "--porcelain")[1].strip():
        if git(d, "add", "-A")[0] != 0 or git(d, "commit", "-q", "-m", message or "도구 저장: " + tool)[0] != 0: die("변경 내용을 기록하지 못했습니다")
    if not exists and run(["gh", "repo", "create", repo, "--private", "--source", ".", "--remote", "origin"], cwd=d)[0] != 0:
        die("회사 조직(%s)에 저장소를 만들지 못했습니다. 관리자에게 조직 초대와 저장소 만들기 권한을 요청하세요" % ORG)
    if git(d, "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential", "push", "-q", "-u", "origin", "HEAD", timeout=300)[0] != 0:
        die("저장소에 올리지 못했습니다. 다른 곳에서 먼저 바뀐 내용이 있거나 권한이 없을 수 있습니다. 강제로 덮어쓰지 마세요")
    print("저장했습니다(비공개): https://github.com/" + repo)
    return 0


# ---------- 초대 확인
SUPABASE_ORG = "DevloperRizz"   # 화면에 나오는 철자 그대로다


def github_access():
    if not shutil.which("gh"): return "todo", "GitHub 명령 도구(gh)를 설치해야 합니다"
    if run(["gh", "auth", "status", "--hostname", "github.com"])[0] != 0: return "todo", "로그인이 필요합니다(gh auth login --web)"
    code, out = run(["gh", "api", "user/memberships/orgs/" + ORG])
    m = load_text(out)
    if code == 0 and m.get("state") == "active": return "ok", "초대받았습니다"
    if code == 0 and m.get("state") == "pending": return "todo", "초대가 와 있습니다. https://github.com/orgs/%s/invitation 에서 수락하세요" % ORG
    if str(m.get("status")) == "404": return "invite", "초대가 필요합니다"
    return "unknown", "확인하지 못했습니다. 인터넷 연결과 GitHub 로그인 권한을 확인하세요"


def railway_access():
    if not shutil.which("railway"): return "todo", "Railway 명령 도구를 설치해야 합니다"
    code, out = run(["railway", "whoami", "--json"])
    if code != 0: return "todo", "로그인이 필요합니다(railway login)"
    spaces = load_text(out).get("workspaces")
    if not isinstance(spaces, list): return "unknown", "확인하지 못했습니다. Railway 명령 도구를 업데이트한 뒤 다시 하세요"
    return ("ok", "초대받았습니다") if any(isinstance(w, dict) and w.get("name") == WORKSPACE for w in spaces) else ("invite", "초대가 필요합니다")


def cmd_access():
    rows = [("GitHub 조직 " + ORG, *github_access()), ("Railway 작업 공간 " + WORKSPACE, *railway_access()),
            ("Supabase 조직 " + SUPABASE_ORG, "browser", "명령으로 볼 수 없습니다. https://supabase.com/dashboard 의 조직 목록에서 확인하세요")]
    mark = {"ok": "됨", "todo": "할 일", "invite": "초대 필요", "unknown": "확인 못 함", "browser": "화면에서 확인"}
    for name, state, note in rows: print(" - [%s] %s: %s" % (mark[state], name, note))
    return 0 if all(r[1] in ("ok", "browser") for r in rows) else 1


# ---------- 첫 질문
def cmd_answer(a):
    if a not in ("yes", "no"): die("yes 또는 no 로 적으세요")
    if not save_state(START, {"answer": a, "at": int(time.time())}): die("답을 기록하지 못했습니다: %s" % START)
    print("기록했습니다"); return 0


FIRST_QUESTION = """[AX 첫 시작] AX 플러그인을 처음 쓰는 사용자입니다. 첫 답변에서 사용자의 요청에 먼저 답한 뒤 이렇게 한 번 물어보세요:
"혹시 업무에 쓰려고 만들어 둔 도구가 있나요?"
- 있다고 하면 ax-start 스킬로 이어서 진행하세요(폴더 위치나 Railway 에 올라가 있는지 묻기부터).
- 없다고 하면 ax-start 스킬의 "도구가 없을 때"대로 답을 기록하고, 더 묻지 말고 응원하고 끝내세요."""


def cmd_hook():
    try: cwd = json.loads(sys.stdin.read() or "{}").get("cwd") or os.getcwd()
    except ValueError: cwd = os.getcwd()
    d = pathlib.Path(cwd).resolve()
    start = load_json(START)
    if start.get("answer") == "no": return 0        # 도구가 없다고 답한 사람에게는 다시 묻지 않는다
    if start.get("answer") != "yes":
        # 답을 듣기 전에는 하루에 한 번만 묻는다. 기록하지 못하면 세션마다 묻게 되므로 묻지 않는다
        if time.time() - start.get("asked", 0) >= 86400 and save_state(START, {"asked": int(time.time())}): print(FIRST_QUESTION)
        return 0
    if d == HOME or not d.is_dir() or not is_tool_dir(d) or (d / ".claude-plugin").exists(): return 0
    ours = (d / "ax-tool.json").exists()
    # 원격 저장소가 있는 개발팀 프로젝트에는 끼어들지 않는다
    if not ours and run(["git", "remote"], cwd=d, timeout=5)[1].strip(): return 0
    s = stack_state(d); link = railway_link(d)
    if s["level"] == "ok" and link: return 0
    lines = s["convert"] + s["adjust"] + ([] if link else ["이 컴퓨터에서 Railway 에 연결된 기록이 없음"])
    key, sig = str(d), hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]
    seen = load_json(NOTICE); prev = seen.get(key) or {}
    if prev.get("sig") == sig and time.time() - prev.get("at", 0) < NOTICE_DAYS * 86400: return 0
    seen[key] = {"sig": sig, "at": int(time.time())}
    save_state(NOTICE, seen)
    print("[AX 도구 점검] 지금 폴더의 도구(%s)가 회사 표준과 다르거나 아직 연결되지 않았습니다:" % d.name)
    for x in lines: print("- " + x)
    print("첫 답변에서 사용자의 요청에 먼저 답한 뒤, 이 내용을 쉬운 말로 한 번 알리고 ax-start 스킬로 이어서 진행하자고 하세요. 나중에 도구를 하나로 합치기 위해 꼭 필요한 작업이라고 설명하세요.")
    return 0


def opt(args, name, default=None):
    if name not in args: return default
    i = args.index(name)
    if i + 1 >= len(args): die("%s 뒤에 값이 필요합니다" % name)
    v = args[i + 1]; del args[i:i + 2]; return v


def flag(args, name):
    if name in args: args.remove(name); return True
    return False


def main(argv):
    if not argv or argv[0] in ("-h", "--help"): print(__doc__); return 0
    c, a = argv[0], argv[1:]
    if c == "hook":
        try: return cmd_hook()
        except Exception: return 0            # 알림 때문에 세션 시작을 방해하지 않는다
    owner, service, url = opt(a, "--owner"), opt(a, "--service"), opt(a, "--url"); message = opt(a, "--message")
    as_json, offline, keep = flag(a, "--json"), flag(a, "--offline"), flag(a, "--keep-brackets")
    if c == "find":
        found = find([folder(x) for x in a] or [pathlib.Path.cwd()])
        for d in found: print(d)
        if not found: print("도구로 보이는 폴더를 찾지 못했습니다")
        return 0
    if c == "access" and not a: return cmd_access()
    if len(a) != 1: print(__doc__); return 2
    if c == "create": return cmd_create(a[0], owner)
    if c == "answer": return cmd_answer(a[0])
    d = folder(a[0])
    if c == "save": return cmd_save(d, message)
    if c == "check": return cmd_check(d, as_json, offline)
    if c == "env-init": return cmd_env_init(d)
    if c == "env-check": return cmd_env_check(d)
    if c == "env-encode": return cmd_env_encode(d, keep)
    if c in ("env-push", "deploy"):
        if not service: die("--service <Railway 서비스 이름>이 필요합니다")
        return cmd_env_push(d, service) if c == "env-push" else cmd_deploy(d, service)
    if c == "verify":
        if not url: die("--url <https 주소>가 필요합니다")
        return cmd_verify(d, url)
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
