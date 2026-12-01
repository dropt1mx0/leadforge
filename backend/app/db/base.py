from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase


JSONB_COMPAT = JSONB().with_variant(JSON(), "sqlite")


class Base(DeclarativeBase):
    pass
