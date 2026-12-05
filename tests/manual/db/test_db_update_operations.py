from dotenv import load_dotenv

load_dotenv()

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from pathyderm.db.orm import PromptVariable

DATABASE_URL = os.environ["DATABASE_URL"]
engine = create_engine(DATABASE_URL)
Session = sessionmaker(bind=engine)
session = Session()

var = session.query(PromptVariable).order_by(PromptVariable.id.desc()).first()
if var:
    print(f"Update test for id {var.id}")
    # we need token since it's protected.
    print("Cannot easily make PUT without token.")
