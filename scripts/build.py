#!/usr/bin/env python3
"""Génère le site statique Bouquilibre.

Bouquilibre recense des livres en français, libres de droits en France, issus
du catalogue du Projet Gutenberg. Le script :
  1. télécharge le catalogue (API Gutendex, sinon le CSV officiel de Gutenberg) ;
  2. garde uniquement les œuvres dont tous les auteurs et traducteurs sont morts
     depuis plus de 70 ans (règle française du domaine public) ;
  3. classe chaque livre dans un genre et un sous-genre ;
  4. écrit une page par livre, par genre, par sous-genre et par auteur, plus une
     liseuse pour les livres avec un texte disponible, un moteur de recherche, un sitemap.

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
import os
import re
import shutil
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from urllib.error import HTTPError
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from posixpath import dirname, join, normpath
from urllib.parse import unquote
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from genres import GENRES, SCENES, SOUS_GENRES, classer  # noqa: E402

CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
SITE_URL = CONFIG["site_url"].rstrip("/") + "/"
DEPOT = CONFIG.get("depot", "POTIERbiblio-com/BouquiLibre")
NB_PUBLICATIONS_PDF = 5   # les PDF qui ne tiennent pas sur le site vont dans 5 « releases » GitHub (1 000 fichiers maximum chacune)


def etiquette_pdf(bid: int) -> str:
    return f"pdf-{bid % NB_PUBLICATIONS_PDF}"


def pdf_publies() -> set[str] | None:
    """Noms « étiquette/fichier.pdf » déjà envoyés dans les releases GitHub (None si l'API ne répond pas)."""
    jeton = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    entetes = {"Accept": "application/vnd.github+json"} | ({"Authorization": f"Bearer {jeton}"} if jeton else {})
    api = f"https://api.github.com/repos/{DEPOT}/releases"
    try:
        noms = set()
        for rel in json.loads(telecharger(f"{api}?per_page=100", essais=2, entetes=entetes)):
            if not rel["tag_name"].startswith("pdf-"):
                continue
            for page in range(1, 20):
                lot = json.loads(telecharger(f"{api}/{rel['id']}/assets?per_page=100&page={page}", essais=2, entetes=entetes))
                noms |= {f"{rel['tag_name']}/{x['name']}" for x in lot if x.get("state") == "uploaded"}
                if len(lot) < 100:
                    break
        return noms
    except (RuntimeError, ValueError, KeyError) as exc:
        print(f"  liste des PDF publiés indisponible : {exc}", flush=True)
        return None


def url_pdf(l: dict, r: str, absolue: bool = False) -> str:
    """Le PDF est sur le site s'il tient dans le budget, sinon dans une release GitHub (téléchargement seulement)."""
    if l["id"] in CTX.get("pdf_locaux", ()):
        return (SITE_URL if absolue else r) + f"pdf/{l['slug']}.pdf"
    return f"https://github.com/{DEPOT}/releases/download/{etiquette_pdf(l['id'])}/{l['slug']}.pdf"
ANNEE = dt.date.today().year
# En France, une œuvre entre dans le domaine public le 1er janvier qui suit
# les 70 ans après la mort de l'auteur. En 2026 : auteurs morts en 1955 ou avant.
ANNEE_MORT_MAX = ANNEE - 71
UA = {"User-Agent": "Bouquilibre/1.0 (+%s)" % SITE_URL}
MIROIR_GUTENBERG = "https://gutenberg.pglaf.org/cache/epub"
NB_CLASSIQUES = 300
TAILLE_TEXTE_COMPLEMENTAIRE = 600 * 1024


# ---------------------------------------------------------------- utilitaires
def slug(texte: str, maxi: int = 70) -> str:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()
    return t[:maxi].rstrip("-") or "livre"


def e(t) -> str:
    return html.escape(str(t if t is not None else ""), quote=True)


def telecharger(url: str, essais: int = 4, delai: float = 2.0, timeout: int = 30,
                entetes: dict | None = None) -> bytes:
    derniere = None
    for i in range(essais):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA | (entetes or {})), timeout=timeout) as r:
                data = r.read()
                if data[:2] == b"\x1f\x8b":
                    data = gzip.decompress(data)
                return data
        except Exception as exc:  # réseau capricieux : on réessaie
            derniere = exc
            if isinstance(exc, HTTPError) and exc.code in {404, 410}:
                break
            if i + 1 < essais:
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
    copie = ROOT / ".cache-textes" / "pg_catalog.csv"
    try:
        brut = telecharger("https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz", essais=5, delai=15)
        copie.parent.mkdir(exist_ok=True)
        copie.write_bytes(brut)
    except RuntimeError as exc:
        if not copie.exists():
            raise
        print(f"  catalogue Gutenberg indisponible ({exc}) : on reprend la dernière copie", flush=True)
        brut = copie.read_bytes()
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
            else:
                autres.append(personne)
        livres.append({
            "id": int(l["Text#"]), "title": l["Title"], "authors": auteurs, "translators": traducteurs,
            "contributors": autres,
            "subjects": [s.strip() for s in l.get("Subjects", "").split(";") if s.strip()],
            "bookshelves": [s.strip() for s in l.get("Bookshelves", "").split(";") if s.strip()],
            "languages": langues, "copyright": False, "download_count": 0, "media_type": "Text",
        })
    return livres


def popularite() -> dict[int, int]:
    """Conserve le dernier classement publié, sans parcourir le site Gutenberg."""
    donnees = telecharger(SITE_URL + "data/index-recherche.json", essais=2)
    return {int(l[0]): int(l[9]) for l in json.loads(donnees) if l[9] > 0}


def priorites_pdf() -> set[int]:
    url, cle = CONFIG.get("supabase_url"), CONFIG.get("supabase_cle")
    if not url or not cle:
        return set()
    donnees = telecharger(f"{url}/rest/v1/bql_priorites_pdf?select=livre_id", essais=2,
                         entetes={"apikey": cle, "Authorization": f"Bearer {cle}"})
    return {int(l["livre_id"]) for l in json.loads(donnees)}


def libre_en_france(livre: dict) -> tuple[bool, str]:
    """Applique le filtre de date aux contributeurs indiqués par le catalogue."""
    personnes = (livre.get("authors") or []) + (livre.get("translators") or []) + (livre.get("contributors") or [])
    if not livre.get("authors"):
        return False, "auteur inconnu"
    for p in personnes:
        mort = p.get("death_year")
        if mort is None:
            return False, f"date de décès inconnue pour {p['name']}"
        if mort > ANNEE_MORT_MAX:
            return False, f"{p['name']} mort en {mort}"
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
            "source_nom": "Projet Gutenberg",
            "source_libelle": f"Projet Gutenberg n°{bid}",
            "annee": None, "pages": None, "qid": None, "frwiki": None, "scan": None,
        })
    return livres, rejets


# ------------------------------------------------------------------- textes
DEBUT = re.compile(r"\*\*\*\s*START OF (THE|THIS) PROJECT GUTENBERG[^\n]*\n", re.I)
FIN = re.compile(r"\*\*\*\s*END OF (THE|THIS) PROJECT GUTENBERG", re.I)
MOTIF_CHAP = re.compile(
    r"^(CHAPITRE|CHAPTER|LIVRE|PARTIE|ACTE|SCÈNE|SCENE|PRÉFACE|PREFACE|INTRODUCTION|ÉPILOGUE|EPILOGUE|PROLOGUE|"
    r"CHANT|CONCLUSION|AVANT-PROPOS|LETTRE|[IVXLC]{1,7}\.?$|\d{1,3}\.?$)", re.I)


def nettoyer_texte(brut: str) -> str:
    m1, m2 = DEBUT.search(brut), FIN.search(brut)
    corps = brut[m1.end() if m1 else 0: m2.start() if m2 else len(brut)]
    corps = corps.replace("\r\n", "\n").strip()
    # export Wikisource : on retire la notice finale
    corps = re.split(r"\n\s*(À propos de cette édition électronique|About this digital edition)", corps)[0].strip()
    return corps


class TexteHTML(HTMLParser):
    BLOCS = {"div", "p", "section", "blockquote", "li", "h1", "h2", "h3", "h4", "h5", "h6"}
    IGNORER = {"head", "script", "style", "svg", "nav"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.morceaux = []
        self.ignores = []

    def handle_starttag(self, tag, attrs):
        if tag in self.IGNORER:
            self.ignores.append(tag)
        elif not self.ignores:
            if tag in self.BLOCS:
                self.morceaux.append("\n\n")
            elif tag == "br":
                self.morceaux.append("\n")

    def handle_endtag(self, tag):
        if self.ignores and tag == self.ignores[-1]:
            self.ignores.pop()
        elif not self.ignores and tag in self.BLOCS:
            self.morceaux.append("\n\n")

    def handle_data(self, data):
        if not self.ignores:
            self.morceaux.append(re.sub(r"\s+", " ", data))


def texte_epub(donnees: bytes) -> str:
    """Lit le contenu textuel d’un EPUB sans DRM dans l’ordre du livre."""
    with zipfile.ZipFile(io.BytesIO(donnees)) as epub:
        if "META-INF/encryption.xml" in epub.namelist():
            raise ValueError("EPUB chiffré")
        conteneur = ET.fromstring(epub.read("META-INF/container.xml"))
        paquet = conteneur.find(".//{*}rootfile").attrib["full-path"]
        opf = ET.fromstring(epub.read(paquet))
        manifeste = {x.attrib["id"]: x for x in opf.findall("./{*}manifest/{*}item")}
        textes = []
        for reference in opf.findall("./{*}spine/{*}itemref"):
            if reference.get("linear") == "no":
                continue
            entree = manifeste[reference.attrib["idref"]]
            if entree.attrib["media-type"] not in {"application/xhtml+xml", "text/html"}:
                continue
            chemin = normpath(join(dirname(paquet), unquote(entree.attrib["href"].split("#", 1)[0])))
            lecteur = TexteHTML()
            lecteur.feed(epub.read(chemin).decode("utf-8-sig"))
            textes.append("".join(lecteur.morceaux).strip())
    return nettoyer_texte("\n\n".join(textes))


def texte_source(bid: int) -> str:
    miroir = f"{MIROIR_GUTENBERG}/{bid}/pg{bid}"
    try:
        brut = telecharger(miroir + ".txt", essais=2, timeout=15).decode("utf-8-sig")
        texte = nettoyer_texte(brut)
        if DEBUT.search(brut) and FIN.search(brut) and len(texte) > 500:
            return brut
    except (RuntimeError, UnicodeError):
        pass
    return texte_epub(telecharger(miroir + ".epub", essais=2, timeout=15))


def decouper(texte: str) -> list[tuple[str, str]]:
    """Texte brut -> blocs ('h' titre de chapitre, 'p' paragraphe, 'v' vers)."""
    blocs = []
    for bloc in re.split(r"\n\s*\n", texte):
        lignes = [l.strip() for l in bloc.split("\n") if l.strip()]
        if not lignes:
            continue
        txt = " ".join(lignes)
        if len(txt) < 80 and (MOTIF_CHAP.match(txt) or (txt.isupper() and len(txt) > 3 and not txt.startswith("["))):
            # titres sur deux blocs (« CHAPITRE I » puis « UN JUSTE ») : on les fusionne
            if blocs and blocs[-1][0] == "h" and len(blocs[-1][1]) < 40 and not MOTIF_CHAP.match(txt):
                blocs[-1] = ("h", blocs[-1][1] + " · " + txt.capitalize() if txt.isupper() else blocs[-1][1] + " · " + txt)
            else:
                blocs.append(("h", txt))
        elif len(lignes) > 2 and all(len(l) < 60 for l in lignes):
            blocs.append(("v", "\n".join(lignes)))
        else:
            blocs.append(("p", txt))
    return blocs


def sommaire(blocs: list[tuple[str, str]]) -> list[dict]:
    """Chapitres avec leur début (pour la fiche « Chapitre par chapitre »)."""
    chapitres, courant = [], None
    for i, (t, txt) in enumerate(blocs):
        if t == "h":
            courant = {"ancre": f"c{len(chapitres) + 1}", "titre": txt, "debut": "", "mots": 0}
            chapitres.append(courant)
        elif courant is not None:
            courant["mots"] += len(txt.split())
            if len(courant["debut"]) < 260:
                courant["debut"] = (courant["debut"] + " " + txt.replace("\n", " ")).strip()
    for c in chapitres:
        if len(c["debut"]) > 260:
            c["debut"] = c["debut"][:260].rsplit(" ", 1)[0] + "…"
    gardes = [c for c in chapitres if c["mots"] > 30]
    return gardes if len(gardes) >= 2 else chapitres


def blocs_en_html(blocs: list[tuple[str, str]]) -> str:
    sortie, n_chap, n_p = [], 0, 0
    for t, txt in blocs:
        if t == "h":
            n_chap += 1
            sortie.append(f'<h2 id="c{n_chap}">{e(txt)}</h2>')
        elif t == "v":
            n_p += 1
            sortie.append(f'<p class="vers" data-p="{n_p}">' + "<br>".join(e(l) for l in txt.split("\n")) + "</p>")
        else:
            n_p += 1
            sortie.append(f'<p data-p="{n_p}">{e(txt)}</p>')
    return "\n".join(sortie)


def siecle(l: dict) -> int:
    for a in l["auteurs_infos"]:
        if a.get("mort"):
            return (a["mort"] - 1) // 100 + 1
        if a.get("naissance"):
            return (a["naissance"] + 39) // 100 + 1
    return 0


SIECLES = {0: "Époque inconnue", 15: "Moyen Âge", 16: "XVIe siècle", 17: "XVIIe siècle", 18: "XVIIIe siècle",
           19: "XIXe siècle", 20: "XXe siècle"}


def nom_siecle(n: int) -> str:
    if n and n <= 15:
        return SIECLES[15]
    return SIECLES.get(n, SIECLES[0])


# ------------------------------------------------------------------- gabarits
def analytics() -> str:
    code = CONFIG.get("goatcounter")
    if not code:
        return ""
    return (f'<script data-goatcounter="https://{e(code)}.goatcounter.com/count" '
            f'async src="//gc.zgo.at/count.js"></script>')


NAV = [("index.html", "Accueil"), ("genres.html", "Genres"), ("auteurs.html", "Auteurs"), ("questions.html", "Questions"),
       ("recherche.html", "Chercher un livre"), ("critiques.html", "Critiques"),
       ("proposer-un-livre.html", "Proposer un livre"), ("mon-espace.html", "Mon espace")]


def page(chemin: str, titre: str, description: str, corps: str, *, actif: str = "",
         jsonld: dict | list | None = None, classe: str = "", image: str | None = None, indexer: bool = True) -> str:
    profondeur = chemin.count("/")
    r = "../" * profondeur
    url = SITE_URL + ("" if chemin == "index.html" else chemin)
    liens = "".join(
        f'<a href="{r}{h}"{" class=\"active\" aria-current=\"page\"" if actif == h else ""}'
        f'{" data-cta" if h == "recherche.html" else ""}{" data-espace" if h == "mon-espace.html" else ""}>{n}</a>'
        for h, n in NAV)
    verif = CONFIG.get("google_site_verification")
    ld = ('<script type="application/ld+json">' + json.dumps(jsonld, ensure_ascii=False) + "</script>") if jsonld else ""
    og_image = image or SITE_URL + "assets/images/stickers/bn-assise-livres.webp"
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titre)}</title>
<meta name="description" content="{e(description)}">
{'' if indexer else '<meta name="robots" content="noindex">'}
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
<link rel="stylesheet" href="{r}assets/css/bouquilibre.css?v={VERSION}">
{ld}
</head>
<body class="{classe}" data-racine="{r}" data-sb-url="{e(CONFIG.get('supabase_url', ''))}" data-sb-cle="{e(CONFIG.get('supabase_cle', ''))}">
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
    <div><p class="pied-titre">Mon carnet</p><a href="{r}mon-espace.html">Mon espace</a><a href="{r}mon-espace.html#favoris">Mes favoris</a><a href="{r}mon-espace.html#listes">Mes listes</a></div>
    <div><p class="pied-titre">Le projet</p><a href="{r}critiques.html">Critiques</a><a href="{r}proposer-un-livre.html">Proposer un livre</a><a href="{r}a-propos.html">À propos et méthode</a><a href="{r}a-propos.html#droits">Domaine public</a><a href="{r}a-propos.html#mentions">Mentions légales</a></div>
  </div>
  <p class="pied-note">Textes issus du Projet Gutenberg et de Wikisource, vérifiés selon la règle française des 70 ans. Résumés issus de Wikipédia (CC BY-SA). Site créé par Julie Potier.</p>
