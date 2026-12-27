from sqlalchemy import BigInteger, Boolean, Column, JSON, MetaData, Numeric, String, Table

metadata = MetaData()
payments = Table("payments", metadata,
    Column("id", String(36), primary_key=True),
    Column("environment", String(12), nullable=False),
    Column("key", String(128), nullable=False, unique=True),
    Column("dynamic_md5", String(32), unique=True),
    Column("tx", String(255), unique=True),
    Column("state", String(16), nullable=False),
    Column("version", BigInteger, nullable=False),
    Column("lease", BigInteger, nullable=False),
    Column("record", JSON, nullable=False),
    Column("method", String(10), nullable=False),
    Column("order_id", String(36), index=True),
    Column("customer_id", String(36), index=True),
    Column("amount", Numeric(12, 2)),
    Column("currency", String(3), nullable=False),
    Column("ui_mode", String(20)),
    Column("session_id", String(255), unique=True),
    Column("created_ms", BigInteger, nullable=False),
    # The order service has confirmed that it marked the order as paid.
    Column("notified", Boolean, nullable=False, default=False),
    # Money arrived but cannot be matched to an unpaid order. A person must refund or fix it.
    Column("needs_review", Boolean, nullable=False, default=False))
c = payments.c

# Separate tables, so databases created by earlier versions keep working.
checks = Table("payment_checks", metadata,
    Column("payment_id", String(36), primary_key=True),
    Column("attempts", BigInteger, nullable=False),
    Column("next_ms", BigInteger, nullable=False))
usage = Table("bakong_usage", metadata,
    Column("day", String(10), primary_key=True),
    Column("used", BigInteger, nullable=False))
