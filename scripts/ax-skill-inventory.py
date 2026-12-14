#!/usr/bin/env python3
"""직원이 만든 스킬을 회사 서버에 자동으로 보관한다(ax-ingest.py 가 세션 종료 때·다음 세션 시작 때 부른다).
대상: ~/.claude/skills/*/ 와 작업 폴더의 .claude/skills/*/ 중 사용자가 만든 스킬. ~/.claude/plugins 아래(플러그인 캐시)는 뺀다.
  1) 스킬마다 이름·파일 목록(경로, 크기, sha256)·전체 해시로 목록(manifest)을 만들어 보낸다.
  2) 서버에 없는 해시면 본문을 올린다. 올리기 전에 ax-skill 과 같은 점검(비밀정보·개인정보)을 하고, 걸리면 본문은 올리지 않고
     이름·해시와 '점검 실패' 표시만 보낸다. 크기 상한을 넘으면 목록만 보낸다.
  3) 내 컴퓨터의 ~/.ax/skill-inventory.json 에 '이 해시는 보냈다'를 적어 같은 내용은 다시 보내지 않는다(서버도 같은 해시는 중복으로 무시).
이 모듈은 실패해도 세션을 막지 않는다. /skills(ax-skill push)와는 별개다.
"""
import hashlib, importlib.util, json, os, pathlib, re, time, urllib.error, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
MAX_FILES = 40
MAX_FILE_BYTES = 200 * 1024      # 서버 상한(256KB)보다 작게
MAX_SKILL_BYTES = 1024 * 1024
WALK_CAP_BYTES = 8 * 1024 * 1024  # 이보다 크면 내용은 읽지도 않고 목록만 보낸다
WALK_CAP_FILES = 500
MAX_PER_MANIFEST = 50
MAX_BODIES_PER_RUN = 30
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
NOTICE = "만든 스킬이 회사 서버에 자동 보관됩니다. (~/.claude/skills 와 작업 폴더의 .claude/skills 에 있는 내가 만든 스킬이 대상이며, 비밀정보·개인정보가 걸리면 본문은 올리지 않습니다.)"


def home():
    return pathlib.Path(os.environ.get("AX_HOME", str(pathlib.Path.home() / ".ax")))


def claude_dir():
    return pathlib.Path(os.environ.get("AX_CLAUDE_DIR", str(pathlib.Path.home() / ".claude")))


