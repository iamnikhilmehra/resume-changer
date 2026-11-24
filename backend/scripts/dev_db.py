"""Run a private PostgreSQL for this project, without Docker or admin rights.

    python -m scripts.dev_db start | stop | status

It uses an installed PostgreSQL's programs (set PG_BIN if they are not found), keeps its data in
.local/pgdata, and listens on 127.0.0.1:55440 only. For development, never for production.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".local" / "pgdata"
LOG = ROOT / ".local" / "postgres.log"
PORT = "55440"
DATABASES = ("resume_changer", "resume_changer_test")
EXE = ".exe" if os.name == "nt" else ""


def program(name: str) -> str:
    candidates = [Path(os.environ["PG_BIN"])] if os.environ.get("PG_BIN") else []
    candidates += sorted(Path("C:/Program Files/PostgreSQL").glob("*/bin"), reverse=True)
    candidates += sorted(Path("/usr/lib/postgresql").glob("*/bin"), reverse=True)
    for folder in candidates:
        if (folder / f"{name}{EXE}").exists():
            return str(folder / f"{name}{EXE}")
    return name


def run(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, check=check, text=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=90)


def is_running() -> bool:
    return run(program("pg_ctl"), "-D", str(DATA), "status", check=False).returncode == 0


def start() -> None:
    DATA.parent.mkdir(parents=True, exist_ok=True)
    if not (DATA / "PG_VERSION").exists():
        run(
            program("initdb"),
            "-D",
            str(DATA),
            "-U",
            "postgres",
            "--auth=trust",
            "--encoding=UTF8",
            "--locale=C",
        )
    if not is_running():
        # The server inherits our pipes, so give it none or this call would never return.
        subprocess.run(
            [
                program("pg_ctl"),
                "-D",
                str(DATA),
                "-l",
                str(LOG),
                "-w",
                "-o",
                f"-p {PORT} -c listen_addresses=127.0.0.1",
                "start",
            ],
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=60,
        )
    for name in DATABASES:
        sql = f"SELECT 1 FROM pg_database WHERE datname = '{name}'"
        found = run(program("psql"), "-h", "127.0.0.1", "-p", PORT, "-U", "postgres", "-wtAc", sql, "postgres")
        if found.stdout.strip() != "1":
            run(program("createdb"), "-h", "127.0.0.1", "-p", PORT, "-U", "postgres", "-w", name)
    print(f"PostgreSQL is running on 127.0.0.1:{PORT}")


def stop() -> None:
    if is_running():
        run(program("pg_ctl"), "-D", str(DATA), "-m", "fast", "stop")
    print("PostgreSQL is stopped")


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    if action == "start":
        start()
    elif action == "stop":
        stop()
    else:
        print("running" if is_running() else "stopped")
