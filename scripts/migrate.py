"""Cria/atualiza as tabelas e o seed inicial. Rode a cada deploy (na Vercel a API sobe sem fazer isso).

    python -m scripts.migrate
"""

from app.db import SessionLocal, engine
from app.migrations import upgrade
from app.seed import seed

if __name__ == "__main__":
    upgrade(engine)
    with SessionLocal() as db:
        seed(db)
    print("Migração concluída.")
