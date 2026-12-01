import { createContext, useContext, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Alerte, PageTete, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { useAuth } from "./auth.jsx";

const SUGGESTIONS = [
  "Quelle est ma situation de trésorerie aujourd'hui ?",
  "Quelles factures clients sont en retard ?",
  "Où en sont mes budgets ce mois-ci ?",
  "Quel sera mon solde dans 30 jours ?",
  "Résume les dépenses du mois par catégorie.",
  "Quels bons de commande sont à régler ?",
  "Comment réaliser une prévision ?",
  "Comment faire un transfert ?",
];
// Réservées aux rôles qui ont le droit « auditer » (comme côté serveur) : sinon la réponse serait un refus.
const SUGGESTIONS_CONSEIL = [
  "Pourquoi ma trésorerie a baissé ce mois ?",
  "Quelles sont mes priorités aujourd'hui ?",
  "Compare ce mois avec le mois dernier.",
];

const Discussion = createContext(null);

// La conversation est gardée au-dessus des écrans : la bulle et la page « Assistant » montrent la même,
// et elle reste là quand on change d'écran. Elle disparaît à la déconnexion.
export function ConversationAssistant({ children }) {
  const ui = useUI();
  const [msgs, setMsgs] = useState([]);
  const [texte, setTexte] = useState("");
  const [charge, setCharge] = useState(false);

  const envoyer = async (contenu) => {
    const t = (contenu ?? texte).trim();
    if (!t || charge) return;
    const suite = [...msgs, { role: "user", content: t }];
    setMsgs(suite); setTexte(""); setCharge(true);
    try {
      const r = await api("/agent/chat", { method: "POST", body: { messages: suite.slice(-20).map(({ role, content }) => ({ role, content })) } });
      setMsgs([...suite, { role: "assistant", content: r.reponse, liens: r.liens || [], propositions: (r.propositions || []).map((p) => ({ ...p, etat: "attente" })) }]);
    } catch (e) { ui.erreur(e.message); }
    finally { setCharge(false); }
  };

  const maj = (i, j, patch) => setMsgs((ms) => ms.map((m, k) => (k !== i ? m : { ...m, propositions: m.propositions.map((p, l) => (l !== j ? p : { ...p, ...patch })) })));
  const decider = async (i, j, accepter) => {
    const p = msgs[i].propositions[j];
    if (!accepter) { maj(i, j, { etat: "refuse" }); return; }
    maj(i, j, { etat: "en_cours" });
    try {
      const r = await api("/agent/executer", { method: "POST", body: { token: p.token } });
      maj(i, j, { etat: "fait" });
      setMsgs((ms) => [...ms, { role: "assistant", content: r.message }]);
    } catch (e) { maj(i, j, { etat: "erreur", detail: e.message }); }
  };

  return <Discussion.Provider value={{ msgs, texte, setTexte, charge, envoyer, decider }}>{children}</Discussion.Provider>;
}

function useStatut() {
  const { donnees: statut } = useChargement(() => api("/agent/statut"), []);
  return { statut, actif: statut ? statut.actif : true };
}

function Echange({ statut, actif, compact = false, onNaviguer }) {
  const { peut } = useAuth();
  const suggestions = peut("auditer") ? [...SUGGESTIONS, ...SUGGESTIONS_CONSEIL] : SUGGESTIONS;
  const { msgs, texte, setTexte, charge, envoyer, decider } = useContext(Discussion);
  const fil = useRef(null);
  const saisie = useRef(null);
  useEffect(() => { if (compact) saisie.current?.focus(); }, [compact]);

  // Seule la liste des messages défile (scrollIntoView() ferait aussi défiler la page). On ne bouge qu'à l'arrivée d'un message :
  // confirmer ou refuser une action ne doit pas déplacer la lecture. Une réponse plus haute que la zone s'affiche depuis son début.
  useEffect(() => {
    const el = fil.current;
    if (!el || !msgs.length) return;
    let haut = el.scrollHeight - el.clientHeight;
    if (!charge && msgs[msgs.length - 1].role === "assistant") {
      const reponse = [...el.querySelectorAll(".bulle.assistant")].pop();
      haut = Math.min(haut, el.scrollTop + reponse.getBoundingClientRect().top - el.getBoundingClientRect().top - 12);
    }
    if (el.scrollTo) el.scrollTo({ top: haut, behavior: "smooth" });
    else el.scrollTop = haut;
  }, [msgs.length, charge]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      {!actif && <Alerte ton="ko">L'assistant n'est pas actif. {statut.detail}</Alerte>}
      {actif && statut?.detail && !compact && <Alerte ton="info">{statut.detail}</Alerte>}
      <section className="carte chat">
        <div className="chat-fil" ref={fil} role="log" aria-label="Conversation" tabIndex={0}>
          {!msgs.length && (
            <div>
              <h3>Comment puis-je vous aider ?</h3>
              <p className="texte-doux" style={{ marginTop: 6, maxWidth: 560 }}>Posez une question sur votre trésorerie, vos créances et dettes, vos budgets ou vos prévisions. L'assistant peut aussi préparer une création : rien n'est enregistré sans votre confirmation, et il ne valide jamais une opération.</p>
              <div className="suggestions">{(compact ? suggestions.slice(0, 4) : suggestions).map((s) => <button key={s} onClick={() => envoyer(s)} disabled={!actif}>{s}</button>)}</div>
            </div>
          )}
          {msgs.map((m, i) => (
            <div key={i} style={{ display: "contents" }}>
              <div className={`bulle ${m.role}`}>{m.content}</div>
              {(m.liens || []).length > 0 && (
                <div className="actions" style={{ margin: "-4px 0 8px" }}>
                  {m.liens.map((l) => <button key={l.page + l.libelle} className="btn btn-secondaire btn-sm" onClick={() => { window.location.hash = `/${l.page}`; onNaviguer?.(); }}>{l.libelle}</button>)}
                </div>
              )}
              {(m.propositions || []).map((p, j) => (
                <div className="proposition" key={j}>
                  <b>Action proposée</b><div>{p.description}</div>
                  {p.etat === "attente" && <div className="actions"><button className="btn btn-primaire btn-sm" onClick={() => decider(i, j, true)}>Confirmer</button><button className="btn btn-secondaire btn-sm" onClick={() => decider(i, j, false)}>Refuser</button></div>}
                  {p.etat === "en_cours" && <div className="texte-doux">Exécution…</div>}
                  {p.etat === "fait" && <div className="texte-ok" style={{ marginTop: 8 }}>Confirmée et enregistrée.</div>}
                  {p.etat === "refuse" && <div className="texte-doux" style={{ marginTop: 8 }}>Refusée.</div>}
                  {p.etat === "erreur" && <div className="texte-ko" style={{ marginTop: 8 }}>{p.detail}</div>}
                </div>
              ))}
            </div>
          ))}
          {charge && <div className="bulle assistant texte-doux">Analyse en cours{statut?.local ? " (un modèle local peut prendre plusieurs dizaines de secondes)" : ""}…</div>}
        </div>
        <form className="chat-saisie" onSubmit={(e) => { e.preventDefault(); envoyer(); }}>
          <textarea ref={saisie} rows={compact ? 1 : 2} placeholder="Votre question" value={texte} disabled={!actif} aria-label="Votre question" onChange={(e) => setTexte(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); envoyer(); } }} />
          <button className="btn btn-primaire" disabled={charge || !actif} aria-label={compact ? "Envoyer" : undefined}><Icone nom="envoyer" taille={16} />{!compact && "Envoyer"}</button>
        </form>
      </section>
    </>
  );
}

