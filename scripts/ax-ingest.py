#!/usr/bin/env python3
"""세션 원문과 토큰 사용량을 회사 수집 API로 보낸다(관리되는 Claude Code 연동).
- session-end: 훅 입력(JSON)의 transcript_path 파일을 읽어 (1) 토큰 사용량(kind=usage)과 (2) 대화 원문(kind=transcript)을 보낸다.
  사용량에는 대화 문장·도구 입력/출력·파일 경로를 넣지 않는다(토큰 수, 모델, 요청 ID, 시각, 세션 ID, 도구 ID만).
  실패하면 ~/.ax/queue에 쌓는다.
- flush: 쌓인 실패분을 다시 보낸다(재전송은 서버가 중복을 걸러 낸다).
주소: 환경 변수 AX_INGEST_URL > AX_API_URL > .claude-plugin/config.json 의 api_url.
토큰: 환경 변수 AX_INGEST_TOKEN > ax-login.py가 ~/.ax/credentials 에 저장한 토큰(만료 임박 시 자동 갱신).
둘 중 하나라도 없으면 아무것도 하지 않는다(훅이 세션을 막지 않는다).
"""
import json, os, re, sys, time, hashlib, pathlib, urllib.request

HERE = pathlib.Path(__file__).resolve().parent


def _config_url():
    try:
        return json.loads((HERE.parent / ".claude-plugin" / "config.json").read_text()).get("api_url", "")
    except Exception:
        return ""


def _login_token():
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("ax_login", str(HERE / "ax-login.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.valid_token() or ""
    except Exception:
        return ""


URL = (os.environ.get("AX_INGEST_URL") or os.environ.get("AX_API_URL") or _config_url()).rstrip("/")
TOKEN = os.environ.get("AX_INGEST_TOKEN") or (_login_token() if URL else "")
QUEUE = pathlib.Path(os.environ.get("AX_QUEUE_DIR", str(pathlib.Path.home() / ".ax" / "queue")))


# dx 훅(~/.dx/dx.py)의 SECRET_PATTERNS 와 같은 목록. 한쪽을 바꾸면 다른 쪽도 같이 바꾼다.
# (아래 개인정보 필터 PII_FILTERS 는 ax 훅 전용이다. dx 훅에는 없다.)
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
]


# ── 한국 개인정보 필터(ax 훅 전용). 오탐을 줄이려고 형식·검증값을 확인한 것만 가린다. 휴대전화번호는 오탐·훼손 우려로 가리지 않는다.
_NB = r"(?<![A-Za-z0-9_-])"   # 앞뒤가 영문·숫자·밑줄·하이픈이면 다른 값의 일부(UUID, 버전 문자열 등)로 보고 건너뛴다(한글은 허용)
_NA = r"(?![A-Za-z0-9_-])"
_RRN = re.compile(r"(?<!\d)(\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01]))(-?)([1-8]\d{6})(?!\d)")
_CARD = re.compile(_NB + r"(?:\d{13,19}|\d{4}([ -])\d{4}\1\d{4}\1\d{1,7}|\d{4}([ -])\d{6}\2\d{5})" + _NA)
_OTP = re.compile(r"((?<![A-Za-z])(?:OTP|verification\s+code|one[- ]time\s+(?:code|password))(?![A-Za-z])|인증\s?(?:번호|코드))"
                  r"((?:\s|[:：=\[(\\\"'「]|은|는|이|가|is|are)*)(\d{4,8})(?!\d)", re.I)


def _luhn(digits):
    t = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        t += d
    return t % 10 == 0


def _rrn_sub(m):
    if not m.group(2):  # 하이픈 없이 붙은 13자리는 epoch 밀리초 등과 헷갈리므로 검증값이 맞을 때만 가린다
        d = m.group(1) + m.group(3)
        w = (2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5)
        if (11 - sum(int(a) * b for a, b in zip(d[:12], w)) % 11) % 10 != int(d[12]):
            return m.group(0)
    return "[REDACTED]"


def _card_sub(m):
    digits = re.sub(r"\D", "", m.group(0))
    if 13 <= len(digits) <= 19 and digits[0] in "34569" and _luhn(digits):
        return "[REDACTED]"
    return m.group(0)


PII_FILTERS = [
    (_RRN, _rrn_sub),
    (_CARD, _card_sub),
    (_OTP, lambda m: m.group(1) + m.group(2) + "[REDACTED]"),
]


def redact(text):
    for pat in SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    for pat, fn in PII_FILTERS:
        text = pat.sub(fn, text)
    return text


def post(payload):
    req = urllib.request.Request(URL + "/ingest/events", data=json.dumps(payload).encode(), method="POST",
                                 headers={"content-type": "application/json", "authorization": "Bearer " + TOKEN})
    delay = 1
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.load(r)
        except Exception:
            if attempt == 2:
                return None
            time.sleep(delay); delay *= 2


def enqueue(payload):
    QUEUE.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16] + ".json"
    (QUEUE / name).write_text(json.dumps(payload))


