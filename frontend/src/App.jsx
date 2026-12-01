import { Component, useCallback, useEffect, useRef, useState } from "react";
import { api, getToken, noterMotif, setToken } from "./api";
import { AuthContext, fabriquerAuth } from "./auth.jsx";
import { ROLES_LIB } from "./libelles.js";
import { initiales } from "./format.js";
import { Icone } from "./icones.jsx";
import { Onglets } from "./ui.jsx";
import Login from "./Login.jsx";
import Dashboard from "./Dashboard.jsx";
import Agent, { BulleAssistant, ConversationAssistant } from "./Agent.jsx";
import Rapports from "./Rapports.jsx";
import Mouvements from "./Mouvements.jsx";
import Validations from "./Validations.jsx";
import ATraiter from "./ATraiter.jsx";
import Recherche from "./Recherche.jsx";
import Transferts from "./Transferts.jsx";
import Factures from "./Factures.jsx";
import Commandes from "./Commandes.jsx";
import Clotures from "./Clotures.jsx";
import Locations from "./Locations.jsx";
import Comptes from "./Comptes.jsx";
import Categories from "./Categories.jsx";
import Tiers from "./Tiers.jsx";
import Budgets from "./Budgets.jsx";
import Previsions from "./Previsions.jsx";
import Rapprochement from "./Rapprochement.jsx";
import Rappels from "./Rappels.jsx";
import Utilisateurs from "./Utilisateurs.jsx";
import Journal from "./Journal.jsx";
import Notifications from "./Notifications.jsx";
import MonMotDePasse from "./MonMotDePasse.jsx";

export const PAGES = {
  dashboard: { titre: "Tableau de bord", icone: "tableau", Vue: Dashboard, droit: "financier" },
  assistant: { titre: "Assistant", icone: "assistant", Vue: Agent, droit: "financier" },
  rapports: { titre: "Rapports", icone: "rapports", Vue: Rapports, droit: "financier" },
  mouvements: { titre: "Recettes et dépenses", icone: "mouvements", Vue: Mouvements, droit: "financier" },
  "a-traiter": { titre: "À faire", icone: "validations", Vue: ATraiter, droit: "financier" },
  validations: { titre: "Validations", icone: "validations", Vue: Validations, droit: "valider" },
  transferts: { titre: "Transferts", icone: "transferts", Vue: Transferts, droit: "financier" },
  factures: { titre: "Créances", icone: "factures", Vue: Factures, droit: "financier", props: { cote: "ventes" } },
  commandes: { titre: "Devis et commandes clients", icone: "factures", Vue: Commandes, droit: "financier", props: { cote: "ventes" } },
  tiers: { titre: "Clients", icone: "tiers", Vue: Tiers, droit: "financier", props: { cote: "ventes" } },
  locations: { titre: "Contrats de location", icone: "location", Vue: Locations, droit: "financier" },
  "factures-achats": { titre: "Dettes", icone: "factures", Vue: Factures, droit: "financier", props: { cote: "achats" } },
  "commandes-achats": { titre: "Commandes fournisseurs", icone: "factures", Vue: Commandes, droit: "financier", props: { cote: "achats" } },
  "tiers-achats": { titre: "Fournisseurs", icone: "tiers", Vue: Tiers, droit: "financier", props: { cote: "achats" } },
  comptes: { titre: "Comptes", icone: "comptes", Vue: Comptes, droit: "financier" },
  categories: { titre: "Catégories", icone: "categories", Vue: Categories, droit: "financier" },
  budgets: { titre: "Budgets", icone: "budgets", Vue: Budgets, droit: "financier" },
  previsions: { titre: "Prévisions", icone: "previsions", Vue: Previsions, droit: "financier" },
  rapprochement: { titre: "Rapprochement", icone: "rapprochement", Vue: Rapprochement, droit: "financier" },
  clotures: { titre: "Clôtures", icone: "historique", Vue: Clotures, droit: "financier" },
  rappels: { titre: "Rappels par e-mail", icone: "mail", Vue: Rappels, droit: "gerer" },
  journal: { titre: "Journal d'activité", icone: "historique", Vue: Journal, droit: "auditer" },
  utilisateurs: { titre: "Utilisateurs", icone: "utilisateurs", Vue: Utilisateurs, droit: "administrer" },
  notifications: { titre: "Notifications", icone: "cloche", Vue: Notifications },
};

