"""Require unique folder names per user.

Revision ID: pathyderm_folder_name_unique
Revises: pathyderm_initial
"""

from alembic import op

revision = "pathyderm_folder_name_unique"
down_revision = "pathyderm_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint("uq_folders_user_id_name", "folders", ["user_id", "name"])


def downgrade() -> None:
    op.drop_constraint("uq_folders_user_id_name", "folders", type_="unique")
