"""Prepare a synthetic QA database in a loopback-only local Docker PostgreSQL instance."""

import argparse
import getpass
import os
from pathlib import Path
import re
import subprocess
import sys
from textwrap import dedent


BACKEND = Path(__file__).resolve().parents[1]
DATABASE_PATTERN = re.compile(r"agrc_qa_[a-z0-9_]{1,48}")


def qa_database(value: str) -> str:
    if not DATABASE_PATTERN.fullmatch(value):
        raise argparse.ArgumentTypeError("Use an isolated name such as agrc_qa_feature_257.")
    return value


def local_environment(database: str, port: int, password: str, frontend_port: int) -> dict:
    return {
        **os.environ,
        "DB_HOST": "127.0.0.1",
        "DB_PORT": str(port),
        "DB_NAME": qa_database(database),
        "DB_USER": "postgres",
        "DB_PASSWORD": password,
        "DB_SSLMODE": "disable",
        "APP_ENVIRONMENT": "development",
        "AUTH_MIRROR_LOCAL_IDENTITIES": "true",
        "INTERVIEW_DATA_MODE": "synthetic",
        "MS365_DATA_MODE": "disabled",
        # Retain only ordinary Supabase Auth; block privileged remote identity operations.
        "SUPABASE_SECRET_KEY": "local-qa-disabled",
        "SMTP_HOST": "127.0.0.1",
        "SMTP_PORT": "1",
        "AGRC_OLLAMA_HOST": "http://127.0.0.1:11434",
        "APP_BASE_URL": f"http://localhost:{frontend_port}",
        "PYTHONUTF8": "1",
    }


def docker(*args: str, capture: bool = False, input_text: str | None = None) -> str:
    result = subprocess.run(
        ["docker", *args],
        check=True,
        text=True,
        encoding="utf-8",
        capture_output=capture,
        input=input_text,
    )
    return result.stdout.strip() if capture else ""


def docker_preflight(parser: argparse.ArgumentParser, *args: str) -> str:
    """Fail before touching a database if the selected Docker target is unavailable."""
    try:
        return docker(*args, capture=True)
    except FileNotFoundError:
        parser.error("Docker CLI not found. Install Docker and ensure it is on PATH.")
    except subprocess.CalledProcessError:
        parser.error(
            f"Docker {args[0]} failed. Ensure Docker is running and the selected "
            "PostgreSQL container exists and is ready."
        )


def backend_command(env: dict, *args: str) -> None:
    subprocess.run([sys.executable, *args], cwd=BACKEND, env=env, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=qa_database)
    parser.add_argument("--container", default="agrc-test-postgres")
    parser.add_argument("--db-port", type=int, default=15432)
    parser.add_argument("--frontend-port", type=int, default=4181)
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--reuse", action="store_true", help="Explicitly reuse an existing QA DB.")
    parser.add_argument("--serve", action="store_true", help="Start Uvicorn after setup.")
    parser.add_argument("--admin-user-id", help="Existing verified test identity UUID.")
    parser.add_argument("--admin-email", help="Email of that verified test identity.")
    args = parser.parse_args()
    if bool(args.admin_user_id) != bool(args.admin_email):
        parser.error("Provide both admin identity arguments or neither.")
    if args.admin_user_id and not args.reuse:
        parser.error("Sign in once before bootstrapping an admin, then use --reuse.")
    for port in (args.db_port, args.frontend_port, args.api_port):
        if not 1 <= port <= 65535:
            parser.error("Ports must be between 1 and 65535.")

    import psycopg
    from psycopg import sql

    binding = docker_preflight(parser, "port", args.container, "5432/tcp")
    if binding != f"127.0.0.1:{args.db_port}":
        parser.error("Docker PostgreSQL must be published only on the specified IPv4 loopback port.")
    password = getpass.getpass("Local Docker PostgreSQL password: ")
    if not password:
        parser.error("A nonempty local database password is required.")
    env = local_environment(args.database, args.db_port, password, args.frontend_port)
    connection = {
        "host": "127.0.0.1",
        "port": args.db_port,
        "user": "postgres",
        "password": password,
        "sslmode": "disable",
        "connect_timeout": 5,
    }
    # Confirm TCP really reaches the selected local container before creating anything.
    container_system_identifier = docker_preflight(
        parser,
        "exec", args.container, "psql", "-U", "postgres", "-d", "postgres", "-Atc",
        "SELECT system_identifier FROM pg_control_system()",
    )
    with psycopg.connect(**connection, dbname="postgres", autocommit=True) as conn:
        server_system_identifier = conn.execute("SELECT system_identifier FROM pg_control_system()").fetchone()[0]
        if str(server_system_identifier) != container_system_identifier:
            parser.error("TCP endpoint does not match the selected Docker PostgreSQL server.")
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (args.database,)
        ).fetchone()
        if exists and not args.reuse:
            parser.error("QA database already exists. Use a fresh name or explicitly pass --reuse.")
        if not exists:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(args.database)))

    with psycopg.connect(**connection, dbname=args.database) as conn:
        marker = conn.execute("SELECT to_regclass('auth.schema_migrations')").fetchone()[0]
        if marker is not None:
            parser.error("Refusing to initialize a database with a real Supabase Auth schema.")
        if conn.execute("SELECT current_database()").fetchone()[0] != args.database:
            parser.error("Unexpected database target.")

    # Validate the application's effective target, not merely the shell variables.
    backend_command(
        env,
        "-c",
        dedent("""
            import os
            from app.core.config import get_settings
            from app.db.session import get_engine

            s = get_settings()
            if (s.db_host, s.db_port, s.db_name, s.db_user, s.db_sslmode) != (
                "127.0.0.1", int(os.environ["DB_PORT"]), os.environ["DB_NAME"],
                "postgres", "disable",
            ):
                raise SystemExit("Unexpected effective application DB settings.")
            if (
                s.app_environment != "development"
                or s.interview_data_mode != "synthetic"
                or not s.auth_mirror_local_identities
                or s.ms365_data_mode != "disabled"
                or s.supabase_secret_key is None
                or s.supabase_secret_key.get_secret_value() != "local-qa-disabled"
                or s.smtp_host != "127.0.0.1"
            ):
                raise SystemExit("Unexpected effective QA security settings.")
            with get_engine().connect() as conn:
                if conn.exec_driver_sql("SELECT current_database()").scalar_one() != s.db_name:
                    raise SystemExit("Unexpected actual database target.")
        """),
    )
    stub = (BACKEND / "tests/sql/supabase_auth_stub.sql").read_text(encoding="utf-8")
    docker(
        "exec", "-i", args.container, "psql", "-U", "postgres", "-d", args.database,
        "-v", "ON_ERROR_STOP=1", input_text=stub,
    )
    backend_command(env, "-m", "alembic", "upgrade", "head")
    backend_command(env, "-m", "alembic", "current")
    backend_command(env, "-m", "app.cli", "init-interview-checkpointer")
    print(f"Local synthetic QA database ready: {args.database}", flush=True)
    if args.admin_user_id:
        backend_command(
            env, "-m", "app.cli", "bootstrap-admin", "--user-id", args.admin_user_id,
            "--email", args.admin_email,
        )
    if args.serve:
        backend_command(
            env, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
            "--port", str(args.api_port),
        )


if __name__ == "__main__":
    main()
