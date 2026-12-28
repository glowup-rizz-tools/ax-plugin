"""도구 만들기·점검·저장·배포 도우미. 표준 라이브러리만 쓴다. 비밀값(주소·비밀번호)은 어떤 명령도 출력하지 않는다.
  ax-tool.py find [폴더...]                          만들어 둔 도구로 보이는 폴더를 찾는다(기본: 지금 폴더)
  ax-tool.py check <폴더> [--json] [--offline]       기술 스택, DB, Railway·Supabase 연결 상태를 점검한다(아무것도 바꾸지 않는다)
  ax-tool.py create <이름> --owner <이메일>  표준 틀로 새 도구 폴더를 만든다(덮어쓰지 않는다)
  ax-tool.py env-init <폴더>                         .env.local 을 준비한다(로그인 서버와 DB 주소 칸은 비워 둔다)
  ax-tool.py env-check <폴더>                        .env.local 이 채워졌는지, DB 주소 종류가 맞는지 본다
  ax-tool.py env-encode <폴더> [--keep-brackets]     DB 비밀번호에 든 기호를 주소에 쓸 수 있게 바꾼다(@ → %40). 여러 번 실행해도 같다
  ax-tool.py env-push <폴더> --service <이름> [--replace-db]        .env.local 의 값을 Railway 변수로 덮어쓴다
  ax-tool.py deploy <폴더> --service <이름>          저장소를 거치지 않고 이 컴퓨터에서 바로 Railway 에 올린다
  ax-tool.py verify <폴더> --url <https 주소>        켜져 있는지, 로그인 없이는 막히는지, 로그인 서버에 등록됐는지 확인한다
  ax-tool.py save <폴더> [--name ax-이름] [--message <설명>]  비밀값과 업무 자료 검사 뒤 회사 GitHub 비공개 저장소에 저장한다(표준과 다른 점은 알리기만 한다. 배포된 도구는 바뀌지 않는다)
  ax-tool.py merge <폴더> [--message <설명>] [--with-others]  저장, 검사, main 에 합치기, 배포를 한 번에 한다. 처음이면 Railway 프로젝트와 주소를 만들고 개발팀에 로그인 등록을 요청한다
  ax-tool.py access                                  GitHub, Railway 에 맞는 계정으로 로그인했는지, DB 주소가 이 컴퓨터에 있는지 본다(아무것도 바꾸지 않는다)
  ax-tool.py install-gh                              GitHub 명령 도구(gh)를 공식 배포처에서 받아 ~/.local/bin 에 설치한다(Mac 전용, 관리자 비밀번호 없음)
  ax-tool.py original <도구폴더> [--save]              전환한 뒤 옛 도구의 소스가 바뀌었는지 본다. --save 는 지금 모습을 기준으로 남긴다
  ax-tool.py undo <폴더> [--save]                    마지막 배포에서 바뀐 것을 보여 준다. --save 는 그 전으로 되돌린 내용을 만든다(배포는 merge 로 한다)
  ax-tool.py answer <yes|no>                         "만들어 둔 도구가 있나요?"의 답을 기록한다(no 면 다시 묻지 않는다)
  ax-tool.py hook                                    (세션 시작 훅) 처음이면 첫 질문을, 그 뒤에는 표준과 다른 도구를 알린다
"""
import hashlib, http.client, io, json, os, pathlib, platform, re, shutil, stat, subprocess, sys, time, unicodedata, zipfile
import urllib.error, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOME = pathlib.Path.home()
ASIDE_GUARD = HOME.parts[-3:] == (".aside", "runtime", "home")   # Aside 는 '확인받기' 권한일 때 홈 폴더를 바꾸고 직접 설치한 프로그램을 막는다
RAILWAY_CONFIG = pathlib.Path(os.environ.get("AX_RAILWAY_CONFIG", str(HOME / ".railway" / "config.json")))
NOTICE = pathlib.Path(os.environ.get("AX_NOTICE_FILE", str(HOME / ".ax" / "notice.json")))
NOTICE_DAYS = 7
START = pathlib.Path(os.environ.get("AX_START_FILE", str(HOME / ".ax" / "start.json")))
SHARED_DB = pathlib.Path(os.environ.get("AX_DB_FILE", str(HOME / ".ax" / "db.env")))   # 부서 DB 주소. 도구마다 스키마가 나뉘므로 처음 한 번만 받는다
ASIDE_HOME = HOME / ".aside" / "runtime" / "home"
# Aside 는 권한에 따라 홈 폴더가 바뀌므로, 어느 권한에서나 같은 곳을 본다
ORIGINALS = pathlib.Path(os.environ.get("AX_ORIGINAL_DIR", str((ASIDE_HOME if ASIDE_HOME.is_dir() else HOME) / ".ax" / "original")))
WORKSPACE = os.environ.get("AX_RAILWAY_WORKSPACE", "developerrizz's Projects")   # 도구를 올리는 Railway 작업 공간. 다른 곳에는 올리지 않는다
ORG = os.environ.get("AX_GITHUB_ORG", "Glowup-Rizz-Official")   # 도구 소스를 저장하는 조직(플러그인 저장소의 조직과 다르다)
DEV_TEAM = "dev"        # 로그인 등록 요청을 받는 팀
WORK = "work"           # 저장하는 브랜치. main 은 배포되므로 merge 명령으로만 바꾼다
AUTO_DEPLOY = ".github/workflows/ax-deploy.yml"   # 개발팀이 자동 배포를 연결하면서 도구에 넣는 파일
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
        r = subprocess.run([exe] + args[1:], cwd=cwd, input=inp or "", stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, encoding="utf-8", errors="replace")
        return r.returncode, r.stdout
    except (OSError, subprocess.TimeoutExpired): return None, ""


def folder(arg, skip=False):
    d = pathlib.Path(arg).expanduser().resolve()
    if not d.is_dir(): die("폴더가 없습니다: %s" % arg)
    try: os.listdir(d)
    except OSError:
        msg = "폴더를 읽을 권한이 없습니다: %s%s" % (arg, "\n      문서나 다운로드 폴더로 복사하면 읽을 수 있습니다" if ASIDE_GUARD else "")
        if not skip: die(msg)
        print("건너뜀: " + msg, file=sys.stderr); return None
    return d


# ---------- 찾기
def is_tool_dir(d):
    return any(os.path.isfile(d / m) for m in MARKERS)


def find(roots, depth=4):
    found = []
    def walk(d, n):
        try: pages = sorted(d.glob("*.html"))
        except OSError: pages = []
        if d == HOME or PERSONAL.fullmatch(unicodedata.normalize("NFC", d.name)): found.extend(pages)      # 문서 폴더 자체는 도구가 아니다. 파일 하나로 둔 도구만 알린다
        elif is_tool_dir(d): found.append(d); return
        elif pages: found.append(d)      # HTML 만 있는 폴더는 도구일 수도, 여러 도구를 담은 폴더일 수도 있다
        if n == 0: return
        try: kids = sorted(x for x in d.iterdir() if x.is_dir() and not x.is_symlink())
        except OSError: return
        for k in kids:
            if k.name.startswith(".") or k.name in SKIP or k.name.endswith("_files"): continue      # _files: 브라우저가 저장한 웹페이지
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
    """(연결된 폴더, 연결 정보, 이 폴더에 직접 연결했는지). 없으면 None."""
    projects = load_json(RAILWAY_CONFIG).get("projects") or {}
    nfc = lambda p: pathlib.Path(unicodedata.normalize("NFC", str(p)))      # 맥에서는 같은 한글 폴더가 두 가지로 적힌다
    d, best = nfc(d), None
    for k, v in projects.items():
        try: p = nfc(pathlib.Path(k).resolve())
        except OSError: continue
        if (p == d or p in d.parents) and p != nfc(HOME) and (best is None or len(p.parts) > len(best[0].parts)): best = (p, v, p == d)
    return best


def railway_projects(d):
    """회사 작업 공간의 프로젝트 목록. 확인하지 못하면 None."""
    code, out = run(["railway", "list", "--json"], cwd=d)
    try: rows = json.loads(out) if code == 0 else None
    except ValueError: rows = None
    return [x for x in rows if (x.get("workspace") or {}).get("name") == WORKSPACE] if isinstance(rows, list) else None


def service_names(project): return {n.get("id"): n.get("name") for n in ((e.get("node") or {}) for e in ((project.get("services") or {}).get("edges") or []))}


def railway_state(d, offline):
    r = {"linked": False, "deployed": None, "status": None, "project": None, "domains": [], "open_to_anyone": None, "supabase": None, "note": ""}
    if ASIDE_GUARD: r["linked"] = None; r["note"] = "Aside 권한이 '확인받기'라 확인하지 못했습니다. 배포 상태까지 보려면 '모두 허용'으로 바꾸고 다시 점검한 뒤 '확인받기'로 되돌리세요"; return r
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


def load_vars(d, service=None):
    code, out = run(["railway", "variable", "list", "--json"] + svc(service), cwd=d)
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
TEST_DIRS = {"test", "tests", "__tests__"}


def scan_code(d, max_files=400):
    """앱이 실제로 쓰는 코드만 읽는다. 테스트와 기존 데이터를 옮기거나 다른 컴퓨터에서 값을 보내는 스크립트(scripts/import-*, push-*)는 뺀다."""
    text, exts, n = [], {}, 0
    for base, dirs, files in os.walk(d):
        # 안쪽의 test 폴더는 "시험"을 다루는 업무 코드일 수 있다
        skip = SKIP | (TEST_DIRS if pathlib.Path(base) == d else {"__tests__"})
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in skip]
        for f in files:
            if re.search(r"\.(test|spec)\.", f) or (f.startswith(("import-", "push-")) and pathlib.Path(base) == d / "scripts"): continue
            e = os.path.splitext(f)[1].lower()
            if e in CODE and f != "check-standards.mjs":   # 점검기 안의 금지 목록을 사용 흔적으로 보지 않는다
                exts[e] = exts.get(e, 0) + 1; n += 1
                if n <= max_files: text.append(read(os.path.join(base, f), 5_000_000))
    return "\n".join(text), exts


