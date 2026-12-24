"""One-shot administrative job. The API never receives the admin password."""
import os
import re

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.database import get_database_url
from app.protection import fingerprint


def main():
    password = os.environ["MYCOINS_APP_PASSWORD"]
    if not re.fullmatch("[a-fA-F0-9]{64}", password):
        raise RuntimeError("Use uma senha de aplicação hexadecimal de 32 bytes")
    engine = create_engine(get_database_url(), hide_parameters=True)
    command.upgrade(Config("alembic.ini"), "head")
    with engine.begin() as conn:
        if conn.scalar(text("SELECT check_value FROM key_check")) != fingerprint("database-v1"):
            raise RuntimeError("Chave de dados incompatível. Recupere a chave original.")
        if not conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname='mycoins_runtime'")):
            conn.execute(text("CREATE ROLE mycoins_runtime LOGIN"))
        verifier = conn.connection.driver_connection.pgconn.encrypt_password(
            password.encode(), b"mycoins_runtime", b"scram-sha-256").decode()
        conn.exec_driver_sql("ALTER ROLE mycoins_runtime NOSUPERUSER NOCREATEDB NOCREATEROLE "
                             "NOREPLICATION NOBYPASSRLS NOINHERIT PASSWORD '" + verifier + "'")
        conn.execute(text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
        conn.execute(text("GRANT USAGE ON SCHEMA public TO mycoins_runtime"))
        conn.execute(text("GRANT DELETE ON cards TO mycoins_runtime"))
        conn.execute(text("GRANT SELECT ON key_check TO mycoins_runtime"))
        conn.execute(text("GRANT SELECT, INSERT ON audit_events TO mycoins_runtime"))
        conn.execute(text("GRANT SELECT, INSERT, UPDATE ON app_users, cards, categories, expenses, "
                          "payments, incomes, contacts, shared_expenses, shares, settlements, invoice_payments "
                          "TO mycoins_runtime"))
        conn.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON installments, salary_history, "
                          "auth_sessions, login_limits TO mycoins_runtime"))


if __name__ == "__main__":
    main()
