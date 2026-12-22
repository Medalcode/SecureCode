from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from securecode.adapters.postgres.models import Base


def test_downgrade_rejects_existing_new_roles(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'rf11.db'}"
    monkeypatch.setenv('DATABASE_URL', url)
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    config = Config('alembic.ini')
    command.stamp(config, 'f1a2b3c4d5e6')
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO users (id, username, password_hash, active, role, created_at, updated_at) VALUES (:id, 'reader@example.test', 'test', true, 'viewer', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"), {'id': uuid4().hex})
    with pytest.raises(RuntimeError, match='Cannot downgrade'):
        command.downgrade(config, 'a6c39182d740')
    with engine.connect() as connection:
        assert connection.execute(text('select version_num from alembic_version')).scalar_one() == 'f1a2b3c4d5e6'
        assert connection.execute(text("select role from users where username='reader@example.test'")).scalar_one() == 'viewer'
    engine.dispose()