DB_SIGNS = [
    ("SQLite", r"better-sqlite3|\bsqlite3\b|node:sqlite|sqlite://"), ("MySQL", r"\bmysql2?\b['\"/:]|pymysql|mysqlclient|mysql://"),
    ("MongoDB", r"\bmongoose\b|['\"]mongodb['\"]|pymongo|mongodb(\+srv)?://"), ("Firebase", r"firebase(-admin)?/|firebase_admin|['\"]firebase['\"]"),
    ("구글 시트", r"SpreadsheetApp|spreadsheets\.values|\bgspread\b"), ("엑셀·CSV 파일", r"\bopenpyxl\b|\.to_csv\(|\.to_excel\(|\bcsv\.(?:writer|DictWriter)\("),
    # 엑셀 라이브러리 안에도 파일에 쓰는 함수가 있어 fs 로 쓰는 것만 본다
    ("JSON 파일", r"(?:\bfs\w*\.|\bpromises\.|\)\.|(?<![\w$.]))(?:write|append)File(?:Sync)?\((?![^()]*\)\s*\{)|\bjson\.dump\("),
    ("브라우저 저장소(localStorage)", r"localStorage\.setItem|indexedDB\.open"),
]
MAY_BE_FINE = {"구글 시트", "브라우저 저장소(localStorage)", "JSON 파일"}
SHEET_SIGN = r"\.read_(?:excel|csv)\(|['\"](?:xlsx|exceljs)['\"]|\b(?:xlsx|exceljs)(?:\.\w+)*\.js\b"      # 읽거나 내려받게만 하는 도구도 많아 저장하는 곳으로 보지 않는다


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
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in SKIP | TEST_DIRS]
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

    convert, adjust, review = [], [], []
    code, out = run_checker(d) if lang == "TypeScript" else (None, "")
    gate = read(d / "platform" / "gate.mjs")
    if tool_name(d) and "LOGIN_ISSUER" in gate and "PostgreSQL" in stores:
        # 표준 틀은 업무 데이터를 PostgreSQL 에 두므로, 화면 설정이나 외부 자료 읽기일 수 있는 것은 사람이 본다
        review = ["%s 사용 → 업무 데이터를 따로 저장하는 곳이 아닌지" % s for s in stores if s in MAY_BE_FINE]
        stores = [s for s in stores if s not in MAY_BE_FINE]
    if lang != "TypeScript": convert.append("언어: %s → TypeScript(Node.js 26)" % lang)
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
    if ui_only: convert.append("저장하는 코드를 찾지 못함%s → 코드를 직접 읽어 자료가 쌓이는 곳이 있는지 확인. 정말 화면만 있으면 화면을 분석해 표를 설계하고 실제 저장으로 연결" % "".join(t for ok, t in ((mock, "(예시 데이터 사용)"), (re.search(SHEET_SIGN, hay), "(엑셀이나 CSV 를 읽거나 내보내는 코드는 있음)")) if ok))
    elif mock and code == 0: review.append("이름이 예시 데이터(mock, sample)처럼 보이는 값이 코드에 있음 → 실제 업무 값이면 그대로 둔다")
    elif mock: adjust.append("예시 데이터(mock)가 코드에 남아 있음 → 실제 저장된 데이터로 교체")
    schema = schema_issues(d); adjust += schema
    if "LOGIN_ISSUER" not in gate: adjust.append("접속 잠금이 %s" % ("옛 방식입니다 → 회사 로그인으로 교체" if "AX_ALB_ARN" in gate or "TOOL_PASSWORD" in gate else "없습니다 → 회사 로그인 추가"))
    broken = re.findall(r"^ - (\[R.*)", out, re.M) if code else []
    if broken: adjust.append("표준 점검 위반 %d건" % len(broken))
    elif code: adjust.append("표준 점검이 중간에 멈춤")
    elif code is None and lang == "TypeScript": review.append("표준 점검을 하지 못함(Node.js 26 이 필요합니다)")
    level = "convert" if convert else "adjust" if adjust else "ok"
    return {"level": level, "language": lang, "framework": web, "stores": stores, "ui_only": ui_only, "mock_data": mock, "split_data": len(places) > 1, "schema": schema, "convert": convert, "adjust": adjust, "review": review, "violations": broken}


def run_merged(args, cwd=None, timeout=60, env=None):
    """run 과 같지만 오류 출력도 함께 돌려준다."""
    exe = shutil.which(args[0])
    if not exe: return None, ""
    try:
        r = subprocess.run([exe] + args[1:], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, env=env, encoding="utf-8", errors="replace")
        return r.returncode, r.stdout
    except (OSError, subprocess.TimeoutExpired): return None, ""


def must(args, cwd, msg, timeout=60):
    """실패하면 명령이 알려 준 이유를 붙여 멈춘다. 값이 섞일 수 있는 변수 명령에는 쓰지 않는다."""
    code, out = run_merged(args, cwd=cwd, timeout=timeout)
    if code != 0: die(msg + "\n" + "\n".join(out.strip().splitlines()[-4:]))
    return out


def run_checker(d): return run_merged(["node", str(ROOT / "templates" / "tool" / "scripts" / "check-standards.mjs"), str(d)])


def code_problems(d):
    """설치(이미지와 같은 명령), 타입 검사, 테스트의 문제 목록. 확인하지 못한 것도 문제로 돌려준다. 이미 통과한 내용과 같으면 다시 하지 않는다."""
    tree = "" if git(d, "status", "--porcelain")[1].strip() else git(d, "rev-parse", "-q", "--verify", "HEAD^{tree}")[1].strip()
    passed = d / ".git" / "ax-checked"
    if tree and read(passed).strip() == tree: return []
    out = check_code(d)
    if tree and not out:
        try: passed.write_text(tree)
        except OSError: pass
    return out


def check_code(d):
    if run(["pnpm", "--version"], cwd=d)[0] != 0: return ["pnpm 이 없거나 실행되지 않습니다. npm install -g --allow-scripts=pnpm pnpm@12 로 설치하세요"]
    out = []
    for name, args in (("설치", "install --frozen-lockfile"), ("타입 검사", "run --silent typecheck"), ("테스트", "run --silent test")):
        code, text = run_merged(["pnpm"] + args.split(), cwd=d, timeout=float(os.environ.get("AX_CHECK_SECONDS", "300")))
        if code is None: out.append("%s(pnpm %s): 실행하지 못했거나 5분 안에 끝나지 않았습니다" % (name, args))
        elif code != 0: out.append("%s(pnpm %s): 실패\n%s" % (name, args, "\n".join(text.splitlines()[-40:])))
        if out and name == "설치": break
    return out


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
    for x in s["convert"] + s["adjust"] + s["violations"] + ["직접 확인: " + x for x in s["review"]]: print("  - " + x)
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
TOOL_NAME = r"ax-[a-z0-9-]{2,40}"


def tool_name(d):
    """ax-tool.json 에 적힌 올바른 도구 이름. 표준 틀이 아니면 빈 글자."""
    t = load_json(d / "ax-tool.json").get("tool_id")
    return t if isinstance(t, str) and re.fullmatch(TOOL_NAME, t) else ""


def cmd_create(name, owner):
    if not re.fullmatch(TOOL_NAME, name): die("이름은 'ax-'로 시작하는 소문자·숫자·하이픈 5~43자여야 합니다: %s" % name)
    if owner != "TODO" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", owner or ""): die("담당자 이메일이 필요합니다(--owner 이메일, 아직 모르면 TODO)")
    dest = pathlib.Path.cwd() / name
    if ".aside" in dest.parts: die("Aside 의 설정 폴더 안이라 만들지 않았습니다. 문서 폴더나 원본 도구가 있는 폴더로 옮겨 다시 하세요")
    if dest.exists(): die("이미 같은 이름의 폴더가 있어 그대로 둡니다: %s" % dest)
    shutil.copytree(ROOT / "templates" / "tool", dest, ignore=shutil.ignore_patterns("node_modules", "dist", ".env.local"))
    for p in dest.rglob("*"):
        if not p.is_file(): continue
        try:
            with open(p, encoding="utf-8", newline="") as f: s = f.read()
        except (UnicodeDecodeError, OSError): continue
        n = s.replace("__TOOL_ID__", name).replace("__OWNER__", owner.lower())
        if n != s:
            with open(p, "w", encoding="utf-8", newline="") as f: f.write(n)   # Windows 에서 줄바꿈이 바뀌지 않게
    print("도구 폴더를 만들었습니다: %s" % dest)
    print("다음: ax-tool.json 의 purpose(하는 일)와 dept(부서)를 채우고, 폴더 안에서 pnpm install 을 실행하세요.")
    return 0


# ---------- 배포 준비
def env_local(d): return d / ".env.local"


def shared_db(): return parse_env(read(SHARED_DB)).get("DATABASE_URL", "")


def good_db(url): return db_kind(url) == "supabase-session" and db_encode(url) == url


def db_place(url):
    """비밀번호를 뺀 접속 위치(사용자, 서버, DB). 나눌 수 없으면 None."""
    m = DB_URL.fullmatch(url)
    return m and (m.group(1).split("://")[1], m.group(3).split("?")[0])


def db_project(url):
    """Supabase 프로젝트 번호(비밀값이 아니다). 알 수 없으면 빈 글자."""
    m = re.match(r"postgres(?:ql)?://postgres\.([a-z0-9]+):", url)
    return m.group(1) if m else ""


