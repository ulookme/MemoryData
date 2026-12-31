"""Cross-check the synthetic CLI against MemoryData's actual ingestion helper.

Run with the proposed example present in MemoryData. The CLI results are
regenerated in memory. Two unused model/data imports are stubbed.
PyYAML and tqdm are required. No provider or model is called.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT / "MemoryData")
sys.path.insert(0, os.getcwd())

from benchmark.microbenchmarks.loader import load_workload

with patch.dict(sys.modules, {"utils.agent": Mock(), "utils.conversation_creator": Mock()}):
    from utils.initialization import _memorize_context_chunks as ingest


def validate_controls(controls):
    expected = {
        ("clean", "append"),
        ("before_write", "append"),
        ("lost_ack", "append"),
        ("lost_ack", "session_id"),
    }
    if len(controls) != len(expected) or {(c["case"], c["policy"]) for c in controls} != expected:
        raise ValueError("Expected each of the four retry scenarios exactly once")


def fresh_controls():
    output = subprocess.check_output(
        [sys.executable, "-B", "-S", "-m", "benchmark.microbenchmarks.revision_retry"],
        text=True,
    )
    controls = [json.loads(line) for line in output.splitlines()]
    validate_controls(controls)
    return controls


class Transport:
    def __init__(self, case, policy):
        self.case = case
        self.policy = policy
        self.rows = []
        self.attempts = []
        self.before = None

    def send_message(self, chunk, memorizing, context_id):
        assert memorizing and context_id == 0
        key, date, message = chunk
        first = key == "s06" and key not in self.attempts
        self.attempts.append(key)
        if first:
            self.before = self.read()
            if self.case == "before_write":
                raise TimeoutError("synthetic transport failed before write")
        if self.policy == "append" or key not in self.ids:
            self.rows.append(chunk)
        if first and self.case == "lost_ack":
            raise TimeoutError("synthetic acknowledgement lost after write")

    @property
    def ids(self):
        return [r[0] for r in self.rows]

    def read(self):
        return [m.split("=", 1)[1] for _, _, m in self.rows if m.startswith("meeting=")][-1]


def verify(row, control):
    agent = Transport(control["case"], control["policy"])
    sessions = list(zip(row["haystack_session_ids"], row["haystack_dates"],
                        [s[0]["content"] for s in row["haystack_sessions"]], strict=True))
    assert sessions[2][2] == sessions[7][2] and sessions[2][0] != sessions[7][0]
    saved, answers, retries = [0], [], []
    for cp in row["checkpoints"]:
        prefix = sessions[:cp["end_session_index"] + 1]
        for _ in range(2):
            try:
                with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                    ingest(agent, prefix, 0, 1, start_chunk_index=saved[-1],
                           checkpoint_interval=5, checkpoint_callback=saved.append)
                break
            except TimeoutError:
                retries.append(saved[-1])
        else:
            raise RuntimeError("retry failed")
        answers.append(agent.read())
    assert saved == [0, 5, 6, 7, 8, 9, 10]
    actual = dict(case=agent.case, policy=agent.policy, attempts=agent.attempts, resume_at=retries,
                  stored_ids=agent.ids, stored_rows=len(agent.rows), duplicate_writes=len(agent.rows)-len(set(agent.ids)),
                  correction_copies=agent.ids.count("s06"), before=agent.before, answers=answers)
    assert control == actual, (control, actual)
    return dict(**actual, checkpoints=saved)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    history, = load_workload("revision_tracking", Path("benchmark/microbenchmarks/fixtures"))
    for control in fresh_controls():
        print(json.dumps(verify(history, control)))
