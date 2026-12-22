/* Test de bout en bout du pointage hors connexion (section 10), avec Playwright et Chromium.

   Lancé par l'intégration continue (.github/workflows/ci.yml, travail « e2e »). Sur une copie locale seulement :
     (cd e2e && npm ci --ignore-scripts)
     SENIORS_ENV=dev SENIORS_DB_NAME=seniors_e2e .venv/bin/python manage.py preparer_e2e --env-fichier /tmp/e2e.env
     SENIORS_ENV=dev SENIORS_DB_NAME=seniors_e2e .venv/bin/python manage.py runserver 8000
     set -a; . /tmp/e2e.env; set +a; SENIORS_URL=http://localhost:8000 node e2e/hors_connexion.js
   preparer_e2e crée deux séances du jour déjà commencées, non pointées, avec des inscrits, et ouvre deux sessions du
   même agent par une vraie connexion (SENIORS_SESSION, et SENIORS_SESSION_2 pour la reconnexion après « Quitter »).

   Déroulé :
   1. Réseau qui ne répond pas, sans passer hors ligne : sur l'écran de pointage habituel, la validation reste sans
      réponse ; au bout du délai d'attente, le pointage part dans la file de la tablette (les choix en cours restent
      gardés jusqu'à la réponse du serveur), puis il est envoyé quand le réseau répond de nouveau.
   2. « Quitter » (données et cache effacés), reconnexion, ouverture de l'Accueil seulement (sans visiter
      /accueil/hors-connexion/) : la page hors connexion est remise en cache pour l'agent connecté.
   3. Réseau coupé, application rouverte : la page hors connexion s'affiche avec les séances du jour ; un pointage
      est validé avec l'ordre et l'affichage des noms mémorisés (bandeau « Hors connexion — 1 pointage en attente
      d'envoi ») ; le réseau revient et l'envoi part tout seul. Accessibilité (ACC-06) : focus sur le titre après
      chaque nouveau rendu, boutons Présent/Absent groupés et nommés par la personne.
   Chantier 20 : après l'envoi parti de l'Accueil, la page est rechargée et la séance montre « Voir le pointage »
   (DES-01) ; un pointage refusé par le serveur (séance inconnue) reste sur la tablette avec « Réessayer » et
   « Abandonner », et « Abandonner » le retire (MET-02). */
'use strict';

const { chromium } = require('playwright');

const BASE = process.env.SENIORS_URL || 'http://localhost:8000';
const SORTIE = process.env.SORTIE || '.';
const PAGE_HC = '/accueil/hors-connexion/';

function verifier(condition, texte) {
  if (!condition) throw new Error(texte);
}

// Page hors connexion gardée dans le cache du service worker (code HTML), ou null.
async function pageEnCache(page) {
  return page.evaluate(async (adresse) => {
    for (const nom of await caches.keys()) {
      if (nom.indexOf('seniors-') !== 0) continue;
      const reponse = await (await caches.open(nom)).match(adresse);
      if (reponse) return reponse.text();
    }
    return null;
  }, PAGE_HC);
}

