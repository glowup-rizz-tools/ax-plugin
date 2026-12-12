#!/usr/bin/env python3
"""스킬 폴더를 서버에 올릴 묶음으로 만들고(올리기 전 점검 포함), 서버에서 받은 묶음을 폴더로 푼다.
서버와 통신하지 않는다(통신은 ax-skill.sh 가 한다). 사용:
  ax-skill-pack.py describe <폴더> <skill_id>                       검증 후 설명 한 줄을 출력
  ax-skill-pack.py pack <폴더> <skill_id> <출력.json> <메시지>        올릴 묶음 만들기(환경 변수 AX_FORCE 가 있으면 base_version 없이 강제)
  ax-skill-pack.py stamp <폴더> <skill_id> <버전>                    올린 직후 "내가 마지막으로 본 버전"과 파일 해시를 기록
  ax-skill-pack.py unpack <받은.json> <폴더> <skill_id> [force]       받은 묶음을 폴더로 풀기(로컬 수정이 있으면 거부)
"""
import base64, hashlib, json, os, re, shutil, stat, sys

# Windows 콘솔(cp949 등)에서 한글·기호 출력이 깨지거나 오류가 나지 않게 UTF-8로 고정한다.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SKILL_ID = re.compile(r"^sk-[a-z0-9-]{2,40}$")
META = ".ax-skill"
MAX_FILES, MAX_BYTES = 40, 1024 * 1024
SKIP_DIRS = {".git", "node_modules", "__pycache__"}
SKIP_FILES = {".DS_Store", "Thumbs.db", "desktop.ini", META}   # 운영체제가 만든 잡파일(바이너리라 올리기 점검에 걸린다)
TEXT_EXT = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv"}

