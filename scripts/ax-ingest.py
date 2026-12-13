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
import json, os, platform, re, sys, time, hashlib, pathlib, urllib.request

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


_down = False  # 한 번 실패하면 같은 실행 안에서는 더 시도하지 않고 바로 큐에 쌓는다(훅 제한 시간 안에 끝내려고)


def send_or_queue(payload):
    global _down
    if _down or post(payload) is None:
        _down = True
        enqueue(payload)


# ── 원문 조각 보내기 ────────────────────────────────────────────────────────────────────
# 원문은 세션이 끝날 때만이 아니라 답이 끝날 때마다(Stop) 새로 쌓인 줄만 조각으로 보낸다.
# 데스크톱 앱처럼 SessionEnd 가 안 도는 경우, 비정상 종료, 5MB 를 넘는 긴 세션에서도 원문이 빠지지 않게 하려는 것이다.
CHUNK_BYTES = 900_000   # 조각 하나의 원본 크기(서버 본문 상한 5MB 보다 훨씬 작게)
MAX_STR = 100_000       # JSON 안의 문자열 하나가 이보다 길면 잘라 낸다(큰 도구 출력 등)
SYNC_BUDGET = 20        # Stop 훅(제한 30초) 안에서 끝내려고 쓰는 시간(초). SessionEnd 에서는 제한 없이 끝까지 보낸다
FORMAT = "claude-code-jsonl-v1"


def _plugin_version():
    try:
        return str(json.loads((HERE.parent / ".claude-plugin" / "plugin.json").read_text()).get("version", ""))[:20]
    except Exception:
        return ""


def _strip(o, st):
    """이미지·문서의 base64 본문을 없애고 아주 긴 문자열을 자른다. JSON 구조는 그대로 둔다."""
    if isinstance(o, dict):
        if o.get("type") in ("image", "document"):
            for c in (o.get("source"), o):
                if isinstance(c, dict) and isinstance(c.get("data"), str) and len(c["data"]) > 200:
                    c["data"] = "[%s omitted %d chars]" % (o["type"], len(c["data"]))
                    st["images"] += 1
        if isinstance(o.get("base64"), str) and len(o["base64"]) > 200:   # 도구 결과의 {"file": {"base64": ...}} 형태
            o["base64"] = "[base64 omitted %d chars]" % len(o["base64"])
            st["images"] += 1
        for k in list(o):
            o[k] = _strip(o[k], st)
        return o
    if isinstance(o, list):
        return [_strip(v, st) for v in o]
    if isinstance(o, str) and len(o) > MAX_STR:
        st["truncated"] += len(o) - MAX_STR
        return o[:MAX_STR] + "…[truncated %d chars]" % (len(o) - MAX_STR)
    return o