def _pack():
    spec = importlib.util.spec_from_file_location("ax_skill_pack", str(HERE / "ax-skill-pack.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _u16(s):
    return s.encode("utf-16-be")   # 서버(JavaScript)의 문자열 정렬과 같은 순서


def skill_hash(files):
    """files: [(경로, 파일 sha256)]. 경로순으로 '경로\\n해시\\n' 를 이어 sha256. 서버(src/inventory.js skillHash)와 같은 규칙."""
    h = hashlib.sha256()
    for p, d in sorted(files, key=lambda x: _u16(x[0])):
        h.update(("%s\n%s\n" % (p, d)).encode("utf-8"))
    return h.hexdigest()


def _under(path, base):
    try:
        return os.path.commonpath([os.path.realpath(path), os.path.realpath(base)]) == os.path.realpath(base)
    except ValueError:
        return False


def find_skills(roots):
    """[(폴더, 범위, 프로젝트 이름)]. roots: [(skills 폴더, 'user'|'project', 프로젝트 이름 or None)]."""
    plugins = claude_dir() / "plugins"
    out, seen = [], set()
    for base, scope, project in roots:
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        for n in names:
            d = os.path.join(base, n)
            real = os.path.realpath(d)
            if n.startswith(".") or not NAME_RE.match(n) or not os.path.isdir(d) or real in seen or _under(d, plugins):
                continue
            if not os.path.isfile(os.path.join(d, "SKILL.md")):
                continue
            seen.add(real)
            out.append((d, scope, project))
    return out


def describe(folder, scope, project, pack):
    """스킬 하나의 목록 항목(+올릴 본문). 본문은 점검을 통과했고 상한 안일 때만 담는다."""
    name = os.path.basename(folder.rstrip("/\\"))
    # 서버가 이미 가진 스킬(ax-skill 로 받았거나 올린 뒤 고치지 않은 것)은 건너뛴다. 올린 뒤 고친 것만 대상이다.
    try:
        if pack.load_meta(folder) is not None and pack.local_changes(folder) == []:
            return None
    except Exception:
        pass
    n, total = 0, 0
    for d, dirs, fs in os.walk(folder):
        dirs[:] = [x for x in dirs if x not in pack.SKIP_DIRS]
        for f in fs:
            if f in pack.SKIP_FILES:
                continue
            p = os.path.join(d, f)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            n += 1
            try:
                total += os.path.getsize(p)
            except OSError:
                pass
    base = {"name": name, "scope": scope}
    if project:
        base["project"] = project
    if n > WALK_CAP_FILES or total > WALK_CAP_BYTES:   # 읽지 않고 이름·크기로만 식별한다
        return {"manifest": {**base, "hash": hashlib.sha256(("big\n%s\n%d\n%d" % (name, n, total)).encode()).hexdigest(), "status": "too_large", "size": total}, "body": None}
    files = pack.collect(folder)
    entries = [{"path": r, "size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for r, b in files]
    h = skill_hash([(e["path"], e["sha256"]) for e in entries])
    if len(files) > MAX_FILES or sum(len(b) for _, b in files) > MAX_SKILL_BYTES or any(len(b) > MAX_FILE_BYTES for _, b in files):
        return {"manifest": {**base, "hash": h, "status": "too_large", "files": entries[:60]}, "body": None}
    findings, binary = pack.scan_findings(files)
    if findings or binary or any(not pack.safe_rel(r) for r, _ in files):
        return {"manifest": {**base, "hash": h, "status": "check_failed"}, "body": None}   # 값·위치는 보내지 않는다
    import base64
    return {"manifest": {**base, "hash": h, "status": "ok", "files": entries},
            "body": {"name": name, "hash": h, "files": [{"path": r, "content_base64": base64.b64encode(b).decode()} for r, b in files]}}


_deadline = None   # sync() 가 정한 마감(epoch 초). 요청 하나의 timeout 이 이를 넘지 않게 한다(SessionEnd 전체 예산 안에서 끝내려고)


def _call(url, token, method, path, payload):
    t = 10
    if _deadline:
        t = min(10, _deadline - time.time())
        if t <= 0.2:
            return None, {}
    req = urllib.request.Request(url + path, data=json.dumps(payload).encode(), method=method,
                                 headers={"content-type": "application/json", "authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=t) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, {}
    except Exception:
        return None, {}


def _load(path):
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def sync(url, token, roots, deadline=None):
    """roots 의 스킬을 서버와 맞춘다. (처리한 스킬 수, 끝까지 마쳤는지)를 돌려준다. 처음 처리하면 안내 표시 파일을 만든다."""
    global _deadline
    _deadline = deadline
    try:
        return _sync(url, token, roots, deadline)
    finally:
        _deadline = None   # 이 호출의 마감이 다른 요청에 남지 않게 한다


def _sync(url, token, roots, deadline):
    pack = _pack()
    cache_path = home() / "skill-inventory.json"
    cache = _load(cache_path)
    done = cache.get("done") if isinstance(cache.get("done"), dict) else {}
    todo = []
    for folder, scope, project in find_skills(roots):
        try:
            d = describe(folder, scope, project, pack)
        except Exception:
            continue
        if d is None or done.get(os.path.realpath(folder)) == d["manifest"]["hash"]:
            continue
        d["key"] = os.path.realpath(folder)
        todo.append(d)
    sent, bodies, complete = 0, 0, True
    for i in range(0, len(todo), MAX_PER_MANIFEST):
        if deadline and time.time() > deadline:
            complete = False
            break
        batch = todo[i:i + MAX_PER_MANIFEST]
        st, resp = _call(url, token, "POST", "/inventory/skills/manifest", {"skills": [d["manifest"] for d in batch]})
        if st != 200 or not isinstance(resp.get("results"), list) or len(resp["results"]) != len(batch):
            complete = False
            break   # 서버가 아직 이 기능을 모르거나(404·503) 연결이 안 됨. 다음에 다시 시도한다.
        for d, r in zip(batch, resp["results"]):
            ok = r.get("status") in ("stored", "duplicate", "rejected")
            if r.get("need_body") and d["body"]:
                if (deadline and time.time() > deadline) or bodies >= MAX_BODIES_PER_RUN:
                    complete = False
                    continue
                bodies += 1
                bs, br = _call(url, token, "PUT", "/inventory/skills/body", d["body"])
                ok = bs == 200 or bs in (409, 413, 422)   # 서버가 확정적으로 거절한 것은 다시 보내지 않는다
            if ok:
                done[d["key"]] = d["manifest"]["hash"]
                sent += 1
            else:
                complete = False
    if sent:
        home().mkdir(parents=True, exist_ok=True)
        cache.update({"v": 1, "done": done})
        cache_path.write_text(json.dumps(cache))
        n = home() / "skill-inventory-notice.json"
        if not n.exists():
            n.write_text(json.dumps({"shown": False, "created": int(time.time())}))
    return sent, complete


def notice_if_due():
    """첫 업로드 뒤 한 번만 안내문을 돌려준다(없으면 None). 안내했음을 ~/.ax/skill-inventory-notice.json 에 적는다."""
    n = home() / "skill-inventory-notice.json"
    d = _load(n)
    if not d or d.get("shown"):
        return None
    d["shown"] = True
    d["shown_at"] = int(time.time())
    try:
        n.write_text(json.dumps(d))
    except Exception:
        return None
    return NOTICE


def user_roots(cwd=None):
    r = [(str(claude_dir() / "skills"), "user", None)]
    if cwd and os.path.isdir(str(cwd)):
        r.append((os.path.join(str(cwd), ".claude", "skills"), "project", re.split(r"[\\/]", str(cwd).rstrip("\\/"))[-1][:80]))
    return r
