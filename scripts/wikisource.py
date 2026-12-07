"""Deuxième source de Bouquilibre : les livres en français de Wikisource.

On interroge Wikidata (SPARQL) pour trouver les éditions numérisées en français
présentes sur Wikisource, avec leur auteur et ses dates. On garde un livre par
œuvre, on écarte ce qui est déjà au catalogue (même titre et même auteur) et on
applique la même règle des 70 ans (auteurs, traducteurs, illustrateurs).
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
import urllib.parse
from pathlib import Path

SPARQL = "https://query.wikidata.org/sparql"

REQUETE = """
SELECT ?item ?itemLabel ?work ?auteur ?auteurLabel ?naiss ?mort ?ws ?f ?date ?genreLabel ?img ?frwiki ?sl ?langue
       ?trad ?tradLabel ?tradMort ?illu ?illuMort ?pages WHERE {
  ?ws schema:about ?item ; schema:isPartOf <https://fr.wikisource.org/> .
  VALUES ?t { wd:Q3331189 wd:Q7725634 wd:Q47461344 wd:Q8261 wd:Q25379 wd:Q12106333 wd:Q1279564 }
  ?item wdt:P31 ?t ; wdt:P407 wd:Q150 ; wdt:P50 ?auteur ; wdt:P996 ?f .
  ?auteur wdt:P570 ?mort .
  FILTER(YEAR(?mort) >= %(min)d && YEAR(?mort) <= %(max)d)
  FILTER NOT EXISTS { ?item wdt:P361 ?parent }
  OPTIONAL { ?auteur wdt:P569 ?naiss }
  OPTIONAL { ?item wdt:P577 ?date }
  OPTIONAL { ?item wdt:P629 ?work }
  OPTIONAL { ?item wdt:P136|wdt:P629/wdt:P136 ?genre . }
  OPTIONAL { ?item wdt:P18|wdt:P629/wdt:P18 ?img }
  OPTIONAL { ?item wdt:P629 ?w2 . ?frwiki schema:about ?w2 ; schema:isPartOf <https://fr.wikipedia.org/> . }
  OPTIONAL { ?item wdt:P629 ?w3 . ?w3 wikibase:sitelinks ?sl . }
  OPTIONAL { ?item wdt:P655 ?trad . OPTIONAL { ?trad wdt:P570 ?tradMort } }
  OPTIONAL { ?item wdt:P110 ?illu . OPTIONAL { ?illu wdt:P570 ?illuMort } }
  OPTIONAL { ?item wdt:P1104 ?pages }
  OPTIONAL { ?item wdt:P629/wdt:P407 ?langue }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "fr,en". }
}
"""

TRANCHES = [(0, 1650), (1651, 1750), (1751, 1820), (1821, 1850), (1851, 1870), (1871, 1885), (1886, 1895),
            (1896, 1905), (1906, 1915), (1916, 1925), (1926, 1935), (1936, 1945), (1946, 1960)]


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\b(le|la|les|l|un|une|des|de|du|d|tome|volume|vol)\b", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def cle_doublon(titre: str, auteur: str) -> str:
    """Clé titre + nom de famille : sert à repérer un même livre venant de deux sources."""
    titre = re.split(r"[:;(]|\.\s", titre)[0]
    nom = _norm(auteur).split(" ")[-1] if auteur else ""
    return _norm(titre) + "|" + nom


def _annee(v: str | None) -> int | None:
    if not v:
        return None
    m = re.match(r"(-?\d{1,4})", v)
    return int(m.group(1)) if m else None


def _qid(uri: str | None) -> str:
    return uri.rsplit("/", 1)[-1] if uri else ""


def interroger(telecharger, tranche: tuple[int, int]) -> list[dict]:
    q = REQUETE % {"min": tranche[0], "max": tranche[1]}
    url = SPARQL + "?" + urllib.parse.urlencode({"query": q, "format": "json"})
    donnees = json.loads(telecharger(url, essais=3, delai=10))
    return donnees["results"]["bindings"]


def charger(telecharger, cache: Path) -> list[dict]:
    """Toutes les lignes SPARQL, tranche par tranche (gardées en cache 6 jours)."""
    cache.mkdir(parents=True, exist_ok=True)
    lignes = []
    for t in TRANCHES:
        f = cache / f"wikisource-v2-{t[0]}-{t[1]}.json"
        if f.exists() and time.time() - f.stat().st_mtime < 6 * 86400:
            lignes += json.loads(f.read_text(encoding="utf-8"))
            continue
        try:
            res = interroger(telecharger, t)
            f.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
            lignes += res
            print(f"  Wikisource {t[0]}–{t[1]} : {len(res)} lignes", flush=True)
        except Exception as exc:
            print(f"  Wikisource {t[0]}–{t[1]} indisponible : {exc}", flush=True)
            if f.exists():
                lignes += json.loads(f.read_text(encoding="utf-8"))
        time.sleep(2)
    return lignes


def regrouper(lignes: list[dict], annee_mort_max: int) -> tuple[list[dict], dict]:
    """Lignes SPARQL -> livres (une entrée par œuvre), avec contrôle des droits."""
    par_item: dict[str, dict] = {}
    for b in lignes:
        v = {k: x.get("value") for k, x in b.items()}
        q = _qid(v.get("item"))
        it = par_item.setdefault(q, {"qid": q, "titre": v.get("itemLabel", ""), "work": _qid(v.get("work")),
                                     "auteurs": {}, "genres": set(), "traducteurs": {}, "illustrateurs": {},
                                     "ws": v.get("ws"), "fichiers": set(), "date": _annee(v.get("date")),
                                     "image": v.get("img"), "frwiki": v.get("frwiki"), "sl": int(v.get("sl") or 0),
                                     "pages": int(float(v["pages"])) if v.get("pages") else None,
                                     "langues": set()})
        aq = _qid(v.get("auteur"))
        if aq:
            it["auteurs"][aq] = {"nom": v.get("auteurLabel", ""), "naissance": _annee(v.get("naiss")),
                                 "mort": _annee(v.get("mort")), "qid": aq}
        if v.get("langue"):
            it["langues"].add(_qid(v["langue"]))
        if v.get("genreLabel"):
            it["genres"].add(v["genreLabel"])
        if v.get("trad"):
            it["traducteurs"][_qid(v["trad"])] = {"nom": v.get("tradLabel", ""), "mort": _annee(v.get("tradMort"))}
        if v.get("illu"):
            it["illustrateurs"][_qid(v["illu"])] = _annee(v.get("illuMort"))
        if v.get("f"):
            it["fichiers"].add(v["f"])
        it["image"] = it["image"] or v.get("img")
        it["frwiki"] = it["frwiki"] or v.get("frwiki")

    # un même scan partagé par beaucoup d'éléments = revue ou recueil d'articles : on écarte
    usage: dict[str, int] = {}
    for it in par_item.values():
        for f in it["fichiers"]:
            usage[f] = usage.get(f, 0) + 1

    rejets: dict[str, int] = {}
    livres, vus_oeuvres = [], {}
    for it in par_item.values():
        def rejeter(raison):
            rejets[raison] = rejets.get(raison, 0) + 1
        if not it["titre"] or re.fullmatch(r"Q\d+", it["titre"]):
            rejeter("titre manquant"); continue
        if it["fichiers"] and min(usage[f] for f in it["fichiers"]) > 2:
            rejeter("article de revue ou extrait"); continue
        if "/" in urllib.parse.unquote(it["ws"] or "").split("/wiki/", 1)[-1]:
            rejeter("partie d’un livre"); continue
        morts = [a["mort"] for a in it["auteurs"].values()]
        if not morts or any(m is None or m > annee_mort_max for m in morts):
            rejeter("auteur mort il y a moins de 70 ans"); continue
        traduit = bool(it["langues"]) and "Q150" not in it["langues"]
        if traduit and not it["traducteurs"] and (it["date"] is None or it["date"] > 1880):
            # traduction dont le traducteur n'est pas connu : on ne peut pas vérifier ses droits
            rejeter("traduction au traducteur inconnu"); continue
        if any(t["mort"] is None or t["mort"] > annee_mort_max for t in it["traducteurs"].values()):
            rejeter("traducteur trop récent ou inconnu"); continue
        if any(m is not None and m > annee_mort_max for m in it["illustrateurs"].values()):
            rejeter("illustrateur trop récent"); continue
        cle = it["work"] or it["qid"]
        # une seule édition par œuvre : celle qui a une image, sinon la plus ancienne
        if cle in vus_oeuvres:
            autre = vus_oeuvres[cle]
            if (not autre["image"] and it["image"]) or ((it["date"] or 9999) < (autre["date"] or 9999) and bool(it["image"]) == bool(autre["image"])):
                vus_oeuvres[cle] = it
            rejeter("autre édition de la même œuvre")
            continue
        vus_oeuvres[cle] = it
    livres = list(vus_oeuvres.values())
    return livres, rejets


def titre_page(ws_url: str) -> str:
    return urllib.parse.unquote(ws_url.split("/wiki/", 1)[-1]).replace("_", " ")


def vers_catalogue(it: dict, slugifier) -> dict:
    """Format commun avec les livres Gutenberg (voir build.normaliser)."""
    auteurs = list(it["auteurs"].values())
    page = titre_page(it["ws"])
    page_url = urllib.parse.quote(page.replace(" ", "_"))
    num = int(it["qid"][1:])
    bid = 10_000_000 + num  # identifiants distincts de ceux de Gutenberg
    titre = re.sub(r"\s+", " ", it["titre"]).strip()
    image = None
    if it["image"]:
        fichier = urllib.parse.unquote(it["image"].rsplit("/", 1)[-1])
        image = "https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.parse.quote(fichier) + "?width=400"
    export = "https://ws-export.wmcloud.org/?lang=fr&page=" + page_url
    return {
        "id": bid, "source_nom": "Wikisource", "qid": it["qid"],
        "titre": titre, "auteurs_infos": [{"nom": a["nom"], "naissance": a["naissance"], "mort": a["mort"]} for a in auteurs],
        "auteurs": [a["nom"] for a in auteurs],
        "traducteurs": [t["nom"] for t in it["traducteurs"].values()],
        "sujets": sorted(it["genres"]),
        "populaire_ws": it["sl"],
        "annee": it["date"],
        "pages": it["pages"],
        "slug": f"ws-{num}-{slugifier(titre, 60)}",
        "couverture": image,
        "formats": {
            "epub": export + "&format=epub-3",
            "pdf": export + "&format=pdf-a5",
            "kindle": export + "&format=mobi",
            "texte": export + "&format=txt",
            "html": it["ws"],
        },
        "source": it["ws"],
        "frwiki": it["frwiki"],
        "scan": sorted(it["fichiers"])[0] if it["fichiers"] else None,
    }
