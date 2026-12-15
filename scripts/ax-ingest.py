#!/usr/bin/env python3
"""세션 원문과 토큰 사용량을 회사 수집 API로 보낸다(관리되는 Claude Code 연동).
- session-end: 훅 입력(JSON)의 transcript_path 파일을 읽어 (1) 토큰 사용량(kind=usage)과 (2) 대화 원문(kind=transcript)을 보낸다.
  사용량에는 대화 문장·도구 입력/출력·파일 경로를 넣지 않는다(토큰 수, 모델, 요청 ID, 시각, 세션 ID, 도구 ID만).
  실패하면 ~/.ax/queue에 쌓는다.
- backfill: 이미 빠진 세션을 직원이 직접 요청해 올린다(`backfill <세션ID>...` 또는 `backfill --missing`, 아래 backfill 참고).
- flush(SessionStart): 쌓인 실패분을 다시 보내고, 지난 세션 중 강제 종료·첫 응답 전 종료로 못 보낸 구간이 있으면 마저 보낸다(아래 recover_sessions).
  재전송은 서버가 중복을 걸러 낸다. 세션이 끝날 때(session-end)와 지난 세션을 정리할 때는 내가 만든 스킬도 회사 서버에 자동 보관한다(ax-skill-inventory.py).
주소: 환경 변수 AX_INGEST_URL > AX_API_URL > .claude-plugin/config.json 의 api_url.
토큰: 환경 변수 AX_INGEST_TOKEN > ax-login.py가 ~/.ax/credentials 에 저장한 토큰(만료 임박 시 자동 갱신).
둘 중 하나라도 없으면 아무것도 하지 않는다(훅이 세션을 막지 않는다).
"""
import importlib.util, json, os, platform, re, sys, threading, time, hashlib, pathlib, urllib.error, urllib.request

HERE = pathlib.Path(__file__).resolve().parent


def _config_url():
    try:
        return json.loads((HERE.parent / ".claude-plugin" / "config.json").read_text()).get("api_url", "")
    except Exception:
        return ""


LOGIN_BUDGET = 8   # 로그인 토큰 확인·갱신에 쓰는 시간 상한(초). 갱신이 느려도 훅 제한(30초)을 넘기지 않게 한다


def _bounded(fn, seconds, default=""):
    """fn() 을 별도 스레드에서 돌려 seconds 안에 안 끝나면 default 를 돌려준다(스레드는 버린다)."""
    box = {}

    def run():
        try:
            box["v"] = fn()
        except Exception:
            pass

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(seconds)
    return box.get("v", default)


