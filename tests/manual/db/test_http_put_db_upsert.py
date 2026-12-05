from dotenv import load_dotenv

load_dotenv()

import os
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), "src"))
import json

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from pathyderm.api.features.prompts.schemas import PromptVariableUpdate
from pathyderm.db.orm import PromptVariable, PromptVariableChunk

DATABASE_URL = os.environ["DATABASE_URL"]
engine = create_engine(DATABASE_URL)
Session = sessionmaker(bind=engine)
session = Session()

var = session.query(PromptVariable).order_by(PromptVariable.id.desc()).first()
if var:
    print(f"Testing manual update on id {var.id}")

    # Simulate API update_variable payload
    update_data = {
        "name": var.name,
        "prompt": "Test prompt",
        "value": "Test value generated",
        "chunk_ids": ["c1", "c2"],
        "context_data": json.dumps([{"id": "c1", "text": "foo"}, {"id": "c2", "text": "bar"}]),
    }

    update_schema = PromptVariableUpdate(**update_data)
    update_dict = update_schema.model_dump(exclude_unset=True)

    try:
        if "chunk_ids" in update_dict:
            chunk_ids = update_dict.pop("chunk_ids")
            session.query(PromptVariableChunk).filter(
                PromptVariableChunk.prompt_variable_id == var.id
            ).delete()
            for chunk_id in chunk_ids:
                db_chunk = PromptVariableChunk(prompt_variable_id=var.id, chunk_id=chunk_id)
                session.add(db_chunk)

        for key, value in update_dict.items():
            setattr(var, key, value)

        session.commit()
        print("Success!")
    except Exception as e:
        print(f"Error during manual update: {e}")
        session.rollback()