async function attendre(condition, texte, delai) {
  const fin = Date.now() + (delai || 15000);
  while (Date.now() < fin) {
    // Page rechargée pendant l'attente (Accueil après un envoi, DES-01) : on essaie de nouveau.
    if (await condition().catch(() => false)) return;
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error('Délai dépassé : ' + texte);
}

const file = (page) => page.evaluate(() => JSON.parse(localStorage.getItem('seniors.hc.envois') || '[]'));

(async () => {
  const browser = await chromium.launch();
  // Fuseau du service, comme sur la tablette : la page compare le jour des données au sien.
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, timezoneId: 'Europe/Paris' });
  const hote = new URL(BASE).hostname;
  await ctx.addCookies([{ name: 'seniors_session', value: process.env.SENIORS_SESSION, domain: hote, path: '/' }]);
  const page = await ctx.newPage();
  const erreurs = [];
  page.on('pageerror', (e) => erreurs.push(e.message));
  let resultat = 'ÉCHEC';
  let attente = null;

  try {
    await page.goto(BASE + '/accueil/');
    await page.evaluate(() => navigator.serviceWorker.ready);
    await page.waitForFunction(() => localStorage.getItem('seniors.hc.donnees') !== null, null, { timeout: 10000 });
    await page.reload();  // page désormais contrôlée par le service worker

    // --- 1. Réseau qui ne répond pas, sans passer hors ligne -----------------------------------------------
    const lienX = page.locator('#seances-du-jour a', { hasText: 'Faire le pointage' }).first();
    const cheminX = await lienX.getAttribute('href');
    const seanceX = cheminX.split('/')[3];
    await page.route((url) => url.pathname === cheminX, (route) => {
      if (route.request().method() === 'POST') { attente = route; return undefined; }  // aucune réponse
      return route.continue();
    });
    await page.route((url) => url.pathname === '/accueil/hors-connexion/envoyer/', (route) => route.abort('failed'));
    await lienX.click();
    await page.waitForSelector('#form-pointage');
    await page.locator('#liste-pointage .pt-btn.a').first().click();
    await page.locator('#form-pointage button[type="submit"]').click();
    await page.locator('#confirmation-oui').click();
    await page.waitForFunction(() => document.querySelector('#form-pointage button[type="submit"]').disabled);
    verifier(await page.evaluate(() => navigator.onLine), 'le navigateur devait rester « en ligne »');
    await page.waitForURL((url) => url.pathname === PAGE_HC, { timeout: 30000 });
    await page.waitForSelector('#hors-connexion .lrow');
    const enFile = await file(page);
    verifier(enFile.length === 1 && enFile[0].seance === seanceX,
      'pointage absent de la file : ' + JSON.stringify(enFile));
    verifier(Object.values(enFile[0].presences).filter((p) => !p).length === 1, 'absent non gardé dans la file');
    // Les messages sont remis dans leur zone peu après le chargement, pour être annoncés (ACC-05).
    await page.locator('#toasts .toast', { hasText: 'Le réseau ne répond pas' }).waitFor({ timeout: 5000 })
      .catch(() => {});
    const toast = await page.locator('#toasts').textContent();
    verifier(toast.includes('Le réseau ne répond pas'), 'message du réseau faible absent : ' + toast);
    verifier(await page.evaluate((s) => sessionStorage.getItem('seniors.pointage.encours.' + s) !== null, seanceX),
      'choix en cours effacés avant la réponse du serveur');
    const bandeauFaible = await page.locator('#bandeau-hors-connexion-texte').textContent();
    verifier(bandeauFaible.startsWith('1 pointage en attente'), 'bandeau inattendu : ' + bandeauFaible);
    // Réseau présent : « Faire le pointage » mène à l'écran de pointage habituel.
    // (le lien apparaît dès que la page a joint le serveur, en arrière-plan)
    await page.locator('#hors-connexion a[href^="/accueil/pointage/"]', { hasText: 'Faire le pointage' }).first()
      .waitFor({ timeout: 10000 })
      .catch(() => { throw new Error('en ligne, « Faire le pointage » devait ouvrir l’écran habituel'); });

    // Le réseau répond de nouveau : l'envoi part de la file.
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    await page.goto(BASE + '/accueil/');
    await attendre(async () => (await file(page)).length === 0, 'envoi de la file après le réseau faible');
    // DES-01 : l'Accueil est rechargé, la séance montre le pointage fait.
    await page.locator('#seances-du-jour a[href="' + cheminX + '"]', { hasText: 'Voir le pointage' })
      .waitFor({ timeout: 10000 })
      .catch(() => { throw new Error('après l’envoi, l’Accueil devait montrer « Voir le pointage »'); });
    // MET-02 : un pointage refusé reste sur la tablette, avec « Réessayer » et « Abandonner ».
    await page.evaluate(() => {
      const f = JSON.parse(localStorage.getItem('seniors.hc.envois') || '[]');
      f.push({ id_client: 'e2erefus0123456789', seance: '00000000-0000-4000-8000-000000000000', activite: 'Essai',
               valide_le: new Date().toISOString(), presences: {}, agent: document.body.dataset.agent,
               agent_nom: '', appareil: '', jeton: '' });
      localStorage.setItem('seniors.hc.envois', JSON.stringify(f));
    });
    await page.goto(BASE + '/accueil/');
    await page.locator('#hc-refus button', { hasText: 'Abandonner' }).waitFor({ timeout: 10000 })
      .catch(() => { throw new Error('pointage refusé non gardé avec « Abandonner »'); });
    verifier((await file(page)).length === 1, 'pointage refusé retiré de la tablette');
    verifier(await page.locator('#hc-refus button', { hasText: 'Réessayer' }).count() === 1, '« Réessayer » absent');
    await page.locator('#hc-refus button', { hasText: 'Abandonner' }).click();
    await page.locator('#confirmation-oui').click();
    await attendre(async () => (await file(page)).length === 0, 'pointage refusé abandonné');
    verifier(await page.evaluate((s) => sessionStorage.getItem('seniors.pointage.encours.' + s) === null, seanceX),
      'choix en cours non effacés après la réponse du serveur');
    await page.goto(BASE + cheminX);
    const absentsX = await page.locator('.bign .r b').textContent();
    verifier(absentsX.trim() === '1', 'pointage envoyé inattendu (absents : ' + absentsX + ')');

    // --- 2. Quitter, se reconnecter, ouvrir l'Accueil seulement ---------------------------------------------
    await page.goto(BASE + '/accueil/');
    await page.locator('form.js-deconnexion button').click();
    await page.waitForURL((url) => url.pathname.indexOf('/connexion/') === 0);
    verifier(await pageEnCache(page) === null, 'page hors connexion encore en cache après « Quitter »');
    verifier(await page.evaluate(() => localStorage.getItem('seniors.hc.donnees') === null), 'données non effacées');

    await ctx.addCookies([{ name: 'seniors_session', value: process.env.SENIORS_SESSION_2, domain: hote, path: '/' }]);
    await page.goto(BASE + '/accueil/');
    const agent = await page.evaluate(() => document.body.dataset.agent);
    verifier(agent, 'reconnexion refusée (SENIORS_SESSION_2)');
    await page.waitForFunction(() => localStorage.getItem('seniors.hc.donnees') !== null, null, { timeout: 10000 });
    await attendre(async () => ((await pageEnCache(page)) || '').includes('data-agent="' + agent + '"'),
      'page hors connexion remise en cache pour l’agent connecté');
    await page.evaluate(() => {
      localStorage.setItem('seniors.pointage.ordre', 'alpha');
      localStorage.setItem('seniors.pointage.affichage', 'nom');
    });

    // --- 3. Réseau coupé, application rouverte --------------------------------------------------------------
    await ctx.setOffline(true);
    await page.goto(BASE + '/accueil/');
    await page.waitForSelector('#hors-connexion .lrow');
    const titre = await page.locator('#hors-connexion h1').textContent();
    verifier(titre === 'Pointage hors connexion', 'page hors connexion attendue, reçu : ' + titre);
    await page.locator('#hors-connexion button', { hasText: 'Faire le pointage' }).first().click();
    await page.waitForSelector('#hors-connexion .pt-row');
    // Accessibilité (ACC-06) : focus sur le titre après le nouveau rendu ; boutons Présent/Absent groupés et
    // nommés par la personne, comme sur l'écran en ligne ; pictogrammes cachés aux lecteurs d'écran.
    verifier(await page.evaluate(() => document.activeElement && document.activeElement.matches('#hors-connexion h1')),
      'focus perdu à l’ouverture du pointage hors connexion');
    const premier = (await page.locator('#hors-connexion .pt-name').first().textContent()).trim();
    verifier(await page.getByRole('radiogroup', { name: premier, exact: true }).count() === 1,
      'boutons Présent/Absent sans le nom de la personne');
    verifier(await page.getByRole('radiogroup', { name: premier, exact: true })
      .getByRole('radio', { name: 'Absent', exact: true }).count() === 1, 'bouton « Absent » mal nommé');
    verifier(await page.locator('#hors-connexion .pt-btn svg:not([aria-hidden="true"])').count() === 0,
      'pictogramme lu par le lecteur d’écran');
    verifier(!(await page.locator('#hors-connexion .pt-btns').first().textContent()).match(/[✓✕]/),
      'caractères ✓ ✕ encore présents');
    const noms = await page.locator('#hors-connexion .pt-name').allTextContents();
    const attendus = await page.evaluate(() => {
      const uuid = document.getElementById('hors-connexion').dataset.ouverte;
      const s = JSON.parse(localStorage.getItem('seniors.hc.donnees')).seances.filter((x) => x.uuid === uuid)[0];
      const cle = (p) => (p.nom + ' ' + p.prenom).toLocaleLowerCase('fr');
      return s.inscrits.slice().sort((a, b) => cle(a).localeCompare(cle(b), 'fr')).map((p) => p.nom + ' ' + p.prenom);
    });
    verifier(JSON.stringify(noms) === JSON.stringify(attendus), 'ordre ou affichage des noms non appliqués');
    await page.locator('#hors-connexion .pt-btn.a').first().click();
    await page.locator('#hors-connexion button', { hasText: 'Valider le pointage' }).click();
    await page.locator('#confirmation-oui').click();
    await page.waitForTimeout(500);
    verifier(await page.evaluate(() => document.activeElement && document.activeElement.matches('#hors-connexion h1')),
      'focus perdu après la validation hors connexion');
    const bandeau = await page.locator('#bandeau-hors-connexion-texte').textContent();
    verifier(bandeau.startsWith('Hors connexion — 1 pointage'), 'bandeau inattendu : ' + bandeau);
    await page.screenshot({ path: SORTIE + '/hors-connexion-attente.png' });

    // Au retour du réseau, la première réponse des données du jour, calculée avant l'envoi, n'arrive qu'après lui
    // (réseau lent) : elle ne doit pas proposer de refaire le pointage qui vient d'être enregistré.
    const [envoiB] = await file(page);
    let calculees = false;
    await page.route((url) => url.pathname === '/accueil/hors-connexion/donnees/', async (route) => {
      if (calculees) { await route.continue(); return; }
      const reponse = await route.fetch();
      calculees = true;
      await attendre(async () => (await file(page)).length === 0, 'envoi').catch(() => {});
      await route.fulfill({ response: reponse });
    });
    await page.route((url) => url.pathname === '/accueil/hors-connexion/envoyer/', async (route) => {
      await attendre(async () => calculees, 'données du jour calculées').catch(() => {});
      await route.continue();
    });

    await ctx.setOffline(false);
    await attendre(async () => (await file(page)).length === 0, 'envoi au retour du réseau');
    await page.waitForSelector('#bandeau-hors-connexion', { state: 'hidden' });
    await attendre(async () => page.evaluate((uuid) => JSON.parse(localStorage.getItem('seniors.hc.donnees')).seances
      .some((s) => s.uuid === uuid && s.pointe), envoiB.seance),
    'séance montrée comme pointée après l’envoi (données calculées avant lui)');
    verifier(calculees, 'rafraîchissement au retour du réseau non observé');
    verifier(erreurs.length === 0, 'erreurs JavaScript : ' + erreurs.join(' | '));
    resultat = 'OK';
  } catch (erreur) {
    console.log(erreur.message);
  } finally {
    if (attente) await attente.abort().catch(() => {});
    await browser.close();
  }

  console.log(resultat === 'OK'
    ? 'OK : réseau faible (pointage mis en file puis envoyé), page hors connexion remise en cache après « Quitter » '
      + 'et reconnexion, pointage hors connexion envoyé au retour du réseau.'
    : 'ÉCHEC', erreurs);
  process.exit(resultat === 'OK' ? 0 : 1);
})();
