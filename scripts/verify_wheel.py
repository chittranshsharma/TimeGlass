"""Install the built wheel in a clean environment and complete the whole story with `timeglass up`."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = sys.platform == "win32"


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="timeglass-wheel-", ignore_cleanup_errors=True) as directory:
        work = Path(directory)
        subprocess.run(["uv", "build", "--wheel", "--out-dir", str(work / "wheel")], cwd=ROOT, check=True)
        wheel = next((work / "wheel").glob("*.whl"))
        names = zipfile.ZipFile(wheel).namelist()
        assert "timeglass/web/index.html" in names, "build the dashboard first: pnpm build"
        assert "timeglass/migrations/env.py" in names
        assert not any(name.endswith(".map") for name in names)
        # The caller may point uv at another environment; this one must be clean.
        env = {key: value for key, value in os.environ.items() if key not in {"VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "PYTHONPATH"} and not key.startswith("TIMEGLASS_")}
        subprocess.run(["uv", "venv", "--python", "3.12", str(work / "env")], env=env, check=True)
        python = work / "env" / ("Scripts/python.exe" if WINDOWS else "bin/python")
        subprocess.run(["uv", "pip", "install", "--python", str(python), str(wheel)], env=env, check=True)
        started = time.perf_counter()
        process = subprocess.Popen(
            [str(python.with_name("timeglass.exe" if WINDOWS else "timeglass")), "up", "--no-browser"],
            cwd=work, env={**env, "TIMEGLASS_HOME": str(work / "home")}, text=True, stdout=subprocess.PIPE,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0,
        )
        try:
            assert process.stdout is not None
            match = re.search(r"http://\S+", process.stdout.readline())
            assert match, "timeglass up did not start"
            print(f"{match.group()} ready after {time.perf_counter() - started:.1f} s")
            subprocess.run([sys.executable, str(ROOT / "scripts/smoke_stack.py"), "--url", match.group()], check=True)
            process.send_signal(signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGINT)
            process.wait(30)
        finally:
            process.kill()
        print(f"{wheel.name}: installed, started, completed the story and stopped cleanly")


if __name__ == "__main__":
    main()
