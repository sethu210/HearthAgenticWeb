"""ARC-TOP-003 / T-805: run_all.py restarts an exited process, with a limit."""

from scripts import run_all


class FakePopen:
    def __init__(self, code=None):
        self.code = code

    def poll(self):
        return self.code


def make(tmp_path, monkeypatch, code):
    monkeypatch.setattr(run_all, "LOG_DIR", tmp_path)
    return run_all.Proc("site-hearth", ["x"], {}, "http://127.0.0.1:8080/health", popen=FakePopen(code))


def test_arc_top_003_running_process_left_alone(tmp_path, monkeypatch):
    proc = make(tmp_path, monkeypatch, None)
    assert run_all.supervise([proc], restart=lambda *a, **k: 1 / 0) is None


def test_arc_top_003_exited_process_logged_and_restarted(tmp_path, monkeypatch):
    proc = make(tmp_path, monkeypatch, 4294967295)
    started = []
    def restart(p, append):
        started.append(append)
        p.popen = FakePopen(None)
    assert run_all.supervise([proc], restart=restart, ready=lambda procs: []) is None
    assert started == [True] and proc.restarts == 1
    assert "site-hearth exited (4294967295)" in (tmp_path / "site-hearth.log").read_text(encoding="utf-8")


def test_arc_top_003_stops_after_max_restarts_or_no_comeback(tmp_path, monkeypatch):
    proc = make(tmp_path, monkeypatch, 1)
    proc.restarts = run_all.MAX_RESTARTS
    assert "Stopping" in run_all.supervise([proc], restart=lambda *a, **k: None)
    proc = make(tmp_path, monkeypatch, 1)
    assert "did not come back" in run_all.supervise([proc], restart=lambda p, append: None,
                                                    ready=lambda procs: [p.name for p in procs])
