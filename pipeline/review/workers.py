"""workers.py (#227): the review server's background work, and its orderly end.

    start(work, ...)    runs it in a thread of its own; refused (False) once the server is closing
    hold(name, process) keeps the process that a worker waits for, so that closing can stop it; one that comes after closing is stopped at once
    closing()           whether the server is closing: a worker asks before it starts something, and before it publishes a result
    close()             refuses new work and stops the processes
    join(limit)         waits for the workers, `limit` seconds for all of them together

The server closes, joins, and only then removes the folder that the workers write to.
"""
import subprocess
import threading
import time
from collections.abc import Callable
from typing import Any

STOP_WAIT = 5                    # seconds a process has to end after it was told to


class Workers:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._threads: list[threading.Thread] = []
        self._processes: dict[str, list[subprocess.Popen]] = {}

    def start(self, work: Callable[..., None], *args: Any) -> bool:
        with self._lock:
            if self._closed.is_set():
                return False
            thread = threading.Thread(target=work, args=args, daemon=True)
            self._threads = [t for t in self._threads if t.is_alive()] + [thread]
            thread.start()                       # inside the lock, so that join() never meets a thread that has not started
        return True

    def hold(self, name: str, process: subprocess.Popen) -> None:
        with self._lock:
            running = [p for p in self._processes.get(name, []) if p.poll() is None]
            self._processes[name] = running + [process]
            closed = self._closed.is_set()
        if closed:
            process.terminate()

    def closing(self) -> bool:
        return self._closed.is_set()

    def close(self) -> None:
        with self._lock:
            self._closed.set()
            processes = [p for held in self._processes.values() for p in held if p.poll() is None]
        for process in processes:
            process.terminate()
        end = time.monotonic() + STOP_WAIT
        for process in processes:
            try:
                process.wait(max(0.1, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                process.kill()

    def join(self, limit: float) -> bool:
        """Whether every worker has ended."""
        with self._lock:
            threads = [t for t in self._threads if t is not threading.current_thread()]
        end = time.monotonic() + limit
        for thread in threads:
            thread.join(max(0.0, end - time.monotonic()))
        return not any(thread.is_alive() for thread in threads)
