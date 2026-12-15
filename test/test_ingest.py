"""ax-ingest.py 의 사용량 추출 단위 시험(합성 데이터만, 서버 연결 없음)."""
import hashlib, importlib.util, json, os, pathlib, sys, tempfile, time, unittest

os.environ["AX_INGEST_URL"] = "http://127.0.0.1:9"   # 연결하지 않는다(주소·토큰만 채워 로그인 조회를 건너뜀)
os.environ["AX_INGEST_TOKEN"] = "unit-test"
os.environ["AX_STATE_DIR"] = tempfile.mkdtemp()   # 시험이 진짜 ~/.ax 를 건드리지 않게 한다
os.environ["AX_QUEUE_DIR"] = tempfile.mkdtemp()
os.environ["AX_HOME"] = tempfile.mkdtemp()         # 스킬 자동 보관의 기록·안내 파일 위치
os.environ["AX_CLAUDE_DIR"] = tempfile.mkdtemp()   # 진짜 ~/.claude/skills 를 읽지 않게 한다
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ax_ingest", str(HERE.parent / "scripts" / "ax-ingest.py"))
ing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ing)

REAL_POST = ing.post   # 다른 시험이 ing.post 를 가짜로 바꾸므로 진짜를 따로 쥐어 둔다
SECRET = "비밀대화문장-ZEBRA-9981"
SID = "sess-1"


def asst(rid, model="claude-test-a", usage=None, mid=None, cwd="/work/x", ts="2026-12-01T00:00:00.000Z", sid=SID, content=None):
    m = {"id": mid or "msg_" + str(rid), "model": model, "role": "assistant",
         "content": content or [{"type": "text", "text": SECRET}]}
    if usage is not None:
        m["usage"] = usage
    d = {"type": "assistant", "message": m, "sessionId": sid, "cwd": cwd, "timestamp": ts}
    if rid:
        d["requestId"] = rid
    return json.dumps(d, ensure_ascii=False)


def U(i, o, cr=0, cc=0):
    return {"input_tokens": i, "output_tokens": o, "cache_read_input_tokens": cr, "cache_creation_input_tokens": cc}


