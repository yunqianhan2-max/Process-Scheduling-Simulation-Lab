import json
import subprocess
from pathlib import Path
from typing import Any


TASK_DIR = Path(__file__).resolve().parent
REPO_ROOT = TASK_DIR.parents[1]
EVALUATOR = TASK_DIR / "engine_eval.cjs"


class A2EngineBridge:
    def __init__(self) -> None:
        self._process: subprocess.Popen[str] | None = None

    def __enter__(self) -> "A2EngineBridge":
        self._process = subprocess.Popen(
            ["node", str(EVALUATOR)],
            cwd=REPO_ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        ready = self._read_response()
        if ready.get("ready") is not True:
            self.close()
            raise RuntimeError("A2 engine evaluator did not become ready")
        return self

    def evaluate_many(self, weights: list[float]) -> list[dict[str, Any]]:
        if self._process is None or self._process.stdin is None:
            raise RuntimeError("A2 engine bridge is not running")
        self._process.stdin.write(json.dumps({"weights": weights}) + "\n")
        self._process.stdin.flush()
        response = self._read_response()
        if response.get("ok") is not True:
            raise ValueError(response.get("error", "A2 engine evaluation failed"))
        return response["evaluations"]

    def _read_response(self) -> dict[str, Any]:
        if self._process is None or self._process.stdout is None:
            raise RuntimeError("A2 engine bridge is not running")
        line = self._process.stdout.readline()
        if not line:
            details = ""
            if self._process.stderr is not None:
                details = self._process.stderr.read().strip()
            raise RuntimeError(f"A2 engine evaluator stopped unexpectedly: {details}")
        return json.loads(line)

    def close(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        error = ""
        try:
            if process.stdin is not None and not process.stdin.closed:
                process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.stderr is not None:
                error = process.stderr.read().strip()
            if process.returncode not in (0, None):
                raise RuntimeError(f"A2 engine evaluator failed: {error}")
        finally:
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None and not stream.closed:
                    stream.close()

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()
