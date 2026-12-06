#!/usr/bin/env python3
"""Génère le site statique Bouquilibre.

Bouquilibre recense des livres en français, libres de droits en France, issus
du catalogue du Projet Gutenberg. Le script :
  1. télécharge le catalogue (API Gutendex, sinon le CSV officiel de Gutenberg) ;
  2. garde uniquement les œuvres dont tous les auteurs et traducteurs sont morts
     depuis plus de 70 ans (règle française du domaine public) ;
  3. classe chaque livre dans un genre et un sous-genre ;
  4. écrit une page par livre, par genre, par sous-genre et par auteur, plus une
     liseuse pour les livres les plus lus, un moteur de recherche, un sitemap.

Usage :
  python3 scripts/build.py                 # catalogue réel (réseau requis)
  python3 scripts/build.py --fixture tests/fixtures/catalogue.json --offline
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import html
import io
import json
import re
import shutil
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from genres import GENRES, SOUS_GENRES, classer  # noqa: E402

CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
SITE_URL = CONFIG["site_url"].rstrip("/") + "/"
ANNEE = dt.date.today().year
# En France, une œuvre entre dans le domaine public le 1er janvier qui suit
# les 70 ans après la mort de l'auteur. En 2026 : auteurs morts en 1955 ou avant.
ANNEE_MORT_MAX = ANNEE - 71
UA = {"User-Agent": "Bouquilibre/1.0 (+%s)" % SITE_URL}


# ---------------------------------------------------------------- utilitaires
def slug(texte: str, maxi: int = 70) -> str:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()
    return t[:maxi].rstrip("-") or "livre"


def e(t) -> str:
    return html.escape(str(t if t is not None else ""), quote=True)


def telecharger(url: str, essais: int = 4, delai: float = 2.0) -> bytes:
    derniere = None
    for i in range(essais):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                data = r.read()
                if data[:2] == b"\x1f\x8b":
                    data = gzip.decompress(data)
                return data
        except Exception as exc:  # réseau capricieux : on réessaie
            derniere = exc
            time.sleep(delai * (i + 1))
    raise RuntimeError(f"Téléchargement impossible : {url} ({derniere})")


def nom_affiche(nom: str) -> str:
    """'Hugo, Victor' -> 'Victor Hugo'."""
    nom = re.sub(r"\s*\(.*?\)\s*", " ", nom).strip()
    if "," in nom:
        nom_famille, _, prenom = nom.partition(",")
        return f"{prenom.strip()} {nom_famille.strip()}".strip()
    return nom


def titre_propre(t: str) -> str:
    t = re.sub(r"\s+", " ", t.replace("\r", " ").replace("\n", " ")).strip()
    return t


def titre_court(t: str) -> str:
    # « Les Misérables, Tome I: Fantine » reste lisible ; on coupe les sous-titres très longs
    return t if len(t) <= 90 else t[:87].rsplit(" ", 1)[0] + "…"


# ------------------------------------------------------------------ catalogue
def depuis_gutendex() -> list[dict]:
    livres, url = [], "https://gutendex.com/books/?languages=fr&copyright=false&mime_type=text%2F"
    while url:
        page = json.loads(telecharger(url))
        livres.extend(page["results"])
        url = page.get("next")
        print(f"  Gutendex : {len(livres)}/{page.get('count')}", flush=True)
        time.sleep(0.4)
    return livres


PERSONNE = re.compile(
    r"^(?P<nom>.*?)(?:,\s*(?:(?P<naissance>\d{1,4})\??\s*(?:BCE)?)?\s*-\s*(?:(?P<mort>\d{1,4})\??\s*(?:BCE)?)?)?"
    r"\s*(?:\[(?P<role>[^\]]*)\])?\s*$")


def lire_personne(morceau: str) -> tuple[dict, str]:
    """'Hugo, Victor, 1802-1885 [Translator]' -> ({nom, naissance, mort}, 'Translator')."""
    m = PERSONNE.match(morceau.strip())
    nom = (m.group("nom") if m else morceau).strip(" ,")
    nom = re.sub(r",\s*(approximately|active|ca\.?)\s.*$", "", nom)
    return ({"name": nom,
             "birth_year": int(m.group("naissance")) if m and m.group("naissance") else None,
             "death_year": int(m.group("mort")) if m and m.group("mort") else None},
            (m.group("role") or "") if m else "")


def depuis_csv() -> list[dict]:
    """Catalogue CSV officiel de Gutenberg (mis à jour chaque jour)."""
    brut = telecharger("https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz")
    lignes = csv.DictReader(io.StringIO(brut.decode("utf-8")))
    livres = []
    for l in lignes:
        langues = [x.strip() for x in l.get("Language", "").split(";")]
        if l.get("Type") != "Text" or "fr" not in langues:
            continue
        auteurs, traducteurs, autres = [], [], []
        for morceau in filter(None, (m.strip() for m in l.get("Authors", "").split(";"))):
            personne, role = lire_personne(morceau)
            if "Translator" in role:
                traducteurs.append(personne)
            elif role in ("", "Author", "Creator") or "Author" in role:
                auteurs.append(personne)
            elif any(r in role for r in ("Illustrator", "Editor", "Annotator", "Commentator", "Contributor")):
                autres.append(personne)   # leurs apports (illustrations, notes) ont aussi des droits
        livres.append({
            "id": int(l["Text#"]), "title": l["Title"], "authors": auteurs, "translators": traducteurs,
            "contributors": autres,
            "subjects": [s.strip() for s in l.get("Subjects", "").split(";") if s.strip()],
            "bookshelves": [s.strip() for s in l.get("Bookshelves", "").split(";") if s.strip()],
            "languages": langues, "copyright": False, "download_count": 0, "media_type": "Text",
        })
    return livres


def popularite(nb_pages: int = 40) -> dict[int, int]:
    """Rang de popularité des livres en français (pages de recherche Gutenberg triées par téléchargements)."""
    scores, rang = {}, 0
    for i in range(nb_pages):
        url = f"https://www.gutenberg.org/ebooks/search/?query=l.fr&sort_order=downloads&start_index={1 + 25 * i}"
        try:
            page = telecharger(url, essais=2).decode("utf-8", "replace")
        except Exception as exc:
            print(f"  popularité : arrêt page {i} ({exc})", flush=True)
            break
        ids = re.findall(r'<li class="booklink">\s*<a class="link" href="/ebooks/(\d+)"', page)
        if not ids:
            break
        for bid in ids:
            rang += 1
            scores.setdefault(int(bid), 100000 - rang)
        time.sleep(0.5)
    return scores


def libre_en_france(livre: dict) -> tuple[bool, str]:
    """Vérifie la règle des 70 ans pour chaque auteur et traducteur."""
    personnes = (livre.get("authors") or []) + (livre.get("translators") or []) + (livre.get("contributors") or [])
    if not livre.get("authors"):
        return False, "auteur inconnu"
    for p in personnes:
        mort, naissance = p.get("death_year"), p.get("birth_year")
        if mort is not None:
            if mort > ANNEE_MORT_MAX:
                return False, f"{p['name']} mort en {mort}"
        elif p in (livre.get("contributors") or []) and naissance is None:
            continue  # illustrateur ou éditeur sans dates : ne bloque pas
        elif naissance is None or naissance > 1850:
            # date de décès inconnue : on n'accepte que les auteurs nés avant 1850
            return False, f"date de décès inconnue pour {p['name']}"
    return True, "ok"


def normaliser(brut: list[dict]) -> tuple[list[dict], dict]:
    livres, rejets, vus = [], {}, set()
    for b in brut:
        if b.get("copyright") or b["id"] in vus:
            continue
        if b.get("media_type", "Text") != "Text":
            continue
        ok, raison = libre_en_france(b)
        if not ok:
            if raison == "auteur inconnu":
                cle = "auteur inconnu"
            elif raison.startswith("date"):
                cle = "date de décès inconnue"
            else:
                cle = "auteur, traducteur ou illustrateur mort il y a moins de 70 ans"
            rejets[cle] = rejets.get(cle, 0) + 1
            continue
        vus.add(b["id"])
        titre = titre_propre(b["title"])
        auteurs = [nom_affiche(a["name"]) for a in b["authors"]]
        genre, sous_genre = classer(titre, b.get("subjects", []), b.get("bookshelves", []))
        bid = b["id"]
        livres.append({
            "id": bid,
            "titre": titre,
            "titre_court": titre_court(titre),
            "auteurs": auteurs,
            "auteurs_infos": [{"nom": nom_affiche(a["name"]), "naissance": a.get("birth_year"),
                               "mort": a.get("death_year")} for a in b["authors"]],
            "traducteurs": [nom_affiche(t["name"]) for t in b.get("translators") or []],
            "sujets": b.get("subjects", [])[:8],
            "genre": genre,
            "sous_genre": sous_genre,
            "populaire": int(b.get("download_count") or 0),
            "slug": f"{bid}-{slug(titre, 60)}",
            "couverture": f"https://www.gutenberg.org/cache/epub/{bid}/pg{bid}.cover.medium.jpg",
            "formats": {
                "epub": f"https://www.gutenberg.org/ebooks/{bid}.epub3.images",
                "kindle": f"https://www.gutenberg.org/ebooks/{bid}.kf8.images",
                "texte": f"https://www.gutenberg.org/ebooks/{bid}.txt.utf-8",
                "html": f"https://www.gutenberg.org/ebooks/{bid}.html.images",
            },
            "source": f"https://www.gutenberg.org/ebooks/{bid}",
        })
    return livres, rejets


# ------------------------------------------------------------------- textes
DEBUT = re.compile(r"\*\*\*\s*START OF (THE|THIS) PROJECT GUTENBERG[^\n]*\n", re.I)
FIN = re.compile(r"\*\*\*\s*END OF (THE|THIS) PROJECT GUTENBERG", re.I)


def nettoyer_texte(brut: str) -> str:
    m1, m2 = DEBUT.search(brut), FIN.search(brut)
    corps = brut[m1.end() if m1 else 0: m2.start() if m2 else len(brut)]
    corps = corps.replace("\r\n", "\n").strip()
    return corps


def texte_en_html(texte: str) -> tuple[str, list[tuple[str, str]]]:
    """Paragraphes + détection simple des chapitres pour la table des matières."""
    blocs = re.split(r"\n\s*\n", texte)
    sortie, toc = [], []
    motif_chap = re.compile(
        r"^(CHAPITRE|CHAPTER|LIVRE|PARTIE|ACTE|SCÈNE|SCENE|PRÉFACE|PREFACE|INTRODUCTION|ÉPILOGUE|EPILOGUE|PROLOGUE|CHANT|[IVXLC]{1,7}\.?$)",
        re.I)
    for bloc in blocs:
        lignes = [l.strip() for l in bloc.split("\n")]
        txt = " ".join(l for l in lignes if l)
        if not txt:
            continue
        if len(txt) < 80 and (motif_chap.match(txt) or (txt.isupper() and len(txt) > 3)):
            ancre = f"c{len(toc) + 1}"
            toc.append((ancre, txt))
            sortie.append(f'<h2 id="{ancre}">{e(txt)}</h2>')
        elif len(lignes) > 1 and all(len(l) < 60 for l in lignes if l) and len([l for l in lignes if l]) > 2:
            sortie.append('<p class="vers">' + "<br>".join(e(l) for l in lignes if l) + "</p>")
        else:
            sortie.append(f"<p>{e(txt)}</p>")
    return "\n".join(sortie), toc


# ------------------------------------------------------------------- gabarits
def analytics() -> str:
    code = CONFIG.get("goatcounter")
    if not code:
        return ""
    return (f'<script data-goatcounter="https://{e(code)}.goatcounter.com/count" '
            f'async src="//gc.zgo.at/count.js"></script>')


def page(chemin: str, titre: str, description: str, corps: str, *, actif: str = "",
         jsonld: dict | list | None = None, classe: str = "", image: str | None = None) -> str:
    profondeur = chemin.count("/")
    r = "../" * profondeur
    url = SITE_URL + ("" if chemin == "index.html" else chemin)
    nav = [("index.html", "Accueil"), ("genres.html", "Genres"), ("auteurs.html", "Auteurs"),
           ("recherche.html", "Chercher un livre"), ("a-propos.html", "À propos")]
    liens = "".join(
        f'<a href="{r}{h}"{" class=\"active\" aria-current=\"page\"" if actif == h else ""}'
        f'{" data-cta" if h == "recherche.html" else ""}>{n}</a>' for h, n in nav)
    verif = CONFIG.get("google_site_verification")
    ld = ""
    if jsonld:
        ld = '<script type="application/ld+json">' + json.dumps(jsonld, ensure_ascii=False) + "</script>"
    og_image = image or SITE_URL + "assets/images/og-bouquilibre.jpg"
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titre)}</title>
<meta name="description" content="{e(description)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:type" content="website"><meta property="og:locale" content="fr_FR">
<meta property="og:site_name" content="Bouquilibre">
<meta property="og:title" content="{e(titre)}"><meta property="og:description" content="{e(description)}">
<meta property="og:url" content="{e(url)}"><meta property="og:image" content="{e(og_image)}">
<meta name="twitter:card" content="summary_large_image">
{f'<meta name="google-site-verification" content="{e(verif)}">' if verif else ''}
<meta name="theme-color" content="#7a3560">
<link rel="icon" href="{r}assets/images/icone.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{r}assets/images/icone-180.png">
<link rel="manifest" href="{r}manifest.webmanifest">
<link rel="preload" href="{r}assets/fonts/manrope.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{r}assets/css/bouquilibre.css">
{ld}
</head>
<body class="{classe}" data-racine="{r}">
<a class="lien-evitement" href="#contenu">Aller au contenu</a>
<header class="entete">
  <a class="marque" href="{r}index.html"><img src="{r}assets/images/icone.svg" alt="" width="40" height="40"><b>Bouqui<span>libre</span></b></a>
  <button class="menu-bouton" aria-expanded="false" aria-controls="menu">Menu</button>
  <nav id="menu" class="navigation" aria-label="Menu principal">{liens}</nav>
</header>
<main id="contenu" class="principal">
{corps}
</main>
<footer class="pied">
  <div class="pied-grille">
    <div><p class="pied-marque">Bouqui<span>libre</span></p>
    <p>Des livres en français, libres de droits, gratuits et légaux.</p></div>
    <div><p class="pied-titre">Explorer</p><a href="{r}genres.html">Genres</a><a href="{r}auteurs.html">Auteurs</a><a href="{r}recherche.html">Chercher un livre</a></div>
    <div><p class="pied-titre">Le projet</p><a href="{r}a-propos.html">À propos et méthode</a><a href="{r}a-propos.html#droits">Domaine public</a><a href="{r}a-propos.html#mentions">Mentions légales</a></div>
  </div>
  <p class="pied-note">Textes issus du Projet Gutenberg, vérifiés selon la règle française des 70 ans. Site créé par Julie Potier.</p>
</footer>
<script src="{r}assets/js/bouquilibre.js" defer></script>
{analytics()}
</body>
</html>
"""


