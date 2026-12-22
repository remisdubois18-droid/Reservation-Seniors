/* Test de bout en bout de la tablette partagée (audit du 21 décembre 2026 : DRO-07, DRO-08, DRO-09, MET-01), avec
   Playwright et Chromium, sur une copie locale seulement.

   Usage :
     SENIORS_ENV=dev .venv/bin/python manage.py shell < e2e/tablette_partagee_donnees.py   # affiche les variables
     SENIORS_URL=http://127.0.0.1:8000 SENIORS_SESSION_A=… SENIORS_SESSION_A2=… \
     SENIORS_SESSION_A3=… SENIORS_SESSION_B=… \
       node e2e/tablette_partagee.js

   Déroulé (une seule tablette : un seul navigateur, partagé par Claire Fabre puis Bruno Martin) :
   1. Claire ouvre l'Accueil (données du jour et date limite signée), perd le réseau, pointe la séance : le pointage
      part en file avec le jeton et l'identifiant de la tablette.
   2. Claire touche « Quitter » sans réseau : la tablette le dit (« la déconnexion n'est pas encore faite »), les noms
      disparaissent, son pointage reste dans la file. Au retour du réseau, le pointage part puis la session se ferme
      d'elle-même.
   3. Claire se reconnecte ; date limite passée (simulée sur la tablette) : la page hors connexion n'affiche plus
      les noms et ne permet plus de pointer.
   4. Claire pointe de nouveau sans réseau puis quitte avec le réseau : son pointage reste sur la tablette. Bruno se
      connecte : le bandeau nomme Claire ; il envoie le pointage à son nom.
   Aussi : les choix en cours survivent à un rechargement sans réseau (1) ; « Quitter » avec un réseau qui ne répond
   pas aboutit en moins de 30 secondes (2) ; un onglet resté ouvert de Claire est masqué quand Bruno se connecte et ne
   touche ni à ses séances ni à sa demande de déconnexion (4). */
'use strict';

const { chromium } = require('playwright');

const BASE = process.env.SENIORS_URL || 'http://127.0.0.1:8000';
const SORTIE = process.env.SORTIE || '.';
const PAGE_HC = '/accueil/hors-connexion/';

function verifier(condition, texte) {
  if (!condition) throw new Error(texte);
}

