"""Enrichissements de Bouquilibre : PDF générés depuis les textes et résumés Wikipédia.

- PDF : mise en page A5 lisible (police DejaVu Serif, intégrée), page de titre,
  chapitres en tête de page. Les œuvres étant dans le domaine public, on peut
  les reproduire et les distribuer librement.
- Résumés : introduction et section « Résumé » / « Intrigue » de l'article
  Wikipédia en français, sous licence CC BY-SA 4.0 (attribution affichée).
"""
from __future__ import annotations

import html
import json
import re
import time
import unicodedata
import urllib.parse
from pathlib import Path

POLICES = Path(__file__).resolve().parent / "polices"
# nombre maximal de nouvelles requêtes Wikipédia par construction (le reste suit aux mises à jour suivantes)
MAX_NOUVEAUX_PAR_PASSAGE = 700


# ------------------------------------------------------------------------ PDF
def _polices():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "Serif" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("Serif", str(POLICES / "DejaVuSerif.ttf")))
        pdfmetrics.registerFont(TTFont("Serif-Gras", str(POLICES / "DejaVuSerif-Bold.ttf")))
        pdfmetrics.registerFont(TTFont("Serif-Ital", str(POLICES / "DejaVuSerif-Italic.ttf")))
        from reportlab.pdfbase.pdfmetrics import registerFontFamily
        registerFontFamily("Serif", normal="Serif", bold="Serif-Gras", italic="Serif-Ital", boldItalic="Serif-Gras")


def generer_pdf(chemin: Path, titre: str, auteur: str, blocs: list[tuple[str, str]], source: str) -> int:
    """blocs : liste de (type, texte) avec type 'h' (chapitre), 'p' (paragraphe) ou 'v' (vers).
    Renvoie le nombre de pages."""
    from reportlab import rl_config
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
    from reportlab.lib.pagesizes import A5
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

    rl_config.useA85 = 0
    _polices()
    corps = ParagraphStyle("corps", fontName="Serif", fontSize=10.5, leading=15, alignment=TA_JUSTIFY,
                           firstLineIndent=12, spaceAfter=4)
    vers = ParagraphStyle("vers", parent=corps, alignment=0, firstLineIndent=0, leftIndent=14)
    chap = ParagraphStyle("chap", fontName="Serif-Gras", fontSize=14, leading=18, alignment=TA_CENTER,
                          spaceBefore=30, spaceAfter=18, textColor="#4a1d3a")
    gros = ParagraphStyle("gros", fontName="Serif-Gras", fontSize=24, leading=30, alignment=TA_CENTER,
                          textColor="#4a1d3a")
    petit = ParagraphStyle("petit", fontName="Serif-Ital", fontSize=13, leading=18, alignment=TA_CENTER)
    mention = ParagraphStyle("mention", fontName="Serif", fontSize=8, leading=11, alignment=TA_CENTER,
                             textColor="#6f5d68")

    def esc(t: str) -> str:
        return html.escape(t, quote=False)

    histoire = [Spacer(1, 50 * mm), Paragraph(esc(titre), gros), Spacer(1, 8 * mm), Paragraph(esc(auteur), petit),
                Spacer(1, 60 * mm),
                Paragraph("Bouquilibre · livre du domaine public, libre de droits en France.<br/>"
                          f"Source du texte : {esc(source)}", mention),
                PageBreak()]
    premier = True
    for t, txt in blocs:
        if t == "h":
            if not premier:
                histoire.append(PageBreak())
            histoire.append(Paragraph(esc(txt), chap))
        elif t == "v":
            histoire.append(Paragraph("<br/>".join(esc(l) for l in txt.split("\n")), vers))
        else:
            histoire.append(Paragraph(esc(txt), corps))
        premier = False

    def pied(canvas, doc):
        canvas.saveState()
        canvas.setFont("Serif", 8)
        canvas.setFillColor("#6f5d68")
        if doc.page > 1:
            canvas.drawCentredString(A5[0] / 2, 10 * mm, f"{doc.page}")
            canvas.drawCentredString(A5[0] / 2, A5[1] - 10 * mm, titre[:70])
        canvas.restoreState()

    doc = SimpleDocTemplate(str(chemin), pagesize=A5, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm, title=titre, author=auteur,
                            subject="Livre du domaine public – Bouquilibre", creator="Bouquilibre")
    doc.build(histoire, onFirstPage=pied, onLaterPages=pied)
    return doc.page


