"""Genres, sous-genres et règles de classement de Bouquilibre.

Chaque livre Gutenberg porte des « vedettes matière » (subjects, en anglais,
style Bibliothèque du Congrès) et des étagères (bookshelves). On cherche des
mots-clés dans ces champs puis dans le titre. La première règle qui correspond
l'emporte, d'où l'ordre : du plus précis au plus général.
"""
from __future__ import annotations

import re
import unicodedata

GENRES = {
    "fiction": {
        "nom": "Romans et fiction", "slug": "romans-et-fiction", "icone": "livre.svg", "image": "livre-paysage.jpg",
        "accroche": "Tout commence par une histoire.",
        "description": "Romans classiques, policiers, aventures, imaginaire et romans historiques libres de droits.",
        "sous_genres": ["Policier et mystère", "Aventure", "Imaginaire et science-fiction", "Roman historique",
                        "Roman d’amour", "Nouvelles", "Roman de mœurs", "Roman"],
    },
    "poesie": {
        "nom": "Poésie", "slug": "poesie", "icone": "constellation.svg", "image": "jardin-secret.jpg",
        "accroche": "Les mots qui chantent.",
        "description": "Recueils de poèmes, fables en vers et chansons des grands poètes français.",
        "sous_genres": ["Fables", "Poésie lyrique", "Poésie épique et chansons de geste", "Chansons", "Poésie"],
    },
    "theatre": {
        "nom": "Théâtre", "slug": "theatre", "icone": "rideau.svg", "image": "salon-suspendu.jpg",
        "accroche": "Que le rideau se lève.",
        "description": "Comédies, tragédies et drames du répertoire, de Molière à Rostand.",
        "sous_genres": ["Comédie", "Tragédie", "Drame", "Théâtre"],
    },
    "jeunesse": {
        "nom": "Jeunesse", "slug": "jeunesse", "icone": "cerfvolant.svg", "image": "soucoupes-pastel.jpg",
        "accroche": "Il était une fois…",
        "description": "Contes de fées, légendes et romans pour les jeunes lecteurs.",
        "sous_genres": ["Contes et légendes", "Romans jeunesse"],
    },
    "voyages": {
        "nom": "Voyages", "slug": "voyages", "icone": "carte.svg", "image": "train-fleuri.jpg",
        "accroche": "Partir sans bouger de chez soi.",
        "description": "Récits de voyage, explorations et découvertes du monde.",
        "sous_genres": ["Récits de voyage", "Explorations"],
    },
    "savoirs": {
        "nom": "Savoirs", "slug": "savoirs", "icone": "fiole.svg", "image": "ampoule-etoiles.jpg",
        "accroche": "Comprendre le monde.",
        "description": "Histoire, philosophie, sciences, arts et langue : les grands textes du savoir.",
        "sous_genres": ["Histoire", "Philosophie", "Sciences et techniques", "Arts et musique",
                        "Langue et littérature", "Droit et économie", "Savoirs"],
    },
    "societe": {
        "nom": "Vie et société", "slug": "vie-et-societe", "icone": "maisons.svg", "image": "conversation-sur-canape.jpg",
        "accroche": "Les autres, et nous.",
        "description": "Mémoires, correspondances, essais, politique et vie quotidienne d’autrefois.",
        "sous_genres": ["Mémoires et biographies", "Correspondances", "Essais et moralistes", "Politique",
                        "Cuisine et vie pratique", "Vie et société"],
    },
    "spiritualites": {
        "nom": "Spiritualités", "slug": "spiritualites", "icone": "bougie.svg", "image": "porte-du-jardin.jpg",
        "accroche": "Les grandes questions.",
        "description": "Textes religieux, mystiques et spirituels du domaine public.",
        "sous_genres": ["Textes religieux", "Mystique et spiritualité"],
    },
}

