"""drop openai and anthropic api keys from settings_users

Revision ID: c3e1d9a40b27
Revises: 187fd7783b0a
Create Date: 2026-06-09 16:58:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3e1d9a40b27'
down_revision: Union[str, Sequence[str], None] = '187fd7783b0a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_column('settings_users', 'openai_api_key')
    op.drop_column('settings_users', 'anthropic_api_key')


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column('settings_users', sa.Column('anthropic_api_key', sa.String(length=512), nullable=True))
    op.add_column('settings_users', sa.Column('openai_api_key', sa.String(length=512), nullable=True))
