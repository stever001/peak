"""Phase 229: a roadmap item's source recommendation revision (schema only, no data).

Adds one nullable column to ``roadmap_items`` and nothing else: no table is created or dropped, no
existing column is altered, and no artifact or report table is touched.

- ``source_recommendation_revision_id``: the exact consultant recommendation revision
  (``consultant_recommendation_revisions.id``, Phase 228) a consultant proposed this roadmap item
  from. A governed identifier. Null for every existing item and for every manual, Peak Method or
  synthesis item. Set only at creation (or on a deliberate revision, which is a new item), never
  updated: the revision it names is insert-only, so the recommendation's words, the finding
  statement and the review provenance it was written against stay resolvable after the
  recommendation is revised, withdrawn or stops being eligible.

Whether that source is still the recommendation in current use is **not stored**: it is derived on
every read from the assessment. There are **no INSERTs, no seed data, and no data of any kind**.
Existing rows keep null. See docs/PHASE229_RECOMMENDATION_ROADMAP_INTEGRATION.md.

Production note: no grant change. The runtime role's schema-wide INSERT covers the column at
creation, and its existing table-level UPDATE on ``roadmap_items`` is used only by the decision and
supersede actions, which never write this column.

Revision ID: 028_roadmap_item_recommendation_source
Revises: 027_consultant_recommendation_revisions
Create Date: (static; no timestamp committed)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "028_roadmap_item_recommendation_source"
down_revision = "027_consultant_recommendation_revisions"
branch_labels = None
depends_on = None

#: Mirrors ``peak.db.base.GOVERNED_COLLATION``; kept as a literal so the migration never imports
#: application code. Applied only on dialects that can express a MySQL collation.
GOVERNED_COLLATION = "utf8mb4_bin"
_COLLATING_DIALECTS = {"mysql", "mariadb"}

_TABLE = "roadmap_items"
_COLUMN = "source_recommendation_revision_id"


def _governed(length: int):
    """A governed string on MySQL, plain VARCHAR elsewhere."""
    if op.get_bind().dialect.name in _COLLATING_DIALECTS:
        return sa.String(length, collation=GOVERNED_COLLATION)
    return sa.String(length)


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column(_COLUMN, _governed(64), nullable=True))
    op.create_index(f"ix_{_TABLE}_{_COLUMN}", _TABLE, [_COLUMN])


def downgrade() -> None:
    op.drop_index(f"ix_{_TABLE}_{_COLUMN}", table_name=_TABLE)
    op.drop_column(_TABLE, _COLUMN)
