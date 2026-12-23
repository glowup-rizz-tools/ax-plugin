#!/usr/bin/env python3
"""Aside MCP 초기 연결 도우미. 회사 서버와 통신하지 않는다.

  ax-aside.py check                       점검만 한다(아무것도 바꾸지 않는다)
  ax-aside.py register [--computer-use] [--desktop-app]
                                          Claude Code(와 선택 시 Claude 데스크톱 앱)에 Aside MCP를 등록한다
  ax-aside.py save-sessions on|off        Aside 채팅 목록에 CLI 작업 표시 켜기/끄기(Aside 설정)
  ax-aside.py guard                       사용 전 안전 수칙 출력

바꾸지 않는 것: Aside의 컴퓨터 사용(computer-use)·맥락 인식(Context Awareness) 설정과 앱 접근 허용.
이것들은 사람이 Aside 설정과 허용 창에서 직접 켠다. 이 스크립트는 켜 주지 않는다.
등록할 때 파일은 먼저 .ax-backup 으로 복사해 두고, 임시 파일에 쓴 뒤 바꿔 끼운다.
환경 변수(시험용): AX_ASIDE_BIN, AX_CLAUDE_JSON, AX_DESKTOP_CONFIG
"""
import glob, json, os, platform, shutil, subprocess, sys, tempfile, time

# Windows 콘솔(cp949 등)에서 한글·기호 출력이 오류 나지 않게 UTF-8로 고정한다.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SERVERS = {"aside": ["mcp"], "aside-computer": ["mcp", "--computer-use"]}


def find_aside():
    p = os.environ.get("AX_ASIDE_BIN")
    if p:
        return p if os.path.exists(p) else None
    w = shutil.which("aside")
    if w:
        return w
    for c in ("~/.local/bin/aside", "~/.local/bin/aside.exe", "/usr/local/bin/aside", "/opt/homebrew/bin/aside"):
        c = os.path.expanduser(c)
        if os.path.exists(c):
            return c
    return None


def claude_json():
    p = os.environ.get("AX_CLAUDE_JSON")
    if p:
        return p
    d = os.environ.get("CLAUDE_CONFIG_DIR")        # Claude Code는 이 변수가 있으면 설정을 그 폴더에 둔다
    if d:
        return os.path.join(os.path.expanduser(d), ".claude.json")
    return os.path.expanduser("~/.claude.json")


def desktop_cfg():
    p = os.environ.get("AX_DESKTOP_CONFIG")
    if p:
        return p
    s = platform.system()
    if s == "Darwin":
        return os.path.expanduser("~/Library/Application Support/Claude/claude_desktop_config.json")
    if s == "Windows":
        roaming = os.environ.get("APPDATA") or os.path.expanduser("~/AppData/Roaming")
        std = os.path.join(roaming, "Claude", "claude_desktop_config.json")
        if not os.path.isdir(os.path.dirname(std)):
            # 스토어(MSIX)로 설치한 앱은 설정을 패키지 폴더 안에 둔다(코드로만 확인, 실제 Windows에서는 실행 못 해 봄)
            local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local")
            hits = glob.glob(os.path.join(local, "Packages", "Claude_*", "LocalCache", "Roaming", "Claude"))
            if hits:
                return os.path.join(hits[0], "claude_desktop_config.json")
        return std
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "Claude", "claude_desktop_config.json")


def load(path):
    """(dict, 오류문자열). 파일이 없으면 ({}, None). 읽을 수 없거나 JSON이 아니면 (None, 이유)."""
    if not os.path.exists(path):
        return {}, None
    try:
        with open(path, encoding="utf-8-sig") as f:        # 메모장이 붙이는 BOM 허용
            d = json.load(f)
        if not isinstance(d, dict):
            return None, "최상위가 객체가 아닙니다"
        return d, None
    except Exception as e:
        return None, "읽을 수 없습니다(%s)" % type(e).__name__


