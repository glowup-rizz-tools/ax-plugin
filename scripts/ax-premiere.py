#!/usr/bin/env python3
"""Adobe Premiere Pro 연결 전 점검. 읽기만 한다(아무것도 설치하거나 바꾸지 않는다). 로그인 불필요.

  ax-premiere.py check     이 컴퓨터에 Premiere·연결에 필요한 것이 있는지 보고, 다음 할 일을 알려 준다

Premiere가 없어도 실행된다. 없으면 "설치 후 할 일"을 알려 준다. 설치·다운로드는 하지 않는다.
환경 변수(시험용): AX_PREMIERE_GLOBS, AX_UXP_GLOBS (경로 패턴, 여러 개는 os.pathsep로 구분), AX_CLAUDE_JSON
"""
import glob, json, os, platform, plistlib, re, shutil, sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

UXP_MIN = (25, 6)  # Adobe의 UXP 변경 이력 기준 첫 공식 버전(Premiere 25.6). 출시 상황에 따라 바뀔 수 있다.


def patterns(kind):
    env = os.environ.get("AX_PREMIERE_GLOBS" if kind == "premiere" else "AX_UXP_GLOBS")
    if env is not None:
        return [p for p in env.split(os.pathsep) if p]
    s = platform.system()
    if s == "Darwin":
        if kind == "premiere":
            return ["/Applications/Adobe Premiere Pro*/Adobe Premiere Pro*.app", "~/Applications/Adobe Premiere Pro*/Adobe Premiere Pro*.app"]
        return ["/Applications/Adobe UXP Developer Tool*", "/Applications/Adobe UXP Developer Tool*/*.app", "~/Applications/Adobe UXP Developer Tool*"]
    if s == "Windows":
        pf = [os.environ.get("ProgramFiles", r"C:\Program Files")]
        if kind == "premiere":
            return [os.path.join(b, "Adobe", "Adobe Premiere Pro*", "Adobe Premiere Pro.exe") for b in pf]
        return [os.path.join(b, "Adobe", "Adobe UXP Developer Tool*") for b in pf]
    return []


def version_of(path):
    if os.path.isdir(path):
        try:
            with open(os.path.join(path, "Contents", "Info.plist"), "rb") as f:
                v = plistlib.load(f).get("CFBundleShortVersionString")
            if v:
                return str(v)
        except Exception:
            pass
    return None


def vtuple(v):
    try:
        return tuple(int(x) for x in re.findall(r"\d+", v)[:3])
    except Exception:
        return None


def found(kind):
    out = []
    for pat in patterns(kind):
        for p in sorted(glob.glob(os.path.expanduser(pat))):
            if p not in [x[0] for x in out]:
                out.append((p, version_of(p)))
    return out


def claude_json():
    p = os.environ.get("AX_CLAUDE_JSON")
    if p:
        return p
    d = os.environ.get("CLAUDE_CONFIG_DIR")
    return os.path.join(os.path.expanduser(d), ".claude.json") if d else os.path.expanduser("~/.claude.json")


def aside_registered():
    try:
        with open(claude_json(), encoding="utf-8") as f:
            m = json.load(f).get("mcpServers", {})
        return "aside" in m, "aside-computer" in m
    except Exception:
        return False, False


def check():
    s = platform.system()
    print("[환경] %s" % {"Darwin": "macOS", "Windows": "Windows"}.get(s, s))
    todo = []
    if s not in ("Darwin", "Windows"):
        print("[없음] Adobe Premiere Pro는 이 운영체제를 지원하지 않습니다. 프리미어 작업은 Windows나 Mac에서 해야 합니다.")
        return 1
    prem = found("premiere")
    uxp_ok = False
    if prem:
        for p, v in prem:
            t = vtuple(v) if v else None
            if t is None:
                note = "버전을 읽지 못했습니다(앱에서 도움말 > 정보로 확인)"
            elif t >= UXP_MIN:
                note = "UXP 연결 가능(%d.%d 이상)" % UXP_MIN; uxp_ok = True
            else:
                note = "UXP 연결에는 %d.%d 이상이 필요합니다. 업데이트가 필요합니다" % UXP_MIN
            print("[확인] Premiere: %s%s — %s" % (os.path.basename(p), (" " + v) if v else "", note))
        if not uxp_ok:
            todo.append("Premiere를 %d.%d 이상으로 업데이트(Creative Cloud 앱)한다. 버전을 읽지 못했다면 앱에서 직접 확인한다." % UXP_MIN)
    else:
        print("[없음] Premiere가 설치돼 있지 않습니다.")
        todo.append("Premiere 설치: 회사 Adobe 계정으로 Creative Cloud 앱에서 설치한다(이 스크립트는 설치하지 않는다).")
    uxp = found("uxp")
    if uxp:
        print("[확인] UXP Developer Tool: 있음")
    else:
        print("[없음] UXP Developer Tool(UXP 확장을 불러오는 Adobe 도구)")
        todo.append("UXP 확장이 필요할 때만: Creative Cloud 앱에서 'UXP Developer Tool' 설치.")
    print("[%s] ffmpeg(영상 자르기·변환): %s" % ("확인" if shutil.which("ffmpeg") else "없음", shutil.which("ffmpeg") or "없음"))
    if not shutil.which("ffmpeg"):
        todo.append("영상 자르기·자막 같은 파일 작업을 쓰려면 ffmpeg 설치(Mac: brew install ffmpeg). 선택 사항.")
    print("[%s] Node.js(커뮤니티 MCP를 쓸 때만 필요): %s" % ("확인" if shutil.which("node") else "없음", shutil.which("node") or "없음"))
    a, ac = aside_registered()
    print("[%s] Aside(브라우저·화면): %s" % ("확인" if a else "없음", "Claude Code에 등록됨" if a else "등록 안 됨"))
    print("[%s] Aside 컴퓨터 사용 항목: %s" % ("확인" if ac else "없음", "등록됨" if ac else "등록 안 됨"))
    if not a:
        todo.append("Aside 연결: Claude에게 'Aside 연결해 줘'(ax-aside).")
    if not ac:
        todo.append("Premiere 화면을 직접 조작하게 하려면(느리고 불안정): `ax-aside register --computer-use` 후 Aside 설정에서 사람이 직접 컴퓨터 사용을 켠다.")
    print()
    print("[연결 방법] 가장 안전한 순서: 1) 파일 주고받기(자막·편집점·XML을 만들어 Premiere에서 가져오기)  2) UXP 확장 MCP(검증 후)  3) Aside 화면 조작")
    print("  자세한 비교와 검증 체크리스트: docs/13-premiere.md")
    if todo:
        print("\n[다음 할 일]")
        for i, t in enumerate(todo, 1):
            print("  %d. %s" % (i, t))
    return 0 if prem else 1


def main(argv):
    if argv[:1] == ["check"]:
        return check()
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
