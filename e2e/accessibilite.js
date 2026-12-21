/* Contrôle automatique d'accessibilité (axe-core) de 15 pages, à 1280 et à 800 px de large, avec Playwright et
   Chromium. Échoue au moindre défaut « grave » ou « critique ».

   Lancé par l'intégration continue (travail « e2e »). Sur une copie locale seulement (jamais sur le vrai site) :
     (cd e2e && npm ci --ignore-scripts)
     SENIORS_ENV=dev SENIORS_DB_NAME=seniors_e2e .venv/bin/python manage.py seed_demo
     SENIORS_ENV=dev SENIORS_DB_NAME=seniors_e2e .venv/bin/python manage.py preparer_e2e --env-fichier /tmp/e2e.env   # session administrateur
     SENIORS_ENV=dev SENIORS_DB_NAME=seniors_e2e .venv/bin/python manage.py runserver 8000
     set -a; . /tmp/e2e.env; set +a; SENIORS_URL=http://localhost:8000 node e2e/accessibilite.js

   Le compte de la session doit être administrateur pour voir toutes les pages. Les deux pages de la liste qui portent
   un identifiant (une séance, une fiche participant) sont trouvées par le premier lien de la page parente. */
'use strict';

const fs = require('fs');
const { chromium } = require('playwright');

const BASE = process.env.SENIORS_URL || 'http://localhost:8000';
const AXE = fs.readFileSync(process.env.AXE || require.resolve('axe-core/axe.min.js'), 'utf8');
const LARGEURS = [1280, 800];
const IMPACTS = ['serious', 'critical'];

// Page publique ou page d'un agent connecté ; « cherche » : lien à suivre pour atteindre une page à identifiant.
const PAGES = [
  '/accueil/', '/activites/', { cherche: ['/activites/', 'a[href*="/activites/seance/"]'] },
  '/participants/', { cherche: ['/participants/', 'a[href*="/participants/fiche/"]'] },
  '/participants/absences-repetees/', '/participants/a-contacter/', '/statistiques/', '/administration/',
  '/administration/parametres/', '/administration/journal/', '/administration/activites/', '/aide/',
  '/accessibilite/', '/vos-donnees/',
];

async function adresse(page, entree) {
  if (typeof entree === 'string') return entree;
  await page.goto(BASE + entree.cherche[0]);
  const lien = await page.locator(entree.cherche[1]).first().getAttribute('href');
  if (!lien) throw new Error(`Aucun lien ${entree.cherche[1]} sur ${entree.cherche[0]} : la copie locale a-t-elle des données ?`);
  return lien;
}

(async () => {
  if (!process.env.SENIORS_SESSION) throw new Error('SENIORS_SESSION manque (voir l’en-tête du fichier).');
  const navigateur = await chromium.launch();
  const defauts = [];
  let controles = 0;
  try {
    for (const largeur of LARGEURS) {
      // bypassCSP : la politique de sécurité du site interdit les scripts ajoutés ; axe n'est injecté que pour ce test.
      const contexte = await navigateur.newContext({ viewport: { width: largeur, height: 1280 }, bypassCSP: true });
      await contexte.addCookies([{ name: 'seniors_session', value: process.env.SENIORS_SESSION,
        domain: new URL(BASE).hostname, path: '/' }]);
      const page = await contexte.newPage();
      for (const entree of PAGES) {
        const chemin = await adresse(page, entree);
        const reponse = await page.goto(BASE + chemin);
        if (!reponse || reponse.status() !== 200 || new URL(page.url()).pathname !== chemin) {
          throw new Error(`${chemin} : page non affichée (état ${reponse && reponse.status()}, adresse ${page.url()}).`);
        }
        await page.addScriptTag({ content: AXE });
        const resultat = await page.evaluate(() => window.axe.run(document, { resultTypes: ['violations'] }));
        controles += 1;
        for (const v of resultat.violations.filter((x) => IMPACTS.includes(x.impact))) {
          defauts.push(`${largeur} px ${chemin} : ${v.id} (${v.impact}) ${v.nodes.map((n) => n.target.join(' ')).slice(0, 4).join(' ; ')}`);
        }
      }
      await contexte.close();
    }
  } finally {
    await navigateur.close();
  }
  defauts.forEach((d) => console.error(d));
  if (defauts.length) throw new Error(`${defauts.length} défaut(s) grave(s) ou critique(s) sur ${controles} contrôles.`);
  console.log(`Accessibilité : ${controles} contrôles (${PAGES.length} pages × ${LARGEURS.join(' et ')} px), aucun défaut grave.`);
})().catch((erreur) => {
  console.error(erreur.message);
  process.exit(1);
});
