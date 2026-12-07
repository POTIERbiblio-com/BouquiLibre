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

# Illustration, pictogramme et accroche de chaque sous-genre (cartes en collage, comme Bouquinote)
SOUS_GENRES = {
    "Policier et mystère": ("visage-frisson.jpg", "empreinte.svg", "Qui a fait le coup ?"),
    "Aventure": ("aventure-nocturne.jpg", "carte.svg", "Larguer les amarres."),
    "Imaginaire et science-fiction": ("soucoupes-pastel.jpg", "orbite.svg", "Ailleurs, demain, autrement."),
    "Roman historique": ("salon-suspendu.jpg", "sablier.svg", "Le passé raconté."),
    "Roman d’amour": ("jardin-secret.jpg", "enveloppe.svg", "Cœurs battants."),
    "Nouvelles": ("revue-ouverte.jpg", "feuille.svg", "Des histoires courtes."),
    "Roman de mœurs": ("conversation-sur-canape.jpg", "portrait.svg", "La société au microscope."),
    "Roman": ("livre-paysage.jpg", "livre.svg", "Les grands romans."),
    "Fables": ("regard-curieux.jpg", "bulle.svg", "La morale de l’histoire."),
    "Poésie lyrique": ("ampoule-etoiles.jpg", "constellation.svg", "Le chant de l’âme."),
    "Poésie épique et chansons de geste": ("porte-du-jardin.jpg", "vitrail.svg", "Héros et épopées."),
    "Chansons": ("appel-retro.jpg", "disque.svg", "À fredonner."),
    "Poésie": ("lecture-dans-fauteuil.jpg", "spirale.svg", "Des vers pour tous."),
    "Comédie": ("joie-retro.jpg", "rideau.svg", "Rire au théâtre."),
    "Tragédie": ("visage-masque.jpg", "oeil.svg", "Destins funestes."),
    "Drame": ("etonnement-retro.jpg", "bulle.svg", "Coups de théâtre."),
    "Théâtre": ("cabine-rose.jpg", "rideau.svg", "Sur les planches."),
    "Contes et légendes": ("tiroir-imaginaire.jpg", "cerfvolant.svg", "Il était une fois…"),
    "Romans jeunesse": ("carnet-sur-roues.jpg", "fusee.svg", "Pour grandir en lisant."),
    "Récits de voyage": ("train-fleuri.jpg", "carte.svg", "Carnets de route."),
    "Explorations": ("tele-dans-jardin.jpg", "montagne.svg", "Terres inconnues."),
    "Histoire": ("papier-magazine.jpg", "sablier.svg", "Ce qui s’est passé."),
    "Philosophie": ("portrait-tasse.jpg", "question.svg", "Penser le monde."),
    "Sciences et techniques": ("carnet-geant.jpg", "fiole.svg", "Comprendre comment ça marche."),
    "Arts et musique": ("portrait-bulle.jpg", "pellicule.svg", "Le beau sous toutes ses formes."),
    "Langue et littérature": ("lecteur-journal.jpg", "crayon.svg", "Les mots et les livres."),
    "Droit et économie": ("ruban-magazine.jpg", "presse.svg", "Règles et richesses."),
    "Savoirs": ("carnets-et-monde.jpg", "plan.svg", "Curiosités en tout genre."),
    "Mémoires et biographies": ("portrait-tele.jpg", "portrait.svg", "Des vies racontées."),
    "Correspondances": ("telephone-rose.jpg", "enveloppe.svg", "Lettres d’autrefois."),
    "Essais et moralistes": ("a-l-ecoute.jpg", "bulle.svg", "Réfléchir sur l’humain."),
    "Politique": ("chuchotement.jpg", "micro.svg", "Le pouvoir en débat."),
    "Cuisine et vie pratique": ("amitie-illustration.jpg", "feuille.svg", "Recettes et savoir-vivre."),
    "Vie et société": ("telephone-pastel.jpg", "maisons.svg", "La vie d’avant."),
    "Textes religieux": ("porte-du-jardin.jpg", "bougie.svg", "Les textes sacrés."),
    "Mystique et spiritualité": ("ampoule-etoiles.jpg", "constellation.svg", "Au-delà du visible."),
}

