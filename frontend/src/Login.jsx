import { useEffect, useRef, useState } from "react";
import { api, lireMotif, oublierMotif, setToken } from "./api";
import { Icone } from "./icones.jsx";

// Pourquoi on se retrouve sur cet écran.
const MOTIFS = {
  expiree: ["info", "Votre session a expiré. Reconnectez-vous pour reprendre où vous en étiez."],
  deconnecte: ["ok", "Vous êtes déconnecté."],
  injoignable: ["ko", "Le serveur n'a pas répondu à l'ouverture de l'application. Reconnectez-vous."],
};

// Chaque échec dit ce qui s'est passé, puis quoi faire.
function expliquer(erreur) {
  if (erreur.status === 401) return ["Adresse e-mail ou mot de passe incorrect.", "Vérifiez la saisie. Si cela continue, demandez à l'administrateur de vérifier votre compte."];
  if (erreur.status === 429) return ["Trop d'essais : la connexion est bloquée pendant 15 minutes.", "Patientez, ou demandez à l'administrateur de réinitialiser votre mot de passe pour débloquer le compte."];
  if (!erreur.status || erreur.status >= 500) return ["Le serveur ne répond pas.", "Réessayez dans un instant. Si cela continue, prévenez l'administrateur."];
  return ["La connexion a échoué.", erreur.message];
}

const verifier = (email, mdp) => ({
  email: !email.trim() ? "Saisissez votre adresse e-mail." : !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()) ? "Adresse incomplète. Exemple : nom@entreprise.mg" : "",
  mdp: !mdp ? "Saisissez votre mot de passe." : "",
});

export default function Login({ onLogin }) {
  const [email, setEmail] = useState("");
  const [mdp, setMdp] = useState("");
  const [visible, setVisible] = useState(false);
  const [majuscules, setMajuscules] = useState(false);
  const [fautes, setFautes] = useState({ email: "", mdp: "" });
  const [echec, setEchec] = useState(null);
  const [motif, setMotif] = useState(lireMotif);
  const [occupe, setOccupe] = useState(false);
  const champEmail = useRef(null);
  const champMdp = useRef(null);

  useEffect(() => {
    oublierMotif();
    const titre = document.title;
    document.title = "Connexion · Trésorerie";
    return () => { document.title = titre; };
  }, []);
  // après un refus, le curseur revient sur le mot de passe, déjà sélectionné : il suffit de le retaper
  useEffect(() => { if (echec) { champMdp.current?.focus(); champMdp.current?.select(); } }, [echec]);

  const saisir = (cle, fixer) => (e) => { fixer(e.target.value); setEchec(null); setFautes((f) => ({ ...f, [cle]: "" })); };
  const surveiller = (e) => setMajuscules(!!e.getModifierState?.("CapsLock"));

  const soumettre = async (e) => {
    e.preventDefault();
    if (occupe) return;
    const f = verifier(email, mdp);
    setFautes(f); setEchec(null); setMotif(null);
    if (f.email || f.mdp) { (f.email ? champEmail : champMdp).current.focus(); return; }
    setOccupe(true); setVisible(false);
    try {
      const { access_token } = await api("/auth/login", { method: "POST", form: new URLSearchParams({ username: email.trim(), password: mdp }) });
      setToken(access_token);
      onLogin(await api("/auth/me"));
    } catch (ex) { setEchec(expliquer(ex)); setOccupe(false); }
  };

  const maintenant = new Date();
  const jour = maintenant.toLocaleDateString("fr-FR", { weekday: "long" });
  const date = maintenant.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" }).replace(/^1 /, "1er ");

  return (
    <div className="connexion">
      <aside className="connexion-marque">
        <div className="marque"><div className="marque-logo"><Icone nom="portefeuille" /></div>Trésorerie</div>
        <p className="connexion-date"><span>{jour.charAt(0).toUpperCase() + jour.slice(1)}</span>{date}</p>
        <p className="connexion-objet">Recettes, dépenses, créances, dettes et budgets. Chaque opération est validée et tracée.</p>
      </aside>

      <main className="connexion-zone">
        <form className="connexion-form" onSubmit={soumettre} noValidate aria-busy={occupe}>
          <div className="connexion-logo"><div className="marque-logo"><Icone nom="portefeuille" /></div>Trésorerie</div>
          <header><h1>Connexion</h1><p>Utilisez le compte créé par votre administrateur.</p></header>

          {motif && MOTIFS[motif] && <div className={`bandeau ${MOTIFS[motif][0]}`} role="status"><Icone nom={motif === "deconnecte" ? "check" : motif === "expiree" ? "info" : "alerte"} />{MOTIFS[motif][1]}</div>}
          {echec && <div className="bandeau ko" role="alert"><Icone nom="alerte" /><div><b>{echec[0]}</b><br />{echec[1]}</div></div>}

          <div className="champ">
            <label htmlFor="c-email">Adresse e-mail</label>
            <input id="c-email" ref={champEmail} type="email" inputMode="email" value={email} onChange={saisir("email", setEmail)} autoComplete="username" autoCapitalize="none" spellCheck={false}
              autoFocus readOnly={occupe} aria-invalid={!!fautes.email} aria-describedby={fautes.email ? "c-email-faute" : undefined} />
            {fautes.email && <small id="c-email-faute" className="faute" role="alert"><Icone nom="alerte" taille={14} />{fautes.email}</small>}
          </div>

          <div className="champ">
            <label htmlFor="c-mdp">Mot de passe</label>
            <div className="saisie-secret">
              <input id="c-mdp" ref={champMdp} type={visible ? "text" : "password"} value={mdp} onChange={saisir("mdp", setMdp)} autoComplete="current-password" autoCapitalize="none" spellCheck={false}
                onKeyDown={surveiller} onKeyUp={surveiller} onBlur={() => setMajuscules(false)} readOnly={occupe} aria-invalid={!!fautes.mdp}
                aria-describedby={[fautes.mdp && "c-mdp-faute", majuscules && "c-majuscules"].filter(Boolean).join(" ") || undefined} />
              <button type="button" onClick={() => setVisible((v) => !v)} aria-label={visible ? "Masquer le mot de passe" : "Afficher le mot de passe"} aria-controls="c-mdp">{visible ? "Masquer" : "Afficher"}</button>
            </div>
            {fautes.mdp && <small id="c-mdp-faute" className="faute" role="alert"><Icone nom="alerte" taille={14} />{fautes.mdp}</small>}
            {majuscules && <small id="c-majuscules" className="avis" role="status"><Icone nom="info" taille={14} />La touche Verr. Maj est activée.</small>}
          </div>

          <button className="btn btn-primaire" disabled={occupe}>{occupe && <span className="rotation" aria-hidden="true" />}{occupe ? "Connexion en cours…" : "Se connecter"}</button>

          <details className="connexion-aide">
            <summary>Mot de passe oublié ?</summary>
            <p>Demandez à l'administrateur de le réinitialiser. Il vous en donnera un nouveau, que vous pourrez changer après connexion, dans le menu à votre nom.</p>
          </details>
        </form>
      </main>
    </div>
  );
}