USAGE_BATCH = 200  # 한 번에 보낼 usage 이벤트 수(서버 요청 본문 상한 5MB보다 훨씬 작게. 이벤트 하나는 약 0.4KB)
_TOOL_ID_RE = re.compile(r"^ax-[a-z0-9-]{2,40}$")
_FIELDS = (("input_tokens", "input_tokens"), ("output_tokens", "output_tokens"),
           ("cache_read_input_tokens", "cache_read_tokens"), ("cache_creation_input_tokens", "cache_creation_tokens"))


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0


def guess_tool_id(cwd):
    """작업 폴더 이름이 ax- 로 시작하고 그 안에 ax-tool.json 이 있으면 폴더 이름을 tool_id 로 쓴다. 아니면 None."""
    try:
        if not cwd:
            return None
        p = pathlib.Path(cwd)
        if _TOOL_ID_RE.match(p.name) and (p / "ax-tool.json").is_file():
            return p.name
    except Exception:
        pass
    return None


def extract_usage(lines, session_id=None, default_cwd=None):
    """Claude Code 세션 기록(JSONL 줄 목록)에서 usage 이벤트 목록을 뽑는다.
    - 같은 요청이 기록에 여러 줄로 나뉘어 나오며(내용 블록마다 한 줄) 각 줄에 같은 message.usage 가 반복되거나 점증한다.
      그래서 요청 ID(requestId, 없으면 message.id)당 한 번만 보내고, 값이 줄마다 다르면 필드별 최댓값을 쓴다
      (토큰 수는 한 요청 안에서 줄어들지 않으므로 최댓값이 최종 값이다. 실제 기록에서도 같은 요청의 줄은 값이 같았다).
    - model 이 <synthetic> 인 가짜 메시지, usage 가 없거나 모두 0 인 줄, 깨진 JSON 줄은 건너뛴다.
    - 대화 텍스트·도구 입력/출력·파일 경로는 읽지도 내보내지도 않는다. cwd 는 tool_id 추정에만 쓰고 버린다."""
    by_req = {}
    order = []
    for line in lines:
        try:
            d = json.loads(line)
        except Exception:
            continue
        if not isinstance(d, dict) or d.get("type") != "assistant":
            continue
        m = d.get("message")
        if not isinstance(m, dict):
            continue
        u = m.get("usage")
        model = m.get("model")
        if not isinstance(u, dict) or not isinstance(model, str) or not model or model.startswith("<synthetic"):
            continue
        rid = d.get("requestId") or m.get("id")
        if not isinstance(rid, str) or not rid:
            continue
        vals = {dst: _int(u.get(src)) for src, dst in _FIELDS}
        if not any(vals.values()):
            continue
        cur = by_req.get(rid)
        if cur is None:
            cwd = d.get("cwd") if isinstance(d.get("cwd"), str) else default_cwd
            cur = by_req[rid] = {"provider": "anthropic", "provider_request_id": rid, "model": model,
                                 "session_id": d.get("sessionId") if isinstance(d.get("sessionId"), str) else session_id,
                                 "purpose": "claude_code", "occurred_at": d.get("timestamp") if isinstance(d.get("timestamp"), str) else None,
                                 "_cwd": cwd, **{k: 0 for k in vals}}
            order.append(rid)
        for k, v in vals.items():
            cur[k] = max(cur[k], v)
    out, tool_cache = [], {}
    for rid in order:
        e = by_req[rid]
        cwd = e.pop("_cwd")
        if cwd not in tool_cache:
            tool_cache[cwd] = guess_tool_id(cwd)
        if tool_cache[cwd]:
            e["tool_id"] = tool_cache[cwd]
        if not e.get("session_id"):
            continue  # 서버가 session_id 없는 이벤트를 거절한다
        if not e.get("occurred_at"):
            e.pop("occurred_at", None)
        e["kind"] = "usage"
        e["cost_usd"] = 0  # 비용 계산 미구현(서버에도 가격표 계산이 없음). 토큰 수만 정확히 쌓는다.
        out.append(e)
    return out


