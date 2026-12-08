/* Bouquilibre — le compte et le carnet : favoris, listes, surlignages, fiches, journaux, lectures.
   Le carnet appartient à un compte (Supabase Auth) : il est copié dans le navigateur pendant la connexion,
   enregistré en ligne, et effacé de l'appareil à la déconnexion. */
(() => {
  "use strict";
  const CLE = "bql-carnet";
  const CLE_SESSION = "bql-session", CLE_PROPRIO = "bql-carnet-proprio";
  const corps = document.body || document.documentElement;
  const SB = corps.dataset.sbUrl, ANON = corps.dataset.sbCle;
  const racineSite = corps.dataset.racine || "";

  /* ---------- compte ---------- */
  const lireSession = () => { try { return JSON.parse(localStorage.getItem(CLE_SESSION)); } catch { return null; } };
  let session = lireSession();
  const garderSession = (s) => {
    session = s && s.access_token ? { access_token: s.access_token, refresh_token: s.refresh_token,
      expires_at: s.expires_at || Math.floor(Date.now() / 1000) + (s.expires_in || 3600), user: { id: s.user?.id, email: s.user?.email } } : null;
    try { session ? localStorage.setItem(CLE_SESSION, JSON.stringify(session)) : localStorage.removeItem(CLE_SESSION); } catch { /* rien */ }
  };
  const auth = async (chemin, corpsRequete, jeton) => {
    const r = await fetch(`${SB}/auth/v1/${chemin}`, { method: "POST", headers: { apikey: ANON, "Content-Type": "application/json", ...(jeton ? { Authorization: `Bearer ${jeton}` } : {}) }, body: JSON.stringify(corpsRequete || {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(traduire(d.msg || d.error_description || d.message || d.error || "Erreur"));
    return d;
  };
  const traduire = (m) => ({
    "Invalid login credentials": "E-mail ou mot de passe incorrect.",
    "Email not confirmed": "Confirme d’abord ton adresse avec le lien reçu par e-mail.",
    "User already registered": "Un compte existe déjà avec cette adresse : connecte-toi.",
    "Password should be at least 6 characters.": "Le mot de passe doit faire au moins 6 caractères.",
  }[m] || (/rate limit/i.test(m) ? "Trop d’essais : réessaie dans quelques minutes." : m));
  async function jeton() {
    if (!session) return null;
    if (session.expires_at - 60 < Date.now() / 1000) {
      try { garderSession(await auth("token?grant_type=refresh_token", { refresh_token: session.refresh_token })); }
      catch { garderSession(null); return null; }
    }
    return session.access_token;
  }
  // retour du lien de confirmation envoyé par e-mail (#access_token=…)
  if (location.hash.includes("access_token=")) {
    const h = new URLSearchParams(location.hash.slice(1));
    const at = h.get("access_token");
    try {
      const charge = JSON.parse(atob(at.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
      garderSession({ access_token: at, refresh_token: h.get("refresh_token"), expires_at: Number(h.get("expires_at")) || undefined,
        expires_in: Number(h.get("expires_in")) || 3600, user: { id: charge.sub, email: charge.email } });
    } catch { /* lien invalide */ }
    history.replaceState(null, "", location.pathname + location.search);
  }

  const vide = () => ({ version: 1, livres: {}, favoris: {}, listes: {}, surlignages: [], fiches: {}, journaux: {}, lectures: {} });
  let donnees;
  try { donnees = Object.assign(vide(), JSON.parse(localStorage.getItem(CLE)) || {}); } catch { donnees = vide(); }

  // reprise des anciennes clés (première version du site)
  try {
    const anciens = JSON.parse(localStorage.getItem("bql-favoris") || "null");
    if (anciens) {
      Object.entries(anciens).forEach(([id, f]) => {
        donnees.favoris[id] = { date: f.date || Date.now() };
        donnees.livres[id] = donnees.livres[id] || { titre: f.titre, auteur: "", lien: f.lien };
      });
      localStorage.removeItem("bql-favoris");
    }
  } catch { /* rien */ }

  // un carnet resté d'un autre compte (ou d'avant la connexion) n'est jamais montré à quelqu'un d'autre
  const proprio = localStorage.getItem(CLE_PROPRIO) || "";
  if (session && proprio && proprio !== session.user.id) donnees = vide();
  if (!session && proprio) { donnees = vide(); try { localStorage.removeItem(CLE); localStorage.removeItem(CLE_PROPRIO); } catch { /* rien */ } }

  const ecouteurs = new Set();
  let envoi = null;
  const ecrireLocal = () => { try { localStorage.setItem(CLE, JSON.stringify(donnees)); if (session) localStorage.setItem(CLE_PROPRIO, session.user.id); } catch { /* rien */ } };
  async function pousser() {
    clearTimeout(envoi); envoi = null;
    const j = await jeton(); if (!j) return;
    try {
      await fetch(`${SB}/rest/v1/bql_carnets`, { method: "POST", keepalive: true,
        headers: { apikey: ANON, Authorization: `Bearer ${j}`, "Content-Type": "application/json", Prefer: "resolution=merge-duplicates,return=minimal" },
        body: JSON.stringify({ user_id: session.user.id, donnees, maj: new Date(donnees.maj || Date.now()).toISOString() }) });
    } catch { /* on réessaiera au prochain changement */ }
  }
  const sauver = () => {
    donnees.maj = Date.now();
    ecrireLocal();
    if (session) { clearTimeout(envoi); envoi = setTimeout(pousser, 1200); }
    ecouteurs.forEach((f) => f(donnees));
  };
  addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden" && envoi) pousser(); });
  addEventListener("pagehide", () => { if (envoi) pousser(); });
  const uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 7);

  function toast(message) {
    const t = document.querySelector(".toast");
    if (!t) return;
    t.textContent = message;
    t.classList.add("visible");
    clearTimeout(toast.minuteur);
    toast.minuteur = setTimeout(() => t.classList.remove("visible"), 2600);
  }

  const livreDepuis = (el) => ({
    id: String(el.dataset.id),
    titre: el.dataset.titreLivre || "",
    auteur: el.dataset.auteurLivre || "",
    lien: el.dataset.lien || "",
    ...(el.dataset.couv !== undefined ? { couv: el.dataset.couv } : {}),
  });

  const Carnet = {
    donnees: () => donnees,
    ecouter: (f) => ecouteurs.add(f),
    toast,
    uid,
    memoriserLivre(l) {
      if (l && l.couv === undefined) delete l.couv;
      if (!l?.id) return;
      const avant = donnees.livres[l.id];
      if (!avant || avant.titre !== l.titre || avant.lien !== l.lien || (l.couv !== undefined && avant.couv !== l.couv)) { donnees.livres[l.id] = { titre: l.titre, auteur: l.auteur, lien: l.lien, ...(l.couv !== undefined ? { couv: l.couv } : {}) }; sauver(); }
    },
    livre: (id) => donnees.livres[id] || { titre: "Livre " + id, auteur: "", lien: "" },

    // favoris
    estFavori: (id) => !!donnees.favoris[id],
    basculerFavori(l) {
      if (!Compte.exiger("garder tes favoris")) return;
      this.memoriserLivre(l);
      if (donnees.favoris[l.id]) { delete donnees.favoris[l.id]; toast("Retiré de tes favoris"); }
      else { donnees.favoris[l.id] = { date: Date.now() }; toast("♥ Ajouté à tes favoris"); }
      sauver();
    },

    // listes
    listes: () => Object.values(donnees.listes).sort((a, b) => b.date - a.date),
    creerListe(nom) {
      if (!Compte.exiger("créer tes listes")) return null;
      nom = (nom || "").trim().slice(0, 60);
      if (!nom) return null;
      const id = uid();
      donnees.listes[id] = { id, nom, livres: [], date: Date.now() };
      sauver();
      return id;
    },
    renommerListe(id, nom) { if (donnees.listes[id] && nom.trim()) { donnees.listes[id].nom = nom.trim().slice(0, 60); sauver(); } },
    supprimerListe(id) { delete donnees.listes[id]; sauver(); },
    basculerDansListe(idListe, l) {
      const liste = donnees.listes[idListe];
      if (!liste) return;
      this.memoriserLivre(l);
      const i = liste.livres.indexOf(l.id);
      if (i >= 0) { liste.livres.splice(i, 1); toast(`Retiré de « ${liste.nom} »`); }
      else { liste.livres.unshift(l.id); toast(`✦ Ajouté à « ${liste.nom} »`); }
      liste.date = Date.now();
      sauver();
    },

    // surlignages et notes
    surlignagesDe: (livre) => donnees.surlignages.filter((s) => s.livre === String(livre)),
    ajouterSurlignage(s) { if (!Compte.exiger("garder tes surlignages")) return null; const n = { id: uid(), date: Date.now(), note: "", ...s, livre: String(s.livre) }; donnees.surlignages.push(n); sauver(); return n; },
    modifierSurlignage(id, champs) { const s = donnees.surlignages.find((x) => x.id === id); if (s) { Object.assign(s, champs); sauver(); } return s; },
    supprimerSurlignage(id) { donnees.surlignages = donnees.surlignages.filter((x) => x.id !== id); sauver(); },

    // fiches et journaux
    fiche: (livre) => donnees.fiches[livre] || {},
    enregistrerFiche(livre, champs) { if (!Compte.exiger("remplir tes fiches de lecture")) return; donnees.fiches[livre] = { ...(donnees.fiches[livre] || {}), ...champs, date: Date.now() }; sauver(); },
    journal: (livre) => donnees.journaux[livre] || [],
    ajouterJournal(livre, texte) { if (!Compte.exiger("écrire ton journal")) return; (donnees.journaux[livre] = donnees.journaux[livre] || []).unshift({ id: uid(), date: Date.now(), texte }); sauver(); },
    supprimerJournal(livre, id) { donnees.journaux[livre] = (donnees.journaux[livre] || []).filter((j) => j.id !== id); if (!donnees.journaux[livre].length) delete donnees.journaux[livre]; sauver(); },

    // lectures en cours
    noterLecture(livre, infos) { if (!session) return; donnees.lectures[livre] = { ...(donnees.lectures[livre] || {}), ...infos, date: Date.now() }; sauver(); },

    // sauvegardes
    exporter() {
      const blob = new Blob([JSON.stringify(donnees, null, 1)], { type: "application/json" });
      const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `carnet-bouquilibre-${new Date().toISOString().slice(0, 10)}.json` });
      document.body.appendChild(a); a.click(); a.remove();
    },
    importer(objet, silencieux) {
      if (!silencieux && !Compte.exiger("importer un carnet")) return;
      if (!objet || typeof objet !== "object") throw new Error("Fichier invalide");
      Object.assign(donnees.livres, objet.livres || {});
      Object.assign(donnees.favoris, objet.favoris || {});
      Object.values(objet.listes || {}).forEach((l) => { if (!donnees.listes[l.id]) donnees.listes[l.id] = l; });
      const ids = new Set(donnees.surlignages.map((s) => s.id));
      (objet.surlignages || []).forEach((s) => { if (!ids.has(s.id)) donnees.surlignages.push(s); });
      Object.entries(objet.fiches || {}).forEach(([k, v]) => { if (!donnees.fiches[k]) donnees.fiches[k] = v; });
      Object.entries(objet.journaux || {}).forEach(([k, v]) => { donnees.journaux[k] = [...(donnees.journaux[k] || []), ...v.filter((j) => !(donnees.journaux[k] || []).some((x) => x.id === j.id))]; });
      Object.entries(objet.lectures || {}).forEach(([k, v]) => { if (!donnees.lectures[k] || donnees.lectures[k].date < v.date) donnees.lectures[k] = v; });
      sauver();
    },
  };
  window.Carnet = Carnet;

  /* ---------- API du compte ---------- */
  const Compte = {
    connecte: () => !!session,
    email: () => session?.user?.email || "",
    exiger(pourquoi) {
      if (session) return true;
      ouvrirFenetreCompte(pourquoi);
      return false;
    },
    async connecter(email, mdp) { garderSession(await auth("token?grant_type=password", { email, password: mdp })); await synchroniser(true); },
    async inscrire(email, mdp) {
      const d = await auth(`signup?redirect_to=${encodeURIComponent(new URL(racineSite + "mon-espace.html", location.href).href)}`, { email, password: mdp });
      if (d.access_token) { garderSession(d); await synchroniser(true); return "connecte"; }
      return "confirmer";
    },
    async oublie(email) { await auth(`recover?redirect_to=${encodeURIComponent(new URL(racineSite + "mon-espace.html", location.href).href)}`, { email }); },
    async changerMotDePasse(mdp) {
      const j = await jeton(); if (!j) throw new Error("Reconnecte-toi.");
      const r = await fetch(`${SB}/auth/v1/user`, { method: "PUT", headers: { apikey: ANON, Authorization: `Bearer ${j}`, "Content-Type": "application/json" }, body: JSON.stringify({ password: mdp }) });
      if (!r.ok) throw new Error(traduire((await r.json().catch(() => ({}))).msg || "Erreur"));
    },
    async deconnecter() {
      if (envoi) await pousser();
      const j = session?.access_token;
      if (j) fetch(`${SB}/auth/v1/logout`, { method: "POST", headers: { apikey: ANON, Authorization: `Bearer ${j}` } }).catch(() => {});
      garderSession(null);
      donnees = vide();
      try { localStorage.removeItem(CLE); localStorage.removeItem(CLE_PROPRIO); localStorage.removeItem("bql-livres-critiques"); } catch { /* rien */ }
      location.href = racineSite + "mon-espace.html";
    },
  };
  window.Compte = Compte;

  // récupère le carnet du compte ; au premier passage, les notes prises avant la connexion y sont ajoutées
  async function synchroniser(apresConnexion) {
    const j = await jeton(); if (!j) return;
    let distant = null;
    try {
      const r = await fetch(`${SB}/rest/v1/bql_carnets?user_id=eq.${session.user.id}&select=donnees,maj`, { headers: { apikey: ANON, Authorization: `Bearer ${j}` } });
      if (r.ok) distant = (await r.json())[0] || null;
    } catch { return; }
    const local = donnees;
    const memeProprio = localStorage.getItem(CLE_PROPRIO) === session.user.id;
    const localSansProprio = !localStorage.getItem(CLE_PROPRIO);
    const aDuContenu = (d) => d && (Object.keys(d.favoris || {}).length || Object.keys(d.listes || {}).length || (d.surlignages || []).length || Object.keys(d.fiches || {}).length || Object.keys(d.journaux || {}).length);
    if (distant) {
      const enLigne = Object.assign(vide(), distant.donnees || {});
      if (memeProprio && (local.maj || 0) > (enLigne.maj || 0)) { ecrireLocal(); pousser(); return; }
      donnees = enLigne;
      if (apresConnexion && localSansProprio && aDuContenu(local)) { Carnet.importer(local, true); }
      ecrireLocal();
      if (apresConnexion && localSansProprio && aDuContenu(local)) pousser();
    } else {
      if (!(memeProprio || localSansProprio)) donnees = vide();
      ecrireLocal(); await pousser();
    }
    ecouteurs.forEach((f) => f(donnees));
    dispatchEvent(new Event("bql-carnet-synchro"));
  }
  if (session) synchroniser(false);

  /* ---------- fenêtre « connecte-toi » ---------- */
  function ouvrirFenetreCompte(pourquoi) {
    document.querySelector(".fenetre-compte")?.remove();
    const f = document.createElement("div");
    f.className = "fenetre-compte";
    f.setAttribute("role", "dialog"); f.setAttribute("aria-modal", "true"); f.setAttribute("aria-label", "Se connecter");
    f.innerHTML = `<div class="fc-boite">
      <button class="fc-fermer" aria-label="Fermer">×</button>
      <img src="${racineSite}assets/images/objets/sticker-coeur.svg" alt="">
      <h2>Connecte-toi pour ${pourquoi || "garder tes lectures"}</h2>
      <p>Tes favoris, listes, surlignages, notes et fiches sont rangés dans <b>ton espace</b>, liés à ton compte : tu les retrouves sur tous tes appareils, et personne d’autre ne les voit.</p>
      <div class="fc-boutons"><a class="bouton bouton-plein" href="${racineSite}mon-espace.html?retour=${encodeURIComponent(location.pathname + location.search)}#compte">Se connecter</a>
      <a class="bouton" href="${racineSite}mon-espace.html?creer=1&retour=${encodeURIComponent(location.pathname + location.search)}#compte">Créer un compte</a></div></div>`;
    f.addEventListener("click", (ev) => { if (ev.target === f || ev.target.closest(".fc-fermer")) f.remove(); });
    document.body.appendChild(f);
    f.querySelector(".bouton-plein").focus();
  }

  /* ---------- boutons cœur et « Ajouter à une liste », partout sur le site ---------- */
  const majCoeurs = () => document.querySelectorAll("[data-favori]").forEach((b) => {
    const actif = Carnet.estFavori(String(b.dataset.id));
    b.classList.toggle("actif", actif);
    b.setAttribute("aria-pressed", actif);
    b.setAttribute("aria-label", actif ? "Retirer des favoris" : "Ajouter aux favoris");
  });
  window.majCoeurs = majCoeurs;
  Carnet.ecouter(majCoeurs);

  let menuListes = null;
  const fermerMenu = () => { menuListes?.remove(); menuListes = null; };
  const ouvrirMenuListes = (bouton) => {
    fermerMenu();
    const livre = livreDepuis(bouton);
    const menu = document.createElement("div");
    menu.className = "menu-listes";
    menu.setAttribute("role", "dialog");
    menu.setAttribute("aria-label", "Ajouter à une liste");
    const dessiner = () => {
      const listes = Carnet.listes();
      menu.innerHTML = `<p class="menu-titre">Ajouter « ${livre.titre.replace(/</g, "&lt;")} » à…</p>
        ${listes.length ? "" : '<p class="menu-vide">Tu n’as pas encore de liste.</p>'}
        <ul>${listes.map((l) => `<li><label><input type="checkbox" data-liste-id="${l.id}" ${l.livres.includes(livre.id) ? "checked" : ""}> ${l.nom.replace(/</g, "&lt;")} <small>${l.livres.length}</small></label></li>`).join("")}</ul>
        <form class="menu-nouvelle"><input type="text" placeholder="Nouvelle liste…" maxlength="60" aria-label="Nom de la nouvelle liste"><button class="bouton bouton-plein">Créer</button></form>
        <button class="menu-fermer" aria-label="Fermer">×</button>`;
    };
    dessiner();
    menu.addEventListener("change", (ev) => { const id = ev.target.dataset.listeId; if (id) Carnet.basculerDansListe(id, livre); });
    menu.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const champ = menu.querySelector(".menu-nouvelle input");
      const id = Carnet.creerListe(champ.value);
      if (id) { Carnet.basculerDansListe(id, livre); dessiner(); }
    });
    menu.addEventListener("click", (ev) => { if (ev.target.closest(".menu-fermer")) fermerMenu(); });
    document.body.appendChild(menu);
    const r = bouton.getBoundingClientRect();
    const largeur = Math.min(300, innerWidth - 24);
    menu.style.width = largeur + "px";
    menu.style.left = Math.max(12, Math.min(r.left + scrollX, scrollX + innerWidth - largeur - 12)) + "px";
    menu.style.top = r.bottom + scrollY + 8 + "px";
    menuListes = menu;
    menu.querySelector("input")?.focus();
  };

  document.addEventListener("click", (ev) => {
    const coeur = ev.target.closest("[data-favori]");
    if (coeur) { ev.preventDefault(); Carnet.basculerFavori(livreDepuis(coeur)); return; }
    const ajout = ev.target.closest("[data-ajout-liste]");
    if (ajout) { ev.preventDefault(); ev.stopPropagation(); if (Compte.exiger("ranger tes livres dans des listes")) ouvrirMenuListes(ajout); return; }
    const creer = ev.target.closest("[data-creer-liste]");
    if (creer) {
      if (!Compte.exiger("créer tes listes")) return;
      const nom = prompt("Nom de ta nouvelle liste :");
      if (nom && Carnet.creerListe(nom)) toast(`✦ Liste « ${nom.trim()} » créée`);
      return;
    }
    if (menuListes && !ev.target.closest(".menu-listes")) fermerMenu();
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") fermerMenu(); });
  document.addEventListener("DOMContentLoaded", majCoeurs);
})();
