import { initializeApp, getApps } from "https://www.gstatic.com/firebasejs/13.4.0/firebase-app.js";
import { getAuth, onAuthStateChanged, signInWithEmailAndPassword, signOut } from "https://www.gstatic.com/firebasejs/13.4.0/firebase-auth.js";

const config={apiKey:"AIzaSyCHrFPytJh3voKVEV1ZZdgcwTyOCl03dNY",authDomain:"lecture-entre-les-lignes.firebaseapp.com",projectId:"lecture-entre-les-lignes",appId:"1:876044393565:web:da359169bccbfc709081b4"};
const auth = getAuth(getApps()[0] || initializeApp(config));

(() => {
  "use strict";
  const connexion = document.querySelector("[data-admin-connexion]");
  const outils = document.querySelector("[data-admin-outils]");
  const ajouter = document.querySelector("[data-admin-ajouter]");
  const liste = document.querySelector("[data-admin-liste]");
  const etat = document.querySelector("[data-admin-etat]");
  const { sbUrl, sbCle } = document.body.dataset;


  async function administrer(compte, action, livre) {
    const jeton = await compte.getIdToken();
    const rep = await fetch(sbUrl + "/functions/v1/bouquilibre-admin", {
      method: "POST",
      headers: { Authorization: `Bearer ${jeton}`, "Content-Type": "application/json" },
      body: JSON.stringify({ action, livre }),
    });
    const resultat = await rep.json();
    if (!rep.ok) throw new Error(resultat.erreur || "La demande a échoué.");
    return resultat;
  }

  let catalogue;
  const chargerCatalogue = async () => {
    if (catalogue) return catalogue;
    const rep = await fetch("data/index-recherche.json");
    if (!rep.ok) throw new Error("Catalogue indisponible.");
    catalogue = new Map((await rep.json()).map(([id, titre, , , , slug, , pdf]) => [id, { titre, slug, pdf }]));
    return catalogue;
  };

  async function actualiser() {
    const rep = await fetch(sbUrl + "/rest/v1/bql_priorites_pdf?select=livre_id&order=ajoute.desc", {
      headers: { apikey: sbCle, Authorization: `Bearer ${sbCle}` },
    });
    if (!rep.ok) throw new Error("Impossible de charger la file de publication.");
    const [lignes, ouvrages] = await Promise.all([rep.json(), chargerCatalogue()]);
    liste.replaceChildren(...lignes.map(({ livre_id }) => {
      const ligne = document.createElement("li");
      const lien = document.createElement("a");
      const ouvrage = ouvrages.get(livre_id);
      lien.href = ouvrage ? `livre/${ouvrage.slug}.html` : `https://www.gutenberg.org/ebooks/${livre_id}`;
      lien.textContent = ouvrage?.titre || `Ouvrage nº ${livre_id}`;
      const statut = document.createElement("span");
      statut.textContent = ouvrage?.pdf ? " · PDF disponible" : ouvrage ? " · En attente de conversion" : " · Fiche absente du catalogue actuel";
      const retirer = document.createElement("button");
      retirer.type = "button";
      retirer.className = "bouton";
      retirer.textContent = "Retirer la priorité";
      retirer.addEventListener("click", async () => {
        retirer.disabled = true;
        try {
          await administrer(auth.currentUser, "retirer", livre_id);
          await actualiser();
          etat.textContent = "Priorité retirée.";
        } catch (erreur) {
          etat.textContent = erreur.message;
          retirer.disabled = false;
        }
      });
      ligne.append(lien, statut, retirer);
      return ligne;
    }));
  }

  onAuthStateChanged(auth, async (compte) => {
    connexion.hidden = false;
    outils.hidden = true;
    if (!compte) return;
    try {
      const { audience } = await administrer(compte, "verifier");
      await actualiser();
      if (auth.currentUser?.uid !== compte.uid) return;
      const compteur = outils.querySelector("[data-admin-audience]");
      compteur.hidden = !audience;
      if (audience) {
        const format = new Intl.NumberFormat("fr-FR");
        compteur.textContent = `${format.format(audience.sessions)} sessions · ${format.format(audience.lectures)} ouvertures de lecture · ${format.format(audience.telechargements)} clics de téléchargement`;
      }
      connexion.hidden = true;
      outils.hidden = false;
      etat.textContent = "";
    } catch (erreur) {
      etat.textContent = erreur.message;
    }
  });

  connexion.addEventListener("submit", async (event) => {
    event.preventDefault();
    const bouton = connexion.querySelector("button");
    bouton.disabled = true;
    try {
      await signInWithEmailAndPassword(auth, connexion.elements.email.value.trim(), connexion.elements.motDePasse.value);
      connexion.reset();
    } catch {
      etat.textContent = "Connexion impossible. Vérifie les identifiants de ton compte Bouquinote.";
    } finally {
      bouton.disabled = false;
    }
  });

  ajouter.addEventListener("submit", async (event) => {
    event.preventDefault();
    const bouton = ajouter.querySelector("button");
    bouton.disabled = true;
    try {
      await administrer(auth.currentUser, "ajouter", ajouter.elements.livre.valueAsNumber);
      ajouter.reset();
      await actualiser();
      etat.textContent = "Ouvrage ajouté à la file de publication.";
    } catch (erreur) {
      etat.textContent = erreur.message;
    } finally {
      bouton.disabled = false;
    }
  });

  document.querySelector("[data-admin-deconnexion]").addEventListener("click", async () => {
    try {
      await signOut(auth);
      etat.textContent = "Session terminée.";
    } catch {
      etat.textContent = "La déconnexion n’a pas abouti.";
    }
  });
})();