</footer>
<div class="toast" role="status" aria-live="polite"></div>
<script src="{r}assets/js/carnet.js?v={VERSION}"></script>
<script src="{r}assets/js/bouquilibre.js?v={VERSION}" defer></script>
<script src="{r}assets/js/communaute.js?v={VERSION}" defer></script>
{f'<script src="{r}assets/js/forum.js?v={VERSION}" defer></script>' if chemin == "questions.html" else ""}
{analytics()}
</body>
</html>
"""


def img_couv(l: dict, alt: str = "", paresseux: bool = True) -> str:
    """Image de couverture, ou rien : la couverture illustrée en CSS (titre + auteur) prend alors le relais."""
    if not l.get("couverture"):
        return ""
    return (f'<img src="{e(l["couverture"])}" alt="{e(alt)}"{" loading=" + chr(34) + "lazy" + chr(34) if paresseux else ""} '
            f'decoding="async" onerror="this.remove()">')


def attributs_livre(l: dict, r: str) -> str:
    """Attributs utilisés par le carnet (favoris, listes, lectures)."""
    return (f'data-id="{l["id"]}" data-titre-livre="{e(l["titre_court"])}" '
            f'data-auteur-livre="{e(", ".join(l["auteurs"]) or "Anonyme")}" data-lien="livre/{l["slug"]}.html" data-couv="{e(l["couverture"] or "")}"')


def boutons_carnet(l: dict, r: str, grand: bool = False) -> str:
    a = attributs_livre(l, r)
    if grand:
        return (f'<div class="carnet-actions"><button class="coeur" data-favori {a} aria-pressed="false" aria-label="Ajouter aux favoris">'
                f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.6-9.2C.9 8.4 3 4.5 6.7 4.5c2.1 0 3.6 1.2 4.4 2.5.8-1.3 2.3-2.5 4.4-2.5 3.7 0 5.8 3.9 4.3 7.3C19.5 16.4 12 21 12 21z"/></svg></button>'
                f'<button class="ajout-liste" data-ajout-liste {a}>✦ Ajouter à une liste</button></div>')
    return (f'<button class="coeur coeur-carte" data-favori {a} aria-pressed="false" aria-label="Ajouter aux favoris">'
            f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.6-9.2C.9 8.4 3 4.5 6.7 4.5c2.1 0 3.6 1.2 4.4 2.5.8-1.3 2.3-2.5 4.4-2.5 3.7 0 5.8 3.9 4.3 7.3C19.5 16.4 12 21 12 21z"/></svg></button>'
            f'<button class="ajout-liste ajout-carte" data-ajout-liste {a} aria-label="Ajouter à une liste" title="Ajouter à une liste">'
            f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h11M4 12h11M4 18h7M18 14v8M14 18h8"/></svg></button>')


def carte_livre(l: dict, r: str, lisible: bool = False, *, ouvrir_pdf: bool = False) -> str:
    """Carte de livre : couverture, titre, auteur, rayon et un seul intitulé, pour rester lisible."""
    auteur = ", ".join(l["auteurs"]) or "Anonyme"
    teinte = l["id"] % 6
    intitules = [b for b in badges_livre(l) if b[0] != "t-menthe"][:1]
    intitule = "".join(f'<span class="pastille-intitule {c}">{e(t)}</span>' for c, t in intitules)
    coin = ""
    if lisible:
        cible = f'{r}lire/{l["slug"]}.html' + ("#pdf" if ouvrir_pdf else "")
        coin = f'<a class="coin-pdf" href="{cible}" data-evenement="lire-{l["id"]}" title="Lire ici">PDF</a>'
    return f"""<article class="carte-livre" data-pop="{l['populaire']}" data-titre="{e(slug(l['titre'], 40))}" data-auteur="{e(slug(l['auteurs'][0].split(' ')[-1] if l['auteurs'] else 'zz', 30))}"{' data-lisible' if lisible else ''}>
  <div class="carte-couv">
    <a href="{r}livre/{l['slug']}.html" class="carte-lien" tabindex="-1" aria-hidden="true">
      <div class="couverture teinte-{teinte}" data-titre="{e(l['titre_court'])}" data-auteur="{e(auteur)}">{img_couv(l)}</div>
    </a>
    {coin}
    <div class="carte-actions">{boutons_carnet(l, r)}</div>
  </div>
  <a href="{r}livre/{l['slug']}.html" class="carte-titre"><h3>{e(l['titre_court'])}</h3></a>
  <p class="carte-auteur">{e(auteur)}</p>
  <div class="carte-meta"><a class="etiquette sg-{SG_COULEUR[l['sous_genre']]}" href="{r}genre/{GENRES[l['genre']]['slug']}/{slug(l['sous_genre'])}.html">{e(l['sous_genre'])}</a>{intitule}</div>
  <p class="carte-compteur zero" data-compteur-livre="{l['id']}"><span class="cpt-dl">↓ <b>·</b></span><span class="cpt-note"></span></p>
</article>"""


CTX: dict = {}
SG_COULEUR = {sg: i % 12 for i, sg in enumerate(sg for g in GENRES.values() for sg in g["sous_genres"])}


def badges_livre(l: dict, ctx: dict | None = None) -> list[tuple[str, str]]:
    """Intitulés : très recherché (rouge), très rare (orange), nouveauté (jaune), incontournable, à lire ici."""
    ctx = ctx or CTX
    if not ctx:
        return []
    b = []
    rang = ctx["rang"].get(l["id"])
    if rang and rang <= 100:
        b.append(("t-rouge", "Très recherché"))
    seul_livre = bool(l["auteurs"]) and len(ctx["par_auteur"].get(l["auteurs"][0], [])) == 1
    if l["populaire"] <= 2 and seul_livre:
        b.append(("t-orange", "Très rare"))
    if l.get("nouveau"):
        b.append(("t-jaune", "Nouveauté"))
    if rang and 100 < rang <= 400 and l["id"] in ctx["resumes"]:
        b.append(("t-rose", "Incontournable"))
    if l["id"] in ctx["lisibles"]:
        b.append(("t-menthe", "À lire ici"))
    return b


def tampons(badges: list[tuple[str, str]], grand: bool = False) -> str:
    if not badges:
        return ""
    return (f'<div class="tampons{" tampons-grands" if grand else ""}">'
            + "".join(f'<span class="tampon {c}"><span>{e(t)}</span></span>' for c, t in badges) + "</div>")


def ligne_livre(l: dict, r: str, ctx: dict) -> str:
    """Carte de livre en liste, comme dans les rayons de Bouquinote."""
    g = GENRES[l["genre"]]
    auteur = ", ".join(l["auteurs"]) or "Anonyme"
    lisible = l["id"] in ctx["lisibles"]
    pdf = ctx["pdfs"].get(l["id"])
    image_sg = SOUS_GENRES[l["sous_genre"]][0]
    fichiers = f'PDF inclus · {pdf} pages' if pdf else "EPUB · Kindle · Texte"
    lire = (f'<a class="rond-lire" href="{r}lire/{l["slug"]}.html" data-evenement="lire-{l["id"]}">Lire</a>' if lisible
            else f'<a class="rond-lire" href="{e(l["formats"]["epub"])}" rel="noopener" data-evenement="telecharger-epub-{l["id"]}" title="Télécharger l’EPUB">EPUB</a>')
    return f"""<article class="ligne-livre" data-pop="{l['populaire']}" data-titre="{e(slug(l['titre'], 40))}" data-auteur="{e(slug(l['auteurs'][0].split(' ')[-1] if l['auteurs'] else 'zz', 30))}" data-siecle="{siecle(l)}"{' data-lisible' if lisible else ''} data-id="{l['id']}">
  <div class="ll-couv">
    <a href="{r}livre/{l['slug']}.html" tabindex="-1" aria-hidden="true"><div class="couverture teinte-{l['id'] % 6}" data-titre="{e(l['titre_court'])}" data-auteur="{e(auteur)}">{img_couv(l)}</div></a>
    {boutons_carnet(l, r)}
  </div>
  <div class="ll-texte">
    <h3><a href="{r}livre/{l['slug']}.html">{e(l['titre_court'])}</a></h3>
    {tampons(badges_livre(l, ctx))}
    <a class="ll-rayon sg-{SG_COULEUR[l['sous_genre']]}" href="{r}genre/{g['slug']}/{slug(l['sous_genre'])}.html"><img src="{r}assets/images/genres/{image_sg}" alt="" loading="lazy">Rayon {e(l['sous_genre'])}</a>
    <p class="ll-auteur">{e(auteur)}</p>
    <p class="ll-meta">{e(nom_siecle(siecle(l)))} · Domaine public</p>
    <span class="ll-fichier">{e(fichiers)}</span>
    <p class="ll-compteur" data-compteur-livre="{l['id']}"><span class="cpt-dl">↓ <b>·</b> téléchargements</span><span class="cpt-note"></span></p>
    <div class="ll-boutons"><a class="bouton-petit" href="{r}livre/{l['slug']}.html">Présentation du livre</a>{lire}</div>
  </div>
