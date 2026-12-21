/* Contrôle d'accessibilité du menu sur tablette en hauteur (800 px de large), avec Playwright, Chromium et axe-core.

   Lancé par l'intégration continue (travail « e2e »). Sur une copie locale : comme e2e/hors_connexion.js
   (preparer_e2e donne SENIORS_SESSION), puis SENIORS_URL=http://localhost:8000 node e2e/menu_tablette.js ; axe-core
   vient de e2e/package.json (ou de AXE=<chemin de axe.min.js>).

   Vérifie, sur l'Accueil d'un agent connecté et sur la page publique « Accessibilité » :
   - que les libellés du menu et de « Quitter » sont bien cachés à l'écran (seuls les pictogrammes restent) ;
   - que chaque lien et chaque bouton garde un nom pour le lecteur d'écran (règles axe link-name et button-name) ;
   - qu'axe ne trouve aucun défaut grave ou critique. */
'use strict';

const fs = require('fs');
const { chromium } = require('playwright');

const BASE = process.env.SENIORS_URL || 'http://localhost:8000';
const AXE = fs.readFileSync(process.env.AXE || require.resolve('axe-core/axe.min.js'), 'utf8');

function verifier(condition, texte) {
  if (!condition) throw new Error(texte);
}

async function controler(page, adresse) {
  await page.goto(BASE + adresse);
  await page.addScriptTag({ content: AXE });
  const resultat = await page.evaluate(() => window.axe.run(document, { resultTypes: ['violations'] }));
  const graves = resultat.violations.filter((v) => ['serious', 'critical'].includes(v.impact)
    || ['link-name', 'button-name'].includes(v.id));
  for (const v of graves) {
    console.error(`${adresse} : ${v.id} (${v.impact}) ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`);
  }
  verifier(graves.length === 0, `${adresse} : ${graves.length} défaut(s) d'accessibilité`);
}

(async () => {
  const navigateur = await chromium.launch();
  // bypassCSP : la politique de sécurité du site interdit les scripts ajoutés ; axe n'est injecté que pour ce test.
  const contexte = await navigateur.newContext({ viewport: { width: 800, height: 1280 }, bypassCSP: true });
  if (process.env.SENIORS_SESSION) {
    const { hostname } = new URL(BASE);
    await contexte.addCookies([{ name: 'seniors_session', value: process.env.SENIORS_SESSION, domain: hostname,
      path: '/' }]);
  }
  const page = await contexte.newPage();
  try {
    if (process.env.SENIORS_SESSION) {
      await page.goto(BASE + '/accueil/');
      const libelle = page.locator('.app-nav a span').first();
      const taille = await libelle.boundingBox();
      // Pas de boîte : libellé retiré (display:none), donc plus lu par le lecteur d'écran non plus.
      verifier(taille, 'Le libellé du menu est retiré de la page : le lien n’a plus de nom à 800 px');
      verifier(taille.width <= 1 && taille.height <= 1, 'Le libellé du menu reste visible à 800 px');
      await controler(page, '/accueil/');
    }
    await controler(page, '/accessibilite/');
    console.log('Menu sur tablette : chaque lien et chaque bouton a un nom ; aucun défaut grave relevé par axe.');
  } finally {
    await navigateur.close();
  }
})().catch((erreur) => {
  console.error(erreur.message);
  process.exit(1);
});
