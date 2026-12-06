import json, sys, unittest
from pathlib import Path
RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "scripts"))
import build  # noqa: E402
from genres import classer  # noqa: E402


class DomainePublic(unittest.TestCase):
    def livre(self, auteurs, traducteurs=()):
        return {"authors": list(auteurs), "translators": list(traducteurs)}

    def test_auteur_mort_depuis_longtemps(self):
        self.assertTrue(build.libre_en_france(self.livre([{"name": "Hugo", "birth_year": 1802, "death_year": 1885}]))[0])

    def test_auteur_trop_recent(self):
        self.assertFalse(build.libre_en_france(self.livre([{"name": "Camus", "birth_year": 1913, "death_year": 1960}]))[0])

    def test_limite_exacte(self):
        mort = build.ANNEE_MORT_MAX
        self.assertTrue(build.libre_en_france(self.livre([{"name": "X", "birth_year": 1880, "death_year": mort}]))[0])
        self.assertFalse(build.libre_en_france(self.livre([{"name": "X", "birth_year": 1880, "death_year": mort + 1}]))[0])

    def test_traducteur_recent(self):
        ok, raison = build.libre_en_france(self.livre(
            [{"name": "Homère", "birth_year": None, "death_year": None}],
            [{"name": "Jaccottet", "birth_year": 1925, "death_year": 2021}]))
        self.assertFalse(ok)

    def test_sans_auteur(self):
        self.assertFalse(build.libre_en_france(self.livre([]))[0])


class Classement(unittest.TestCase):
    def test_policier(self):
        self.assertEqual(classer("Arsène Lupin", ["Detective and mystery stories, French"], []), ("fiction", "Policier et mystère"))

    def test_roman_historique(self):
        self.assertEqual(classer("Le rouge et le noir", ["France -- History -- 1815-1830 -- Fiction"], []), ("fiction", "Roman historique"))

    def test_fables(self):
        self.assertEqual(classer("Fables", ["Fables, French"], []), ("poesie", "Fables"))

    def test_comedie(self):
        self.assertEqual(classer("Le misanthrope", ["French drama (Comedy)"], []), ("theatre", "Comédie"))

    def test_voyage(self):
        self.assertEqual(classer("Voyage en Orient", ["Middle East -- Description and travel"], []), ("voyages", "Récits de voyage"))

    def test_histoire(self):
        self.assertEqual(classer("Histoire", ["France -- History -- Revolution, 1789-1799"], []), ("savoirs", "Histoire"))


class Construction(unittest.TestCase):
    def test_site_complet(self):
        import tempfile
        brut = json.loads((RACINE / "tests/fixtures/catalogue.json").read_text(encoding="utf-8"))
        livres, rejets = build.normaliser(brut)
        ids = {l["id"] for l in livres}
        self.assertNotIn(57000, ids)   # Camus
        self.assertNotIn(58000, ids)   # traducteur récent
        self.assertNotIn(59000, ids)   # sans auteur
        textes = {17489: build.nettoyer_texte((RACINE / "tests/fixtures/textes/17489.txt").read_text())}
        self.assertNotIn("PROJECT GUTENBERG", textes[17489])
        with tempfile.TemporaryDirectory() as d:
            stats, nb = build.construire(livres, rejets, textes, Path(d))
            self.assertTrue((Path(d) / "index.html").exists())
            self.assertTrue((Path(d) / "sitemap.xml").exists())
            self.assertTrue(any((Path(d) / "lire").iterdir()))
            self.assertGreater(nb, len(livres))


if __name__ == "__main__":
    unittest.main()
