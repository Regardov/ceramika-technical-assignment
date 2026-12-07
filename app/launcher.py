"""Start the local API and open its Swagger page."""

import json
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.request import urlopen

from alembic import command
from alembic.config import Config
from alembic.util.exc import CommandError
from sqlalchemy.exc import SQLAlchemyError

from app.config import ENV_FILE, database_url

HOST = "127.0.0.1"
PORT = 8000
BASE_URL = f"http://{HOST}:{PORT}"
SWAGGER_URL = f"{BASE_URL}/docs"


def api_ready() -> bool:
    try:
        with urlopen(f"{BASE_URL}/api/health", timeout=1) as response:
            result = json.load(response)
    except (OSError, ValueError):
        return False

    return isinstance(result, dict) and result.get("data") == {"status": "online"}


def start_local_postgres() -> None:
    url = database_url()
    local_app_data = os.environ.get("LOCALAPPDATA")
    if (
        not local_app_data
        or url.host not in ("127.0.0.1", "localhost")
        or url.port != 55445
    ):
        return

    local_installation = Path(local_app_data) / "CeramikaTechnical"
    data_directory = local_installation / "postgres"
    if not (data_directory / "PG_VERSION").is_file():
        return

    pg_ctl = shutil.which("pg_ctl.exe")
    if pg_ctl is None:
        installed = Path("D:/PostgreSQL/18/bin/pg_ctl.exe")
        if not installed.is_file():
            raise RuntimeError(
                "Укажите папку bin PostgreSQL в PATH, чтобы запустить локальную базу."
            )
        pg_ctl = str(installed)

    status = subprocess.run(
        [pg_ctl, "-D", str(data_directory), "status"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if status.returncode != 0:
        subprocess.run(
            [
                pg_ctl,
                "-D",
                str(data_directory),
                "-l",
                str(local_installation / "postgres.log"),
                "-w",
                "-t",
                "20",
                "start",
            ],
            check=True,
        )


def show_swagger() -> None:
    print(f"Swagger: {SWAGGER_URL}", flush=True)
    webbrowser.open(SWAGGER_URL)


def main() -> int:
    if api_ready():
        show_swagger()
        return 0

    try:
        start_local_postgres()
        command.upgrade(Config(str(ENV_FILE.parent / "alembic.ini")), "head")
    except (RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    except (CommandError, OSError, SQLAlchemyError, subprocess.CalledProcessError):
        print(
            "Проверьте запуск PostgreSQL и параметры подключения в .env.",
            file=sys.stderr,
        )
        return 1

    # A previous Uvicorn process may become available when PostgreSQL starts.
    if api_ready():
        show_swagger()
        return 0

    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            HOST,
            "--port",
            str(PORT),
        ]
    )
    try:
        deadline = time.monotonic() + 20
        while server.poll() is None and time.monotonic() < deadline:
            if api_ready():
                show_swagger()
                return server.wait()
            time.sleep(0.25)

        print(
            f"Uvicorn не запустился на порту {PORT}. Проверьте сообщения выше.",
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        if server.poll() is None:
            server.terminate()
            server.wait()


if __name__ == "__main__":
    raise SystemExit(main())
