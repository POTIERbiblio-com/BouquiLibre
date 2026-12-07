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
            [{"name": "Homère", "birth_year": -800, "death_year": -730}],
            [{"name": "Jaccottet", "birth_year": 1925, "death_year": 2021}]))
        self.assertFalse(ok)

    def test_date_de_contributeur_manquante(self):
        livre = self.livre([{"name": "Hugo", "birth_year": 1802, "death_year": 1885}])
        livre["contributors"] = [{"name": "Illustrateur", "birth_year": None, "death_year": None}]
        self.assertFalse(build.libre_en_france(livre)[0])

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


class Epub(unittest.TestCase):
    def test_epub_dans_ordre_de_lecture(self):
        import io
        import zipfile
        donnees = io.BytesIO()
        with zipfile.ZipFile(donnees, "w") as livre:
            livre.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OPS/livre.opf"/></rootfiles></container>')
            livre.writestr("OPS/livre.opf", """<package><manifest>
                <item id="c2" href="ch2.xhtml" media-type="application/xhtml+xml"/>
                <item id="c1" href="ch%201.xhtml" media-type="application/xhtml+xml"/>
                </manifest><spine><itemref idref="c1"/><itemref idref="c2"/></spine></package>""")
            livre.writestr("OPS/ch2.xhtml", "<p>Chapitre deux.</p>")
            livre.writestr("OPS/ch 1.xhtml", "<head><title>Non imprimé</title></head><h1>Chapitre un.</h1>")
        self.assertEqual(build.texte_epub(donnees.getvalue()), "Chapitre un.\n\nChapitre deux.")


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
            accueil = (Path(d) / "index.html").read_text()
            self.assertNotIn("data-reprendre", accueil)
            self.assertIn("carrousel-livres", accueil)
            self.assertIn('class="coin-pdf"', accueil)
            self.assertTrue((Path(d) / "administration.html").exists())
            self.assertTrue((Path(d) / "sitemap.xml").exists())
            import gzip
            dossier_liseuse = Path(d) / "lire"
            liseuse = next(dossier_liseuse.glob("*.html"))
            texte = liseuse.with_suffix(".bql")
            self.assertIn(f'data-texte-src="{texte.name}"', liseuse.read_text())
            self.assertIn('data-p=', gzip.decompress(texte.read_bytes()).decode())
            self.assertGreater(nb, len(livres))


if __name__ == "__main__":
    unittest.main()