def keep_shared_db(url):
    """다음 도구부터 DB 주소를 다시 묻지 않게 본인만 읽는 파일에 둔다."""
    if shared_db() or not good_db(url): return
    try:
        SHARED_DB.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(SHARED_DB, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f: f.write("DATABASE_URL=%s\n" % url)
    except OSError: pass


def ensure_ignored(d, extra=()):
    lines = [l.strip() for l in read(d / ".gitignore").splitlines()]
    add = [] if ".env*" in lines else [".env*", "!.env.example", "!.env.sample", "!.env.template"]
    add += [x for x in dict.fromkeys(extra) if x.strip("/") not in [l.strip("/") for l in lines]]
    if add:
        with open(d / ".gitignore", "a", encoding="utf-8", newline="") as f: f.write("\n" + "\n".join(add) + "\n")
        print(".gitignore 에 저장소에 올리지 않을 것을 추가했습니다: " + ", ".join(add))


def cmd_env_init(d):
    p = env_local(d); ensure_ignored(d)
    cur = parse_env(read(p)); tool = load_json(d / "ax-tool.json").get("tool_id") or d.name
    add = []
    if not cur.get("TOOL_ID"): add.append("TOOL_ID=" + tool)
    if "LOGIN_ISSUER" not in cur: add.append("# 회사 로그인 서버 주소. 개발팀이 도구를 등록하고 알려 줍니다(비밀값 아님)\nLOGIN_ISSUER=")
    if "DATABASE_URL" not in cur: add.append("# Supabase > Connect > Session pooler 주소를 = 뒤에 붙여 넣으세요. [YOUR-DATABASE-PASSWORD] 자리에는 대괄호까지 지우고 DB 비밀번호를 넣습니다\nDATABASE_URL=" + shared_db())
    if add:
        old = read(p)
        # 처음부터 본인만 읽을 수 있게 만든다
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8", newline="") as f: f.write(("\n" if old and not old.endswith("\n") else "") + "\n".join(add) + "\n")
    try: os.chmod(p, stat.S_IRUSR | stat.S_IWUSR)
    except OSError: pass
    old = read(p)
    if shared_db() and re.search(r"(?m)^DATABASE_URL=[ \t]*$", old): p.write_text(re.sub(r"(?m)^DATABASE_URL=[ \t]*$", lambda m: "DATABASE_URL=" + shared_db(), old), encoding="utf-8")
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
    if login and not safe_url(login): bad.append("LOGIN_ISSUER 는 https:// 로 시작하는 주소여야 합니다")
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
    if not bad: keep_shared_db(parse_env(read(env_local(d)))["DATABASE_URL"])
    print("채울 것이 남았습니다" if bad else "설정이 모두 채워졌습니다")
    return 1 if bad else 0


def need_railway(d):
    if not shutil.which("railway"): die("Railway 명령 도구가 없습니다")
    if run(["railway", "whoami"])[0] != 0: die("Railway 로그인이 필요합니다(railway login)")
    link = railway_link(d); pid = link and link[1].get("project")
    if not pid: die("이 폴더가 Railway 프로젝트와 연결돼 있지 않습니다. 회사 작업 공간(%s)에 프로젝트를 만들거나 연결하세요" % WORKSPACE)
    rows = railway_projects(d)
    if rows is None: die("프로젝트가 어느 작업 공간에 있는지 확인하지 못해 멈췄습니다. 잠시 뒤 다시 하세요")
    # 확인되지 않으면 올리지 않는다
    if not any(x.get("id") == pid for x in rows):
        die("회사 작업 공간(%s)의 프로젝트가 아니어서 멈췄습니다. 다른 작업 공간에는 올리지 않습니다" % WORKSPACE)


def same_tool(d, service, have):
    """이 도구가 올라간 서비스이거나 아직 아무것도 올리지 않은 서비스일 때만 통과한다."""
    tool = tool_name(d) or d.name
    if have.get("TOOL_ID") != tool and (have.get("TOOL_ID") or deployments(d, service) != []): die("Railway 의 '%s'에 다른 도구가 올라가 있거나 확인하지 못해 덮어쓰지 않았습니다. 개발팀에 문의하세요" % service)


def cmd_env_push(d, service, replace_db=False):
    e, bad = env_problems(d)
    if bad: die("먼저 채워 주세요:\n - " + "\n - ".join(bad))
    need_railway(d)
    have = load_vars(d, service); same_tool(d, service, have)
    if have.get("DATABASE_URL") and db_place(have["DATABASE_URL"]) != db_place(e["DATABASE_URL"]) and not replace_db: die("배포한 도구가 쓰는 DB 와 .env.local 의 DB 가 다릅니다(비밀번호가 아니라 프로젝트나 서버가 다릅니다). 바꾸면 쓰던 자료가 보이지 않을 수 있어 아무것도 넣지 않았습니다. docs/RUNBOOK.md 의 Supabase 프로젝트 번호로 원래 DB 를 찾아 .env.local 을 고치세요. 정말 다른 DB 로 옮기는 것이면 --replace-db 를 붙이세요")
    if have.get("DATABASE_URL") != e["DATABASE_URL"]: check_db(d, e["DATABASE_URL"])      # 이 컴퓨터에 옛 비밀번호가 남아 있을 수 있다
    push_vars(d, service, e); return 0


def push_vars(d, service, e, skip=()):
    e["PORT"] = "3000"; e["TOOL_ID"] = load_json(d / "ax-tool.json").get("tool_id") or e.get("TOOL_ID") or d.name
    for k, v in sorted(e.items()):
        if not v or k in skip or k == "NODE_ENV" or k.startswith("RAILWAY_"): continue
        # 값은 명령줄이 아니라 표준 입력으로 넘긴다(프로세스 목록·기록에 남지 않게)
        if run(["railway", "variable", "set", k, "--stdin", "--skip-deploys"] + svc(service), cwd=d, inp=v)[0] != 0: die("Railway 변수를 넣지 못했습니다: %s" % k)
        print(" - 넣음: " + k)


def must_be_standard(d):
    if "LOGIN_ISSUER" not in read(d / "platform" / "gate.mjs"): die("접속 잠금(platform/gate.mjs)이 없거나 옛 방식이라 올리지 않습니다. 먼저 ax-convert 로 전환하세요")
    if "platform/gate.mjs" not in read(d / "Dockerfile"): die("Dockerfile 이 접속 잠금을 거치지 않습니다. 표준 틀의 Dockerfile 을 쓰세요")
    code, out = run_checker(d)
    if code is None: die("Node.js 26 이 필요합니다")
    if code != 0: die("표준 점검을 통과하지 못했습니다\n" + out)


def cmd_deploy(d, service, timeout=900):
    must_be_standard(d)
    need_railway(d); same_tool(d, service, load_vars(d, service))
    print("설치, 타입 검사, 테스트를 합니다", flush=True)
    bad = code_problems(d)
    if bad: die("올리지 않았습니다\n" + "\n".join(bad))
    upload(d, service, timeout); print("배포 완료"); return 0


def upload(d, service, timeout=900, new=False):
    rows = deployments(d, service)
    if rows is None and not new: die("지금까지의 배포 목록을 확인하지 못해 올리지 않았습니다. 잠시 뒤 다시 하세요")
    before = {x["id"] for x in rows or []}
    must(["railway", "up", "--detach"] + svc(service), d, "Railway 에 올리지 못했습니다. railway status 로 프로젝트와 서비스를 확인하세요", 300)
    print("올렸습니다. 빌드를 기다립니다(보통 몇 분)", flush=True)
    end = time.time() + timeout; last = None
    while time.time() < end:
        new = [x for x in (deployments(d, service) or []) if x["id"] not in before]
        st = new[0]["status"] if new else None
        if st != last: print(" - 상태: %s" % st, flush=True); last = st
        if st in LIVE: return
        if st in ENDED_BAD: die("배포가 실패했습니다(%s). 도구 폴더에서 실패한 버전의 기록을 보세요:\n - railway logs --build %s --lines 200\n - railway logs --deployment %s --lines 200" % (st, new[0]["id"], new[0]["id"]))
        time.sleep(float(os.environ.get("AX_POLL_SECONDS", "8")))
    die("시간 안에 끝나지 않았습니다. railway deployment list 로 확인하세요")


def cmd_verify(d, url):
    if not safe_url(url): die("https 주소만 확인합니다")
    u = urllib.parse.urlsplit(url); base = "%s://%s" % (u.scheme, u.netloc)
    issuer = parse_env(read(env_local(d))).get("LOGIN_ISSUER", "").rstrip("/")
    health = http_status(base + "/healthz"); anon, to = http_open(base + "/")
    locked = anon == 303 and safe_url(to) and (not issuer or to.startswith(issuer + "/"))
    # 등록되지 않은 도구나 주소면 로그인 서버가 400 으로 거절한다
    login = http_status(to) if locked else None
    ok = [health == 200, locked, login is not None and 200 <= login < 400]
    for good, text, got in zip(ok, ("앱이 켜져 있음", "로그인 없이는 막힘", "로그인 서버에 이 도구와 주소가 등록됨"), (health, anon, login)):
        print(" - %s: %s (응답 %s)" % (text, "확인" if good else "실패", got if got is not None else "없음"))
    if anon == 503: print("회사 로그인 등록을 기다리는 중이면 정상입니다. 개발팀이 등록하면 열립니다")
    if anon == 200: print("주의: 로그인 없이 누구나 열 수 있습니다. 주소를 바로 내리세요: railway domain delete %s --yes" % base.split("://")[-1])
    if locked and not ok[2]: print("개발팀에 도구 이름과 주소를 보내 등록을 확인하세요: %s" % base)
    if all(ok): print("남은 확인: 권한이 있는 사람이 직접 로그인해 열어 보기")
    return 0 if all(ok) else 1


# ---------- 세션 시작 알림(인터넷을 쓰지 않고, 파일도 도구 폴더에는 쓰지 않는다)
# ---------- 저장소에 저장
SECRET_NAME = re.compile(r"(^|/)(\.env(\..+)?|client_secret[^/]*|credentials[^/]*\.json|token\.(json|pickle)|secrets\.toml|\.clasprc\.json|\.netrc|\.aws/credentials|service[-_]?account[^/]*\.json|id_(rsa|ed25519)|[^/]+\.(pem|p12|pfx|key))$|(^|/)(secrets|\.ssh)/", re.I)
DATA_NAME = re.compile(r"\.(xlsx?|xls[bm]|ods|csv|tsv|parquet|accdb|mdb|sqlite3?|db|dump|bak)(-(wal|shm|journal))?$|(^|/)browser-data-[^/]*\.json$", re.I)
SERVICE_ROLE = "c2VydmljZV9yb2xl|NlcnZpY2Vfcm9sZ|zZXJ2aWNlX3JvbG"   # base64 로 적힌 service_role(자리 맞춤 세 가지). 공개해도 되는 anon 키는 막지 않는다
SECRET_TEXT = [
    ("DB 접속 주소", re.compile(r"\b(?:postgres(?:ql)?|mysql|mariadb|mssql|mongodb|rediss?)(?:\+\w+)?://[^\s:/@\"'`<>${}]*:(?!\[|\$|<|\{|%\()[^\s@\"'`<>]{6,}@(?!localhost|127\.0\.0\.1)", re.I)),
    ("비공개 키", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")),
    ("서비스 키", re.compile(r"\b(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36}|github_pat_\w{40,}|xox[abprs]-[A-Za-z0-9-]{20,}|sk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}|AIza[\w-]{35}|sb_secret_[\w-]{20,}|sbp_[0-9a-f]{40}|GOCSPX-[\w-]{20,}|ntn_[A-Za-z0-9]{40,}"
                         r"|https://hooks\.slack\.com/services/T\w+/B\w+/(?!X+\b)\w{20,}|eyJ[\w-]+\.[\w-]*(?:%s)[\w-]*\.[\w-]+)" % SERVICE_ROLE)),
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
        p = d / f
        if p.is_dir() and not p.is_symlink(): out.append("%s: 안에 다른 저장소(.git)가 있어 내용이 저장되지 않음" % f.rstrip("/"))
        elif is_secret_file(f): out.append("%s: 비밀 설정 파일" % f)
        elif DATA_NAME.search(f): out.append("%s: 데이터 파일(실제 업무 자료일 수 있음)" % f)
        elif p.is_file():
            if p.stat().st_size > 100 * 1024 * 1024: out.append("%s: 100MB 가 넘어 GitHub 이 받지 않음" % f)
            out += ["%s: %s" % (f, k) for k in secret_kinds(read(p, 5_000_000))]
    if git(d, "rev-parse", "-q", "--verify", "HEAD")[0] == 0:
        # 지금은 지웠어도 예전 기록에 남아 있으면 함께 올라간다
        code, names = git(d, "-c", "core.quotePath=false", "log", "--name-only", "--format=", "HEAD")
        code2, patch = git(d, "log", "-p", "--no-color", "--no-ext-diff", "--format=", "HEAD", timeout=120)
        if code != 0 or code2 != 0: return out + ["예전 기록을 확인하지 못했습니다"]
        out += ["예전 기록의 %s" % f for f in sorted(set(names.splitlines())) if is_secret_file(f) or DATA_NAME.search(f)]
        if not out: out += ["예전 기록 속 %s" % k for k in secret_kinds(patch)]
    return out


GENERATED = ("node_modules/", ".next/", "venv/", ".venv/", "__pycache__/", ".claude/")
PERSONAL = re.compile(r"desktop|documents|downloads|onedrive.*|바탕 화면|문서|다운로드", re.I)


def saved_name(d):
    """회사 저장소에 저장한 도구의 이름. 저장한 적이 없거나 조직의 다른 저장소면 빈 글자."""
    m = re.search(r"github\.com[:/]%s/(.+?)(\.git)?/?$" % re.escape(ORG), git(d, "config", "--get", "remote.origin.url")[1].strip(), re.I)
    return m.group(1) if m and re.fullmatch(TOOL_NAME, m.group(1)) else ""


def github_git(d, *a): return git(d, "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential", *a, timeout=300)


def share_with_teams(repo, connected):
    """저장소는 만든 사람만 열 수 있으므로 개발팀과 그 사람이 든 팀에도 연다. 열지 못한 팀을 돌려준다."""
    # 연결한 뒤에는 민감한 도구라 개발팀이 닫은 팀을 다시 열면 안 된다
    code, out = (0, "") if connected else run(["gh", "api", "--paginate", "user/teams", "--jq", '.[] | select(.organization.login == "%s") | .slug' % ORG])
    if DEV_TEAM in out.split(): out = ""      # 개발팀 계정은 여러 부서의 팀에 들어 있다
    path = lambda team: "orgs/%s/teams/%s/repos/%s" % (ORG, team, repo)
    return ([] if code == 0 else ["부서 팀"]) + [x for x in sorted({DEV_TEAM, *(out.split() if code == 0 else [])}) if run(["gh", "api", path(x)])[0] != 0 and run(["gh", "api", "-X", "PUT", path(x), "-f", "permission=push"])[0] != 0]


def store(d, name, message):
    """검사한 뒤 회사 저장소에 올리고 (저장소, 표준 도구인지)를 돌려준다."""
    if not shutil.which("git"): die("Git 이 없습니다")
    home = HOME.resolve()
    if d == home or d in home.parents or PERSONAL.fullmatch(unicodedata.normalize("NFC", d.name)): die("개인 파일이 모이는 폴더라 저장하지 않습니다. 도구만 든 폴더를 적으세요")
    standard = tool = tool_name(d)
    if standard and name and name != standard: die("이 도구의 이름은 ax-tool.json 에 적힌 %s 입니다. --name 을 빼고 다시 하세요" % standard)
    if not standard:
        tool = name or saved_name(d)
        if not re.fullmatch(TOOL_NAME, tool): die("저장할 이름이 필요합니다. 'ax-'로 시작하는 소문자·숫자·하이픈 이름을 --name 으로 적으세요(예: --name ax-order-list)")
    if not shutil.which("gh"): die("GitHub 명령 도구(gh)가 없습니다")
    me = load_text(run(["gh", "api", "user"])[1])
    if not me.get("login"): die("GitHub 로그인이 필요합니다(gh auth login)")

    code, inner = git(d, "rev-parse", "--show-prefix")
    if code == 0 and inner.strip(): die("다른 저장소 안에 있는 폴더입니다. 도구 폴더를 그 저장소 밖으로 옮기세요")
    if code != 0 and (git(d, "init", "-q")[0] != 0 or git(d, "symbolic-ref", "HEAD", "refs/heads/main")[0] != 0): die("저장소를 준비하지 못했습니다")
    repo = "%s/%s" % (ORG, tool); origin = git(d, "config", "--get-regexp", r"^remote\.origin\.(push)?url$")[1].split()[1::2]
    if not all(re.search(r"github\.com[:/]%s(\.git)?/?$" % re.escape(repo), x, re.I) for x in origin): die("이미 다른 저장소와 연결돼 있어 바꾸지 않았습니다. 개발팀에 문의하세요")
    both = git(d, "-c", "core.quotePath=false", "diff", "--name-only", "--diff-filter=U")[1].split("\n")
    if any(both): die("겹친 파일을 아직 고치지 않아 저장하지 않았습니다. 겹침 표시를 지우고 git add 와 git commit --no-edit 를 한 뒤 다시 하세요: " + ", ".join(filter(None, both)))
    if git(d, "symbolic-ref", "-q", "HEAD")[0] != 0: die("작업 중인 브랜치가 없습니다. 개발팀에 문의하세요")
    ensure_ignored(d, () if standard else GENERATED + tuple(p.parent.name + "/" for p in d.glob("*/pyvenv.cfg")))
    bad = save_blockers(d)
    if bad: die("올리면 안 되는 내용이 있어 저장하지 않았습니다:\n - " + "\n - ".join(bad))

    code, out = run(["gh", "repo", "view", repo, "--json", "isPrivate,defaultBranchRef"])
    exists = code == 0
    if exists and load_text(out).get("isPrivate") is not True: die("비공개 저장소가 아니어서 올리지 않았습니다: " + repo)
    if exists and not origin: die("같은 이름의 저장소가 이미 있습니다: %s. 같은 도구라면 내려받아 이어서 고치고, 다른 도구라면 이름을 바꾸세요" % repo)
    if origin and not exists: die("연결된 저장소를 열 수 없습니다: %s. 관리자에게 권한을 요청하세요" % repo)

    if not git(d, "config", "user.email")[1].strip():
        # 이 폴더에만 적용한다. 개인 이메일 대신 GitHub 이 주는 주소를 쓴다
        git(d, "config", "user.name", me["login"]); git(d, "config", "user.email", "%s+%s@users.noreply.github.com" % (me["id"], me["login"]))
    if standard and git(d, "rev-parse", "-q", "--verify", "HEAD")[0] != 0: git(d, "commit", "-q", "--allow-empty", "-m", "저장소 시작")
    if git(d, "status", "--porcelain")[1].strip():
        if git(d, "add", "-A")[0] != 0 or git(d, "commit", "-q", "-m", message or "도구 저장: " + tool)[0] != 0: die("변경 내용을 기록하지 못했습니다")
    if not exists and run(["gh", "repo", "create", repo, "--private", "--source", ".", "--remote", "origin"], cwd=d)[0] != 0:
        die("회사 조직(%s)에 저장소를 만들지 못했습니다. access 명령으로 로그인한 계정을 확인하세요. access 가 '됨'이면 저장소 만들기 권한이 없거나 다른 부서가 같은 이름을 쓰는 것이니 개발팀에 문의하세요" % ORG)
    if standard and not github_git(d, "ls-remote", "--heads", "origin", "main")[1].strip():
        github_git(d, "push", "-q", "origin", git(d, "rev-list", "--max-parents=0", "HEAD")[1].split()[-1] + ":refs/heads/main")
    if github_git(d, "push", "-q", "-u", "origin", "HEAD:refs/heads/" + (WORK if standard else "main"))[0] != 0:
        die("저장소에 올리지 못했습니다. 다른 곳에서 먼저 바뀐 내용이 있거나 권한이 없을 수 있습니다. 강제로 덮어쓰지 마세요")
    if exists and (load_text(out).get("defaultBranchRef") or {}).get("name") not in (None, "", "main") and run(["gh", "repo", "edit", repo, "--default-branch", "main"])[0] != 0:
        print("주의: 저장소의 기본 브랜치를 main 으로 바꾸지 못했습니다. 개발팀에 바꿔 달라고 요청하세요")
    print("저장했습니다(비공개): https://github.com/" + repo, flush=True)
    closed = share_with_teams(repo, (d / AUTO_DEPLOY).exists())
    if closed: print("주의: 저장은 됐지만 팀(%s)에 저장소를 열지 못했습니다. 다시 저장해 보고, 또 나오면 개발팀에 '%s 저장소에 이 팀의 쓰기 권한을 넣어 주세요'라고 요청하세요" % (", ".join(closed), repo))
    return repo, bool(standard)


def cmd_save(d, name, message):
    repo, standard = store(d, name, message)
    code, out = run_checker(d) if standard else (None, "")
    if not standard: bad = ["회사 표준 도구가 아닙니다. 배포하려면 먼저 ax-convert 로 전환하세요"]
    elif code is None: bad = ["표준 점검을 하지 못했습니다. Node.js 26 이 필요합니다"]
    else: bad = ["표준 점검을 통과하지 못했습니다\n" + out] if code else code_problems(d)
    if bad: print("주의: 저장은 됐지만 이대로는 배포할 수 없습니다\n" + "\n".join(bad))
    return 0


# ---------- 합치고 배포
def changes_tables_unchecked(d, main):
    """예전 틀은 표를 만들지 못해도 /healthz 가 200 이라, 표를 바꾸다 실패한 새 버전이 쓰던 버전을 밀어낸다."""
    app = read(d / "server/app.ts")
    return "/healthz" in app and "isReady" not in app and (d / "server/repositories/db.ts").exists() and git(d, "diff", "--name-only", main, "HEAD", "--", "db/migrations")[1].strip()


def original_folder(d):
    """전환하기 전 도구의 폴더. 이 컴퓨터에 없거나 읽을 수 없으면 None."""
    m = re.search(r"(?m)^\W*원본 폴더[*\s]*:[*`\s]*(.+?)[*`\s]*$", read(d / "docs/ARCHITECTURE.md"))
    try: o = pathlib.Path(m.group(1)).expanduser().resolve() if m else None; return o if o and o != d and os.listdir(o) else None
    except OSError: return None


def original_files(o):
    """옛 도구의 소스만 고른다. 매일 바뀌는 자료 파일과 비밀 설정 파일은 뺀다."""
    out = {}
    for base, dirs, files in os.walk(o):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in SKIP and not (pathlib.Path(base) / x / "ax-tool.json").exists()]
        for f in files:
            p = pathlib.Path(base) / f
            if p.suffix.lower() in CODE | {".css", ".sql"} and not is_secret_file(f): out[p.relative_to(o).as_posix()] = p
    return out


def original_changes(d, o):
    """기준으로 남긴 뒤 바뀐 파일. 기준이 없으면 None."""
    old = ORIGINALS / tool_name(d)
    if not old.is_dir(): return None
    a, b = original_files(old), original_files(o)
    return ["%s: %s" % ("추가" if x not in a else "삭제" if x not in b else "수정", x) for x in sorted(a.keys() | b.keys())
            if x not in a or x not in b or a[x].read_bytes() != b[x].read_bytes()]


def cmd_original(d, save):
    if not tool_name(d): die("회사 표준으로 전환한 폴더에서 하세요")
    o, old = original_folder(d), ORIGINALS / tool_name(d)
    if not o: print("비교할 옛 도구가 이 컴퓨터에 없습니다(docs/ARCHITECTURE.md 의 '원본 폴더:')"); return 1 if save else 0
    if save:
        new = old.with_name(old.name + ".new"); shutil.rmtree(new, ignore_errors=True); new.mkdir(parents=True)
        for name, p in original_files(o).items(): (new / name).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(p, new / name)
        shutil.rmtree(old, ignore_errors=True); new.rename(old)
        print("옛 도구의 지금 소스를 기준으로 남겼습니다: %s" % old); return 0
    changes = original_changes(d, o)
    if changes is None: print("기준이 없어 무엇이 바뀌었는지 알 수 없습니다. ax-convert 7단계대로 기능 표와 대조한 뒤 --save 로 기준을 남기세요"); return 1
    if not changes: print("옛 도구의 소스는 바뀌지 않았습니다"); return 0
    print("옛 도구의 소스가 바뀌었습니다:\n - %s\n기준: %s\n지금: %s" % ("\n - ".join(changes), old, o)); return 1


def cmd_merge(d, message, with_others=False):
    if not tool_name(d): die("회사 표준 도구가 아니어서 배포할 수 없습니다. 먼저 ax-convert 로 전환하세요")
    repo, _ = store(d, None, message)
    o = original_folder(d); changes = original_changes(d, o) if o else []
    if changes is None: print("주의: 옛 도구를 그 뒤에 고쳤는지 확인할 기준이 없습니다. 배포한 뒤 ax-convert 7단계로 한 번 대조하세요")
    if changes: die("저장은 됐고 배포는 하지 않았습니다. 전환한 뒤 옛 도구의 소스가 바뀌었습니다. ax-convert 7단계대로 바뀐 내용을 새 도구로 옮긴 뒤 다시 하세요:\n - " + "\n - ".join(changes))
    if github_git(d, "fetch", "-q", "origin", "main")[0] != 0: die("저장소에서 배포된 내용을 받지 못했습니다. 인터넷 연결을 확인하고 다시 하세요")
    main = git(d, "rev-parse", "FETCH_HEAD")[1].strip()
    if git(d, "merge", "-q", "--no-edit", main)[0] != 0:
        both = git(d, "-c", "core.quotePath=false", "diff", "--name-only", "--diff-filter=U")[1].split("\n")
        git(d, "merge", "--abort")
        die("다른 사람이 먼저 배포한 내용과 겹칩니다. 저장은 됐고 배포는 하지 않았습니다. 'git merge %s'를 실행해 양쪽 내용을 살려 합친 뒤 다시 하세요: %s" % (main[:12], ", ".join(filter(None, both))))
    form, connected = d / "docs/DEPLOY.md", (d / AUTO_DEPLOY).exists()
    must_be_standard(d)
    if changes_tables_unchecked(d, main): die("저장은 됐고 배포는 하지 않았습니다. DB 표를 바꾸는데 상태 확인(/healthz)이 예전 틀이라, 표를 바꾸다 실패하면 쓰던 버전까지 열리지 않습니다. ax-convert 1단계 1번대로 server/repositories/db.ts 와 server/app.ts 의 /healthz, 두 파일의 시험을 새 틀로 맞춘 뒤 다시 하세요")
    target = None if connected else deploy_target(d)
    if target and not target["registered"] and (not form.exists() or "(채우기)" in read(form)):
        if not form.exists(): shutil.copy(ROOT / "templates/tool/docs/DEPLOY.md", form)
        die("처음 배포할 때는 개발팀이 볼 정보가 필요합니다. docs/DEPLOY.md 의 (채우기)를 모두 채운 뒤 다시 하세요. 저장은 됐습니다")
    print("설치, 타입 검사, 테스트를 합니다", flush=True)
    bad = code_problems(d)
    if bad: die("저장은 됐지만 배포하지 않았습니다\n" + "\n".join(bad))
    me = git(d, "config", "user.email")[1].strip()
    others = [x.split("\t", 1)[1] for x in git(d, "log", "--no-merges", "--format=%ae%x09%an: %s", main + "..HEAD")[1].splitlines() if x.split("\t")[0] != me]
    if others and not git(d, "diff", "--name-only", main, "HEAD", "--", ".", ":!docs/RUNBOOK.md")[1].strip(): others = []      # 첫 배포 뒤 자동으로 적은 주소뿐이다
    if others and not with_others: die("다른 사람이 저장만 하고 배포하지 않은 내용이 들어 있어 멈췄습니다. 함께 배포해도 되는지 확인한 뒤 --with-others 를 붙여 다시 하세요:\n - " + "\n - ".join(others))
    if target and target["env"].get("DATABASE_URL"): check_db(d, target["env"]["DATABASE_URL"])
    same = git(d, "rev-list", "--count", main + "..HEAD")[1].strip() == "0"
    if same: print("이미 합친 뒤로 바뀐 내용이 없습니다")
    else: main = merge_work(d, repo, message or "도구 고침: " + tool_name(d))
    return watch_deploy(repo, main, same) if connected else first_deploy(d, repo, target, main)


def cmd_undo(d, apply):
    """마지막 배포를 거꾸로 적용한 커밋을 만든다. 이미 적용한 표 변경과 배포 주소는 남긴다."""
    if not tool_name(d) or not (d / ".git").exists(): die("배포한 회사 표준 도구의 폴더에서 하세요")
    if git(d, "status", "--porcelain")[1].strip(): die("아직 저장하지 않은 수정이 있어 멈췄습니다. save 로 먼저 저장하세요")
    if github_git(d, "fetch", "-q", "origin", "main")[0] != 0: die("저장소에서 배포된 내용을 받지 못했습니다. 인터넷 연결을 확인하고 다시 하세요")
    main, *parents = git(d, "rev-list", "--parents", "-1", "FETCH_HEAD")[1].split()
    if not parents or git(d, "cat-file", "-e", parents[0] + ":ax-tool.json")[0] != 0 or git(d, "cat-file", "-e", parents[0] + ":platform/gate.mjs")[0] != 0: die("처음 배포한 버전이라 돌아갈 전 버전이 없습니다")
    print("마지막 배포(%s)에서 바뀐 것:" % git(d, "show", "-s", "--format=%cd", "--date=format-local:%Y-%m-%d %H:%M", main)[1].strip())
    for x in git(d, "log", "--no-merges", "--format=%s", "%s..%s" % (parents[0], main))[1].splitlines(): print(" - " + x)
    kept = git(d, "diff", "--name-only", parents[0], main, "--", "db/migrations")[1].split()
    if kept: print("주의: 이 배포에서 자료를 담는 표도 바뀌었습니다. 표와 쌓인 자료는 그대로 두고 화면과 동작만 되돌립니다")
    if not apply: return 0
    if git(d, "merge", "-q", "--ff-only", main)[0] != 0 and git(d, "merge-base", "--is-ancestor", main, "HEAD")[0] != 0: die("저장만 하고 배포하지 않은 수정이 따로 있어 멈췄습니다. 'git merge --no-edit %s' 로 합친 뒤 다시 하세요" % main[:12])
    waiting = git(d, "-c", "core.quotePath=false", "diff", "--name-only", main, "HEAD", "--", ".", ":!docs/RUNBOOK.md")[1].split("\n")
    if any(waiting): die("저장만 하고 배포하지 않은 수정이 있어 되돌리지 않았습니다. 함께 배포되기 때문입니다: " + ", ".join(filter(None, waiting)))
    keep = ["db/migrations", "docs/RUNBOOK.md"]
    if git(d, "revert", "--no-commit", *(["-m", "1"] if len(parents) > 1 else []), main)[0] != 0:
        git(d, "revert", "--abort"); die("전 버전과 겹치는 내용이 있어 되돌리지 못했습니다. 아무것도 바꾸지 않았습니다")
    keep = [x for x in keep if git(d, "cat-file", "-e", "HEAD:" + x)[0] == 0]
    if keep and git(d, "checkout", "HEAD", "--", *keep)[0] != 0: git(d, "revert", "--abort"); die("되돌리지 못했습니다. 아무것도 바꾸지 않았습니다")
    if git(d, "diff", "--cached", "--quiet")[0] == 0: git(d, "revert", "--quit"); print("되돌릴 화면이나 동작이 없습니다"); return 0
    if git(d, "commit", "-q", "-m", "마지막 배포 되돌리기")[0] != 0: git(d, "revert", "--abort"); die("되돌린 내용을 기록하지 못했습니다")
    print("전 버전으로 되돌린 내용을 만들었습니다. 아직 이 컴퓨터에만 있습니다. 화면을 확인하고 merge 로 배포하세요"); return 0


def check_db(d, url):
    """앱은 DB 비밀번호가 틀려도 켜지므로 넣기 전에 실제로 연결해 본다."""
    code, out = run_merged(["pnpm", "run", "db:check"], cwd=d, timeout=90, env={**os.environ, "DATABASE_URL": url, "TOOL_ID": tool_name(d)})
    if code is None: die("DB 연결을 확인하지 못해 멈췄습니다. pnpm 이 없거나 90초 안에 끝나지 않았습니다. Railway 의 값은 바꾸지 않았습니다. pnpm --version 과 인터넷 연결을 확인하고 다시 하세요")
    if code != 0: die("부서 DB 에 연결하지 못해 멈췄습니다. Railway 의 값은 바꾸지 않았습니다. 주소와 비밀번호를 다시 넣은 뒤 다시 하세요\n" + "\n".join(x for x in out.splitlines() if x.startswith(("연결 실패", "DATABASE_URL"))))
    keep_shared_db(url)


def merge_work(d, repo, title):
    """work 를 main 에 합치고 합친 커밋을 돌려준다. 검사한 커밋이 아니면 합치지 않는다."""
    if github_git(d, "push", "-q", "origin", "HEAD:refs/heads/" + WORK)[0] != 0: die("저장소에 올리지 못했습니다. 다시 하세요")
    find = lambda: run(["gh", "pr", "list", "--repo", repo, "--head", WORK, "--base", "main", "--state", "open", "--json", "number", "--jq", ".[0].number // empty"])[1].strip()
    if not find(): run(["gh", "pr", "create", "--repo", repo, "--head", WORK, "--base", "main", "--title", title, "--body", "표준 점검, 타입 검사, 테스트를 통과한 뒤 ax-tool 이 합칩니다."])
    head, number = git(d, "rev-parse", "HEAD")[1].strip(), find()
    for left in (2, 1, 0):      # 만든 직후에는 GitHub 이 합칠 수 있는지 아직 모를 수 있다
        if number and run(["gh", "pr", "merge", number, "--repo", repo, "--merge", "--match-head-commit", head])[0] == 0: break
        if not left: die("main 에 합치지 못했습니다. 저장은 됐습니다. 다시 해 보고, 또 나오면 https://github.com/%s/pulls 의 화면을 개발팀에 보여 주세요" % repo)
        time.sleep(float(os.environ.get("AX_POLL_SECONDS", "8")))
    if github_git(d, "fetch", "-q", "origin", "main")[0] != 0 or git(d, "merge", "-q", "--ff-only", "FETCH_HEAD")[0] != 0: die("합쳤지만 결과를 받지 못했습니다. 다시 하면 배포 상태부터 이어서 봅니다")
    print("합쳤습니다: https://github.com/%s/pull/%s" % (repo, number), flush=True)
    return git(d, "rev-parse", "HEAD")[1].strip()


def watch_deploy(repo, sha, retry, timeout=1800):
    """배포가 끝날 때까지 본다. retry 면 전에 이미 실패로 끝난 배포를 한 번 다시 실행한다."""
    end, last, missing, failed, seen = time.time() + timeout, None, 0, 0, 0
    while time.time() < end:
        code, out = run(["gh", "run", "list", "--repo", repo, "--workflow", pathlib.PurePosixPath(AUTO_DEPLOY).name, "--commit", sha, "--limit", "1", "--json", "databaseId,attempt,status,conclusion,url"])
        try: rows = json.loads(out) if code == 0 else None
        except ValueError: rows = None
        failed = failed + 1 if rows is None else 0
        if failed == 15: die("합쳤지만 배포 상태를 확인하지 못했습니다. 인터넷 연결을 확인하고 다시 하면 이어서 봅니다: https://github.com/%s/actions" % repo)
        if rows is None: pass
        elif not rows:
            missing += 1
            if missing == 15: die("합쳤지만 자동 배포가 시작되지 않았습니다. 개발팀에 이 저장소의 GitHub Actions 를 확인해 달라고 하세요: https://github.com/%s/actions" % repo)
        elif rows[0].get("attempt", 1) > seen:      # 다시 실행한 직후에는 전 결과가 한동안 그대로 나온다
            r = rows[0]
            if last is None and r["status"] != "completed": retry = False
            if r["status"] != last: last = r["status"]; print(" - 배포 상태: %s" % last, flush=True)
            if last == "completed":
                if r["conclusion"] == "success": print("배포 완료"); return 0
                if r["conclusion"] == "skipped": print("새로 배포할 내용이 없습니다. 마지막에 배포한 버전이 열려 있습니다"); return 0
                if retry and run(["gh", "run", "rerun", str(r["databaseId"]), "--repo", repo, "--failed"])[0] == 0:
                    print("전에 실패한 배포를 다시 실행합니다", flush=True); retry, seen = False, r.get("attempt", 1); continue
                log = run(["gh", "run", "view", str(r["databaseId"]), "--repo", repo, "--log-failed"], timeout=120)[1]
                die("배포하지 못했습니다(%s). 전 버전이 있으면 그대로 열립니다: %s\n%s" % (r["conclusion"], r["url"], "\n".join(log.splitlines()[-40:])))
        time.sleep(float(os.environ.get("AX_POLL_SECONDS", "8")))
    die("아직 배포 중입니다. 잠시 뒤 다시 하면 이어서 봅니다: https://github.com/%s/actions" % repo)


# ---------- 이 컴퓨터에서 Railway 에 올리기(GitHub 자동 배포가 연결되지 않은 도구)
def deploy_target(d):
    """올릴 곳과 넣을 값을 미리 확인한다. 오래 걸리는 검사 전에 막힐 것을 모두 알린다. 아무것도 만들지 않는다."""
    state, note = railway_access()
    if state != "ok": die("Railway: " + note)
    tool, link = tool_name(d), railway_link(d)
    rows = railway_projects(d)
    if rows is None: die("Railway 프로젝트 목록을 확인하지 못했습니다. 잠시 뒤 다시 하세요")
    linked = link and link[2] and link[1].get("project")
    if not any(x.get("id") == linked for x in rows): linked = None      # 지워졌거나 회사 것이 아닌 프로젝트. 아래에서 새로 연결하면 덮어쓴다
    found = [x for x in rows if x.get("id") == linked] or [x for x in rows if x.get("name") == tool]
    if len(found) > 1: die("Railway 에 같은 이름의 프로젝트가 여러 개입니다. 도구 폴더에서 railway link 로 맞는 프로젝트를 연결한 뒤 다시 하세요: " + tool)
    if not found and re.search(r"https://[\w.-]+", next((l for l in read(d / "docs/RUNBOOK.md").splitlines() if l.startswith("- 주소:")), "")): die("이미 배포한 도구인데 Railway 에서 같은 이름의 프로젝트를 찾지 못했습니다. 새로 만들면 자료가 없는 도구가 하나 더 생기므로 멈췄습니다. docs/RUNBOOK.md 의 프로젝트를 railway link 로 연결한 뒤 다시 하세요")
    names = service_names(found[0]) if found else {}
    service = names.get(link[1].get("service")) if linked else None
    service = service or tool
    if names and service not in names.values(): die("Railway 프로젝트에 이 도구의 서비스가 정해지지 않았습니다(있는 서비스: %s). railway link --project %s --service <서비스> --environment production 으로 연결한 뒤 다시 하세요" % (", ".join(map(str, names.values())), found[0]["id"]))
    exists = service in names.values()
    if found and not linked:
        if run(["railway", "link", "--project", found[0]["id"], "--environment", "production", "--json"] + (["--service", service] if exists else []), cwd=d)[0] != 0: die("Railway 프로젝트에 연결하지 못했습니다: " + tool)
    have = load_vars(d, service) if exists else {}
    if exists: same_tool(d, service, have)
    e = parse_env(read(env_local(d)))
    if have.get("DATABASE_URL"): e.pop("DATABASE_URL", None)      # 쓰던 DB 를 다른 주소로 바꾸면 자료가 사라진 것처럼 보인다
    else:
        mine = e.get("DATABASE_URL", "")
        if mine and not good_db(mine) and db_kind(mine) != "local": die(".env.local 의 " + (KIND_MSG[db_kind(mine)] or "DB 비밀번호에 바꿔야 할 기호가 있습니다. env-encode 를 실행하세요"))
        e["DATABASE_URL"] = mine if good_db(mine) else shared_db()
        if not good_db(e["DATABASE_URL"]): die("부서 DB 주소가 필요합니다(이 컴퓨터에서 처음 한 번). env-init 을 실행하고 .env.local 의 DATABASE_URL 을 채운 뒤 env-encode, env-check 로 확인하세요")
    return {"project": found[0]["id"] if found else None, "service": service, "exists": exists, "have": have, "env": e, "registered": bool(have.get("LOGIN_ISSUER") or e.get("LOGIN_ISSUER"))}


def set_healthcheck(d, t):
    """새 버전이 켜지고 DB 표까지 준비된 뒤에만 전 버전과 바뀌게 한다. 실제로 들어갔으면 True."""
    project = next((x for x in railway_projects(d) or [] if x.get("id") == t["project"] or (not t["project"] and x.get("name") == tool_name(d))), {})
    sid = next((i for i, n in service_names(project).items() if n == t["service"]), None)
    if not sid: return False
    now = (load_text(run(["railway", "environment", "config", "--json"], cwd=d)[1]).get("services") or {}).get(sid) or {}
    if (now.get("deploy") or {}).get("healthcheckPath") == "/healthz": return True
    # railway 는 터미널이 아니면 옵션을 무시하고 표준 입력만 읽는다. 입력이 비어 있어도 0 으로 끝나므로 결과를 본다
    want = {"services": {sid: {"deploy": {"healthcheckPath": "/healthz"}}}}
    return load_text(run(["railway", "environment", "edit", "--json"], cwd=d, inp=json.dumps(want))[1]).get("committed") is True


def tool_address(d, service, noted):
    """도구의 주소. RUNBOOK 에 적힌 주소가 Railway 에 없으면 지금 있는 것을 쓰고, 하나도 없으면 만든다."""
    names = lambda out: sorted((x for x in re.findall(r'"(?:https://)?((?:[a-z0-9-]+\.)+[a-z]{2,})"', out) if x != "up.railway.app"), key=lambda x: not x.endswith(".up.railway.app"))
    found = names(must(["railway", "domain", "list", "--json"] + svc(service), d, "합쳤지만 주소를 확인하지 못했습니다. 다시 하면 이어서 합니다"))
    if noted in found: return noted
    found = found or names(must(["railway", "domain", "--port", "3000", "--json"] + svc(service), d, "합쳤지만 주소를 만들지 못했습니다. 다시 하면 이어서 합니다"))
    if not found: die("합쳤지만 주소를 알아내지 못했습니다. 다시 하면 이어서 합니다")
    return found[0]


def first_deploy(d, repo, t, main):
    tool, service = tool_name(d), t["service"]
    if not t["project"]: must(["railway", "init", "--name", tool, "--workspace", WORKSPACE, "--json"], d, "합쳤지만 Railway 프로젝트를 만들지 못했습니다. 다시 하면 이어서 합니다. 또 나오면 아래 이유를 개발팀에 보내세요")
    if not t["exists"]: must(["railway", "add", "--service", service, "--json"], d, "합쳤지만 Railway 서비스를 만들지 못했습니다. 다시 하면 이어서 합니다")
    book = d / "docs/RUNBOOK.md"; noted = re.search(r"(?m)^- 주소: https://([\w.-]+)", read(book)); noted = noted and noted.group(1)
    host = tool_address(d, service, noted); url, moved = "https://" + host, bool(noted) and noted != host
    push_vars(d, service, t["env"], skip=set(t["have"]))
    if not set_healthcheck(d, t): print("주의: 상태 확인 주소를 넣지 못했습니다. 배포는 이어 가지만, 새 버전이 켜지지 않으면 전 버전도 열리지 않을 수 있습니다. 다음에 배포할 때 다시 넣습니다")
    if github_git(d, "fetch", "-q", "origin", "main")[0] != 0 or git(d, "rev-parse", "FETCH_HEAD")[1].strip() != main: die("그사이 다른 사람이 새로 합쳤거나 확인하지 못해 올리지 않았습니다. 다시 하면 최신 내용으로 배포합니다")
    upload(d, service, new=not t["exists"])
    for left in range(9, -1, -1):      # 주소를 만든 직후에는 1~2분 뒤에 열린다
        if http_status(url + "/healthz") == 200: break
        if not left: die("올렸지만 주소가 열리지 않습니다: %s\n잠시 뒤 다시 하거나 railway logs 를 확인하세요" % url)
        time.sleep(float(os.environ.get("AX_POLL_SECONDS", "8")) * 1.5)
    if http_status(url + "/") == 200: die("로그인 없이 누구나 열 수 있는 상태입니다. 주소를 바로 내리세요: railway domain delete %s --service %s --yes" % (host, service))
    print("배포 완료: " + url, flush=True)
    text = read(book); project = db_project(t["have"].get("DATABASE_URL") or t["env"].get("DATABASE_URL") or "")
    new = re.sub(r"(?m)^- 주소: (?:\(채우기\)|https://[\w.-]+)", "- 주소: " + url, text, count=1).replace("Railway 프로젝트·서비스: (채우기)", "Railway 프로젝트·서비스: %s" % service, 1)
    if project: new = re.sub(r"(?m)^(- 주소: .*Supabase 프로젝트: )(?:\(채우기\)|[a-z0-9]{20}\b)", lambda m: m.group(1) + project, new, count=1)
    if new != text: book.write_text(new, encoding="utf-8"); store(d, None, "배포 주소 기록")
    if not t["registered"]: return request_login(d, repo, url, moved)
    if moved: print("주의: 주소가 %s 에서 바뀌었습니다. 회사 로그인에는 전 주소로 등록돼 있어 로그인되지 않습니다. ax-login-request 로 '주소 변경'을 요청하세요" % noted)
    return 0


def request_login(d, repo, url, moved):
    title = "[로그인 등록 요청] " + tool_name(d)
    code, out = run(["gh", "issue", "list", "--repo", repo, "--state", "all", "--limit", "100", "--json", "title,url,state"])
    try: same = [x for x in json.loads(out) if x.get("title") == title] if code == 0 else []
    except ValueError: same = []
    waiting = next((x["url"] for x in same if x.get("state") != "CLOSED"), None)
    if waiting:
        if moved and run(["gh", "issue", "comment", waiting, "--body", "주소가 바뀌었습니다. 이 주소로 등록해 주세요: " + url])[0] != 0: die("배포는 끝났습니다. 다만 바뀐 주소를 개발팀에 알리지 못했습니다. %s 에 새 주소를 적어 주세요: %s" % (waiting, url))
        print("개발팀의 로그인 등록을 기다리는 중입니다: " + waiting); return 0
    body = "주소: %s\nRailway: %s\n\n%s\n@%s/%s 회사 로그인에 등록해 주세요. ax-agent-kit 의 docs/10-login.md 순서를 따르고, Railway 에 LOGIN_ISSUER 를 넣으면 바로 열립니다.\n" % (url, tool_name(d), read(d / "docs/DEPLOY.md"), ORG, DEV_TEAM)
    if same: code, out = run(["gh", "issue", "reopen", same[0]["url"], "--comment", body])[0], same[0]["url"]      # 등록을 지웠던 도구를 다시 쓰는 경우
    else: code, out = run(["gh", "issue", "create", "--repo", repo, "--title", title, "--body", body])
    if code != 0: die("배포는 끝났습니다. 다만 개발팀에 로그인 등록 요청을 보내지 못했습니다. 다시 해 보고, 또 나오면 개발팀에 이 주소를 보내 등록을 요청하세요: " + url)
    print("개발팀에 로그인 등록을 %s: %s\n등록이 끝나면 같은 주소가 열립니다. 직원이 더 할 일은 없습니다" % ("다시 요청했습니다" if same else "요청했습니다", out.strip()))
    return 0


# ---------- 계정 확인

def github_access():
    if not shutil.which("gh"): return "todo", "GitHub 명령 도구(gh)를 설치해야 합니다"
    code, out = run(["gh", "api", "user/memberships/orgs/" + ORG])
    m = load_text(out)
    if code == 4 or str(m.get("status")) == "401": return "todo", "로그인이 필요합니다(gh auth login --web)"
    if code == 0 and m.get("state") == "active": return "ok", "회사 조직의 멤버입니다. 로그인한 아이디: %s(부서 공통 계정이면 본인의 개인 계정으로 바꾸세요)" % ((m.get("user") or {}).get("login") or "확인 못 함")
    if code == 0 and m.get("state") == "pending": return "todo", "한 번만 수락하면 됩니다. https://github.com/orgs/%s/invitation 에서 Join 을 누르세요" % ORG
    if str(m.get("status")) == "404": return "other", "회사 조직이 보이지 않는 계정입니다. 본인의 개인 계정이고 GitHub 설정의 Emails 에 회사 이메일이 등록되고 인증돼 있으면(가입할 때 쓴 이메일은 달라도 됩니다) 회사 메일함에서 GitHub 가 보낸 %s 메일을 열어 Join 을 누르세요. 다른 사람이나 부서의 계정이면 본인 계정으로 다시 로그인하세요" % ORG
    return "unknown", "확인하지 못했습니다. 인터넷 연결과 GitHub 로그인 권한을 확인하세요"


def railway_access():
    if not shutil.which("railway"): return "todo", "Railway 명령 도구를 설치해야 합니다"
    code, out = run(["railway", "whoami", "--json"])
    if code != 0: return "todo", "로그인이 필요합니다. railway login --browserless 의 주소를 시크릿 창에서 열고, Log in using email 로 부서 공통 계정에 로그인하세요"
    spaces = load_text(out).get("workspaces")
    if not isinstance(spaces, list): return "unknown", "확인하지 못했습니다. Railway 명령 도구를 업데이트한 뒤 다시 하세요"
    return ("ok", "회사 작업 공간이 보입니다") if any(isinstance(w, dict) and w.get("name") == WORKSPACE for w in spaces) else ("other", "회사 작업 공간이 보이지 않습니다. GitHub 개인 계정으로 넘어갔을 수 있습니다. railway logout 뒤 railway login --browserless 의 주소를 시크릿 창에서 열고, Log in using email 로 부서 공통 계정에 로그인하세요")


def cmd_access():
    rows = [("GitHub 조직 " + ORG, *github_access()), ("Railway 작업 공간 " + WORKSPACE, *railway_access()),
            ("Supabase 부서 DB", *(("ok", "이 컴퓨터에 주소가 있습니다") if good_db(shared_db()) else ("todo", "처음 배포할 때 부서 DB 주소를 한 번 넣습니다")))]
    mark = {"ok": "됨", "todo": "할 일", "other": "다른 계정", "unknown": "확인 못 함"}
    for name, state, note in rows: print(" - [%s] %s: %s" % (mark[state], name, note))
    return 0 if all(r[1] == "ok" for r in rows) else 1


GH_RELEASES = os.environ.get("AX_GH_RELEASES") or "https://github.com/cli/cli/releases"


def cmd_install_gh():
    if sys.platform != "darwin": die("Mac 에서만 쓸 수 있습니다. Windows 는 winget install --id GitHub.cli 를 실행하세요")
    version = http_open(GH_RELEASES + "/latest")[1].rpartition("/v")[2]
    if not re.fullmatch(r"\d+(\.\d+)+", version): die("GitHub 명령 도구의 최신 버전을 알아내지 못했습니다. 인터넷 연결을 확인하고 다시 하세요")
    top = "gh_%s_macOS_%s" % (version, "arm64" if platform.machine() == "arm64" else "amd64"); base = "%s/download/v%s/" % (GH_RELEASES, version)
    try:
        data, sums = (urllib.request.urlopen(base + f, timeout=120).read() for f in (top + ".zip", "gh_%s_checksums.txt" % version))
    except (OSError, http.client.HTTPException) as e: die("GitHub 명령 도구를 내려받지 못했습니다. 인터넷 연결을 확인하고 다시 하세요(%s)" % type(e).__name__)
    if "%s  %s.zip" % (hashlib.sha256(data).hexdigest(), top) not in sums.decode("utf-8", "replace").splitlines(): die("내려받은 파일이 공식 값과 다릅니다. 설치하지 않았습니다. 다시 하세요")
    target = HOME / ".local/bin/gh"; part = target.with_name("gh.part")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        part.write_bytes(zipfile.ZipFile(io.BytesIO(data)).read(top + "/bin/gh")); part.chmod(0o755); os.replace(part, target)
    except OSError: die("%s 에 쓸 수 없습니다. 폴더 권한을 확인하세요" % target.parent)
    code, out = run([str(target), "--version"])
    if code != 0: die("설치했지만 실행되지 않습니다: %s" % target)
    print("설치했습니다: %s (%s)" % (target, out.splitlines()[0])); return 0


# ---------- 첫 질문
def cmd_answer(a):
    if a not in ("yes", "no"): die("yes 또는 no 로 적으세요")
    if not save_state(START, {"answer": a, "at": int(time.time())}): die("답을 기록하지 못했습니다: %s" % START)
    print("기록했습니다"); return 0


FIRST_QUESTION = """[AX 첫 시작] AX 플러그인을 처음 쓰는 사용자입니다. 첫 답변에서 사용자의 요청에 먼저 답한 뒤 이렇게 한 번 물어보세요:
"혹시 업무에 쓰려고 만들어 둔 도구가 있나요?"
- 있다고 하면 ax-start 스킬로 이어서 진행하세요.
- 새 도구를 만들고 싶다고 하면(이미 그렇게 말했으면 묻지 말고) ax-design 스킬로 이어서 만드세요.
- 없다고만 하면 ax-start 스킬의 "도구가 없을 때"대로 답을 기록하고, 더 묻지 말고 응원하고 끝내세요."""


def cmd_hook():
    try: cwd = json.loads(sys.stdin.read() or "{}").get("cwd") or os.getcwd()
    except ValueError: cwd = os.getcwd()
    d = pathlib.Path(cwd).resolve()
    start = load_json(START)
    if start.get("answer") == "no": return 0        # 도구가 없다고 답한 사람에게는 다시 묻지 않는다
    if start.get("answer") != "yes" and not (d / "ax-tool.json").exists():
        # 답을 듣기 전에는 하루에 한 번만 묻는다. 기록하지 못하면 세션마다 묻게 되므로 묻지 않는다
        if time.time() - start.get("asked", 0) >= 86400 and save_state(START, {"asked": int(time.time())}): print(FIRST_QUESTION)
        return 0
    if d == HOME or not d.is_dir() or not is_tool_dir(d) or (d / ".claude-plugin").exists(): return 0
    ours = (d / "ax-tool.json").exists()
    # 원격 저장소가 있는 개발팀 프로젝트에는 끼어들지 않는다. 전환 전에 저장만 한 도구는 계속 알린다
    if not ours and run(["git", "remote"], cwd=d, timeout=5)[1].strip() and not ((d / ".git").exists() and saved_name(d)): return 0
    s = stack_state(d)
    if s["level"] == "ok": return 0
    lines = s["convert"] + s["adjust"]
    key, sig = str(d), hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]
    seen = load_json(NOTICE); prev = seen.get(key) or {}
    if prev.get("sig") == sig and time.time() - prev.get("at", 0) < NOTICE_DAYS * 86400: return 0
    seen[key] = {"sig": sig, "at": int(time.time())}
    save_state(NOTICE, seen)
    print("[AX 도구 점검] 지금 폴더의 도구(%s)에 할 일이 남았습니다:" % d.name)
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
    owner, service, url = opt(a, "--owner"), opt(a, "--service"), opt(a, "--url"); name, message = opt(a, "--name"), opt(a, "--message")
    as_json, offline, keep, others = flag(a, "--json"), flag(a, "--offline"), flag(a, "--keep-brackets"), flag(a, "--with-others"); replace_db, keep_original = flag(a, "--replace-db"), flag(a, "--save")
    if c == "find":
        found = find([d for d in (folder(x, skip=True) for x in a) if d] if a else [pathlib.Path.cwd()])
        for d in found: print(d)
        if not found: print("도구로 보이는 폴더를 찾지 못했습니다")
        return 0
    if ASIDE_GUARD and c in ("access", "install-gh", "save", "merge", "env-push", "deploy"):
        die("Aside 가 이 명령을 '확인받기' 권한으로 실행해 GitHub 와 Railway 를 쓸 수 없습니다. 프로그램이 없다는 뜻이 아니니 새로 설치하지 마세요\n"
            " - 화면의 권한이 '확인받기'면: '모두 허용'으로 바꾼 뒤 다시 하세요\n"
            " - 화면이 이미 '모두 허용'이면: Aside 가 이 대화에 권한을 적용하지 않은 것입니다. 다시 바꾸지 말고, 새 작업을 열어 첫 메시지를 보내기 전에 '모두 허용'으로 바꾸고 이어서 하세요\n"
            " - 새 작업에서도 같으면: Aside 에서 더 시도하지 말고 Claude Code 에서 같은 폴더로 이어서 하세요\n"
            "'모두 허용'에서는 묻지 않고 모든 파일을 고칠 수 있으니 끝나면 '확인받기'로 되돌리세요")
    if c == "access" and not a: return cmd_access()
    if c == "install-gh" and not a: return cmd_install_gh()
    if len(a) != 1: print(__doc__); return 2
    if c == "create": return cmd_create(a[0], owner)
    if c == "answer": return cmd_answer(a[0])
    d = folder(a[0])
    if c == "original": return cmd_original(d, keep_original)
    if c == "undo": return cmd_undo(d, keep_original)
    if c == "save": return cmd_save(d, name, message)
    if c == "merge": return cmd_merge(d, message, others)
    if c == "check": return cmd_check(d, as_json, offline)
    if c == "env-init": return cmd_env_init(d)
    if c == "env-check": return cmd_env_check(d)
    if c == "env-encode": return cmd_env_encode(d, keep)
    if c in ("env-push", "deploy"):
        if not service: die("--service <Railway 서비스 이름>이 필요합니다")
        return cmd_env_push(d, service, replace_db) if c == "env-push" else cmd_deploy(d, service)
    if c == "verify":
        if not url: die("--url <https 주소>가 필요합니다")
        return cmd_verify(d, url)
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
