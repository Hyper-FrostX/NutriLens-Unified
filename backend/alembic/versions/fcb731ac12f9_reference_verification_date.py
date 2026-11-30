"""Record when a reference product's evidence was checked."""

from alembic import op
from sqlalchemy import Column, Date

revision = "fcb731ac12f9"
down_revision = "e74b02c91f8a"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("products", Column("verified_on", Date(), nullable=True))


def downgrade():
    with op.batch_alter_table("products") as table:
        table.drop_column("verified_on")
