(() => {
  "use strict";
  const connexion = document.querySelector("[data-admin-connexion]");
  const outils = document.querySelector("[data-admin-outils]");
  const ajouter = document.querySelector("[data-admin-ajouter]");
  const liste = document.querySelector("[data-admin-liste]");
  const etat = document.querySelector("[data-admin-etat]");
  const { sbUrl, sbCle } = document.body.dataset;
  let jeton = sessionStorage.getItem("bql-admin-jeton");

  async function requete(chemin, options = {}, autorisation = jeton || sbCle) {
    const rep = await fetch(sbUrl + chemin, {
      ...options,
      headers: { apikey: sbCle, Authorization: `Bearer ${autorisation}`, "Content-Type": "application/json" },
    });
    if (!rep.ok) throw new Error("La demande a échoué (" + rep.status + ").");
    return rep.status === 204 || !rep.headers.get("content-type")?.includes("application/json") ? null : rep.json();
  }

  async function actualiser() {
    const lignes = await requete("/rest/v1/bql_priorites_pdf?select=livre_id&order=ajoute.desc");
    liste.replaceChildren(...lignes.map(({ livre_id }) => {
      const ligne = document.createElement("li");
      const lien = document.createElement("a");
      lien.href = `https://www.gutenberg.org/ebooks/${livre_id}`;
      lien.textContent = `Ouvrage nº ${livre_id}`;
      const retirer = document.createElement("button");
      retirer.type = "button";
      retirer.className = "bouton";
      retirer.textContent = "Retirer la priorité";
      retirer.addEventListener("click", async () => {
        retirer.disabled = true;
        try {
          await requete(`/rest/v1/bql_priorites_pdf?livre_id=eq.${livre_id}`, { method: "DELETE" });
          await actualiser();
          etat.textContent = "Priorité retirée.";
        } catch (erreur) {
          etat.textContent = erreur.message;
          retirer.disabled = false;
        }
      });
      ligne.append(lien, retirer);
      return ligne;
    }));
  }

  const retour = new URLSearchParams(location.hash.slice(1));
  if (retour.has("access_token")) {
    jeton = retour.get("access_token");
    history.replaceState(null, "", location.pathname + location.search);
  }
  async function verifier() {
    if (!jeton) return;
    try {
      const permis = await requete("/rest/v1/rpc/bql_est_admin", { method: "POST", body: "{}" });
      if (!permis) throw new Error("Ce compte n’a pas accès à l’administration.");
      sessionStorage.setItem("bql-admin-jeton", jeton);
      await actualiser();
      connexion.hidden = true;
      outils.hidden = false;
    } catch (erreur) {
      sessionStorage.removeItem("bql-admin-jeton");
      jeton = null;
      etat.textContent = erreur.message;
    }
  }

  connexion.addEventListener("submit", async (event) => {
    event.preventDefault();
    const bouton = connexion.querySelector("button");
    bouton.disabled = true;
    try {
      const redirection = new URL(location.pathname, location.origin);
      await requete(`/auth/v1/otp?redirect_to=${encodeURIComponent(redirection.href)}`, {
        method: "POST",
        body: JSON.stringify({ email: connexion.elements.email.value.trim(), create_user: true }),
      }, sbCle);
      etat.textContent = "Consulte ta messagerie pour ouvrir le lien de connexion.";
    } catch (erreur) {
      etat.textContent = erreur.message;
    } finally {
      bouton.disabled = false;
    }
  });

  ajouter.addEventListener("submit", async (event) => {
    event.preventDefault();
    const bouton = ajouter.querySelector("button");
    bouton.disabled = true;
    try {
      await requete("/rest/v1/bql_priorites_pdf", {
        method: "POST",
        body: JSON.stringify({ livre_id: ajouter.elements.livre.valueAsNumber }),
      });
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
    try { await requete("/auth/v1/logout", { method: "POST" }); }
    catch (erreur) { etat.textContent = erreur.message; }
    sessionStorage.removeItem("bql-admin-jeton");
    jeton = null;
    outils.hidden = true;
    connexion.hidden = false;
  });
  verifier();
})();
