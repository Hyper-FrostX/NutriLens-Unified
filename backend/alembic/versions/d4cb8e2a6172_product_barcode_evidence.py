"""Keep the source for a product's verified barcode."""

from alembic import op
from sqlalchemy import Column, String

revision = "d4cb8e2a6172"
down_revision = "fcb731ac12f9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("products", Column("barcode_source_url", String(2048), nullable=True))


def downgrade():
    with op.batch_alter_table("products") as table:
        table.drop_column("barcode_source_url")