async function attendre(condition, texte, delai) {
  const fin = Date.now() + (delai || 20000);
  while (Date.now() < fin) {
    if (await condition()) return;
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error('Délai dépassé : ' + texte);
}

const file = (page) => page.evaluate(() => JSON.parse(localStorage.getItem('seniors.hc.envois') || '[]'));
const stocke = (page, cle) => page.evaluate((c) => localStorage.getItem(c), cle);

(async () => {
  const browser = await chromium.launch();
  // Fuseau du service, comme sur la tablette : la page compare le jour des données au sien.
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, timezoneId: 'Europe/Paris' });
  const hote = new URL(BASE).hostname;
  const session = (valeur) => ctx.addCookies([{ name: 'seniors_session', value: valeur, domain: hote, path: '/' }]);
  const page = await ctx.newPage();
  const erreurs = [];
  page.on('pageerror', (e) => erreurs.push(e.message));
  let resultat = 'ÉCHEC';

  // Pointe sans réseau la première séance de la page hors connexion (un absent).
  async function pointerSansReseau(recharger) {
    await ctx.setOffline(true);
    await page.goto(BASE + '/accueil/');
    await page.waitForSelector('#hors-connexion .lrow');
    await page.locator('#hors-connexion button', { hasText: 'Faire le pointage' }).first().click();
    await page.waitForSelector('#hors-connexion .pt-row');
    await page.locator('#hors-connexion .pt-btn.a').first().click();
    if (recharger) {
      await page.goto(BASE + '/accueil/');
      await page.locator('#hors-connexion button', { hasText: 'Faire le pointage' }).first().click();
      verifier(await page.locator('#hors-connexion input[value="absent"]').first().isChecked(),
        'choix en cours perdu après un rechargement sans réseau');
    }
    await page.locator('#hors-connexion button', { hasText: 'Valider le pointage' }).click();
    await page.locator('#confirmation-oui').click();
    await attendre(async () => (await file(page)).length === 1, 'pointage mis en file');
  }

  // Tentative d'envoi arrêtée par le blocage de l'étape 4.
  const attendreEnvoiBloque = () => page.waitForEvent('requestfailed', {
    predicate: (r) => new URL(r.url()).pathname === '/accueil/hors-connexion/envoyer/', timeout: 20000 });

  // Attend le rafraîchissement des données du jour demandé par la page affichée (il part à DOMContentLoaded). Des
  // données déjà présentes ne suffisent pas : celles d'un chargement précédent sont remplacées, avec leur jeton et leur
  // date limite, quand la réponse arrive, donc parfois au milieu de l'étape suivante.
  async function attendreRafraichissement() {
    await page.waitForFunction(() => {
      const chargement = performance.getEntriesByType('navigation')[0];
      const fait = Number(localStorage.getItem('seniors.hc.rafraichi') || 0);
      return chargement.domContentLoadedEventStart > 0 && localStorage.getItem('seniors.hc.donnees') !== null &&
        fait >= Math.floor(performance.timeOrigin + chargement.domContentLoadedEventStart);
    }, null, { timeout: 10000 });
  }

  async function ouvrirAccueil() {
    await page.goto(BASE + '/accueil/');
    await page.evaluate(() => navigator.serviceWorker.ready);
    await attendreRafraichissement();
    await page.reload();  // page contrôlée par le service worker
    await attendreRafraichissement();
    // « Quitter » a vidé le cache : la page hors connexion y est remise en arrière-plan, pour l'agent connecté.
    await attendre(async () => page.evaluate(async (adresse) => {
      const reponse = await caches.match(adresse);
      return !!reponse && (await reponse.text()).includes('data-agent="' + document.body.dataset.agent + '"');
    }, PAGE_HC), 'page hors connexion gardée sur la tablette');
    // Ses styles et scripts sont gardés avec elle : sans son script, elle resterait sur « Chargement… » sans réseau.
    const manquants = await page.evaluate(async (adresse) => {
      const html = await (await caches.match(adresse)).text();
      const doc = new DOMParser().parseFromString(html, 'text/html');
      const fichiers = Array.from(doc.querySelectorAll('script[src], link[rel="stylesheet"]'))
        .map((e) => e.getAttribute('src') || e.getAttribute('href'));
      const gardes = await Promise.all(fichiers.map((f) => caches.match(f)));
      return fichiers.filter((f, n) => !gardes[n]);
    }, PAGE_HC);
    verifier(manquants.length === 0, 'fichiers de la page hors connexion non gardés : ' + manquants.join(', '));
  }

  try {
    // --- 1. Claire : données du jour, date limite signée, pointage sans réseau -----------------------------
    await session(process.env.SENIORS_SESSION_A);
    await ouvrirAccueil();
    const jeton = JSON.parse(await stocke(page, 'seniors.hc.jeton'));
    verifier(jeton && jeton.jeton && jeton.limite, 'date limite signée absente : ' + JSON.stringify(jeton));
    verifier(Date.parse(jeton.limite) > Date.now(), 'date limite déjà passée : ' + jeton.limite);
    await pointerSansReseau(true);
    const [envoi] = await file(page);
    verifier(envoi.jeton === jeton.jeton, 'le pointage n’emporte pas le jeton');
    verifier(/^[0-9a-f]{32}$/.test(envoi.appareil), 'identifiant de tablette absent');
    verifier(envoi.agent_nom === 'Claire Fabre', 'nom de l’agent absent de la file');

    // --- 2. « Quitter » sans réseau, puis retour du réseau ----------------------------------------------
    await page.locator('form.js-deconnexion button').click();
    const titreQuitter = await page.locator('#confirmation-titre').textContent();
    verifier(titreQuitter.includes('Un pointage n’est pas encore envoyé'), 'confirmation attendue : ' + titreQuitter);
    const texteQuitter = await page.locator('#confirmation-texte').textContent();
    verifier(texteQuitter.includes('1 pointage de vous') && texteQuitter.includes('ne sont pas effacés'),
      'confirmation inattendue : ' + texteQuitter);
    // Réseau présent, mais qui ne répond jamais.
    await ctx.route((url) => url.pathname.indexOf('/accueil/hors-connexion/') === 0 && url.pathname !== PAGE_HC, () => {});
    await page.evaluate(() => Object.defineProperty(navigator, 'onLine', { value: true, configurable: true }));
    await page.locator('#confirmation-oui').click();
    await attendre(async () => await stocke(page, 'seniors.hc.depart') !== null, '« Quitter » sans réponse du réseau', 30000);
    await ctx.unrouteAll({ behavior: 'ignoreErrors' });
    await page.waitForURL((url) => url.pathname === PAGE_HC, { timeout: 30000 });
    await page.waitForSelector('#hors-connexion .card');
    const attente = await page.locator('#hors-connexion').textContent();
    verifier(attente.includes('la déconnexion n’est pas encore faite') && attente.includes('Verrouillez la tablette'),
      'message « Quitter » sans réseau absent : ' + attente);
    verifier(await stocke(page, 'seniors.hc.donnees') === null, 'noms des inscrits encore sur la tablette');
    verifier((await file(page)).length === 1, 'pointage en attente effacé par « Quitter »');
    verifier(await stocke(page, 'seniors.hc.depart') !== null, 'demande de déconnexion non gardée');
    await page.screenshot({ path: SORTIE + '/quitter-sans-reseau.png' });

    await ctx.setOffline(false);
    await page.waitForURL((url) => url.pathname.indexOf('/connexion/') === 0, { timeout: 60000 });
    verifier((await file(page)).length === 0, 'le pointage devait partir avant la déconnexion');
    verifier(await stocke(page, 'seniors.hc.depart') === null, 'demande de déconnexion restée sur la tablette');
    const ferme = await page.evaluate(async () => (await fetch('/accueil/hors-connexion/jeton/',
      { headers: { 'Accept': 'application/json' } })).status);
    verifier(ferme === 401, 'session encore ouverte après le retour du réseau (' + ferme + ')');

    // --- 3. Date limite passée : plus de noms, plus de pointage -----------------------------------------
    await session(process.env.SENIORS_SESSION_A2);
    await ouvrirAccueil();
    await page.evaluate(() => {
      // L'heure de la tablette dépasse la date limite donnée par le serveur.
      const d = JSON.parse(localStorage.getItem('seniors.hc.donnees'));
      const j = JSON.parse(localStorage.getItem('seniors.hc.jeton'));
      d.limite = j.limite = new Date(Date.now() - 60000).toISOString();
      localStorage.setItem('seniors.hc.donnees', JSON.stringify(d));
      localStorage.setItem('seniors.hc.jeton', JSON.stringify(j));
    });
    await ctx.setOffline(true);
    await page.goto(BASE + PAGE_HC);
    await page.waitForSelector('#hors-connexion .card');
    const terminee = await page.locator('#hors-connexion').textContent();
    verifier(terminee.includes('période de pointage sans réseau est terminée'), 'limite non appliquée : ' + terminee);
    verifier(await page.locator('#hors-connexion button', { hasText: 'Faire le pointage' }).count() === 0,
      'pointage encore possible après la limite');
    verifier(await stocke(page, 'seniors.hc.donnees') === null, 'noms gardés après la limite');
    await page.screenshot({ path: SORTIE + '/limite-passee.png' });
    await ctx.setOffline(false);

    // --- 4. Pointage laissé par Claire, envoyé par Bruno à son nom ---------------------------------------
    await ouvrirAccueil();  // nouvelles données (date limite d'origine)
    await pointerSansReseau();
    // Le pointage de Claire ne part pas avant son « Quitter » (envoi bloqué) : il reste sur la tablette.
    await page.route((url) => url.pathname === '/accueil/hors-connexion/envoyer/', (route) => route.abort('failed'));
    // Chaque tentative est attendue avant de changer de page : un envoi en cours pendant le changement de page peut
    // échapper au blocage et atteindre le serveur (au nom de Claire, sans que la tablette en reçoive la réponse).
    let envoiBloque = attendreEnvoiBloque();
    await ctx.setOffline(false);
    await envoiBloque;
    envoiBloque = attendreEnvoiBloque();
    await page.goto(BASE + '/accueil/');
    await envoiBloque;
    await page.locator('form.js-deconnexion button').click();
    await page.locator('#confirmation-oui').click();
    await page.waitForURL((url) => url.pathname.indexOf('/connexion/') === 0, { timeout: 30000 });
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    verifier((await file(page)).length === 1, 'pointage de Claire effacé à sa déconnexion');
    verifier(await stocke(page, 'seniors.hc.donnees') === null, 'données de Claire non effacées');

    // Onglet de Claire resté ouvert (une page déjà chargée, comme si elle n'avait pas quitté celui-là).
    await session(process.env.SENIORS_SESSION_A3);
    const ancien = await ctx.newPage();
    ancien.on('pageerror', (e) => erreurs.push(e.message));
    await ancien.route((url) => url.pathname === '/accueil/hors-connexion/envoyer/', (route) => route.abort('failed'));
    await ancien.goto(BASE + '/accueil/');
    await attendre(async () => await stocke(ancien, 'seniors.hc.donnees') !== null, 'séances de Claire gardées');
    // Et sa page hors connexion, avec les noms des inscrits : elle se masque aussi.
    const ancienneHC = await ctx.newPage();
    ancienneHC.on('pageerror', (e) => erreurs.push(e.message));
    await ancienneHC.route((url) => url.pathname === '/accueil/hors-connexion/envoyer/', (route) => route.abort('failed'));
    await ancienneHC.goto(BASE + PAGE_HC);
    await ancienneHC.waitForSelector('#hors-connexion .jour-ligne');

    await session(process.env.SENIORS_SESSION_B);
    await page.goto(BASE + '/accueil/');
    await page.waitForSelector('#hc-collegues:not([hidden])');
    await ancien.waitForSelector('#session-terminee', { timeout: 5000 });
    verifier(!(await ancien.locator('#contenu').isVisible()), 'ancien onglet de Claire encore lisible');
    await ancienneHC.waitForSelector('#session-terminee', { timeout: 5000 });
    verifier(!(await ancienneHC.locator('#hors-connexion').isVisible()), 'page hors connexion de Claire encore lisible');
    await ancienneHC.close();
    const idBruno = await page.evaluate(() => document.body.dataset.agent);
    await attendre(async () => (JSON.parse(await stocke(page, 'seniors.hc.donnees')) || {}).agent === idBruno,
      'séances de Bruno gardées à son nom');
    // Retour du réseau vu par l'ancien onglet, puis demande de déconnexion de Bruno : il n'y touche pas.
    await ancien.evaluate((id) => {
      localStorage.setItem('seniors.hc.depart', JSON.stringify({ agent: id, demande_le: new Date().toISOString() }));
      window.dispatchEvent(new Event('online'));
    }, idBruno);
    await new Promise((r) => setTimeout(r, 1500));
    verifier(await stocke(ancien, 'seniors.hc.depart') !== null, 'demande de Bruno effacée par l’ancien onglet');
    verifier(JSON.parse(await stocke(ancien, 'seniors.hc.donnees')).agent === idBruno,
      'séances de Bruno remplacées par l’ancien onglet');
    await ancien.evaluate(() => localStorage.removeItem('seniors.hc.depart'));
    await ancien.close();
    const bandeau = await page.locator('#hc-collegues-texte').textContent();
    verifier(bandeau.includes('1 pointage de Claire Fabre attend sur cette tablette') &&
      bandeau.includes('pour l’envoyer'), 'bandeau : ' + bandeau);
    const pointeeAvant = await page.locator('#seances-du-jour .pill', { hasText: 'Pointage fait' }).count();
    verifier(pointeeAvant === 1, 'le pointage de Claire est parti sans l’accord de Bruno (' + pointeeAvant + ')');
    await page.screenshot({ path: SORTIE + '/pointage-collegue.png' });
    verifier((await file(page)).length === 1, 'pointage de Claire envoyé sans l’accord de Bruno');
    await page.locator('#hc-collegues-envoyer').click();
    await page.locator('#confirmation-oui').click();
    // L'accueil est rechargé dès l'envoi enregistré (DES-01) : une lecture interrompue par ce rechargement est refaite.
    await attendre(async () => (await file(page).catch(() => [null])).length === 0,
      'envoi du pointage de Claire par Bruno');
    await page.waitForSelector('#hc-collegues', { state: 'hidden' });
    // Les messages sont remis dans leur zone peu après le chargement, pour être annoncés (ACC-05).
    await page.locator('#toasts .toast', { hasText: 'Pointage de Claire Fabre' }).waitFor({ timeout: 5000 })
      .catch(() => {});
    const messages = await page.locator('#toasts').textContent();
    verifier(messages.includes('Pointage de Claire Fabre — Pointage enregistré.'),
      'message d’envoi inattendu : ' + messages);
    verifier(erreurs.length === 0, 'erreurs JavaScript : ' + erreurs.join(' | '));
    resultat = 'OK';
  } catch (erreur) {
    console.log(erreur.message);
    await page.screenshot({ path: SORTIE + '/tablette-partagee-echec.png' }).catch(() => {});
  } finally {
    await browser.close();
  }

  console.log(resultat === 'OK'
    ? 'OK : « Quitter » sans réseau (noms effacés, file gardée, session fermée au retour du réseau), date limite '
      + 'appliquée, pointage d’une collègue gardé puis envoyé à son nom par l’agent connecté.'
    : 'ÉCHEC', erreurs);
  process.exit(resultat === 'OK' ? 0 : 1);
})();