# (genre, sous-genre, motifs) – les motifs sont cherchés sans accents, en minuscules,
# dans les vedettes matière + étagères + titre.
REGLES = [
    ("jeunesse", "Contes et légendes", ["fairy tales", "folklore", "legends", "contes de fees", "conte de fee"]),
    ("poesie", "Fables", ["fables"]),
    ("jeunesse", "Romans jeunesse", ["juvenile fiction", "children's stories", "children's literature",
                                     "jeunesse", "enfants"]),
    ("fiction", "Policier et mystère", ["detective", "mystery", "crime", "policier", "arsene lupin", "rouletabille",
                                        "fantomas", "sherlock", "murder"]),
    ("fiction", "Imaginaire et science-fiction", ["science fiction", "fantasy", "fantastic", "fantastique",
                                                  "ghost", "horror", "supernatural", "imaginary voyages",
                                                  "voyages imaginaires", "utopia", "vampires"]),
    ("fiction", "Aventure", ["adventure", "sea stories", "pirates", "western", "aventure", "robinsonades"]),
    ("fiction", "Roman historique", ["historical fiction", "history -- fiction", "roman historique"]),
    ("fiction", "Roman d’amour", ["love stories", "romance", "amour"]),
    ("fiction", "Nouvelles", ["short stories", "nouvelles", "contes et nouvelles"]),
    ("theatre", "Tragédie", ["tragedies", "tragedy", "tragedie"]),
    ("theatre", "Comédie", ["comedies", "comedy", "comedie", "farce", "vaudeville"]),
    ("theatre", "Drame", ["drama", "drame", "plays", "theatre", "theater"]),
    ("poesie", "Poésie épique et chansons de geste", ["epic poetry", "chansons de geste", "epopee"]),
    ("poesie", "Chansons", ["songs", "chansons"]),
    ("poesie", "Poésie lyrique", ["poetry", "poems", "poesie", "poesies", "poemes", "sonnets", "odes", "ballades"]),
    ("voyages", "Explorations", ["discovery and exploration", "explorers", "exploration"]),
    ("voyages", "Récits de voyage", ["description and travel", "voyages and travels", "travel", "voyage"]),
    ("spiritualites", "Textes religieux", ["bible", "sermons", "catholic church", "christianity", "theology",
                                           "koran", "coran", "evangile", "religion", "prayers", "saints"]),
    ("spiritualites", "Mystique et spiritualité", ["mysticism", "spiritual", "occultism", "spiritisme", "mystique"]),
    ("societe", "Correspondances", ["correspondence", "letters", "lettres de", "correspondance"]),
    ("societe", "Mémoires et biographies", ["biography", "memoirs", "autobiography", "memoires", "souvenirs",
                                            "journal", "diaries"]),
    ("societe", "Cuisine et vie pratique", ["cooking", "cookery", "cuisine", "gardening", "etiquette",
                                            "home economics", "manners and customs"]),
    ("societe", "Politique", ["politics", "political", "socialism", "anarchism", "politique",
                              "government"]),
    ("savoirs", "Philosophie", ["philosophy", "ethics", "philosophie", "pensees", "morale", "psychology"]),
    ("societe", "Essais et moralistes", ["essays", "essais", "maxims", "aphorisms", "maximes", "caracteres"]),
    ("savoirs", "Histoire", ["history", "histoire", "war", "guerre", "napoleon", "middle ages", "antiquities",
                             "chronicles", "chroniques"]),
    ("savoirs", "Sciences et techniques", ["science", "mathematics", "physics", "chemistry", "astronomy", "natural history",
                                           "medicine", "botany", "zoology", "geology", "technology", "agriculture",
                                           "sciences"]),
    ("savoirs", "Arts et musique", ["art", "music", "painting", "architecture", "musique", "peinture"]),
    ("savoirs", "Langue et littérature", ["language", "grammar", "dictionaries", "criticism", "literature -- history",
                                          "rhetoric", "langue", "grammaire"]),
    ("savoirs", "Droit et économie", ["law", "economics", "economy", "commerce", "droit", "economie"]),
    ("societe", "Vie et société", ["social", "women", "society", "education", "societe", "femmes"]),
    ("fiction", "Roman de mœurs", ["manners and customs -- fiction", "domestic fiction", "psychological fiction",
                                   "social life and customs -- fiction", "moeurs"]),
    ("fiction", "Roman", ["fiction", "novel", "roman", "romans", "literature"]),
]


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", t)


def _contient(texte: str, motif: str) -> bool:
    return re.search(r"(?<![a-z])" + re.escape(motif) + r"(?![a-z])", texte) is not None


def classer(titre: str, sujets: list[str], etageres: list[str]) -> tuple[str, str]:
    meta = _norm(" | ".join(sujets + etageres))
    tit = _norm(titre)
    sujets_n = [_norm(s) for s in sujets]
    # Une œuvre de fiction (« ... -- Fiction ») reste dans les rayons de fiction,
    # même si ses sujets parlent d'histoire ou de politique.
    if any(s.endswith("fiction") or "fiction --" in s for s in sujets_n):
        regles_fiction = [r for r in REGLES if r[0] in ("fiction", "jeunesse")]
        for genre, sous_genre, motifs in regles_fiction:
            if sous_genre in ("Roman", "Roman de mœurs"):
                continue
            if any(_contient(meta, m) for m in motifs):
                return genre, sous_genre
        if any("history" in s and "fiction" in s for s in sujets_n):
            return "fiction", "Roman historique"
        if any(_contient(meta, m) for m in REGLES[-2][2]):
            return "fiction", "Roman de mœurs"
        return "fiction", "Roman"
    # 1) d'abord les métadonnées de bibliothèque, fiables
    for genre, sous_genre, motifs in REGLES:
        if any(_contient(meta, m) for m in motifs):
            return genre, sous_genre
    # 2) sinon le titre
    for genre, sous_genre, motifs in REGLES:
        if any(_contient(tit, m) for m in motifs):
            return genre, sous_genre
    return "fiction", "Roman"