</article>"""


def fil(r: str, *etapes: tuple[str, str | None]) -> str:
    items = [f'<a href="{r}index.html">Accueil</a>']
    for nom, lien in etapes:
        items.append(f'<a href="{r}{lien}">{e(nom)}</a>' if lien else f'<span aria-current="page">{e(nom)}</span>')
    return '<nav class="fil" aria-label="Fil d’Ariane">' + " / ".join(items) + "</nav>"


def fil_jsonld(*etapes: tuple[str, str]) -> dict:
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": SITE_URL + u} for i, (n, u) in enumerate(etapes)]}


def paragraphes(texte: str) -> str:
    morceaux = []
    for bloc in texte.split("\n\n"):
        bloc = bloc.strip()
        if not bloc:
            continue
        if len(bloc) < 70 and "\n" not in bloc and not bloc.endswith("."):
            morceaux.append(f"<h4>{e(bloc)}</h4>")
        else:
            morceaux.append("<p>" + e(bloc).replace("\n", " ") + "</p>")
    return "".join(morceaux)


# ------------------------------------------------------------------- écriture
VERSION = dt.date.today().strftime("%Y%m%d")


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


def page_livre(l: dict, ctx: dict) -> str:
    r = "../"
    g = GENRES[l["genre"]]
    sg_slug = slug(l["sous_genre"])
    lisible = l["id"] in ctx["lisibles"]
    pdf = ctx["pdfs"].get(l["id"])
    resume = ctx["resumes"].get(l["id"])
    chapitres = ctx["sommaires"].get(l["id"], [])
    auteur_txt = ", ".join(l["auteurs"]) or "auteur anonyme"
    auteurs_html = ", ".join(f'<a href="{r}auteur/{ctx["auteur_slug"][a]}.html">{e(a)}</a>' for a in l["auteurs"]) or "Anonyme"
    image_sg, icone_sg, _ = SOUS_GENRES[l["sous_genre"]]

    # boutons principaux
    if lisible:
        lire = (f'<a class="gros-bouton gros-plein" href="{r}lire/{l["slug"]}.html" data-evenement="lire-{l["id"]}">'
                f'<img src="{r}assets/images/objets/livre-ouvert.svg" alt=""><span><b>Lire ici</b><small>Lecteur intégré · surlignage et notes</small></span></a>')
    else:
        lire = (f'<a class="gros-bouton gros-plein" href="{e(l["formats"]["html"])}" rel="noopener" data-evenement="lire-{l["id"]}">'
                f'<img src="{r}assets/images/objets/livre-ouvert.svg" alt=""><span><b>Lire en ligne</b><small>Sur {e(l["source_nom"])}</small></span></a>')
    if pdf:
        telech = (f'<a class="gros-bouton" href="{e(url_pdf(l, r))}" download data-evenement="telecharger-pdf-{l["id"]}">'
                  f'<span class="fleche">↓</span><span><b>Télécharger le PDF</b><small>PDF · {pdf} pages</small></span></a>')
    elif l["formats"].get("pdf"):
        telech = (f'<a class="gros-bouton" href="{e(l["formats"]["pdf"])}" rel="noopener" data-evenement="telecharger-pdf-{l["id"]}">'
                  f'<span class="fleche">↓</span><span><b>Télécharger le PDF</b><small>Mis en page par {e(l["source_nom"])}</small></span></a>')
    else:
        telech = (f'<a class="gros-bouton" href="{e(l["formats"]["epub"])}" rel="noopener" data-evenement="telecharger-epub-{l["id"]}">'
                  f'<span class="fleche">↓</span><span><b>Télécharger l’EPUB</b><small>Liseuses, téléphones, Apple Livres</small></span></a>')
    autres_formats = (f'<p class="autres-formats">Autres formats : '
                      f'{"<a href=" + chr(34) + r + "lire/" + l["slug"] + ".html#pdf" + chr(34) + ">voir le PDF ici</a> · " if pdf else ""}'
                      f'<a href="{e(l["formats"]["epub"])}" rel="noopener" data-evenement="telecharger-epub-{l["id"]}">EPUB</a> · '
                      f'<a href="{e(l["formats"]["kindle"])}" rel="noopener" data-evenement="telecharger-kindle-{l["id"]}">Kindle</a> · '
                      f'<a href="{e(l["formats"]["texte"])}" rel="noopener" data-evenement="telecharger-texte-{l["id"]}">Texte brut</a></p>')

    # carte d'identité
    infos = []
    for ai in l["auteurs_infos"]:
        dates = " – ".join(str(x) for x in (ai["naissance"], ai["mort"]) if x)
        infos.append((("Auteur" if len(l["auteurs_infos"]) == 1 else "Auteurs"), f'{e(ai["nom"])}{f" <small>({dates})</small>" if dates else ""}'))
    infos += [("Genre", f'<a href="{r}genre/{g["slug"]}.html">{e(g["nom"])}</a>'),
              ("Sous-genre", f'<a href="{r}genre/{g["slug"]}/{sg_slug}.html">{e(l["sous_genre"])}</a>'),
              ("Époque", e(nom_siecle(siecle(l)))),
              ("Langue", "Français")]
    if l["traducteurs"]:
        infos.append(("Traduction", e(", ".join(l["traducteurs"]))))
    if l.get("annee"):
        infos.append(("Parution", str(l["annee"])))
    if l.get("pages"):
        infos.append(("Édition d’origine", f'{l["pages"]} pages'))
    infos.append(("Fichiers", e(" · ".join(x for x in [f"PDF · {pdf} pages" if pdf else ("PDF" if l["formats"].get("pdf") else ""), "EPUB", "Kindle", "Texte"] if x))))
    infos.append(("Droits", '<span class="pastille-libre">Domaine public en France</span>'))
    infos.append(("Source", f'<a href="{e(l["source"])}" rel="noopener">{e(l["source_libelle"])}</a>'))
    identite = "".join(f'<div class="id-champ"><span>{e(k)}</span><b>{v}</b></div>' for k, v in infos)

    # résumé
    if resume:
        corps_resume = paragraphes(resume["intro"])
        if resume.get("resume"):
            corps_resume += "<h4>L’histoire</h4>" + paragraphes(resume["resume"])
        corps_resume += (f'<p class="credit">Texte : article « <a href="{e(resume["url"])}" rel="noopener">{e(resume["titre"])}</a> » '
                         f'de Wikipédia, sous licence <a href="https://creativecommons.org/licenses/by-sa/4.0/deed.fr" rel="noopener">CC BY-SA 4.0</a>.</p>')
    else:
        corps_resume = (f"<p>« {e(l['titre'])} » est un livre de {e(auteur_txt)}, classé dans le rayon "
                        f"{e(l['sous_genre'].lower())} ({e(g['nom'].lower())}). "
                        + (f"Il fait partie des œuvres du {e(nom_siecle(siecle(l)))}. " if siecle(l) else "")
                        + "Le résumé détaillé n’est pas encore disponible pour ce livre.</p>")
        if chapitres:
            corps_resume += f"<p><b>Le début :</b> {e(chapitres[0]['debut'])}</p>"

    # chapitres
    if chapitres:
        lien_chap = (lambda c: f'{r}lire/{l["slug"]}.html#{c["ancre"]}') if lisible else (lambda c: None)
        items = "".join(
            f'<li><details><summary><span class="chap-titre">{e(c["titre"])}</span>'
            f'<span class="chap-mots">{max(1, round(c["mots"] / 250))} min</span></summary>'
            f'<p><b>Ça commence ainsi :</b> {e(c["debut"])}</p>'
            + (f'<a class="lien-fleche" href="{lien_chap(c)}">Lire ce chapitre ↗</a>' if lien_chap(c) else "")
            + '</details></li>' for c in chapitres[:300])
        corps_chap = f'<ol class="chapitres">{items}</ol>'
        nb_chap = f"{len(chapitres)} entrée{'s' if len(chapitres) > 1 else ''}"
    else:
        corps_chap = "<p>Le découpage en chapitres sera disponible quand ce livre sera lisible sur le site.</p>"
        nb_chap = "à venir"

    # fils du livre
    fils = [l["sous_genre"], g["nom"], nom_siecle(siecle(l))] + l["auteurs"][:2]
    fils_html = "".join(f'<span class="fil-mot">{e(f.lower())}</span>' for f in fils if f)

    voisins = [x for x in ctx["par_genre"][l["genre"]][l["sous_genre"]] if x["id"] != l["id"]][:6]
    autres_auteur = [x for a in l["auteurs"][:1] for x in ctx["par_auteur"].get(a, []) if x["id"] != l["id"]][:6]

    jsonld = [
        {"@context": "https://schema.org", "@type": "Book", "name": l["titre"],
         "author": [{"@type": "Person", "name": a} for a in l["auteurs"]],
         "inLanguage": "fr", "genre": [g["nom"], l["sous_genre"]], "isAccessibleForFree": True,
         "license": "https://creativecommons.org/publicdomain/mark/1.0/",
         "image": l["couverture"], "url": SITE_URL + f"livre/{l['slug']}.html", "sameAs": l["source"],
         **({"numberOfPages": pdf} if pdf else {}),
         **({"description": resume["intro"][:300]} if resume else {}),
         "workExample": [{"@type": "Book", "bookFormat": "https://schema.org/EBook", "encodingFormat": "application/epub+zip",
                          "url": l["formats"]["epub"]}]
                        + ([{"@type": "Book", "bookFormat": "https://schema.org/EBook", "encodingFormat": "application/pdf",
                             "url": url_pdf(l, r, absolue=True)}] if pdf else [])},
        fil_jsonld(("Accueil", ""), ("Genres", "genres.html"), (g["nom"], f"genre/{g['slug']}.html"),
                   (l["sous_genre"], f"genre/{g['slug']}/{sg_slug}.html"), (l["titre_court"], f"livre/{l['slug']}.html")),
    ]
    a = attributs_livre(l, r)
    corps = f"""{fil(r, ("Genres", "genres.html"), (g['nom'], f"genre/{g['slug']}.html"), (l['sous_genre'], f"genre/{g['slug']}/{sg_slug}.html"), ("Présentation du livre", None))}
