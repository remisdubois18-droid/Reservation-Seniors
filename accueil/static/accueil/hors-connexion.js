/* Pointage hors connexion (section 10), chargé sur toutes les pages des agents connectés.

   - En ligne : enregistre le service worker et garde sur l'appareil les séances du jour avec les prénoms et noms
     des inscrits (jamais les coordonnées), rafraîchis régulièrement. Après chaque rafraîchissement, le service
     worker recharge la page hors connexion pour l'agent connecté (elle est effacée à la déconnexion).
   - Hors connexion (ou réseau qui ne répond pas, voir pointage.js) : un pointage validé est mis dans une file sur
     l'appareil ; il part tout seul au retour de la connexion. Bandeau visible : « Hors connexion — X pointage(s) en
     attente d'envoi ».
   - Les éléments [data-hors-ligne-seulement] (bouton « Pointage hors connexion » de l'Accueil) ne sont visibles
     que sans réseau.
   - Après envoi, les données de la séance sont effacées de l'appareil.

   Tablette partagée (audit du 21 décembre 2026) :
   - DRO-08 : les données du jour viennent avec une date limite signée par le serveur (fin de la dernière séance
     plus la marge réglée par l'administrateur, jamais après la fin de la session). Passé cette date, la page hors
     connexion efface les noms et refuse de pointer. Chaque pointage mis en file emporte ce jeton, et l'identifiant
     de la tablette (tiré au hasard, gardé) : le serveur refuse un pointage fait après la limite et note l'appareil
     au journal.
   - DRO-07 : « Quitter » envoie d'abord la déconnexion au serveur ; la tablette n'est vidée qu'après sa réponse.
     Sans réseau, les noms sont effacés tout de suite, la demande est gardée et renvoyée d'office au retour du
     réseau (la session est alors fermée), et l'agent est invité à verrouiller la tablette.
   - DRO-09, MET-01 : la file d'envoi n'est jamais effacée à la déconnexion. Les pointages d'un collègue restent
     sur la tablette ; l'agent connecté en est prévenu (bandeau) et peut les envoyer à son nom (le serveur exige
     alors le jeton du collègue et le note au journal). Avant « Quitter », toute la file est comptée et les agents
     concernés sont nommés.

   Audit du 21 décembre 2026, chantier 20 :
   - MET-02 : seuls les pointages enregistrés, identiques ou en écart (et ceux déjà réglés sur le serveur) quittent la
     tablette. Un pointage refusé y reste, marqué, avec un message propre à la cause (séance annulée, pas commencée,
     droits, date limite dépassée…) et deux boutons : « Réessayer » et « Abandonner ». Il n'est plus renvoyé de
     lui-même. Le serveur garde aussi les refus qu'il a reçus dans « Écarts hors connexion ».
   - DES-01 : après un envoi enregistré, l'accueil est rechargé (pastille « Pointage fait », « Voir le pointage ») ;
     le message de réussite est montré sur la page rechargée.

   Deux onglets sur la même tablette : quand un autre agent se connecte, l'onglet resté ouvert de l'agent précédent
   masque sa page et ne touche plus à ce qui est gardé sur la tablette (voir sessionRemplacee). */
'use strict';

