/* Pointage hors connexion (section 10), chargé sur toutes les pages des agents connectés.

   - En ligne : enregistre le service worker et garde sur l'appareil les séances du jour avec les prénoms et noms
     des inscrits (jamais les coordonnées), rafraîchis régulièrement. Après chaque rafraîchissement, le service
     worker recharge la page hors connexion pour l'agent connecté (elle est effacée à la déconnexion).
   - Hors connexion (ou réseau qui ne répond pas, voir pointage.js) : un pointage validé est mis dans une file sur
     l'appareil ; il part tout seul au retour de la connexion. Bandeau visible : « Hors connexion — X pointage(s) en
     attente d'envoi ».
   - Les éléments [data-hors-ligne-seulement] (bouton « Pointage hors connexion » de l'Accueil) ne sont visibles
     que sans réseau.
   - Après envoi, les données de la séance sont effacées de l'appareil ; à la déconnexion, tout est effacé
     (avertissement s'il reste des pointages non envoyés). */
'use strict';

(function () {
  var CLE_DONNEES = 'seniors.hc.donnees';
  var CLE_FILE = 'seniors.hc.envois';
  var CLE_RAFRAICHI = 'seniors.hc.rafraichi';
  var CLE_ANNONCES = 'seniors.hc.annonces';      // messages à montrer sur la page suivante (onglet seulement)
  var CLE_ORDRE = 'seniors.pointage.ordre';        // préférences de l'écran de pointage (pointage.js)
  var CLE_AFFICHAGE = 'seniors.pointage.affichage';
  var PREFIXE_CHOIX = 'seniors.pointage.encours.'; // choix en cours de l'écran de pointage (pointage.js)
  var URL_DONNEES = '/accueil/hors-connexion/donnees/';
  var URL_JETON = '/accueil/hors-connexion/jeton/';
  var URL_ENVOI = '/accueil/hors-connexion/envoyer/';
  var URL_PAGE = '/accueil/hors-connexion/';
  var URL_POINTAGE = '/accueil/pointage/';
  var agent = document.body && document.body.dataset.agent;
  if (!agent) return;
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
  function pluriel(n, s, p) { return n <= 1 ? s : p; }
  function aujourdHui() {
    var d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  function identifiant() {
    var octets = new Uint8Array(16);
    (window.crypto || window.msCrypto).getRandomValues(octets);
    return Array.prototype.map.call(octets, function (o) { return ('0' + o.toString(16)).slice(-2); }).join('');
  }
  function message(texte, genre) {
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
  function file() { return lire(CLE_FILE, []); }
  function mesEnvois() { return file().filter(function (e) { return e.agent === agent; }); }

  function majBandeau(texte) {
    var bandeau = document.getElementById('bandeau-hors-connexion');
    if (!bandeau) return;
    var n = mesEnvois().length;
    var contenu = document.getElementById('bandeau-hors-connexion-texte');
    if (!navigator.onLine) {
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

  function retirerDeLaFile(id) {
    ecrire(CLE_FILE, file().filter(function (e) { return e.id_client !== id; }));
  }

  function oublierSeance(uuid) {
    var donnees = lire(CLE_DONNEES, null);
    if (!donnees) return;
    donnees.seances = (donnees.seances || []).filter(function (s) { return s.uuid !== uuid; });
    ecrire(CLE_DONNEES, donnees);
  }

  var envoiEnCours = false;
  function envoyer() {
    if (depart || envoiEnCours || !navigator.onLine || !mesEnvois().length) { majBandeau(); return Promise.resolve(); }
    envoiEnCours = true;
    majBandeau();
    return fetch(URL_JETON, { credentials: 'same-origin', headers: { 'Accept': 'application/json', 'X-Seniors-Automatique': '1' } })
      .then(function (r) {
        if (r.status === 401) throw new Error('session');
        if (!r.ok) throw new Error('reseau');
        return r.json();
      })
      .then(function (j) {
        if (j.agent !== agent) throw new Error('session');
        if (!serveurJoint) { serveurJoint = true; rendrePage(); }
        return mesEnvois().reduce(function (suite, envoi) {
          return suite.then(function () {
            return fetch(URL_ENVOI, {
              method: 'POST', credentials: 'same-origin',
              headers: { 'Content-Type': 'application/json', 'Accept': 'application/json', 'X-CSRFToken': j.jeton,
                         'X-Seniors-Automatique': '1' },
              body: JSON.stringify(envoi)
            }).then(function (r) {
              if (r.status === 401 || r.status === 403) throw new Error('session');
              return r.json().then(function (rep) {
                retirerDeLaFile(envoi.id_client);
                oublierSeance(envoi.seance);
                // Le serveur a répondu : les choix gardés par l'écran de pointage n'ont plus d'utilité.
                try { sessionStorage.removeItem(PREFIXE_CHOIX + envoi.seance); } catch (e) { /* rien */ }
                if (rep.issue === 'conflit') {
                  message(rep.message, 'warning');
                  ecrire('seniors.hc.ecart', rep.ecart);
                } else {
                  message(envoi.activite ? envoi.activite + ' : ' + rep.message : rep.message, r.ok ? 'success' : 'error');
                }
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
      .then(function () { envoiEnCours = false; majBandeau(); afficherEcart(); rendrePage(); });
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
    if (depart || !navigator.onLine) return;
    var derniere = lire(CLE_RAFRAICHI, 0);
    if (!force && Date.now() - derniere < 5 * 60 * 1000) return;
    fetch(URL_DONNEES, { credentials: 'same-origin', headers: { 'Accept': 'application/json', 'X-Seniors-Automatique': '1' } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || depart) return;
        serveurJoint = true;
        d.agent = agent;
        ecrire(CLE_DONNEES, d);
        ecrire(CLE_RAFRAICHI, Date.now());
        rendrePage();
        garderPage();
      })
      .catch(function () { /* hors ligne */ });
  }

  // Demande au service worker de recharger et ranger la page hors connexion, pour l'agent connecté. Sans cela,
  // après « Quitter » (qui vide le cache), la page manquerait le jour où le réseau ne passe pas.
  function garderPage() {
    if (depart || !('serviceWorker' in navigator) || !document.body.dataset.sw) return;
    navigator.serviceWorker.ready.then(function (inscription) {
      if (!depart && inscription.active) inscription.active.postMessage({ type: 'garder-page' });
    }).catch(function () { /* rien */ });
  }

  function donneesDuJour() {
    var d = lire(CLE_DONNEES, null);
    if (!d || d.agent !== agent || d.jour !== aujourdHui()) return null;
    return d;
  }

  // --- Mise en file d'un pointage (utilisé aussi par pointage.js) ---------------------------------------
  function enregistrer(seance, activite, presences) {
    var f = file();
    f.push({ id_client: identifiant(), seance: seance, activite: activite, valide_le: new Date().toISOString(),
             presences: presences, agent: agent });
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
    racine.textContent = '';
    if (seance && !racine.dataset.fermee) { rendrePointage(racine, seance); } else { rendreListe(racine, donnees); }
  }

  function rendreListe(racine, donnees) {
    racine.dataset.ouverte = '';
    racine.dataset.saisie = '';
    var tete = el('div', 'page-head');
    var titre = el('div');
    titre.appendChild(el('h1', '', 'Pointage hors connexion'));
    titre.appendChild(el('div', 'sub', navigator.onLine
      ? 'Séances du jour gardées sur cette tablette. La connexion est revenue : les pointages en attente partent ' +
        'tout seuls, et « Faire le pointage » ouvre l’écran de pointage habituel.'
      : 'Pas de réseau : vous pouvez pointer, le pointage sera envoyé au retour de la connexion.'));
    tete.appendChild(titre);
    racine.appendChild(tete);
    var envoyes = mesEnvois().map(function (e) { return e.seance; });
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
      if (envoyes.indexOf(s.uuid) !== -1) {
        ligne.appendChild(el('span', 'pill pill-amber', 'En attente d’envoi'));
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
      } else {
        var bouton = el('button', 'btn btn-primary btn-block', 'Faire le pointage');
        bouton.type = 'button';
        bouton.addEventListener('click', function () {
          racine.dataset.ouverte = s.uuid; racine.dataset.fermee = ''; rendrePage(true); window.scrollTo(0, 0);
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
      var boutons = el('div', 'pt-btns');
      [['present', 'Présent', 'p'], ['absent', 'Absent', 'a']].forEach(function (b) {
        var label = el('label', 'pt-btn ' + b[2]);
        var input = el('input');
        input.type = 'radio'; input.name = 'etat-' + p.uuid; input.value = b[0]; input.checked = b[0] === 'present';
        label.appendChild(input);
        label.appendChild(document.createTextNode((b[0] === 'present' ? '✓ ' : '✕ ') + b[1]));
        boutons.appendChild(label);
      });
      ligne.appendChild(boutons);
      liste.appendChild(ligne);
    });
    if (!s.inscrits.length) liste.appendChild(el('div', 'card pad lead', 'Personne n’est inscrit à cette séance.'));
    racine.appendChild(liste);
    var barre = el('div', 'pt-bar');
    var interieur = el('div', 'pt-bar-in');
    var resume = el('div', 'pt-sum');
    interieur.appendChild(resume);
    var valider = el('button', 'btn btn-green btn-lg', 'Valider le pointage');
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
      window.SeniorsConfirmer('Valider le pointage ?', texte, 'Oui, valider', 'btn-green', function () {
        enregistrer(s.uuid, s.activite, e.presences);
        message('Pointage gardé sur la tablette : il sera envoyé dès le retour de la connexion.');
        racine.dataset.fermee = '1'; racine.dataset.ouverte = '';
        rendrePage(true);
        envoyer();
      });
    });
  }

  // --- Déconnexion : tout effacer (et prévenir s'il reste des envois) ----------------------------------
  function deconnexion() {
    document.querySelectorAll('form.js-deconnexion').forEach(function (form) {
      form.addEventListener('submit', function (e) {
        if (form.dataset.confirme === '1') return;
        e.preventDefault();
        var n = mesEnvois().length;
        var partir = function () {
          // Données du mode hors connexion et cache de la page hors connexion effacés de l'appareil ; les
          // préférences d'affichage du pointage (ordre, « Prénom Nom ») restent mémorisées.
          var toutEffacer = function () {
            effacer(CLE_DONNEES); effacer(CLE_FILE); effacer(CLE_RAFRAICHI); effacer('seniors.hc.ecart');
            try { sessionStorage.clear(); } catch (err) { /* rien */ }
          };
          depart = true;
          toutEffacer();
          form.dataset.confirme = '1';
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
          vider.then(function () { toutEffacer(); form.submit(); });
        };
        if (!n) { partir(); return; }
        window.SeniorsConfirmer(n + ' ' + pluriel(n, 'pointage n’est pas encore envoyé', 'pointages ne sont pas encore envoyés'),
          'Si vous vous déconnectez maintenant, ' + pluriel(n, 'il sera perdu', 'ils seront perdus') +
          '. Attendez plutôt le retour de la connexion.', 'Me déconnecter quand même', 'btn-red', partir);
      });
    });
  }

  if ('serviceWorker' in navigator && document.body.dataset.sw) {
    navigator.serviceWorker.register(document.body.dataset.sw, { scope: '/' }).catch(function () { /* rien */ });
  }
  window.addEventListener('online', function () {
    majHorsLigneSeulement(); majBandeau(); rendrePage(); envoyer(); rafraichir(true);
  });
  window.addEventListener('offline', function () { majHorsLigneSeulement(); majBandeau(); rendrePage(); });
  setInterval(function () { if (mesEnvois().length) envoyer(); }, 30000);
  document.addEventListener('DOMContentLoaded', function () {
    deconnexion();
    afficherAnnonces();
    majHorsLigneSeulement();
    majBandeau();
    rendrePage();
    afficherEcart();
    envoyer();
    rafraichir(!!document.getElementById('seances-du-jour'));
  });
})();
