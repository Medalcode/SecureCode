from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
import pytest
from securecode.adapters.postgres.models import Base


@pytest.mark.parametrize('starting_revision', ['d8e2f4a91c30', 'e9f1a3b5c7d9'])
def test_archive_upgrade_preserves_evidence_outbox(tmp_path, monkeypatch, starting_revision):
    url = f"sqlite:///{tmp_path / 'reconcile.db'}"
    monkeypatch.setenv('DATABASE_URL', url)
    config = Config('alembic.ini')
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql('DROP TABLE commercial_subscriptions')
        connection.exec_driver_sql('ALTER TABLE users DROP COLUMN deleted_at')
        if starting_revision == 'd8e2f4a91c30':
            connection.exec_driver_sql('DROP TABLE evidence_backup_outbox')
    command.stamp(config, starting_revision)
    if starting_revision == 'e9f1a3b5c7d9':
        with engine.begin() as connection:
            connection.execute(text("""INSERT INTO evidence_backup_outbox
                (id, evidence_id, evaluation_id, control_id, evidence_hash, status, attempts, next_attempt_at, created_at, updated_at)
                VALUES ('11111111111111111111111111111111', '22222222222222222222222222222222',
                        '33333333333333333333333333333333', 'GH-001', 'test-hash', 'pending', 2,
                        '2026-01-01', '2026-01-01', '2026-01-01')"""))
    command.upgrade(config, 'head')
    assert 'deleted_at' in {column['name'] for column in inspect(engine).get_columns('users')}
    assert 'evidence_backup_outbox' in inspect(engine).get_table_names()
    assert 'commercial_subscriptions' in inspect(engine).get_table_names()
    with engine.connect() as connection:
        assert connection.execute(text('select version_num from alembic_version')).scalar_one() == 'a6c39182d740'
        if starting_revision == 'e9f1a3b5c7d9':
            assert connection.execute(text('select status, attempts from evidence_backup_outbox')).one() == ('pending', 2)
    engine.dispose()
