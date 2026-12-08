/* Bouquilibre — pages : menu, recherche et filtres, rayons, liseuse annotée, Mon espace. */
(() => {
  "use strict";
  const C = window.Carnet;
  const racine = document.body.dataset.racine || "";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const norm = (t) => String(t).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const couv = (id, url) => url !== undefined ? url : (C.livre(id).couv !== undefined ? C.livre(id).couv : (Number(id) < 1e7 ? `https://www.gutenberg.org/cache/epub/${id}/pg${id}.cover.medium.jpg` : ""));
  const imgCouv = (id, url) => { const u = couv(id, url); return u ? `<img src="${esc(u)}" alt="" loading="lazy" onerror="this.remove()">` : ""; };
  const ligneLecture = ([id, x]) => `<a class="ligne" href="${racine}${esc(x.lienLecture || C.livre(id).lien)}"><span><b>${esc(C.livre(id).titre)}</b> ${esc(C.livre(id).auteur)}</span><span class="jauge"><i style="width:${Math.round(x.pct || 0)}%"></i></span><span>${Math.round(x.pct || 0)} %</span></a>`;
  const dateFr = (t) => new Date(t).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
  const COEUR = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.6-9.2C.9 8.4 3 4.5 6.7 4.5c2.1 0 3.6 1.2 4.4 2.5.8-1.3 2.3-2.5 4.4-2.5 3.7 0 5.8 3.9 4.3 7.3C19.5 16.4 12 21 12 21z"/></svg>';

  /* ---------- menu mobile ---------- */
  const bouton = $(".menu-bouton"), menu = $("#menu");
  bouton?.addEventListener("click", () => bouton.setAttribute("aria-expanded", menu.classList.toggle("ouverte")));

  /* ---------- statistiques (GoatCounter, si actif) ---------- */
  document.addEventListener("click", (ev) => {
    const l = ev.target.closest("[data-evenement]");
    if (l && window.goatcounter?.count) window.goatcounter.count({ path: l.dataset.evenement, title: document.title, event: true });
  });

  /* ---------- index du catalogue ---------- */
  let index = null;
  const chargerIndex = async () => {
    if (!index) {
      const rep = await fetch(racine + "data/index-recherche.json");
      index = (await rep.json()).map(([id, titre, auteur, genre, sg, slug, lisible, pdf, siecle, pop, resume, cover, nouveau, coul, badges]) =>
        ({ id: String(id), titre, auteur, genre, sg, slug, lisible, pdf, siecle, pop, resume, cover, nouveau, coul, badges: badges || [], cle: norm(`${titre} ${auteur} ${sg}`) }));
    }
    return index;
  };
  const LISTE_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h11M4 12h11M4 18h7M18 14v8M14 18h8"/></svg>';
  const actionsCarte = (attrs) => `<div class="carte-actions"><button class="coeur coeur-carte" data-favori ${attrs} aria-pressed="false" aria-label="Ajouter aux favoris">${COEUR}</button><button class="ajout-liste ajout-carte" data-ajout-liste ${attrs} aria-label="Ajouter à une liste" title="Ajouter à une liste">${LISTE_SVG}</button></div>`;
  const carte = (l) => {
    const attrs = `data-id="${l.id}" data-titre-livre="${esc(l.titre)}" data-auteur-livre="${esc(l.auteur || "Anonyme")}" data-lien="livre/${l.slug}.html" data-couv="${esc(l.cover || "")}"`;
    const intitule = l.badges.filter((b) => b[0] !== "t-menthe").slice(0, 1).map(([c, t]) => `<span class="pastille-intitule ${c}">${esc(t)}</span>`).join("");
    return `<article class="carte-livre">
    <div class="carte-couv"><a class="carte-lien" href="${racine}livre/${l.slug}.html" tabindex="-1" aria-hidden="true">
      <div class="couverture teinte-${l.id % 6}" data-titre="${esc(l.titre)}" data-auteur="${esc(l.auteur)}">${imgCouv(l.id, l.cover)}</div></a>
      ${l.lisible ? `<a class="coin-pdf" href="${racine}lire/${l.slug}.html" title="Lire ici">PDF</a>` : ""}
      ${actionsCarte(attrs)}</div>
    <a class="carte-titre" href="${racine}livre/${l.slug}.html"><h3>${esc(l.titre)}</h3></a>
    <p class="carte-auteur">${esc(l.auteur || "Anonyme")}</p>
    <div class="carte-meta"><span class="etiquette sg-${l.coul}">${esc(l.sg)}</span>${intitule}</div>
    <p class="carte-compteur zero" data-compteur-livre="${l.id}"><span class="cpt-dl">↓ <b>·</b></span><span class="cpt-note"></span></p></article>`;
  };
  window.Bql = { chargerIndex: () => chargerIndex(), carte: (l) => carte(l) };

  /* ---------- page « Chercher un livre » ---------- */
  const q = $("#q");
  if (q && innerWidth < 700) $(".filtres")?.removeAttribute("open"); // sur téléphone, les filtres se déplient à la demande
  if (q) {
    const champs = { g: $("#g"), sg: $("#sg"), siecle: $("#siecle"), intitule: $("#intitule"), source: $("#source"), tri: $("#tri"), pdf: $("#f-pdf"), ici: $("#f-ici"), fav: $("#f-favoris"), resume: $("#f-resume"), nouveau: $("#f-nouveau") };
    const res = $("#resultats"), nb = $("#nb"), plus = $("#plus");
    let genres = {}, limite = 48, minuteur;
    const params = new URLSearchParams(location.search);
    q.value = params.get("q") || "";
    if (params.get("genre")) champs.g.value = params.get("genre");
    if (params.get("nouveau")) champs.nouveau.checked = true;
    if (params.get("pdf")) champs.pdf.checked = true;
    if (params.get("intitule")) champs.intitule.value = params.get("intitule");
    const remplirSg = () => {
      const liste = champs.g.value ? genres[champs.g.value]?.sous_genres || [] : Object.values(genres).flatMap((g) => g.sous_genres);
      champs.sg.innerHTML = '<option value="">Tous les sous-genres</option>' + liste.map((s) => `<option>${esc(s)}</option>`).join("");
    };
    const chercher = async () => {
      const d = await chargerIndex();
      const mots = norm(q.value.trim()).split(/\s+/).filter(Boolean);
      const s = Number(champs.siecle.value);
      const t = d.filter((l) =>
        (!champs.g.value || l.genre === champs.g.value) && (!champs.sg.value || l.sg === champs.sg.value) &&
        (!s || (s === 15 ? l.siecle && l.siecle <= 15 : l.siecle === s)) &&
        (!champs.pdf.checked || l.pdf) && (!champs.ici.checked || l.lisible) &&
        (!champs.fav.checked || C.estFavori(l.id)) && (!champs.resume.checked || l.resume) && (!champs.nouveau.checked || l.nouveau) &&
        (!champs.intitule.value || l.badges.some((b) => b[1] === champs.intitule.value)) &&
        (!champs.source.value || (champs.source.value === "w") === (Number(l.id) >= 1e7)) &&
        mots.every((m) => l.cle.includes(m)));
      const tri = champs.tri.value;
      if (tri === "titre") t.sort((a, b) => a.titre.localeCompare(b.titre, "fr"));
      else if (tri === "auteur") t.sort((a, b) => (a.auteur.split(" ").pop() || "").localeCompare(b.auteur.split(" ").pop() || "", "fr"));
      else if (tri === "ancien") t.sort((a, b) => (a.siecle || 99) - (b.siecle || 99));
      else if (tri === "recent") t.sort((a, b) => b.siecle - a.siecle);
      nb.textContent = `${t.length} livre${t.length > 1 ? "s" : ""} trouvé${t.length > 1 ? "s" : ""}`;
      res.innerHTML = t.slice(0, limite).map(carte).join("") || '<p class="vide">Aucun livre ne correspond. Essaie d’enlever un filtre.</p>';
      plus.hidden = t.length <= limite;
      window.majCoeurs?.();
      window.Communaute?.compteurs();
      const url = new URL(location); q.value ? url.searchParams.set("q", q.value) : url.searchParams.delete("q");
      champs.pdf.checked ? url.searchParams.set("pdf", "1") : url.searchParams.delete("pdf");
      history.replaceState(null, "", url);
    };
    champs.pdf.checked = new URLSearchParams(location.search).get("pdf") === "1";
    res.addEventListener("click", (event) => {
      const lien = event.target.closest("a.carte-lien");
      const id = lien?.closest("article")?.querySelector("[data-favori]")?.dataset.id;
      if (id && q.value.trim()) document.dispatchEvent(new CustomEvent("bql-recherche-livre", { detail: id }));
    });
    fetch(racine + "data/genres.json").then((r) => r.json()).then((g) => { genres = g; remplirSg(); chercher(); }).catch(() => chercher());
    const relancer = () => { limite = 48; clearTimeout(minuteur); minuteur = setTimeout(chercher, 120); };
    q.addEventListener("input", relancer);
    champs.g.addEventListener("change", () => { remplirSg(); relancer(); });
    Object.values(champs).forEach((c) => c !== champs.g && c.addEventListener("change", relancer));
    plus.addEventListener("click", () => { limite += 48; chercher(); });
    $("#effacer").addEventListener("click", () => { q.value = ""; Object.values(champs).forEach((c) => { if (c.type === "checkbox") c.checked = false; else if (c !== champs.tri) c.value = ""; }); remplirSg(); relancer(); });
  }

  /* ---------- rayon : recherche, tri, filtres, affichage par paquets ---------- */
  const grille = $("[data-grille]");
  if (grille) {
    const filtre = $("[data-filtre-grille]"), tri = $("[data-tri]"), lisible = $("[data-lisible]"), favs = $("[data-mes-favoris]");
    const plusR = $("[data-plus]"), compte = $("[data-compte]");
    const parPage = Number(grille.dataset.parPage) || 48;
    const cartes = $$(":scope > article", grille).map((c) => ({ c, t: norm(($("h3", c)?.textContent || "") + " " + ($(".ll-auteur, .carte-auteur", c)?.textContent || "")), id: $("[data-favori]", c)?.dataset.id }));
    let limite = parPage;
    const afficher = () => {
      const m = norm(filtre?.value || ""), ordre = tri?.value || "pop";
      const trie = [...cartes].sort((a, b) => ordre === "pop" ? b.c.dataset.pop - a.c.dataset.pop
        : ordre === "siecle" ? (Number(a.c.dataset.siecle) || 99) - (Number(b.c.dataset.siecle) || 99)
        : (a.c.dataset[ordre] || "").localeCompare(b.c.dataset[ordre] || ""));
      let visibles = 0;
      trie.forEach(({ c, t, id }) => {
        const ok = (!m || t.includes(m)) && (!lisible?.checked || c.hasAttribute("data-lisible")) && (!favs?.checked || C.estFavori(id));
        if (ok) visibles++;
        c.hidden = !ok || visibles > limite;
        grille.appendChild(c);
      });
      if (plusR) plusR.hidden = visibles <= limite;
      if (compte) compte.textContent = (m || lisible?.checked || favs?.checked) ? `${visibles} livre${visibles > 1 ? "s" : ""} trouvé${visibles > 1 ? "s" : ""}` : `${cartes.length} livre${cartes.length > 1 ? "s" : ""}`;
      window.Communaute?.compteurs();
    };
    [filtre, tri, lisible, favs].forEach((el) => el?.addEventListener("input", () => { limite = parPage; afficher(); }));
    plusR?.addEventListener("click", () => { limite += parPage; afficher(); });
    afficher();
    $(".voisin.actif")?.scrollIntoView({ inline: "center", block: "nearest" });
  }

  /* ---------- carrousels de l’accueil ---------- */
  $$("[data-defile]").forEach((boutonDefile) => {
    const rayon = document.getElementById(boutonDefile.getAttribute("aria-controls"));
    boutonDefile.addEventListener("click", () => {
      const comportement = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
      rayon.scrollBy({ left: Number(boutonDefile.dataset.defile) * rayon.clientWidth, behavior: comportement });
    });
  });
  document.addEventListener("bql-classement", async (event) => {
    const { classement, ids } = event.detail;
    const rayon = document.getElementById(classement);
    if (!rayon) return;
    try {
      const parId = new Map((await chargerIndex()).map((l) => [l.id, l]));
      const livres = ids.map((id) => parId.get(String(id))).filter(Boolean).slice(0, 30);
      if (!livres.length) return;
      rayon.innerHTML = livres.map(carte).join("");
      rayon.closest("section").hidden = false;
      window.majCoeurs?.();
    } catch {
      // Les autres rayons restent accessibles.
    }
  });
  /* ---------- accueil : « Sélectionnés pour toi » ----------
     Profil calculé sur l'appareil à partir des favoris, listes, lectures, fiches, surlignages et critiques.
     Chaque livre aimé donne des points à son auteur, son sous-genre, son genre et son siècle ;
     les livres proposés sont ceux qui cumulent le plus de points, sans ceux déjà dans le carnet. */
  const pourToi = $("#pour-toi");
  if (pourToi) selectionPerso();
  async function selectionPerso() {
    const d = C.donnees();
    const poids = new Map();
    const ajouter = (id, p) => poids.set(String(id), (poids.get(String(id)) || 0) + p);
    Object.keys(d.favoris).forEach((id) => ajouter(id, 3));
    Object.values(d.listes).forEach((l) => l.livres.forEach((id) => ajouter(id, 2)));
    Object.entries(d.lectures).forEach(([id, x]) => ajouter(id, 1 + (x.pct || 0) / 50));
    Object.entries(d.fiches).forEach(([id, f]) => ajouter(id, f.note ? (f.note - 2.5) : 1));
    d.surlignages.forEach((x) => ajouter(x.livre, .2));
    try { (JSON.parse(localStorage.getItem("bql-livres-critiques")) || []).forEach((id) => ajouter(id, 2)); } catch { /* rien */ }
    const index = await chargerIndex();
    const parId = new Map(index.map((l) => [l.id, l]));
    const gouts = { auteur: new Map(), sg: new Map(), genre: new Map(), siecle: new Map() };
    const noter = (m, k, p) => k && m.set(k, (m.get(k) || 0) + p);
    let total = 0;
    poids.forEach((p, id) => {
      const l = parId.get(id); if (!l || p <= 0) return;
      total += p;
      l.auteur.split(", ").forEach((a) => noter(gouts.auteur, a, p * 3));
      noter(gouts.sg, l.sg, p * 2); noter(gouts.genre, l.genre, p); noter(gouts.siecle, l.siecle, p * .5);
    });
    if (!total) return; // pas encore de goûts : on garde la sélection de départ
    const deja = new Set(poids.keys());
    const maxPop = Math.max(...index.map((l) => l.pop)) || 1;
    const scores = index.filter((l) => !deja.has(l.id)).map((l) => {
      let sc = (gouts.sg.get(l.sg) || 0) + (gouts.genre.get(l.genre) || 0) + (gouts.siecle.get(l.siecle) || 0)
        + Math.max(0, ...l.auteur.split(", ").map((a) => gouts.auteur.get(a) || 0));
      sc *= 1 + .6 * (l.pop / maxPop) + (l.cover ? .15 : 0) + (l.resume ? .1 : 0);
      return [sc, l];
    }).filter(([sc]) => sc > 0).sort((a, b) => b[0] - a[0]);
    // de la variété : pas plus de 3 livres du même auteur
    const parAuteur = new Map(), choix = [];
    for (const [, l] of scores) {
      const a = l.auteur; if ((parAuteur.get(a) || 0) >= 3) continue;
      parAuteur.set(a, (parAuteur.get(a) || 0) + 1); choix.push(l);
      if (choix.length >= 30) break;
    }
    if (!choix.length) return;
    pourToi.innerHTML = choix.map(carte).join("");
    const aide = $("[data-pour-toi-aide]");
    const sgFavori = [...gouts.sg.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
    if (aide) aide.textContent = `D’après tes favoris, tes listes et tes lectures${sgFavori ? ` (tu aimes : ${sgFavori.toLowerCase()})` : ""}.`;
    window.majCoeurs?.(); window.Communaute?.compteurs();
  }

  /* ---------- page Auteurs : recherche et époques ---------- */
  const chercheAuteur = $("[data-cherche-auteur]");
  if (chercheAuteur && document.body.classList.contains("page-auteurs")) {
    const cartesA = $$(".lettre .vignette-auteur");
    let siecleA = "";
    const filtrerA = () => {
      const m = norm(chercheAuteur.value.trim()).replace(/\s+/g, "-");
      let n = 0;
      cartesA.forEach((c) => {
        const sc = Number(c.dataset.siecle);
        const ok = (!m || c.dataset.nom.includes(m)) && (!siecleA || (siecleA === "15" ? sc && sc <= 15 : String(sc) === siecleA));
        c.hidden = !ok; if (ok) n++;
      });
      $$(".lettre").forEach((l) => { l.hidden = !$$(".vignette-auteur:not([hidden])", l).length; });
      $("[data-compte-auteurs]").textContent = `${n} auteur${n > 1 ? "s" : ""}`;
      if (m) $(".lettre:not([hidden])")?.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    chercheAuteur.addEventListener("input", filtrerA);
    $$("[data-siecle-filtre]").forEach((b) => b.addEventListener("click", () => {
      siecleA = b.dataset.siecleFiltre;
      $$("[data-siecle-filtre]").forEach((x) => x.classList.toggle("actif", x === b)); filtrerA();
    }));
    filtrerA();
  }

  /* ---------- FAQ : recherche ---------- */
  const chercheFaq = $("[data-cherche-faq]");
  chercheFaq?.addEventListener("input", () => {
    const m = norm(chercheFaq.value.trim());
    $$(".faq-q").forEach((q) => { const ok = !m || norm(q.textContent).includes(m); q.hidden = !ok; if (m && ok) q.open = true; });
    $$(".faq-theme").forEach((t) => { t.hidden = !$$(".faq-q:not([hidden])", t).length; });
  });

  /* ---------- accueil : hasard et reprise de lecture ---------- */
  const hasard = $("#hasard");
  if (hasard) {
    const tirer = async () => { const d = await chargerIndex(); $("#hasard-grille").innerHTML = Array.from({ length: 4 }, () => d[Math.floor(Math.random() * d.length)]).map(carte).join(""); window.majCoeurs?.(); window.Communaute?.compteurs(); };
    hasard.addEventListener("click", tirer); tirer();
  }
  const reprendre = $("[data-reprendre]");
  if (reprendre) {
    const cours = Object.entries(C.donnees().lectures).sort((a, b) => b[1].date - a[1].date).slice(0, 3);
    if (cours.length) { reprendre.hidden = false; $("[data-reprendre-liste]").innerHTML = cours.map(ligneLecture).join(""); }
  }

  /* ---------- liseuse annotée ---------- */
  const liseuse = $(".liseuse");
  if (liseuse) chargerLiseuse(liseuse);

  async function chargerLiseuse(zone) {
    const texte = $("[data-texte-src]", zone);
    if (texte) {
      try {
        const rep = await fetch(texte.dataset.texteSrc);
        if (!rep.ok || !rep.body) throw new Error("Texte indisponible");
        texte.innerHTML = await new Response(rep.body.pipeThrough(new DecompressionStream("gzip"))).text();
      } catch {
        const lien = $(".liseuse-fin a:last-child", zone).cloneNode(true);
        lien.textContent = "Lire l’édition source";
        const message = document.createElement("p");
        message.append("Le texte intégré ne s’est pas chargé. ", lien);
        texte.replaceChildren(message);
      } finally {
        texte.removeAttribute("aria-busy");
      }
    }
    initLiseuse(zone);
  }

  function initLiseuse(L) {
    const livre = { id: String(L.dataset.id), titre: L.dataset.titreLivre, auteur: L.dataset.auteurLivre, lien: L.dataset.lien, couv: L.dataset.couv };
    C.memoriserLivre(livre);
    const texte = $(".liseuse-texte", L);
    const prefs = (() => { try { return JSON.parse(localStorage.getItem("bql-liseuse")) || { taille: 1.15, theme: "" }; } catch { return { taille: 1.15, theme: "" }; } })();
    const appliquerPrefs = () => {
      L.style.setProperty("--taille", prefs.taille + "rem");
      L.classList.remove("sombre", "sepia");
      if (prefs.theme) L.classList.add(prefs.theme);
      try { localStorage.setItem("bql-liseuse", JSON.stringify(prefs)); } catch { /* rien */ }
    };
    appliquerPrefs();
    $$("[data-taille]", L).forEach((b) => b.addEventListener("click", () => { prefs.taille = Math.min(1.8, Math.max(.9, prefs.taille + Number(b.dataset.taille) * .1)); appliquerPrefs(); }));
    $("[data-theme-liseuse]", L)?.addEventListener("click", () => { prefs.theme = { "": "sepia", sepia: "sombre", sombre: "" }[prefs.theme]; appliquerPrefs(); });

    // ----- mode texte / PDF
    const zonePdf = $(".liseuse-pdf", L);
    const mode = (m) => {
      $$("[data-mode]", L).forEach((b) => b.setAttribute("aria-selected", b.dataset.mode === m));
      texte.hidden = m === "pdf";
      $(".palette", L).hidden = m === "pdf";
      if (zonePdf) {
        zonePdf.hidden = m !== "pdf";
        if (m === "pdf") ouvrirPdf();
      }
    };
    // lecteur PDF intégré (pdf.js) : pages dessinées au fil du défilement, zoom, reprise à la bonne page
    let pdfOuvert = false;
    async function ouvrirPdf() {
      if (pdfOuvert) return;
      pdfOuvert = true;
      window.goatcounter?.count?.({ path: "lire-pdf-" + livre.id, event: true });
      const conteneur = $(".pdf-pages", zonePdf), indic = $(".pdf-page", zonePdf);
      conteneur.innerHTML = '<p class="vide">Ouverture du PDF…</p>';
      try {
        const base = new URL(zonePdf.dataset.pdfjs, location.href).href;
        const pdfjs = await import(base + "pdf.mjs");
        pdfjs.GlobalWorkerOptions.workerSrc = base + "pdf.worker.mjs";
        const doc = await pdfjs.getDocument(new URL(zonePdf.dataset.pdf, location.href).href).promise;
        const p1 = await doc.getPage(1);
        const vue1 = p1.getViewport({ scale: 1 });
        let zoom = 1;
        conteneur.innerHTML = "";
        const pages = [];
        for (let n = 1; n <= doc.numPages; n++) {
          const d = document.createElement("div");
          d.className = "pdf-feuille"; d.dataset.n = n;
          d.style.aspectRatio = `${vue1.width} / ${vue1.height}`;
          conteneur.appendChild(d); pages.push(d);
        }
        const dessiner = async (d) => {
          if (d.dataset.fait === String(zoom)) return;
          d.dataset.fait = String(zoom);
          const page = await doc.getPage(Number(d.dataset.n));
          const largeur = d.clientWidth || 600;
          const v = page.getViewport({ scale: (largeur / vue1.width) * (devicePixelRatio || 1) });
          const c = document.createElement("canvas");
          c.width = v.width; c.height = v.height;
          await page.render({ canvasContext: c.getContext("2d"), viewport: v }).promise;
          d.replaceChildren(c);
        };
        const obs = new IntersectionObserver((entrees) => entrees.forEach((en) => {
          if (en.isIntersecting) {
            dessiner(en.target);
            indic.textContent = `Page ${en.target.dataset.n} / ${doc.numPages}`;
            C.noterLecture(livre.id, { pagePdf: Number(en.target.dataset.n) });
          }
        }), { rootMargin: "600px 0px" });
        pages.forEach((d) => obs.observe(d));
        $$("[data-zoom]", zonePdf).forEach((b) => b.addEventListener("click", () => {
          zoom = Math.min(2, Math.max(.6, zoom + Number(b.dataset.zoom) * .2));
          conteneur.style.setProperty("--zoom", zoom);
          pages.forEach((d) => { if (d.getBoundingClientRect().top < innerHeight * 2 && d.getBoundingClientRect().bottom > -innerHeight) dessiner(d); });
        }));
        const derniere = C.donnees().lectures[livre.id]?.pagePdf;
        if (derniere > 1) pages[derniere - 1]?.scrollIntoView();
      } catch (err) {
        conteneur.innerHTML = `<p class="vide">Le PDF n’a pas pu s’ouvrir ici. <a href="${esc(zonePdf.dataset.pdf)}" target="_blank" rel="noopener">Ouvre-le dans un nouvel onglet</a>.</p>`;
        pdfOuvert = false;
      }
    }
    $$("[data-mode]", L).forEach((b) => b.addEventListener("click", () => mode(b.dataset.mode)));
    if (location.hash === "#pdf" && zonePdf) mode("pdf");

    // ----- surlignages : positions dans un paragraphe
    const paragraphe = (n) => n && (n.nodeType === 1 ? n : n.parentElement)?.closest("[data-p]");
    const decalage = (p, noeud, off) => {
      const r = document.createRange();
      r.setStart(p, 0);
      r.setEnd(noeud, off);
      return r.toString().length;
    };
    const originaux = new Map();
    const dessinerParagraphe = (p) => {
      const n = p.dataset.p;
      if (!originaux.has(n)) originaux.set(n, p.innerHTML);
      p.innerHTML = originaux.get(n);
      const surl = C.surlignagesDe(livre.id).filter((s) => String(s.p) === n).sort((a, b) => a.date - b.date);
      if (!surl.length) return;
      const textes = [];
      const w = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
      let pos = 0;
      while (w.nextNode()) { textes.push([w.currentNode, pos]); pos += w.currentNode.length; }
      textes.forEach(([noeud, debut]) => {
        const fin = debut + noeud.length;
        const bornes = new Set([debut, fin]);
        surl.forEach((s) => { if (s.debut > debut && s.debut < fin) bornes.add(s.debut); if (s.fin > debut && s.fin < fin) bornes.add(s.fin); });
        const b = [...bornes].sort((x, y) => x - y);
        if (!surl.some((s) => s.debut < fin && s.fin > debut)) return;
        const frag = document.createDocumentFragment();
        for (let i = 0; i < b.length - 1; i++) {
          const morceau = noeud.data.slice(b[i] - debut, b[i + 1] - debut);
          const couvrant = surl.filter((s) => s.debut <= b[i] && s.fin >= b[i + 1]).pop();
          if (couvrant) {
            const m = document.createElement("mark");
            m.className = "surligne c-" + couvrant.couleur + (couvrant.note ? " avec-note" : "");
            m.dataset.surlignage = couvrant.id;
            m.textContent = morceau;
            if (couvrant.note) m.title = couvrant.note;
            frag.appendChild(m);
          } else frag.appendChild(document.createTextNode(morceau));
        }
        noeud.replaceWith(frag);
      });
    };
    const dessinerTout = () => {
      const ps = new Set(C.surlignagesDe(livre.id).map((s) => String(s.p)));
      originaux.forEach((_, n) => ps.add(n));
      ps.forEach((n) => { const p = $(`[data-p="${n}"]`, texte); if (p) dessinerParagraphe(p); });
      dessinerPanneau();
    };

    let couleurActive = null, gomme = false;
    const historique = [];
    const selectionEnSurlignages = (couleur) => {
      const sel = getSelection();
      if (!sel.isCollapsed && !window.Compte.exiger("garder tes surlignages")) { sel.removeAllRanges(); return []; }
      if (!sel.rangeCount || sel.isCollapsed) return [];
      const r = sel.getRangeAt(0);
      const p1 = paragraphe(r.startContainer), p2 = paragraphe(r.endContainer);
      if (!p1 || !p2 || !texte.contains(p1)) return [];
      const tous = $$("[data-p]", texte);
      const i1 = tous.indexOf(p1), i2 = tous.indexOf(p2);
      const crees = [];
      for (let i = i1; i <= i2 && i - i1 < 40; i++) {
        const p = tous[i];
        const debut = i === i1 ? decalage(p, r.startContainer, r.startOffset) : 0;
        const fin = i === i2 ? decalage(p, r.endContainer, r.endOffset) : p.textContent.length;
        const extrait = p.textContent.slice(debut, fin).trim();
        if (fin - debut < 1 || !extrait) continue;
        const cree = C.ajouterSurlignage({ livre: livre.id, p: Number(p.dataset.p), debut, fin, texte: extrait, couleur });
        if (cree) crees.push(cree);
      }
      sel.removeAllRanges();
      crees.forEach((s) => historique.push({ type: "ajout", s }));
      if (crees.length) { dessinerTout(); C.toast("Passage surligné"); }
      return crees;
    };

    // palette (mode pinceau : chaque sélection est surlignée directement)
    $$(".palette [data-couleur]", L).forEach((b) => b.addEventListener("click", () => {
      couleurActive = couleurActive === b.dataset.couleur ? null : b.dataset.couleur;
      gomme = false;
      $$(".palette [data-couleur]", L).forEach((x) => x.classList.toggle("actif", x.dataset.couleur === couleurActive));
      $("[data-outil=gomme]", L).setAttribute("aria-pressed", "false");
      L.classList.toggle("mode-pinceau", !!couleurActive); L.classList.remove("mode-gomme");
      if (couleurActive && !getSelection().isCollapsed) selectionEnSurlignages(couleurActive);
      else if (couleurActive) C.toast("Sélectionne un passage : il sera surligné");
    }));
    $("[data-outil=gomme]", L).addEventListener("click", (ev) => {
      gomme = !gomme; couleurActive = null;
      ev.currentTarget.setAttribute("aria-pressed", gomme);
      $$(".palette [data-couleur]", L).forEach((x) => x.classList.remove("actif"));
      L.classList.toggle("mode-gomme", gomme); L.classList.remove("mode-pinceau");
      if (gomme) C.toast("Touche un passage surligné pour l’effacer");
    });
    $("[data-outil=annuler]", L).addEventListener("click", () => {
      const a = historique.pop();
      if (!a) return C.toast("Rien à annuler");
      if (a.type === "ajout") C.supprimerSurlignage(a.s.id); else C.ajouterSurlignage(a.s);
      dessinerTout();
    });

    // bulle après une sélection (pratique sur téléphone)
    const bulle = $(".bulle-selection", L);
    const placerBulle = () => {
      const sel = getSelection();
      if (!sel.rangeCount || sel.isCollapsed || !texte.contains(sel.anchorNode)) { bulle.hidden = true; return; }
      if (couleurActive) { selectionEnSurlignages(couleurActive); bulle.hidden = true; return; }
      const r = sel.getRangeAt(0).getBoundingClientRect();
      bulle.hidden = false;
      bulle.style.top = Math.max(scrollY + 70, r.top + scrollY - bulle.offsetHeight - 10) + "px";
      bulle.style.left = Math.max(8, Math.min(r.left + r.width / 2 - bulle.offsetWidth / 2, innerWidth - bulle.offsetWidth - 8)) + scrollX + "px";
    };
    texte.addEventListener("mouseup", () => setTimeout(placerBulle, 10));
    document.addEventListener("selectionchange", () => { clearTimeout(placerBulle.t); placerBulle.t = setTimeout(placerBulle, 450); });
    bulle.addEventListener("mousedown", (ev) => ev.preventDefault());
    bulle.addEventListener("click", (ev) => {
      const b = ev.target.closest("button"); if (!b) return;
      const crees = selectionEnSurlignages(b.dataset.couleur || "jaune");
      bulle.hidden = true;
      if (b.hasAttribute("data-noter") && crees[0]) ouvrirNote(crees[0].id);
    });

    // clic sur un passage surligné : note, couleur, effacer
    let fenetre = null;
    const fermerFenetre = () => { fenetre?.remove(); fenetre = null; };
    const ouvrirNote = (id) => {
      fermerFenetre();
      const s = C.donnees().surlignages.find((x) => x.id === id); if (!s) return;
      const m = $(`[data-surlignage="${id}"]`, texte);
      fenetre = document.createElement("div");
      fenetre.className = "fenetre-note";
      fenetre.innerHTML = `<p class="fenetre-extrait c-${s.couleur}">« ${esc(s.texte.slice(0, 160))}${s.texte.length > 160 ? "…" : ""} »</p>
        <textarea rows="3" placeholder="Ta note sur ce passage…">${esc(s.note || "")}</textarea>
        <div class="fenetre-couleurs">${["rose", "jaune", "vert", "bleu", "lilas", "abricot"].map((c) => `<button class="pastille c-${c}${c === s.couleur ? " actif" : ""}" data-c="${c}" aria-label="${c}"></button>`).join("")}</div>
        <div class="fenetre-boutons"><button class="bouton bouton-plein" data-ok>Enregistrer</button><button class="bouton" data-effacer>Effacer</button></div>`;
      document.body.appendChild(fenetre);
      const r = (m || texte).getBoundingClientRect();
      const larg = Math.min(340, innerWidth - 24);
      fenetre.style.width = larg + "px";
      fenetre.style.left = Math.max(12, Math.min(r.left, innerWidth - larg - 12)) + scrollX + "px";
      fenetre.style.top = r.bottom + scrollY + 8 + "px";
      const ta = $("textarea", fenetre); ta.focus();
      fenetre.addEventListener("click", (ev) => {
        const c = ev.target.closest("[data-c]");
        if (c) { C.modifierSurlignage(id, { couleur: c.dataset.c }); $$("[data-c]", fenetre).forEach((x) => x.classList.toggle("actif", x === c)); dessinerTout(); }
        if (ev.target.closest("[data-ok]")) { C.modifierSurlignage(id, { note: ta.value.trim() }); dessinerTout(); fermerFenetre(); C.toast(ta.value.trim() ? "Note enregistrée" : "Passage enregistré"); }
        if (ev.target.closest("[data-effacer]")) { historique.push({ type: "suppr", s: { ...s } }); C.supprimerSurlignage(id); dessinerTout(); fermerFenetre(); }
      });
    };
    texte.addEventListener("click", (ev) => {
      const m = ev.target.closest("[data-surlignage]");
      if (!m || !getSelection().isCollapsed) return;
      if (gomme) {
        const s = C.donnees().surlignages.find((x) => x.id === m.dataset.surlignage);
        if (s) { historique.push({ type: "suppr", s: { ...s } }); C.supprimerSurlignage(s.id); dessinerTout(); }
        return;
      }
      ouvrirNote(m.dataset.surlignage);
    });
    document.addEventListener("mousedown", (ev) => { if (fenetre && !ev.target.closest(".fenetre-note") && !ev.target.closest("[data-surlignage]")) fermerFenetre(); });

    // panneau « Mes notes »
    const panneau = $(".panneau-notes", L);
    let filtreCouleur = "";
    function dessinerPanneau() {
      const liste = C.surlignagesDe(livre.id).filter((s) => !filtreCouleur || s.couleur === filtreCouleur).sort((a, b) => a.p - b.p || a.debut - b.debut);
      $(".panneau-liste", panneau).innerHTML = liste.length ? liste.map((s) => `<button class="note-item c-${s.couleur}" data-aller="${s.id}"><span class="note-texte">${esc(s.texte.slice(0, 220))}</span>${s.note ? `<span class="note-perso">✎ ${esc(s.note)}</span>` : ""}</button>`).join("")
        : '<p class="vide">Sélectionne un passage du livre, puis choisis une couleur ou « ✎ Note ».</p>';
    }
    $("[data-panneau=notes]", L).addEventListener("click", () => { panneau.hidden = !panneau.hidden; dessinerPanneau(); });
    $("[data-fermer]", panneau).addEventListener("click", () => { panneau.hidden = true; });
    $(".panneau-filtres", panneau).addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-filtre-couleur]"); if (!b) return;
      filtreCouleur = b.dataset.filtreCouleur;
      $$("[data-filtre-couleur]", panneau).forEach((x) => x.classList.toggle("actif", x === b)); dessinerPanneau();
    });
    $(".panneau-liste", panneau).addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-aller]"); if (!b) return;
      const m = $(`[data-surlignage="${b.dataset.aller}"]`, texte);
      if (m) { m.scrollIntoView({ block: "center", behavior: "smooth" }); m.classList.add("clignote"); setTimeout(() => m.classList.remove("clignote"), 1600); if (innerWidth < 800) panneau.hidden = true; }
    });

    dessinerTout();

    // ----- fiche de lecture dans le lecteur
    const pf = $(".panneau-fiche", L);
    if (pf) {
      let derniereSelection = "";
      document.addEventListener("selectionchange", () => { const t = getSelection().toString().trim(); if (t && texte.contains(getSelection().anchorNode)) derniereSelection = t; });
      const remplir = () => {
        const f = C.fiche(livre.id);
        $$("[data-pf]", pf).forEach((c) => { c.value = f[c.dataset.pf] || ""; });
        $$("[data-pf-etoiles] [data-etoile]", pf).forEach((b) => b.classList.toggle("actif", Number(b.dataset.etoile) <= (f.note || 0)));
      };
      const ouvrirFiche = () => { if (!window.Compte.exiger("remplir ta fiche de lecture")) return; panneau.hidden = true; pf.hidden = false; remplir(); L.classList.add("fiche-ouverte"); if (!C.fiche(livre.id).statut) { C.enregistrerFiche(livre.id, { statut: "En cours", debut: new Date().toISOString().slice(0, 10) }); remplir(); } };
      const fermerFiche = () => { pf.hidden = true; L.classList.remove("fiche-ouverte"); };
      $("[data-panneau=fiche]", L).addEventListener("click", () => (pf.hidden ? ouvrirFiche() : fermerFiche()));
      $("[data-fermer-fiche]", pf).addEventListener("click", fermerFiche);
      $("[data-panneau=notes]", L).addEventListener("click", fermerFiche);
      let mt;
      $$("[data-pf]", pf).forEach((c) => c.addEventListener("input", () => {
        clearTimeout(mt);
        mt = setTimeout(() => { C.enregistrerFiche(livre.id, { [c.dataset.pf]: c.value }); $("[data-pf-etat]", pf).textContent = "✓ Enregistré à " + new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }); }, 400);
      }));
      $$("[data-pf-etoiles] [data-etoile]", pf).forEach((b) => b.addEventListener("click", () => { C.enregistrerFiche(livre.id, { note: Number(b.dataset.etoile) }); remplir(); }));
      $("[data-pf-citation]", pf).addEventListener("mousedown", (ev) => ev.preventDefault());
      $("[data-pf-citation]", pf).addEventListener("click", () => {
        const t = getSelection().toString().trim() || derniereSelection;
        if (!t) return C.toast("Sélectionne d’abord un passage dans le livre");
        const champ = $("[data-pf=citation]", pf);
        champ.value = (champ.value ? champ.value + "\n" : "") + "« " + t.slice(0, 600) + " »";
        C.enregistrerFiche(livre.id, { citation: champ.value }); C.toast("Citation ajoutée à ta fiche");
      });
      $("[data-pf-journal-ok]", pf).addEventListener("click", () => {
        const ta = $("[data-pf-journal]", pf);
        if (ta.value.trim()) { C.ajouterJournal(livre.id, ta.value.trim()); ta.value = ""; C.toast("Page ajoutée à ton journal"); }
      });
      if (location.hash === "#fiche") ouvrirFiche();
    }

    // aller à un surlignage depuis Mon espace (#s-ID)
    const cible = location.hash.match(/^#s-(.+)$/);
    if (cible) setTimeout(() => $(`[data-surlignage="${cible[1]}"]`, texte)?.scrollIntoView({ block: "center" }), 300);

    // progression et reprise de lecture
    const barre = $(".liseuse-progression span", L);
    const etat = C.donnees().lectures[livre.id];
    if (etat?.pct > 1 && !location.hash) requestAnimationFrame(() => scrollTo(0, etat.pct / 100 * (document.documentElement.scrollHeight - innerHeight)));
    let attente;
    addEventListener("scroll", () => {
      if (texte.hidden) return;
      const pct = Math.min(100, scrollY / Math.max(1, document.documentElement.scrollHeight - innerHeight) * 100);
      barre.style.width = pct + "%";
      clearTimeout(attente);
      attente = setTimeout(() => C.noterLecture(livre.id, { pct, lienLecture: location.pathname.split("/").slice(-2).join("/") }), 500);
    }, { passive: true });
  }

  /* ---------- Mon espace ---------- */
  if (document.body.classList.contains("page-espace")) initEspace();

  function initEspace() {
    const K = window.Compte;
    const hors = $("[data-compte-hors]"), dans = $("[data-compte-dans]"), contenu = $("[data-espace-contenu]");
    const params = new URLSearchParams(location.search);
    const retour = params.get("retour");
    if (!K.connecte()) {
      hors.hidden = false; contenu.hidden = true;
      $$(".espace-actions a").forEach((x) => { x.hidden = true; });
      const form = $("[data-form-compte]", hors), msg = $("[data-message-compte]", hors);
      let mode = "connexion";
      const choisir = (m) => {
        mode = m;
        $$("[data-onglet-compte]", hors).forEach((b) => b.setAttribute("aria-selected", b.dataset.ongletCompte === m));
        $(".ec-confirmer", form).hidden = m !== "creation";
        form.mdp2.required = m === "creation";
        form.mdp.autocomplete = m === "creation" ? "new-password" : "current-password";
        $("[data-valider-compte]", form).textContent = m === "creation" ? "Créer mon compte" : "Se connecter";
        $("[data-oublie]", form).hidden = m === "creation";
        msg.textContent = "";
      };
      $$("[data-onglet-compte]", hors).forEach((b) => b.addEventListener("click", () => choisir(b.dataset.ongletCompte)));
      if (params.get("creer")) choisir("creation");
      const apres = () => { location.href = retour && retour.startsWith("/") ? retour : location.pathname; };
      form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        msg.className = "ec-message"; msg.textContent = "Un instant…";
        const bouton = $("[data-valider-compte]", form); bouton.disabled = true;
        try {
          if (mode === "creation") {
            if (form.mdp.value !== form.mdp2.value) throw new Error("Les deux mots de passe ne sont pas identiques.");
            const r = await K.inscrire(form.email.value.trim(), form.mdp.value);
            if (r === "connecte") return apres();
            msg.className = "ec-message ok"; msg.textContent = "Compte créé ! Ouvre le lien reçu par e-mail pour l’activer, puis connecte-toi.";
            choisir("connexion");
          } else { await K.connecter(form.email.value.trim(), form.mdp.value); return apres(); }
        } catch (e) { msg.className = "ec-message erreur"; msg.textContent = e.message; }
        bouton.disabled = false;
      });
      $("[data-oublie]", form).addEventListener("click", async () => {
        if (!form.email.value.trim()) { msg.className = "ec-message erreur"; msg.textContent = "Écris d’abord ton adresse e-mail."; form.email.focus(); return; }
        try { await K.oublie(form.email.value.trim()); msg.className = "ec-message ok"; msg.textContent = "Si un compte existe, un lien pour changer de mot de passe vient de partir."; }
        catch (e) { msg.className = "ec-message erreur"; msg.textContent = e.message; }
      });
      return;
    }
    dans.hidden = false;
    $("[data-email-compte]", dans).textContent = K.email();
    $("[data-deconnexion]", dans).addEventListener("click", () => K.deconnecter());
    addEventListener("bql-carnet-synchro", () => { try { rendre(); } catch { /* rien */ } });
    const vues = $$("[data-vue]");
    const D = () => C.donnees();
    const lienLivre = (id) => racine + (C.livre(id).lien || "recherche.html");
    const carteCarnet = (id) => {
      const l = C.livre(id);
      const attrs = `data-id="${id}" data-titre-livre="${esc(l.titre)}" data-auteur-livre="${esc(l.auteur)}" data-lien="${esc(l.lien)}" data-couv="${esc(couv(id))}"`;
      return `<article class="carte-livre"><div class="carte-couv"><a class="carte-lien" href="${lienLivre(id)}" tabindex="-1"><div class="couverture teinte-${id % 6}" data-titre="${esc(l.titre)}" data-auteur="${esc(l.auteur)}">${imgCouv(id)}</div></a>
        ${actionsCarte(attrs)}</div>
        <a class="carte-titre" href="${lienLivre(id)}"><h3>${esc(l.titre)}</h3></a><p class="carte-auteur">${esc(l.auteur)}</p></article>`;
    };
    const lienLecture = (id, hash = "") => racine + (C.livre(id).lien || "").replace(/^livre\//, "lire/") + hash;
    const itemSurlignage = (s) => `<div class="note-carte c-${s.couleur}">
      <p class="note-livre"><a href="${lienLivre(s.livre)}">${esc(C.livre(s.livre).titre)}</a> · ${dateFr(s.date)}</p>
      <blockquote>${esc(s.texte)}</blockquote>${s.note ? `<p class="note-perso">✎ ${esc(s.note)}</p>` : ""}
      <p class="note-actions"><a href="${lienLecture(s.livre, "#s-" + s.id)}">Retrouver dans le livre ↗</a> <button data-suppr-surl="${s.id}">Effacer</button></p></div>`;
    const compteurs = () => {
      const d = D();
      const n = { surlignages: d.surlignages.length, annotations: d.surlignages.filter((s) => s.note).length, fiches: Object.keys(d.fiches).length,
        journaux: Object.keys(d.journaux).length, favoris: Object.keys(d.favoris).length, listes: Object.keys(d.listes).length, lectures: Object.keys(d.lectures).length };
      $$("[data-compteur]").forEach((el) => { el.textContent = n[el.dataset.compteur] || ""; });
    };
    let filtreCouleur = "", courant = null;

    const rendre = () => {
      const h = decodeURIComponent(location.hash.slice(1));
      const [vue, ...reste] = h.split("-");
      const arg = reste.join("-");
      const nom = ["surlignages", "annotations", "fiches", "fiche", "journaux", "journal", "favoris", "listes", "liste", "lectures", "chercher", "sauvegardes"].includes(vue) ? vue : "accueil";
      vues.forEach((v) => { v.hidden = v.dataset.vue !== nom; });
      compteurs();
      const d = D();
      if (nom === "accueil") return;
      scrollTo({ top: $(".espace-banniere").offsetTop + $(".espace-banniere").offsetHeight - 80 });
      if (nom === "surlignages") {
        const sel = $("[data-filtre-livre]");
        const livres = [...new Set(d.surlignages.map((s) => s.livre))];
        sel.innerHTML = '<option value="">Tous les livres</option>' + livres.map((id) => `<option value="${id}">${esc(C.livre(id).titre)}</option>`).join("");
        sel.value = arg && livres.includes(arg) ? arg : "";
        const liste = d.surlignages.filter((s) => (!sel.value || s.livre === sel.value) && (!filtreCouleur || s.couleur === filtreCouleur)).sort((a, b) => b.date - a.date);
        $("[data-liste=surlignages]").innerHTML = liste.map(itemSurlignage).join("") || '<p class="vide">Aucun surlignage pour l’instant. Ouvre un livre avec « Lire ici », sélectionne un passage et choisis une couleur.</p>';
      }
      if (nom === "annotations") {
        const liste = d.surlignages.filter((s) => s.note).sort((a, b) => b.date - a.date);
        $("[data-liste=annotations]").innerHTML = liste.map(itemSurlignage).join("") || '<p class="vide">Aucune annotation. Dans la liseuse, sélectionne un passage puis « ✎ Note ».</p>';
      }
      if (nom === "fiches") {
        const liste = Object.entries(d.fiches).sort((a, b) => b[1].date - a[1].date);
        $("[data-liste=fiches]").innerHTML = liste.map(([id, f]) => `<a class="ligne-fiche" href="#fiche-${id}">${imgCouv(id)}<span><b>${esc(C.livre(id).titre)}</b><small>${esc(C.livre(id).auteur)}</small><small>${f.statut ? esc(f.statut) + " · " : ""}${"★".repeat(f.note || 0)}</small></span><em>Modifier ›</em></a>`).join("")
          || '<p class="vide">Aucune fiche. Sur la présentation d’un livre, touche « Ma fiche de lecture ».</p>';
      }
      if (nom === "fiche") {
        courant = arg;
        const l = C.livre(arg), f = C.fiche(arg);
        $("[data-fiche-livre]").innerHTML = `<b>${esc(l.titre)}</b> ${esc(l.auteur)}`;
        $("[data-lien-livre]").href = lienLivre(arg);
        $$("[data-champ]").forEach((c) => { c.value = f[c.dataset.champ] || ""; });
        $$("[data-etoile]").forEach((b) => b.classList.toggle("actif", Number(b.dataset.etoile) <= (f.note || 0)));
        $("[data-enregistre]").textContent = "Enregistré automatiquement sur cet appareil.";
      }
      if (nom === "journaux") {
        const liste = Object.entries(d.journaux).sort((a, b) => (b[1][0]?.date || 0) - (a[1][0]?.date || 0));
        $("[data-liste=journaux]").innerHTML = liste.map(([id, pages]) => `<a class="ligne-fiche" href="#journal-${id}">${imgCouv(id)}<span><b>${esc(C.livre(id).titre)}</b><small>${pages.length} page${pages.length > 1 ? "s" : ""} · ${dateFr(pages[0].date)}</small></span><em>Ouvrir ›</em></a>`).join("")
          || '<p class="vide">Aucun journal. Sur la présentation d’un livre, touche « Mon journal ».</p>';
      }
      if (nom === "journal") {
        courant = arg;
        $("[data-journal-livre]").innerHTML = `<b>${esc(C.livre(arg).titre)}</b> ${esc(C.livre(arg).auteur)}`;
        $("[data-liste=journal]").innerHTML = C.journal(arg).map((j) => `<div class="page-journal"><p class="note-livre">${dateFr(j.date)}</p><p>${esc(j.texte).replace(/\n/g, "<br>")}</p><button data-suppr-journal="${j.id}">Effacer</button></div>`).join("") || '<p class="vide">Écris ta première page.</p>';
      }
      if (nom === "favoris") {
        const ids = Object.entries(d.favoris).sort((a, b) => b[1].date - a[1].date).map(([id]) => id);
        $("[data-liste=favoris]").innerHTML = ids.map(carteCarnet).join("") || '<p class="vide">Touche le cœur ♡ sur un livre pour le retrouver ici.</p>';
      }
      if (nom === "listes") {
        $("[data-liste=listes]").innerHTML = C.listes().map((l) => `<a class="etagere" href="#liste-${l.id}"><div class="etagere-couvs">${l.livres.slice(0, 4).map((id) => `<div class="couverture teinte-${id % 6}">${imgCouv(id)}</div>`).join("") || '<div class="etagere-vide">✦</div>'}</div><b>${esc(l.nom)}</b><small>${l.livres.length} livre${l.livres.length > 1 ? "s" : ""}</small></a>`).join("")
          || '<p class="vide">Crée ta première liste : « À lire cet été », « Classiques du bac », « Mes policiers »…</p>';
      }
      if (nom === "liste") {
        const l = d.listes[arg];
        if (!l) { location.hash = "listes"; return; }
        courant = arg;
        $("[data-liste-nom]").textContent = l.nom;
        $("[data-liste=liste]").innerHTML = l.livres.map(carteCarnet).join("") || '<p class="vide">Cette liste est vide. Ajoute des livres avec le bouton « ✦ Liste ».</p>';
      }
      if (nom === "lectures") {
        const liste = Object.entries(d.lectures).sort((a, b) => b[1].date - a[1].date);
        $("[data-liste=lectures]").innerHTML = liste.map(ligneLecture).join("") || '<p class="vide">Aucune lecture commencée.</p>';
      }
      if (nom === "chercher") chercherNotes();
      window.majCoeurs?.();
    };

    const chercherNotes = () => {
      const m = norm($("[data-chercher-notes]").value.trim());
      const d = D();
      if (!m) { $("[data-liste=chercher]").innerHTML = '<p class="vide">Tape un mot pour chercher dans tes surlignages, notes, fiches et journaux.</p>'; return; }
      const surl = d.surlignages.filter((s) => norm(s.texte + " " + s.note).includes(m)).map(itemSurlignage);
      const fiches = Object.entries(d.fiches).filter(([, f]) => norm(Object.values(f).join(" ")).includes(m)).map(([id]) => `<a class="ligne-fiche" href="#fiche-${id}"><span><b>Fiche · ${esc(C.livre(id).titre)}</b></span><em>Ouvrir ›</em></a>`);
      const journ = Object.entries(d.journaux).filter(([, p]) => p.some((j) => norm(j.texte).includes(m))).map(([id]) => `<a class="ligne-fiche" href="#journal-${id}"><span><b>Journal · ${esc(C.livre(id).titre)}</b></span><em>Ouvrir ›</em></a>`);
      $("[data-liste=chercher]").innerHTML = [...fiches, ...journ, ...surl].join("") || '<p class="vide">Rien trouvé.</p>';
    };
    $("[data-chercher-notes]").addEventListener("input", chercherNotes);

    // fiche de lecture : enregistrement automatique
    let minuteur;
    $$("[data-champ]").forEach((c) => c.addEventListener("input", () => {
      clearTimeout(minuteur);
      minuteur = setTimeout(() => { C.enregistrerFiche(courant, { [c.dataset.champ]: c.value }); $("[data-enregistre]").textContent = "✓ Enregistré à " + new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }); }, 400);
    }));
    $$("[data-etoile]").forEach((b) => b.addEventListener("click", () => {
      const n = Number(b.dataset.etoile);
      C.enregistrerFiche(courant, { note: n });
      $$("[data-etoile]").forEach((x) => x.classList.toggle("actif", Number(x.dataset.etoile) <= n));
    }));
    $("[data-imprimer-fiche]").addEventListener("click", () => print());
    $("[data-journal-form]").addEventListener("submit", (ev) => {
      ev.preventDefault();
      const ta = $("textarea", ev.target);
      if (ta.value.trim()) { C.ajouterJournal(courant, ta.value.trim()); ta.value = ""; rendre(); C.toast("Page ajoutée à ton journal"); }
    });
    $("[data-nouvelle-liste]").addEventListener("submit", (ev) => {
      ev.preventDefault();
      const i = $("input", ev.target);
      if (C.creerListe(i.value)) { C.toast(`✦ Liste « ${i.value.trim()} » créée`); i.value = ""; rendre(); }
    });
    $("[data-renommer-liste]").addEventListener("click", () => { const n = prompt("Nouveau nom de la liste :", D().listes[courant]?.nom); if (n) { C.renommerListe(courant, n); rendre(); } });
    $("[data-supprimer-liste]").addEventListener("click", () => { if (confirm("Supprimer cette liste ? Les livres restent dans la bibliothèque.")) { C.supprimerListe(courant); location.hash = "listes"; } });
    $(".pastilles-filtre").addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-filtre-couleur]"); if (!b) return;
      filtreCouleur = b.dataset.filtreCouleur;
      $$(".pastilles-filtre [data-filtre-couleur]").forEach((x) => x.classList.toggle("actif", x === b)); rendre();
    });
    $("[data-filtre-livre]").addEventListener("change", (ev) => { location.hash = ev.target.value ? "surlignages-" + ev.target.value : "surlignages"; });
    document.addEventListener("click", (ev) => {
      const s = ev.target.closest("[data-suppr-surl]");
      if (s && confirm("Effacer ce surlignage ?")) { C.supprimerSurlignage(s.dataset.supprSurl); rendre(); }
      const j = ev.target.closest("[data-suppr-journal]");
      if (j && confirm("Effacer cette page de journal ?")) { C.supprimerJournal(courant, j.dataset.supprJournal); rendre(); }
    });
    $("[data-exporter]").addEventListener("click", () => C.exporter());
    $("[data-importer]").addEventListener("change", async (ev) => {
      const f = ev.target.files[0]; if (!f) return;
      try { C.importer(JSON.parse(await f.text())); C.toast("Carnet importé ✓"); rendre(); } catch { C.toast("Ce fichier n’est pas un carnet Bouquilibre."); }
    });
    C.ecouter(compteurs);
    addEventListener("hashchange", rendre);
    rendre();
  }

  /* ---------- présentation d'un livre : retenir le livre pour le carnet ---------- */
  const pres = $(".presentation");
  if (pres) C.memoriserLivre({ id: String(pres.dataset.id), titre: pres.dataset.titreLivre, auteur: pres.dataset.auteurLivre, lien: pres.dataset.lien, couv: pres.dataset.couv });

  /* ---------- installation comme une appli ---------- */
  let invite = null;
  addEventListener("beforeinstallprompt", (ev) => { ev.preventDefault(); invite = ev; $$("[data-installer]").forEach((b) => { b.hidden = false; }); });
  document.addEventListener("click", (ev) => { if (ev.target.closest("[data-installer]") && invite) { invite.prompt(); invite = null; } });
  if ("serviceWorker" in navigator) addEventListener("load", () => navigator.serviceWorker.register(racine + "sw.js", { updateViaCache: "none" }).catch(() => {}));
})();
