from alembic import context

from app.core.database import Base, engine
from app.core.config import database_url
from app.modules.documents import models as document_models  # Registers A tables.
from app.modules.funding import models as funding_models  # Registers B tables.
from app.modules.fx import models as fx_models  # Registers C tables.
from app.modules.agent import models as agent_models  # Registers C tables.
from app.shared.models import User  # Registers users in Base.metadata.


def migrate():
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(url=database_url(), target_metadata=Base.metadata, literal_binds=True)
    migrate()
else:
    with engine().connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        migrate()
