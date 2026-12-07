/* Bouquilibre — le carnet : favoris, listes, surlignages, fiches, journaux, lectures.
   Tout est enregistré dans le navigateur (localStorage), sans compte. */
(() => {
  "use strict";
  const CLE = "bql-carnet";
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

  const ecouteurs = new Set();
  const sauver = () => {
    try { localStorage.setItem(CLE, JSON.stringify(donnees)); } catch { toast("Ton navigateur bloque l’enregistrement : le carnet ne sera pas gardé."); }
    ecouteurs.forEach((f) => f(donnees));
  };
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
      this.memoriserLivre(l);
      if (donnees.favoris[l.id]) { delete donnees.favoris[l.id]; toast("Retiré de tes favoris"); }
      else { donnees.favoris[l.id] = { date: Date.now() }; toast("♥ Ajouté à tes favoris"); }
      sauver();
    },

    // listes
    listes: () => Object.values(donnees.listes).sort((a, b) => b.date - a.date),
    creerListe(nom) {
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
    ajouterSurlignage(s) { const n = { id: uid(), date: Date.now(), note: "", ...s, livre: String(s.livre) }; donnees.surlignages.push(n); sauver(); return n; },
    modifierSurlignage(id, champs) { const s = donnees.surlignages.find((x) => x.id === id); if (s) { Object.assign(s, champs); sauver(); } return s; },
    supprimerSurlignage(id) { donnees.surlignages = donnees.surlignages.filter((x) => x.id !== id); sauver(); },

    // fiches et journaux
    fiche: (livre) => donnees.fiches[livre] || {},
    enregistrerFiche(livre, champs) { donnees.fiches[livre] = { ...(donnees.fiches[livre] || {}), ...champs, date: Date.now() }; sauver(); },
    journal: (livre) => donnees.journaux[livre] || [],
    ajouterJournal(livre, texte) { (donnees.journaux[livre] = donnees.journaux[livre] || []).unshift({ id: uid(), date: Date.now(), texte }); sauver(); },
    supprimerJournal(livre, id) { donnees.journaux[livre] = (donnees.journaux[livre] || []).filter((j) => j.id !== id); if (!donnees.journaux[livre].length) delete donnees.journaux[livre]; sauver(); },

    // lectures en cours
    noterLecture(livre, infos) { donnees.lectures[livre] = { ...(donnees.lectures[livre] || {}), ...infos, date: Date.now() }; sauver(); },

    // sauvegardes
    exporter() {
      const blob = new Blob([JSON.stringify(donnees, null, 1)], { type: "application/json" });
      const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `carnet-bouquilibre-${new Date().toISOString().slice(0, 10)}.json` });
      document.body.appendChild(a); a.click(); a.remove();
    },
    importer(objet) {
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
    if (ajout) { ev.preventDefault(); ev.stopPropagation(); ouvrirMenuListes(ajout); return; }
    const creer = ev.target.closest("[data-creer-liste]");
    if (creer) {
      const nom = prompt("Nom de ta nouvelle liste :");
      if (nom && Carnet.creerListe(nom)) toast(`✦ Liste « ${nom.trim()} » créée`);
      return;
    }
    if (menuListes && !ev.target.closest(".menu-listes")) fermerMenu();
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") fermerMenu(); });
  document.addEventListener("DOMContentLoaded", majCoeurs);
})();