def aside_cmd(*args, timeout=15):
    b = find_aside()
    if not b:
        return None
    try:
        r = subprocess.run([b, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception:
        return None


def entry_state(cfg, name):
    e = (cfg.get("mcpServers") or {}).get(name)
    if not e:
        return "없음"
    want = SERVERS[name]
    args = e.get("args") or []
    if args[:len(want)] == want:
        return "등록됨"
    return "다른 설정"


def cmd_check():
    ok = True
    any_reg = False
    broken = False
    b = find_aside()
    if not b:
        print("[필요] Aside CLI를 찾지 못했습니다. Aside 앱을 설치하고 CLI 설치를 마친 뒤 다시 실행하세요.")
        return 1
    v = aside_cmd("--version")
    print("[확인] Aside CLI: %s (%s)" % (b, (v[1].strip() if v else "버전 확인 실패")))
    for label, path in (("Claude Code", claude_json()), ("Claude 데스크톱 앱", desktop_cfg())):
        cfg, err = load(path)
        if cfg is None:
            print("[주의] %s 설정 파일을 %s: %s" % (label, err, path)); ok = False; broken = True; continue
        st = {n: entry_state(cfg, n) for n in SERVERS}
        print("[확인] %s: aside=%s, aside-computer=%s" % (label, st["aside"], st["aside-computer"]))
        any_reg = any_reg or st["aside"] == "등록됨"
    if not any_reg:
        print("[주의] Claude Code와 데스크톱 앱 어디에도 Aside가 등록되어 있지 않습니다.")
        ok = False
    s = aside_cmd("settings", "get")
    if s and s[0] == 0:
        try:
            d = json.loads(s[1])
            print("[확인] Aside 설정: " + ", ".join("%s=%s" % (k, d[k]) for k in sorted(d) if isinstance(d[k], (bool, str, int))))
        except Exception:
            print("[확인] Aside 설정을 읽었지만 해석하지 못했습니다")
    else:
        print("[주의] Aside 설정을 읽지 못했습니다. Aside 앱이 설치·로그인되어 있는지 확인하세요.")
        ok = False
    print("[안내] 컴퓨터 사용·맥락 인식은 사람이 Aside 설정에서 직접 켭니다. 이 도구는 바꾸지 않습니다.")
    if not ok:
        if broken:
            print("→ 설정 파일을 읽지 못했습니다. register 는 깨진 파일을 건드리지 않고 멈춥니다. 위에 적힌 파일을 먼저 고치거나(또는 백업해 두고 지운 뒤) 다시 실행하세요.")
        else:
            print("→ 연결이 덜 됐습니다. register 로 등록하세요.")
    return 0 if ok else 1


def write_atomic(path, data):
    path = os.path.realpath(path)        # 설정 파일이 링크(dotfiles 관리 등)여도 링크를 끊지 않고 원래 파일을 고친다
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    if os.path.exists(path):
        shutil.copy2(path, path + ".ax-backup")
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".ax-tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        try:
            os.chmod(tmp, os.stat(path).st_mode & 0o777)
        except OSError:
            pass
        for i in range(5):               # Windows는 앱이 파일을 열고 있으면 잠시 바꿔 끼우지 못한다
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if i == 4:
                    raise
                time.sleep(0.4)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def register_one(label, path, names, desktop, binpath):
    cfg, err = load(path)
    if cfg is None:
        print("[중단] %s 설정 파일을 %s: %s (고치기 전에는 건드리지 않습니다)" % (label, err, path)); return False
    ms = cfg.get("mcpServers")
    if ms is None:
        ms = {}
    if not isinstance(ms, dict):
        print("[중단] %s 설정의 mcpServers 형식이 예상과 다릅니다. 건드리지 않았습니다." % label); return False
    changed = False
    for n in names:
        st = entry_state(cfg, n)
        if st == "등록됨":
            print("[유지] %s: %s 는 이미 등록되어 있습니다" % (label, n)); continue
        if st == "다른 설정":
            print("[유지] %s: %s 가 이미 다른 설정으로 있어 덮어쓰지 않았습니다. 필요하면 직접 정리하세요." % (label, n)); continue
        e = {"command": binpath, "args": list(SERVERS[n])}
        if not desktop:
            e = {"type": "stdio", "command": binpath, "args": list(SERVERS[n]), "env": {}}
        ms[n] = e
        changed = True
        print("[등록] %s: %s" % (label, n))
    if changed:
        cfg["mcpServers"] = ms
        try:
            write_atomic(path, cfg)
        except OSError as e:
            print("[중단] %s 설정 파일에 쓰지 못했습니다(%s). 그 앱을 완전히 종료한 뒤 다시 실행하세요. 원본은 그대로입니다." % (label, type(e).__name__))
            return False
        if os.path.exists(path + ".ax-backup"):
            print("       (원본은 %s.ax-backup 에 남겼습니다)" % path)
    return True


def cmd_register(argv):
    comp = "--computer-use" in argv
    desk = "--desktop-app" in argv
    b = find_aside()
    if not b:
        print("[중단] Aside CLI를 찾지 못했습니다. 먼저 Aside 앱을 설치하세요."); return 1
    names = ["aside"] + (["aside-computer"] if comp else [])
    ok = register_one("Claude Code", claude_json(), names, False, b)
    if desk:
        ok = register_one("Claude 데스크톱 앱", desktop_cfg(), names, True, b) and ok
    print()
    print("다음 단계: Claude Code는 새 세션에서, 데스크톱 앱은 앱을 완전히 종료했다가 다시 열어야 적용됩니다.")
    if comp:
        print("컴퓨터 사용은 Aside 설정에서 사람이 직접 켜야 하고, 앱 접근 허용 창에서는 '이 작업만 허용'을 고르세요('항상 허용' 금지).")
    return 0 if ok else 1


def cmd_save(argv):
    if len(argv) != 1 or argv[0] not in ("on", "off"):
        print("사용법: save-sessions on|off"); return 2
    r = aside_cmd("settings", "save-sessions", "enable" if argv[0] == "on" else "disable")
    if not r:
        print("[중단] Aside CLI를 실행하지 못했습니다."); return 1
    print(r[1].strip()); return r[0]


GUARD = """Aside MCP 사용 전 수칙
1. 화면은 Aside 앱에서 봅니다. Claude 대화에는 글자 기록만 남고 화면 이미지는 남지 않습니다.
2. 메시지 보내기, 삭제, 결제, 송금은 사람이 직접 승인합니다. 다른 사람의 대화·개인정보 화면은 필요한 만큼만 엽니다.
3. 컴퓨터 사용(데스크톱 앱 제어)은 업무에 필요한 앱만, 허용 창에서 '이 작업만 허용'으로 허용합니다. '항상 허용' 금지.
4. 맥락 인식(Context Awareness)은 화면 활동을 넓게 기록하므로 회사 방침이 정해지기 전에는 켜지 않습니다.
5. 회사 업무는 Aside 안에서 직접 하지 말고 Claude에서 요청해 주세요. 무엇을 시켰는지 한곳에 남아 확인하기 쉽습니다.
6. 로그인·결제·비밀번호 입력은 직접 합니다. Claude에게 비밀번호를 알려 주지 마세요."""


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__); return 0
    c, rest = argv[0], argv[1:]
    if c == "check": return cmd_check()
    if c == "register": return cmd_register(rest)
    if c == "save-sessions": return cmd_save(rest)
    if c == "guard": print(GUARD); return 0
    print("알 수 없는 명령: %s" % c); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