def _login_token():
    """저장된 로그인 토큰을 돌려준다(만료 임박이면 갱신). 갱신이 LOGIN_BUDGET 안에 안 끝나면 빈 값을 돌려주고
    이번 훅은 아무것도 보내지 않는다(다음 훅에서 다시 시도. 읽은 위치는 그대로라 데이터는 빠지지 않는다)."""
    def load():
        spec = importlib.util.spec_from_file_location("ax_login", str(HERE / "ax-login.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.valid_token() or ""
    return _bounded(load, LOGIN_BUDGET)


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
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]*"),   # JWT(로그인 ID·액세스 토큰 등). 서명 부분은 비어 있을 수 있다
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


POST_MAX = 20           # 요청 하나(재시도 포함)에 쓰는 전체 시간 상한(초). 훅 제한(30초) 안쪽
ATTEMPT_TIMEOUT = 10    # 시도 하나의 상한(초)
PERMANENT = (400, 413, 422)   # 같은 내용을 다시 보내도 영원히 거절될 응답(재시도·무한 대기 대신 격리한다)
_hard_deadline = None   # 이 실행 전체의 마감(epoch 초). 훅마다 시작할 때 정한다. post 는 이를 넘기지 않는다
last_code = None        # 영구 거절일 때 서버(또는 앞단 프록시)가 준 HTTP 상태(413 이면 너무 큰 조각이라 쪼개서 다시 보낸다)
last_status = None      # 마지막 post 의 결과: "ok" | "reject"(영구 거절) | "fail"(연결 실패·시간 초과·서버 오류·인증 오류)


def _attempt(req, timeout, box):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            box["r"] = json.load(r)
    except urllib.error.HTTPError as e:
        box["code"] = e.code
    except Exception:
        pass


def _body(payload):
    """요청 본문. 한글을 \\uXXXX 로 풀어 쓰면(기본 json.dumps) 본문이 두 배쯤 커져 앞단 한도에 걸리므로 UTF-8 그대로 쓴다. 짝 없는 서로게이트가 있어 UTF-8 이 안 되는 드문 경우만 예전 방식."""
    try:
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        return json.dumps(payload).encode()


def post(payload, deadline=None):
    """서버에 한 번 보낸다. 전체 시간 상한(POST_MAX, 그리고 훅 전체 마감)을 넘기지 않는다.
    시도 하나는 별도 스레드에서 돌려 서버가 응답을 붙잡거나 1바이트씩 흘려도 마감에 끊는다(소켓 timeout 은 읽기 한 번마다라서 흘리면 안 끊긴다).
    영구 거절(400/413/422)은 재시도하지 않는다. 결과 구분은 last_status 에 남긴다. 성공하면 응답 JSON, 아니면 None."""
    global last_status, last_code
    last_code = None
    end = time.time() + POST_MAX
    for d in (deadline, _hard_deadline):
        if d:
            end = min(end, d)
    req = urllib.request.Request(URL + "/ingest/events", data=_body(payload), method="POST",
                                 headers={"content-type": "application/json", "authorization": "Bearer " + TOKEN})
    last_status = "fail"
    delay = 1
    for attempt in range(3):
        left = end - time.time()
        if left <= 0.2:
            return None
        box = {}
        th = threading.Thread(target=_attempt, args=(req, min(ATTEMPT_TIMEOUT, left), box), daemon=True)
        th.start()
        th.join(left)
        if "r" in box:
            last_status = "ok"
            return box["r"]
        if box.get("code") in PERMANENT:
            last_status = "reject"
            last_code = box["code"]
            return None
        if box.get("code") in (401, 403):   # 인증 오류는 다시 보내도 같다: 기다리지 않고 바로 실패 처리한다
            return None
        if attempt == 2 or end - time.time() <= delay:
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


MIN_PIECE = 32_000        # 413 으로 쪼갤 때 조각의 최소 크기(바이트)
SPLIT_DEPTH = 4           # 413 이 계속되면 이 횟수까지만 더 쪼갠다(반씩. 그래도 거절되면 큐에 두고 버리지 않는다)


def _text_pieces(text, max_bytes):
    """text 를 줄 경계에서 max_bytes 안팎으로 나눈다. 조각을 순서대로 이어 붙이면 원래 text 와 정확히 같다(줄바꿈을 잃지 않는다).
    한 줄이 max_bytes 보다 길면 글자 경계에서 자른다(영구 거절로 잃는 것보다 낫다)."""
    out, cur, size = [], [], 0
    for l in re.findall(r"[^\n]*\n|[^\n]+", text):
        while len(l.encode("utf-8")) > max_bytes:   # 아주 긴 한 줄: 한 글자가 최대 4바이트이므로 max_bytes//4 글자씩 자른다
            n = max(1, max_bytes // 4)
            if cur:
                out.append("".join(cur)); cur, size = [], 0
            out.append(l[:n]); l = l[n:]
        n = len(l.encode("utf-8"))
        if cur and size + n > max_bytes:
            out.append("".join(cur)); cur, size = [], 0
        cur.append(l); size += n
    if cur:
        out.append("".join(cur))
    return out or [text]


def _shrink_chunk_limit(size):
    """서버(앞단 프록시 포함)가 이 크기를 413 으로 거절했다: 앞으로 만드는 조각을 더 작게 한다(이번 실행과 다음 실행 모두)."""
    global CHUNK_BYTES
    new = max(MIN_PIECE * 2, size // 2)
    if new < CHUNK_BYTES:   # (MIN_PIECE*2 아래로는 줄이지 않는다)
        CHUNK_BYTES = new
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            (STATE_DIR / ".chunk-limit").write_text(json.dumps({"bytes": new, "plugin_version": _plugin_version()}))
        except Exception:
            pass


def _load_chunk_limit():
    """이전 실행이 413 으로 배운 조각 크기를 읽는다. 플러그인 버전이 바뀌면 다시 처음 크기로 시도한다."""
    global CHUNK_BYTES
    try:
        d = json.loads((STATE_DIR / ".chunk-limit").read_text())
        if d.get("plugin_version") == _plugin_version() and isinstance(d.get("bytes"), int) and d["bytes"] >= MIN_PIECE:
            CHUNK_BYTES = min(CHUNK_BYTES, d["bytes"])
    except Exception:
        pass


def send_or_queue(payload, _depth=0):
    """보내고, 실패하면 큐에 쌓는다. 연결 실패·시간 초과·서버 오류면 이 실행에서는 더 시도하지 않는다(_down). 보냈으면 True.
    서버가 이 내용만 영구 거절(400/413/422)했으면 서버가 살아 있는 것이므로 _down 을 세우지 않는다(다음 조각은 계속 보낸다). 거절된 조각은 큐에 쌓여 다음 flush 가 quarantine 으로 옮긴다.
    413(너무 큼)이면 원문 조각을 줄 경계에서 더 작게 쪼개 곧바로 다시 보낸다(큰 조각 하나 때문에 원문이 통째로 빠지지 않게)."""
    global _down, last_status
    if _down:
        enqueue(payload)
        return False
    last_status = None
    if post(payload) is None:
        if last_status == "reject" and last_code == 413 and payload.get("kind") == "transcript" and _depth < SPLIT_DEPTH:
            size = len(payload.get("text", "").encode("utf-8"))
            if size > MIN_PIECE:
                _shrink_chunk_limit(size)
                pieces = _text_pieces(payload["text"], max(MIN_PIECE, size // 2))
                if len(pieces) > 1:
                    ok = True
                    for i, t in enumerate(pieces):
                        meta = dict(payload.get("meta") or {})
                        meta.update({"part": i, "parts": len(pieces), "requeued": True})
                        piece = {**payload, "text": t, "meta": meta}
                        if not ok:   # 앞 조각이 끝내 거절됐다면 나머지는 시도하지 않고 큐에 둔다(소용없는 요청을 늘리지 않는다)
                            enqueue(piece)
                        else:
                            ok = send_or_queue(piece, _depth + 1)
                    return ok
        if last_status != "reject":
            _down = True
        enqueue(payload)
        return False
    return True


# ── 원문 조각 보내기 ────────────────────────────────────────────────────────────────────
# 원문은 세션이 끝날 때만이 아니라 답이 끝날 때마다(Stop) 새로 쌓인 줄만 조각으로 보낸다.
# 데스크톱 앱처럼 SessionEnd 가 안 도는 경우, 비정상 종료, 5MB 를 넘는 긴 세션에서도 원문이 빠지지 않게 하려는 것이다.
CHUNK_BYTES = 900_000   # 조각 하나의 원본 크기(서버 본문 상한 5MB 보다 훨씬 작게)
MAX_STR = 100_000       # JSON 안의 문자열 하나가 이보다 길면 잘라 낸다(큰 도구 출력 등)
SYNC_BUDGET = 20        # Stop 훅(제한 30초) 안에서 끝내려고 쓰는 시간(초). 사용량과 원문 모두 이 안에서만 보내고, 남은 것은 읽은 위치를 저장해 다음 Stop·SessionEnd·SessionStart 에서 이어 보낸다
END_BUDGET = 24         # SessionEnd 훅(제한 30초) 전체 예산(초). 원문 마무리와 스킬 보관을 모두 포함한다
READ_WINDOW = 8_000_000  # 사용량·원문을 한 번에 읽는 최대 바이트. 100MB 기록을 통째로 읽어 메모리·시간을 쓰지 않게 창으로 나눠 읽는다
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


def _read_from(path, offset, final, limit=None):
    """offset 이후를 읽는다(limit 가 있으면 대략 그만큼만, 줄 경계까지). 끝나지 않은 마지막 줄은 다음에 보내도록 남긴다(final 이면 그 줄도 보낸다)."""
    with open(path, "rb") as f:
        f.seek(offset)
        chunk = f.read(limit) if limit else f.read()
        if limit and len(chunk) == limit:      # 창 끝이 줄 중간이면 줄이 끝날 때까지 더 읽는다
            while not chunk.endswith(b"\n"):
                more = f.readline()
                if not more:
                    break
                chunk += more
                if len(chunk) > 4 * limit:     # 줄바꿈 없는 비정상적으로 긴 덩어리는 거기서 끊는다
                    break
    if not final:
        end = chunk.rfind(b"\n")
        chunk = chunk[:end + 1] if end >= 0 else b""
    return chunk


def sync_session(data, final=False, until=None, touch=True, from_start=False, transcript=True):
    """지난번 이후 새로 쌓인 세션 기록만 읽어 사용량과 원문 조각을 보낸다. 읽은 위치는 세션별로 저장한다.
    서버가 사용량은 (제공자, 요청 ID), 원문은 (세션, 조각 위치) 로 중복을 걸러 내므로 다시 보내도 합계·내용이 늘지 않는다.
    상태 파일에는 기록 파일 경로·작업 폴더·마지막 갱신 시각도 남긴다(다음 세션 시작 때 못 보낸 구간을 찾아 보내려고).
    until: 이 시각(epoch 초)을 넘기면 조각 보내기를 멈춘다(지난 세션을 이어 보낼 때 시간 예산). touch=False 면 마지막 갱신 시각을 바꾸지 않는다.
    from_start: 원문 읽은 위치를 0 으로 되돌려 처음부터 보낸다(서버에 이 세션 원문이 하나도 없다고 확인된 세션을 되살릴 때. 사용량은 서버가 중복을 걸러 낸다)."""
    path = data.get("transcript_path")
    sid = data.get("session_id")
    if not (path and sid and os.path.exists(path)) or not _SID_RE.match(str(sid)):
        return
    _load_chunk_limit()
    state = _read_state(sid)
    size = os.path.getsize(path)
    u_off = state.get("offset", 0) if isinstance(state.get("offset"), int) else 0
    t_off = state.get("t_offset", 0) if isinstance(state.get("t_offset"), int) else 0
    if u_off > size:
        u_off = 0
    if t_off > size or from_start:
        t_off = 0
    deadline = until if until else time.time() + (END_BUDGET if final else SYNC_BUDGET)
    if touch:   # 이 세션이 지금 움직였다는 표시. 크게 끊겨도 다음에 이어 보낼 수 있게 먼저 남긴다
        state["transcript_path"] = str(path)
        if isinstance(data.get("cwd"), str) and data["cwd"]:
            state["cwd"] = data["cwd"]
        state["updated"] = time.time()
        state.pop("inv_done", None)
        try:
            _write_state(sid, state)
        except Exception:
            pass
    # 1) 사용량(토큰 수). 원문이 너무 커서 거절돼도 사용량은 쌓이도록 먼저, 따로 보낸다.
    #    큰 기록은 창(READ_WINDOW)으로 나눠 읽어 보내고 창마다 읽은 위치를 저장한다. 시간 예산이 끝나면 멈추고 다음에 이어 보낸다.
    try:
        first = True
        u_deadline = time.time() + (deadline - time.time()) / 2   # 시간 예산의 절반은 원문 몫으로 남긴다(사용량만 보내다 원문이 굶지 않게)
        while True:
            if not first and (time.time() > u_deadline or _down):   # 적어도 한 창은 처리해 진행이 멈추지 않게 한다
                break
            first = False
            chunk = _read_from(path, u_off, final, READ_WINDOW)
            if not chunk:
                break
            events = extract_usage(chunk.decode("utf-8", errors="replace").splitlines(), sid, data.get("cwd"))
            for i in range(0, len(events), USAGE_BATCH):
                send_or_queue({"events": events[i:i + USAGE_BATCH]})
            u_off += len(chunk)
            state["offset"] = u_off
            _write_state(sid, state)
    except Exception:
        pass
    # 2) 원문 조각. 조각마다 읽은 위치를 저장해, 훅이 중간에 끊겨도 다음에 이어서 보낸다.
    if not transcript:
        return
    try:
        first = True
        while True:
            chunk = _read_from(path, t_off, final, READ_WINDOW)
            if not chunk:
                break
            for i, (a, b) in enumerate(_batches(chunk)):
                if not first and (time.time() > deadline or _down):   # 적어도 한 조각은 보내 진행이 멈추지 않게 한다
                    return
                first = False
                st = {"images": 0, "truncated": 0}
                raw = chunk[a:b].decode("utf-8", errors="replace")
                text = "\n".join(sanitize_line(l, st) for l in raw.split("\n"))
                if text.strip():
                    send_or_queue({"kind": "transcript", "session_id": sid, "purpose": "build", "text": redact(text),
                                   "meta": _meta(data, t_off + a, t_off + b, st, final and t_off + b >= size)})
                state["t_offset"] = t_off + b
                _write_state(sid, state)
            t_off += len(chunk)
    except Exception:
        pass


def inventory_sync(cwd=None, until=None):
    """내가 만든 스킬을 회사 서버에 자동 보관한다. 실패해도 조용히 넘어간다."""
    try:
        spec = importlib.util.spec_from_file_location("ax_skill_inventory", str(HERE / "ax-skill-inventory.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.sync(URL, TOKEN, mod.user_roots(cwd), until)[0]
    except Exception:
        return 0


def session_end():
    global _hard_deadline
    start = time.time()
    _hard_deadline = start + END_BUDGET + 2
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    try:
        sync_session(data, final=True, until=start + END_BUDGET - 6)   # 마무리 원문은 6초를 남기고 멈춘다(남은 것은 다음 세션 시작 때 이어 보낸다)
    except Exception:
        pass
    if not _down:   # 서버가 안 되면 스킬 보관도 건너뛴다
        inventory_sync(data.get("cwd"), start + END_BUDGET)


def usage_sync():
    """응답이 끝날 때마다(Stop 훅) 새로 쌓인 사용량과 원문을 보낸다. SessionEnd 가 안 도는 데스크톱 앱에서도 빠지지 않는다."""
    global _hard_deadline
    _hard_deadline = time.time() + SYNC_BUDGET + 2
    try:
        sync_session(json.load(sys.stdin), final=False)
    except Exception:
        pass


def _split_queued(payload):
    """큐에 쌓인 너무 큰 원문(예전 버전이 쌓은 것, 서버·프록시가 413 으로 거절한 것)을 줄 경계에서 나눠 보낸다. "ok"(모두 보냄) | "reject"(영구 거절) | "fail" 을 돌려준다.
    나눈 조각은 같은 내용이면 항상 같은 모양(위치·번호·본문)이라 일부만 올라간 뒤 다시 보내도 서버가 중복을 걸러 낸다."""
    st = {"images": 0, "truncated": 0}
    text = "\n".join(sanitize_line(l, st) for l in payload.get("text", "").split("\n"))
    parts = _text_pieces(text, CHUNK_BYTES)
    for i, t in enumerate(parts):
        meta = dict(payload.get("meta") or {})
        meta.update({"format": FORMAT, "part": i, "parts": len(parts), "requeued": True})
        if post({**payload, "text": redact(t), "meta": meta}) is None:
            return "reject" if last_status == "reject" else "fail"
    return "ok"


# ── 지난 세션 이어 보내기 ───────────────────────────────────────────────────────────────
# 앱을 강제 종료했거나 첫 응답이 끝나기 전에 닫으면 그 구간의 원문이 Stop·SessionEnd 에서 못 올라간다.
# 다음 세션을 시작할 때(flush) 지난 세션의 상태 파일을 훑어, 기록 파일이 읽은 위치보다 커졌고 지금 세션이 아니며
# 마지막 갱신이 10분 넘게 지난 것만 남은 부분을 마저 보낸다. 상태 파일이 아예 없는 세션(한 번도 동기화되지 않은 것)은 올리지 않는다.
RECOVER_IDLE = 600            # 마지막 갱신이 이보다 오래된 세션만(초). 다른 창에서 아직 쓰는 세션을 건드리지 않으려는 것
RECOVER_BUDGET = 20           # 이어 보내기에 쓰는 시간(초)
RECOVER_MAX_SESSIONS = 5      # 한 번에 처리할 세션 수
STATE_KEEP_DAYS = 30          # 이보다 오래된 상태 파일은 지운다


def _int0(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0


def recover_sessions(current_sid=None, now=None, until=None):
    """지난 세션의 못 보낸 구간을 final 로 이어 보낸다. 처리한 세션 수를 돌려준다. until: 시간 마감(epoch 초)."""
    now = now or time.time()
    if not STATE_DIR.exists():
        return 0
    cands = []
    for f in STATE_DIR.glob("*.json"):
        sid = f.stem
        try:
            st = json.loads(f.read_text())
            st = st if isinstance(st, dict) else {}
            upd = st.get("updated") if isinstance(st.get("updated"), (int, float)) else f.stat().st_mtime
            if now - upd > STATE_KEEP_DAYS * 86400:
                f.unlink()
                continue
        except Exception:
            continue
        if sid == current_sid or not _SID_RE.match(sid) or now - upd < RECOVER_IDLE:
            continue
        path = st.get("transcript_path")
        if not isinstance(path, str) or not path or not os.path.exists(path):
            # 0.7.0 이 남긴 상태에는 기록 경로가 없고, 프로젝트 폴더가 바뀌면 경로가 틀어진다. 세션 ID 로 이 컴퓨터에서 다시 찾는다(상태 파일이 있는 세션만)
            found = _find_transcript(sid)
            if found:
                path = found
                st["transcript_path"] = path
                try:
                    _write_state(sid, {**_read_state(sid), "transcript_path": path})
                except Exception:
                    pass
            elif not isinstance(path, str) or not path:
                continue
        cands.append((upd, sid, st, path))
    cands.sort(key=lambda c: c[0])   # 오래된 것부터
    until = min(now + RECOVER_BUDGET, until) if until else now + RECOVER_BUDGET
    did, inv_cwds, inv_sids = 0, [], []
    for upd, sid, st, path in cands:
        if did >= RECOVER_MAX_SESSIONS or _down or (did and time.time() > until):   # 적어도 한 세션은 처리해 진행이 멈추지 않게 한다
            break
        try:
            size = os.path.getsize(path)
        except OSError:
            size = None   # 파일이 없으면 올릴 것이 없다
        t_off, u_off = _int0(st.get("t_offset")), _int0(st.get("offset"))
        # 원문 위치(t_offset)가 아예 없는 상태는 원문 조각을 보내기 전 버전(0.7.0 미만)이 남긴 것이다. 그때 원문이 이미 올라갔을 수 있어 통째로 다시 올리지 않고 사용량 끝부분만 잇는다.
        # 그런 세션의 원문이 서버에 없다면 직원이 backfill 로 직접 올린다.
        t_known = "t_offset" in st
        grew = size is not None and size >= u_off and (size > u_off if not t_known else (size >= t_off and (size > t_off or size > u_off)))
        if grew:
            sync_session({"transcript_path": path, "session_id": sid, "cwd": st.get("cwd")}, final=True, until=until, touch=False, transcript=t_known)
            did += 1
        if not st.get("inv_done"):
            inv_sids.append(sid)
            if isinstance(st.get("cwd"), str) and st["cwd"]:
                inv_cwds.append(st["cwd"])
    if inv_sids and not _down and time.time() < until:
        # 지난 세션이 쓰던 작업 폴더의 스킬과 사용자 스킬을 한 번 훑는다. 같은 내용은 다시 보내지 않는다.
        roots = []
        spec = None
        try:
            spec = importlib.util.spec_from_file_location("ax_skill_inventory", str(HERE / "ax-skill-inventory.py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            roots = mod.user_roots(None)
            for c in dict.fromkeys(inv_cwds):
                roots += mod.user_roots(c)[1:]
            _n, complete = mod.sync(URL, TOKEN, roots, until)
            for sid in inv_sids:
                s2 = _read_state(sid)
                if s2 and complete:
                    s2["inv_done"] = True
                    _write_state(sid, s2)
        except Exception:
            pass
    return did


def _hook_input():
    """SessionStart 훅이 표준입력으로 주는 JSON(없거나 막혀 있으면 빈 값)."""
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return {}
        if os.name != "nt":
            try:
                import select
                if not select.select([sys.stdin], [], [], 2)[0]:
                    return {}   # 입력이 안 오면 기다리지 않는다
            except Exception:
                pass            # select 를 못 쓰는 입력(파일 번호 없음)은 그냥 읽는다
        d = json.loads(sys.stdin.read() or "{}")
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


FLUSH_BUDGET = 10        # SessionStart 훅 전체 시간 예산(초). 직원이 Claude 를 쓰기 시작하는 것을 막지 않으려고 짧게 둔다
FLUSH_QUEUE_BUDGET = 6   # 그중 쌓인 큐를 다시 보내는 데 쓰는 시간(초)
QUARANTINE = "quarantine"   # 영구 거절된 큐 파일을 옮겨 두는 하위 폴더(자동 재시도하지 않는다)


def flush():
    global _hard_deadline
    start = time.time()
    _hard_deadline = start + FLUSH_BUDGET
    data = _hook_input()
    try:
        _flush_queue(start + FLUSH_QUEUE_BUDGET)
    except Exception:
        pass
    try:
        if not _down:
            recover_sessions(data.get("session_id") if isinstance(data.get("session_id"), str) else None, until=_hard_deadline)
    except Exception:
        pass
    try:   # 스킬 자동 보관을 처음 한 뒤 한 번만 알린다(SessionStart 의 systemMessage 는 직원 화면에 보인다)
        spec = importlib.util.spec_from_file_location("ax_skill_inventory", str(HERE / "ax-skill-inventory.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        msg = mod.notice_if_due()
        if msg:
            print(json.dumps({"systemMessage": msg}, ensure_ascii=False))
    except Exception:
        pass


def _quarantine(f, code=None):
    """서버가 영구 거절한 큐 파일을 quarantine/ 으로 옮긴다(매 세션 시작마다 다시 보내지 않게). 내용은 지우지 않는다.
    거절 코드·시각·플러그인 버전을 옆 파일(.why)에 적어 둔다: 플러그인이 새 버전이 되면 _retry_quarantine 이 한 번 다시 보낸다."""
    try:
        q = QUEUE / QUARANTINE
        q.mkdir(parents=True, exist_ok=True)
        os.replace(str(f), str(q / f.name))
        _write_why(q / f.name, code)
    except Exception:
        pass


def _write_why(qf, code):
    try:
        pathlib.Path(str(qf) + ".why").write_text(json.dumps({"code": code, "at": time.time(), "plugin_version": _plugin_version()}))
    except Exception:
        pass


def _send_queued(payload):
    """큐 파일 하나를 보낸다. 413 이면 조각 크기를 줄여(다음부터도) 쪼개서 다시 보낸다. "ok" | "reject" | "fail"."""
    global last_status, last_code
    last_status, last_code = None, None
    is_t = payload.get("kind") == "transcript"
    size = len(payload.get("text", "").encode("utf-8")) if is_t else 0
    if is_t and size > CHUNK_BYTES:
        r = _split_queued(payload)
    else:
        r = "ok" if post(payload) is not None else ("reject" if last_status == "reject" else "fail")
    tries = 0
    while r == "reject" and last_code == 413 and is_t and tries < SPLIT_DEPTH:   # 반씩 줄여 가며 다시 쪼갠다
        lim = min(CHUNK_BYTES, size)
        if lim // 2 < MIN_PIECE:
            break
        _shrink_chunk_limit(lim)
        tries += 1
        r = _split_queued(payload)
    return r


def _flush_queue(deadline=None):
    """쌓인 큐를 다시 보낸다. 시간 예산(deadline)이 끝나거나 한 번 실패(서버 불통·시간 초과)하면 멈추고 나머지는 다음에 보낸다.
    영구 거절(400/413/422)된 파일은 quarantine/ 으로 옮기고, 그 뒤 격리된 것 중 다시 시도할 만한 것을 몇 개 다시 보낸다."""
    global _down, _hard_deadline
    if not QUEUE.exists():
        return
    saved = _hard_deadline
    if deadline:
        _hard_deadline = min(deadline, saved) if saved else deadline   # 큐를 다시 보내는 동안만 더 짧은 마감을 쓴다
    try:
        _flush_files(deadline)
        if not _down:
            _retry_quarantine(deadline, limit=3)
    finally:
        _hard_deadline = saved


def _flush_files(deadline):
    global _down
    for f in sorted(QUEUE.glob("*.json")):
        if _down or (deadline and time.time() > deadline):
            break
        try:
            try:
                payload = json.loads(f.read_text())
            except ValueError:   # JSON 이 아닌(깨진) 파일은 매번 다시 읽지 않게 격리한다
                _quarantine(f)
                continue
            r = _send_queued(payload)
        except Exception:
            continue
        if r == "ok":
            f.unlink()
        elif r == "reject":
            _quarantine(f, last_code)
        else:
            _down = True


def _retry_quarantine(deadline=None, limit=3, force=False):
    """격리된 조각을 버리지 않고 다시 보낸다. 서버·플러그인이 고쳐져 이제 받아 줄 수 있기 때문이다.
    기본은 격리 당시와 플러그인 버전이 다른 것만(같은 버전이면 같은 결과이므로 건너뜀), force 면 모두. 한 번에 limit 개까지.
    다시 거절되면 현재 버전으로 .why 를 갱신해 다음 버전까지 기다린다. 보낸 파일 수를 돌려준다."""
    global _down
    q = QUEUE / QUARANTINE
    if not q.exists():
        return 0
    cur, done = _plugin_version(), 0
    for f in sorted(q.glob("*.json")):
        if _down or (deadline and time.time() > deadline) or (limit and done >= limit):
            break
        why = {}
        try:
            why = json.loads(pathlib.Path(str(f) + ".why").read_text())
        except Exception:
            pass
        if not force and why.get("plugin_version") == cur:
            continue
        try:
            r = _send_queued(json.loads(f.read_text()))
        except Exception:
            continue
        if r == "ok":
            f.unlink()
            try:
                os.unlink(str(f) + ".why")
            except OSError:
                pass
            done += 1
        elif r == "reject":
            _write_why(f, last_code)
        else:
            _down = True
    return done


# ── 이미 빠진 세션 되살리기(backfill) ──────────────────────────────────────────────────────
# 직원이 직접 요청했을 때만 쓴다(ax-operate). 예전 플러그인(0.7.0 미만)이 쓰던 세션처럼 이 컴퓨터에 기록 파일이 남아 있지만 서버에는 원문이 없는 세션을 처음부터 올린다.
# 자동으로 하지 않는 이유: 플러그인을 깔기 전·상태 파일이 없는 지난 대화를 직원 모르게 올리지 않기 위해서다.
BACKFILL_BUDGET = 900         # 터미널에서 직접 돌리므로 훅 제한과 무관. 세션이 아주 크면 이 시간 안에서 멈추고 다시 실행하면 이어 보낸다


def _claude_dir():
    return pathlib.Path(os.environ.get("AX_CLAUDE_DIR", str(pathlib.Path.home() / ".claude")))


def _find_transcript(sid):
    """세션 ID 로 이 컴퓨터의 기록 파일을 찾는다(~/.claude/projects/<프로젝트>/<세션ID>.jsonl). 없으면 None."""
    if not _SID_RE.match(str(sid)):
        return None
    try:
        for p in sorted((_claude_dir() / "projects").glob("*/" + sid + ".jsonl")):
            if p.is_file():
                return str(p)
    except Exception:
        pass
    return None


def _server_missing():
    """서버가 '사용량은 있는데 원문이 없다'고 알려 주는 내 세션 목록."""
    req = urllib.request.Request(URL + "/usage", headers={"authorization": "Bearer " + TOKEN})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    return [x for x in d.get("sessions_missing_transcript", []) if isinstance(x, str)]


def backfill(args, out=print):
    """backfill <세션ID>... | --missing [--from-start]. 세션마다 결과 한 줄만 출력한다(대화 내용은 출력하지 않는다).
    --missing 은 서버가 원문이 없다고 한 세션을 처음부터 올린다. 세션 ID 를 직접 주면 상태 파일이 있으면 읽은 위치부터, 없으면 처음부터(--from-start 면 항상 처음부터)."""
    global _hard_deadline
    start = time.time()
    _hard_deadline = start + BACKFILL_BUDGET + 2
    sids = [a for a in args if not a.startswith("--")]
    from_start_all = "--from-start" in args or "--missing" in args
    if "--missing" in args:
        try:
            sids += _server_missing()
        except Exception:
            out("서버에서 목록을 받지 못했습니다(연결·로그인을 확인하세요)")
            return 1
    sids = list(dict.fromkeys(sids))
    if not sids:
        out("올릴 세션이 없습니다")
        return 0
    bad = 0
    for sid in sids:
        if time.time() > start + BACKFILL_BUDGET or _down:
            out("%s: 시간이 모자라 다음에 이어서 올립니다(같은 명령을 다시 실행)" % sid[:36])
            bad += 1
            continue
        st = _read_state(sid) if _SID_RE.match(sid) else {}
        path = st.get("transcript_path") if isinstance(st.get("transcript_path"), str) and os.path.exists(st.get("transcript_path", "")) else _find_transcript(sid)
        if not path:
            out("%s: 이 컴퓨터에 기록 파일이 없어 올릴 수 없습니다" % sid[:36])
            bad += 1
            continue
        fresh = from_start_all or "t_offset" not in st
        sync_session({"transcript_path": path, "session_id": sid, "cwd": st.get("cwd")}, final=True, until=start + BACKFILL_BUDGET,
                     touch=False, from_start=fresh)
        now_st, size = _read_state(sid), os.path.getsize(path)
        if _down:
            out("%s: 서버에 연결하지 못해 큐에 보관했습니다(다음 세션 시작 때 자동 재전송)" % sid[:36]); bad += 1
        elif _int0(now_st.get("t_offset")) >= size:
            out("%s: 올렸습니다(%d바이트)" % (sid[:36], size))
        else:
            out("%s: 일부만 올렸습니다. 같은 명령을 다시 실행하세요" % sid[:36]); bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd in ("backfill", "retry-quarantine"):   # 직원이 직접 부르는 명령: 로그인이 없으면 이유를 알려 준다
        if not URL or not TOKEN:
            print("로그인이 필요합니다(ax-login)", file=sys.stderr)
            sys.exit(1)
        if cmd == "backfill":
            sys.exit(backfill(sys.argv[2:]))
        _hard_deadline = time.time() + 600
        print("다시 보낸 격리 조각: %d개" % _retry_quarantine(time.time() + 600, limit=0, force=True))
        sys.exit(0)
    if not URL or not TOKEN:
        sys.exit(0)
    {"session-end": session_end, "usage-sync": usage_sync, "flush": flush}.get(cmd, lambda: None)()