# 올리기 전 점검 규칙. 걸리면 서버로 보내지 않는다. 값은 화면에 출력하지 않고 종류와 위치만 알린다.
CHECKS = [
    ("개인키", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----", re.S)),
    ("API 키(sk-)", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")),
    ("AWS 액세스 키", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub 토큰", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("Slack 토큰", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("Google API 키", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("비밀번호 값", re.compile(r"(?i)(password|passwd|비밀번호)\s*[:=]\s*['\"]?[^\s'\"<>{}]{4,}")),
    ("주민등록번호", re.compile(r"(?<!\d)\d{6}-[1-4]\d{6}(?!\d)")),
    ("휴대전화번호", re.compile(r"(?<!\d)01[016789]-?\d{3,4}-?\d{4}(?!\d)")),
    ("카드번호", re.compile(r"(?<!\d)(?:\d{4}[- ]){3}\d{4}(?!\d)")),
]


def fail(msg):
    print("오류: " + msg, file=sys.stderr)
    sys.exit(1)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def frontmatter(text):
    """SKILL.md 맨 위 --- 블록에서 name, description 을 꺼낸다(한 줄 값만 지원)."""
    lines = text.lstrip("\ufeff").replace("\r\n", "\n").split("\n")   # 메모장 등이 붙이는 BOM 허용
    if not lines or lines[0].strip() != "---":
        return {}
    out = {}
    for ln in lines[1:]:
        if ln.strip() == "---":
            return out
        m = re.match(r"^([A-Za-z_-]+):\s*(.*)$", ln)
        if m:
            out[m.group(1)] = m.group(2).strip().strip("'\"")
    return {}


def collect(folder):
    """폴더의 파일을 (상대경로, 바이트) 목록으로 모은다. 링크·숨김 잡파일은 뺀다."""
    files = []
    for d, dirs, fs in os.walk(folder):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
        for f in sorted(fs):
            if f in SKIP_FILES:
                continue
            p = os.path.join(d, f)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            rel = os.path.relpath(p, folder).replace(os.sep, "/")
            with open(p, "rb") as fh:
                files.append((rel, fh.read()))
    return files


def validate(folder, skill_id):
    if not SKILL_ID.match(skill_id):
        fail("스킬 이름은 'sk-'로 시작하는 소문자·숫자·하이픈 5~43자여야 합니다: %s" % skill_id)
    if not os.path.isdir(folder):
        fail("폴더가 없습니다: %s" % folder)
    files = collect(folder)
    names = [n for n, _ in files]
    if "SKILL.md" not in names:
        fail("SKILL.md 가 없습니다: %s" % folder)
    for n in names:             # 올린 스킬을 다른 운영체제에서 받을 때 막히지 않도록 올릴 때 같은 규칙으로 점검한다
        if not safe_rel(n):
            fail("파일 이름을 다른 컴퓨터(Windows 등)에서 받지 못할 수 있습니다: %s (이름에 : * ? \" < > | 가 있거나 끝이 점·공백이거나 CON·NUL 같은 예약어)" % n)
    lows = [n.lower() for n in names]
    if len(set(lows)) != len(lows):
        fail("대소문자만 다른 같은 이름의 파일이 있습니다. 하나로 정리해 주세요.")
    if len(files) > MAX_FILES:
        fail("파일이 너무 많습니다(%d개, 최대 %d개)." % (len(files), MAX_FILES))
    total = sum(len(b) for _, b in files)
    if total > MAX_BYTES:
        fail("스킬 크기가 너무 큽니다(%d KB, 최대 %d KB)." % (total // 1024, MAX_BYTES // 1024))
    skill_md = dict(files)["SKILL.md"].decode("utf-8", "replace")
    fm = frontmatter(skill_md)
    if fm.get("name") != skill_id:
        fail("SKILL.md 의 name 이 스킬 이름과 다릅니다. name: %s 로 고쳐 주세요(지금: %s)." % (skill_id, fm.get("name") or "없음"))
    if not fm.get("description"):
        fail("SKILL.md 에 description(언제 쓰는 스킬인지 한 줄)이 필요합니다.")
    findings = []
    for rel, b in files:
        try:
            text = b.decode("utf-8")
        except UnicodeDecodeError:
            fail("텍스트가 아닌 파일은 올릴 수 없습니다: %s" % rel)
        for i, ln in enumerate(text.split("\n"), 1):
            for label, rx in CHECKS:
                if rx.search(ln):
                    findings.append((rel, i, label))
    if findings:
        print("오류: 비밀정보나 개인정보로 보이는 내용이 있어 올리지 않았습니다(서버로 보내지 않음). 아래를 지우고 다시 올려 주세요.", file=sys.stderr)
        for rel, i, label in findings[:20]:
            print("  - %s:%d  %s" % (rel, i, label), file=sys.stderr)
        if len(findings) > 20:
            print("  … 외 %d건" % (len(findings) - 20), file=sys.stderr)
        sys.exit(1)
    return files, fm, total


def load_meta(folder):
    try:
        with open(os.path.join(folder, META), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def cmd_describe(a):
    _, fm, _ = validate(a[0], a[1])
    print(fm["description"])


def cmd_pack(a):
    folder, skill_id, out, msg = a[:4]
    files, fm, total = validate(folder, skill_id)
    req = {"message": msg, "description": fm["description"],
           "files": [{"path": r, "content_base64": base64.b64encode(b).decode()} for r, b in files]}
    meta = load_meta(folder)
    if os.environ.get("AX_FORCE"):
        req["force"] = True
    elif meta and meta.get("skill_id") == skill_id and meta.get("version"):
        req["base_version"] = meta["version"]
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(req, fh)
    print("  파일 %d개, %d KB (점검 통과)" % (len(files), max(1, total // 1024)))


def write_meta(folder, skill_id, version, files):
    with open(os.path.join(folder, META), "w", encoding="utf-8") as fh:
        json.dump({"skill_id": skill_id, "version": version, "files": {r: sha(b) for r, b in files}}, fh, ensure_ascii=False)


def cmd_stamp(a):
    folder, skill_id, version = a[:3]
    write_meta(folder, skill_id, version, collect(folder))


WIN_RESERVED = {"con", "prn", "aux", "nul", "clock$", *("com%d" % i for i in range(1, 10)), *("lpt%d" % i for i in range(1, 10))}


def safe_rel(p):
    """받은 경로가 폴더 밖으로 나가거나 Windows에서 문제가 되는 이름이면 거부한다(어느 운영체제에서 받아도 같은 규칙)."""
    if not isinstance(p, str) or not p or p.startswith("/") or "\\" in p or re.match(r"^[A-Za-z]:", p):
        return False
    if "\x00" in p or re.search(r'[:*?"<>|\x00-\x1f]', p):          # ':' 는 NTFS 숨은 스트림(파일:스트림)도 막는다
        return False
    for part in p.split("/"):
        if part in ("", ".", ".."):
            return False
        if part != part.rstrip(". ") :                               # Windows는 끝의 점·공백을 지워 다른 이름이 된다
            return False
        if part.split(".")[0].lower() in WIN_RESERVED:
            return False
    return True


def rm_tree(path):
    """폴더를 지운다. 링크면 링크만 지우고, Windows의 읽기 전용 파일도 지운다."""
    if os.path.islink(path):
        os.unlink(path)
        return
    def onerr(func, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass
    shutil.rmtree(path, onerror=onerr)


def local_changes(folder):
    """마지막으로 받거나 올린 뒤 로컬에서 바뀐 파일 목록."""
    meta = load_meta(folder)
    if not meta:
        return None
    base = meta.get("files", {})
    now = {r: sha(b) for r, b in collect(folder)}
    changed = [r for r in now if base.get(r) != now[r]] + [r for r in base if r not in now]
    return sorted(set(changed))


def cmd_unpack(a):
    src, dest, skill_id = a[:3]
    force = len(a) > 3 and a[3] not in ("", "0")
    try:
        with open(src, encoding="utf-8") as fh:
            data = json.load(fh)
        files = [(f["path"], base64.b64decode(f["content_base64"])) for f in data["files"]]
        version = str(data.get("version", ""))
    except Exception:
        fail("서버에서 받은 스킬 내용을 읽지 못했습니다.")
    if not SKILL_ID.match(skill_id):
        fail("스킬 이름이 올바르지 않습니다: %s" % skill_id)
    for rel, _ in files:
        if not safe_rel(rel):
            fail("받은 파일 경로가 안전하지 않아 중단했습니다: %s" % rel)
    if "SKILL.md" not in [r for r, _ in files]:
        fail("받은 내용에 SKILL.md 가 없어 중단했습니다.")
    seen = {}
    for rel, _ in files:        # macOS·Windows는 대소문자를 구분하지 않아 a.md 와 A.md 가 서로 덮어쓴다
        k = rel.lower()
        if k in seen:
            fail("대소문자만 다른 같은 이름의 파일이 있어 중단했습니다: %s, %s" % (seen[k], rel))
        seen[k] = rel
    if os.path.exists(dest):
        meta = load_meta(dest)
        if not meta or meta.get("skill_id") != skill_id:
            if not force:
                fail("이미 같은 이름의 폴더가 있고 회사에서 받은 것이 아니라서 덮어쓰지 않았습니다: %s" % dest)
        else:
            ch = local_changes(dest)
            if ch and not force:
                print("오류: 내 컴퓨터에서 고친 내용이 있어 덮어쓰지 않았습니다(고친 파일: %s)." % ", ".join(ch[:5]), file=sys.stderr)
                print("      올리려면 ax-skill push, 서버 것으로 바꾸려면 AX_FORCE=1 로 다시 받으세요(지금 폴더는 %s.ax-backup 으로 남깁니다)." % dest, file=sys.stderr)
                sys.exit(1)
    dest = dest.rstrip("/\\") or dest      # 끝의 / 또는 \ (Windows 경로)
    tmp = dest + ".ax-tmp"
    if os.path.lexists(tmp):
        rm_tree(tmp)
    for rel, b in files:
        p = os.path.join(tmp, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh:
            fh.write(b)
    write_meta(tmp, skill_id, version, files)
    bak = dest + ".ax-backup"
    moved = False
    try:
        if os.path.lexists(dest):
            if os.path.lexists(bak):
                rm_tree(bak)
            os.rename(dest, bak)
            moved = True
        os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
        os.rename(tmp, dest)
    except OSError as e:
        # Windows는 다른 프로그램이 폴더 안 파일을 열고 있으면 폴더 이름을 바꾸지 못한다. 원래 상태로 되돌린다.
        if moved and not os.path.lexists(dest):
            try:
                os.rename(bak, dest)
            except OSError:
                pass
        rm_tree(tmp) if os.path.lexists(tmp) else None
        fail("폴더를 바꾸지 못했습니다(%s). 그 폴더를 열고 있는 프로그램을 닫고 다시 시도하세요. 기존 내용은 그대로입니다." % type(e).__name__)
    extra = [r for r, _ in files if os.path.splitext(r)[1].lower() not in TEXT_EXT]
    print("  받았습니다: %s (파일 %d개, 버전 %s)" % (dest, len(files), version[:12]))
    if extra:
        print("  주의: 이 스킬에는 문서 외 파일이 들어 있습니다(%s). 스킬은 Claude가 따라 실행하는 지시문이라, 만든 사람을 아는 경우에만 쓰세요." % ", ".join(extra[:5]))


def main():
    c, a = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    table = {"describe": (cmd_describe, 2), "pack": (cmd_pack, 4), "stamp": (cmd_stamp, 3), "unpack": (cmd_unpack, 3)}
    if c not in table or len(a) < table[c][1]:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    table[c][0](a)


if __name__ == "__main__":
    main()