class T(unittest.TestCase):
    def setUp(self):
        ing._down = False
        os.environ["AX_HOME"], os.environ["AX_CLAUDE_DIR"] = tempfile.mkdtemp(), tempfile.mkdtemp()
        ing.STATE_DIR = pathlib.Path(tempfile.mkdtemp())
        ing.CHUNK_BYTES = 900_000

    def test_normal(self):
        ev = ing.extract_usage([asst("r1", usage=U(10, 20, 30, 40))])
        self.assertEqual(len(ev), 1)
        e = ev[0]
        self.assertEqual((e["kind"], e["provider"], e["provider_request_id"], e["session_id"], e["purpose"], e["model"]),
                         ("usage", "anthropic", "r1", SID, "claude_code", "claude-test-a"))
        self.assertEqual((e["input_tokens"], e["output_tokens"], e["cache_read_tokens"], e["cache_creation_tokens"]), (10, 20, 30, 40))
        self.assertEqual(e["occurred_at"], "2026-12-01T00:00:00.000Z")
        self.assertEqual(e["cost_usd"], 0)

    def test_duplicate_lines_same_request(self):
        ev = ing.extract_usage([asst("r1", usage=U(2, 430, 46376, 37004))] * 4)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["output_tokens"], 430)

    def test_incrementing_usage_takes_max(self):
        ev = ing.extract_usage([asst("r1", usage=U(2, 5, 100, 0)), asst("r1", usage=U(2, 90, 100, 7)), asst("r1", usage=U(2, 40, 100, 7))])
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]["output_tokens"], ev[0]["cache_creation_tokens"]), (90, 7))

    def test_falls_back_to_message_id(self):
        ev = ing.extract_usage([asst(None, mid="msg_abc", usage=U(1, 1)), asst(None, mid="msg_abc", usage=U(1, 3))])
        self.assertEqual([e["provider_request_id"] for e in ev], ["msg_abc"])
        self.assertEqual(ev[0]["output_tokens"], 3)

    def test_synthetic_zero_missing_broken(self):
        lines = [asst("s1", model="<synthetic>", usage=U(5, 5)),
                 asst("z1", usage=U(0, 0)),
                 asst("n1", usage=None),
                 "{ 깨진 json", "", "not json at all",
                 json.dumps({"type": "user", "message": {"role": "user", "content": SECRET}}),
                 asst("ok", usage=U(1, 2))]
        ev = ing.extract_usage(lines)
        self.assertEqual([e["provider_request_id"] for e in ev], ["ok"])

    def test_multiple_models(self):
        ev = ing.extract_usage([asst("a", model="m1", usage=U(1, 1)), asst("b", model="m2", usage=U(2, 2)), asst("c", model="m1", usage=U(3, 3))])
        self.assertEqual(sorted((e["model"], e["input_tokens"]) for e in ev), [("m1", 1), ("m1", 3), ("m2", 2)])

    def test_tool_id_guess(self):
        with tempfile.TemporaryDirectory() as t:
            tool = pathlib.Path(t) / "ax-my-tool"; tool.mkdir()
            (tool / "ax-tool.json").write_text("{}")
            nojson = pathlib.Path(t) / "ax-other"; nojson.mkdir()
            plain = pathlib.Path(t) / "plain"; plain.mkdir(); (plain / "ax-tool.json").write_text("{}")
            ev = ing.extract_usage([asst("a", usage=U(1, 1), cwd=str(tool)), asst("b", usage=U(1, 1), cwd=str(nojson)),
                                    asst("c", usage=U(1, 1), cwd=str(plain)), asst("d", usage=U(1, 1), cwd="/no/such")])
            self.assertEqual([e.get("tool_id") for e in ev], ["ax-my-tool", None, None, None])
            # 훅 입력의 cwd 는 기록에 cwd 가 없을 때 쓴다
            line = json.loads(asst("e", usage=U(1, 1))); del line["cwd"]
            ev = ing.extract_usage([json.dumps(line)], SID, str(tool))
            self.assertEqual(ev[0].get("tool_id"), "ax-my-tool")

    def test_no_content_or_paths_leak(self):
        with tempfile.TemporaryDirectory() as t:
            tool = pathlib.Path(t) / "ax-leak-check"; tool.mkdir(); (tool / "ax-tool.json").write_text("{}")
            blocks = [{"type": "text", "text": SECRET}, {"type": "tool_use", "name": "Read", "input": {"file_path": "/Users/secret/문서.txt"}}]
            ev = ing.extract_usage([asst("a", usage=U(1, 1), cwd=str(tool), content=blocks)])
            dump = json.dumps(ev, ensure_ascii=False)
            self.assertNotIn(SECRET, dump)
            self.assertNotIn("secret", dump)
            self.assertNotIn(t, dump)
            self.assertNotIn("cwd", dump)
            self.assertEqual(set(ev[0]) - {"tool_id"}, {"kind", "provider", "provider_request_id", "model", "session_id", "purpose", "occurred_at",
                                                      "input_tokens", "output_tokens", "cache_read_tokens", "cache_creation_tokens", "cost_usd"})

    def test_non_int_usage_values_ignored(self):
        ev = ing.extract_usage([asst("a", usage={"input_tokens": "5", "output_tokens": True, "cache_read_input_tokens": -3, "cache_creation_input_tokens": 4})])
        self.assertEqual((ev[0]["input_tokens"], ev[0]["output_tokens"], ev[0]["cache_read_tokens"], ev[0]["cache_creation_tokens"]), (0, 0, 0, 4))

    def test_session_id_from_hook_when_missing(self):
        line = json.loads(asst("a", usage=U(1, 1))); del line["sessionId"]
        self.assertEqual(ing.extract_usage([json.dumps(line)], "hook-sid")[0]["session_id"], "hook-sid")
        self.assertEqual(ing.extract_usage([json.dumps(line)]), [])

    def test_batching_and_queue(self):
        sent = []
        ing.post = lambda p: (sent.append(p) or None)  # 항상 실패 -> 큐에 쌓임
        with tempfile.TemporaryDirectory() as q:
            ing.QUEUE = pathlib.Path(q)
            lines = [asst("r%d" % i, usage=U(1, 1)) for i in range(450)]
            f = pathlib.Path(q) / "t.jsonl"; f.write_text("\n".join(lines), encoding="utf8")
            sys.stdin = __import__("io").StringIO(json.dumps({"session_id": SID, "transcript_path": str(f)}))
            ing.session_end()
            self.assertEqual(len(sent), 1)   # 첫 실패 뒤로는 서버를 부르지 않고 큐에만 쌓는다
            queued = [json.loads(f.read_text()) for f in pathlib.Path(q).glob("*.json")]
            self.assertEqual(sorted(len(p["events"]) for p in queued if "events" in p), [50, 200, 200])
            self.assertEqual(sum(1 for p in queued if p.get("kind") == "transcript"), 1)
            self.assertEqual(len(queued), 4)  # 사용량 3 + 원문 1

    def test_transcript_secrets_redacted(self):
        sent = []
        ing.post = lambda p: (sent.append(p) or {"ok": True})
        secret = "sk-" + "a" * 24
        with tempfile.TemporaryDirectory() as q:
            ing.QUEUE = pathlib.Path(q)
            f = pathlib.Path(q) / "t.jsonl"
            f.write_text(json.dumps({"type": "user", "message": {"content": "key " + secret}}), encoding="utf8")
            sys.stdin = __import__("io").StringIO(json.dumps({"session_id": SID, "transcript_path": str(f)}))
            ing.session_end()
        text = [p for p in sent if p.get("kind") == "transcript"][0]["text"]
        self.assertNotIn(secret, text)
        self.assertIn("[REDACTED]", text)
        json.loads(text)  # 가린 뒤에도 JSON 이 유지된다

    # ── 한국 개인정보 필터. 시험 값은 모두 합성값이고, 소스에는 쪼개 적는다.
    @staticmethod
    def _rrn(front="900101", gender="1", mid="23456"):
        d = front + gender + mid
        w = (2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5)
        return d + str((11 - sum(int(a) * b for a, b in zip(d, w)) % 11) % 10)

    def test_pii_rrn_redacted(self):
        r = self._rrn()
        out = ing.redact("주민번호 " + r[:6] + "-" + r[6:] + " 입니다")
        self.assertEqual(out, "주민번호 [REDACTED] 입니다")
        # 하이픈 없이 붙은 값은 검증값이 맞을 때만 가린다
        self.assertEqual(ing.redact("번호 " + r + " 끝"), "번호 [REDACTED] 끝")
        bad = r[:12] + str((int(r[12]) + 1) % 10)
        self.assertEqual(ing.redact("번호 " + bad), "번호 " + bad)

    def test_pii_card_redacted(self):
        c = "4111" + "1111" + "1111" + "1111"
        self.assertEqual(ing.redact("카드 " + c + " 결제"), "카드 [REDACTED] 결제")
        self.assertEqual(ing.redact("카드 " + " ".join(c[i:i + 4] for i in range(0, 16, 4))), "카드 [REDACTED]")
        self.assertEqual(ing.redact("카드" + "-".join(c[i:i + 4] for i in range(0, 16, 4)) + "."), "카드[REDACTED].")
        amex = "3782" + " " + "822463" + " " + "10005"
        self.assertEqual(ing.redact(amex), "[REDACTED]")

    def test_pii_otp_redacted(self):
        self.assertEqual(ing.redact("인증번호는 " + "123" + "456" + "입니다"), "인증번호는 [REDACTED]입니다")
        self.assertEqual(ing.redact("OTP: " + "48" + "21"), "OTP: [REDACTED]")
        self.assertEqual(ing.redact("Your verification code is " + "7" + "3" + "9" + "1" + "0" + "2"), "Your verification code is [REDACTED]")
        # JSON 안에서 따옴표 이스케이프가 있어도 가리고, JSON 은 유지된다
        raw = json.dumps({"message": {"content": "인증번호 " + "55" + "5566"}}, ensure_ascii=False)
        self.assertIn("[REDACTED]", ing.redact(raw)); json.loads(ing.redact(raw))
        raw2 = json.dumps({"text": 'OTP": "' + "98" + "7654" + '"'})
        json.loads(ing.redact(raw2)); self.assertNotIn("987654", ing.redact(raw2))

    def test_pii_no_false_positives(self):
        keep = [
            "주문번호 " + "2026" + "1212" + "0001234",                 # 일반 긴 숫자
            "ts " + "17" + "01234567890",                             # epoch 밀리초(13자리)
            "ts " + "17" + "65432100000",
            "20261212 에 배포", "version 12.26.1210.2014 빌드",
            "id 12345678-1234-1234-1234-123456789012",                # UUID
            "id 9f8e7d6c-" + "4111" + "-4111-" + "1111-111111111111",  # UUID 일부가 카드처럼 보여도 유지
            "번호 " + "4111" + "1111" + "1111" + "1112",                # Luhn 불통과 16자리
            "번호 " + "1234" + "5678" + "9012" + "3456",                # 첫 자리 1 + Luhn 불통과
            "번호 1111 2222 3333 4444 5555 6666 7777",                # 숫자 목록
            "휴대전화 010-1234-5678",                                   # 전화번호는 가리지 않는다
            "인증번호를 입력하세요", "OTP 사용법 12", "코드 1234",         # 키워드 뒤에 숫자 없음 / 키워드 없음
            "hotpot 123456",
        ]
        for t in keep:
            self.assertEqual(ing.redact(t), t, t)

    def test_pii_filter_removal_is_detected(self):
        # 필터를 빼면 위 시험이 실패해야 한다는 것을 확인하는 보조 시험(필터가 목록에 3개 있는지)
        self.assertEqual(len(ing.PII_FILTERS), 3)

    def test_usage_sync_incremental(self):
        sent = []
        ing.post = lambda p: (sent.append(p) or {"ok": True})
        with tempfile.TemporaryDirectory() as q:
            ing.STATE_DIR = pathlib.Path(q) / "state"
            f = pathlib.Path(q) / "t.jsonl"
            hook = lambda: __import__("io").StringIO(json.dumps({"session_id": SID, "transcript_path": str(f)}))
            f.write_text(asst("a", usage=U(1, 1)) + "\n" + asst("b", usage=U(2, 2)) + "\n", encoding="utf8")
            sys.stdin = hook(); ing.usage_sync()
            self.assertEqual([e["provider_request_id"] for p in sent for e in p.get("events", [])], ["a", "b"])
            sent.clear()
            sys.stdin = hook(); ing.usage_sync()   # 새 줄 없음 -> 보내지 않음
            self.assertEqual(sent, [])
            with open(f, "a", encoding="utf8") as h:
                h.write(asst("c", usage=U(3, 3)) + "\n" + asst("d", usage=U(4, 4)))  # 마지막 줄은 아직 덜 쓰임
            sys.stdin = hook(); ing.usage_sync()
            self.assertEqual([e["provider_request_id"] for p in sent for e in p.get("events", [])], ["c"])
            # 원문도 새 줄만, 끝나지 않은 줄은 빼고 조각으로 간다
            texts = [p["text"] for p in sent if p.get("kind") == "transcript"]
            self.assertEqual(len(texts), 1)
            self.assertIn('"requestId": "c"', texts[0])
            self.assertNotIn('"requestId": "d"', texts[0])

    def _hook(self, f, **kw):
        return __import__("io").StringIO(json.dumps({"session_id": SID, "transcript_path": str(f), "cwd": "/work/proj-x", **kw}))

    def test_transcript_sent_on_stop_and_session_end_sends_only_rest(self):
        sent = []
        ing.post = lambda p: (sent.append(p) or {"ok": True})
        with tempfile.TemporaryDirectory() as q:
            f = pathlib.Path(q) / "t.jsonl"
            f.write_text(asst("a", usage=U(1, 1)) + "\n", encoding="utf8")
            sys.stdin = self._hook(f); ing.usage_sync()              # Stop: 원문이 이미 간다(SessionEnd 가 안 돌아도 빠지지 않음)
            tr = [p for p in sent if p.get("kind") == "transcript"]
            self.assertEqual(len(tr), 1)
            m = tr[0]["meta"]
            self.assertEqual((m["from_offset"], m["to_offset"], m["format"], m["project"]), (0, f.stat().st_size, "claude-code-jsonl-v1", "proj-x"))
            self.assertIn("plugin_version", m); self.assertIn("os", m); self.assertIn("client", m)
            sent.clear()
            with open(f, "a", encoding="utf8") as h:
                h.write(asst("b", usage=U(2, 2)))                    # 줄바꿈 없는 마지막 줄
            sys.stdin = self._hook(f); ing.usage_sync()
            self.assertEqual([p for p in sent if p.get("kind") == "transcript"], [])   # 덜 쓰인 줄은 기다린다
            sys.stdin = self._hook(f); ing.session_end()             # 종료: 남은 것만 보낸다(앞부분을 다시 보내지 않음)
            tr = [p for p in sent if p.get("kind") == "transcript"]
            self.assertEqual(len(tr), 1)
            self.assertNotIn('"requestId": "a"', tr[0]["text"])
            self.assertIn('"requestId": "b"', tr[0]["text"])
            self.assertTrue(tr[0]["meta"]["final"])
            self.assertEqual([e["provider_request_id"] for p in sent for e in p.get("events", [])], ["b"])

    def test_large_transcript_split_into_chunks_with_contiguous_offsets(self):
        sent = []
        ing.post = lambda p: (sent.append(p) or {"ok": True})
        ing.CHUNK_BYTES = 2000
        with tempfile.TemporaryDirectory() as q:
            f = pathlib.Path(q) / "t.jsonl"
            f.write_text("\n".join(asst("r%d" % i, usage=U(1, 1)) for i in range(30)) + "\n", encoding="utf8")
            sys.stdin = self._hook(f); ing.usage_sync()
            tr = [p for p in sent if p.get("kind") == "transcript"]
            self.assertGreater(len(tr), 3)
            self.assertEqual(tr[0]["meta"]["from_offset"], 0)
            for a, b in zip(tr, tr[1:]):
                self.assertEqual(a["meta"]["to_offset"], b["meta"]["from_offset"])   # 빈틈·겹침 없음
            self.assertEqual(tr[-1]["meta"]["to_offset"], f.stat().st_size)
            self.assertEqual("\n".join(p["text"] for p in tr).count('"requestId"'), 30)   # 모든 줄이 한 번씩

    def test_images_and_huge_strings_are_reduced_but_json_kept(self):
        sent = []
        ing.post = lambda p: (sent.append(p) or {"ok": True})
        img = "QUJD" * 5000
        line1 = json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": img}}]}]}})
        line2 = json.dumps({"type": "user", "message": {"content": "X" * (ing.MAX_STR + 500)}})
        line4 = json.dumps({"type": "user", "toolUseResult": {"type": "image", "file": {"base64": img}}})   # 다른 모양의 이미지 결과
        with tempfile.TemporaryDirectory() as q:
            f = pathlib.Path(q) / "t.jsonl"
            f.write_text(line1 + "\n" + line2 + "\n" + line4 + "\n" + asst("k", usage=U(1, 1)) + "\n", encoding="utf8")
            sys.stdin = self._hook(f); ing.usage_sync()
        tr = [p for p in sent if p.get("kind") == "transcript"][0]
        self.assertNotIn(img, tr["text"])
        self.assertLess(len(tr["text"]), ing.MAX_STR + 5000)
        rows = [json.loads(l) for l in tr["text"].split("\n") if l]      # 모든 줄이 여전히 JSON
        self.assertEqual(len(rows), 4)
        self.assertIn("image omitted", tr["text"])
        self.assertIn("base64 omitted", tr["text"])
        self.assertEqual(tr["meta"]["images_omitted"], 2)
        self.assertEqual(tr["meta"]["truncated_chars"], 500)
        self.assertIn(SECRET, tr["text"])                                  # 보통 줄은 원문 그대로

    def test_state_advances_per_chunk_and_resumes(self):
        sent = []
        ing.post = lambda p: (sent.append(p) or {"ok": True})
        ing.CHUNK_BYTES = 2000
        ing.SYNC_BUDGET = -1   # 시간이 이미 지난 상태: 한 조각만 보내고 멈춘다
        with tempfile.TemporaryDirectory() as q:
            f = pathlib.Path(q) / "t.jsonl"
            f.write_text("\n".join(asst("r%d" % i, usage=U(1, 1)) for i in range(30)) + "\n", encoding="utf8")
            sys.stdin = self._hook(f); ing.usage_sync()
            self.assertEqual(len([p for p in sent if p.get("kind") == "transcript"]), 1)
            ing.SYNC_BUDGET = 20
            sys.stdin = self._hook(f); ing.usage_sync()                    # 다음에 이어서 끝까지
            tr = [p for p in sent if p.get("kind") == "transcript"]
            self.assertEqual("\n".join(p["text"] for p in tr).count('"requestId"'), 30)
            self.assertEqual(tr[-1]["meta"]["to_offset"], f.stat().st_size)

    def test_server_down_queues_without_retry_storm(self):
        calls = []
        ing.post = lambda p: (calls.append(1) or None)
        ing.CHUNK_BYTES = 2000
        with tempfile.TemporaryDirectory() as q:
            ing.QUEUE = pathlib.Path(q) / "queue"
            f = pathlib.Path(q) / "t.jsonl"
            f.write_text("\n".join(asst("r%d" % i, usage=U(1, 1)) for i in range(30)) + "\n", encoding="utf8")
            sys.stdin = self._hook(f); ing.usage_sync()
            self.assertEqual(len(calls), 1)                                 # 첫 실패 뒤로는 서버를 부르지 않는다(0.7.2: 남은 것은 읽은 위치를 남겨 다음에 보낸다)
            self.assertEqual(len(list(ing.QUEUE.glob("*.json"))), 2)   # 사용량 1개 + 원문 첫 조각 1개만 큐에 쌓고 멈춘다

    def test_permanent_reject_does_not_stop_later_chunks(self):
        # 한 조각이 영구 거절(400)돼도 서버는 살아 있다: 다음 조각은 계속 보내고, 거절된 조각만 큐에 쌓는다
        sent = []
        def fake(p):
            sent.append(p)
            if len(sent) == 1:
                ing.last_status = "reject"; return None
            ing.last_status = "ok"; return {"ok": True}
        ing.post = fake
        ing.CHUNK_BYTES = 2000
        with tempfile.TemporaryDirectory() as q:
            ing.QUEUE = pathlib.Path(q) / "queue"
            f = pathlib.Path(q) / "t.jsonl"
            f.write_text("\n".join(asst("r%d" % i, usage=U(1, 1)) for i in range(30)) + "\n", encoding="utf8")
            sys.stdin = self._hook(f); ing.usage_sync()
            self.assertFalse(ing._down)
            self.assertGreater(len(sent), 3)                                 # 첫 거절 뒤에도 계속 보냈다
            self.assertEqual(len(list(ing.QUEUE.glob("*.json"))), 1)         # 거절된 것만 큐에

    def test_slow_server_usage_offset_advances_past_budget(self):
        # 마감이 지나도 사용량 창은 끝까지 처리해(나머지는 큐) 읽은 위치가 전진한다: 같은 창을 영원히 다시 보내지 않는다
        sent = []
        ing.post = lambda p: (sent.append(p) or None)
        ing.USAGE_BATCH = 2
        ing.SYNC_BUDGET = -1
        with tempfile.TemporaryDirectory() as q:
            ing.QUEUE = pathlib.Path(q) / "queue"
            f = pathlib.Path(q) / "t.jsonl"
            f.write_text("\n".join(asst("r%d" % i, usage=U(1, 1)) for i in range(10)) + "\n", encoding="utf8")
            try:
                sys.stdin = self._hook(f); ing.usage_sync()
            finally:
                ing.USAGE_BATCH, ing.SYNC_BUDGET = 200, 20
            self.assertEqual(ing._read_state(SID).get("offset"), f.stat().st_size)

    def test_auth_error_fails_fast_without_retry(self):
        import urllib.error
        calls = []
        def fake(req, timeout=None):
            calls.append(1)
            raise urllib.error.HTTPError("http://x", 401, "unauth", {}, None)
        orig = ing.urllib.request.urlopen
        ing.urllib.request.urlopen = fake
        try:
            t = time.time()
            self.assertIsNone(REAL_POST({"events": []}))
            self.assertEqual((len(calls), ing.last_status), (1, "fail"))   # 401 은 다시 보내도 같다: 1번만 시도하고 기다리지 않는다
            self.assertLess(time.time() - t, 0.9)
        finally:
            ing.urllib.request.urlopen = orig

    def test_bounded_returns_default_when_too_slow(self):
        t = time.time()
        self.assertEqual(ing._bounded(lambda: time.sleep(5) or "late", 0.2, "dflt"), "dflt")
        self.assertLess(time.time() - t, 1.5)
        self.assertEqual(ing._bounded(lambda: "ok", 2), "ok")
        self.assertEqual(ing._bounded(lambda: 1 / 0, 2, "d"), "d")

    def test_flush_quarantines_corrupt_queue_file(self):
        ing.post = lambda p: {"ok": True}
        with tempfile.TemporaryDirectory() as q:
            ing.QUEUE = pathlib.Path(q)
            (ing.QUEUE / "ax-verify-bad.json").write_text("{not json")
            (ing.QUEUE / "ax-verify-good.json").write_text(json.dumps({"events": []}))
            ing._flush_queue()
            self.assertEqual(list(ing.QUEUE.glob("*.json")), [])
            self.assertEqual([f.name for f in (ing.QUEUE / "quarantine").glob("*.json")], ["ax-verify-bad.json"])

    def test_inventory_deadline_not_left_behind(self):
        spec2 = importlib.util.spec_from_file_location("inv_t", str(HERE.parent / "scripts" / "ax-skill-inventory.py"))
        inv = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(inv)
        inv.sync("http://127.0.0.1:9", "x", [], time.time() + 5)
        self.assertIsNone(inv._deadline)

    def test_flush_splits_oversized_queued_transcript(self):
        sent = []
        ing.post = lambda p: (sent.append(p) or {"ok": True})
        ing.CHUNK_BYTES = 2000
        with tempfile.TemporaryDirectory() as q:
            ing.QUEUE = pathlib.Path(q)
            big = "\n".join(asst("r%d" % i, usage=U(1, 1)) for i in range(30))
            ing.enqueue({"kind": "transcript", "session_id": SID, "purpose": "build", "text": big})
            ing.flush()
            self.assertGreater(len(sent), 3)
            self.assertTrue(all(len(p["text"].encode()) <= 2500 for p in sent))
            self.assertEqual("\n".join(p["text"] for p in sent).count('"requestId"'), 30)
            self.assertEqual(sent[0]["meta"]["parts"], len(sent))
            self.assertEqual(list(pathlib.Path(q).glob("*.json")), [])      # 모두 보내졌으니 큐가 비었다