<article class="presentation" {a}>
  {boutons_carnet(l, r, grand=True)}
  <header class="presentation-tete">
    <a class="presentation-rayon" href="{r}genre/{g['slug']}/{sg_slug}.html">{e(l['sous_genre'])} ↗</a>
    <h1>{e(l['titre'])}</h1>
    <p class="presentation-auteur">{auteurs_html}</p>
  </header>
  <div class="presentation-scene">
    <img class="scene-gauche" src="{r}assets/images/decor/papier-fleuri.jpg" alt="">
    <img class="scene-droite" src="{r}assets/images/genres/{image_sg}" alt="">
    <div class="scene-couv couverture teinte-{l['id'] % 6}" data-titre="{e(l['titre_court'])}" data-auteur="{e(auteur_txt)}">
      {img_couv(l, "Couverture de " + l['titre_court'], paresseux=False)}
    </div>
    <img class="scene-sticker" src="{r}assets/images/objets/sticker-fleur.svg" alt="">
  </div>
  <div class="gros-boutons">{lire}{telech}</div>
  <p class="compteur-fiche" data-compteur-livre="{l['id']}"><span class="cpt-dl">↓ <b>·</b> téléchargements</span><span class="cpt-lu">· <b>·</b> lectures</span><span class="cpt-note"></span></p>
  {tampons(badges_livre(l, ctx), grand=True)}
  {autres_formats}
  <nav class="aller-a" aria-label="Aller à"><span>Aller à :</span><a href="#identite">Carte d’identité</a><a href="#resume">Résumé</a><a href="#chapitres">Chapitres</a><a href="#critiques">Avis des lecteurs</a><a href="#liens">Liens</a><a href="#carnet">Mon carnet</a></nav>

  <section class="identite" id="identite">
    <h2><img src="{r}assets/images/objets/medaillon.svg" alt="">Carte d’identité</h2>
    <div class="id-grille">{identite}</div>
  </section>

  <div class="volets">
    <details class="volet volet-rose" id="resume" open>
      <summary><img src="{r}assets/images/objets/livre-ouvert.svg" alt=""><span><b>Résumé du livre</b><small>L’essentiel en quelques lignes</small></span><i>↓</i></summary>
      <div class="volet-corps">{corps_resume}</div>
    </details>
    <details class="volet volet-lilas" id="chapitres">
      <summary><img src="{r}assets/images/objets/fiches.svg" alt=""><span><b>Chapitre par chapitre</b><small>{nb_chap}</small></span><i>↓</i></summary>
      <div class="volet-corps">{corps_chap}</div>
    </details>
  </div>

  <section class="fils"><h2>Les fils du livre</h2><div>{fils_html}</div></section>

  {liens_externes(l, resume)}

  <section class="bloc-critiques" id="critiques" data-critiques-livre="{l['id']}" data-titre-livre="{e(l['titre_court'])}">
    <div class="critiques-tete"><h2><span class="mot-surligne">Critiques</span> <span class="mot-surligne bleu">des</span> lecteurs</h2><p class="critiques-moyenne" data-moyenne>Aucune critique pour l’instant.</p></div>
    <div class="critiques-grille">
      <form class="form-critique" data-form-critique>
        <p class="form-titre">Écrire ma critique</p>
        <label>Ma note<span class="etoiles" data-etoiles-critique role="radiogroup" aria-label="Ma note"><button type="button" data-etoile="1">★</button><button type="button" data-etoile="2">★</button><button type="button" data-etoile="3">★</button><button type="button" data-etoile="4">★</button><button type="button" data-etoile="5">★</button></span></label>
        <label>Mon pseudo<input name="pseudo" required minlength="2" maxlength="40" placeholder="Ex. Julie"></label>
        <label>Mon avis<textarea name="texte" required minlength="10" maxlength="3000" rows="4" placeholder="Ce que tu as aimé, ce qui t’a surprise, à qui tu le conseillerais…"></textarea></label>
        <button class="bouton bouton-plein">Publier ma critique</button>
        <p class="petit">Ta critique est publique. Reste bienveillante et ne dévoile pas la fin.</p>
      </form>
      <div class="liste-critiques" data-liste-critiques><p class="vide">Chargement des critiques…</p></div>
    </div>
  </section>

  <section class="liens-carnet" id="carnet">
    <a class="lien-carnet lien-menthe" href="{r}mon-espace.html#fiche-{l['id']}"><img src="{r}assets/images/objets/fiches.svg" alt="">Ma fiche de lecture ↗</a>
    <a class="lien-carnet lien-lilas" href="{r}mon-espace.html#journal-{l['id']}"><img src="{r}assets/images/objets/journal.svg" alt="">Mon journal ↗</a>
    <a class="lien-carnet lien-menthe" href="{r}questions.html?livre={l['id']}#communaute"><img src="{r}assets/images/objets/questions.svg" alt="">Poser une question ↗</a>
    <a class="lien-carnet lien-rose" href="{r}mon-espace.html#surlignages-{l['id']}"><img src="{r}assets/images/objets/surligneur.svg" alt="">Mes surlignages ↗</a>
  </section>
</article>
{"<section class='rayon'><h2 class='titre-rayon'>Dans le même rayon</h2><div class='grille-livres'>" + "".join(carte_livre(v, r, v["id"] in ctx["lisibles"]) for v in voisins) + "</div></section>" if voisins else ""}
{"<section class='rayon'><h2 class='titre-rayon'>Du même auteur</h2><div class='grille-livres'>" + "".join(carte_livre(v, r, v["id"] in ctx["lisibles"]) for v in autres_auteur) + "</div></section>" if autres_auteur else ""}
"""
    description = (f"Lire et télécharger gratuitement « {l['titre_court']} » de {auteur_txt} : résumé, chapitres, "
                   f"{'PDF, ' if pdf else ''}EPUB et Kindle. {l['sous_genre']}, livre libre de droits.")
    return page(f"livre/{l['slug']}.html", f"{l['titre_court']} – {auteur_txt} | Résumé, PDF gratuit · Bouquilibre",
                description, corps, jsonld=jsonld, classe="page-livre", image=l["couverture"] or None)


def liens_externes(l: dict, resume: dict | None) -> str:
    liens = [(l["source"], f"Lire sur {l['source_nom']}", "Le texte intégral, en ligne")]
    wp = (resume or {}).get("url") or l.get("frwiki")
    if wp:
        liens.append((wp, "Article Wikipédia", "Contexte, histoire et analyse de l’œuvre"))
    if l.get("qid"):
        liens.append((f"https://www.wikidata.org/wiki/{l['qid']}", "Fiche Wikidata", "Toutes les données sur cette édition"))
    if l.get("scan"):
        liens.append((l["scan"], "Le livre d’origine numérisé", "Les vraies pages de l’édition ancienne"))
    q = urllib.parse.quote(f"{l['titre_court']} {l['auteurs'][0] if l['auteurs'] else ''}")
    liens.append((f"https://gallica.bnf.fr/services/engine/search/sru?operation=searchRetrieve&query=(gallica%20all%20%22{q}%22)", "Chercher sur Gallica (BnF)", "Éditions originales et illustrations"))
    items = "".join(f'<a class="lien-externe" href="{e(u)}" rel="noopener" target="_blank"><b>{e(t)} ↗</b><small>{e(d)}</small></a>' for u, t, d in liens)
    return f'<section class="liens-externes" id="liens"><h2>Pour aller plus loin</h2><div>{items}</div></section>'


def page_liseuse(l: dict, ctx: dict) -> str:
    r = "../"
    chapitres = ctx["sommaires"].get(l["id"], [])
    pdf = ctx["pdfs"].get(l["id"])
    pdf_ici = l["id"] in ctx.get("pdf_locaux", ())
    toc_html = "".join(f'<li><a href="#{c["ancre"]}">{e(c["titre"])}</a></li>' for c in chapitres[:300])
    a = attributs_livre(l, r)
    corps = f"""<div class="liseuse" data-livre="{l['id']}" {a}>
  <div class="liseuse-barre">
    <a href="{r}livre/{l['slug']}.html" class="liseuse-retour">‹ Fiche</a>
    <p class="liseuse-titre">{e(l['titre_court'])}</p>
    <div class="liseuse-outils">
      <div class="onglets-mode" role="tablist">
        <button role="tab" aria-selected="true" data-mode="texte">Texte</button>
        {f'<button role="tab" aria-selected="false" data-mode="pdf">PDF</button>' if pdf_ici else ''}
      </div>
      {"<details class='liseuse-toc'><summary>Sommaire</summary><ol>" + toc_html + "</ol></details>" if toc_html else ""}
      <button data-panneau="notes" aria-label="Mes surlignages et notes">✎ Mes notes</button>
      <button data-panneau="fiche" aria-label="Ma fiche de lecture">📝 Ma fiche</button>
      <button data-taille="-1" aria-label="Réduire le texte">A−</button>
      <button data-taille="1" aria-label="Agrandir le texte">A+</button>
      <button data-theme-liseuse aria-label="Changer le fond">Fond</button>
      {f'<a class="bouton-mini" href="{e(url_pdf(l, r))}" download data-evenement="telecharger-pdf-{l["id"]}">↓ PDF</a>' if pdf else ''}
    </div>
    <div class="liseuse-progression"><span></span></div>
  </div>
  <div class="palette" aria-label="Outils de surlignage">
    <span class="palette-titre">Surligner</span>
    <button class="pastille c-rose" data-couleur="rose" aria-label="Rose"></button>
    <button class="pastille c-jaune" data-couleur="jaune" aria-label="Jaune"></button>
    <button class="pastille c-vert" data-couleur="vert" aria-label="Vert"></button>
    <button class="pastille c-bleu" data-couleur="bleu" aria-label="Bleu"></button>
    <button class="pastille c-lilas" data-couleur="lilas" aria-label="Lilas"></button>
    <button class="pastille c-abricot" data-couleur="abricot" aria-label="Abricot"></button>
    <button class="outil" data-outil="gomme" aria-pressed="false">Gomme</button>
    <button class="outil" data-outil="annuler">Annuler</button>
  </div>
  <div class="bulle-selection" hidden>
    <button data-couleur="rose" class="pastille c-rose" aria-label="Surligner en rose"></button>
    <button data-couleur="jaune" class="pastille c-jaune" aria-label="Surligner en jaune"></button>
    <button data-couleur="vert" class="pastille c-vert" aria-label="Surligner en vert"></button>
    <button data-couleur="bleu" class="pastille c-bleu" aria-label="Surligner en bleu"></button>
    <button data-noter>✎ Note</button>
  </div>
  <aside class="panneau-notes" hidden aria-label="Mes surlignages et notes">
    <div class="panneau-tete"><h2>Mes notes</h2><button data-fermer aria-label="Fermer">×</button></div>
    <div class="panneau-filtres"><button class="actif" data-filtre-couleur="">Toutes</button><button data-filtre-couleur="rose" class="pastille c-rose"></button><button data-filtre-couleur="jaune" class="pastille c-jaune"></button><button data-filtre-couleur="vert" class="pastille c-vert"></button><button data-filtre-couleur="bleu" class="pastille c-bleu"></button><button data-filtre-couleur="lilas" class="pastille c-lilas"></button><button data-filtre-couleur="abricot" class="pastille c-abricot"></button></div>
    <div class="panneau-liste"></div>
    <a class="bouton bouton-plein" href="{r}mon-espace.html#fiche-{l['id']}">Ma fiche de lecture</a>
  </aside>
  <aside class="panneau-fiche" hidden aria-label="Ma fiche de lecture">
    <div class="panneau-tete"><h2>Ma fiche de lecture</h2><button data-fermer-fiche aria-label="Fermer">×</button></div>
    <div class="pf-corps">
      <div class="pf-ligne">
        <label>Ma note<span class="etoiles" data-pf-etoiles role="radiogroup" aria-label="Ma note"><button data-etoile="1">★</button><button data-etoile="2">★</button><button data-etoile="3">★</button><button data-etoile="4">★</button><button data-etoile="5">★</button></span></label>
        <label>Statut<select data-pf="statut"><option value="">—</option><option>À lire</option><option>En cours</option><option>Lu</option><option>Abandonné</option></select></label>
      </div>
      <div class="pf-ligne">
        <label>Commencé le<input type="date" data-pf="debut"></label>
        <label>Terminé le<input type="date" data-pf="fin"></label>
      </div>
      <label>Les personnages<textarea data-pf="personnages" rows="3" placeholder="Qui sont-ils, que veulent-ils ?"></textarea></label>
      <label>L’histoire en quelques lignes<textarea data-pf="resume" rows="4" placeholder="Raconte l’histoire avec tes mots."></textarea></label>
      <label>Ce que j’en pense<textarea data-pf="avis" rows="3" placeholder="Ce qui t’a plu, ce qui t’a moins plu…"></textarea></label>
      <label>Ma citation préférée<textarea data-pf="citation" rows="2"></textarea></label>
      <button class="bouton" data-pf-citation>❝ Ajouter le passage sélectionné en citation</button>
      <details class="pf-journal"><summary>✍ Écrire une page de journal</summary><textarea rows="3" data-pf-journal placeholder="Aujourd’hui, j’ai lu… J’ai ressenti…"></textarea><button class="bouton bouton-plein" data-pf-journal-ok>Ajouter à mon journal</button></details>
      <p class="enregistre" data-pf-etat>Enregistré automatiquement sur cet appareil.</p>
      <a class="bouton" href="{r}mon-espace.html#fiche-{l['id']}">Ouvrir dans Mon espace ↗</a>
    </div>
  </aside>
  <article class="liseuse-texte" lang="fr">
    <header><p class="surtitre">{e(", ".join(l['auteurs']))}</p><h1>{e(l['titre'])}</h1></header>
    <div data-texte-src="{l['slug']}.bql" aria-busy="true"><p role="status">Chargement du texte…</p>
      <noscript><p><a href="{e(l['formats']['html'])}">Lire l’édition source</a></p></noscript>
    </div>
    <p class="liseuse-fin">Fin. <a href="{r}livre/{l['slug']}.html">Retour à la fiche</a> · Texte issu de <a href="{e(l['source'])}" rel="noopener">{e(l['source_nom'])}</a>.</p>
  </article>
  {f'<div class="liseuse-pdf" hidden data-pdf="{r}pdf/{l["slug"]}.pdf" data-pdfjs="{r}assets/js/pdfjs/"><div class="pdf-barre"><button data-zoom="-1" aria-label="Dézoomer">−</button><span class="pdf-page">…</span><button data-zoom="1" aria-label="Zoomer">+</button></div><div class="pdf-pages"></div><p class="aide-pdf">PDF mis en page par Bouquilibre · <a href="{r}pdf/{l["slug"]}.pdf" download>télécharger</a>. Les surlignages et notes se font dans le mode Texte.</p></div>' if pdf_ici else ''}
