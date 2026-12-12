"""文件功能：记录同一截图的多个有效请求人，空列表沿用旧任务的创建人。"""

import sqlalchemy as sa
from alembic import op

revision = "20261212_0200"
down_revision = "20261212_0100"
branch_labels = depends_on = None


def upgrade() -> None:
    """旧任务只在首次修改订阅时展开请求人。"""
    op.add_column("page_screenshot_jobs", sa.Column("requesters", sa.JSON(), nullable=True))


def downgrade() -> None:
    """回退前排空截图队列。"""
    op.drop_column("page_screenshot_jobs", "requesters")
