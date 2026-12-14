"""0.7.2 훅 시간 상한 시험(합성 데이터만, 가짜 서버는 127.0.0.1). 세션 이름·합성 값은 ax-verify- 로 시작한다.
진짜 ~/.ax 는 건드리지 않는다(AX_STATE_DIR·AX_QUEUE_DIR·HOME 모두 임시 폴더)."""
import importlib.util, json, os, pathlib, shutil, socketserver, subprocess, sys, tempfile, threading, time, unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("bench_hooks", str(HERE / "bench_hooks.py"))
bh = importlib.util.module_from_spec(spec); spec.loader.exec_module(bh)
LIMIT = 30   # 훅 제한(초)


class _Status(socketserver.BaseRequestHandler):
    code = 413
    def handle(self):
        try:
            self.request.recv(1 << 20)
            body = b'{"error":"x"}'
            self.request.sendall(b"HTTP/1.1 %d X\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % (self.code, len(body), body))
        except Exception:
            pass


def status_handler(code):
    return type("H", (_Status,), {"code": code})


class HookLimits(unittest.TestCase):
    def test_post_hang_server_bounded(self):
        r = bh.hook_stop(bh.serve(bh._Hang))
        self.assertLess(r[0], 26); self.assertEqual(r[1], 0)

    def test_session_end_hang_server_bounded_with_inventory(self):
        r = bh.hook_stop(bh.serve(bh._Hang), end=True)
        self.assertLess(r[0], 28); self.assertEqual(r[1], 0)

    def test_slow_drip_server_bounded(self):
        r = bh.hook_stop(bh.serve(bh._Drip))
        self.assertLess(r[0], 25)

    def test_flush_closed_port_queue_20_fast(self):
        r = bh.flush_q(bh.closed_port(), 20)
        self.assertLess(r[0], 9); self.assertEqual(r[2], 20)   # 한 번 실패하면 멈춘다, 파일은 그대로 남는다

    def test_flush_closed_port_queue_100_fast(self):
        r = bh.flush_q(bh.closed_port(), 100)
        self.assertLess(r[0], 9); self.assertEqual(r[2], 100)

    def test_flush_hang_server_queue_20_within_budget(self):
        r = bh.flush_q(bh.serve(bh._Hang), 20)
        self.assertLess(r[0], 14); self.assertEqual(r[2], 20)

    def test_flush_quarantines_permanent_rejects(self):
        for code in (413, 400):
            url = bh.serve(status_handler(code))
            tmp = bh.tmpdir()
            for i in range(3):
                (tmp / "queue" / ("ax-verify-%d.json" % i)).write_text(json.dumps({"events": []}))
            r = bh.run("flush", url, tmp)
            self.assertEqual(r[1], 0); self.assertLess(r[0], 8)
            self.assertEqual(list((tmp / "queue").glob("*.json")), [])
            self.assertEqual(len(list((tmp / "queue" / "quarantine").glob("*.json"))), 3)
            shutil.rmtree(tmp, ignore_errors=True)

    def test_flush_keeps_files_on_server_error_and_auth_error(self):
        for code in (500, 401):
            url = bh.serve(status_handler(code))
            tmp = bh.tmpdir()
            for i in range(3):
                (tmp / "queue" / ("ax-verify-%d.json" % i)).write_text(json.dumps({"events": []}))
            bh.run("flush", url, tmp)
            self.assertEqual(len(list((tmp / "queue").glob("*.json"))), 3)   # 격리하지 않고 다음에 다시 시도
            self.assertFalse((tmp / "queue" / "quarantine").exists())
            shutil.rmtree(tmp, ignore_errors=True)

    def test_first_stop_large_transcript_stays_in_budget_and_resumes(self):
        # 서버가 요청마다 0.5초 걸리는 상황에서 큰 기록(합성 60MB)의 첫 Stop 이 시간 예산 안에 끝나고, 다음 Stop 이 이어 보낸다.
        class Slow(bh._Ok):
            def handle(self):
                time.sleep(0.5); super().handle()
        url = bh.serve(Slow)
        tmp = bh.tmpdir(); sid = "ax-verify-bench-big"
        tp = tmp / "t.jsonl"; bh.transcript(tp, sid, 60 * 1024 * 1024 // 2200, pad=1500)
        size = tp.stat().st_size
        hook = {"transcript_path": str(tp), "session_id": sid, "cwd": str(tmp)}
        r1 = bh.run("usage-sync", url, tmp, hook)
        st1 = json.loads((tmp / "state" / (sid + ".json")).read_text())
        self.assertLess(r1[0], 26)
        self.assertLess(st1["t_offset"], size)           # 첫 Stop 에서는 다 못 보냈다
        self.assertGreater(st1["t_offset"], 0)
        r2 = bh.run("usage-sync", url, tmp, hook)
        st2 = json.loads((tmp / "state" / (sid + ".json")).read_text())
        self.assertGreater(st2["t_offset"], st1["t_offset"])   # 다음 Stop 이 이어서 보냈다
        self.assertLess(r2[0], 26)
        shutil.rmtree(tmp, ignore_errors=True)

    def test_no_data_loss_when_server_down_then_up(self):
        tmp = bh.tmpdir(); sid = "ax-verify-bench-loss"
        tp = tmp / "t.jsonl"; bh.transcript(tp, sid, 50, pad=100)
        hook = {"transcript_path": str(tp), "session_id": sid, "cwd": str(tmp)}
        bh.run("usage-sync", bh.closed_port(), tmp, hook)
        bh.run("flush", bh.serve(bh._Ok), tmp)
        self.assertEqual(list((tmp / "queue").glob("*.json")), [])
        shutil.rmtree(tmp, ignore_errors=True)


class NoPython(unittest.TestCase):
    def test_silent_exit_when_python_missing(self):
        d = pathlib.Path(tempfile.mkdtemp(prefix="ax-verify-nopy-"))
        for t in ("bash", "dirname", "env"):
            p = shutil.which(t)
            if p:
                os.symlink(p, d / t)
        env = {"PATH": str(d), "HOME": str(d)}
        p = subprocess.run([shutil.which("bash"), str(HERE.parent / "scripts" / "run-py.sh"), "ax-ingest.py", "flush"], env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        p = subprocess.run([shutil.which("bash"), str(HERE.parent / "scripts" / "run-py.sh"), "ax-login.py", "--status"], env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(p.returncode, 1)   # 사람이 직접 부르는 스크립트는 그대로 안내한다
        shutil.rmtree(d, ignore_errors=True)


class Jwt(unittest.TestCase):
    def test_jwt_redacted(self):
        spec = importlib.util.spec_from_file_location("ing2", str(HERE.parent / "scripts" / "ax-ingest.py"))
        os.environ.setdefault("AX_INGEST_URL", "http://127.0.0.1:9"); os.environ.setdefault("AX_INGEST_TOKEN", "x")
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        jwt = "eyJ" + "a" * 20 + "." + "eyJ" + "b" * 30 + "." + "c" * 30
        out = m.redact("토큰 %s 끝, 서명없음 %s. 버전 v1.2.3 과 eyJ 짧음" % (jwt, "eyJ" + "a" * 12 + "." + "b" * 12 + "."))
        self.assertNotIn("eyJaaaa", out); self.assertIn("v1.2.3", out); self.assertIn("eyJ 짧음", out)
        self.assertEqual(out.count("[REDACTED]"), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
