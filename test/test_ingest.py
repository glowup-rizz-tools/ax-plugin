"""ax-ingest.py 의 사용량 추출 단위 시험(합성 데이터만, 서버 연결 없음)."""
import importlib.util, json, os, pathlib, sys, tempfile, unittest

os.environ["AX_INGEST_URL"] = "http://127.0.0.1:9"   # 연결하지 않는다(주소·토큰만 채워 로그인 조회를 건너뜀)
os.environ["AX_INGEST_TOKEN"] = "unit-test"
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
            self.assertEqual([len(p["events"]) for p in sent if "events" in p], [200, 200, 50])
            self.assertEqual(sum(1 for p in sent if p.get("kind") == "transcript"), 1)
            self.assertEqual(len(list(pathlib.Path(q).glob("*.json"))), 4)  # 사용량 3 + 원문 1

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

    def test_usage_sync_incremental(self):
        sent = []
        ing.post = lambda p: (sent.append(p) or {"ok": True})
        with tempfile.TemporaryDirectory() as q:
            ing.STATE_DIR = pathlib.Path(q) / "state"
            f = pathlib.Path(q) / "t.jsonl"
            hook = lambda: __import__("io").StringIO(json.dumps({"session_id": SID, "transcript_path": str(f)}))
            f.write_text(asst("a", usage=U(1, 1)) + "\n" + asst("b", usage=U(2, 2)) + "\n", encoding="utf8")
            sys.stdin = hook(); ing.usage_sync()
            self.assertEqual([e["provider_request_id"] for p in sent for e in p["events"]], ["a", "b"])
            sent.clear()
            sys.stdin = hook(); ing.usage_sync()   # 새 줄 없음 -> 보내지 않음
            self.assertEqual(sent, [])
            with open(f, "a", encoding="utf8") as h:
                h.write(asst("c", usage=U(3, 3)) + "\n" + asst("d", usage=U(4, 4)))  # 마지막 줄은 아직 덜 쓰임
            sys.stdin = hook(); ing.usage_sync()
            self.assertEqual([e["provider_request_id"] for p in sent for e in p["events"]], ["c"])
            self.assertFalse(any(p.get("kind") == "transcript" for p in sent))


if __name__ == "__main__":
    unittest.main(verbosity=2)
