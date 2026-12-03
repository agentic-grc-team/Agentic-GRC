import argparse
import base64
from uuid import UUID

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.models import User
from app.db.session import get_engine


def generate_report_signing_key() -> int:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    raw_key = Ed25519PrivateKey.generate().private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    print(f"REPORT_SIGNING_PRIVATE_KEY={base64.b64encode(raw_key).decode('ascii')}")
    return 0


def bootstrap_platform_admin(user_id: UUID, email: EmailStr) -> int:
    normalized_email = str(email).strip().lower()
    with Session(get_engine()) as session:
        with session.begin():
            auth_user = session.execute(
                text("SELECT email, email_confirmed_at FROM auth.users WHERE id = :user_id"),
                {"user_id": user_id},
            ).one_or_none()
            if auth_user is None or auth_user.email_confirmed_at is None:
                print("The Supabase Auth user must exist and have a confirmed email.")
                return 1
            if str(auth_user.email).strip().lower() != normalized_email:
                print("The supplied email does not match the Supabase Auth user.")
                return 1

            existing_admin = session.scalar(select(User.id).where(User.is_platform_admin.is_(True)).limit(1))
            if existing_admin is not None:
                print("A platform administrator already exists. No changes were made.")
                return 1

            admin = session.get(User, user_id)
            if admin is None:
                conflicting_user = session.scalar(
                    select(User.id).where(func.lower(func.btrim(User.email)) == normalized_email)
                )
                if conflicting_user is not None:
                    print("A profile with this email is linked to another Auth identity.")
                    return 1
                admin = User(id=user_id, email=normalized_email)
                session.add(admin)
            admin.is_platform_admin = True

    print(f"Platform administrator profile provisioned: {normalized_email}")
    return 0


def _email(value: str) -> EmailStr:
    try:
        return TypeAdapter(EmailStr).validate_python(value.strip())
    except ValidationError as exc:
        raise argparse.ArgumentTypeError("Enter a valid email address.") from exc


def _uuid(value: str) -> UUID:
    try:
        return UUID(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Enter the Supabase Auth user's UUID.") from exc


def warm_up_model() -> int:
    from app.agent.llm import OllamaLLM
    from app.core.config import get_settings

    settings = get_settings()
    llm = OllamaLLM(
        model_name=settings.agrc_llm_model,
        host=settings.agrc_ollama_host,
        timeout_s=settings.agrc_llm_timeout_s,
        retries=settings.agrc_llm_retries,
        keep_alive=settings.agrc_llm_keep_alive,
        num_predict=settings.agrc_llm_num_predict,
        api_key=settings.ollama_api_key,
    )
    load_time = llm.warm_up()
    if load_time is not None:
        print(f"Model {settings.agrc_llm_model} loaded in {load_time} ms (keep-alive {settings.agrc_llm_keep_alive}).")
        return 0
    print(f"Could not reach the model at {settings.agrc_ollama_host}. Is Ollama running?")
    return 1


def import_csf() -> int:
    from app.services.framework_catalog import import_csf_core

    with Session(get_engine()) as session:
        with session.begin():
            result = import_csf_core(session)
    print(
        "NIST CSF 2.0 Core imported: "
        f"{result.created} created, {result.updated} updated, {result.unchanged} unchanged."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage Agentic GRC platform profiles.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    admin_parser = subparsers.add_parser(
        "bootstrap-admin",
        help="Link an existing confirmed Supabase Auth user to the initial platform admin profile.",
    )
    admin_parser.add_argument("--user-id", required=True, type=_uuid)
    admin_parser.add_argument("--email", required=True, type=_email)
    subparsers.add_parser(
        "init-interview-checkpointer",
        help="Create or upgrade the private Postgres tables used by LangGraph checkpoints.",
    )
    subparsers.add_parser(
        "warm-up-model",
        help="Pre-load the configured Ollama model into memory before an interview.",
    )
    subparsers.add_parser(
        "import-csf",
        help="Load the NIST CSF 2.0 Core (functions, categories, 106 subcategories) into framework_elements.",
    )
    subparsers.add_parser(
        "generate-report-signing-key",
        help="Generate a new Ed25519 report-signing secret for the local environment file.",
    )
    args = parser.parse_args()
    if args.command == "bootstrap-admin":
        return bootstrap_platform_admin(args.user_id, args.email)
    if args.command == "init-interview-checkpointer":
        from app.services.langgraph_checkpointer import (
            initialize_interview_checkpointer,
        )

        initialize_interview_checkpointer()
        print("LangGraph interview checkpoint schema is ready.")
        return 0
    if args.command == "warm-up-model":
        return warm_up_model()
    if args.command == "import-csf":
        return import_csf()
    if args.command == "generate-report-signing-key":
        return generate_report_signing_key()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