// Menu rangé par tâche. Les écrans d'une section sont ses onglets, dans cet ordre ; une section sans écran permis est masquée.
// L'assistant et les notifications s'ouvrent depuis la barre du haut.
export const SECTIONS = [
  { id: "accueil", titre: "Accueil", icone: "tableau", pages: ["dashboard"] },
  { id: "traiter", titre: "À traiter", icone: "validations", pages: ["a-traiter", "validations"] },
  { id: "argent", titre: "Argent", icone: "portefeuille", pages: ["mouvements", "transferts", "comptes"] },
  { id: "ventes", titre: "Ventes", icone: "flecheHaut", pages: ["commandes", "factures", "tiers"] },
  { id: "location", titre: "Location", icone: "location", pages: ["locations"] },
  { id: "achats", titre: "Achats", icone: "flecheBas", pages: ["commandes-achats", "factures-achats", "tiers-achats"] },
  { id: "planification", titre: "Planification", icone: "previsions", pages: ["previsions", "budgets"] },
  { id: "controle", titre: "Contrôle", icone: "rapprochement", pages: ["rapprochement", "clotures", "journal"] },
  { id: "rapports", titre: "Rapports", icone: "rapports", pages: ["rapports"] },
  { id: "parametres", titre: "Paramètres", icone: "categories", pages: ["categories", "rappels", "utilisateurs"], bas: true },
];

// « + Nouveau » : [écran, libellé] ; l'écran ouvre son formulaire de saisie.
const NOUVEAU = [
  ["mouvements", "Recette ou dépense"], ["transferts", "Transfert entre comptes"], ["commandes", "Devis ou commande client"],
  ["locations", "Contrat de location"],
  ["commandes-achats", "Commande fournisseur"], ["factures-achats", "Dette hors achat"],
];

class Garde extends Component {
  state = { erreur: null };
  static getDerivedStateFromError(erreur) { return { erreur }; }
  componentDidUpdate(prev) { if (prev.cle !== this.props.cle && this.state.erreur) this.setState({ erreur: null }); }
  render() {
    if (!this.state.erreur) return this.props.children;
    return (
      <div className="carte"><div className="vide">
        <div className="vide-icone"><Icone nom="alerte" taille={26} /></div>
        <h4>Une erreur d'affichage est survenue</h4>
        <p>Rechargez la page. Si le problème persiste, contactez l'administrateur.</p>
        <button className="btn btn-primaire" onClick={() => window.location.reload()}>Recharger</button>
      </div></div>
    );
  }
}