def carte_livre(l: dict, r: str, lisible: bool = False) -> str:
    auteur = ", ".join(l["auteurs"]) or "Anonyme"
    teinte = l["id"] % 6
    return f"""<article class="carte-livre" data-pop="{l['populaire']}" data-titre="{e(slug(l['titre'], 40))}" data-auteur="{e(slug(l['auteurs'][0].split(' ')[-1] if l['auteurs'] else 'zz', 30))}"{' data-lisible' if lisible else ''}>
  <a href="{r}livre/{l['slug']}.html" class="carte-lien">
    <div class="couverture teinte-{teinte}" data-titre="{e(l['titre_court'])}" data-auteur="{e(auteur)}">
      <img src="{e(l['couverture'])}" alt="" loading="lazy" decoding="async" onerror="this.remove()">
    </div>
    <h3>{e(l['titre_court'])}</h3>
    <p class="carte-auteur">{e(auteur)}</p>
  </a>
  <a class="etiquette" href="{r}genre/{GENRES[l['genre']]['slug']}/{slug(l['sous_genre'])}.html">{e(l['sous_genre'])}</a>
</article>"""


def fil(r: str, *etapes: tuple[str, str | None]) -> str:
    items = [f'<a href="{r}index.html">Accueil</a>']
    for nom, lien in etapes:
        items.append(f'<a href="{r}{lien}">{e(nom)}</a>' if lien else f'<span aria-current="page">{e(nom)}</span>')
    return '<nav class="fil" aria-label="Fil d’Ariane">' + " / ".join(items) + "</nav>"