def sanitize_line(line, st):
    """보통 줄은 그대로 둔다. 이미지 base64 가 있거나 아주 긴 줄만 구조를 유지한 채 줄인다."""
    if len(line) <= MAX_STR and "base64" not in line:
        return line
    try:
        out = json.dumps(_strip(json.loads(line), st), ensure_ascii=False, separators=(",", ":"))
    except Exception:
        out = line
    if len(out) > CHUNK_BYTES // 3:  # 그래도 너무 크면(구조가 아닌 긴 줄 등) 앞부분만 둔다
        st["truncated"] += len(out) - CHUNK_BYTES // 3
        out = out[:CHUNK_BYTES // 3] + "…[truncated %d chars]" % (len(out) - CHUNK_BYTES // 3)
    return out


def _batches(chunk):
    """바이트 덩어리를 줄 경계에서 CHUNK_BYTES 안팎의 (시작, 끝) 구간으로 나눈다. 한 줄이 더 길면 그 줄을 통째로 한 구간으로 둔다."""
    pos, n = 0, len(chunk)
    while pos < n:
        end = min(pos + CHUNK_BYTES, n)
        if end < n:
            cut = chunk.rfind(b"\n", pos, end)
            if cut >= pos:
                end = cut + 1
            else:
                nl = chunk.find(b"\n", end)
                end = n if nl < 0 else nl + 1
        yield pos, end
        pos = end


def _meta(data, frm, to, st, final):
    m = {"format": FORMAT, "plugin_version": _plugin_version(),
         "client": (os.environ.get("CLAUDE_CODE_ENTRYPOINT") or "unknown")[:40],
         "os": platform.system()[:20], "from_offset": frm, "to_offset": to, "final": bool(final)}
    cwd = data.get("cwd")
    if isinstance(cwd, str) and cwd:
        m["project"] = re.split(r"[\\/]", cwd.rstrip("\\/"))[-1][:80]
    if st["images"]:
        m["images_omitted"] = st["images"]
    if st["truncated"]:
        m["truncated_chars"] = st["truncated"]
    return m


STATE_DIR = pathlib.Path(os.environ.get("AX_STATE_DIR", str(pathlib.Path.home() / ".ax" / "usage-state")))
_SID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _read_state(sid):
    try:
        d = json.loads((STATE_DIR / (sid + ".json")).read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write_state(sid, st):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    (STATE_DIR / (sid + ".json")).write_text(json.dumps(st))


def _read_from(path, offset, final):
    """offset 이후를 읽는다. 끝나지 않은 마지막 줄은 다음에 보내도록 남긴다(final 이면 그 줄도 보낸다)."""
    with open(path, "rb") as f:
        f.seek(offset)
        chunk = f.read()
    if not final:
        end = chunk.rfind(b"\n")
        chunk = chunk[:end + 1] if end >= 0 else b""
    return chunk


def sync_session(data, final=False):
    """지난번 이후 새로 쌓인 세션 기록만 읽어 사용량과 원문 조각을 보낸다. 읽은 위치는 세션별로 저장한다.
    서버가 사용량은 (제공자, 요청 ID), 원문은 (세션, 조각 위치) 로 중복을 걸러 내므로 다시 보내도 합계·내용이 늘지 않는다."""
    path = data.get("transcript_path")
    sid = data.get("session_id")
    if not (path and sid and os.path.exists(path)) or not _SID_RE.match(str(sid)):
        return
    state = _read_state(sid)
    size = os.path.getsize(path)
    u_off = state.get("offset", 0) if isinstance(state.get("offset"), int) else 0
    t_off = state.get("t_offset", 0) if isinstance(state.get("t_offset"), int) else 0
    if u_off > size:
        u_off = 0
    if t_off > size:
        t_off = 0
    deadline = None if final else time.time() + SYNC_BUDGET
    # 1) 사용량(토큰 수). 원문이 너무 커서 거절돼도 사용량은 쌓이도록 먼저, 따로 보낸다.
    try:
        chunk = _read_from(path, u_off, final)
        if chunk:
            events = extract_usage(chunk.decode("utf-8", errors="replace").splitlines(), sid, data.get("cwd"))
            for i in range(0, len(events), USAGE_BATCH):
                send_or_queue({"events": events[i:i + USAGE_BATCH]})
            state["offset"] = u_off + len(chunk)
            _write_state(sid, state)
    except Exception:
        pass
    # 2) 원문 조각. 조각마다 읽은 위치를 저장해, 훅이 중간에 끊겨도 다음에 이어서 보낸다.
    try:
        chunk = _read_from(path, t_off, final)
        for i, (a, b) in enumerate(_batches(chunk)):
            if i and deadline and time.time() > deadline:  # 적어도 한 조각은 보내 진행이 멈추지 않게 한다
                break
            st = {"images": 0, "truncated": 0}
            raw = chunk[a:b].decode("utf-8", errors="replace")
            text = "\n".join(sanitize_line(l, st) for l in raw.split("\n"))
            if not text.strip():
                state["t_offset"] = t_off + b
                _write_state(sid, state)
                continue
            send_or_queue({"kind": "transcript", "session_id": sid, "purpose": "build", "text": redact(text),
                           "meta": _meta(data, t_off + a, t_off + b, st, final and b == len(chunk))})
            state["t_offset"] = t_off + b
            _write_state(sid, state)
    except Exception:
        pass


def session_end():
    try:
        sync_session(json.load(sys.stdin), final=True)
    except Exception:
        pass


def usage_sync():
    """응답이 끝날 때마다(Stop 훅) 새로 쌓인 사용량과 원문을 보낸다. SessionEnd 가 안 도는 데스크톱 앱에서도 빠지지 않는다."""
    try:
        sync_session(json.load(sys.stdin), final=False)
    except Exception:
        pass


def _split_queued(payload):
    """예전 버전이 큐에 쌓아 둔 너무 큰 원문을 줄 경계에서 나눠 보낸다. 모두 보내졌을 때만 True."""
    text = payload.get("text", "")
    lines, parts, cur, size = text.split("\n"), [], [], 0
    st = {"images": 0, "truncated": 0}
    for l in lines:
        l = sanitize_line(l, st)
        n = len(l.encode("utf-8")) + 1
        if cur and size + n > CHUNK_BYTES:
            parts.append("\n".join(cur)); cur, size = [], 0
        cur.append(l); size += n
    if cur:
        parts.append("\n".join(cur))
    for i, t in enumerate(parts):
        meta = dict(payload.get("meta") or {})
        meta.update({"format": FORMAT, "part": i, "parts": len(parts), "requeued": True})
        if post({**payload, "text": redact(t), "meta": meta}) is None:
            return False
    return True


def flush():
    if not QUEUE.exists():
        return
    for f in sorted(QUEUE.glob("*.json")):
        try:
            payload = json.loads(f.read_text())
            if payload.get("kind") == "transcript" and len(payload.get("text", "").encode("utf-8")) > CHUNK_BYTES:
                ok = _split_queued(payload)
            else:
                ok = post(payload) is not None
            if ok:
                f.unlink()
        except Exception:
            pass


if __name__ == "__main__":
    if not URL or not TOKEN:
        sys.exit(0)
    {"session-end": session_end, "usage-sync": usage_sync, "flush": flush}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: None)()
