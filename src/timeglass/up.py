"""Run the API and one worker together. Nothing else has to be installed or started."""

import asyncio
import signal
import socket
import threading
import time
import webbrowser

import uvicorn

from timeglass.api import create_app, dashboard_dir
from timeglass.database import Repository, open_repository, sqlite_path
from timeglass.settings import data_dir, database_url
from timeglass.storage import ArtifactStore
from timeglass.worker import run_forever, worker_lock

DEFAULT_PORT = 8765


def answers(port: int) -> bool:
    """Windows lets us bind 127.0.0.1 over a program that listens on every address."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.2)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def pick_socket(port: int | None) -> socket.socket:
    """Bind now, so the printed address is always the one in use."""
    for candidate in range(DEFAULT_PORT, DEFAULT_PORT + 20) if port is None else [port]:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # Windows would otherwise let two programs share the port.
        option = getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR)
        sock.setsockopt(socket.SOL_SOCKET, option, 1)
        try:
            if candidate and answers(candidate):
                raise OSError("another program answers on this port")
            sock.bind(("127.0.0.1", candidate))
            sock.listen()  # On Linux, only a listening socket keeps others off the port.
            return sock
        except OSError:
            sock.close()
    if port is None:
        raise ValueError(f"ports {DEFAULT_PORT} to {DEFAULT_PORT + 19} are all in use; choose one with --port")
    raise ValueError(f"port {port} is already in use")


class WorkerThread(threading.Thread):
    def __init__(self, repo: Repository, store: ArtifactStore) -> None:
        super().__init__(name="timeglass-worker", daemon=True)
        self.repo, self.store = repo, store
        self.loop = asyncio.new_event_loop()
        self.task = self.loop.create_task(run_forever(repo, store))

    def run(self) -> None:
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self.task)
        except asyncio.CancelledError:
            pass
        finally:
            self.loop.run_until_complete(self.loop.shutdown_asyncgens())
            self.loop.close()

    def stop(self) -> None:
        """Cancelling the task also kills the running check; the job resumes on the next start."""
        if self.is_alive():
            self.loop.call_soon_threadsafe(self.task.cancel)
            self.join(20)


def _interrupt(signum: int, frame: object) -> None:
    raise KeyboardInterrupt


def run(port: int | None = None, browser: bool = True) -> None:
    url = database_url()
    with worker_lock(url):
        repo = open_repository(url)
        repo.healthy()
        repo.release_running()
        store = ArtifactStore(data_dir())
        sock = pick_socket(port)
        address = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(create_app(repo, store), log_level="warning", timeout_graceful_shutdown=2)
        )

        def announce() -> None:
            while not server.started:
                if server.should_exit:
                    return
                time.sleep(0.05)
            path = sqlite_path(url)
            print(f"Timeglass is running at {address}", flush=True)
            print(f"Recordings: {path.parent if path else 'PostgreSQL'}", flush=True)
            if not (dashboard_dir() / "index.html").is_file():
                print("The dashboard is not built. Run pnpm build in the repository.", flush=True)
            print("Press Ctrl+C to stop.", flush=True)
            if browser:
                webbrowser.open(address)

        # uvicorn re-raises the signal after it stops; turn that into normal cleanup.
        for name in ("SIGTERM", "SIGBREAK"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), _interrupt)
        worker = WorkerThread(repo, store)
        threading.Thread(target=announce, daemon=True).start()
        worker.start()
        try:
            server.run(sockets=[sock])
        except KeyboardInterrupt:
            pass
        finally:
            server.should_exit = True
            worker.stop()
            sock.close()
            repo.engine.dispose()