const lirePage = () => window.location.hash.replace(/^#\/?/, "") || "dashboard";

export default function App() {
  const [user, setUser] = useState(null);
  const [pret, setPret] = useState(!getToken());
  const [page, setPage] = useState(lirePage);
  const [navOuverte, setNavOuverte] = useState(false);
  const [menuOuvert, setMenuOuvert] = useState(false);
  const [ajoutOuvert, setAjoutOuvert] = useState(false);
  const [saisie, setSaisie] = useState(null); // écran dont « + Nouveau » demande d'ouvrir le formulaire
  const [mdp, setMdp] = useState(false);
  const [nonLues, setNonLues] = useState(0);
  const [aTraiter, setATraiter] = useState(0);
  const [cible, setCible] = useState(null); // { page, texte } : liste à filtrer à l'arrivée (recherche globale, « À traiter »)
  const cibleAtteinte = useCallback(() => setCible(null), []);
  const refMenu = useRef(null);
  const refAjout = useRef(null);
  const saisieFaite = useCallback(() => setSaisie(null), []);

  useEffect(() => {
    const h = () => setPage(lirePage());
    window.addEventListener("hashchange", h);
    return () => window.removeEventListener("hashchange", h);
  }, []);
  useEffect(() => {
    if (!getToken()) return;
    api("/auth/me").then(setUser).catch((e) => { setToken(null); if (e.status !== 401) noterMotif("injoignable"); }).finally(() => setPret(true));
  }, []);
  useEffect(() => {
    const h = (e) => {
      if (refMenu.current && !refMenu.current.contains(e.target)) setMenuOuvert(false);
      if (refAjout.current && !refAjout.current.contains(e.target)) setAjoutOuvert(false);
    };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);

  const auth = fabriquerAuth(user);
  const rafraichir = useCallback(async () => {
    try {
      setNonLues((await api("/notifications/compteur")).non_lues);
      if (auth.peut("financier")) setATraiter((await api("/a-traiter")).total);
    } catch { /* silencieux : simple indicateur */ }
  }, [user]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!user) return;
    rafraichir();
    const t = setInterval(rafraichir, 60000);
    return () => clearInterval(t);
  }, [user, rafraichir]);

  if (!pret) return <div className="ouverture" role="status"><span className="rotation" aria-hidden="true" />Ouverture de votre session…</div>;
  if (!user) return <Login onLogin={setUser} />;

  const autorise = (cle) => PAGES[cle] && (!PAGES[cle].droit || auth.peut(PAGES[cle].droit));
  // page d'accueil selon le rôle : l'administrateur n'a pas de tableau de bord financier
  const accueil = auth.peut("financier") ? "dashboard" : auth.peut("administrer") ? "utilisateurs" : "notifications";
  const cle = autorise(page) ? page : accueil;
  const { Vue, titre, props } = PAGES[cle];
  const section = SECTIONS.find((s) => s.pages.includes(cle));
  const onglets = section ? section.pages.filter(autorise) : [];
  const aller = (p) => { window.location.hash = `/${p}`; setNavOuverte(false); setMenuOuvert(false); setAjoutOuvert(false); window.scrollTo?.(0, 0); };
  const allerVers = (p, texte) => { setCible(texte ? { page: p, texte } : null); aller(p); };
  const lienSection = (s) => {
    const permis = s.pages.filter(autorise);
    if (!permis.length) return null;
    const actif = section?.id === s.id;
    return (
      <button key={s.id} className={`nav-lien ${actif ? "actif" : ""}`} onClick={() => aller(permis[0])} aria-current={actif ? "page" : undefined}>
        <Icone nom={s.icone} />{s.titre}
        {s.id === "traiter" && aTraiter > 0 && <span className="nav-badge">{aTraiter > 99 ? "99+" : aTraiter}</span>}
      </button>
    );
  };

  return (
    <AuthContext.Provider value={auth}>
      <ConversationAssistant key={user.id_utilisateur}>
      <div className="app">
        <div className={`nav-fond ${navOuverte ? "ouvert" : ""}`} onClick={() => setNavOuverte(false)} />
        <nav className={`nav ${navOuverte ? "ouvert" : ""}`} aria-label="Navigation principale">
          <div className="marque"><div className="marque-logo"><Icone nom="portefeuille" /></div><div>Trésorerie<small>Gestion financière</small></div></div>
          <div className="nav-groupe">{SECTIONS.filter((s) => !s.bas).map(lienSection)}</div>
          <div className="nav-groupe nav-bas">{SECTIONS.filter((s) => s.bas).map(lienSection)}</div>
        </nav>

        <div className="corps">
          <header className="topbar">
            <button className="icone-btn burger" onClick={() => setNavOuverte(true)} aria-label="Ouvrir le menu"><Icone nom="menu" /></button>
            <h1>{section ? section.titre : titre}</h1>
            <div className="espace" />
            {auth.peut("financier") && <Recherche allerVers={allerVers} />}
            {auth.peut("saisir") && (
              <div className="profil" ref={refAjout}>
                <button className="btn btn-primaire" onClick={() => setAjoutOuvert((o) => !o)} aria-haspopup="menu" aria-expanded={ajoutOuvert}><Icone nom="plus" taille={16} />Nouveau</button>
                {ajoutOuvert && (
                  <div className="menu-liste" role="menu">
                    {NOUVEAU.map(([p, libelle]) => <button key={p} role="menuitem" onClick={() => { setSaisie(p); aller(p); }}>{libelle}</button>)}
                  </div>
                )}
              </div>
            )}
            {autorise("assistant") && (
              <button className={`btn btn-secondaire ${cle === "assistant" ? "actif" : ""}`} onClick={() => aller("assistant")}><Icone nom="assistant" taille={16} />Assistant</button>
            )}
            <button className="icone-btn" onClick={() => aller("notifications")} aria-label="Notifications">
              <Icone nom="cloche" />{nonLues > 0 && <span className="cloche-badge">{nonLues > 99 ? "99+" : nonLues}</span>}
            </button>
            <div className="profil" ref={refMenu}>
              <button className="profil-btn" onClick={() => setMenuOuvert((o) => !o)} aria-haspopup="menu" aria-expanded={menuOuvert}>
                <span className="avatar">{initiales(user)}</span>
                <span className="profil-nom"><b>{user.prenom} {user.nom}</b><small>{ROLES_LIB[user.role_libelle] || user.role_libelle}</small></span>
                <Icone nom="chevron" taille={16} />
              </button>
              {menuOuvert && (
                <div className="menu-liste" role="menu">
                  <button role="menuitem" onClick={() => { setMenuOuvert(false); setMdp(true); }}><Icone nom="cle" />Changer mon mot de passe</button>
                  <hr />
                  <button role="menuitem" onClick={() => { setToken(null); noterMotif("deconnecte"); setUser(null); window.location.hash = ""; }}><Icone nom="sortie" />Se déconnecter</button>
                </div>
              )}
            </div>
          </header>
          <main className="contenu">
            {onglets.length > 1 && (
              <div className="onglets-section"><Onglets valeur={cle} onChange={aller} options={onglets.map((p) => [p, PAGES[p].titre])} /></div>
            )}
            <div key={cle} className="page-anim"><Garde cle={cle}><Vue rafraichir={rafraichir} {...props} ouvrir={saisie === cle} onOuvert={saisieFaite}
              allerVers={allerVers} cherche={cible?.page === cle ? cible.texte : undefined} onCherche={cibleAtteinte} /></Garde></div>
          </main>
        </div>
        {mdp && <MonMotDePasse onClose={() => setMdp(false)} />}
        {autorise("assistant") && <BulleAssistant masquee={cle === "assistant"} onAgrandir={() => aller("assistant")} />}
      </div>
      </ConversationAssistant>
    </AuthContext.Provider>
  );
}
