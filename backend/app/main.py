from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import Base, engine
from .services import audit, emails  # noqa: F401  (audit : enregistre l'écouteur du journal)
from .routers import (agent, auth, budgets, clotures, commandes, comptes, previsions_recurrentes, dashboard, factures, mouvements, notifications,
                      previsions, rapports, rapprochements, referentiels, rappels, transferts, journal)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)  # en production, preferer Alembic
    emails.demarrer_planificateur()
    yield
    emails.arreter_planificateur()


app = FastAPI(title="Gestion de tresorerie", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from .deps import interdire_admin  # noqa: E402

for r in (auth.router, comptes.router, referentiels.categories, referentiels.clients,
          referentiels.fournisseurs, referentiels.modes, mouvements.router,
          transferts.router, dashboard.router, factures.router, budgets.router, previsions.router,
          rapprochements.router, notifications.router, rapports.router, agent.router, rappels.router, journal.router, commandes.router, previsions_recurrentes.router, clotures.router):
    # l'administrateur n'accede qu'a la connexion/utilisateurs, au journal, aux notifications et aux rappels (test SMTP)
    sans_garde = r in (auth.router, journal.router, notifications.router, rappels.router)
    app.include_router(r, prefix="/api", dependencies=[] if sans_garde else [Depends(interdire_admin)])


@app.get("/api/health")
def health():
    return {"status": "ok"}
