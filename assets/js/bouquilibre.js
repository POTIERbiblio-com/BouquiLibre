/* Bouquilibre — interactions : menu, recherche, favoris, liseuse, statistiques. */
(() => {
  "use strict";
  const racine = document.body.dataset.racine || "";
  const stock = {
    lire(cle, defaut) { try { return JSON.parse(localStorage.getItem(cle)) ?? defaut; } catch { return defaut; } },
    ecrire(cle, val) { try { localStorage.setItem(cle, JSON.stringify(val)); } catch { /* stockage indisponible */ } },
  };
  const echapper = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const normaliser = (t) => String(t).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

  /* ---------- menu mobile ---------- */
  const bouton = document.querySelector(".menu-bouton");
  const menu = document.getElementById("menu");
  bouton?.addEventListener("click", () => {
    const ouvert = menu.classList.toggle("ouverte");
    bouton.setAttribute("aria-expanded", ouvert);
  });

  /* ---------- statistiques (GoatCounter, si actif) ---------- */
  document.addEventListener("click", (ev) => {
    const lien = ev.target.closest("[data-evenement]");
    if (lien && window.goatcounter?.count) {
      window.goatcounter.count({ path: lien.dataset.evenement, title: document.title, event: true });
    }
  });

  /* ---------- index de recherche (chargé à la demande) ---------- */
  let index = null;
  const chargerIndex = async () => {
    if (!index) {
      const rep = await fetch(racine + "data/index-recherche.json");
      index = (await rep.json()).map(([id, titre, auteur, genre, sg, slug, lisible]) =>
        ({ id, titre, auteur, genre, sg, slug, lisible, cle: normaliser(`${titre} ${auteur} ${sg}`) }));
    }
    return index;
  };
  const carte = (l) => `<article class="carte-livre"><a class="carte-lien" href="${racine}livre/${l.slug}.html">
    <div class="couverture teinte-${l.id % 6}" data-titre="${echapper(l.titre)}" data-auteur="${echapper(l.auteur)}">
    <img src="https://www.gutenberg.org/cache/epub/${l.id}/pg${l.id}.cover.medium.jpg" alt="" loading="lazy" onerror="this.remove()"></div>
    <h3>${echapper(l.titre)}</h3><p class="carte-auteur">${echapper(l.auteur || "Anonyme")}</p></a>
    <span class="etiquette">${echapper(l.sg)}${l.lisible ? " · lisible ici" : ""}</span></article>`;

  /* ---------- page recherche ---------- */
  const q = document.getElementById("q");
  if (q) {
    const g = document.getElementById("g"), lisible = document.getElementById("lisible");
    const res = document.getElementById("resultats"), nb = document.getElementById("nb");
    const params = new URLSearchParams(location.search);
    q.value = params.get("q") || "";
    let minuteur;
    const chercher = async () => {
      const donnees = await chargerIndex();
      const mots = normaliser(q.value.trim()).split(/\s+/).filter(Boolean);
      const trouves = donnees.filter((l) =>
        (!g.value || l.genre === g.value) && (!lisible.checked || l.lisible) && mots.every((m) => l.cle.includes(m)));
      nb.textContent = `${trouves.length} livre${trouves.length > 1 ? "s" : ""}${trouves.length > 120 ? " (120 premiers affichés)" : ""}`;
      res.innerHTML = trouves.slice(0, 120).map(carte).join("");
      const url = new URL(location); q.value ? url.searchParams.set("q", q.value) : url.searchParams.delete("q");
      history.replaceState(null, "", url);
    };
    [q, g, lisible].forEach((el) => el.addEventListener("input", () => { clearTimeout(minuteur); minuteur = setTimeout(chercher, 150); }));
    chercher();
  }

  /* ---------- rayon : recherche, tri, « à lire ici », affichage par paquets ---------- */
  const grille = document.querySelector("[data-grille]");
  if (grille) {
    const filtre = document.querySelector("[data-filtre-grille]");
    const tri = document.querySelector("[data-tri]");
    const lisibleCase = document.querySelector("[data-lisible]");
    const plus = document.querySelector("[data-plus]");
    const compte = document.querySelector("[data-compte]");
    const parPage = Number(grille.dataset.parPage) || 48;
    const cartes = [...grille.querySelectorAll(".carte-livre")].map((c) => ({ c, t: normaliser(c.textContent) }));
    let limite = parPage;
    const afficher = () => {
      const m = normaliser(filtre?.value || "");
      const ordre = tri?.value || "pop";
      const trie = [...cartes].sort((a, b) => ordre === "pop" ? b.c.dataset.pop - a.c.dataset.pop
        : (a.c.dataset[ordre] || "").localeCompare(b.c.dataset[ordre] || ""));
      let visibles = 0;
      trie.forEach(({ c, t }) => {
        const ok = (!m || t.includes(m)) && (!lisibleCase?.checked || c.hasAttribute("data-lisible"));
        if (ok) visibles++;
        c.hidden = !ok || visibles > limite;
        grille.appendChild(c);
      });
      if (plus) plus.hidden = visibles <= limite;
      if (compte) compte.textContent = (m || lisibleCase?.checked) ? `${visibles} livre${visibles > 1 ? "s" : ""} trouvé${visibles > 1 ? "s" : ""}` : "";
    };
    [filtre, tri, lisibleCase].forEach((el) => el?.addEventListener("input", () => { limite = parPage; afficher(); }));
    plus?.addEventListener("click", () => { limite += parPage; afficher(); });
    afficher();
    document.querySelector(".voisin.actif")?.scrollIntoView({ inline: "center", block: "nearest" });
  }

  /* ---------- livre au hasard (accueil) ---------- */
  const hasard = document.getElementById("hasard");
  if (hasard) {
    const grille = document.getElementById("hasard-grille");
    const tirer = async () => {
      const d = await chargerIndex();
      const choix = Array.from({ length: 4 }, () => d[Math.floor(Math.random() * d.length)]);
      grille.innerHTML = choix.map(carte).join("");
    };
    hasard.addEventListener("click", tirer);
    tirer();
  }

  /* ---------- favoris ---------- */
  const favoris = stock.lire("bql-favoris", {});
  document.querySelectorAll("[data-favori]").forEach((b) => {
    const id = b.dataset.favori;
    const maj = () => { b.classList.toggle("actif", !!favoris[id]); b.textContent = favoris[id] ? "♥ Dans ma liste" : "♡ À lire plus tard"; };
    maj();
    b.addEventListener("click", () => {
      if (favoris[id]) delete favoris[id]; else favoris[id] = { titre: b.dataset.titre, lien: b.dataset.lien, date: Date.now() };
      stock.ecrire("bql-favoris", favoris); maj();
    });
  });

  /* ---------- page « Mes livres » ---------- */
  const zoneFav = document.getElementById("favoris");
  if (zoneFav) {
    const f = Object.values(favoris).sort((a, b) => b.date - a.date);
    if (f.length) zoneFav.innerHTML = f.map((x) => `<a class="ligne" href="${racine}${x.lien}">${echapper(x.titre)}<span>›</span></a>`).join("");
    const cours = Object.values(stock.lire("bql-lectures", {})).sort((a, b) => b.date - a.date);
    if (cours.length) document.getElementById("en-cours").innerHTML = cours.map((x) =>
      `<a class="ligne" href="${racine}${x.lien}">${echapper(x.titre)}<span>${Math.round(x.pct)} %</span></a>`).join("");
  }

  /* ---------- liseuse ---------- */
  const liseuse = document.querySelector(".liseuse");
  if (liseuse) {
    const id = liseuse.dataset.livre;
    const prefs = stock.lire("bql-liseuse", { taille: 1.15, theme: "" });
    const appliquer = () => {
      liseuse.style.setProperty("--taille", prefs.taille + "rem");
      liseuse.classList.remove("sombre", "sepia");
      if (prefs.theme) liseuse.classList.add(prefs.theme);
    };
    appliquer();
    liseuse.querySelectorAll("[data-taille]").forEach((b) => b.addEventListener("click", () => {
      prefs.taille = Math.min(1.8, Math.max(.9, prefs.taille + Number(b.dataset.taille) * .1));
      stock.ecrire("bql-liseuse", prefs); appliquer();
    }));
    liseuse.querySelector("[data-theme-liseuse]")?.addEventListener("click", () => {
      prefs.theme = { "": "sepia", sepia: "sombre", sombre: "" }[prefs.theme];
      stock.ecrire("bql-liseuse", prefs); appliquer();
    });
    const imprimer = () => { window.goatcounter?.count?.({ path: "pdf-" + id, event: true }); window.print(); };
    liseuse.querySelector("[data-imprimer]")?.addEventListener("click", imprimer);
    if (location.hash === "#pdf") setTimeout(imprimer, 600);
    // reprise de lecture
    const lectures = stock.lire("bql-lectures", {});
    const barre = liseuse.querySelector(".liseuse-progression span");
    if (lectures[id]?.pct > 1 && location.hash !== "#pdf") {
      requestAnimationFrame(() => window.scrollTo(0, lectures[id].pct / 100 * (document.documentElement.scrollHeight - innerHeight)));
    }
    let attente;
    addEventListener("scroll", () => {
      const pct = Math.min(100, scrollY / Math.max(1, document.documentElement.scrollHeight - innerHeight) * 100);
      barre.style.width = pct + "%";
      clearTimeout(attente);
      attente = setTimeout(() => {
        lectures[id] = { titre: liseuse.querySelector(".liseuse-titre").textContent, lien: location.pathname.split("/").slice(-2).join("/"), pct, date: Date.now() };
        stock.ecrire("bql-lectures", lectures);
      }, 400);
    }, { passive: true });
  }

  /* ---------- installation comme une appli ---------- */
  if ("serviceWorker" in navigator) {
    addEventListener("load", () => navigator.serviceWorker.register(racine + "sw.js").catch(() => {}));
  }
})();
