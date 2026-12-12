"""文件功能：为相互独立的覆盖式写入添加单调递增的编辑版本。"""

from alembic import op
import sqlalchemy as sa

revision = "20261212_0300"
down_revision = "20261212_0200"
branch_labels = depends_on = None

COLUMNS = {
    "pages": ("metadata_revision",),
    "projects": ("config_revision", "routes_revision"),
    "workspace_components": ("draft_revision",),
    "workspace_assets": ("revision",),
    "workspace_themes": ("revision",),
    "workspace_styles": ("revision",),
    "workspace_font_configs": ("revision",),
    "workspace_font_families": ("revision",),
}


def upgrade() -> None:
    """旧数据以第一版作为起点，保留现有页面版本和组件发布链。"""
    for table, names in COLUMNS.items():
        for name in names:
            op.add_column(table, sa.Column(name, sa.Integer(), nullable=False, server_default="1"))


def downgrade() -> None:
    """仅在已排空协作写入时回退。"""
    for table, names in COLUMNS.items():
        for name in names:
            op.drop_column(table, name)
