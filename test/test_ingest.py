"""ax-ingest.py 의 사용량 추출 단위 시험(합성 데이터만, 서버 연결 없음)."""
import importlib.util, json, os, pathlib, sys, tempfile, unittest

os.environ["AX_INGEST_URL"] = "http://127.0.0.1:9"   # 연결하지 않는다(주소·토큰만 채워 로그인 조회를 건너뜀)
os.environ["AX_INGEST_TOKEN"] = "unit-test"
os.environ["AX_STATE_DIR"] = tempfile.mkdtemp()   # 시험이 진짜 ~/.ax 를 건드리지 않게 한다
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ax_ingest", str(HERE.parent / "scripts" / "ax-ingest.py"))
ing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ing)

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
            self.assertEqual(len(calls), 1)                                 # 첫 실패 뒤로는 서버를 부르지 않고 큐에만 쌓는다
            self.assertGreater(len(list(ing.QUEUE.glob("*.json"))), 3)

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
