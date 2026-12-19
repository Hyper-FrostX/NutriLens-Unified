"""Store product source confidence and external source metadata."""

from alembic import op
import sqlalchemy as sa

revision = "8bd1a312f4c6"
down_revision = "d4cb8e2a6172"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("products", sa.Column("verification_level", sa.String(24), nullable=True))
    op.add_column("products", sa.Column("source_metadata", sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("products") as table:
        table.drop_column("source_metadata")
        table.drop_column("verification_level")