</div>"""
    return page(f"lire/{l['slug']}.html", f"Lire {l['titre_court']} en ligne – {', '.join(l['auteurs'])} | Bouquilibre",
                f"Texte intégral de « {l['titre_court']} » à lire gratuitement en ligne, avec surlignage, notes, sommaire et reprise automatique.",
                corps, classe="page-liseuse")


def construire(livres: list[dict], rejets: dict, textes: dict[int, str], sortie: Path,
               resumes: dict | None = None, faire_pdf: bool = True, bios: dict | None = None, verifier_pdf: bool = False):
    resumes = resumes or {}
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
    decoupes = {bid: decouper(t) for bid, t in textes.items()}
    sommaires = {bid: sommaire(b) for bid, b in decoupes.items()}

    # ---------- PDF (générés une fois, mis en cache)
    # GitHub Pages refuse les sites de plus de 1 Go. Les textes de la liseuse et une partie des PDF restent sur le site
    # dans un budget ; tous les autres PDF sont publiés dans des releases GitHub (téléchargement).
    pdfs: dict[int, int] = {}
    pdf_locaux: set[int] = set()
    cache_pdf = ROOT / ".cache-pdf"
    if lisibles:
        budget_lecture = CONFIG.get("budget_lecture_mo", 360) * 1048576
        poids_lecture, gardes = 0, set()
        for l in livres:
            if l["id"] in lisibles:
                poids = len(gzip.compress(blocs_en_html(decoupes[l["id"]]).encode("utf-8"), 6)) + 16000
                if poids_lecture + poids > budget_lecture:
                    continue
                poids_lecture += poids
                gardes.add(l["id"])
        if len(gardes) < len(lisibles):
            print(f"  {len(lisibles) - len(gardes)} textes hors budget de lecture", flush=True)
        lisibles = gardes
    if faire_pdf and lisibles:
        cache_pdf.mkdir(exist_ok=True)
        (sortie / "pdf").mkdir(exist_ok=True)
        from enrichir import generer_pdf
        budget_site = CONFIG.get("budget_pdf_site_mo", 150) * 1048576
        max_nouveaux = CONFIG.get("nouveaux_pdf_par_passage", 600)
        a_publier = ROOT / "_pdf-releases"
        shutil.rmtree(a_publier, ignore_errors=True)
        poids_site, nouveaux, en_attente = 0, 0, 0
        publies = pdf_publies() if verifier_pdf else None
        for l in livres:
            if l["id"] not in lisibles:
                continue
            f = cache_pdf / f"{l['id']}-compact.pdf"
            meta = f.with_suffix(".pages")
            existe = f.exists() and meta.exists()
            if not existe and nouveaux >= max_nouveaux:
                continue
            try:
                if not existe:
                    nouveaux += 1
                    nb = generer_pdf(f, l["titre"], ", ".join(l["auteurs"]) or "Anonyme", decoupes[l["id"]], f'{l["source_nom"]} · {l["source"]}')
                    meta.write_text(str(nb))
                nb_pages = int(meta.read_text())
                if poids_site + f.stat().st_size <= budget_site:
                    pdfs[l["id"]] = nb_pages
                    shutil.copy(f, sortie / "pdf" / f"{l['slug']}.pdf")
                    poids_site += f.stat().st_size
                    pdf_locaux.add(l["id"])
                else:
                    dossier = a_publier / etiquette_pdf(l["id"])
                    dossier.mkdir(parents=True, exist_ok=True)
                    os.link(f, dossier / f"{l['slug']}.pdf")
                    # on ne met le lien que si le fichier est déjà en ligne (envoi étalé sur plusieurs passages)
                    if publies is None or f"{etiquette_pdf(l['id'])}/{l['slug']}.pdf" in publies:
                        pdfs[l["id"]] = nb_pages
                    else:
                        en_attente += 1
            except Exception as exc:
                print(f"  PDF {l['id']} impossible : {exc}", flush=True)
        print(f"  {len(pdfs)} PDF prêts ({nouveaux} nouveaux) : {len(pdf_locaux)} sur le site ({poids_site / 1048576:.0f} Mo), "
              f"{len(pdfs) - len(pdf_locaux)} en téléchargement via GitHub, {en_attente} en attente d'envoi", flush=True)

    rang = {l["id"]: i + 1 for i, l in enumerate(x for x in livres if x["populaire"] > 0)}
    CTX.clear()
    ctx = CTX
    ctx.update({"lisibles": lisibles, "pdfs": pdfs, "pdf_locaux": pdf_locaux, "resumes": resumes, "sommaires": sommaires, "rang": rang, "bios": bios or {},
           "auteur_slug": auteur_slug, "par_genre": par_genre, "par_auteur": par_auteur})

    # ---------- pages livres et liseuses
    for l in livres:
        site.ecrire(f"livre/{l['slug']}.html", page_livre(l, ctx))
        if l["id"] in lisibles:
            site.ecrire(f"lire/{l['slug']}.html", page_liseuse(l, ctx))
            contenu = blocs_en_html(decoupes[l["id"]]).encode("utf-8")
            (sortie / "lire" / f"{l['slug']}.bql").write_bytes(gzip.compress(contenu, mtime=0))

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
            etiquette, description, legende, photo2 = SCENES[sg]
            corps_sg = f"""{fil(r2, ("Genres", "genres.html"), (g['nom'], f"genre/{g['slug']}.html"), (sg, None))}
<header class="scene-rayon">
  <div class="scene-gauche-texte">
    <span class="scene-etiquette">{e(etiquette)}</span>
    <div class="nuage"><h1>{e(sg)}</h1></div>
    <p class="scene-description">{e(description)}</p>
    <p class="scene-compte"><b>{len(lst)}</b> livre{'s' if len(lst) > 1 else ''}{f" · <b>{nb_lisibles}</b> à lire ici" if nb_lisibles else ""}</p>
    <a class="bouton bouton-plein" href="#livres-du-rayon">Ouvrir le rayon ↓</a>
  </div>
  <div class="scene-collage" aria-hidden="true">
    <img class="sc-photo sc-1" src="{r2}assets/images/genres/{image}" alt="">
    <img class="sc-photo sc-2" src="{r2}assets/images/decor/{photo2}" alt="">
    <span class="sc-pastille"><img src="{r2}assets/images/icones/{icone}" alt=""></span>
    <span class="sc-legende">{e(legende)}</span>
    <img class="sc-cachet" src="{r2}assets/images/decor/cachet-carnet.svg" alt="">
  </div>
</header>
<nav class="voisins" aria-label="Autres rayons de {e(g['nom'])}">{voisins}</nav>
<section class="panneau-rayon" id="livres-du-rayon">
  <h2 class="titre-etiquette">Les livres du rayon</h2>
  <div class="outils-rayon">
    <label class="champ-rayon">Chercher dans ce rayon<input type="search" placeholder="Un titre ou un auteur" data-filtre-grille></label>
    <label class="champ-rayon">Trier par<select data-tri><option value="pop">Les plus lus</option><option value="titre">Titre A → Z</option><option value="auteur">Auteur A → Z</option><option value="siecle">Du plus ancien</option></select></label>
    <div class="cases-rayon">
      {'<label class="case"><input type="checkbox" data-lisible> PDF · à lire ici</label>' if nb_lisibles else ''}
      <label class="case"><input type="checkbox" data-mes-favoris> ♥ Mes favoris</label>
    </div>
  </div>
  <p class="resultat-nb" data-compte aria-live="polite">{len(lst)} livre{'s' if len(lst) > 1 else ''} dans ce rayon</p>
  <div class="liste-livres" data-grille data-par-page="24">{"".join(ligne_livre(x, r2, ctx) for x in lst)}</div>
  <div class="plus"><button class="bouton bouton-plein" data-plus hidden>Afficher plus de livres</button></div>
