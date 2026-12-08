/* Bouquilibre — questions des lecteurs : poser, répondre, aimer, réagir, trier. */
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
  const memo = (cle, def) => { try { return JSON.parse(localStorage.getItem(cle)) ?? def; } catch { return def; } };
  const garder = (cle, v) => { try { localStorage.setItem(cle, JSON.stringify(v)); } catch { /* rien */ } };
  const toast = (m) => C?.toast(m);
  const liste = $("[data-forum-liste]");
  if (!liste) return;
  if (!URL_SB || !CLE) { liste.innerHTML = '<p class="vide">Les questions ne sont pas disponibles pour le moment.</p>'; return; }

  const entetes = { apikey: CLE, Authorization: `Bearer ${CLE}`, "Content-Type": "application/json" };
  const lire = async (chemin) => { const r = await fetch(`${URL_SB}/rest/v1/${chemin}`, { headers: entetes }); if (!r.ok) throw new Error(await r.text()); return r.json(); };
  const rpc = async (nom, donnees) => {
    const r = await fetch(`${URL_SB}/rest/v1/rpc/${nom}`, { method: "POST", headers: entetes, body: JSON.stringify(donnees) });
    if (!r.ok) { let m = "Erreur"; try { m = (await r.json()).message || m; } catch { /* rien */ } throw new Error(m); }
    return r.json();
  };

  // identifiant anonyme de l'appareil : un seul « j'aime » par question et par appareil
  let appareil = memo("bql-appareil", "");
  if (!appareil) { appareil = (crypto.randomUUID?.() || Date.now().toString(36) + Math.random().toString(36).slice(2)); garder("bql-appareil", appareil); }

  const CATEGORIES = { livres: "Un livre", genres: "Genres", themes: "Thèmes", auteurs: "Auteurs", conseils: "Conseils de lecture", site: "Le site", general: "Général" };
  const REACTIONS = [["coeur", "❤️", "J’adore"], ["rire", "😂", "Drôle"], ["surprise", "😮", "Surprenant"], ["reflexion", "🤔", "Intéressant"], ["bravo", "👏", "Bravo"], ["livre", "📚", "Je veux le lire"]];
  const COEUR = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.6-9.2C.9 8.4 3 4.5 6.7 4.5c2.1 0 3.6 1.2 4.4 2.5.8-1.3 2.3-2.5 4.4-2.5 3.7 0 5.8 3.9 4.3 7.3C19.5 16.4 12 21 12 21z"/></svg>';

  const depuis = (t) => {
    const s = (Date.now() - new Date(t)) / 1000;
    if (s < 60) return "à l’instant";
    if (s < 3600) return `il y a ${Math.floor(s / 60)} min`;
    if (s < 86400) return `il y a ${Math.floor(s / 3600)} h`;
    if (s < 86400 * 30) return `il y a ${Math.floor(s / 86400)} j`;
    return new Date(t).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
  };

  let questions = [], mesLikes = new Set(), limite = 15, cat = "", livresIndex = null;
  const params = new URLSearchParams(location.search);
  const champs = { q: $("[data-forum-q]"), tri: $("[data-forum-tri]") };

  async function charger() {
    try {
      const [q, l] = await Promise.all([
        lire("bql_questions?select=id,pseudo,titre,details,categorie,livre_id,livre_titre,likes,nb_reponses,reactions,cree,derniere_activite&order=likes.desc,cree.desc&limit=500"),
        rpc("bql_mes_likes", { p_appareil: appareil }).catch(() => []),
      ]);
      questions = q;
      mesLikes = new Set(l.map((x) => `${x.cible_type}:${x.cible_id}`));
      afficher();
    } catch { liste.innerHTML = '<p class="vide">Impossible de charger les questions pour le moment.</p>'; }
  }

  function carteQuestion(q) {
    const aime = mesLikes.has(`question:${q.id}`);
    const lienLivre = q.livre_id && livresIndex?.get(String(q.livre_id));
    const reactions = REACTIONS.map(([k, e, t]) => {
      const n = q.reactions?.[k] || 0, moi = mesLikes.has(`reaction:${k}:${q.id}`);
      return `<button class="reaction${moi ? " active" : ""}" data-reagir="${k}" title="${t}" aria-pressed="${moi}">${e}${n ? `<b>${n}</b>` : ""}</button>`;
    }).join("");
    return `<article class="question" data-question="${q.id}">
      <button class="vote${aime ? " actif" : ""}" data-aimer-question aria-pressed="${aime}" aria-label="${aime ? "Je n’aime plus" : "J’aime cette question"}">${COEUR}<b>${q.likes}</b></button>
      <div class="q-corps">
        <p class="q-meta"><span class="q-cat c-${esc(q.categorie)}">${esc(CATEGORIES[q.categorie] || "Général")}</span>${q.livre_titre ? ` · <a href="${lienLivre ? racine + "livre/" + lienLivre.slug + ".html" : "#"}">📖 ${esc(q.livre_titre)}</a>` : ""}</p>
        <h3>${esc(q.titre)}</h3>
        ${q.details ? `<p class="q-details">${esc(q.details).replace(/\n/g, "<br>")}</p>` : ""}
        <p class="q-auteur"><b>${esc(q.pseudo)}</b> · ${depuis(q.cree)}</p>
        <div class="reactions">${reactions}</div>
        <button class="q-ouvrir" data-ouvrir-reponses aria-expanded="false">💬 ${q.nb_reponses ? `${q.nb_reponses} réponse${q.nb_reponses > 1 ? "s" : ""}` : "Répondre"}</button>
        <div class="reponses" hidden></div>
      </div>
    </article>`;
  }

  function afficher() {
    const m = norm(champs.q.value.trim());
    const miennes = memo("bql-mes-questions", []);
    let t = questions.filter((q) => (!m || norm(`${q.titre} ${q.details || ""} ${q.livre_titre || ""} ${q.pseudo}`).includes(m))
      && (!cat || (cat === "miennes" ? miennes.includes(q.id) : q.categorie === cat)));
    const tri = champs.tri.value;
    if (tri === "recentes") t.sort((a, b) => new Date(b.cree) - new Date(a.cree));
    else if (tri === "commentees") t.sort((a, b) => b.nb_reponses - a.nb_reponses || b.likes - a.likes);
    else if (tri === "actives") t.sort((a, b) => new Date(b.derniere_activite) - new Date(a.derniere_activite));
    else if (tri === "sans") t = t.filter((q) => !q.nb_reponses).sort((a, b) => new Date(b.cree) - new Date(a.cree));
    else t.sort((a, b) => b.likes - a.likes || b.nb_reponses - a.nb_reponses || new Date(b.cree) - new Date(a.cree));
    $("[data-forum-nb]").textContent = `${t.length} question${t.length > 1 ? "s" : ""}`;
    liste.innerHTML = t.slice(0, limite).map(carteQuestion).join("")
      || `<p class="vide">${questions.length ? "Aucune question ne correspond." : "Aucune question pour l’instant : pose la première !"}</p>`;
    $("[data-forum-plus]").hidden = t.length <= limite;
  }

  async function ouvrirReponses(art) {
    const zone = $(".reponses", art), bouton = $("[data-ouvrir-reponses]", art);
    if (!zone.hidden) { zone.hidden = true; bouton.setAttribute("aria-expanded", "false"); return; }
    zone.hidden = false; bouton.setAttribute("aria-expanded", "true");
    zone.innerHTML = '<p class="vide">Chargement…</p>';
    const id = art.dataset.question;
    try {
      const r = await lire(`bql_reponses?question_id=eq.${id}&select=id,pseudo,texte,likes,cree&order=likes.desc,cree.asc&limit=200`);
      zone.innerHTML = r.map((x) => {
        const aime = mesLikes.has(`reponse:${x.id}`);
        return `<div class="reponse" data-reponse="${x.id}"><p class="q-auteur"><b>${esc(x.pseudo)}</b> · ${depuis(x.cree)}</p><p>${esc(x.texte).replace(/\n/g, "<br>")}</p>
          <button class="vote petit-vote${aime ? " actif" : ""}" data-aimer-reponse aria-pressed="${aime}" aria-label="J’aime cette réponse">${COEUR}<b>${x.likes}</b></button></div>`;
      }).join("") + `<form class="form-reponse" data-form-reponse><textarea name="texte" required minlength="2" maxlength="2000" rows="2" placeholder="Ta réponse…"></textarea>
        <div><input name="pseudo" required minlength="2" maxlength="40" placeholder="Ton pseudo" value="${esc(memo("bql-pseudo", ""))}"><button class="bouton bouton-plein">Répondre</button></div></form>`;
    } catch { zone.innerHTML = '<p class="vide">Impossible de charger les réponses.</p>'; }
  }

  liste.addEventListener("click", async (ev) => {
    const art = ev.target.closest("[data-question]"); if (!art) return;
    const id = art.dataset.question, q = questions.find((x) => x.id === id);
    if (ev.target.closest("[data-ouvrir-reponses]")) return ouvrirReponses(art);
    const bq = ev.target.closest("[data-aimer-question]");
    if (bq) {
      try {
        const [r] = await rpc("bql_aimer", { p_type: "question", p_id: id, p_appareil: appareil });
        q.likes = r.likes; r.aime ? mesLikes.add(`question:${id}`) : mesLikes.delete(`question:${id}`);
        bq.classList.toggle("actif", r.aime); bq.setAttribute("aria-pressed", r.aime); $("b", bq).textContent = r.likes;
      } catch (e) { toast(e.message); }
      return;
    }
    const br = ev.target.closest("[data-aimer-reponse]");
    if (br) {
      const rid = br.closest("[data-reponse]").dataset.reponse;
      try {
        const [r] = await rpc("bql_aimer", { p_type: "reponse", p_id: rid, p_appareil: appareil });
        r.aime ? mesLikes.add(`reponse:${rid}`) : mesLikes.delete(`reponse:${rid}`);
        br.classList.toggle("actif", r.aime); br.setAttribute("aria-pressed", r.aime); $("b", br).textContent = r.likes;
      } catch (e) { toast(e.message); }
      return;
    }
    const re = ev.target.closest("[data-reagir]");
    if (re) {
      const k = re.dataset.reagir;
      try {
        q.reactions = await rpc("bql_reagir", { p_question: id, p_emoji: k, p_appareil: appareil });
        const cle = `reaction:${k}:${id}`;
        mesLikes.has(cle) ? mesLikes.delete(cle) : mesLikes.add(cle);
        $$("[data-reagir]", art).forEach((b) => {
          const n = q.reactions[b.dataset.reagir] || 0, moi = mesLikes.has(`reaction:${b.dataset.reagir}:${id}`);
          b.classList.toggle("active", moi); b.setAttribute("aria-pressed", moi);
          b.innerHTML = REACTIONS.find((x) => x[0] === b.dataset.reagir)[1] + (n ? `<b>${n}</b>` : "");
        });
      } catch (e) { toast(e.message); }
    }
  });
  liste.addEventListener("submit", async (ev) => {
    const f = ev.target.closest("[data-form-reponse]"); if (!f) return;
    ev.preventDefault();
    const art = f.closest("[data-question]"), id = art.dataset.question;
    const bouton = $("button", f); bouton.disabled = true;
    try {
      await rpc("bql_repondre", { p_question: id, p_pseudo: f.pseudo.value, p_texte: f.texte.value });
      garder("bql-pseudo", f.pseudo.value);
      const q = questions.find((x) => x.id === id); q.nb_reponses++; q.derniere_activite = new Date().toISOString();
      $("[data-ouvrir-reponses]", art).textContent = `💬 ${q.nb_reponses} réponse${q.nb_reponses > 1 ? "s" : ""}`;
      $(".reponses", art).hidden = true; await ouvrirReponses(art);
      toast("Merci pour ta réponse ♡");
    } catch (e) { toast(e.message || "Ta réponse n’a pas pu être publiée."); bouton.disabled = false; }
  });

  // poser une question
  const form = $("[data-form-question]");
  const ouvrir = () => { form.hidden = false; form.pseudo.value ||= memo("bql-pseudo", ""); form.titre.focus(); };
  $("[data-ouvrir-question]").addEventListener("click", ouvrir);
  $("[data-fermer-question]").addEventListener("click", () => { form.hidden = true; });
  let livreChoisi = null;
  form.livre_recherche.addEventListener("input", () => {
    const m = norm(form.livre_recherche.value.trim());
    livreChoisi = null;
    if (!livresIndex || m.length < 3) return;
    const trouves = [...livresIndex.values()].filter((l) => l.cle.includes(m)).slice(0, 12);
    $("#fq-livres").innerHTML = trouves.map((l) => `<option value="${esc(l.etiquette)}">`).join("");
    livreChoisi = trouves.find((l) => l.etiquette === form.livre_recherche.value) || null;
  });
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const bouton = $(".fq-boutons .bouton-plein", form); bouton.disabled = true;
    const livre = livreChoisi || (livresIndex ? [...livresIndex.values()].find((l) => l.etiquette === form.livre_recherche.value) : null);
    try {
      const id = await rpc("bql_poser_question", {
        p_pseudo: form.pseudo.value, p_titre: form.titre.value, p_details: form.details.value, p_categorie: form.categorie.value,
        p_livre: livre ? Number(livre.id) : null, p_livre_titre: livre ? livre.titre : null,
      });
      garder("bql-pseudo", form.pseudo.value);
      garder("bql-mes-questions", [...memo("bql-mes-questions", []), id]);
      form.reset(); form.hidden = true; livreChoisi = null;
      toast("Ta question est publiée ♡");
      champs.tri.value = "recentes"; await charger();
    } catch (e) { toast(e.message || "Ta question n’a pas pu être publiée."); }
    bouton.disabled = false;
  });

  // tri, recherche, sujets
  let minuteur;
  champs.q.addEventListener("input", () => { clearTimeout(minuteur); minuteur = setTimeout(() => { limite = 15; afficher(); }, 150); });
  champs.tri.addEventListener("change", () => { limite = 15; afficher(); });
  $$(".forum-cats [data-cat]").forEach((b) => b.addEventListener("click", () => {
    cat = b.dataset.cat; limite = 15;
    $$(".forum-cats [data-cat]").forEach((x) => x.classList.toggle("actif", x === b)); afficher();
  }));
  $("[data-forum-plus]").addEventListener("click", () => { limite += 15; afficher(); });

  // index des livres (titres pour lier une question à un livre)
  fetch(racine + "data/index-recherche.json").then((r) => r.json()).then((d) => {
    livresIndex = new Map(d.map(([id, titre, auteur, , , slug]) => [String(id), { id: String(id), titre, slug, etiquette: `${titre} — ${auteur}`, cle: norm(`${titre} ${auteur}`) }]));
    const lv = params.get("livre");
    if (lv && livresIndex.has(lv)) {
      const l = livresIndex.get(lv);
      form.livre_recherche.value = l.etiquette; livreChoisi = l; form.categorie.value = "livres"; ouvrir();
      champs.q.value = l.titre;
    }
    afficher();
  }).catch(() => {});
  charger();
})();