# (genre, sous-genre, motifs) – les motifs sont cherchés sans accents, en minuscules,
# dans les vedettes matière + étagères + titre.
REGLES = [
    ("jeunesse", "Contes et légendes", ["fairy tales", "folklore", "legends", "contes de fees", "conte de fee", "conte", "contes", "legende", "conte merveilleux"]),
    ("poesie", "Fables", ["fables"]),
    ("jeunesse", "Romans jeunesse", ["juvenile fiction", "children's stories", "children's literature",
                                     "jeunesse", "enfants"]),
    ("fiction", "Policier et mystère", ["detective", "mystery", "crime", "policier", "arsene lupin", "rouletabille",
                                        "fantomas", "sherlock", "murder"]),
    ("fiction", "Imaginaire et science-fiction", ["science fiction", "fantasy", "fantastic", "fantastique", "science-fiction", "merveilleux",
                                                  "ghost", "horror", "supernatural", "imaginary voyages",
                                                  "voyages imaginaires", "utopia", "vampires"]),
    ("fiction", "Aventure", ["adventure", "sea stories", "pirates", "western", "aventure", "aventures", "robinsonades", "roman d aventures"]),
    ("fiction", "Roman historique", ["historical fiction", "history -- fiction", "roman historique"]),
    ("fiction", "Roman d’amour", ["love stories", "romance", "amour"]),
    ("fiction", "Nouvelles", ["short stories", "nouvelles", "nouvelle", "contes et nouvelles", "recueil de nouvelles"]),
    ("theatre", "Tragédie", ["tragedies", "tragedy", "tragedie"]),
    ("theatre", "Comédie", ["comedies", "comedy", "comedie", "farce", "vaudeville"]),
    ("theatre", "Drame", ["drama", "drame", "plays", "theatre", "theater", "piece de theatre", "oeuvre dramatique"]),
    ("poesie", "Poésie épique et chansons de geste", ["epic poetry", "chansons de geste", "epopee"]),
    ("poesie", "Chansons", ["songs", "chansons"]),
    ("poesie", "Poésie lyrique", ["poetry", "poems", "poesie", "poesies", "poemes", "poeme", "sonnets", "sonnet", "odes", "ballades", "recueil de poemes", "elegie"]),
    ("voyages", "Explorations", ["discovery and exploration", "explorers", "exploration"]),
    ("voyages", "Récits de voyage", ["description and travel", "voyages and travels", "travel", "voyage"]),
    ("spiritualites", "Textes religieux", ["bible", "sermons", "catholic church", "christianity", "theology",
                                           "koran", "coran", "evangile", "religion", "prayers", "saints"]),
    ("spiritualites", "Mystique et spiritualité", ["mysticism", "spiritual", "occultism", "spiritisme", "mystique"]),
    ("societe", "Correspondances", ["correspondence", "letters", "lettres de", "correspondance"]),
    ("societe", "Mémoires et biographies", ["biography", "memoirs", "autobiography", "memoires", "souvenirs", "biographie", "autobiographie",
                                            "journal", "diaries"]),
    ("societe", "Cuisine et vie pratique", ["cooking", "cookery", "cuisine", "gardening", "etiquette",
                                            "home economics", "manners and customs"]),
    ("societe", "Politique", ["politics", "political", "socialism", "anarchism", "politique",
                              "government"]),
    ("savoirs", "Philosophie", ["philosophy", "ethics", "philosophie", "pensees", "morale", "psychology", "traite philosophique"]),
    ("societe", "Essais et moralistes", ["essays", "essais", "essai", "maxims", "aphorisms", "maximes", "caracteres", "pamphlet"]),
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


# Mise en scène des pages de sous-genre (comme les rayons de Bouquinote) :
# (étiquette, description, légende manuscrite, 2e photo du collage)
SCENES = {
    "Policier et mystère": ("Dossier n° 07", "Enquêtes, indices et coupables à démasquer : les grands détectives d’avant Agatha Christie.", "Tu as vu ce que j’ai vu ?", "appel-inquiet.jpg"),
    "Aventure": ("Carnet de bord", "Îles lointaines, trésors cachés et mers déchaînées : des histoires pour partir loin.", "Cap à l’ouest !", "voyage-etoile.jpg"),
    "Imaginaire et science-fiction": ("Transmission n° 3", "Machines extraordinaires, mondes inconnus et voyages impossibles : l’imaginaire des pionniers.", "Ailleurs, c’est par ici", "papier-etoiles.jpg"),
    "Roman historique": ("Il était une fois", "Révolutions, rois et mousquetaires : l’Histoire racontée comme un roman.", "Tout a commencé en 1789…", "journal-retro.jpg"),
    "Roman d’amour": ("Lettres d’amour", "Passions, rencontres et cœurs brisés : les grandes histoires d’amour de la littérature.", "Je t’écris ce soir…", "confidences-lilas.jpg"),
    "Nouvelles": ("Lecture express", "Des histoires courtes à lire d’une traite, entre deux trains ou avant de dormir.", "Une histoire, un café", "lunettes-retro.jpg"),
    "Roman de mœurs": ("Chronique sociale", "Ambitions, mariages et scandales : la société du XIXe siècle observée de près.", "Tu connais la nouvelle ?", "mode-rose.jpg"),
    "Roman": ("Grands classiques", "Les romans qui ont fait la littérature, à lire et relire.", "Encore un chapitre…", "larmes-vintage.jpg"),
    "Fables": ("Morale du jour", "Le corbeau, le renard et toute la ménagerie : des fables qui en disent long.", "La raison du plus fort…", "surprise-vintage.jpg"),
    "Poésie lyrique": ("Recueil intime", "Des vers pour dire l’amour, le temps qui passe et la mélancolie.", "Lis-le à voix haute", "papier-etoiles.jpg"),
    "Poésie épique et chansons de geste": ("Chant héroïque", "Chevaliers, batailles et légendes : la poésie des héros.", "Roland sonne du cor", "masque-ruban.jpg"),
    "Chansons": ("Face A", "Les chansons et refrains d’autrefois, à fredonner.", "La la la…", "megaphone.jpg"),
    "Poésie": ("Petits poèmes", "Des poèmes de toutes les époques, pour tous les jours.", "Un vers, un sourire", "confidences-lilas.jpg"),
    "Comédie": ("Lever de rideau", "Valets rusés, maîtres ridicules et quiproquos : rire avec Molière et les autres.", "Rideau !", "surprise-rose.jpg"),
    "Tragédie": ("Acte V", "Passions fatales et destins tragiques : le grand théâtre classique.", "Ô rage, ô désespoir !", "television-masque.jpg"),
    "Drame": ("Coup de théâtre", "Panaches, trahisons et retournements : le drame romantique.", "C’est un roc !", "frisson-rose.jpg"),
    "Théâtre": ("Sur les planches", "Pièces de théâtre à lire ou à jouer.", "À toi la réplique", "television-masque.jpg"),
    "Contes et légendes": ("Il était une fois", "Fées, ogres et princesses : les contes de notre enfance, dans leur version d’origine.", "Et ils vécurent heureux…", "surprise-vintage.jpg"),
    "Romans jeunesse": ("Bibliothèque rose", "Des romans pour les jeunes lecteurs et les grands enfants.", "Encore une page !", "mode-rose.jpg"),
    "Récits de voyage": ("Carte postale", "Les voyageurs d’autrefois racontent leurs découvertes.", "Bons baisers de…", "voyage-etoile.jpg"),
    "Explorations": ("Expédition", "Pôles, déserts et terres inconnues : les grandes explorations.", "Terre en vue !", "appel-inquiet.jpg"),
    "Histoire": ("Archives", "Les grands récits de l’Histoire de France et du monde.", "Note la date !", "journal-retro.jpg"),
    "Philosophie": ("Grande question", "Penser, douter, raisonner : les textes fondateurs de la philosophie.", "Je pense, donc…", "lunettes-retro.jpg"),
    "Sciences et techniques": ("Laboratoire", "Découvertes, inventions et curiosités scientifiques d’autrefois.", "Eurêka !", "papier-etoiles.jpg"),
    "Arts et musique": ("Atelier d’artiste", "Peinture, musique et architecture racontées par ceux qui les aimaient.", "Que c’est beau…", "masque-ruban.jpg"),
    "Langue et littérature": ("Salle de lecture", "Grammaire, critique et histoire des lettres françaises.", "Un mot, une histoire", "journal-retro.jpg"),
    "Droit et économie": ("Grand livre", "Lois, commerce et richesses : les idées qui ont façonné la société.", "Tout se compte", "lunettes-retro.jpg"),
    "Savoirs": ("Cabinet de curiosités", "Des livres pour apprendre un peu de tout.", "Le savais-tu ?", "surprise-vintage.jpg"),
    "Mémoires et biographies": ("Album de vie", "Des vies racontées par celles et ceux qui les ont vécues.", "Souvenirs, souvenirs", "larmes-vintage.jpg"),
    "Correspondances": ("Courrier du cœur", "Lettres d’écrivains, d’amis et d’amoureux.", "Chère amie,", "confidences-lilas.jpg"),
    "Essais et moralistes": ("Réflexions", "Maximes, essais et portraits pour réfléchir sur l’humain.", "À méditer…", "lunettes-retro.jpg"),
    "Politique": ("Tribune", "Idées, combats et débats qui ont changé la société.", "Prends la parole !", "megaphone.jpg"),
    "Cuisine et vie pratique": ("Recettes de grand-mère", "Cuisine, jardin et savoir-vivre d’autrefois.", "À table !", "surprise-rose.jpg"),
    "Vie et société": ("Faits de société", "La vie quotidienne et les grands sujets de société d’hier.", "C’était comment avant ?", "mode-rose.jpg"),
    "Textes religieux": ("Textes sacrés", "Bibles, sermons et textes religieux du domaine public.", "En silence", "papier-etoiles.jpg"),
    "Mystique et spiritualité": ("Au-delà", "Mystiques, spirites et chercheurs de sens.", "Et si…", "television-masque.jpg"),
}
