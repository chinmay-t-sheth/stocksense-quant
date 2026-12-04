"""add price_bars and price_series

Revision ID: a1d70bd56e32
Revises: b3c9e1a7d210
Create Date: 2026-12-03 16:06:56.312768

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1d70bd56e32'
down_revision: Union[str, Sequence[str], None] = 'b3c9e1a7d210'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the two price-history tables. Nothing else is touched."""
    op.create_table('price_bars',
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('open', sa.Float(), nullable=False),
        sa.Column('high', sa.Float(), nullable=False),
        sa.Column('low', sa.Float(), nullable=False),
        sa.Column('close', sa.Float(), nullable=False),
        sa.Column('adj_close', sa.Float(), nullable=False),
        sa.Column('volume', sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint('symbol', 'day')
    )
    op.create_table('price_series',
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('first_day', sa.Date(), nullable=False),
        sa.Column('last_day', sa.Date(), nullable=False),
        sa.Column('row_count', sa.Integer(), nullable=False),
        sa.Column('issue_counts', sa.Text(), nullable=False),
        sa.Column('fetched_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('symbol')
    )


def downgrade() -> None:
    """Remove the two price-history tables."""
    op.drop_table('price_series')
    op.drop_table('price_bars')