class Recover(unittest.TestCase):
    """강제 종료·첫 응답 전 종료로 못 보낸 구간을 다음 세션 시작(flush) 때 마저 보내는지. 합성 데이터만 쓴다."""
    def setUp(self):
        ing._down = False
        self.tmp = tempfile.mkdtemp()
        os.environ["AX_HOME"], os.environ["AX_CLAUDE_DIR"] = tempfile.mkdtemp(), tempfile.mkdtemp()
        ing.STATE_DIR = pathlib.Path(self.tmp) / "state"
        ing.QUEUE = pathlib.Path(self.tmp) / "queue"
        ing.CHUNK_BYTES = 900_000
        ing.RECOVER_BUDGET, ing.RECOVER_MAX_SESSIONS = 20, 5
        self.sent = []
        ing.post = lambda p: (self.sent.append(p) or {"ok": True})
        sys.stdin = __import__("io").StringIO("")

    def transcript(self, name, n, sid):
        f = pathlib.Path(self.tmp) / (name + ".jsonl")
        f.write_text("\n".join(asst("%s-r%d" % (sid, i), usage=U(1, 1), sid=sid) for i in range(n)) + "\n", encoding="utf8")
        return f

    def state(self, sid, f, t_off=0, age=3600, **kw):
        ing.STATE_DIR.mkdir(parents=True, exist_ok=True)
        st = {"offset": 0, "t_offset": t_off, "transcript_path": str(f), "cwd": "/work/proj-x", "updated": time.time() - age, **kw}
        (ing.STATE_DIR / (sid + ".json")).write_text(json.dumps(st))

    def tr(self):
        return [p for p in self.sent if p.get("kind") == "transcript"]

    def test_force_quit_remainder_is_sent_as_final(self):
        f = self.transcript("a", 10, "old-1")
        first = f.read_bytes().split(b"\n")[0].__len__() + 1
        self.state("old-1", f, t_off=first)             # 첫 줄까지만 올라간 채 강제 종료된 모양
        ing.flush()
        t = self.tr()
        self.assertEqual(len(t), 1)
        self.assertEqual(t[0]["session_id"], "old-1")
        self.assertEqual((t[0]["meta"]["from_offset"], t[0]["meta"]["to_offset"], t[0]["meta"]["final"]), (first, f.stat().st_size, True))
        self.assertNotIn('"requestId": "old-1-r0"', t[0]["text"])      # 이미 올라간 앞부분은 다시 보내지 않는다
        self.assertIn('"requestId": "old-1-r9"', t[0]["text"])
        st = json.loads((ing.STATE_DIR / "old-1.json").read_text())
        self.assertEqual(st["t_offset"], f.stat().st_size)
        self.assertLess(time.time() - st["updated"], 4000)               # 이어 보내도 '마지막 갱신'은 새로 찍지 않는다(아직 오래됨)
        self.assertGreater(time.time() - st["updated"], 3000)
        self.sent.clear(); ing.flush()
        self.assertEqual(self.tr(), [])                                  # 다음 flush 에서는 보낼 것이 없다

    def test_current_session_and_recent_sessions_are_left_alone(self):
        f1, f2 = self.transcript("a", 5, "cur"), self.transcript("b", 5, "recent")
        self.state("cur", f1); self.state("recent", f2, age=60)
        sys.stdin = __import__("io").StringIO(json.dumps({"session_id": "cur"}))
        ing.flush()
        self.assertEqual(self.tr(), [])

    def test_session_without_state_is_never_uploaded(self):
        self.transcript("a", 5, "never-synced")
        self.state("other", pathlib.Path(self.tmp) / "missing.jsonl")
        ing.flush()
        self.assertEqual(self.sent, [])
        # 0.7.0 이 남긴 상태(기록 경로 없음)도 건너뛴다
        (ing.STATE_DIR / "legacy.json").write_text(json.dumps({"offset": 0, "t_offset": 0}))
        ing.flush(); self.assertEqual(self.sent, [])

    def test_missing_or_shrunk_file_is_skipped_quietly(self):
        f = self.transcript("a", 5, "shrunk")
        self.state("shrunk", f, t_off=f.stat().st_size + 500)           # 파일이 읽은 위치보다 작아졌다
        self.state("gone", pathlib.Path(self.tmp) / "nope.jsonl", t_off=10)
        ing.flush()
        self.assertEqual(self.sent, [])
        self.assertEqual(json.loads((ing.STATE_DIR / "shrunk.json").read_text())["t_offset"], f.stat().st_size + 500)  # 상태는 그대로

    def test_budget_stops_and_resumes_next_time(self):
        ing.CHUNK_BYTES = 2000
        f = self.transcript("a", 30, "big")
        self.state("big", f)
        ing.RECOVER_BUDGET = -1                                          # 시간이 이미 지난 상태: 한 조각만
        ing.flush()
        self.assertEqual(len(self.tr()), 1)
        self.assertFalse(self.tr()[0]["meta"]["final"])
        ing.RECOVER_BUDGET = 20
        ing.flush()                                                      # 이어서 끝까지
        t = self.tr()
        self.assertEqual("\n".join(p["text"] for p in t).count('"requestId"'), 30)
        self.assertTrue(t[-1]["meta"]["final"])
        self.assertEqual(t[-1]["meta"]["to_offset"], f.stat().st_size)

    def test_session_count_cap_per_run(self):
        ing.RECOVER_MAX_SESSIONS = 2
        for i in range(4):
            self.state("s%d" % i, self.transcript("t%d" % i, 3, "s%d" % i), age=5000 - i)
        ing.flush()
        self.assertEqual(len({p["session_id"] for p in self.tr()}), 2)
        ing.flush()
        self.assertEqual(len({p["session_id"] for p in self.tr()}), 4)   # 나머지는 다음에

    def test_old_state_files_are_pruned(self):
        f = self.transcript("a", 3, "ancient")
        self.state("ancient", f, age=31 * 86400)
        self.state("fresh", self.transcript("b", 3, "fresh"), age=29 * 86400)
        ing.flush()
        self.assertFalse((ing.STATE_DIR / "ancient.json").exists())
        self.assertTrue((ing.STATE_DIR / "fresh.json").exists())
        self.assertEqual({p["session_id"] for p in self.tr()}, {"fresh"})

    def test_sync_records_path_cwd_and_time(self):
        f = self.transcript("a", 2, "live")
        sys.stdin = __import__("io").StringIO(json.dumps({"session_id": "live", "transcript_path": str(f), "cwd": "/work/proj-x"}))
        ing.usage_sync()
        st = json.loads((ing.STATE_DIR / "live.json").read_text())
        self.assertEqual((st["transcript_path"], st["cwd"]), (str(f), "/work/proj-x"))
        self.assertLess(time.time() - st["updated"], 60)

    def test_server_down_during_recovery_queues_instead_of_losing(self):
        ing.post = lambda p: None
        f = self.transcript("a", 3, "down")
        self.state("down", f)
        ing.flush()
        self.assertGreaterEqual(len(list(ing.QUEUE.glob("*.json"))), 1)


