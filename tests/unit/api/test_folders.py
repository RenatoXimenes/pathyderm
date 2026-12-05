import pytest
from sqlalchemy import JSON, MetaData, create_engine
from sqlalchemy.orm import Session

from pathyderm.api.features.folders.routes import FolderCreate, create_folder
from pathyderm.db.orm import Document, Folder, User, UserSettings


@pytest.fixture
def folder_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'folders.db'}")
    metadata = MetaData()
    for model in (User, Folder, Document, UserSettings):
        model.__table__.to_metadata(metadata)
    metadata.tables["user_settings"].c.advanced_config.type = JSON()
    metadata.create_all(engine)
    try:
        with Session(engine) as db:
            user = User(username="folder-test")
            db.add(user)
            db.commit()
            yield db, user
    finally:
        engine.dispose()


def test_create_default_folder_twice_returns_same_folder(folder_db):
    db, user = folder_db
    request = FolderCreate(name="General")
    first = create_folder(request, current_user=user, db=db)
    db.add(Document(folder_id=first.id, user_id=user.id))
    db.commit()

    second = create_folder(request, current_user=user, db=db)

    assert second.id == first.id
    assert second.name == "General"
    assert second.document_count == 1
    assert db.query(Folder).count() == 1


def test_create_default_folder_returns_winner_after_insert_race(folder_db, monkeypatch):
    db, user = folder_db
    user_id = user.id
    commit = db.commit

    def commit_after_competing_insert():
        with Session(db.get_bind()) as competitor:
            competitor.add(Folder(user_id=user_id, name="General", fact_triples_enabled=True))
            competitor.commit()
        commit()

    monkeypatch.setattr(db, "commit", commit_after_competing_insert)

    result = create_folder(FolderCreate(name="General"), current_user=user, db=db)

    assert result.id == db.query(Folder).one().id
    assert result.fact_triples_enabled is True
