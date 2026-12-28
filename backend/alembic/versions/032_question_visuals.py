"""questions: animated visuals (SVG, Mermaid or HTML)

Revision ID: 032
Revises: 031
Create Date: 2026-12-28

Each visual is {"type": "svg" | "mermaid" | "html", "code": "..."}.
option_visuals maps an option letter to one. The explanation's visual has its
own column because it can give the answer away and must be left out of what
students receive before they finish. All NULL means "no visuals", which is
every existing question, so the old code keeps working against the new schema.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "032"
down_revision: Union[str, None] = "031"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = ("question_visual", "option_visuals", "explanation_visual")


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column("questions", sa.Column(name, postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    for name in reversed(COLUMNS):
        op.drop_column("questions", name)