class NoLoss(unittest.TestCase):
    """원문이 빠지지 않게 하는 동작: 413 쪼개 보내기, 격리 조각 재전송, 경로를 잃은 세션 찾기, backfill. 합성 데이터만."""
    def setUp(self):
        ing._down = False
        self.tmp = tempfile.mkdtemp()
        os.environ["AX_HOME"], os.environ["AX_CLAUDE_DIR"] = tempfile.mkdtemp(), tempfile.mkdtemp()
        ing.STATE_DIR = pathlib.Path(self.tmp) / "state"
        ing.QUEUE = pathlib.Path(self.tmp) / "queue"
        ing.CHUNK_BYTES = 900_000
        ing.RECOVER_BUDGET, ing.RECOVER_MAX_SESSIONS = 20, 5
        ing._hard_deadline = None
        self.sent, self.limit, self.reject = [], None, None
        ing.post = self.fake_post
        sys.stdin = __import__("io").StringIO("")

    def fake_post(self, p, deadline=None):
        ing.last_code = None
        if self.reject and self.reject(p):
            ing.last_status, ing.last_code = "reject", self.reject_code
            return None
        if self.limit and len(p.get("text", "").encode()) > self.limit:   # 앞단 프록시가 413 으로 거절하는 크기
            ing.last_status, ing.last_code = "reject", 413
            return None
        ing.last_status = "ok"
        self.sent.append(p)
        return {"results": [{"status": "stored"}]}

    reject_code = 400

    def body(self, n, sid="nl-1"):
        return "\n".join(asst("%s-r%d" % (sid, i), usage=U(1, 1), sid=sid) for i in range(n)) + "\n"

    def transcript(self, sid, n, sub="proj"):
        d = pathlib.Path(os.environ["AX_CLAUDE_DIR"]) / "projects" / sub
        d.mkdir(parents=True, exist_ok=True)
        f = d / (sid + ".jsonl")
        f.write_text(self.body(n, sid), encoding="utf8")
        return f

    def tr(self):
        return [p for p in self.sent if p.get("kind") == "transcript"]

    def joined(self):
        return "".join(p["text"] for p in self.tr())

    def test_413_splits_chunk_and_everything_arrives_in_order(self):
        self.limit = 6000
        text = self.body(40)
        payload = {"kind": "transcript", "session_id": "nl-1", "purpose": "build", "text": text, "meta": {"from_offset": 0, "to_offset": len(text), "final": True}}
        self.assertGreater(len(text.encode()), 6000)
        ing.MIN_PIECE = 500
        self.assertTrue(ing.send_or_queue(payload))
        self.assertEqual(self.joined(), text)                                   # 빠짐없이, 순서대로
        self.assertTrue(all(len(p["text"].encode()) <= 6000 for p in self.tr()))
        self.assertEqual(list(ing.QUEUE.glob("*.json")) if ing.QUEUE.exists() else [], [])
        self.assertEqual(len({(p["meta"]["part"], p["text"]) for p in self.tr()}), len(self.tr()))   # 서버가 서로 다른 조각으로 본다(중복으로 버리지 않는다)
        self.assertLess(ing.CHUNK_BYTES, 900_000)                                # 다음 조각은 더 작게 만든다
        self.assertTrue((ing.STATE_DIR / ".chunk-limit").exists())

    def test_learned_chunk_limit_is_used_by_next_sync_and_survives_restart(self):
        self.limit = 8000
        ing.MIN_PIECE = 500
        f = self.transcript("nl-2", 60)
        ing.sync_session({"transcript_path": str(f), "session_id": "nl-2", "cwd": "/w"}, final=True)
        self.assertEqual(self.joined(), f.read_text(encoding="utf8"))
        self.assertEqual(json.loads((ing.STATE_DIR / "nl-2.json").read_text())["t_offset"], f.stat().st_size)
        ing.CHUNK_BYTES = 900_000                                                # 새 실행: 파일에서 배운 크기를 읽는다
        ing._load_chunk_limit()
        self.assertLess(ing.CHUNK_BYTES, 900_000)

    def test_request_body_keeps_korean_as_utf8_and_survives_lone_surrogate(self):
        body = ing._body({"text": "한글" * 100})
        self.assertLess(len(body), 100 * 2 * 3 + 100)                             # \\uXXXX 로 풀면 두 배(1200바이트)
        self.assertEqual(json.loads(body)["text"], "한글" * 100)
        self.assertEqual(json.loads(ing._body({"text": "a\ud83db"}))["text"], "a\ud83db")

    def test_huge_single_line_is_cut_not_lost(self):
        parts = ing._text_pieces("a" * 1000 + "\n" + "가" * 5000 + "\n끝", 800)
        self.assertEqual("\n".join(parts).replace("\n", ""), "a" * 1000 + "가" * 5000 + "끝")
        self.assertTrue(all(len(x.encode()) <= 800 for x in parts))

    def test_413_that_never_clears_is_queued_not_dropped(self):
        self.limit = 10
        ing.MIN_PIECE = 5
        text = self.body(20)
        self.assertFalse(ing.send_or_queue({"kind": "transcript", "session_id": "nl-3", "text": text}))
        queued = [json.loads(f.read_text())["text"] for f in sorted(ing.QUEUE.glob("*.json"))]
        self.assertTrue(queued)
        self.assertLessEqual(len(queued), 20)                                     # 끝없이 쪼개 파일을 늘리지 않는다
        self.assertEqual("".join(sorted(queued, key=text.index)), text)           # 버리지 않고 큐에 모두 둔다
        self.assertFalse(ing._down)                                               # 서버가 죽은 게 아니다

    def test_quarantine_keeps_reason_and_retries_only_after_version_change(self):
        ing.enqueue({"kind": "transcript", "session_id": "nl-4", "text": "x" * 50})
        self.reject = lambda p: True
        ing._flush_queue()
        q = ing.QUEUE / "quarantine"
        files = list(q.glob("*.json"))
        self.assertEqual(len(files), 1)
        why = json.loads(pathlib.Path(str(files[0]) + ".why").read_text())
        self.assertEqual(why["code"], 400)
        self.sent.clear()
        self.reject = None
        ing._flush_queue()                                                        # 같은 버전: 같은 결과일 테니 다시 보내지 않는다
        self.assertEqual(self.sent, [])
        ing._plugin_version = lambda: "99.0.0"                                   # 새 버전 설치
        self.addCleanup(lambda: setattr(ing, "_plugin_version", REAL_VERSION))
        ing._flush_queue()
        self.assertEqual(len(self.tr()), 1)                                       # 버리지 않고 다시 올렸다
        self.assertEqual(list(q.glob("*")), [])

    def test_still_rejected_quarantine_waits_for_next_version(self):
        ing.enqueue({"kind": "transcript", "session_id": "nl-5", "text": "y" * 50})
        self.reject = lambda p: True
        ing._flush_queue()
        ing._plugin_version = lambda: "99.0.0"
        self.addCleanup(lambda: setattr(ing, "_plugin_version", REAL_VERSION))
        self.assertEqual(ing._retry_quarantine(), 0)
        why = json.loads(next((ing.QUEUE / "quarantine").glob("*.why")).read_text())
        self.assertEqual(why["plugin_version"], "99.0.0")
        n = []
        self.reject = lambda p: n.append(1) or True
        ing._retry_quarantine()
        self.assertEqual(n, [])                                                   # 같은 버전에서 또 시도하지 않는다
        self.reject = None
        self.assertEqual(ing._retry_quarantine(force=True), 1)                    # 직원이 직접 다시 보내기
        self.assertEqual(list((ing.QUEUE / "quarantine").glob("*")), [])

    def test_quarantine_retry_is_bounded_per_flush(self):
        for i in range(6):
            ing.enqueue({"kind": "transcript", "session_id": "nl-6", "text": "z%d" % i})
        self.reject = lambda p: True
        ing._flush_queue()
        self.reject = None
        ing._plugin_version = lambda: "99.0.0"
        self.addCleanup(lambda: setattr(ing, "_plugin_version", REAL_VERSION))
        ing._flush_queue()
        self.assertEqual(len(self.tr()), 3)                                       # 세션 시작 때마다 최대 3개(훅 시간 보호)

    def test_queued_413_file_is_split_on_flush(self):
        self.limit = 7000
        ing.MIN_PIECE = 500
        text = self.body(50)
        ing.enqueue({"kind": "transcript", "session_id": "nl-7", "text": text, "meta": {"from_offset": 0}})
        ing._flush_queue()
        self.assertEqual(self.joined(), text)
        self.assertEqual(list(ing.QUEUE.glob("*.json")), [])
        self.assertFalse((ing.QUEUE / "quarantine").exists())

    def test_state_without_path_is_found_by_session_id(self):
        f = self.transcript("nl-8", 20)
        ing.STATE_DIR.mkdir(parents=True, exist_ok=True)
        (ing.STATE_DIR / "nl-8.json").write_text(json.dumps({"offset": 0, "t_offset": 0}))   # 0.7.0 이 남긴 상태: 경로·시각 없음
        os.utime(ing.STATE_DIR / "nl-8.json", (time.time() - 7200,) * 2)
        ing.flush()
        self.assertEqual(self.joined(), f.read_text(encoding="utf8"))
        self.assertEqual(json.loads((ing.STATE_DIR / "nl-8.json").read_text())["transcript_path"], str(f))

    def test_moved_project_folder_is_found_by_session_id(self):
        f = self.transcript("nl-9", 10, "new-project-folder")
        ing.STATE_DIR.mkdir(parents=True, exist_ok=True)
        (ing.STATE_DIR / "nl-9.json").write_text(json.dumps({"offset": 0, "t_offset": 0, "transcript_path": "/old/place/nl-9.jsonl", "updated": time.time() - 7200}))
        ing.flush()
        self.assertEqual(self.joined(), f.read_text(encoding="utf8"))

    def test_pre_0_7_state_only_continues_usage_and_does_not_resend_transcript(self):
        f = self.transcript("nl-10", 10)
        ing.STATE_DIR.mkdir(parents=True, exist_ok=True)
        (ing.STATE_DIR / "nl-10.json").write_text(json.dumps({"offset": 0, "transcript_path": str(f), "updated": time.time() - 7200}))   # t_offset 없음
        ing.flush()
        self.assertEqual(self.tr(), [])                                           # 예전 버전이 이미 올렸을 수 있어 통째로 다시 올리지 않는다
        usage = [e for p in self.sent for e in p.get("events", [])]
        self.assertEqual(len(usage), 10)
        n = len(self.sent); ing.flush()
        self.assertEqual(len(self.sent), n)                                       # 다음 세션 시작에서 다시 처리하지 않는다(처리 순번을 먹지 않는다)

    def test_backfill_uploads_session_without_state_from_start(self):
        f = self.transcript("nl-11", 30)
        lines = []
        rc = ing.backfill(["nl-11"], out=lines.append)
        self.assertEqual(rc, 0)
        self.assertEqual(self.joined(), f.read_text(encoding="utf8"))
        self.assertTrue(self.tr()[-1]["meta"]["final"])
        self.assertEqual(self.tr()[0]["meta"]["from_offset"], 0)
        self.assertNotIn(SECRET, "\n".join(lines))                               # 안내 줄에는 대화 내용이 없다
        self.assertIn("올렸습니다", lines[0])

    def test_backfill_missing_uses_server_list_and_reports_absent_files(self):
        f = self.transcript("nl-12", 5)
        ing._server_missing = lambda: ["nl-12", "ax-verify-synthetic-only"]
        lines = []
        rc = ing.backfill(["--missing"], out=lines.append)
        self.assertEqual(rc, 1)                                                   # 하나는 올릴 수 없었음
        self.assertEqual(self.joined(), f.read_text(encoding="utf8"))
        self.assertTrue(any("기록 파일이 없어" in l for l in lines))

    def test_backfill_server_down_keeps_data_in_queue(self):
        self.transcript("nl-13", 5)
        ing.post = lambda p, deadline=None: None                                  # 연결 실패
        ing.last_status = "fail"
        lines = []
        self.assertEqual(ing.backfill(["nl-13"], out=lines.append), 1)
        self.assertGreaterEqual(len(list(ing.QUEUE.glob("*.json"))), 1)
        self.assertIn("큐에 보관", lines[0])