# ------------------------------------------------------------------ Wikipédia
API = "https://fr.wikipedia.org/w/api.php"


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", t)


def _api(telecharger, **params) -> dict:
    params.update(format="json", formatversion="2")
    return json.loads(telecharger(API + "?" + urllib.parse.urlencode(params), essais=2))


def _nettoyer_wiki(texte: str) -> str:
    texte = re.sub(r"\[\d+\]|\[réf\. nécessaire\]|\[Lequel \?\]", "", texte)
    texte = re.sub(r"\n{2,}", "\n\n", texte).strip()
    return texte


def resume_wikipedia(telecharger, titre: str, auteur: str) -> dict | None:
    """Cherche l'article Wikipédia de l'œuvre et renvoie {intro, resume, url, titre}."""
    titre_simple = re.split(r"[:;(]|, ou |\bTome\b|\bVolume\b", titre)[0].strip()
    nom_auteur = auteur.split(" ")[-1] if auteur else ""
    if len(titre_simple) < 3 or not nom_auteur:
        return None
    try:
        res = _api(telecharger, action="query", list="search", srsearch=f'intitle:"{titre_simple}" {nom_auteur}',
                   srlimit=5, srnamespace=0)
    except Exception:
        return None
    candidats = res.get("query", {}).get("search", [])
    cible = _norm(titre_simple)
    for c in candidats:
        nom_page = re.sub(r"\s*\(.*\)$", "", c["title"])
        if _norm(nom_page).strip() != cible.strip():
            continue
        # la page doit parler de l'auteur et d'une œuvre
        if _norm(nom_auteur) not in _norm(c.get("snippet", "")) and _norm(nom_auteur) not in _norm(c["title"]):
            try:
                verif = _api(telecharger, action="query", prop="extracts", exintro=1, explaintext=1, titles=c["title"])
                intro = verif["query"]["pages"][0].get("extract", "")
            except Exception:
                continue
            if _norm(nom_auteur) not in _norm(intro):
                continue
        try:
            page = _api(telecharger, action="query", prop="extracts|info", explaintext=1, inprop="url",
                        titles=c["title"], redirects=1)["query"]["pages"][0]
        except Exception:
            return None
        texte = page.get("extract", "")
        if not texte or "homonymie" in texte[:300].lower():
            continue
        intro = _nettoyer_wiki(texte.split("\n==", 1)[0])
        if not re.search(r"\b(roman|livre|recueil|pièce|piece|poème|poeme|conte|nouvelle|œuvre|oeuvre|essai|"
                         r"ouvrage|comédie|comedie|tragédie|tragedie|drame|récit|recit|traité|traite|fable|texte)\b",
                         intro.lower()):
            continue
        resume = ""
        m = re.search(r"\n==+\s*(Résumé|Intrigue|Argument|Synopsis|Histoire|L'histoire|Contenu|Présentation)[^=]*==+\n"
                      r"(.*?)(?=\n==[^=]|\Z)", texte, re.S | re.I)
        if m:
            resume = _nettoyer_wiki(re.sub(r"\n===+\s*([^=]+?)\s*===+\n", r"\n\n\1\n", m.group(2)))
        return {"intro": intro[:1800], "resume": resume[:6000], "url": page.get("fullurl", ""),
                "titre": page.get("title", c["title"])}
    return None


def resume_par_article(telecharger, url: str) -> dict | None:
    """Résumé depuis un article Wikipédia connu (lien donné par Wikidata)."""
    titre = urllib.parse.unquote(url.split("/wiki/", 1)[-1]).replace("_", " ")
    try:
        page = _api(telecharger, action="query", prop="extracts|info", explaintext=1, inprop="url",
                    titles=titre, redirects=1)["query"]["pages"][0]
    except Exception:
        return None
    texte = page.get("extract", "")
    if not texte:
        return None
    intro = _nettoyer_wiki(texte.split("\n==", 1)[0])
    resume = ""
    m = re.search(r"\n==+\s*(Résumé|Intrigue|Argument|Synopsis|Histoire|L'histoire|Contenu|Présentation)[^=]*==+\n"
                  r"(.*?)(?=\n==[^=]|\Z)", texte, re.S | re.I)
    if m:
        resume = _nettoyer_wiki(re.sub(r"\n===+\s*([^=]+?)\s*===+\n", r"\n\n\1\n", m.group(2)))
    return {"intro": intro[:1800], "resume": resume[:6000], "url": page.get("fullurl", url), "titre": page.get("title", titre)}


