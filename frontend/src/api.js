const BASE = "/api";

export const getToken = () => localStorage.getItem("token");
export const setToken = (t) => (t ? localStorage.setItem("token", t) : localStorage.removeItem("token"));

// Pourquoi l'écran de connexion s'affiche (« expiree », « deconnecte », « injoignable ») : lu une seule fois.
const MOTIF = "motif_connexion";
export const noterMotif = (m) => { try { sessionStorage.setItem(MOTIF, m); } catch { /* simple message */ } };
export const lireMotif = () => { try { return sessionStorage.getItem(MOTIF); } catch { return null; } };
export const oublierMotif = () => { try { sessionStorage.removeItem(MOTIF); } catch { /* simple message */ } };

export async function api(path, { method = "GET", body, form } = {}) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload;
  if (form) payload = form;
  else if (body) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(BASE + path, { method, headers, body: payload });
  if (res.status === 401 && path !== "/auth/login") {
    setToken(null);
    noterMotif("expiree");
    window.location.reload();
    // la page se recharge : ne rien afficher entre-temps, sinon le motif serait lu (et effacé) avant le rechargement
    return new Promise(() => {});
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const d = data?.detail;
    const erreur = new Error(typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => x.msg).join(", ") : `Erreur ${res.status}`);
    erreur.status = res.status;
    throw erreur;
  }
  return data;
}

export async function telecharger(path, nom) {
  const res = await fetch(BASE + path, { headers: { Authorization: `Bearer ${getToken()}` } });
  if (!res.ok) throw new Error("Téléchargement impossible");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = nom;
  a.click();
  URL.revokeObjectURL(url);
}

// Adresse temporaire d'un fichier protégé, pour l'afficher dans la page (à libérer avec URL.revokeObjectURL).
export async function adresseFichier(path) {
  const res = await fetch(BASE + path, { headers: { Authorization: `Bearer ${getToken()}` } });
  if (!res.ok) throw new Error("Document introuvable");
  const contenu = await res.blob();
  return { url: URL.createObjectURL(contenu), type: contenu.type };
}

export const qs = (obj) => {
  const p = new URLSearchParams();
  Object.entries(obj).forEach(([k, v]) => v !== "" && v !== null && v !== undefined && p.set(k, v));
  const s = p.toString();
  return s ? `?${s}` : "";
};