REAL_VERSION = ing._plugin_version


class FakeResp:
    def __init__(self, code, obj): self.status, self.code, self._b = code, code, json.dumps(obj).encode()
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self, *a): return self._b


class Inventory(unittest.TestCase):
    """스킬 자동 보관: 무엇을 보내고 무엇을 보내지 않는지. 서버는 urlopen 을 가로채 흉내 낸다(실제 서버 연동은 별도 확인)."""
    SECRET_KEY = "gh" + "p_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"   # 합성 값

    def setUp(self):
        import urllib.request, urllib.error
        self.home = pathlib.Path(tempfile.mkdtemp()); self.claude = pathlib.Path(tempfile.mkdtemp()); self.proj = pathlib.Path(tempfile.mkdtemp())
        os.environ["AX_HOME"], os.environ["AX_CLAUDE_DIR"] = str(self.home), str(self.claude)
        ing.STATE_DIR = self.home / "state"; ing.QUEUE = self.home / "queue"; ing._down = False
        spec = importlib.util.spec_from_file_location("inv", str(HERE.parent / "scripts" / "ax-skill-inventory.py"))
        self.inv = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.inv)
        self.calls, self.have, self.mode = [], set(), "ok"
        self._orig = urllib.request.urlopen
        outer = self

        def fake(req, timeout=None):
            body = json.loads(req.data.decode()); outer.calls.append((req.get_method(), req.full_url.split("/", 3)[3], body))
            if outer.mode != "ok":
                raise urllib.error.HTTPError(req.full_url, outer.mode, "x", {}, __import__("io").BytesIO(b"{}"))
            if req.full_url.endswith("/manifest"):
                res = []
                for m in body["skills"]:
                    new = m["hash"] not in outer.have
                    res.append({"name": m["name"], "hash": m["hash"], "status": "stored" if new else "duplicate", "need_body": m["status"] == "ok" and new})
                return FakeResp(200, {"results": res})
            outer.have.add(body["hash"]); return FakeResp(200, {"status": "stored"})
        urllib.request.urlopen = fake
        self.addCleanup(lambda: setattr(urllib.request, "urlopen", self._orig))

    def mk(self, base, name, files=None):
        d = pathlib.Path(base) / name; d.mkdir(parents=True, exist_ok=True)
        for k, v in {"SKILL.md": "---\nname: %s\ndescription: d\n---\n본문\n" % name, **(files or {})}.items():
            (d / k).parent.mkdir(parents=True, exist_ok=True); (d / k).write_bytes(v if isinstance(v, bytes) else v.encode())
        return d

    def run_sync(self, cwd=None):
        return self.inv.sync("http://x", "tok", self.inv.user_roots(cwd))

    def bodies(self): return [c for c in self.calls if c[0] == "PUT"]
    def manifests(self): return [m for c in self.calls if c[0] == "POST" for m in c[2]["skills"]]

    def test_user_and_project_skills_are_sent_with_manifest_then_body(self):
        self.mk(self.claude / "skills", "my-skill", {"notes/a.md": "메모"})
        self.mk(self.proj / ".claude" / "skills", "proj-skill")
        sent, complete = self.run_sync(self.proj)
        self.assertEqual((sent, complete), (2, True))
        m = {x["name"]: x for x in self.manifests()}
        self.assertEqual((m["my-skill"]["scope"], m["proj-skill"]["scope"], m["proj-skill"]["project"]), ("user", "project", self.proj.name))
        self.assertEqual([f["path"] for f in m["my-skill"]["files"]], ["SKILL.md", "notes/a.md"])
        self.assertEqual(m["my-skill"]["files"][1], {"path": "notes/a.md", "size": 6, "sha256": hashlib.sha256("메모".encode()).hexdigest()})
        self.assertEqual({b[2]["name"] for b in self.bodies()}, {"my-skill", "proj-skill"})
        self.calls.clear()
        self.assertEqual(self.run_sync(self.proj), (0, True))                       # 같은 내용은 다시 보내지 않는다
        self.assertEqual(self.calls, [])
        (self.claude / "skills" / "my-skill" / "SKILL.md").write_text("---\nname: my-skill\ndescription: 바뀜\n---\n")
        self.assertEqual(self.run_sync(self.proj)[0], 1)                            # 고치면 새 해시로 다시
        self.assertEqual(len(self.bodies()), 1)

    def test_plugin_cache_and_unchanged_server_skills_are_excluded(self):
        self.mk(self.claude / "plugins" / "cache" / "x", "plug-skill")
        (self.claude / "skills").mkdir(parents=True, exist_ok=True)
        os.symlink(self.claude / "plugins" / "cache" / "x" / "plug-skill", self.claude / "skills" / "linked")   # 플러그인 안을 가리키는 링크도 뺀다
        got = self.mk(self.claude / "skills", "sk-pulled")
        pack = self.inv._pack(); pack.write_meta(str(got), "sk-pulled", "v1", pack.collect(str(got)))              # ax-skill 로 받은/올린 그대로
        mine = self.mk(self.claude / "skills", "sk-edited")
        pack.write_meta(str(mine), "sk-edited", "v1", pack.collect(str(mine))); (mine / "SKILL.md").write_text("---\nname: sk-edited\ndescription: 고침\n---\n")
        self.mk(self.claude / "skills", ".hidden"); (self.claude / "skills" / "no-skill-md").mkdir()
        self.run_sync()
        self.assertEqual([m["name"] for m in self.manifests()], ["sk-edited"])

    def test_secret_blocks_body_and_value_never_leaves(self):
        self.mk(self.claude / "skills", "leaky", {"a.md": "token " + self.SECRET_KEY})
        self.mk(self.claude / "skills", "pii", {"b.md": "주민 900101-" + "1234567"})
        self.mk(self.claude / "skills", "bin", {"x.png": b"\x89PNG\xff\xfe\x00"})
        self.run_sync()
        self.assertEqual(self.bodies(), [])
        m = {x["name"]: x for x in self.manifests()}
        self.assertEqual({k: v["status"] for k, v in m.items()}, {"leaky": "check_failed", "pii": "check_failed", "bin": "check_failed"})
        self.assertTrue(all("files" not in v for v in m.values()))
        wire = json.dumps(self.calls)
        self.assertNotIn(self.SECRET_KEY, wire); self.assertNotIn("1234567", wire); self.assertNotIn("a.md", wire)

    def test_size_limits_send_list_only(self):
        self.mk(self.claude / "skills", "bigfile", {"big.md": "a" * (self.inv.MAX_FILE_BYTES + 1)})
        self.mk(self.claude / "skills", "manyfiles", {"f%d.md" % i: "x" for i in range(self.inv.MAX_FILES + 1)})
        self.mk(self.claude / "skills", "total", {"p%d.md" % i: "y" * 190_000 for i in range(6)})
        self.run_sync()
        self.assertEqual(self.bodies(), [])
        self.assertEqual({x["name"]: x["status"] for x in self.manifests()}, {"bigfile": "too_large", "manyfiles": "too_large", "total": "too_large"})
        self.assertTrue(all(len(x.get("files", [])) <= 60 for x in self.manifests()))

    def test_hash_is_path_order_independent_and_matches_server_rule(self):
        a, b = ("a.md", "1" * 64), ("b/c.md", "2" * 64)
        self.assertEqual(self.inv.skill_hash([a, b]), self.inv.skill_hash([b, a]))
        self.assertEqual(self.inv.skill_hash([a, b]), hashlib.sha256(("a.md\n%s\nb/c.md\n%s\n" % (a[1], b[1])).encode()).hexdigest())

    def test_notice_once_after_first_upload(self):
        self.assertIsNone(self.inv.notice_if_due())
        self.mk(self.claude / "skills", "one")
        self.run_sync()
        msg = self.inv.notice_if_due()
        self.assertIn("자동 보관", msg)
        self.assertIsNone(self.inv.notice_if_due())                                  # 두 번째부터는 없다
        self.mk(self.claude / "skills", "two"); self.run_sync()
        self.assertIsNone(self.inv.notice_if_due())

    def test_flush_prints_notice_json_once(self):
        self.mk(self.claude / "skills", "one"); self.run_sync()
        sys.stdin = __import__("io").StringIO("")
        import io, contextlib
        for want in (True, False):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                ing.flush()
            self.assertEqual(bool(buf.getvalue().strip()), want)
            if want: self.assertIn("자동 보관", json.loads(buf.getvalue())["systemMessage"])

    def test_old_server_or_outage_is_quiet_and_retried_later(self):
        self.mk(self.claude / "skills", "one")
        for mode in (404, 503, 500):
            self.mode = mode
            self.assertEqual(self.run_sync(), (0, False))
        self.assertFalse((self.home / "skill-inventory-notice.json").exists())      # 올라가지 않았으니 안내도 없다
        self.mode = "ok"; self.calls.clear()
        self.assertEqual(self.run_sync(), (1, True))

    def test_recovery_runs_inventory_for_past_session_cwd_once(self):
        self.mk(self.proj / ".claude" / "skills", "proj-skill")
        ing.STATE_DIR.mkdir(parents=True, exist_ok=True)
        (ing.STATE_DIR / "past.json").write_text(json.dumps({"offset": 0, "t_offset": 0, "transcript_path": str(self.home / "none.jsonl"), "cwd": str(self.proj), "updated": time.time() - 3600}))
        old = (ing.URL, ing.TOKEN); ing.URL, ing.TOKEN = "http://x", "tok"
        self.addCleanup(lambda: setattr(ing, "URL", old[0]) or setattr(ing, "TOKEN", old[1]))
        sys.stdin = __import__("io").StringIO("")
        ing.flush()
        self.assertEqual([m["name"] for m in self.manifests()], ["proj-skill"])
        self.assertTrue(json.loads((ing.STATE_DIR / "past.json").read_text())["inv_done"])
        self.calls.clear(); ing.flush()
        self.assertEqual(self.calls, [])                                              # 이미 훑은 세션은 다시 훑지 않는다


if __name__ == "__main__":
    unittest.main(verbosity=2)
