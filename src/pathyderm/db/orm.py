"""Compatibility imports for the original application ORM."""

from pathyderm.db.base import Base as Base
from pathyderm.db.models.application import (
    AgentTrace as AgentTrace,
)
from pathyderm.db.models.application import (
    Chat as Chat,
)
from pathyderm.db.models.application import (
    Document as Document,
)
from pathyderm.db.models.application import (
    DocumentTemplate as DocumentTemplate,
)
from pathyderm.db.models.application import (
    FactTriple as FactTriple,
)
from pathyderm.db.models.application import (
    Folder as Folder,
)
from pathyderm.db.models.application import (
    Form as Form,
)
from pathyderm.db.models.application import (
    FormResponse as FormResponse,
)
from pathyderm.db.models.application import (
    ImageCache as ImageCache,
)
from pathyderm.db.models.application import (
    PromptGroup as PromptGroup,
)
from pathyderm.db.models.application import (
    PromptVariable as PromptVariable,
)
from pathyderm.db.models.application import (
    PromptVariableChunk as PromptVariableChunk,
)
from pathyderm.db.models.application import (
    SystemPrompt as SystemPrompt,
)
from pathyderm.db.models.application import (
    TestEvaluation as TestEvaluation,
)
from pathyderm.db.models.application import (
    TestRun as TestRun,
)
from pathyderm.db.models.application import (
    Thread as Thread,
)
from pathyderm.db.models.application import (
    TokenLog as TokenLog,
)
from pathyderm.db.models.application import (
    User as User,
)
from pathyderm.db.models.application import (
    UserSettings as UserSettings,
)
from pathyderm.db.models.application import (
    prune_agent_traces as prune_agent_traces,
)
from pathyderm.db.session import SessionLocal as SessionLocal
from pathyderm.db.session import get_database_url, get_engine
from pathyderm.db.session import get_db as get_db


def __getattr__(name: str):
    if name == "engine":
        return get_engine()
    if name == "DATABASE_URL":
        return get_database_url().render_as_string(hide_password=False)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