(function () {
  var CLE_DONNEES = 'seniors.hc.donnees';
  var CLE_FILE = 'seniors.hc.envois';
  var CLE_RAFRAICHI = 'seniors.hc.rafraichi';
  var CLE_JETON = 'seniors.hc.jeton';            // date limite signée des données du jour (sans nom de personne)
  var CLE_DEPART = 'seniors.hc.depart';          // « Quitter » touché sans réseau : déconnexion à renvoyer
  var CLE_APPAREIL = 'seniors.hc.appareil';      // identifiant de la tablette, tiré au hasard (gardé)
  var CLE_SESSION = 'seniors.hc.session';        // agent de la dernière page ouverte avec le réseau (identifiant)
  var CLE_ANNONCES = 'seniors.hc.annonces';      // messages à montrer sur la page suivante (onglet seulement)
  var CLE_ORDRE = 'seniors.pointage.ordre';        // préférences de l'écran de pointage (pointage.js)
  var CLE_AFFICHAGE = 'seniors.pointage.affichage';
  var PREFIXE_CHOIX = 'seniors.pointage.encours.'; // choix en cours de l'écran de pointage (pointage.js)
  var URL_DONNEES = '/accueil/hors-connexion/donnees/';
  var URL_JETON = '/accueil/hors-connexion/jeton/';
  var URL_ENVOI = '/accueil/hors-connexion/envoyer/';
  var URL_PAGE = '/accueil/hors-connexion/';
  var URL_POINTAGE = '/accueil/pointage/';
  var URL_DECONNEXION = '/connexion/deconnexion/';
  var URL_CONNEXION = '/connexion/';
  var DELAI_DECONNEXION = 10000;                 // millisecondes
  var DELAI_REQUETE = 15000;                     // une requête d'envoi sans réponse est abandonnée (millisecondes)
  var agent = document.body && document.body.dataset.agent;
  if (!agent) return;
  var agentNom = document.body.dataset.agentNom || '';
  // Autre agent dans le même onglet (session expirée puis nouvelle connexion) : ses choix en cours et messages
  // ne doivent pas apparaître chez le suivant.
  try {
    if (sessionStorage.getItem('seniors.hc.agent') !== agent) {
      Object.keys(sessionStorage).forEach(function (cle) {
        if (cle.indexOf('seniors.pointage.encours.') === 0 || cle === 'seniors.hc.annonces') {
          sessionStorage.removeItem(cle);
        }
      });
      sessionStorage.setItem('seniors.hc.agent', agent);
    }
  } catch (e) { /* rien */ }
  // Vrai dès qu'une requête au serveur a abouti pendant la vie de la page : « en ligne » ne suffit pas (Wi-Fi sans
  // Internet, réseau qui ne répond pas).
  var serveurJoint = false;

  function lire(cle, defaut) {
    try { var v = JSON.parse(localStorage.getItem(cle)); return v === null ? defaut : v; } catch (e) { return defaut; }
  }
  // Préférences d'affichage écrites telles quelles par pointage.js (« alpha », « nom »…), sans JSON.
  function lireTexte(cle, defaut) { try { return localStorage.getItem(cle) || defaut; } catch (e) { return defaut; } }
  // Passe à vrai quand l'agent se déconnecte : une réponse réseau arrivée après coup (rafraîchissement, envoi)
  // ne doit plus rien réécrire sur l'appareil.
  var depart = false;
  function ecrire(cle, valeur) {
    if (depart) return;
    try { localStorage.setItem(cle, JSON.stringify(valeur)); } catch (e) { /* plein */ }
  }
  function effacer(cle) { try { localStorage.removeItem(cle); } catch (e) { /* rien */ } }

  // --- Un seul agent à la fois sur la tablette ------------------------------------------------------------
  // Les onglets partagent la session et ce qui est gardé sur la tablette. La page hors connexion peut sortir de la
  // réserve du navigateur, gardée pour l'agent précédent : elle ne dit pas qui est connecté et ne note donc rien ici.
  var remplacee = false;
  var pageHorsConnexion = document.getElementById('hors-connexion');
  function noterSession() { try { localStorage.setItem(CLE_SESSION, JSON.stringify(agent)); } catch (e) { /* plein */ } }
  // Séances du jour gardées pour un autre agent (session expirée sans « Quitter ») : effacées tout de suite.
  function effacerDonneesDesAutres() {
    [CLE_DONNEES, CLE_JETON].forEach(function (cle) {
      var v = lire(cle, null);
      if (v && v.agent !== agent) { effacer(cle); effacer(CLE_RAFRAICHI); }
    });
  }
  if (!pageHorsConnexion) { noterSession(); effacerDonneesDesAutres(); }
  function masquerOnglet() {
    remplacee = true;
    if (window.SeniorsSession && !document.getElementById('session-terminee')) {
      window.SeniorsSession.terminer('Une autre personne s’est connectée sur cet appareil : cette page est masquée. ' +
        'Les pointages pas encore envoyés restent gardés sur l’appareil.');
    }
  }
  // Vrai si un autre agent s'est connecté depuis l'ouverture de cette page (noté par un autre onglet), ou si la page
  // hors connexion a été gardée pour un autre que l'agent connecté.
  var verification = '';
  function sessionRemplacee() {
    var actuel = lire(CLE_SESSION, null);
    if (remplacee) { masquerOnglet(); return true; }
    if (!actuel || actuel === agent) return false;
    if (pageHorsConnexion && navigator.onLine && !pageHorsConnexion.dataset.avecNoms && verification !== 'faite') {
      verifierAgent();
    } else {
      masquerOnglet();
    }
    return true;
  }
  // Page hors connexion ouverte avec le réseau, juste après une connexion : le serveur dit pour qui. Aucun nom n'est
  // montré avant sa réponse.
  function verifierAgent() {
    if (verification) return;
    verification = 'en cours';
    avecDelai(fetch(URL_JETON, { credentials: 'same-origin', cache: 'no-store',
      headers: { 'Accept': 'application/json', 'X-Seniors-Automatique': '1' } })
      .then(function (r) { return r.ok ? r.json() : null; }), DELAI_DECONNEXION)
      .catch(function () { return null; })
      .then(function (j) {
        verification = 'faite';
        if (!j || j.agent !== agent) { masquerOnglet(); return; }
        noterSession(); effacerDonneesDesAutres(); majBandeau(); rendrePage(); rafraichir(true);
      });
  }

  function pluriel(n, s, p) { return n <= 1 ? s : p; }
  function nPointages(n) { return n + ' ' + pluriel(n, 'pointage', 'pointages'); }
  function aujourdHui() {
    var d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  function identifiant() {
    var octets = new Uint8Array(16);
    (window.crypto || window.msCrypto).getRandomValues(octets);
    return Array.prototype.map.call(octets, function (o) { return ('0' + o.toString(16)).slice(-2); }).join('');
  }
  // Identifiant de la tablette (aucune donnée de personne) : noté au journal du serveur avec chaque envoi.
  function idAppareil() {
    var id = lire(CLE_APPAREIL, '');
    if (typeof id !== 'string' || !/^[0-9a-f]{32}$/.test(id)) {
      id = identifiant();
      try { localStorage.setItem(CLE_APPAREIL, JSON.stringify(id)); } catch (e) { /* plein */ }
    }
    return id;
  }
  function message(texte, genre) {
    // Message commun (core/static/core/seniors.js) : annoncé aux lecteurs d'écran, bouton « Fermer », erreurs
    // gardées jusqu'à leur fermeture.
    if (typeof window.SeniorsMessage === 'function') { window.SeniorsMessage(texte, genre); return; }
    var zone = document.getElementById('toasts');
    if (!zone) return;
    var t = document.createElement('div');
    t.className = 'toast ' + (genre || 'success');
    t.setAttribute('role', 'status');
    t.textContent = texte;
    zone.appendChild(t);
    setTimeout(function () { t.classList.add('fin'); setTimeout(function () { t.remove(); }, 450); }, 6000);
  }
  // Message à montrer sur la page suivante (après un changement de page).
  function annoncer(texte, genre) {
    try {
      var liste = JSON.parse(sessionStorage.getItem(CLE_ANNONCES) || '[]');
      liste.push({ texte: texte, genre: genre || 'success' });
      sessionStorage.setItem(CLE_ANNONCES, JSON.stringify(liste));
    } catch (e) { /* rien */ }
  }
  function afficherAnnonces() {
    try {
      var liste = JSON.parse(sessionStorage.getItem(CLE_ANNONCES) || '[]');
      sessionStorage.removeItem(CLE_ANNONCES);
      liste.forEach(function (a) { if (a && a.texte) message(a.texte, a.genre); });
    } catch (e) { /* rien */ }
  }

  // Éléments utiles seulement sans réseau (bouton « Pointage hors connexion » de l'Accueil).
  function majHorsLigneSeulement() {
    document.querySelectorAll('[data-hors-ligne-seulement]').forEach(function (e) { e.hidden = navigator.onLine; });
  }

  // --- File d'envoi --------------------------------------------------------------------------------------
  function file() { var f = lire(CLE_FILE, []); return Array.isArray(f) ? f : []; }
  // Pointages de cet agent à envoyer (les refusés attendent « Réessayer » ou « Abandonner », MET-02).
  function mesEnvois() { return file().filter(function (e) { return e.agent === agent && !e.refus; }); }
  // Pointages refusés par le serveur, gardés sur la tablette : ceux de cet agent, et ceux d'un collègue que cet agent
  // a essayé d'envoyer à son nom.
  function refuses() {
    return file().filter(function (e) {
      return e.refus && (e.agent === agent || e.refus.par === agent);
    });
  }
  function nomDe(envoi) { return envoi.agent === agent ? 'vous' : (envoi.agent_nom || 'un collègue'); }
  // Pointages laissés sur la tablette par d'autres agents, regroupés par agent (ordre d'arrivée dans la file).
  function parCollegue() {
    var groupes = [];
    file().forEach(function (e) {
      if (e.agent === agent) return;
      var g = groupes.filter(function (x) { return x.agent === e.agent; })[0];
      if (!g) { g = { agent: e.agent, nom: e.agent_nom || 'un collègue', envois: [], envoyables: [] }; groupes.push(g); }
      g.envois.push(e);
      if (!e.refus && (e.refuse_pour || []).indexOf(agent) === -1) g.envoyables.push(e);
    });
    return groupes;
  }
  // « 2 pointages de Claire Fabre et 1 pointage de Paul Martin »
  function texteCollegues(groupes) {
    return groupes.map(function (g) { return nPointages(g.envois.length) + ' de ' + g.nom; })
      .join(', ').replace(/, ([^,]*)$/, ' et $1');
  }

  // --- Départ (« Quitter ») ------------------------------------------------------------------------------
  // Demande de déconnexion gardée sur la tablette (« Quitter » sans réseau) pour l'agent de cette page.
  function departEnAttente() {
    var d = lire(CLE_DEPART, null);
    return d && d.agent === agent ? d : null;
  }

  function majBandeau(texte) {
    majCollegues();
    majRefus();
    var bandeau = document.getElementById('bandeau-hors-connexion');
    if (!bandeau) return;
    var n = mesEnvois().length;
    var contenu = document.getElementById('bandeau-hors-connexion-texte');
    if (departEnAttente()) {
      contenu.textContent = 'Pas de réseau : la déconnexion n’est pas encore faite. Verrouillez la tablette : la ' +
        'déconnexion se fera d’elle-même au retour du réseau.' + (n ? ' ' + nPointages(n) + ' en attente d’envoi.' : '');
      bandeau.className = 'offline-strip';
      bandeau.hidden = false;
    } else if (!navigator.onLine) {
      contenu.textContent = 'Hors connexion — ' + n + ' ' + pluriel(n, 'pointage', 'pointages') + ' en attente d’envoi';
      bandeau.className = 'offline-strip';
      bandeau.hidden = false;
    } else if (n || texte) {
      contenu.textContent = texte || (n + ' ' + pluriel(n, 'pointage', 'pointages') + ' en attente d’envoi…');
      bandeau.className = 'offline-strip envoi';
      bandeau.hidden = false;
    } else {
      bandeau.hidden = true;
    }
  }

  // Bandeau « pointages d'un collègue en attente » (DRO-09, MET-01), avec le bouton pour les envoyer à son nom.
  function majCollegues() {
    var zone = document.getElementById('hc-collegues');
    if (!zone) return;
    var groupes = parCollegue();
    if (!groupes.length || departEnAttente()) { zone.hidden = true; return; }
    var n = groupes.reduce(function (t, g) { return t + g.envois.length; }, 0);
    var envoyables = groupes.reduce(function (t, g) { return t + g.envoyables.length; }, 0);
    var le = pluriel(n, 'l’', 'les ');
    var texte = texteCollegues(groupes) + ' ' + pluriel(n, 'attend', 'attendent') + ' sur cette tablette. ' +
      (groupes.length === 1 ? groupes[0].nom + ' doit' : 'Chaque personne doit') +
      ' se reconnecter ici pour ' + le + 'envoyer' +
      (envoyables ? ', ou vous pouvez ' + pluriel(envoyables, 'l’', 'les ') + 'envoyer à votre nom.' : '.');
    document.getElementById('hc-collegues-texte').textContent = texte;
    var bouton = document.getElementById('hc-collegues-envoyer');
    bouton.textContent = pluriel(envoyables, 'L’envoyer à mon nom', 'Les envoyer à mon nom');
    bouton.hidden = !envoyables || !navigator.onLine;
    zone.hidden = false;
  }

  function envoyerCollegues() {
    var groupes = parCollegue().filter(function (g) { return g.envoyables.length; });
    if (!groupes.length) return;
    var liste = [];
    groupes.forEach(function (g) { liste = liste.concat(g.envoyables); });
    window.SeniorsConfirmer(pluriel(liste.length, 'Envoyer ce pointage à votre nom ?', 'Envoyer ces pointages à votre nom ?'),
      texteCollegues(groupes.map(function (g) { return { nom: g.nom, envois: g.envoyables }; })) + '. ' +
      pluriel(liste.length, 'Il sera enregistré', 'Ils seront enregistrés') + ' à votre nom ; le journal garde le ' +
      'nom de la personne qui a pointé. Seules les séances que vous avez le droit de pointer peuvent partir ainsi.', 'Oui, les envoyer', 'btn-primary', function () { envoyer(liste); });
  }

  // --- Pointages refusés (MET-02) ----------------------------------------------------------------------
  function majRefus() {
    var zone = document.getElementById('hc-refus');
    if (!zone) return;
    var liste = departEnAttente() ? [] : refuses();
    zone.textContent = '';
    zone.hidden = !liste.length;
    liste.forEach(function (e) {
      var ligne = el('div', 'offline-strip refus');
      var texte = (e.activite ? e.activite + ' : ' : '') +
        (e.agent !== agent ? 'Pointage de ' + nomDe(e) + ' — ' : '') + (e.refus.message || 'Envoi refusé.');
      ligne.appendChild(el('span', 'grow', texte));
      var reessayer = el('button', 'btn btn-sm', 'Réessayer');
      reessayer.type = 'button';
      reessayer.hidden = !navigator.onLine;
      reessayer.addEventListener('click', function () { reessayerEnvoi(e.id_client); });
      ligne.appendChild(reessayer);
      // Le pointage d'un collègue n'est abandonné ici que si le serveur en garde une copie (MET-01).
      if (e.agent === agent || e.refus.garde) {
        var abandonner = el('button', 'btn btn-sm btn-quiet', 'Abandonner');
        abandonner.type = 'button';
        abandonner.addEventListener('click', function () { abandonnerEnvoi(e.id_client); });
        ligne.appendChild(abandonner);
      }
      zone.appendChild(ligne);
    });
  }

  function marquerRefus(id, rep, garde) {
    ecrire(CLE_FILE, file().map(function (e) {
      if (e.id_client === id) {
        e.refus = { motif: rep.motif || '', message: rep.message || 'Envoi refusé.', garde: !!garde, par: agent };
      }
      return e;
    }));
  }

  function reessayerEnvoi(id) {
    var envoi = file().filter(function (e) { return e.id_client === id; })[0];
    if (!envoi) return;
    if (envoiEnCours) { message('Un envoi est en cours : réessayez dans un instant.', 'info'); return; }
    ecrire(CLE_FILE, file().map(function (e) { if (e.id_client === id) delete e.refus; return e; }));
    envoi = file().filter(function (e) { return e.id_client === id; })[0];
    envoyer(envoi.agent === agent ? null : [envoi]);
  }

  function abandonnerEnvoi(id) {
    var envoi = file().filter(function (e) { return e.id_client === id; })[0];
    if (!envoi) return;
    window.SeniorsConfirmer('Abandonner ce pointage ?',
      (envoi.activite ? envoi.activite + ' : ' : '') + 'le pointage est retiré de cette tablette. ' +
      (envoi.refus && envoi.refus.garde
        ? 'Une copie reste dans « Écarts hors connexion », où il peut encore être appliqué au pointage.'
        : 'Il faudra refaire le pointage de la séance avec le réseau.'),
      'Oui, abandonner', 'btn-red', function () {
        retirerDeLaFile(id);
        try { sessionStorage.removeItem(PREFIXE_CHOIX + envoi.seance); } catch (e) { /* rien */ }
        majBandeau(); rendrePage();
      });
  }

  function retirerDeLaFile(id) {
    ecrire(CLE_FILE, file().filter(function (e) { return e.id_client !== id; }));
  }
  // Pointage d'un collègue que cet agent ne peut pas envoyer : il reste dans la file, sans nouvel essai de sa part.
  function refuserPourMoi(id) {
    ecrire(CLE_FILE, file().map(function (e) {
      if (e.id_client === id) {
        e.refuse_pour = (e.refuse_pour || []).filter(function (a) { return a !== agent; }).concat([agent]);
      }
      return e;
    }));
  }
  // Ce qui part au serveur : sans le nom de l'agent ni les refus, gardés pour la tablette seulement.
  function corpsEnvoi(envoi) {
    var corps = {};
    Object.keys(envoi).forEach(function (cle) {
      if (cle !== 'agent_nom' && cle !== 'refuse_pour') corps[cle] = envoi[cle];
    });
    return corps;
  }

  // Séances dont le pointage a été réglé avec le serveur pendant la vie de la page (voir rafraichir).
  var seancesReglees = [];
  function oublierSeance(uuid) {
    seancesReglees.push(uuid);
    var donnees = lire(CLE_DONNEES, null);
    if (!donnees) return;
    donnees.seances = (donnees.seances || []).filter(function (s) { return s.uuid !== uuid; });
    ecrire(CLE_DONNEES, donnees);
  }

  // fetch abandonné s'il ne répond pas à temps, lecture de la réponse comprise ; « lire » lit la réponse.
  var requeteEnvoi = null;  // requête d'envoi en cours, que « Quitter » peut arrêter
  function demander(url, options, lireReponse) {
    var controle = window.AbortController ? new AbortController() : null;
    if (controle) options.signal = controle.signal;
    requeteEnvoi = controle;
    var minuterie = setTimeout(function () { if (controle) controle.abort(); }, DELAI_REQUETE);
    function fin() { clearTimeout(minuterie); if (requeteEnvoi === controle) requeteEnvoi = null; }
    return fetch(url, options).then(lireReponse).then(function (v) { fin(); return v; },
      function (e) { fin(); throw e; });
  }

  var envoiEnCours = false;
  // Issues après lesquelles le pointage quitte la tablette (MET-02) : enregistré, identique, en écart, ou déjà réglé
  // sur le serveur.
  var TERMINEES = ['applique', 'identique', 'conflit', 'retenu', 'ecarte', 'repris'];
  // Envoie les pointages de cet agent (ou la liste donnée : pointages d'un collègue, envoyés à son nom).
  function envoyer(choisis) {
    var liste = choisis || mesEnvois();
    if (sessionRemplacee()) return Promise.resolve();
    if (depart || envoiEnCours || !navigator.onLine || !liste.length) { majBandeau(); return Promise.resolve(); }
    envoiEnCours = true;
    majBandeau();
    // DES-01 : un pointage enregistré change l'accueil ; ses messages sont montrés après le rechargement.
    var enregistre = false;
    var aDire = [];
    function dire(texte, genre) { aDire.push({ texte: texte, genre: genre }); }
    return demander(URL_JETON,
      { credentials: 'same-origin', headers: { 'Accept': 'application/json', 'X-Seniors-Automatique': '1' } },
      function (r) {
        if (r.status === 401) throw new Error('session');
        if (!r.ok) throw new Error('reseau');
        return r.json();
      })
      .then(function (j) {
        if (j.agent !== agent) throw new Error('session');
        if (!serveurJoint) { serveurJoint = true; rendrePage(); }
        return liste.reduce(function (suite, envoi) {
          return suite.then(function () {
            if (arretEnvoi) throw new Error('arret');
            return demander(URL_ENVOI, {
              method: 'POST', credentials: 'same-origin',
              headers: { 'Content-Type': 'application/json', 'Accept': 'application/json', 'X-CSRFToken': j.jeton,
                         'X-Seniors-Automatique': '1' },
              body: JSON.stringify(corpsEnvoi(envoi))
            }, function (r) {
              if (r.status === 401 || r.status === 403) throw new Error('session');
              return r.json().then(function (rep) {
                if (!r.ok && rep.motif === 'identifiant') {
                  // Identifiant déjà pris par un autre envoi : nouvel identifiant, nouvel essai au prochain envoi.
                  ecrire(CLE_FILE, file().map(function (x) {
                    if (x.id_client === envoi.id_client) x.id_client = identifiant();
                    return x;
                  }));
                  return;
                }
                if (envoi.agent !== agent && !r.ok && (rep.motif === 'droits' || rep.motif === 'jeton')) {
                  // Jamais effacé sans que la personne qui l'a fait l'ait envoyé (MET-01) : il reste pour elle.
                  refuserPourMoi(envoi.id_client);
                  dire((envoi.activite ? envoi.activite + ' : ' : '') + 'le pointage de ' + nomDe(envoi) +
                    ' reste sur la tablette (' + (rep.motif === 'droits' ? 'vous ne pouvez pas pointer cette séance'
                      : 'cette personne doit l’envoyer elle-même en se reconnectant ici') + ').', 'warning');
                  return;
                }
                var prefixe = (envoi.activite ? envoi.activite + ' : ' : '') +
                  (envoi.agent !== agent ? 'Pointage de ' + nomDe(envoi) + ' — ' : '');
                if (TERMINEES.indexOf(rep.issue) === -1 && rep.motif !== 'laisse') {
                  // Refusé (MET-02) : gardé sur la tablette, avec « Réessayer » et « Abandonner ».
                  marquerRefus(envoi.id_client, rep, r.ok && rep.garder);
                  dire(prefixe + rep.message, 'error');
                  return;
                }
                retirerDeLaFile(envoi.id_client);
                oublierSeance(envoi.seance);
                // Le serveur a répondu : les choix gardés par l'écran de pointage n'ont plus d'utilité.
                try { sessionStorage.removeItem(PREFIXE_CHOIX + envoi.seance); } catch (e) { /* rien */ }
                if (rep.issue === 'conflit') {
                  dire(prefixe + rep.message, 'warning');
                  ecrire('seniors.hc.ecart', rep.ecart);
                } else {
                  dire(prefixe + rep.message, rep.issue === 'refuse' ? 'info' : 'success');
                }
                enregistre = true;
              });
            });
          });
        }, Promise.resolve());
      })
      .catch(function (erreur) {
        if (erreur && erreur.message === 'session') {
          majBandeau('Pointages en attente : reconnectez-vous pour les envoyer.');
        }
      })
      .then(function () {
        envoiEnCours = false;
        // DES-01 : sur l'accueil, la ligne de la séance doit montrer « Pointage fait » : la page est rechargée et
        // les messages y sont montrés.
        // Jamais pendant « Quitter » : la déconnexion suit l'envoi (DRO-07).
        if (enregistre && !depart && !departEnCours && document.getElementById('seances-du-jour')) {
          aDire.forEach(function (a) { annoncer(a.texte, a.genre); });
          window.location.reload();
          return;
        }
        aDire.forEach(function (a) { message(a.texte, a.genre); });
        majBandeau(); afficherEcart(); rendrePage();
      });
  }

  function afficherEcart() {
    if (window.location.pathname.indexOf('/accueil/ecarts-hors-connexion/') === 0) {
      effacer('seniors.hc.ecart');  // l'agent consulte les écarts : l'alerte a joué son rôle
      return;
    }
    var lien = lire('seniors.hc.ecart', null);
    var zone = document.getElementById('hc-ecart');
    if (!lien || !zone) return;
    zone.hidden = false;
    zone.querySelector('a').setAttribute('href', lien);
  }

  // --- Données du jour -----------------------------------------------------------------------------------
  function rafraichir(force) {
    if (depart || sessionRemplacee() || departEnAttente() || !navigator.onLine) return;
    var derniere = lire(CLE_RAFRAICHI, 0);
    if (!force && Date.now() - derniere < 5 * 60 * 1000) return;
    var regleesAuDepart = seancesReglees.length;
    // L'identifiant de la tablette entre dans le jeton : le pointage laissé ici ne part, au nom d'un collègue, que
    // depuis cette même tablette.
    fetch(URL_DONNEES + '?appareil=' + encodeURIComponent(idAppareil()), { credentials: 'same-origin', headers: { 'Accept': 'application/json', 'X-Seniors-Automatique': '1' } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || depart || departEnAttente()) return;
        // Séances d'un autre agent, connecté depuis : elles ne sont pas gardées au nom de celui de cette page.
        if (d.agent !== agent) { masquerOnglet(); return; }
        if (sessionRemplacee()) return;
        serveurJoint = true;
        // Au retour du réseau, un pointage de la file a été réglé pendant cette demande : ces données, calculées avant
        // lui, proposeraient de refaire un pointage déjà enregistré. La séance en est retirée (comme oublierSeance), et
        // les données sont demandées de nouveau.
        var recentes = seancesReglees.slice(regleesAuDepart);
        d.seances = d.seances.filter(function (s) { return recentes.indexOf(s.uuid) === -1; });
        ecrire(CLE_JETON, { agent: agent, jour: d.jour, limite: d.limite, jeton: d.jeton_limite });
        // Date limite déjà passée (séances du jour finies depuis plus que la marge) : les noms ne sont pas gardés.
        if (depassee(d.limite)) { effacer(CLE_DONNEES); } else { ecrire(CLE_DONNEES, d); }
        ecrire(CLE_RAFRAICHI, Date.now());
        rendrePage();
        garderPage();
        if (recentes.length) rafraichir(true);
      })
      .catch(function () { /* hors ligne */ });
  }

  // Demande au service worker de recharger et ranger la page hors connexion, pour l'agent connecté. Sans cela,
  // après « Quitter » (qui vide le cache), la page manquerait le jour où le réseau ne passe pas.
  function garderPage() {
    if (depart || sessionRemplacee() || departEnAttente() || !('serviceWorker' in navigator) || !document.body.dataset.sw) return;
    navigator.serviceWorker.ready.then(function (inscription) {
      if (!depart && inscription.active) inscription.active.postMessage({ type: 'garder-page' });
    }).catch(function () { /* rien */ });
  }

  function depassee(limite) {
    var l = Date.parse(limite || '');
    return isNaN(l) || Date.now() > l;
  }
  // Jeton de la date limite pour cet agent et ce jour (même passée : il accompagne un pointage fait en ligne
  // quand le réseau ne répond pas, que le serveur reçoit alors dans la même session).
  function jetonDuJour() {
    var j = lire(CLE_JETON, null);
    return j && j.agent === agent && j.jour === aujourdHui() && typeof j.jeton === 'string' ? j : null;
  }
  // Période sans réseau terminée pour cet agent aujourd'hui (DRO-08).
  function periodeTerminee() {
    var j = jetonDuJour();
    return !!j && depassee(j.limite);
  }
  // Données du jour utilisables : du bon agent, du jour, avant la date limite donnée par le serveur et sans
  // « Quitter » en attente. Sinon, les noms sont effacés de la tablette.
  function donneesDuJour() {
    if (sessionRemplacee()) return null;
    var d = lire(CLE_DONNEES, null);
    if (!d || d.agent !== agent || d.jour !== aujourdHui()) return null;
    if (departEnAttente() || depassee(d.limite)) {
      effacer(CLE_DONNEES);
      return null;
    }
    return d;
  }

  // --- Mise en file d'un pointage (utilisé aussi par pointage.js) ---------------------------------------
  function enregistrer(seance, activite, presences) {
    if (sessionRemplacee()) return;
    var f = file();
    var jeton = jetonDuJour();
    f.push({ id_client: identifiant(), seance: seance, activite: activite, valide_le: new Date().toISOString(),
             presences: presences, agent: agent, agent_nom: agentNom, appareil: idAppareil(),
             jeton: jeton ? jeton.jeton : '' });
    ecrire(CLE_FILE, f);
    majBandeau();
  }

  window.SeniorsHorsConnexion = {
    // Met le pointage de l'écran 7.2 dans la file, puis ouvre la page hors connexion. « texte » et « genre » :
    // message montré à l'agent sur cette page (par défaut, celui du mode hors connexion).
    enregistrerPointage: function (form, etat, texte, genre) {
      var presences = {};
      Object.keys(etat).forEach(function (nom) {
        if (nom.indexOf('etat-') === 0) presences[nom.slice(5)] = etat[nom] !== 'absent';
      });
      enregistrer(form.dataset.seance, form.dataset.activite || '', presences);
      annoncer(texte || 'Pointage gardé sur la tablette : il sera envoyé dès le retour de la connexion.', genre);
      window.location.href = URL_PAGE;
    },
    // Message à montrer sur la page suivante (genre : success, warning, error ou info).
    annoncer: annoncer
  };

  // --- Page de pointage hors connexion -------------------------------------------------------------------
  function el(nom, classe, texte) {
    var e = document.createElement(nom);
    if (classe) e.className = classe;
    if (texte !== undefined) e.textContent = texte;
    return e;
  }

  function seanceDemandee() {
    var m = window.location.pathname.match(/^\/accueil\/pointage\/([0-9a-f-]{36})\/?$/);
    if (m) return m[1];
    return new URLSearchParams(window.location.search).get('seance');
  }

  // « force » : redessine même si un pointage est en cours de saisie. Sinon (rafraîchissement, envoi, retour du
  // réseau), un pointage ouvert n'est jamais redessiné : les choix de l'agent seraient perdus.
  function rendrePage(force) {
    var racine = document.getElementById('hors-connexion');
    if (!racine || (!force && racine.dataset.saisie)) return;
    var uuid = racine.dataset.ouverte || seanceDemandee();
    var donnees = donneesDuJour();
    var seance = donnees && uuid ? donnees.seances.filter(function (s) { return s.uuid === uuid; })[0] : null;
    // Le focus était dans la partie redessinée (ou l'agent vient d'agir) : il est remis sur le titre de la page,
    // pour ne pas être perdu (lecteur d'écran, clavier).
    var focusDedans = racine.contains(document.activeElement);
    racine.textContent = '';
    racine.dataset.avecNoms = donnees ? '1' : '';
    if (seance && !racine.dataset.fermee) { rendrePointage(racine, seance); } else { rendreListe(racine, donnees); }
    var titre = racine.querySelector('h1');
    if (titre) {
      titre.setAttribute('tabindex', '-1');
      if (force || focusDedans) { try { titre.focus(); } catch (e) { /* rien */ } }
    }
  }

  // Pictogramme décoratif (mêmes tracés que core/charte.py), caché aux lecteurs d'écran.
  var TRACES = { check: 'm5 12.5 4.5 4.5L19 7.5', x: 'M6.5 6.5l11 11M17.5 6.5l-11 11' };
  function icone(nom) {
    var ns = 'http://www.w3.org/2000/svg';
    var svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class', 'ic');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    var trace = document.createElementNS(ns, 'path');
    trace.setAttribute('d', TRACES[nom]);
    svg.appendChild(trace);
    return svg;
  }

  // Date limite passée (ou « Quitter » en attente) pendant que la page montre des noms : ils disparaissent, même
  // au milieu d'un pointage.
  // `pointage` : appelé à la validation d'un pointage ouvert.
  function verifierLimite(pointage) {
    var racine = document.getElementById('hors-connexion');
    if (!racine || !racine.dataset.avecNoms) return;
    var donnees = donneesDuJour();
    var ouverte = donnees && racine.dataset.saisie && racine.dataset.ouverte
      ? donnees.seances.filter(function (x) { return x.uuid === racine.dataset.ouverte; })[0] : null;
    if (donnees && !(ouverte && depassee(ouverte.limite))) return;
    racine.dataset.fermee = '1'; racine.dataset.ouverte = '';
    rendrePage(true);
    if (departEnAttente()) return;
    message(donnees ? 'Le délai pour pointer cette séance sans réseau est dépassé : faites le pointage avec le réseau.'
      : 'La période de pointage sans réseau est terminée sur cette tablette.', pointage ? 'error' : 'warning');
  }

  function rendreListe(racine, donnees) {
    racine.dataset.ouverte = '';
    racine.dataset.saisie = '';
    var tete = el('div', 'page-head');
    var titre = el('div');
    titre.appendChild(el('h1', '', 'Pointage hors connexion'));
    if (!donnees && (departEnAttente() || periodeTerminee())) {
      tete.appendChild(titre);
      racine.appendChild(tete);
      racine.appendChild(el('div', 'card pad-lg lead center', departEnAttente()
        ? 'Vous avez demandé à quitter. Pas de réseau : la déconnexion n’est pas encore faite. Verrouillez la ' +
          'tablette : la déconnexion se fera d’elle-même au retour du réseau. Les noms des inscrits ne sont plus ' +
          'affichés.'
        : 'La période de pointage sans réseau est terminée sur cette tablette : les noms des inscrits ne sont plus ' +
          'affichés. Faites le pointage avec le réseau, ou reconnectez-vous quand il revient.'));
      return;
    }
    titre.appendChild(el('div', 'sub', navigator.onLine
      ? 'Séances du jour gardées sur cette tablette. La connexion est revenue : les pointages en attente partent ' +
        'tout seuls, et « Faire le pointage » ouvre l’écran de pointage habituel.'
      : 'Pas de réseau : vous pouvez pointer, le pointage sera envoyé au retour de la connexion.'));
    tete.appendChild(titre);
    racine.appendChild(tete);
    var enAttente = {};  // séance → pointage en attente dans la file (de cet agent ou d'un collègue)
    file().forEach(function (e) { if (!enAttente[e.seance] || e.agent === agent) enAttente[e.seance] = e; });
    if (!donnees || !donnees.seances.length) {
      racine.appendChild(el('div', 'card pad-lg lead center',
        'Aucune séance du jour n’est gardée sur cette tablette. Ouvrez l’accueil quand la connexion revient.'));
      return;
    }
    var liste = el('div', 'rows');
    donnees.seances.forEach(function (s) {
      var ligne = el('div', 'lrow jour-ligne');
      var heure = el('div', 'timebox');
      heure.appendChild(el('b', '', s.horaire.split(' – ')[0]));
      heure.appendChild(el('span', '', 'à ' + (s.horaire.split(' – ')[1] || '')));
      ligne.appendChild(heure);
      var texte = el('div', 'grow');
      texte.appendChild(el('div', 't1', s.activite));
      texte.appendChild(el('div', 't2', (s.lieu || 'Lieu non précisé') + ' · ' + s.inscrits.length + ' ' + pluriel(s.inscrits.length, 'inscrit', 'inscrits')));
      ligne.appendChild(texte);
      var action = el('div', 'action');
      var commence = new Date(s.debut) <= new Date();
      if (enAttente[s.uuid] && enAttente[s.uuid].refus) {
        // Refusé par le serveur (MET-02) : « Réessayer » ou « Abandonner » dans le bandeau en haut de la page.
        ligne.appendChild(el('span', 'pill pill-red', 'Envoi refusé'));
        action.appendChild(el('span', 'btn btn-quiet btn-block is-disabled', 'Voir en haut de la page'));
      } else if (enAttente[s.uuid]) {
        ligne.appendChild(el('span', 'pill pill-amber', enAttente[s.uuid].agent === agent ? 'En attente d’envoi'
          : 'Pointage de ' + nomDe(enAttente[s.uuid]) + ' en attente'));
        action.appendChild(el('span', 'btn btn-quiet btn-block is-disabled', 'Pointage fait'));
      } else if (s.pointe) {
        ligne.appendChild(el('span', 'pill pill-green', 'Pointage fait'));
        action.appendChild(el('span', 'btn btn-quiet btn-block is-disabled', 'Déjà validé'));
      } else if (!commence) {
        action.appendChild(el('span', 'btn btn-quiet btn-block is-disabled', 'Pointage à ' + s.horaire.split(' – ')[0]));
      } else if (navigator.onLine && serveurJoint) {
        // Réseau présent et serveur joint : l'écran de pointage habituel (ordre, « Ajouter une personne », avertissement si la
        // séance est ouverte sur un autre appareil). Si le réseau ne répond pas, le service worker remontre cette
        // page, qui ouvre alors directement le pointage de la séance demandée.
        var lien = el('a', 'btn btn-primary btn-block', 'Faire le pointage');
        lien.href = URL_POINTAGE + s.uuid + '/';
        action.appendChild(lien);
      } else if (depassee(s.limite)) {
        // Délai sans réseau passé pour cette séance (fin de la séance plus la marge) : le serveur refuserait.
        action.appendChild(el('span', 'btn btn-quiet btn-block is-disabled', 'Délai sans réseau dépassé'));
      } else {
        var bouton = el('button', 'btn btn-primary btn-block', 'Faire le pointage');
        bouton.type = 'button';
        bouton.addEventListener('click', function () {
          window.scrollTo(0, 0); racine.dataset.ouverte = s.uuid; racine.dataset.fermee = ''; rendrePage(true);
        });
        action.appendChild(bouton);
      }
      ligne.appendChild(action);
      liste.appendChild(ligne);
    });
    racine.appendChild(liste);
  }

  function rendrePointage(racine, s) {
    racine.dataset.saisie = '1';
    // Préférences mémorisées sur l'appareil par l'écran de pointage habituel (ordre et affichage des noms).
    var ordre = lireTexte(CLE_ORDRE, 'inscription');
    var affichage = lireTexte(CLE_AFFICHAGE, 'prenom');
    var nomAffiche = function (p) { return affichage === 'nom' ? p.nom + ' ' + p.prenom : p.prenom + ' ' + p.nom; };
    var cleAlpha = function (p) { return (p.nom + ' ' + p.prenom).toLocaleLowerCase('fr'); };
    var inscrits = s.inscrits.slice().sort(ordre === 'alpha'
      ? function (a, b) { return cleAlpha(a).localeCompare(cleAlpha(b), 'fr'); }
      : function (a, b) { return (a.ordre || 0) - (b.ordre || 0); });
    var haut = el('div', 'pt-top');
    var retour = el('button', 'back', '← Retour');
    retour.type = 'button';
    retour.addEventListener('click', function () {
      racine.dataset.fermee = '1'; racine.dataset.ouverte = ''; rendrePage(true);
    });
    haut.appendChild(retour);
    var titre = el('div');
    titre.appendChild(el('h1', '', s.activite));
    titre.appendChild(el('div', 'sub', 'Aujourd’hui · ' + s.horaire + (s.lieu ? ' · ' + s.lieu : '')));
    haut.appendChild(titre);
    var compte = el('div', 'count');
    compte.appendChild(el('b', '', String(s.inscrits.length)));
    compte.appendChild(el('span', '', pluriel(s.inscrits.length, 'inscrit', 'inscrits')));
    haut.appendChild(compte);
    racine.appendChild(haut);
    racine.appendChild(el('div', 'pt-hint a', 'Hors connexion : tout le monde est noté présent. Touchez « Absent » pour les personnes qui ne sont pas venues. Le pointage sera envoyé au retour de la connexion.'));
    var liste = el('div', 'pt-list');
    inscrits.forEach(function (p) {
      var ligne = el('div', 'pt-row');
      ligne.appendChild(el('div', 'pt-name', nomAffiche(p)));
      // Même balisage que l'écran de pointage en ligne : groupe nommé par la personne.
      var boutons = el('div', 'pt-btns');
      boutons.setAttribute('role', 'radiogroup');
      boutons.setAttribute('aria-label', nomAffiche(p));
      [['present', 'Présent', 'p'], ['absent', 'Absent', 'a']].forEach(function (b) {
        var label = el('label', 'pt-btn ' + b[2]);
        var input = el('input');
        input.type = 'radio'; input.name = 'etat-' + p.uuid; input.value = b[0]; input.checked = b[0] === 'present';
        label.appendChild(input);
        label.appendChild(icone(b[0] === 'present' ? 'check' : 'x'));
        label.appendChild(document.createTextNode(b[1]));
        boutons.appendChild(label);
      });
      ligne.appendChild(boutons);
      liste.appendChild(ligne);
    });
    if (!s.inscrits.length) liste.appendChild(el('div', 'card pad lead', 'Personne n’est inscrit à cette séance.'));
    racine.appendChild(liste);
    // Choix en cours gardés dans l'onglet, au même endroit que l'écran de pointage habituel (pointage.js) : ils sont
    // repris si la page se recharge, et effacés après la réponse du serveur ou à « Quitter ».
    var cleChoix = PREFIXE_CHOIX + s.uuid;
    try {
      var sauve = JSON.parse(sessionStorage.getItem(cleChoix) || 'null') || {};
      Array.prototype.forEach.call(liste.querySelectorAll('input[type="radio"]'), function (r) {
        if (Object.prototype.hasOwnProperty.call(sauve, r.name)) r.checked = sauve[r.name] === r.value;
      });
    } catch (e) { /* rien */ }
    liste.addEventListener('change', function () {
      var choix = {};
      Array.prototype.forEach.call(liste.querySelectorAll('input[type="radio"]:checked'), function (r) {
        choix[r.name] = r.value;
      });
      try { sessionStorage.setItem(cleChoix, JSON.stringify(choix)); } catch (e) { /* rien */ }
    });
    var barre = el('div', 'pt-bar');
    var interieur = el('div', 'pt-bar-in');
    var resume = el('div', 'pt-sum');
    resume.setAttribute('aria-live', 'polite');
    interieur.appendChild(resume);
    var valider = el('button', 'btn btn-primary btn-lg', 'Valider le pointage');
    valider.type = 'button';
    interieur.appendChild(valider);
    barre.appendChild(interieur);
    racine.appendChild(barre);
    function etat() {
      var presences = {}, absents = [];
      inscrits.forEach(function (p) {
        var abs = racine.querySelector('input[name="etat-' + p.uuid + '"][value="absent"]');
        presences[p.uuid] = !(abs && abs.checked);
        if (abs && abs.checked) absents.push(nomAffiche(p));
      });
      return { presences: presences, absents: absents };
    }
    function compter() {
      var e = etat(), a = e.absents.length, p = s.inscrits.length - a;
      resume.textContent = p + ' ' + pluriel(p, 'présent', 'présents') + ' · ' + a + ' ' + pluriel(a, 'absent', 'absents');
    }
    racine.addEventListener('change', compter);
    compter();
    valider.addEventListener('click', function () {
      var e = etat();
      var texte = (s.inscrits.length - e.absents.length) + ' présent(s), ' + e.absents.length + ' absent(s).' +
        (e.absents.length ? ' Absent(s) : ' + e.absents.join(', ') + '.' : '');
      if (!donneesDuJour() || depassee(s.limite)) { verifierLimite(true); return; }
      window.SeniorsConfirmer('Valider le pointage ?', texte, 'Oui, valider', 'btn-primary', function () {
        if (!donneesDuJour() || depassee(s.limite)) { verifierLimite(true); return; }
        enregistrer(s.uuid, s.activite, e.presences);
        message('Pointage gardé sur la tablette : il sera envoyé dès le retour de la connexion.');
        racine.dataset.fermee = '1'; racine.dataset.ouverte = '';
        rendrePage(true);
        envoyer();
      });
    });
  }

  // --- Déconnexion (« Quitter ») ----------------------------------------------------------------------
  // Efface de la tablette les données de l'agent qui part (séances du jour, noms des inscrits, cache de la page hors
  // connexion). Restent : la file d'envoi (les pointages de chacun partent quand leur auteur se reconnecte, MET-01),
  // l'identifiant de la tablette et les préférences d'affichage du pointage (ordre, « Prénom Nom »).
  function nettoyer() {
    // Ce qui est gardé pour un autre agent, connecté depuis dans un autre onglet, n'est pas touché.
    [CLE_DONNEES, CLE_JETON, CLE_DEPART].forEach(function (cle) {
      var v = lire(cle, null);
      if (!v || v.agent !== agent) return;
      effacer(cle);
      if (cle === CLE_DONNEES) effacer(CLE_RAFRAICHI);
    });
    effacer('seniors.hc.ecart');
    if (lire(CLE_SESSION, null) === agent) effacer(CLE_SESSION);
    try { sessionStorage.clear(); } catch (err) { /* rien */ }
  }

  function partirLocalement() {
    depart = true;
    nettoyer();
    // Le service worker abandonne une remise en cache de la page encore en route, et vide aussi son cache.
    try {
      if (navigator.serviceWorker && navigator.serviceWorker.controller) {
        navigator.serviceWorker.controller.postMessage({ type: 'oublier' });
      }
    } catch (err) { /* rien */ }
    var vider = (window.caches && caches.keys) ? caches.keys().then(function (noms) {
      return Promise.all(noms.filter(function (n) { return n.indexOf('seniors-') === 0; })
        .map(function (n) { return caches.delete(n); }));
    }).catch(function () { /* rien */ }) : Promise.resolve();
    return vider.then(function () { nettoyer(); window.location.href = URL_CONNEXION; });
  }

  function avecDelai(promesse, delai) {
    return new Promise(function (resoudre, rejeter) {
      var minuterie = setTimeout(function () { rejeter(new Error('delai')); }, delai);
      promesse.then(function (v) { clearTimeout(minuterie); resoudre(v); },
        function (e) { clearTimeout(minuterie); rejeter(e); });
    });
  }

  // Ferme la session sur le serveur. Réussit si le serveur a répondu (session fermée, ou déjà fermée) ; échoue
  // sans réseau ou sans réponse à temps.
  function deconnecterServeur() {
    return avecDelai(fetch(URL_JETON, { credentials: 'same-origin', cache: 'no-store',
      headers: { 'Accept': 'application/json', 'X-Seniors-Automatique': '1' } })
      .then(function (r) {
        if (r.status === 401) return null;  // session déjà fermée
        if (!r.ok) throw new Error('reseau');
        return r.json().then(function (j) { return j.agent === agent ? j.jeton : null; });
      })
      .then(function (csrf) {
        if (csrf === null) return;  // déjà fermée, ou une autre session a pris sa place
        return fetch(URL_DECONNEXION, {
          method: 'POST', credentials: 'same-origin',
          headers: { 'Accept': 'application/json', 'X-CSRFToken': csrf,
                     'Content-Type': 'application/x-www-form-urlencoded' },
          body: 'csrfmiddlewaretoken=' + encodeURIComponent(csrf)
        }).then(function (r) { if (!r.ok) throw new Error('reseau'); });
      }), delaiDepart);
  }

  // Sans réseau : les noms disparaissent tout de suite, la demande de déconnexion est gardée et renvoyée d'office.
  function departSansReseau() {
    ecrire(CLE_DEPART, { agent: agent, demande_le: new Date().toISOString() });
    effacer(CLE_DONNEES); effacer(CLE_RAFRAICHI);
    try {
      Object.keys(sessionStorage).forEach(function (cle) {
        if (cle.indexOf(PREFIXE_CHOIX) === 0) sessionStorage.removeItem(cle);
      });
    } catch (err) { /* rien */ }
    annoncer('Pas de réseau : la déconnexion n’est pas possible pour l’instant. Verrouillez la tablette : la ' +
      'déconnexion se fera d’elle-même au retour du réseau.', 'warning');
    // La page affichée (accueil, pointage…) peut montrer des noms : la page hors connexion les remplace.
    window.location.href = URL_PAGE;
  }

  // Envoi avant une déconnexion : arrêté au bout de DELAI_DECONNEXION si le réseau ne répond pas. Ce qui n'est pas
  // parti reste dans la file (le serveur reconnaît un pointage reçu deux fois).
  var arretEnvoi = false;
  var delaiDepart = DELAI_DECONNEXION;  // raccourci quand le réseau n'a déjà pas répondu à l'envoi
  function envoyerAvantDepart() {
    delaiDepart = DELAI_DECONNEXION;
    var minuterie = setTimeout(function () {
      arretEnvoi = true; delaiDepart = DELAI_DECONNEXION / 2;
      if (requeteEnvoi) requeteEnvoi.abort();
    }, DELAI_DECONNEXION);
    function fin() { clearTimeout(minuterie); arretEnvoi = false; }
    return envoyer().then(fin, function (e) { fin(); throw e; });
  }

  var departEnCours = false;
  function quitter() {
    if (departEnCours) return;
    if (sessionRemplacee()) return;
    departEnCours = true;
    if (navigator.onLine) message('Déconnexion en cours…', 'info');
    // Les pointages de l'agent partent d'abord s'il y a du réseau ; ceux qui restent restent dans la file.
    envoyerAvantDepart().then(deconnecterServeur).then(partirLocalement, function () {
      departEnCours = false;
      departSansReseau();
    });
  }

  // Demande de déconnexion gardée (« Quitter » sans réseau) : renvoyée dès que le réseau revient.
  function reprendreDepart() {
    var d = lire(CLE_DEPART, null);
    if (!d) return;
    if (d.agent !== agent) {
      // Demande d'un agent dont la session a été remplacée par celle de cette page : plus rien à fermer. Un ancien
      // onglet, lui, ne touche pas à la demande de l'agent connecté.
      if (!sessionRemplacee() && lire(CLE_SESSION, null) === agent) effacer(CLE_DEPART);
      return;
    }
    if (departEnCours || !navigator.onLine) return;
    departEnCours = true;
    envoyerAvantDepart().then(deconnecterServeur).then(function () {
      annoncer('La déconnexion demandée sans réseau est faite.', 'success');
      return partirLocalement();
    }, function () { departEnCours = false; });
  }

  function deconnexion() {
    document.querySelectorAll('form.js-deconnexion').forEach(function (form) {
      form.addEventListener('submit', function (e) {
        if (form.dataset.confirme === '1') return;
        e.preventDefault();
        if (!window.fetch || !window.Promise) {
          // Navigateur trop ancien : envoi classique ; la file d'envoi reste sur la tablette.
          depart = true; nettoyer(); form.dataset.confirme = '1'; form.submit();
          return;
        }
        var f = file();
        if (!f.length) { quitter(); return; }
        // Toute la file est comptée, pour chaque agent ; rien n'est effacé (DRO-09, MET-01).
        var miens = f.filter(function (x) { return x.agent === agent; }).length;
        var groupes = parCollegue();
        var parties = [];
        if (miens) parties.push(nPointages(miens) + ' de vous');
        if (groupes.length) parties.push(texteCollegues(groupes));
        window.SeniorsConfirmer(
          pluriel(f.length, 'Un pointage n’est pas encore envoyé', f.length + ' pointages ne sont pas encore envoyés'),
          'En attente sur cette tablette : ' + parties.join(', ').replace(/, ([^,]*)$/, ' et $1') + '. Ils ne ' +
          'sont pas effacés : chacun partira quand la personne qui l’a fait se reconnectera sur cette tablette' +
          (miens ? ' (vous, pour les vôtres)' : '') + '.', 'Me déconnecter', 'btn-primary', quitter);
      });
    });
    var bouton = document.getElementById('hc-collegues-envoyer');
    if (bouton) bouton.addEventListener('click', envoyerCollegues);
  }

  if ('serviceWorker' in navigator && document.body.dataset.sw) {
    navigator.serviceWorker.register(document.body.dataset.sw, { scope: '/' }).catch(function () { /* rien */ });
  }
  window.addEventListener('online', function () {
    majHorsLigneSeulement(); majBandeau(); rendrePage(); reprendreDepart(); envoyer(); rafraichir(true);
  });
  window.addEventListener('storage', function (e) { if (e.key === CLE_SESSION) sessionRemplacee(); });
  window.addEventListener('pageshow', sessionRemplacee);
  window.addEventListener('offline', function () { majHorsLigneSeulement(); majBandeau(); rendrePage(); });
  setInterval(function () {
    verifierLimite();
    reprendreDepart();
    if (mesEnvois().length) envoyer();
  }, 30000);
  document.addEventListener('DOMContentLoaded', function () {
    deconnexion();
    afficherAnnonces();
    majHorsLigneSeulement();
    majBandeau();
    rendrePage();
    afficherEcart();
    reprendreDepart();
    if (departEnAttente()) return;  // rien de nouveau n'est gardé : la déconnexion attend le réseau
    envoyer();
    rafraichir(!!document.getElementById('seances-du-jour'));
  });
})();