</section>"""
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
<div class="grille-livres">{"".join(carte_livre(x, r, x["id"] in lisibles) for x in tous[:12])}</div></section>"""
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
    classement_auteurs = sorted(par_auteur, key=lambda a: -sum(x["populaire"] for x in par_auteur[a]))
    rang_auteur = {a: i + 1 for i, a in enumerate(classement_auteurs)}
    for a in par_auteur:
        r = "../"
        lst = par_auteur[a]
        info = infos_auteur.get(a, {})
        dates = " – ".join(str(x) for x in (info.get("naissance"), info.get("mort")) if x)
        sc = siecle(lst[0])
        nb_ici = sum(1 for x in lst if x["id"] in lisibles)
        rayons = sorted({(x["genre"], x["sous_genre"]) for x in lst}, key=lambda t: -sum(1 for x in lst if x["sous_genre"] == t[1]))
        badges = []
        if rang_auteur[a] <= 25:
            badges.append(("t-rose", "Auteur star"))
        elif rang_auteur[a] <= 120 and sum(x["populaire"] for x in lst):
            badges.append(("t-rose", "Très recherché"))
        if len(lst) == 1:
            badges.append(("t-lilas", "Plume rare"))
        elif len(lst) >= 10:
            badges.append(("t-jaune", "Prolifique"))
        if nb_ici:
            badges.append(("t-menthe", "À lire ici"))
        if sc:
            badges.append(("t-bleu", nom_siecle(sc)))
        badges.append(("t-creme cache", "Coup de cœur des lecteurs"))  # affiché en direct si les notes le justifient
        initiales = "".join(m[0] for m in a.replace("-", " ").split()[:2] if m).upper()
        bio = ctx["bios"].get(a)
        bio_html = (f'<div class="auteur-bio">{paragraphes(bio["bio"])}<p class="credit">Biographie : article « <a href="{e(bio["url"])}" rel="noopener">{e(bio["titre"])}</a> » de Wikipédia, licence <a href="https://creativecommons.org/licenses/by-sa/4.0/deed.fr" rel="noopener">CC BY-SA 4.0</a>.</p></div>'
                    if bio else "")
        rayons_html = "".join(
            f'<a class="voisin" href="{r}genre/{GENRES[gid]["slug"]}/{slug(sg)}.html"><img src="{r}assets/images/genres/{SOUS_GENRES[sg][0]}" alt="" loading="lazy"><span>{e(sg)}</span><b>{sum(1 for x in lst if x["sous_genre"] == sg)}</b></a>'
            for gid, sg in rayons)
        corps = f"""{fil(r, ("Auteurs", "auteurs.html"), (a, None))}
<header class="scene-rayon scene-auteur" data-auteur-ids="{' '.join(str(x['id']) for x in lst)}">
  <div class="scene-gauche-texte">
    <span class="scene-etiquette">Fiche auteur · n° {rang_auteur[a]}</span>
    <div class="nuage"><h1>{e(a)}</h1></div>
    <p class="scene-description">{e(dates + ' · ' if dates else '')}{e(nom_siecle(sc))}</p>
    <p class="scene-compte"><b>{len(lst)}</b> livre{'s' if len(lst) > 1 else ''} libre{'s' if len(lst) > 1 else ''} de droits{f" · <b>{nb_ici}</b> à lire ici" if nb_ici else ""}</p>
    <a class="bouton bouton-plein" href="#ses-livres">Voir ses livres ↓</a>
  </div>
  <div class="auteur-medaillon">
    <div class="monogramme"><span>{e(initiales)}</span></div>
    {tampons(badges, grand=True)}
  </div>
</header>
<section class="chiffres chiffres-auteur">
  <div><b>{len(lst)}</b><span>livre{'s' if len(lst) > 1 else ''}</span></div>
  <div><b>{nb_ici}</b><span>à lire ici en PDF</span></div>
  <div><b data-total-telechargements>·</b><span>téléchargements</span></div>
  <div><b data-total-critiques>·</b><span>critiques de lecteurs</span></div>
</section>
{f'<section class="encart"><h2>Qui était {e(a)} ?</h2>{bio_html}</section>' if bio_html else ''}
<h2 class="titre-rayon">Ses rayons</h2>
<nav class="voisins voisins-libres">{rayons_html}</nav>
<section class="panneau-rayon" id="ses-livres">
  <h2 class="titre-etiquette">Ses livres</h2>
  <div class="outils-rayon">
    <label class="champ-rayon">Chercher<input type="search" placeholder="Un titre" data-filtre-grille></label>
    <label class="champ-rayon">Trier par<select data-tri><option value="pop">Les plus lus</option><option value="titre">Titre A → Z</option></select></label>
    <div class="cases-rayon">{'<label class="case"><input type="checkbox" data-lisible> PDF · à lire ici</label>' if nb_ici else ''}<label class="case"><input type="checkbox" data-mes-favoris> ♥ Mes favoris</label></div>
  </div>
  <p class="resultat-nb" data-compte aria-live="polite"></p>
  <div class="liste-livres" data-grille data-par-page="24">{"".join(ligne_livre(x, r, ctx) for x in lst)}</div>
  <div class="plus"><button class="bouton bouton-plein" data-plus hidden>Afficher plus de livres</button></div>
</section>"""
        site.ecrire(f"auteur/{auteur_slug[a]}.html",
                    page(f"auteur/{auteur_slug[a]}.html", f"{a} : biographie et livres gratuits en PDF | Bouquilibre",
                         f"{a}{f' ({dates})' if dates else ''} : {len(lst)} livre{'s' if len(lst) > 1 else ''} libre{'s' if len(lst) > 1 else ''} de droits à lire en ligne ou télécharger gratuitement en PDF ou EPUB.",
                         corps, actif="auteurs.html", classe="page-auteur",
                         jsonld={"@context": "https://schema.org", "@type": "Person", "name": a,
                                 **({"birthDate": str(info["naissance"])} if info.get("naissance") else {}),
                                 **({"deathDate": str(info["mort"])} if info.get("mort") else {}),
                                 **({"sameAs": bio["url"]} if bio else {})}))
    def monogramme(a: str, taille: str = "") -> str:
        ini = "".join(m[0] for m in a.replace("-", " ").split()[:2] if m).upper()
        return f'<span class="mono {taille} mono-{rang_auteur[a] % 8}">{e(ini)}</span>'

    def carte_auteur(a: str, grande: bool = False) -> str:
        lst = par_auteur[a]
        info = infos_auteur.get(a, {})
        dates = " – ".join(str(x) for x in (info.get("naissance"), info.get("mort")) if x)
        sc = siecle(lst[0])
        couvs = "".join(f'<span class="mini-couv couverture teinte-{x["id"] % 6}" data-titre="{e(x["titre_court"][:30])}">{img_couv(x)}</span>' for x in lst[:3]) if grande else ""
        return (f'<a class="vignette-auteur{" grande" if grande else ""}" href="auteur/{auteur_slug[a]}.html" data-siecle="{sc}" data-nom="{e(slug(a))}">'
                f'{monogramme(a, "grand" if grande else "")}<span class="ca-texte"><b>{e(a)}</b><small>{e(dates) if dates else e(nom_siecle(sc))}</small>'
                f'<em>{len(lst)} livre{"s" if len(lst) > 1 else ""}{" · " + str(sum(1 for x in lst if x["id"] in lisibles)) + " à lire ici" if any(x["id"] in lisibles for x in lst) else ""}</em></span>'
                + (f'<span class="ca-couvs">{couvs}</span>' if couvs else "") + "</a>")

    vedettes = classement_auteurs[:12]
    lettres: dict[str, list] = {}
    for a in sorted(par_auteur, key=lambda x: slug(x.split(" ")[-1])):
        lettres.setdefault(slug(a.split(" ")[-1])[:1].upper() or "#", []).append(a)
    siecles_presents = sorted({siecle(par_auteur[a][0]) for a in par_auteur if siecle(par_auteur[a][0])})
    corps = f"""{fil("", ("Auteurs", None))}
<header class="scene-rayon scene-auteurs">
  <div class="scene-gauche-texte">
    <span class="scene-etiquette">Le grand album des plumes</span>
    <div class="nuage"><h1>Les auteurs</h1></div>
    <p class="scene-description">{len(par_auteur)} écrivains, poètes et penseurs du domaine public, du Moyen Âge au XXe siècle.</p>
    <label class="cherche-auteur">Trouver un auteur<input type="search" placeholder="Hugo, Colette, Verne…" data-cherche-auteur></label>
  </div>
  <div class="scene-collage" aria-hidden="true">
    <img class="sc-photo sc-1" src="assets/images/decor/carnet-studieux.jpg" alt="">
    <img class="sc-photo sc-2" src="assets/images/decor/lunettes-retro.jpg" alt="">
    <span class="sc-pastille"><img src="assets/images/icones/crayon.svg" alt=""></span>
    <span class="sc-legende">Qui a écrit ça ?</span>
    <img class="sc-cachet" src="assets/images/decor/cachet-carnet.svg" alt="">
  </div>
</header>
<section class="cadre-vedettes">
  <h2 class="titre-etiquette">Les auteurs vedettes</h2>
  <div class="grille-vedettes">{"".join(carte_auteur(a, True) for a in vedettes)}</div>
</section>
<section class="panneau-rayon">
  <h2 class="titre-etiquette">Tous les auteurs, de A à Z</h2>
  <div class="filtre-siecles"><button class="actif" data-siecle-filtre="">Toutes les époques</button>{"".join(f'<button data-siecle-filtre="{n}">{e(nom_siecle(n))}</button>' for n in (15, 16, 17, 18, 19, 20) if any((x <= 15 if n == 15 else x == n) for x in siecles_presents))}</div>
  <nav class="alphabet">{"".join(f'<a href="#l-{k}">{k}</a>' for k in lettres)}</nav>
  <p class="resultat-nb" data-compte-auteurs></p>
  {"".join(f'<section class="lettre" id="l-{k}"><h2>{k}</h2><div class="grille-auteurs">' + "".join(carte_auteur(a) for a in v) + "</div></section>" for k, v in lettres.items())}
</section>"""
    site.ecrire("auteurs.html", page("auteurs.html", "Auteurs du domaine public de A à Z | Bouquilibre",
                                     f"{len(par_auteur)} auteurs classiques dont les livres sont libres de droits : Hugo, Zola, Maupassant, Verne… biographies et livres gratuits.",
                                     corps, actif="auteurs.html", classe="page-auteurs"))

    # ---------- index de recherche (chargé par le navigateur)
    index = [[l["id"], l["titre_court"], ", ".join(l["auteurs"]), l["genre"], l["sous_genre"], l["slug"],
              1 if l["id"] in lisibles else 0, 1 if l["id"] in pdfs else 0, siecle(l), l["populaire"],
              1 if l["id"] in resumes else 0, l["couverture"] or "", 1 if l.get("nouveau") else 0,
              SG_COULEUR[l["sous_genre"]], [list(b) for b in badges_livre(l)]] for l in livres]
    site.ecrire("data/index-recherche.json", json.dumps(index, ensure_ascii=False, separators=(",", ":")), sitemap=False)
    site.ecrire("data/genres.json", json.dumps(
        {gid: {"nom": g["nom"], "sous_genres": [sg for sg in g["sous_genres"] if par_genre[gid].get(sg)]}
         for gid, g in GENRES.items()}, ensure_ascii=False), sitemap=False)

    options_genres = "".join(f'<option value="{gid}">{e(g["nom"])}</option>' for gid, g in GENRES.items() if any(par_genre[gid].values()))
    options_siecles = "".join(f'<option value="{k}">{e(v)}</option>' for k, v in SIECLES.items() if k)
    site.ecrire("recherche.html", page("recherche.html", "Chercher un livre libre de droits | Bouquilibre",
                                       "Moteur de recherche de livres gratuits et légaux en français : titre, auteur, genre, époque, format PDF ou EPUB.",
                                       f"""{fil("", ("Chercher un livre", None))}
<header class="bandeau-titre">
  <h1>Chercher un livre</h1>
  <img src="assets/images/decor/loupe.jpg" alt="">
</header>
<form class="recherche" role="search" onsubmit="return false">
  <label class="etiquette-champ" for="q">Titre, auteur ou thème</label>
  <div class="recherche-ligne">
    <input type="search" id="q" placeholder="Un titre, un auteur, un thème…" autocomplete="off">
    <button type="button" class="bouton" id="effacer">Effacer</button>
  </div>
  <details class="filtres" open>
    <summary>Filtres et tri</summary>
    <div class="filtres-grille">
      <label>Genre<select id="g"><option value="">Tous les genres</option>{options_genres}</select></label>
      <label>Sous-genre<select id="sg"><option value="">Tous les sous-genres</option></select></label>
      <label>Époque<select id="siecle"><option value="">Toutes les époques</option>{options_siecles}</select></label>
      <label>Intitulé<select id="intitule"><option value="">Tous les livres</option><option>Très recherché</option><option>Très rare</option><option>Nouveauté</option><option>Incontournable</option></select></label>
      <label>Source<select id="source"><option value="">Toutes les sources</option><option value="g">Projet Gutenberg</option><option value="w">Wikisource</option></select></label>
      <label>Trier par<select id="tri"><option value="pop">Les plus lus</option><option value="titre">Titre A → Z</option><option value="auteur">Auteur A → Z</option><option value="ancien">Du plus ancien</option><option value="recent">Du plus récent</option></select></label>
      <fieldset class="formats"><legend>Format</legend>
        <label class="case"><input type="checkbox" id="f-pdf"> PDF</label>
        <label class="case"><input type="checkbox" id="f-ici"> Lisible ici (surlignage)</label>
        <label class="case"><input type="checkbox" checked disabled> EPUB</label>
        <label class="case"><input type="checkbox" checked disabled> Kindle</label>
      </fieldset>
      <fieldset class="formats"><legend>Mon carnet</legend>
        <label class="case"><input type="checkbox" id="f-favoris"> ♥ Mes favoris</label>
        <label class="case"><input type="checkbox" id="f-resume"> Avec résumé</label>
        <label class="case"><input type="checkbox" id="f-nouveau"> Nouveautés</label>
      </fieldset>
    </div>
  </details>
</form>
<div class="raccourcis-carnet">
  <a class="puce" href="mon-espace.html#favoris">♥ Mes favoris</a>
  <a class="puce" href="mon-espace.html#listes">✦ Mes listes</a>
  <button class="puce puce-petite" data-creer-liste>Créer une liste</button>
  <a class="puce" href="mon-espace.html#lectures">📖 Espace lecture</a>
</div>
<section class="resultats">
  <div class="resultats-tete"><h2>Les livres de la bibliothèque</h2><span class="resultat-nb" id="nb" aria-live="polite"></span></div>
  <div class="grille-livres" id="resultats"></div>
  <div class="plus"><button class="bouton bouton-plein" id="plus" hidden>Afficher plus de livres</button></div>
</section>""", actif="recherche.html", classe="page-recherche"))

    # ---------- critiques
    site.ecrire("critiques.html", page("critiques.html", "Critiques de livres classiques par les lecteurs | Bouquilibre",
                                       "Lis et écris des critiques de livres classiques libres de droits : notes, avis et coups de cœur des lecteurs de Bouquilibre.",
                                       (ROOT / "scripts" / "critiques.html").read_text(encoding="utf-8"),
                                       actif="critiques.html", classe="page-critiques"))
    # ---------- proposer un livre
    site.ecrire("proposer-un-livre.html", page("proposer-un-livre.html", "Proposer un livre libre de droits | Bouquilibre",
                                               "Un classique te manque ? Propose un livre du domaine public : Bouquilibre vérifie ses droits et l’ajoute à la bibliothèque.",
                                               (ROOT / "scripts" / "proposer.html").read_text(encoding="utf-8").replace("{ANNEE_MORT_MAX}", str(ANNEE_MORT_MAX)),
                                               actif="proposer-un-livre.html", classe="page-proposer"))

    # ---------- questions (FAQ)
    faq = json.loads((ROOT / "scripts" / "faq.json").read_text(encoding="utf-8"))
    faq_html = "".join(
        f'<section class="faq-theme" id="{slug(t["theme"])}"><h2 class="titre-etiquette">{e(t["theme"])}</h2>'
        + "".join(f'<details class="faq-q"><summary>{e(q)}<i>+</i></summary><div>{rep}</div></details>' for q, rep in t["questions"])
        + "</section>" for t in faq)
    faq_ld = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"<[^>]+>", "", rep)}}
        for t in faq for q, rep in t["questions"]]}
    site.ecrire("questions.html", page("questions.html", "Questions fréquentes – Bouquilibre",
                                       "Tout savoir sur Bouquilibre : livres libres de droits, PDF, lecteur, surlignage, fiches de lecture, critiques et propositions.",
                                       f"""{fil("", ("Questions", None))}
<header class="faq-banniere">
  <div><span class="scene-etiquette">Le petit guide du lecteur</span><h1>Questions<span>?</span></h1><p>Pose tes questions sur les livres, les genres et les thèmes : les lecteurs répondent, aiment et réagissent.</p>
  <div class="faq-actions"><a class="bouton bouton-plein" href="#communaute">Voir les questions des lecteurs</a><a class="bouton" href="#guide">Le guide du site</a></div></div>
  <div class="faq-collage" aria-hidden="true"><img src="assets/images/decor/surprise-vintage.jpg" alt=""><img src="assets/images/decor/lunettes-retro.jpg" alt=""><span class="tampon-rond">On répond à tout ♡</span></div>
</header>
<section class="forum" id="communaute">
  <div class="forum-tete">
    <h2 class="titre-etiquette">Les questions des lecteurs</h2>
    <button class="bouton bouton-plein" data-ouvrir-question>✎ Poser une question</button>
  </div>
  <form class="form-question" data-form-question hidden>
    <div class="fq-grille">
      <label class="large">Ta question *<input name="titre" required minlength="8" maxlength="200" placeholder="Ex. Par quel roman de Zola commencer ?"></label>
      <label>Sujet<select name="categorie"><option value="livres">Un livre</option><option value="genres">Genres</option><option value="themes">Thèmes</option><option value="auteurs">Auteurs</option><option value="conseils">Conseils de lecture</option><option value="site">Le site</option><option value="general">Général</option></select></label>
      <label class="fq-livre">Livre concerné <small>(facultatif)</small><input name="livre_recherche" placeholder="Tape un titre…" autocomplete="off" list="fq-livres"><datalist id="fq-livres"></datalist></label>
      <label class="large">Plus de détails <small>(facultatif)</small><textarea name="details" rows="3" maxlength="2000" placeholder="Ce que tu cherches, ce que tu as déjà lu…"></textarea></label>
      <label>Ton pseudo *<input name="pseudo" required minlength="2" maxlength="40" placeholder="Ex. Julie"></label>
    </div>
    <p class="petit">Ta question est publique. Reste bienveillante : pas de données personnelles, pas de spoiler sans prévenir.</p>
    <div class="fq-boutons"><button class="bouton bouton-plein">Publier ma question</button><button type="button" class="bouton" data-fermer-question>Annuler</button></div>
  </form>
  <div class="forum-outils">
    <label class="champ-rayon">Chercher<input type="search" placeholder="Un mot, un livre, un auteur…" data-forum-q></label>
    <label class="champ-rayon">Trier par<select data-forum-tri><option value="likes">Les plus aimées</option><option value="recentes">Les plus récentes</option><option value="commentees">Les plus commentées</option><option value="actives">Dernière activité</option><option value="sans">Sans réponse</option></select></label>
  </div>
  <div class="puces forum-cats"><button class="puce actif" data-cat="">Tout</button><button class="puce" data-cat="livres">Un livre</button><button class="puce" data-cat="genres">Genres</button><button class="puce" data-cat="themes">Thèmes</button><button class="puce" data-cat="auteurs">Auteurs</button><button class="puce" data-cat="conseils">Conseils de lecture</button><button class="puce" data-cat="site">Le site</button><button class="puce" data-cat="general">Général</button><button class="puce" data-cat="miennes">Mes questions</button></div>
  <p class="resultat-nb" data-forum-nb></p>
  <div class="forum-liste" data-forum-liste><p class="vide">Chargement des questions…</p></div>
  <div class="plus"><button class="bouton bouton-plein" data-forum-plus hidden>Voir plus de questions</button></div>
</section>
<h2 class="titre-rayon" id="guide">Le petit guide de Bouquilibre</h2>
<label class="cherche-faq">Chercher dans le guide<input type="search" placeholder="PDF, surlignage, droits…" data-cherche-faq></label>
<nav class="puces faq-sommaire">{"".join(f'<a class="puce" href="#{slug(t["theme"])}">{e(t["theme"])}</a>' for t in faq)}</nav>
{faq_html}
<section class="encart"><h2>Ta question n’est pas là ?</h2><p>Pose-la aux autres lecteurs <a href="#communaute">juste au-dessus</a>, ou propose un livre avec <a href="proposer-un-livre.html">le formulaire de proposition</a>.</p></section>""",
                                       actif="questions.html", classe="page-faq", jsonld=faq_ld))

    # ---------- mon espace
    site.ecrire("mon-espace.html", page("mon-espace.html", "Mon espace – carnet de lecture | Bouquilibre",
                                        "Ton carnet de lecture : surlignages, annotations, fiches de lecture, journaux, favoris et listes.",
                                        (ROOT / "scripts" / "mon-espace.html").read_text(encoding="utf-8"),
                                        actif="mon-espace.html", classe="page-espace", indexer=False), sitemap=False)

    site.ecrire("administration.html", page("administration.html", "Administration | Bouquilibre",
                                              "Gestion du catalogue Bouquilibre.",
                                              (ROOT / "scripts" / "admin.html").read_text(encoding="utf-8"),
                                              actif="mon-espace.html", indexer=False), sitemap=False)

    # ---------- à propos
    total_rejets = sum(rejets.values())
    lignes_rejets = "".join(f"<li>{e(k)} : {v}</li>" for k, v in sorted(rejets.items(), key=lambda x: -x[1]))
    site.ecrire("a-propos.html", page("a-propos.html", "À propos de Bouquilibre : méthode et domaine public",
                                      "Comment Bouquilibre sélectionne des livres réellement libres de droits en France, et d’où viennent les textes.",
                                      f"""{fil("", ("À propos", None))}
<header class="tete-genre petite"><div><h1>À propos</h1><p class="accroche">Une bibliothèque libre, légale et vérifiée.</p></div></header>
<div class="prose">
<h2>Le projet</h2>
<p>Bouquilibre est la petite sœur de <a href="https://potierbiblio-com.github.io/Bouquinote/">Bouquinote</a>. Le principe : ne proposer que des livres que chacun peut lire, copier, imprimer et partager librement, classés par genre et sous-genre, avec un carnet de lecture pour surligner, annoter et garder ses fiches.</p>
<h2 id="droits">Comment les livres sont vérifiés</h2>
<p>En France, une œuvre entre dans le domaine public le 1<sup>er</sup> janvier qui suit le 70<sup>e</sup> anniversaire de la mort de son auteur. Une traduction et des illustrations ont leurs propres droits : le traducteur et l’illustrateur doivent eux aussi être morts depuis plus de 70 ans.</p>
<p>À chaque mise à jour, les catalogues en français du Projet Gutenberg et de Wikisource (via Wikidata) sont relus automatiquement. Un même livre présent dans les deux n’apparaît qu’une fois. Un livre n’est gardé que si <strong>tous ses auteurs, traducteurs et illustrateurs sont morts en {ANNEE_MORT_MAX} ou avant</strong>. Si une date de décès manque, le livre n’est gardé que si l’auteur est né avant 1850.</p>
<p>Comme ces œuvres sont dans le domaine public, il est légal de les télécharger, de les lire en PDF et de les partager. Les PDF sont mis en page par Bouquilibre à partir des textes du Projet Gutenberg.</p>
<div class="chiffres">
  <div><b>{len(livres)}</b><span>livres retenus</span></div>
  <div><b>{total_rejets}</b><span>livres écartés par prudence</span></div>
  <div><b>{len(par_auteur)}</b><span>auteurs</span></div>
  <div><b>{len(lisibles)}</b><span>livres à lire ici</span></div>
</div>
{f"<p>Motifs d’exclusion lors de la dernière mise à jour :</p><ul>{lignes_rejets}</ul>" if lignes_rejets else ""}
<h2>Les résumés</h2>
<p>Quand l’œuvre a un article sur Wikipédia, son introduction et son résumé sont repris, avec le lien vers l’article et la licence CC BY-SA 4.0. Les chapitres et leur début viennent du texte du livre lui-même.</p>
<h2>Comment les livres sont classés</h2>
<p>Chaque livre reçoit un genre et un sous-genre à partir de ses mots-clés de bibliothèque (vedettes matière) et de son titre. Les règles sont publiques dans le code du site.</p>
<h2>Ton carnet</h2>
<p>Favoris, listes, surlignages, notes, fiches et journaux sont enregistrés sur ton appareil, sans compte. Depuis Mon espace, tu peux les exporter en fichier pour les garder ou les passer sur un autre appareil.</p>
<h2>Sources</h2>
<p>Textes, EPUB et Kindle : <a href="https://www.gutenberg.org/">Projet Gutenberg</a> et <a href="https://fr.wikisource.org/">Wikisource</a> (exports EPUB et PDF par <a href="https://ws-export.wmcloud.org/">WS Export</a>). Données des éditions : <a href="https://www.wikidata.org/">Wikidata</a>. Résumés : <a href="https://fr.wikipedia.org/">Wikipédia</a>. Mise à jour du catalogue : {dt.date.today().strftime('%d/%m/%Y')}.</p>
<h2 id="mentions">Mentions légales</h2>
<p>Site personnel et non commercial réalisé par Julie Potier, hébergé par GitHub Pages (GitHub Inc.). Le compteur d’audience agrège les sessions par jour. Un marqueur temporaire reste dans l’onglet pour ne compter qu’une seule session. Les recherches et lectures sont agrégées par livre, sans conserver le texte de la recherche.</p>
</div>""", actif=""))

    # ---------- accueil
    lisibles_pop = []
    auteurs_vus = set()
    for l in livres:
        auteur = l["auteurs"][0]
        if l["id"] in pdf_locaux and auteur not in auteurs_vus:
            lisibles_pop.append(l)
            auteurs_vus.add(auteur)
        if len(lisibles_pop) == 12:
            break

    def carrousel(identifiant, titre, selection, lien=""):
        cartes = "".join(carte_livre(l, "", l["id"] in lisibles, ouvrir_pdf=identifiant == "lire-ici" and l["id"] in pdf_locaux) for l in selection)
        cacher = " hidden" if not selection else ""
        return f"""<section class="rayon" aria-labelledby="{identifiant}-titre"{cacher}>
  <div class="rayon-tete">
    <h2 class="titre-rayon" id="{identifiant}-titre">{titre}</h2>
    <div class="carrousel-commandes">{lien}
      <button class="bouton" type="button" data-defile="-1" aria-controls="{identifiant}" aria-label="Livres précédents">←</button>
      <button class="bouton" type="button" data-defile="1" aria-controls="{identifiant}" aria-label="Livres suivants">→</button>
    </div>
  </div>
  <div class="carrousel-livres" id="{identifiant}" tabindex="0" aria-labelledby="{identifiant}-titre">{cartes}</div>
</section>"""

    populaires = livres[:12]
    lisibles_pop = [l for l in livres if l["id"] in lisibles][:30]
    recherches = [l for l in livres if ctx["rang"].get(l["id"], 999) <= 100][:8]
    rares = [l for l in livres if ("t-orange", "Très rare") in badges_livre(l)]
    rares = sorted(rares, key=lambda l: (l["couverture"] is None, l["id"] not in resumes, l["id"] % 97))[:30]
    nouveautes = sorted((l for l in livres if l.get("nouveau")), key=lambda l: (l["couverture"] is None, -l["populaire"], l["titre"]))[:30]

    def bloc_vedette(classe: str, titre: str, sous_titre: str, lst: list, lien: str) -> str:
        if not lst:
            return ""
        return (f'<section class="vedette {classe}"><div class="vedette-tete"><h2>{titre}</h2><p>{sous_titre}</p>'
                f'<a class="voir-tout" href="{lien}">Voir tout ›</a></div>'
                f'<div class="grille-livres">{"".join(carte_livre(l, "", l["id"] in lisibles) for l in lst)}</div></section>')
    corps = f"""<header class="banniere">
  <div class="banniere-fond" aria-hidden="true"><img src="assets/images/stickers/bn-assise-livres.webp" alt=""><img src="assets/images/stickers/bn-adossee-livre.webp" alt=""></div>
  <div class="banniere-carte">
    <p class="banniere-label">Bibliothèque libre &amp; carnet de lecture</p>
    <h1 class="titre-marque">Bouqui<span>libre</span></h1>
    <p class="banniere-texte">Lis les classiques en ligne, surligne tes passages préférés et retrouve tes fiches dans ton carnet.</p>
    <form class="banniere-recherche" action="recherche.html" role="search"><input type="search" name="q" placeholder="Un titre, un auteur…" aria-label="Chercher un livre"><button class="bouton bouton-plein">Chercher</button></form>
    <a class="bouton" href="mon-espace.html">Mon espace</a>
  </div>
</header>
<section class="chiffres chiffres-accueil" aria-label="La bibliothèque en chiffres">
  <div><img src="assets/images/objets/livre-ouvert.svg" alt=""><b>{format(len(livres), ",").replace(",", chr(8239))}</b><span>ouvrages</span></div>
  <div><img src="assets/images/icones/crayon.svg" alt=""><b>{format(len(par_auteur), ",").replace(",", chr(8239))}</b><span>auteurs</span></div>
  <div><img src="assets/images/objets/fiches.svg" alt=""><b>{format(len(lisibles), ",").replace(",", chr(8239))}</b><span>livres à lire ici</span></div>
  <div><b>0 €</b><a href="a-propos.html#droits">Voir les sources et les droits</a></div>
</section>
<section class="rayon" aria-labelledby="pour-toi-titre" data-pour-toi>
  <div class="rayon-tete">
    <div><h2 class="titre-rayon" id="pour-toi-titre">Sélectionnés pour toi</h2><p class="rayon-aide" data-pour-toi-aide>Mets des livres en favoris ou dans tes listes : la sélection s’adapte à tes goûts.</p></div>
    <div class="carrousel-commandes">
      <button class="bouton" type="button" data-defile="-1" aria-controls="pour-toi" aria-label="Livres précédents">←</button>
      <button class="bouton" type="button" data-defile="1" aria-controls="pour-toi" aria-label="Livres suivants">→</button>
    </div>
  </div>
  <div class="carrousel-livres" id="pour-toi" tabindex="0" aria-labelledby="pour-toi-titre">{"".join(carte_livre(l, "", l["id"] in lisibles) for l in livres[:12])}</div>
</section>
{carrousel("nouveautes", "Nouveautés", nouveautes, '<a class="voir-tout" href="recherche.html?nouveau=1">Tout voir ›</a>')}
{carrousel("lire-ici", "Ouvre un livre en PDF", lisibles_pop, '<a class="voir-tout" href="recherche.html?pdf=1">Tous les PDF ›</a>') if lisibles_pop else ""}
{carrousel("les-plus-lus", "Les plus lus", [])}
{carrousel("tres-rares", "Très rares", rares, '<a class="voir-tout" href="recherche.html?intitule=Tr%C3%A8s%20rare">Tout voir ›</a>')}
<section class="comment">
  <h2 class="titre-rayon">Comment ça marche ?</h2>
  <div class="etapes">
    <a href="recherche.html"><img src="assets/images/decor/loupe.jpg" alt="" loading="lazy"><b>Cherche un livre</b><span>Filtre par genre, époque ou format.</span></a>
    <a href="recherche.html?pdf=1"><img src="assets/images/decor/lecture-rose.jpg" alt="" loading="lazy"><b>Ouvre la liseuse</b><span>Lis le texte ou passe en PDF.</span></a>
    <a href="mon-espace.html#surlignages"><img src="assets/images/decor/carnet-studieux.jpg" alt="" loading="lazy"><b>Surligne et prends des notes</b><span>Retrouve tes passages dans ton carnet.</span></a>
  </div>
</section>
<section class="encart"><h2>Pourquoi « libre » ?</h2><p>Tous les livres d’ici sont dans le domaine public en France : leurs auteurs sont morts depuis plus de 70 ans. Tu peux les lire, les télécharger en PDF, les imprimer et les partager sans rien payer, en toute légalité. <a href="a-propos.html#droits">Voir comment c’est vérifié</a>.</p></section>"""
    site.ecrire("index.html", page("index.html", "Bouquilibre – Livres gratuits et libres de droits en français, en PDF",
                                   f"{len(livres)} livres en français libres de droits à lire en ligne ou télécharger gratuitement en PDF ou EPUB : romans, policiers, poésie, théâtre, contes. Surlignage, notes et fiches de lecture.",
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
    stats = {"livres": len(livres), "auteurs": len(par_auteur), "lisibles": len(lisibles), "pdf": len(pdfs),
             "resumes": len(resumes), "ecartes": total_rejets,
             "genres": {GENRES[g]["nom"]: sum(len(v) for v in par_genre[g].values()) for g in GENRES},
             "date": aujourd_hui}
    (sortie / "data" / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    return stats, len(site.urls)


def ajouter_wikisource(ws_brut: list, existants: list[dict], rejets: dict) -> list[dict]:
    from wikisource import cle_doublon, regrouper, vers_catalogue
    items, rej = regrouper(ws_brut, ANNEE_MORT_MAX)
    for k, v in rej.items():
        cle = "Wikisource : " + k
        rejets[cle] = rejets.get(cle, 0) + v
    deja = {cle_doublon(l["titre"], l["auteurs"][0] if l["auteurs"] else "") for l in existants}
    ajouts, doublons = [], 0
    for it in items:
        l = vers_catalogue(it, slug)
        cle = cle_doublon(l["titre"], l["auteurs"][0] if l["auteurs"] else "")
        if cle in deja:
            doublons += 1
            continue
        deja.add(cle)
        if l["sujets"]:
            genre, sous_genre = classer(l["titre"], l["sujets"], [])
        else:
            genre, sous_genre = classer(l["titre"], [], [])
            if (genre, sous_genre) == ("fiction", "Roman"):
                genre, sous_genre = "savoirs", "Savoirs"
        l.update({"titre_court": titre_court(l["titre"]), "genre": genre, "sous_genre": sous_genre,
                  "populaire": int(l.pop("populaire_ws") or 0), "source_libelle": "Wikisource"})
        ajouts.append(l)
    rejets["Wikisource : déjà présent (même titre et même auteur)"] = doublons
    print(f"  Wikisource : {len(ajouts)} livres ajoutés, {doublons} doublons écartés", flush=True)
    return ajouts


def marquer_nouveautes(livres: list[dict], fichier: Path):
    """Garde la date à laquelle chaque livre est apparu : « Nouveauté » pendant 45 jours."""
    fichier.parent.mkdir(parents=True, exist_ok=True)
    aujourd_hui = dt.date.today().isoformat()
    vus = json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {}
    premiere_fois = not vus
    for l in livres:
        cle = str(l["id"])
        if cle not in vus:
            # au tout premier passage, les livres Gutenberg déjà en ligne ne sont pas des nouveautés
            vus[cle] = "2000-01-01" if premiere_fois and l["source_nom"] == "Projet Gutenberg" else aujourd_hui
        l["ajoute_le"] = vus[cle]
        l["nouveau"] = (dt.date.today() - dt.date.fromisoformat(vus[cle])).days <= 45
    fichier.write_text(json.dumps(vus), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", help="catalogue JSON local pour tester sans réseau")
    ap.add_argument("--textes", help="dossier local de textes <id>.txt (tests)")
    ap.add_argument("--resumes", help="fichier JSON local de résumés (tests)")
    ap.add_argument("--wikisource", help="réponse SPARQL locale (tests)")
    ap.add_argument("--offline", action="store_true", help="ne télécharge rien")
    ap.add_argument("--sans-pdf", action="store_true")
    ap.add_argument("--sortie", default=str(ROOT / "_site"))
    ap.add_argument("--nb-lisibles", type=int, default=CONFIG.get("nb_livres_lisibles", 300))
    ap.add_argument("--nb-resumes", type=int, default=CONFIG.get("nb_resumes", 800))
    a = ap.parse_args()

    print("1/5 Catalogue…", flush=True)
    if a.fixture:
        brut = json.loads(Path(a.fixture).read_text(encoding="utf-8"))
    else:
        brut = depuis_csv()
        try:
            scores = popularite()
        except (RuntimeError, ValueError, IndexError):
            scores = {}
        print(f"  {len(scores)} livres classés par popularité", flush=True)
        for b in brut:
            b["download_count"] = scores.get(b["id"], 0)
    livres, rejets = normaliser(brut)
    print(f"  Gutenberg : {len(livres)} livres retenus, {sum(rejets.values())} écartés", flush=True)

    # ---- deuxième source : Wikisource (via Wikidata)
    ws_brut = None
    if a.wikisource:
        ws_brut = json.loads(Path(a.wikisource).read_text(encoding="utf-8"))
    elif not a.offline and not a.fixture:
        from wikisource import charger
        try:
            ws_brut = charger(telecharger, ROOT / ".cache-textes")
        except Exception as exc:
            print(f"  Wikisource indisponible : {exc}", flush=True)
    if ws_brut:
        livres += ajouter_wikisource(ws_brut, livres, rejets)
    livres.sort(key=lambda l: (-l["populaire"], l["titre"]))
    marquer_nouveautes(livres, ROOT / ".cache-textes" / "premiere-vue.json")
    print(f"  {len(livres)} livres au total, {sum(rejets.values())} écartés", flush=True)

    print("2/5 Textes pour la liseuse…", flush=True)
    textes: dict[int, str] = {}
    cache = ROOT / ".cache-textes"
    priorites = set()
    if not a.offline and not a.fixture:
        try:
            priorites = priorites_pdf()
        except (RuntimeError, ValueError, KeyError) as exc:
            print(f"  priorités indisponibles : {exc}", flush=True)

    classiques = {l["id"] for l in livres[:NB_CLASSIQUES]} | priorites
    if a.textes:
        for l in livres:
            if len(textes) >= a.nb_lisibles:
                break
            f = Path(a.textes) / f"{l['id']}.txt"
            if f.exists():
                textes[l["id"]] = nettoyer_texte(f.read_text(encoding="utf-8"))
    elif not a.offline:
        cache.mkdir(exist_ok=True)
        def charger_texte(bid):
            f = cache / f"{bid}.txt"
            try:
                if not f.exists():
                    source = texte_source(bid)
                    if len(nettoyer_texte(source)) <= 500:
                        return None
                    temp = f.with_suffix(".tmp")
                    temp.write_text(source, encoding="utf-8")
                    temp.replace(f)
                    time.sleep(0.5)
                texte = nettoyer_texte(f.read_text(encoding="utf-8"))
                if len(texte) > 500 and (bid in classiques or len(texte.encode("utf-8")) <= TAILLE_TEXTE_COMPLEMENTAIRE):
                    return texte
            except Exception as exc:
                print(f"  texte {bid} ignoré : {exc}", flush=True)
            return None

        ids = [l["id"] for l in sorted(livres, key=lambda l: l["id"] not in classiques) if l["source_nom"] == "Projet Gutenberg"]
        with ThreadPoolExecutor(max_workers=3) as pool:
            for i in range(0, len(ids), 24):
                if len(textes) >= a.nb_lisibles:
                    break
                lot = ids[i:i + 24]
                for bid, texte in zip(lot, pool.map(charger_texte, lot)):
                    if texte and len(textes) < a.nb_lisibles:
                        textes[bid] = texte
                if i % 120 == 96:
                    print(f"  {len(textes)} textes prêts après examen de {i + len(lot)} titres", flush=True)

    # textes Wikisource (export texte de WS Export), en plus des livres Gutenberg
    if not a.offline and not a.textes:
        for l in [x for x in livres if x["source_nom"] == "Wikisource"][: CONFIG.get("nb_lisibles_wikisource", 60)]:
            f = cache / f"{l['id']}.txt"
            try:
                if not f.exists():
                    f.write_bytes(telecharger(l["formats"]["texte"], essais=2))
                    time.sleep(2)
                t = nettoyer_texte(f.read_text(encoding="utf-8", errors="replace"))
                if len(t) > 500:
                    textes[l["id"]] = t
            except Exception as exc:
                print(f"  texte Wikisource {l['id']} ignoré : {exc}", flush=True)
    print(f"  {len(textes)} textes prêts", flush=True)

    print("3/5 Résumés Wikipédia…", flush=True)
    if a.resumes:
        brut_res = json.loads(Path(a.resumes).read_text(encoding="utf-8"))
        resumes = {int(k): v for k, v in brut_res.items() if v}
    elif a.offline:
        resumes = {}
    else:
        from enrichir import enrichir_resumes
        try:
            resumes = enrichir_resumes(telecharger, livres, cache, a.nb_resumes)
        except Exception as exc:
            print(f"  résumés indisponibles : {exc}", flush=True)
            resumes = {}
    print(f"  {len(resumes)} résumés", flush=True)

    bios = {}
    if not a.offline and not a.fixture:
        from enrichir import enrichir_bios
        vus, auteurs = set(), []
        for l in livres:
            for ai in l["auteurs_infos"]:
                if ai["nom"] not in vus:
                    vus.add(ai["nom"]); auteurs.append((ai["nom"], ai.get("naissance"), ai.get("mort")))
        try:
            bios = enrichir_bios(telecharger, auteurs, cache, CONFIG.get("nb_bios", 400))
        except Exception as exc:
            print(f"  biographies indisponibles : {exc}", flush=True)
    print(f"  {len(bios)} biographies", flush=True)

    print("4/5 Pages et PDF…", flush=True)
    stats, nb_pages = construire(livres, rejets, textes, Path(a.sortie), resumes, faire_pdf=not a.sans_pdf, bios=bios,
                                  verifier_pdf=not (a.fixture or a.offline))
    print(f"5/5 Terminé : {nb_pages} pages, {stats}", flush=True)


if __name__ == "__main__":
    main()
