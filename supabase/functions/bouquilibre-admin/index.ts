import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { createClient } from "npm:@supabase/supabase-js@2";

const origine = "https://potierbiblio-com.github.io";
const serviceBouquinote = "https://cezgcoaokwuobipwfffa.supabase.co/functions/v1/secure-account";
const cors = {
  "Access-Control-Allow-Origin": origine,
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "authorization, content-type",
};
const json = (contenu: object, status = 200) =>
  Response.json(contenu, { status, headers: cors });

Deno.serve(async (requete: Request) => {
  if (requete.method === "OPTIONS") return new Response(null, { headers: cors });
  if (requete.method !== "POST") return json({ erreur: "Méthode non autorisée." }, 405);
  const authorization = requete.headers.get("Authorization");
  if (!authorization?.startsWith("Bearer ")) return json({ erreur: "Connexion requise." }, 401);

  try {
    const verification = await fetch(serviceBouquinote, {
      method: "POST",
      headers: { authorization, "Content-Type": "application/json" },
      body: JSON.stringify({ action: "quentin-workspace" }),
      signal: AbortSignal.timeout(8000),
    });
    if (verification.status >= 500) return json({ erreur: "Connexion indisponible." }, 502);
    if (!verification.ok || (await verification.json()).quentin !== true) {
      return json({ erreur: "Ce compte ne peut pas administrer le catalogue." }, 403);
    }
    const { action, livre } = await requete.json();
    const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, {
      auth: { persistSession: false },
    });
    if (action === "verifier") {
      const { data } = await db.rpc("bql_statistiques_admin");
      return json({ ok: true, audience: data });
    }
    if (!["ajouter", "retirer"].includes(action) || !Number.isInteger(livre) || livre < 1 || livre > 2147483647) {
      return json({ erreur: "Indique un numéro d’ouvrage Gutenberg valide." }, 400);
    }
    const priorites = db.from("bql_priorites_pdf");
    const { error } = action === "ajouter"
      ? await priorites.upsert({ livre_id: livre }, { ignoreDuplicates: true })
      : await priorites.delete().eq("livre_id", livre);
    if (error) return json({ erreur: "Impossible de modifier la file de publication." }, 500);
    return json({ ok: true });
  } catch {
    return json({ erreur: "Service d’administration indisponible." }, 502);
  }
});