def fil_jsonld(*etapes: tuple[str, str]) -> dict:
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": SITE_URL + u} for i, (n, u) in enumerate(etapes)]}


# ------------------------------------------------------------------- écriture
class Site:
    def __init__(self, sortie: Path):
        self.sortie = sortie
        self.urls: list[str] = []

    def ecrire(self, chemin: str, contenu: str, sitemap: bool = True):
        f = self.sortie / chemin
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(contenu, encoding="utf-8")
        if sitemap and chemin.endswith(".html"):
            self.urls.append(SITE_URL + ("" if chemin == "index.html" else chemin))


def construire(livres: list[dict], rejets: dict, textes: dict[int, str], sortie: Path):
    if sortie.exists():
        shutil.rmtree(sortie)
    shutil.copytree(ROOT / "assets", sortie / "assets")
    for f in ("manifest.webmanifest", "sw.js", "404.html"):
        if (ROOT / f).exists():
            shutil.copy(ROOT / f, sortie / f)
    (sortie / ".nojekyll").write_text("")
    site = Site(sortie)

    livres.sort(key=lambda l: (-l["populaire"], l["titre"]))
    par_genre: dict[str, dict[str, list]] = {g: {} for g in GENRES}
    for l in livres:
        par_genre[l["genre"]].setdefault(l["sous_genre"], []).append(l)
    par_auteur: dict[str, list] = {}
    for l in livres:
        for a in l["auteurs"]:
            par_auteur.setdefault(a, []).append(l)
    auteur_slug = {a: slug(a) for a in par_auteur}
    infos_auteur = {}
    for l in livres:
        for ai in l["auteurs_infos"]:
            infos_auteur.setdefault(ai["nom"], ai)
    lisibles = {l["id"] for l in livres if l["id"] in textes}

    # ---------- pages livres
    for l in livres:
        r = "../"
        g = GENRES[l["genre"]]
        sg_slug = slug(l["sous_genre"])
        auteurs_html = ", ".join(
            f'<a href="{r}auteur/{auteur_slug[a]}.html">{e(a)}</a>' for a in l["auteurs"]) or "Anonyme"
        infos = []
        for ai in l["auteurs_infos"]:
            dates = "–".join(str(x) for x in (ai["naissance"], ai["mort"]) if x)
            if dates:
                infos.append(f"{e(ai['nom'])} ({dates})")
        voisins = [x for x in par_genre[l["genre"]][l["sous_genre"]] if x["id"] != l["id"]][:6]
        lire = ""
        if l["id"] in lisibles:
            lire = f'<a class="bouton bouton-plein" href="{r}lire/{l["slug"]}.html" data-evenement="lire-{l["id"]}">Lire en ligne ici</a>'
        else:
            lire = f'<a class="bouton bouton-plein" href="{e(l["formats"]["html"])}" rel="noopener" data-evenement="lire-{l["id"]}">Lire en ligne</a>'
        trad = f'<li><strong>Traduction</strong> {e(", ".join(l["traducteurs"]))}</li>' if l["traducteurs"] else ""
        desc_auteur = ", ".join(l["auteurs"]) or "auteur anonyme"
        description = (f"Lire et télécharger gratuitement « {l['titre_court']} » de {desc_auteur} : "
                       f"{l['sous_genre'].lower()}, livre libre de droits en EPUB, Kindle ou texte.")
        jsonld = [
            {"@context": "https://schema.org", "@type": "Book", "name": l["titre"],
             "author": [{"@type": "Person", "name": a} for a in l["auteurs"]],
             "inLanguage": "fr", "genre": [g["nom"], l["sous_genre"]], "isAccessibleForFree": True,
             "license": "https://creativecommons.org/publicdomain/mark/1.0/",
             "image": l["couverture"], "url": SITE_URL + f"livre/{l['slug']}.html", "sameAs": l["source"],
             "workExample": [{"@type": "Book", "bookFormat": "https://schema.org/EBook",
                              "encodingFormat": "application/epub+zip", "url": l["formats"]["epub"]}]},
            fil_jsonld(("Accueil", ""), ("Genres", "genres.html"), (g["nom"], f"genre/{g['slug']}.html"),
                       (l["titre_court"], f"livre/{l['slug']}.html")),
        ]
        corps = f"""{fil(r, ("Genres", "genres.html"), (g['nom'], f"genre/{g['slug']}.html"), (l['sous_genre'], f"genre/{g['slug']}/{sg_slug}.html"), (l['titre_court'], None))}
<section class="fiche">
  <div class="fiche-couverture couverture teinte-{l['id'] % 6}" data-titre="{e(l['titre_court'])}" data-auteur="{e(desc_auteur)}">
    <img src="{e(l['couverture'])}" alt="Couverture de {e(l['titre_court'])}" decoding="async" onerror="this.remove()">
  </div>
  <div class="fiche-texte">
    <p class="surtitre">{e(g['nom'])} · {e(l['sous_genre'])}</p>
    <h1>{e(l['titre'])}</h1>
    <p class="fiche-auteur">{auteurs_html}</p>
    <div class="actions">
      {lire}
      <a class="bouton" href="{e(l['formats']['epub'])}" rel="noopener" data-evenement="telecharger-epub-{l['id']}">Télécharger EPUB</a>
      <a class="bouton" href="{e(l['formats']['kindle'])}" rel="noopener" data-evenement="telecharger-kindle-{l['id']}">Kindle</a>
      <a class="bouton" href="{e(l['formats']['texte'])}" rel="noopener" data-evenement="telecharger-texte-{l['id']}">Texte</a>
      {f'<a class="bouton" href="{r}lire/{l["slug"]}.html#pdf" data-evenement="telecharger-pdf-{l["id"]}">PDF</a>' if l["id"] in lisibles else ''}
      <button class="bouton bouton-favori" data-favori="{l['id']}" data-titre="{e(l['titre_court'])}" data-lien="livre/{l['slug']}.html">♡ À lire plus tard</button>
    </div>
    <ul class="fiche-infos">
      <li><strong>Genre</strong> <a href="{r}genre/{g['slug']}.html">{e(g['nom'])}</a> › <a href="{r}genre/{g['slug']}/{sg_slug}.html">{e(l['sous_genre'])}</a></li>
      {f'<li><strong>Auteur</strong> {"; ".join(infos)}</li>' if infos else ''}
      {trad}
      <li><strong>Droits</strong> <span class="pastille-libre">Domaine public en France</span> auteur{'s' if len(l['auteurs']) > 1 else ''} mort{'s' if len(l['auteurs']) > 1 else ''} depuis plus de 70 ans</li>
      <li><strong>Source</strong> <a href="{e(l['source'])}" rel="noopener">Projet Gutenberg n°{l['id']}</a></li>
    </ul>
  </div>
</section>
{"<section class='rayon'><h2 class='titre-rayon'>Dans le même rayon</h2><div class='grille-livres'>" + "".join(carte_livre(v, r) for v in voisins) + "</div></section>" if voisins else ""}
"""
        site.ecrire(f"livre/{l['slug']}.html",
                    page(f"livre/{l['slug']}.html", f"{l['titre_court']} – {desc_auteur} | Lire gratuitement · Bouquilibre",
                         description, corps, jsonld=jsonld, classe="page-livre", image=l["couverture"]))

    # ---------- liseuse
    for l in livres:
        if l["id"] not in lisibles:
            continue
        r = "../"
        contenu, toc = texte_en_html(textes[l["id"]])
        toc_html = "".join(f'<li><a href="#{a}">{e(t)}</a></li>' for a, t in toc[:200])
        corps = f"""<div class="liseuse" data-livre="{l['id']}">
  <div class="liseuse-barre">
    <a href="{r}livre/{l['slug']}.html" class="liseuse-retour">‹ Fiche du livre</a>
    <p class="liseuse-titre">{e(l['titre_court'])}</p>
    <div class="liseuse-outils">
      {"<details class='liseuse-toc'><summary>Sommaire</summary><ol>" + toc_html + "</ol></details>" if toc_html else ""}
      <button data-taille="-1" aria-label="Réduire le texte">A−</button>
      <button data-taille="1" aria-label="Agrandir le texte">A+</button>
      <button data-theme-liseuse aria-label="Changer le fond">Fond</button>
      <button data-imprimer aria-label="Enregistrer en PDF ou imprimer">PDF</button>
    </div>
    <div class="liseuse-progression"><span></span></div>
  </div>
  <article class="liseuse-texte" lang="fr">
    <header><p class="surtitre">{e(", ".join(l['auteurs']))}</p><h1>{e(l['titre'])}</h1></header>
    {contenu}
    <p class="liseuse-fin">Fin. <a href="{r}livre/{l['slug']}.html">Retour à la fiche</a> · Texte issu du <a href="{e(l['source'])}" rel="noopener">Projet Gutenberg</a>.</p>
  </article>
</div>"""
        site.ecrire(f"lire/{l['slug']}.html",
                    page(f"lire/{l['slug']}.html", f"Lire {l['titre_court']} en ligne – {', '.join(l['auteurs'])} | Bouquilibre",
                         f"Texte intégral de « {l['titre_court']} » à lire gratuitement en ligne, avec sommaire, taille du texte réglable et reprise automatique.",
                         corps, classe="page-liseuse"))

    # ---------- genres et sous-genres
    def carte_sous_genre(g: dict, sg: str, nb: int, r: str, i: int) -> str:
        image, icone, accroche = SOUS_GENRES[sg]
        return f"""<a class="carte-genre carte-sous-genre incl-{i % 3}" href="{r}genre/{g['slug']}/{slug(sg)}.html">
  <span class="compteur">{nb} livre{"s" if nb > 1 else ""}</span>
  <img class="carte-genre-photo" src="{r}assets/images/genres/{image}" alt="" loading="lazy">
  <img class="carte-genre-icone" src="{r}assets/images/icones/{icone}" alt="">
  <span class="carte-genre-nom">{e(sg)}</span>
  <span class="carte-genre-sous">{e(accroche)}</span>
</a>"""

    cartes_genres = []
    for gid, g in GENRES.items():
        sous = par_genre[gid]
        total = sum(len(v) for v in sous.values())
        if not total:
            continue
        r = "../"
        presents = [sg for sg in g["sous_genres"] if sous.get(sg)]
        for sg in presents:
            lst = sous[sg]
            image, icone, accroche = SOUS_GENRES[sg]
            r2 = "../../"
            voisins = "".join(
                f'<a class="voisin{" actif" if v == sg else ""}" href="{r2}genre/{g["slug"]}/{slug(v)}.html"'
                f'{" aria-current=page" if v == sg else ""}><img src="{r2}assets/images/genres/{SOUS_GENRES[v][0]}" alt="" loading="lazy">'
                f'<span>{e(v)}</span><b>{len(sous[v])}</b></a>' for v in presents)
            nb_lisibles = sum(1 for x in lst if x["id"] in lisibles)
            corps_sg = f"""{fil(r2, ("Genres", "genres.html"), (g['nom'], f"genre/{g['slug']}.html"), (sg, None))}
<header class="tete-sous-genre">
  <div class="tete-texte">
    <p class="surtitre">{e(g['nom'])}</p>
    <h1>{e(sg)}</h1>
    <p class="accroche">{e(accroche)}</p>
    <p class="tete-compte"><b>{len(lst)}</b> livre{'s' if len(lst) > 1 else ''} libre{'s' if len(lst) > 1 else ''} de droits{f" · <b>{nb_lisibles}</b> à lire ici" if nb_lisibles else ""}</p>
  </div>
  <div class="tete-collage" aria-hidden="true">
    <img class="tete-photo" src="{r2}assets/images/genres/{image}" alt="">
    <img class="tete-pastille" src="{r2}assets/images/icones/{icone}" alt="">
  </div>
</header>
<nav class="voisins" aria-label="Autres rayons de {e(g['nom'])}">{voisins}</nav>
<div class="outils-rayon">
  <input type="search" placeholder="Chercher dans ce rayon…" aria-label="Chercher dans ce rayon" data-filtre-grille>
  <select data-tri aria-label="Trier"><option value="pop">Les plus lus</option><option value="titre">Titre A → Z</option><option value="auteur">Auteur A → Z</option></select>
  {'<label class="case"><input type="checkbox" data-lisible> À lire ici</label>' if nb_lisibles else ''}
</div>
<p class="resultat-nb" data-compte aria-live="polite"></p>
<div class="grille-livres" data-grille data-par-page="48">{"".join(carte_livre(x, r2, x["id"] in lisibles) for x in lst)}</div>
<div class="plus"><button class="bouton bouton-plein" data-plus hidden>Afficher plus de livres</button></div>"""
            site.ecrire(f"genre/{g['slug']}/{slug(sg)}.html",
                        page(f"genre/{g['slug']}/{slug(sg)}.html", f"{sg} : livres gratuits et libres de droits | Bouquilibre",
                             f"{len(lst)} livres « {sg.lower()} » en français à lire et télécharger gratuitement et légalement : classiques du domaine public.",
                             corps_sg, actif="genres.html", classe="page-sous-genre",
                             jsonld=fil_jsonld(("Accueil", ""), ("Genres", "genres.html"), (g["nom"], f"genre/{g['slug']}.html"), (sg, f"genre/{g['slug']}/{slug(sg)}.html"))))
        tous = sorted((x for sg in presents for x in sous[sg]), key=lambda x: -x["populaire"])
        corps = f"""{fil(r, ("Genres", "genres.html"), (g['nom'], None))}
<header class="tete-genre">
  <div><h1>{e(g['nom'])}</h1><p class="accroche">{e(g['accroche'])}</p></div>
  <img class="tete-sticker" src="{r}assets/images/icones/{g['icone']}" alt="" width="120" height="120">
</header>
<h2 class="titre-rayon">Choisis ton rayon</h2>
<div class="grille-genres">{"".join(carte_sous_genre(g, sg, len(sous[sg]), r, i) for i, sg in enumerate(presents))}</div>
<section class="rayon"><h2 class="titre-rayon">Les plus lus en {e(g['nom'].lower())}</h2>
<div class="grille-livres">{"".join(carte_livre(x, r) for x in tous[:12])}</div></section>"""
        site.ecrire(f"genre/{g['slug']}.html",
                    page(f"genre/{g['slug']}.html", f"{g['nom']} : {total} livres gratuits et libres de droits | Bouquilibre",
                         f"{g['description']} {total} livres en français à lire en ligne ou télécharger gratuitement.",
                         corps, actif="genres.html", jsonld=fil_jsonld(("Accueil", ""), ("Genres", "genres.html"), (g["nom"], f"genre/{g['slug']}.html"))))
        cartes_genres.append((g, total, len(presents)))

    def grille_genres(r: str) -> str:
        return '<div class="grille-genres">' + "".join(f"""<a class="carte-genre incl-{i % 3}" href="{r}genre/{g['slug']}.html">
  <span class="compteur">{total} livre{"s" if total > 1 else ""}</span>
  <img class="carte-genre-photo" src="{r}assets/images/genres/{g['image']}" alt="" loading="lazy">
  <img class="carte-genre-icone" src="{r}assets/images/icones/{g['icone']}" alt="">
  <span class="carte-genre-nom">{e(g['nom'])}</span>
  <span class="carte-genre-sous">{nb} sous-genres</span>
</a>""" for i, (g, total, nb) in enumerate(cartes_genres)) + "</div>"

    site.ecrire("genres.html", page("genres.html", "Tous les genres littéraires – livres libres de droits | Bouquilibre",
                                    "Romans, policiers, poésie, théâtre, contes, histoire, philosophie : parcours les livres libres de droits par genre et sous-genre.",
                                    f"""{fil("", ("Genres", None))}
<header class="tete-genre"><div><h1>Les genres</h1><p class="accroche">Chaque livre a son rayon.</p></div>
<img class="tete-sticker" src="assets/images/stickers/pile.webp" alt="" width="140" height="140"></header>
{grille_genres("")}""", actif="genres.html"))

    # ---------- auteurs
    auteurs_tries = sorted(par_auteur, key=lambda a: (-len(par_auteur[a]), a))
    for a in auteurs_tries:
        r = "../"
        lst = par_auteur[a]
        info = infos_auteur.get(a, {})
        dates = " – ".join(str(x) for x in (info.get("naissance"), info.get("mort")) if x)
        genres_a = sorted({GENRES[x["genre"]]["nom"] for x in lst})
        corps = f"""{fil(r, ("Auteurs", "auteurs.html"), (a, None))}
<header class="tete-genre petite"><div><p class="surtitre">Auteur{(' · ' + dates) if dates else ''}</p><h1>{e(a)}</h1>
<p class="accroche">{len(lst)} livre{'s' if len(lst) > 1 else ''} libre{'s' if len(lst) > 1 else ''} de droits · {e(', '.join(genres_a))}</p></div></header>
<div class="grille-livres">{"".join(carte_livre(x, r) for x in lst)}</div>"""
        site.ecrire(f"auteur/{auteur_slug[a]}.html",
                    page(f"auteur/{auteur_slug[a]}.html", f"{a} : livres gratuits à lire et télécharger | Bouquilibre",
                         f"Tous les livres de {a} libres de droits sur Bouquilibre : {len(lst)} œuvre{'s' if len(lst) > 1 else ''} à lire en ligne ou télécharger gratuitement.",
                         corps, actif="auteurs.html",
                         jsonld={"@context": "https://schema.org", "@type": "Person", "name": a,
                                 **({"birthDate": str(info["naissance"])} if info.get("naissance") else {}),
                                 **({"deathDate": str(info["mort"])} if info.get("mort") else {})}))
    lettres: dict[str, list] = {}
    for a in sorted(par_auteur, key=lambda x: slug(x.split(" ")[-1])):
        lettres.setdefault(slug(a.split(" ")[-1])[:1].upper() or "#", []).append(a)
    corps = f"""{fil("", ("Auteurs", None))}
<header class="tete-genre"><div><h1>Les auteurs</h1><p class="accroche">{len(par_auteur)} plumes du domaine public.</p></div>
<img class="tete-sticker" src="assets/images/icones/crayon.svg" alt="" width="120" height="120"></header>
<h2 class="titre-rayon">Les plus lus</h2>
<div class="puces">{"".join(f'<a class="puce" href="auteur/{auteur_slug[a]}.html">{e(a)} <b>{len(par_auteur[a])}</b></a>' for a in sorted(par_auteur, key=lambda a: -sum(x["populaire"] for x in par_auteur[a]))[:30])}</div>
<nav class="alphabet">{"".join(f'<a href="#l-{k}">{k}</a>' for k in lettres)}</nav>
{"".join(f'<section class="lettre" id="l-{k}"><h2>{k}</h2><ul>' + "".join(f'<li><a href="auteur/{auteur_slug[a]}.html">{e(a)}</a> <span>{len(par_auteur[a])}</span></li>' for a in v) + "</ul></section>" for k, v in lettres.items())}"""
    site.ecrire("auteurs.html", page("auteurs.html", "Auteurs du domaine public de A à Z | Bouquilibre",
                                     f"{len(par_auteur)} auteurs classiques dont les livres sont libres de droits : Hugo, Zola, Maupassant, Verne… à lire gratuitement.",
                                     corps, actif="auteurs.html"))

    # ---------- recherche (index léger côté navigateur)
    index = [[l["id"], l["titre_court"], ", ".join(l["auteurs"]), l["genre"], l["sous_genre"], l["slug"],
              1 if l["id"] in lisibles else 0] for l in livres]
    site.ecrire("data/index-recherche.json", json.dumps(index, ensure_ascii=False, separators=(",", ":")), sitemap=False)
    options_genres = "".join(f'<option value="{gid}">{e(g["nom"])}</option>' for gid, g in GENRES.items() if any(par_genre[gid].values()))
    site.ecrire("recherche.html", page("recherche.html", "Chercher un livre libre de droits | Bouquilibre",
                                       "Moteur de recherche de livres gratuits et légaux en français : titre, auteur, genre.",
                                       f"""{fil("", ("Chercher un livre", None))}
<header class="tete-genre petite"><div><h1>Chercher un livre</h1><p class="accroche">Titre, auteur, genre… parmi {len(livres)} livres.</p></div></header>
<form class="recherche" role="search" onsubmit="return false">
  <input type="search" id="q" placeholder="Ex. Hugo, Le Tour du monde, poésie…" aria-label="Rechercher" autofocus>
  <select id="g" aria-label="Genre"><option value="">Tous les genres</option>{options_genres}</select>
  <label class="case"><input type="checkbox" id="lisible"> Lisible sur le site</label>
</form>
<p class="resultat-nb" id="nb" aria-live="polite"></p>
<div class="grille-livres" id="resultats"></div>""", actif="recherche.html", classe="page-recherche"))

    # ---------- favoris
    site.ecrire("mes-livres.html", page("mes-livres.html", "Mes livres à lire | Bouquilibre",
                                        "Ta liste de livres à lire plus tard et tes lectures en cours sur Bouquilibre.",
                                        f"""{fil("", ("Mes livres", None))}
<header class="tete-genre petite"><div><h1>Mes livres</h1><p class="accroche">Enregistrés sur cet appareil, sans compte.</p></div></header>
<h2 class="titre-rayon">Lectures en cours</h2><div class="liste-perso" id="en-cours"><p class="vide">Aucune lecture commencée.</p></div>
<h2 class="titre-rayon">À lire plus tard</h2><div class="liste-perso" id="favoris"><p class="vide">Touche « ♡ À lire plus tard » sur une fiche de livre.</p></div>""",
                                        classe="page-mes-livres"), sitemap=False)

    # ---------- à propos
    total_rejets = sum(rejets.values())
    lignes_rejets = "".join(f"<li>{e(k)} : {v}</li>" for k, v in sorted(rejets.items(), key=lambda x: -x[1]))
    site.ecrire("a-propos.html", page("a-propos.html", "À propos de Bouquilibre : méthode et domaine public",
                                      "Comment Bouquilibre sélectionne des livres réellement libres de droits en France, et d’où viennent les textes.",
                                      f"""{fil("", ("À propos", None))}
<header class="tete-genre petite"><div><h1>À propos</h1><p class="accroche">Une bibliothèque libre, légale et vérifiée.</p></div></header>
<div class="prose">
<h2>Le projet</h2>
<p>Bouquilibre est la petite sœur de <a href="https://potierbiblio-com.github.io/Bouquinote/">Bouquinote</a>. Le principe : ne proposer que des livres que chacun peut lire, copier et partager librement, classés par genre et sous-genre pour donner envie de découvrir les classiques.</p>
<h2 id="droits">Comment les livres sont vérifiés</h2>
<p>En France, une œuvre entre dans le domaine public le 1<sup>er</sup> janvier qui suit le 70<sup>e</sup> anniversaire de la mort de son auteur. Une traduction a ses propres droits : le traducteur doit lui aussi être mort depuis plus de 70 ans.</p>
<p>À chaque mise à jour, le catalogue en français du Projet Gutenberg est relu automatiquement. Un livre n’est gardé que si <strong>tous ses auteurs, traducteurs et illustrateurs sont morts en {ANNEE_MORT_MAX} ou avant</strong>. Si une date de décès manque, le livre n’est gardé que si l’auteur est né avant 1850.</p>
<div class="chiffres">
  <div><b>{len(livres)}</b><span>livres retenus</span></div>
  <div><b>{total_rejets}</b><span>livres écartés par prudence</span></div>
  <div><b>{len(par_auteur)}</b><span>auteurs</span></div>
  <div><b>{len(lisibles)}</b><span>lisibles sur le site</span></div>
</div>
{f"<p>Motifs d’exclusion lors de la dernière mise à jour :</p><ul>{lignes_rejets}</ul>" if lignes_rejets else ""}
<h2>Comment les livres sont classés</h2>
<p>Chaque livre reçoit un genre et un sous-genre à partir de ses mots-clés de bibliothèque (vedettes matière) et de son titre. Les règles sont publiques dans le code du site.</p>
<h2>Sources</h2>
<p>Les textes et fichiers EPUB et Kindle viennent du <a href="https://www.gutenberg.org/">Projet Gutenberg</a>, que nous remercions. Mise à jour du catalogue : {dt.date.today().strftime('%d/%m/%Y')}.</p>
<h2 id="mentions">Mentions légales</h2>
<p>Site personnel et non commercial réalisé par Julie Potier, hébergé par GitHub Pages (GitHub Inc.). Aucun compte n’est demandé ; tes favoris restent sur ton appareil. La mesure d’audience, si elle est active, utilise GoatCounter, sans cookie ni donnée personnelle.</p>
<p>Un livre te semble mal classé ou encore protégé ? Signale-le sur la page GitHub du projet.</p>
</div>""", actif="a-propos.html"))

    # ---------- accueil
    populaires = livres[:12]
    lisibles_pop = [l for l in livres if l["id"] in lisibles][:8]
    stickers = [("stickers/bn-assise-livres.webp"), ("stickers/bn-adossee-livre.webp")]
    corps = f"""<header class="banniere">
  <div class="banniere-fond" aria-hidden="true"><img src="assets/images/{stickers[0]}" alt=""><img src="assets/images/{stickers[1]}" alt=""></div>
  <div class="banniere-carte">
    <p class="banniere-label">Bibliothèque libre &amp; gratuite</p>
    <h1 class="titre-marque">Bouqui<span>libre</span></h1>
    <p class="banniere-texte">{len(livres)} livres en français, <mark>libres de droits</mark>, à lire ici ou à télécharger.</p>
    <form class="banniere-recherche" action="recherche.html" role="search"><input type="search" name="q" placeholder="Un titre, un auteur…" aria-label="Chercher un livre"><button class="bouton bouton-plein">Chercher</button></form>
    <a class="bouton" href="genres.html">Parcourir les genres</a>
  </div>
</header>
<section class="chiffres chiffres-accueil">
  <div><b>{len(livres)}</b><span>livres</span></div><div><b>{len(par_auteur)}</b><span>auteurs</span></div>
  <div><b>{sum(1 for g in par_genre.values() for s in g if g[s])}</b><span>sous-genres</span></div><div><b>0 €</b><span>et 100 % légal</span></div>
</section>
<section class="rayon"><div class="rayon-tete"><h2 class="titre-rayon">Les genres</h2><a class="voir-tout" href="genres.html">Tous les genres ›</a></div>{grille_genres("")}</section>
{"<section class='rayon'><div class='rayon-tete'><h2 class='titre-rayon'>À lire tout de suite, ici</h2><a class='voir-tout' href='recherche.html'>Chercher ›</a></div><div class='grille-livres'>" + "".join(carte_livre(l, "") for l in lisibles_pop) + "</div></section>" if lisibles_pop else ""}
<section class="rayon"><div class="rayon-tete"><h2 class="titre-rayon">Les plus lus</h2></div><div class="grille-livres">{"".join(carte_livre(l, "") for l in populaires)}</div></section>
<section class="rayon" id="hasard-bloc"><div class="rayon-tete"><h2 class="titre-rayon">Un livre au hasard</h2><button class="bouton" id="hasard">Tirer un autre livre</button></div><div class="grille-livres" id="hasard-grille"></div></section>
<section class="encart"><h2>Pourquoi « libre » ?</h2><p>Tous les livres d’ici sont dans le domaine public en France : leurs auteurs sont morts depuis plus de 70 ans. Tu peux les lire, les copier, les imprimer et les partager sans rien payer, en toute légalité. <a href="a-propos.html#droits">Voir comment c’est vérifié</a>.</p></section>"""
    site.ecrire("index.html", page("index.html", "Bouquilibre – Livres gratuits et libres de droits en français",
                                   f"{len(livres)} livres en français libres de droits à lire en ligne ou télécharger gratuitement et légalement : romans, policiers, poésie, théâtre, contes, classés par genre.",
                                   corps, actif="index.html", classe="page-accueil",
                                   jsonld={"@context": "https://schema.org", "@type": "WebSite", "name": "Bouquilibre",
                                           "url": SITE_URL, "inLanguage": "fr",
                                           "potentialAction": {"@type": "SearchAction",
                                                               "target": SITE_URL + "recherche.html?q={search_term_string}",
                                                               "query-input": "required name=search_term_string"}}))

    # ---------- sitemap + robots
    aujourd_hui = dt.date.today().isoformat()
    urls = "".join(f"<url><loc>{e(u)}</loc><lastmod>{aujourd_hui}</lastmod></url>" for u in site.urls)
    (sortie / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n',
        encoding="utf-8")
    (sortie / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n", encoding="utf-8")
    stats = {"livres": len(livres), "auteurs": len(par_auteur), "lisibles": len(lisibles), "ecartes": total_rejets,
             "genres": {GENRES[g]["nom"]: sum(len(v) for v in par_genre[g].values()) for g in GENRES},
             "date": aujourd_hui}
    (sortie / "data" / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    return stats, len(site.urls)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", help="catalogue JSON local (format Gutendex) pour tester sans réseau")
    ap.add_argument("--textes", help="dossier local de textes <id>.txt (tests)")
    ap.add_argument("--offline", action="store_true", help="ne télécharge aucun texte")
    ap.add_argument("--sortie", default=str(ROOT / "_site"))
    ap.add_argument("--nb-lisibles", type=int, default=CONFIG.get("nb_livres_lisibles", 300))
    a = ap.parse_args()

    print("1/4 Catalogue…", flush=True)
    if a.fixture:
        brut = json.loads(Path(a.fixture).read_text(encoding="utf-8"))
    else:
        try:
            brut = depuis_csv()
            scores = popularite()
            print(f"  {len(scores)} livres classés par popularité", flush=True)
            for b in brut:
                b["download_count"] = scores.get(b["id"], 0)
        except Exception as exc:
            print(f"  CSV indisponible ({exc}), repli sur Gutendex", flush=True)
            brut = depuis_gutendex()
    livres, rejets = normaliser(brut)
    print(f"  {len(livres)} livres retenus, {sum(rejets.values())} écartés", flush=True)

    print("2/4 Textes pour la liseuse…", flush=True)
    textes: dict[int, str] = {}
    cache = ROOT / ".cache-textes"
    candidats = sorted(livres, key=lambda l: -l["populaire"])[: a.nb_lisibles]
    for l in candidats:
        if a.textes:
            f = Path(a.textes) / f"{l['id']}.txt"
            if f.exists():
                textes[l["id"]] = nettoyer_texte(f.read_text(encoding="utf-8"))
            continue
        if a.offline:
            break
        f = cache / f"{l['id']}.txt"
        try:
            if not f.exists():
                cache.mkdir(exist_ok=True)
                f.write_bytes(telecharger(f"https://www.gutenberg.org/cache/epub/{l['id']}/pg{l['id']}.txt", essais=2))
                time.sleep(0.5)
            t = nettoyer_texte(f.read_text(encoding="utf-8", errors="replace"))
            if len(t) > 500:
                textes[l["id"]] = t
        except Exception as exc:
            print(f"  texte {l['id']} ignoré : {exc}", flush=True)
    print(f"  {len(textes)} textes prêts", flush=True)

    print("3/4 Pages…", flush=True)
    stats, nb_pages = construire(livres, rejets, textes, Path(a.sortie))
    print(f"4/4 Terminé : {nb_pages} pages, {stats}", flush=True)


if __name__ == "__main__":
    main()
