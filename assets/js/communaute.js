/* Bouquilibre — partie communautaire (Supabase) : compteurs de téléchargements,
   critiques des lecteurs, propositions de livres. */
(() => {
  "use strict";
  const corps = document.body;
  const URL_SB = corps.dataset.sbUrl, CLE = corps.dataset.sbCle;
  const racine = corps.dataset.racine || "";
  const C = window.Carnet;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const norm = (t) => String(t).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const nombre = (n) => Number(n || 0).toLocaleString("fr-FR");
  const etoiles = (n) => "★★★★★".slice(0, Math.round(n)) + "☆☆☆☆☆".slice(0, 5 - Math.round(n));
  const dateFr = (t) => new Date(t).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
  const ANNEE_LIMITE = new Date().getFullYear() - 71;
  const memo = (cle, def) => { try { return JSON.parse(localStorage.getItem(cle)) ?? def; } catch { return def; } };
  const garder = (cle, v) => { try { localStorage.setItem(cle, JSON.stringify(v)); } catch { /* rien */ } };

  const actif = !!(URL_SB && CLE);
  const entetes = { apikey: CLE, Authorization: `Bearer ${CLE}`, "Content-Type": "application/json" };
  const lire = async (chemin) => {
    const r = await fetch(`${URL_SB}/rest/v1/${chemin}`, { headers: entetes });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
  };
  const rpc = async (nom, corpsRequete, keepalive = false) => {
    const r = await fetch(`${URL_SB}/rest/v1/rpc/${nom}`, { method: "POST", headers: entetes, body: JSON.stringify(corpsRequete), keepalive });
    if (!r.ok) { let m = "Erreur"; try { m = (await r.json()).message || m; } catch { /* rien */ } throw new Error(m); }
    const corps = await r.text();
    return corps ? JSON.parse(corps) : null;
  };

  if (actif) {
    document.addEventListener("bql-recherche-livre", (event) => {
      const id = Number(event.detail);
      if (!Number.isSafeInteger(id) || id < 1) return;
      const cle = `bql-recherche-${id}`;
      if (memo(cle, "") === new Date().toDateString()) return;
      garder(cle, new Date().toDateString());
      rpc("bql_compter_recherche", { p_livre: id }, true).catch(() => {
        garder(cle, "");
      });
    });
    const afficherClassement = (classement, requete) => {
      if (!document.getElementById(classement)) return;
      lire(requete).then((lignes) => document.dispatchEvent(new CustomEvent("bql-classement", {
        detail: { classement, ids: lignes.map((ligne) => ligne.livre_id) },
      }))).catch(() => {});
    };
    afficherClassement("recherches-livres", "bql_recherches?select=livre_id&order=ouvertures.desc,livre_id.asc&limit=36");
    afficherClassement("les-plus-lus", "bql_compteurs?select=livre_id&lectures=gt.0&order=lectures.desc,livre_id.asc&limit=36");

    try {
      const cle = "bql-session-comptee";
      if (!sessionStorage.getItem(cle)) {
        sessionStorage.setItem(cle, "1");
        rpc("bql_compter_session", {}, true).catch(() => sessionStorage.removeItem(cle));
      }
    } catch {
      // Le stockage de session peut être désactivé.
    }
  }

  /* ---------- compteurs de téléchargements et notes ---------- */
  const deja = new Map();
  const notes = new Map();
  let attente = null;
  async function compteurs() {
    if (!actif) return;
    clearTimeout(attente);
    attente = setTimeout(async () => {
      const blocs = $$("[data-compteur-livre]").filter((b) => !b.closest("[hidden]"));
      const ids = [...new Set(blocs.map((b) => b.dataset.compteurLivre))].filter((id) => !deja.has(id)).slice(0, 150);
      if (ids.length) {
        try {
          const [c, n] = await Promise.all([
            lire(`bql_compteurs?livre_id=in.(${ids.join(",")})&select=livre_id,telechargements,lectures`),
            lire(`bql_notes?livre_id=in.(${ids.join(",")})&select=livre_id,nb,moyenne`),
          ]);
          ids.forEach((id) => deja.set(id, { telechargements: 0, lectures: 0 }));
          c.forEach((x) => deja.set(String(x.livre_id), x));
          n.forEach((x) => notes.set(String(x.livre_id), x));
        } catch { return; }
      }
      blocs.forEach((b) => {
        const x = deja.get(b.dataset.compteurLivre); if (!x) return;
        const dl = $(".cpt-dl b", b); if (dl) dl.textContent = nombre(x.telechargements);
        const lu = $(".cpt-lu b", b); if (lu) lu.textContent = nombre(x.lectures);
        const n = notes.get(b.dataset.compteurLivre), zone = $(".cpt-note", b);
        b.classList.toggle("zero", !Number(x.telechargements) && !n);
        if (zone) zone.innerHTML = n ? ` · <span class="etoiles-or">${etoiles(n.moyenne)}</span> ${String(n.moyenne).replace(".", ",")} (${n.nb})` : "";
      });
      totauxAuteur();
    }, 150);
  }

  // un clic sur « Télécharger » ou « Lire » ajoute 1 au compteur du livre
  document.addEventListener("click", (ev) => {
    const lien = ev.target.closest("[data-evenement]");
    if (!lien || !actif) return;
    const m = lien.dataset.evenement.match(/^(telecharger|lire)-(?:[a-z]+-)?(\d+)$/);
    if (!m) return;
    const id = m[2], type = m[1] === "lire" ? "lecture" : "telechargement";
    const cle = `bql-compte-${type}-${id}-${new Date().toDateString()}`;
    if (sessionStorage.getItem(cle)) return; // une fois par jour et par appareil
    sessionStorage.setItem(cle, "1");
    rpc("bql_compter", { p_livre: Number(id), p_type: type }, true).then(() => {
      const x = deja.get(id);
      if (x) { x[type === "lecture" ? "lectures" : "telechargements"]++; deja.set(id, x); $$(`[data-compteur-livre="${id}"] .cpt-${type === "lecture" ? "lu" : "dl"} b`).forEach((b) => { b.textContent = nombre(x[type === "lecture" ? "lectures" : "telechargements"]); }); }
    }).catch(() => {});
  });
  // une ouverture de la liseuse compte comme une lecture
  const liseuse = $(".liseuse");
  if (liseuse && actif) {
    const cle = `bql-compte-lecture-${liseuse.dataset.id}-${new Date().toDateString()}`;
    if (!sessionStorage.getItem(cle)) { sessionStorage.setItem(cle, "1"); rpc("bql_compter", { p_livre: Number(liseuse.dataset.id), p_type: "lecture" }).catch(() => {}); }
  }

  /* ---------- page auteur : totaux ---------- */
  function totauxAuteur() {
    const scene = $("[data-auteur-ids]"); if (!scene) return;
    const ids = scene.dataset.auteurIds.split(" ");
    const tot = ids.reduce((s, id) => s + Number(deja.get(id)?.telechargements || 0), 0);
    const crit = ids.reduce((s, id) => s + Number(notes.get(id)?.nb || 0), 0);
    const moy = ids.map((id) => notes.get(id)).filter(Boolean);
    $("[data-total-telechargements]").textContent = nombre(tot);
    $("[data-total-critiques]").textContent = nombre(crit);
    const tampon = $$(".tampon.cache", scene)[0];
    if (tampon) {
      const m = moy.length ? moy.reduce((s, n) => s + Number(n.moyenne) * n.nb, 0) / crit : 0;
      if (m >= 4 && crit >= 2) tampon.classList.remove("cache");
    }
  }

  /* ---------- critiques sur la fiche d'un livre ---------- */
  const bloc = $("[data-critiques-livre]");
  if (bloc) {
    const id = bloc.dataset.critiquesLivre;
    const liste = $("[data-liste-critiques]", bloc), moyenne = $("[data-moyenne]", bloc);
    const form = $("[data-form-critique]", bloc);
    let note = 0;
    const majEtoiles = () => $$("[data-etoile]", form).forEach((b) => b.classList.toggle("actif", Number(b.dataset.etoile) <= note));
    $$("[data-etoile]", form).forEach((b) => b.addEventListener("click", () => { note = Number(b.dataset.etoile); majEtoiles(); }));
    form.pseudo.value = memo("bql-pseudo", "");
    const charger = async () => {
      if (!actif) { liste.innerHTML = '<p class="vide">Les critiques ne sont pas disponibles pour le moment.</p>'; return; }
      try {
        const c = await lire(`bql_critiques?livre_id=eq.${id}&select=id,pseudo,note,texte,cree&order=cree.desc&limit=50`);
        const miennes = memo("bql-mes-critiques", []);
        liste.innerHTML = c.length ? c.map((x) => `<article class="critique${miennes.includes(x.id) ? " mienne" : ""}"><p class="crit-tete"><b>${esc(x.pseudo)}</b> <span class="etoiles-or">${etoiles(x.note)}</span></p><p>${esc(x.texte).replace(/\n/g, "<br>")}</p><p class="note-livre">${dateFr(x.cree)}${miennes.includes(x.id) ? " · ma critique" : ""}</p></article>`).join("")
          : '<p class="vide">Personne n’a encore donné son avis. Sois la première !</p>';
        if (c.length) {
          const m = c.reduce((s, x) => s + x.note, 0) / c.length;
          moyenne.innerHTML = `<span class="etoiles-or grand">${etoiles(m)}</span> <b>${m.toFixed(1).replace(".", ",")}</b> / 5 · ${c.length} critique${c.length > 1 ? "s" : ""}`;
        }
      } catch { liste.innerHTML = '<p class="vide">Impossible de charger les critiques pour le moment.</p>'; }
    };
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (!note) { C?.toast("Choisis une note de 1 à 5 étoiles"); return; }
      const bouton = $("button.bouton", form); bouton.disabled = true;
      try {
        const nouvel = await rpc("bql_ecrire_critique", { p_livre: Number(id), p_titre: bloc.dataset.titreLivre, p_pseudo: form.pseudo.value, p_note: note, p_texte: form.texte.value });
        garder("bql-pseudo", form.pseudo.value);
        garder("bql-mes-critiques", [...memo("bql-mes-critiques", []), nouvel]);
        garder("bql-livres-critiques", [...new Set([...memo("bql-livres-critiques", []), id])]);
        form.texte.value = ""; note = 0; majEtoiles();
        C?.toast("Merci ! Ta critique est publiée ♡");
        deja.delete(id); charger(); compteurs();
      } catch (e) { C?.toast(e.message || "Ta critique n’a pas pu être publiée."); }
      bouton.disabled = false;
    });
    charger();
  }

  /* ---------- page Critiques ---------- */
  const grilleCrit = $("[data-grille-critiques]");
  if (grilleCrit) initPageCritiques();
  async function initPageCritiques() {
    const derniers = $("[data-dernieres-critiques]");
    let toutesNotes = [];
    if (actif) {
      try {
        const [c, n] = await Promise.all([
          lire("bql_critiques?select=id,livre_id,livre_titre,pseudo,note,texte,cree&order=cree.desc&limit=6"),
          lire("bql_notes?select=livre_id,nb,moyenne"),
        ]);
        toutesNotes = n;
        n.forEach((x) => notes.set(String(x.livre_id), x));
        derniers.innerHTML = c.length ? c.map((x) => `<article class="critique"><div class="crit-livre"><div class="couverture teinte-${x.livre_id % 6}" aria-hidden="true"><img src="${couv(x.livre_id)}" alt="" loading="lazy" onerror="this.remove()"></div><div><a data-lien-critique="${x.livre_id}" href="#">${esc(x.livre_titre || "un livre")}</a><p class="crit-tete"><b>${esc(x.pseudo)}</b> <span class="etoiles-or">${etoiles(x.note)}</span></p></div></div><p>${esc(x.texte.length > 260 ? x.texte.slice(0, 260) + "…" : x.texte)}</p><p class="note-livre">${dateFr(x.cree)}</p></article>`).join("")
          : '<p class="vide">Aucune critique pour l’instant. Choisis un livre ci-dessous et écris la première !</p>';
      } catch { derniers.innerHTML = '<p class="vide">Les critiques ne sont pas disponibles pour le moment.</p>'; }
    } else derniers.innerHTML = '<p class="vide">Les critiques ne sont pas disponibles pour le moment.</p>';

    const index = (await (await fetch(racine + "data/index-recherche.json")).json()).map(([id, titre, auteur, genre, sg, slug, lisible, pdf, siecle, pop, resume, cover]) =>
      ({ id: String(id), titre, auteur, sg, slug, pop, pdf, cover, cle: norm(titre + " " + auteur) }));
    const parId = new Map(index.map((l) => [l.id, l]));
    $$("[data-lien-critique]", derniers).forEach((a) => { const l = parId.get(a.dataset.lienCritique); if (l) a.href = `${racine}livre/${l.slug}.html#critiques`; });
    const champs = { q: $("[data-crit-q]"), tri: $("[data-crit-tri]"), miennes: $("[data-crit-miennes]"), avec: $("[data-crit-avec]") };
    let limite = 30;
    const carte = (l) => {
      const n = notes.get(l.id);
      const attrs = `data-id="${l.id}" data-titre-livre="${esc(l.titre)}" data-auteur-livre="${esc(l.auteur)}" data-lien="livre/${l.slug}.html" data-couv="${esc(l.cover || "")}"`;
      return `<article class="carte-critique"><div class="carte-couv"><a href="${racine}livre/${l.slug}.html" tabindex="-1"><div class="couverture teinte-${l.id % 6}" data-titre="${esc(l.titre)}" data-auteur="${esc(l.auteur)}">${l.cover ? `<img src="${esc(l.cover)}" alt="" loading="lazy" onerror="this.remove()">` : ""}</div></a>
        <button class="coeur coeur-carte" data-favori ${attrs} aria-pressed="false" aria-label="Ajouter aux favoris"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.6-9.2C.9 8.4 3 4.5 6.7 4.5c2.1 0 3.6 1.2 4.4 2.5.8-1.3 2.3-2.5 4.4-2.5 3.7 0 5.8 3.9 4.3 7.3C19.5 16.4 12 21 12 21z"/></svg></button>
        <button class="ajout-liste ajout-carte" data-ajout-liste ${attrs} aria-label="Ajouter à une liste" title="Ajouter à une liste"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h11M4 12h11M4 18h7M18 14v8M14 18h8"/></svg></button></div>
        <div class="cc-texte"><h3>${esc(l.titre)}</h3><p class="carte-auteur">${esc(l.auteur)}</p>
        <p class="cc-note">${n ? `<span class="etoiles-or">${etoiles(n.moyenne)}</span> ${String(n.moyenne).replace(".", ",")} · ${n.nb} critique${n.nb > 1 ? "s" : ""}` : "À chroniquer"}</p>
        <a class="bouton-petit" href="${racine}livre/${l.slug}.html#critiques">Écrire ma critique</a>
        <a class="lien-vague" href="${racine}livre/${l.slug}.html">Fiche du livre</a></div></article>`;
    };
    const afficher = () => {
      const m = norm(champs.q.value.trim());
      const miennes = memo("bql-livres-critiques", []);
      let t = index.filter((l) => (!m || l.cle.includes(m)) && (!champs.miennes.checked || miennes.includes(l.id)) && (!champs.avec.checked || notes.has(l.id)));
      const tri = champs.tri.value;
      if (tri === "notes") t.sort((a, b) => (notes.get(b.id)?.moyenne || 0) - (notes.get(a.id)?.moyenne || 0) || b.pop - a.pop);
      else if (tri === "nb") t.sort((a, b) => (notes.get(b.id)?.nb || 0) - (notes.get(a.id)?.nb || 0) || b.pop - a.pop);
      else if (tri === "titre") t.sort((a, b) => a.titre.localeCompare(b.titre, "fr"));
      $("[data-crit-nb]").textContent = `${nombre(t.length)} livre${t.length > 1 ? "s" : ""}`;
      grilleCrit.innerHTML = t.slice(0, limite).map(carte).join("") || '<p class="vide">Aucun livre ne correspond.</p>';
      $("[data-crit-plus]").hidden = t.length <= limite;
      window.majCoeurs?.();
    };
    Object.values(champs).forEach((c) => c.addEventListener("input", () => { limite = 30; afficher(); }));
    $("[data-crit-plus]").addEventListener("click", () => { limite += 30; afficher(); });
    $("[data-crit-reset]").addEventListener("click", () => { champs.q.value = ""; champs.tri.value = "pop"; champs.miennes.checked = champs.avec.checked = false; limite = 30; afficher(); });
    afficher();
  }

  /* ---------- page Proposer un livre ---------- */
  const formProp = $("[data-form-proposition]");
  if (formProp) initProposer();
  async function initProposer() {
    const verif = $("[data-verif-droits]"), verifCat = $("[data-verif-catalogue]"), bouton = $("[data-envoyer-proposition]");
    let index = [];
    fetch(racine + "data/index-recherche.json").then((r) => r.json()).then((d) => { index = d.map(([id, titre, auteur, , , slug]) => ({ titre, auteur, slug, cle: norm(titre + " " + auteur) })); });
    const verifier = () => {
      const a = Number(formProp.annee.value);
      if (!formProp.annee.value) { verif.className = "verif-droits"; verif.textContent = "Indique l’année de mort de l’auteur : on te dit tout de suite si le livre est libre de droits en France."; bouton.disabled = false; }
      else if (a <= ANNEE_LIMITE) { verif.className = "verif-droits ok"; verif.textContent = `✓ Libre de droits en France depuis le 1er janvier ${a + 71}. Pense aussi au traducteur s’il s’agit d’une traduction.`; bouton.disabled = false; }
      else { verif.className = "verif-droits non"; verif.textContent = `✗ Encore protégé : il entrera dans le domaine public le 1er janvier ${a + 71}. On ne peut pas l’ajouter avant.`; bouton.disabled = true; }
      const m = norm(formProp.titre.value.trim());
      const trouve = m.length > 3 && index.find((l) => norm(l.titre).includes(m));
      verifCat.hidden = !trouve;
      if (trouve) verifCat.innerHTML = `Bonne nouvelle : <a href="${racine}livre/${trouve.slug}.html">« ${esc(trouve.titre)} » de ${esc(trouve.auteur)}</a> est déjà dans la bibliothèque !`;
    };
    ["annee", "titre"].forEach((n) => formProp[n].addEventListener("input", verifier));
    formProp.pseudo.value = memo("bql-pseudo", "");
    const afficherMes = async () => {
      const ids = memo("bql-mes-propositions", []);
      const zone = $("[data-mes-propositions]");
      if (!ids.length || !actif) return;
      try {
        const props = await rpc("bql_mes_propositions", { p_ids: ids });
        const libelle = { en_attente: "En attente de lecture", acceptee: "Acceptée ✓", refusee: "Pas possible", en_ligne: "En ligne ♡" };
        zone.innerHTML = props.sort((a, b) => new Date(b.cree) - new Date(a.cree)).map((p) => `<div class="proposition s-${p.statut}"><span><b>${esc(p.titre)}</b> ${esc(p.auteur)}</span><span class="statut">${libelle[p.statut] || p.statut}</span>${p.reponse ? `<p class="reponse">✉ ${esc(p.reponse)}</p>` : ""}<p class="note-livre">Proposé le ${dateFr(p.cree)}</p></div>`).join("");
      } catch { /* rien */ }
    };
    formProp.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (!actif) { C?.toast("L’envoi n’est pas disponible pour le moment."); return; }
      bouton.disabled = true;
      try {
        const id = await rpc("bql_proposer", { p_titre: formProp.titre.value, p_auteur: formProp.auteur.value, p_annee: Number(formProp.annee.value), p_lien: formProp.lien.value, p_message: formProp.message.value, p_pseudo: formProp.pseudo.value });
        garder("bql-mes-propositions", [...memo("bql-mes-propositions", []), id]);
        if (formProp.pseudo.value) garder("bql-pseudo", formProp.pseudo.value);
        formProp.reset(); verifier();
        C?.toast("Merci ! Ta proposition est dans le carnet ♡");
        afficherMes();
      } catch (e) { C?.toast(e.message || "Ta proposition n’a pas pu être envoyée."); }
      bouton.disabled = false;
    });
    afficherMes();
  }

  /* ---------- accueil : les plus aimés ---------- */
  const aimes = $("[data-plus-aimes-grille]");
  if (aimes && actif) {
    lire("bql_notes?select=livre_id,nb,moyenne&order=moyenne.desc,nb.desc&limit=40").then(async (n) => {
      const bons = n.filter((x) => Number(x.moyenne) >= 3.5).slice(0, 8);
      if (!bons.length || !window.Bql) return;
      const index = await window.Bql.chargerIndex();
      const parId = new Map(index.map((l) => [l.id, l]));
      const livres = bons.map((x) => parId.get(String(x.livre_id))).filter(Boolean);
      if (livres.length) { aimes.innerHTML = livres.map(window.Bql.carte).join(""); window.majCoeurs?.(); compteurs(); }
    }).catch(() => {});
  }

  window.Communaute = { compteurs };
  document.addEventListener("DOMContentLoaded", compteurs);
  if (document.readyState !== "loading") compteurs();
})();
