# Bouquilibre

Bibliothèque en ligne de livres **en français et libres de droits en France**, classés par genre et sous-genre.
Petite sœur de [Bouquinote](https://github.com/POTIERbiblio-com/Bouquinote), avec la même direction artistique.

Site : https://potierbiblio-com.github.io/BouquiLibre/

## Ce que fait le site
- une page par livre (lire en ligne, EPUB, Kindle, texte, PDF via la liseuse), optimisée pour Google (données structurées `Book`, sitemap, fil d'Ariane) ;
- 8 genres et une trentaine de sous-genres, une page par auteur ;
- une liseuse intégrée pour les livres les plus lus : sommaire, taille du texte, fond clair, sépia ou sombre, reprise automatique, export PDF ;
- recherche instantanée, titres les plus recherchés, liste « à lire plus tard » sans compte ;
- installable comme une appli sur téléphone ;
- mesure d'audience sans cookie (GoatCounter) : visites, lectures, téléchargements.

## Comment les livres sont vérifiés
Le catalogue français du Projet Gutenberg est relu chaque lundi. Un livre n'est gardé que si **la date de décès de chaque auteur, traducteur et autre contributeur identifié satisfait au filtre de 70 ans** (règle française). Règles dans `scripts/build.py`, classement dans
`scripts/genres.py`, tests dans `tests/`.

## Réglages (`config.json`)
- `goatcounter` : ton code GoatCounter (ex. `bouquilibre`) pour compter les visites et téléchargements ;
- `google_site_verification` : le code donné par Google Search Console ;
- `nb_livres_lisibles` : nombre de livres lisibles directement sur le site.

## Construire en local
```
python3 -m unittest discover -s tests
python3 scripts/build.py --fixture tests/fixtures/catalogue.json --textes tests/fixtures/textes   # sans réseau
python3 scripts/build.py                                                                          # catalogue réel
```
Les PDF sont générés à partir du texte Gutenberg ou du texte extrait de l’EPUB, lorsque nécessaire. Un échec de conversion n’ajoute pas de PDF au compteur du site.
Depuis Mon espace → Administration, le compte administrateur de Bouquinote peut demander de traiter en priorité un ouvrage du catalogue Gutenberg. Le prochain build applique les mêmes vérifications de droits et de disponibilité à ces demandes.

La publication est automatique avec GitHub Actions (`.github/workflows/publier.yml`).
