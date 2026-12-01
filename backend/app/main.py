from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from .config import settings
from .database import Base, SessionLocal, engine
from .services import audit, emails, locations as svc_locations  # noqa: F401  (audit : enregistre l'écouteur du journal)
from .routers import (agent, auth, budgets, clotures, commandes, comptes, previsions_recurrentes, dashboard, factures, mouvements, notifications,
                      previsions, rapports, rapprochements, referentiels, rappels, transferts, journal, a_traiter, recherche,
                      locations)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)  # en production, preferer Alembic
    with SessionLocal() as db:
        svc_locations.assurer_categorie(db)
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

CONFLITS_MYSQL = {1205, 1213}  # attente de verrou depassee, interblocage : MySQL abandonne la requete


@app.exception_handler(OperationalError)
async def conflit_de_verrou(_: Request, erreur: OperationalError):
    arguments = getattr(erreur.orig, "args", ())
    if arguments and arguments[0] in CONFLITS_MYSQL:
        return JSONResponse({"detail": "Une autre operation est en cours sur les memes donnees : reessayez"}, status_code=409)
    raise erreur


from .deps import interdire_admin  # noqa: E402

for r in (auth.router, comptes.router, referentiels.categories, referentiels.clients,
          referentiels.fournisseurs, referentiels.modes, mouvements.router,
          transferts.router, dashboard.router, factures.router, budgets.router, previsions.router,
          rapprochements.router, notifications.router, rapports.router, agent.router, rappels.router, journal.router, commandes.router, previsions_recurrentes.router, clotures.router, a_traiter.router, recherche.router, locations.router):
    # l'administrateur n'accede qu'a la connexion/utilisateurs, au journal, aux notifications et aux rappels (test SMTP)
    sans_garde = r in (auth.router, journal.router, notifications.router, rappels.router)
    app.include_router(r, prefix="/api", dependencies=[] if sans_garde else [Depends(interdire_admin)])


@app.get("/api/health")
def health():
    return {"status": "ok"}