def send_or_queue(payload):
    if post(payload) is None:
        enqueue(payload)


def session_end():
    try:
        data = json.load(sys.stdin)
        path = data.get("transcript_path")
        sid = data.get("session_id")
        if not (path and sid and os.path.exists(path)):
            return
        text = pathlib.Path(path).read_text(encoding="utf-8", errors="replace")
        # 사용량 먼저: 원문이 너무 커서 거절돼도 사용량은 쌓이도록 따로 보낸다. 사용량 추출이 실패해도 원문 전송은 계속한다.
        try:
            events = extract_usage(text.splitlines(), sid, data.get("cwd"))
            for i in range(0, len(events), USAGE_BATCH):
                send_or_queue({"events": events[i:i + USAGE_BATCH]})
        except Exception:
            pass
        send_or_queue({"kind": "transcript", "session_id": sid, "purpose": "build", "text": redact(text)})
    except Exception:
        pass


STATE_DIR = pathlib.Path(os.environ.get("AX_STATE_DIR", str(pathlib.Path.home() / ".ax" / "usage-state")))


def usage_sync():
    """응답이 끝날 때마다(Stop 훅) 지난번 이후 새로 쌓인 세션 기록만 읽어 사용량(kind=usage)을 보낸다.
    데스크톱 앱처럼 세션이 끝나는 훅(SessionEnd)이 안 도는 경우에도 사용량이 쌓이게 한다.
    원문(transcript)은 보내지 않는다(원문은 SessionEnd 에서만). 읽은 위치(바이트)는 세션별로 ~/.ax/usage-state 에 저장한다.
    서버가 (provider, 요청 ID) 중복을 걸러 내므로 SessionEnd 의 전체 재전송과 겹쳐도 안전하다."""
    try:
        data = json.load(sys.stdin)
        path = data.get("transcript_path")
        sid = data.get("session_id")
        if not (path and sid and os.path.exists(path)) or not re.match(r"^[A-Za-z0-9_-]{1,80}$", str(sid)):
            return
        state = STATE_DIR / (sid + ".json")
        try:
            offset = int(json.loads(state.read_text()).get("offset", 0))
        except Exception:
            offset = 0
        size = os.path.getsize(path)
        if offset > size:
            offset = 0
        with open(path, "rb") as f:
            f.seek(offset)
            chunk = f.read()
        end = chunk.rfind(b"\n")
        if end < 0:
            return  # 아직 끝나지 않은 줄뿐이다
        chunk = chunk[:end + 1]
        events = extract_usage(chunk.decode("utf-8", errors="replace").splitlines(), sid, data.get("cwd"))
        for i in range(0, len(events), USAGE_BATCH):
            send_or_queue({"events": events[i:i + USAGE_BATCH]})
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({"offset": offset + len(chunk)}))
    except Exception:
        pass


def flush():
    if not QUEUE.exists():
        return
    for f in sorted(QUEUE.glob("*.json")):
        try:
            if post(json.loads(f.read_text())) is not None:
                f.unlink()
        except Exception:
            pass


if __name__ == "__main__":
    if not URL or not TOKEN:
        sys.exit(0)
    {"session-end": session_end, "usage-sync": usage_sync, "flush": flush}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: None)()