def enrichir_resumes(telecharger, livres: list[dict], cache: Path, maxi: int) -> dict[int, dict]:
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / "resumes.json"
    deja = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    sortie: dict[int, dict] = {}
    nouveaux = 0
    choisis = livres[:maxi] + [l for l in livres[maxi:] if l.get("frwiki")]
    for l in choisis:
        cle = str(l["id"])
        if cle not in deja and nouveaux >= MAX_NOUVEAUX_PAR_PASSAGE:
            continue  # le reste sera cherché lors des prochaines mises à jour
        if cle not in deja:
            if l.get("frwiki"):
                deja[cle] = resume_par_article(telecharger, l["frwiki"])
            else:
                deja[cle] = resume_wikipedia(telecharger, l["titre"], l["auteurs"][0] if l["auteurs"] else "")
            nouveaux += 1
            time.sleep(0.15)
            if nouveaux % 50 == 0:
                f.write_text(json.dumps(deja, ensure_ascii=False), encoding="utf-8")
                print(f"  résumés : {nouveaux} interrogés", flush=True)
        if deja[cle]:
            sortie[l["id"]] = deja[cle]
    f.write_text(json.dumps(deja, ensure_ascii=False), encoding="utf-8")
    return sortie


# ------------------------------------------------------- biographies d'auteurs
METIERS = re.compile(r"(écrivain|écrivaine|poète|poétesse|romancier|romancière|auteur|autrice|dramaturge|philosophe|"
                     r"historien|historienne|essayiste|moraliste|fabuliste|journaliste|conteur|conteuse|savant|"
                     r"mémorialiste|homme de lettres|femme de lettres|religieux|théologien|explorateur|naturaliste|"
                     r"astronome|mathématicien|homme politique|critique|chansonnier|traducteur)", re.I)


def bio_wikipedia(telecharger, nom: str, naissance, mort) -> dict | None:
    try:
        res = _api(telecharger, action="query", list="search", srsearch=f'intitle:"{nom}"', srlimit=5, srnamespace=0)
    except Exception:
        return None
    for c in res.get("query", {}).get("search", []):
        if _norm(re.sub(r"\s*\(.*\)$", "", c["title"])).strip() != _norm(nom).strip():
            continue
        try:
            page = _api(telecharger, action="query", prop="extracts|info", exintro=1, explaintext=1, inprop="url",
                        titles=c["title"], redirects=1)["query"]["pages"][0]
        except Exception:
            return None
        intro = _nettoyer_wiki(page.get("extract", ""))
        if not intro or "homonymie" in intro[:400].lower() or not METIERS.search(intro[:600]):
            continue
        # les dates doivent correspondre pour éviter les homonymes
        if mort and str(mort) not in intro[:500]:
            continue
        return {"bio": intro[:1500], "url": page.get("fullurl", ""), "titre": page.get("title", c["title"])}
    return None


def enrichir_bios(telecharger, auteurs: list[tuple[str, object, object]], cache: Path, maxi: int) -> dict[str, dict]:
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / "bios.json"
    deja = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    sortie, nouveaux = {}, 0
    for nom, naissance, mort in auteurs[:maxi]:
        if nom not in deja and nouveaux >= MAX_NOUVEAUX_PAR_PASSAGE:
            continue
        if nom not in deja:
            deja[nom] = bio_wikipedia(telecharger, nom, naissance, mort)
            nouveaux += 1
            time.sleep(0.15)
            if nouveaux % 50 == 0:
                f.write_text(json.dumps(deja, ensure_ascii=False), encoding="utf-8")
                print(f"  biographies : {nouveaux} interrogées", flush=True)
        if deja[nom]:
            sortie[nom] = deja[nom]
    f.write_text(json.dumps(deja, ensure_ascii=False), encoding="utf-8")
    return sortie