export default function Agent() {
  const { statut, actif } = useStatut();
  return (
    <div className="assistant-page">
      <PageTete titre="Assistant" sousTitre={statut?.modele ? `Modèle : ${statut.modele}${statut.local ? " — exécuté sur cette machine, vos données ne sortent pas" : ""}` : undefined} />
      <Echange statut={statut} actif={actif} />
    </div>
  );
}

function Fenetre({ onClose, onAgrandir }) {
  const { statut, actif } = useStatut();
  return (
    <div className="fenetre-assistant" role="dialog" aria-label="Discussion avec l'assistant" onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}>
      <div className="fenetre-tete">
        <Icone nom="assistant" taille={18} /><b>Assistant</b>
        <button className="btn btn-lien btn-sm" onClick={onAgrandir}>Agrandir</button>
        <button className="icone-btn" onClick={onClose} aria-label="Fermer la discussion"><Icone nom="fermer" taille={16} /></button>
      </div>
      <Echange statut={statut} actif={actif} compact onNaviguer={onClose} />
    </div>
  );
}

// Bulle en bas à droite : discuter avec l'assistant sans quitter l'écran en cours.
export function BulleAssistant({ masquee, onAgrandir }) {
  const { msgs, charge } = useContext(Discussion);
  const [ouverte, setOuverte] = useState(false);
  const [lus, setLus] = useState(0);
  const bouton = useRef(null);
  const visible = ouverte || masquee;
  useEffect(() => { if (visible) setLus(msgs.length); }, [visible, msgs.length]);
  useEffect(() => { if (masquee) setOuverte(false); }, [masquee]);
  if (masquee) return null;
  const nouvelle = !ouverte && !charge && msgs.length > lus && msgs[msgs.length - 1]?.role === "assistant";
  const fermer = () => { setOuverte(false); bouton.current?.focus(); };
  return (
    <>
      {ouverte && <Fenetre onClose={fermer} onAgrandir={() => { setOuverte(false); onAgrandir(); }} />}
      <button ref={bouton} className="bulle-assistant" onClick={() => setOuverte((o) => !o)} aria-expanded={ouverte}
        aria-label={ouverte ? "Réduire la discussion" : nouvelle ? "Discuter avec l'assistant : nouvelle réponse" : "Discuter avec l'assistant"} title="Discuter avec l'assistant">
        <Icone nom={ouverte ? "fermer" : "assistant"} taille={24} />{nouvelle && <span className="bulle-point" />}
      </button>
    </>
  );
}
