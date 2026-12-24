"""Encrypt existing private fields atomically and enforce tenant isolation."""
import sqlalchemy as sa
from alembic import op
from app.protection import cipher, fingerprint

revision = "0008"
down_revision = "0007"
branch_labels = depends_on = None

FIELDS = {
    "app_users": ("email",), "contacts": ("name",),
    "cards": ("name", "issuer", "last_four"),
    "expenses": ("description",), "incomes": ("description",),
    "shared_expenses": ("description",), "salary_history": ("document",),
    "invoice_payments": ("receipt",),
}
OWNED = ("categories", "cards", "expenses", "payments", "incomes", "salary_history",
         "contacts", "shared_expenses", "settlements", "invoice_payments", "audit_events")


def upgrade():
    conn = op.get_bind()
    op.add_column("app_users", sa.Column("email_index", sa.String(64)))
    op.create_table("key_check", sa.Column("check_value", sa.String(64), primary_key=True))
    conn.execute(sa.text("INSERT INTO key_check VALUES (:v)"), {"v": fingerprint("database-v1")})
    for table, fields in FIELDS.items():
        for field in fields:
            binary = field in ("receipt", "document")
            purpose = field if binary or field == "email" else f"{table}.{field}"
            if not binary:
                op.alter_column(table, field, type_=sa.Text())
            rows = conn.execute(sa.text(
                f"SELECT id FROM {table} WHERE {field} IS NOT NULL")).scalars().all()
            for ident in rows:
                old = conn.scalar(sa.text(f"SELECT {field} FROM {table} WHERE id=:id"), {"id": ident})
                raw = bytes(old) if binary else old.encode()
                encrypted = cipher(purpose).encrypt(raw)
                if cipher(purpose).decrypt(encrypted) != raw:
                    raise RuntimeError("Falha de integridade")
                conn.execute(sa.text(f"UPDATE {table} SET {field}=:v WHERE id=:id"),
                             {"v": encrypted if binary else encrypted.decode(), "id": ident})
                if field == "email":
                    conn.execute(sa.text("UPDATE app_users SET email_index=:v WHERE id=:id"),
                                 {"v": fingerprint(old.strip().casefold()), "id": ident})
    op.alter_column("app_users", "email_index", nullable=False)
    op.create_unique_constraint("uq_login_lookup", "app_users", ["email_index"])
    # End existing sessions when switching to the new idle and absolute limits.
    op.execute("DELETE FROM auth_sessions")
    op.add_column("auth_sessions", sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False))
    op.create_table("login_limits", sa.Column("bucket", sa.String(64), primary_key=True),
                    sa.Column("failures", sa.Integer, nullable=False),
                    sa.Column("last_failure", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("blocked_until", sa.DateTime(timezone=True)))
    uid = "nullif(current_setting('mycoins.uid',true),'')"
    rules = {t: f"user_id = {uid}" for t in OWNED}
    rules.update({
        "installments": "EXISTS (SELECT 1 FROM expenses e WHERE e.id=expense_id)",
        "shares": "EXISTS (SELECT 1 FROM shared_expenses s WHERE s.id=shared_id)",
        "app_users": f"id = {uid}",
        "auth_sessions": "token_hash = current_setting('mycoins.token',true)",
        "login_limits": "bucket IN (current_setting('mycoins.account',true),current_setting('mycoins.ip',true))",
    })
    for table, predicate in rules.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY isolation ON {table} USING ({predicate}) WITH CHECK ({predicate})")
    op.execute("""CREATE POLICY lookup ON app_users FOR SELECT
        USING (email_index = current_setting('mycoins.login',true))""")
    # Only the first, setup-authorized signup may claim pre-account records.
    op.execute("""CREATE FUNCTION public.claim_legacy() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
        BEGIN
          IF NOT EXISTS (SELECT FROM public.app_users WHERE id <> NEW.id) THEN
            UPDATE public.categories SET user_id=NEW.id WHERE user_id IS NULL;
            UPDATE public.cards SET user_id=NEW.id WHERE user_id IS NULL;
            UPDATE public.expenses SET user_id=NEW.id WHERE user_id IS NULL;
            UPDATE public.incomes SET user_id=NEW.id WHERE user_id IS NULL;
            UPDATE public.payments SET user_id=NEW.id WHERE user_id IS NULL;
          END IF;
          RETURN NEW;
        END $$""")
    op.execute("REVOKE ALL ON FUNCTION public.claim_legacy() FROM PUBLIC")
    op.execute("CREATE TRIGGER claim_legacy AFTER INSERT ON app_users FOR EACH ROW EXECUTE FUNCTION public.claim_legacy()")


def downgrade():
    raise RuntimeError("Restore the encrypted pre-migration backup in a separate database.")
