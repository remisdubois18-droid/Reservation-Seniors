/* Fin de session vue de la page (audit du 21 décembre 2026, constat DRO-12) : un écran laissé ouvert ne garde pas
   les noms affichés après la fin de la session.

   Le serveur donne à chaque page d'un agent connecté la déconnexion après inactivité, en secondes (attribut
   data-limite de <body>, réglé dans « Régler les paramètres »). Personne ne touche l'écran pendant ce temps : le
   contenu est masqué derrière un écran « Session terminée », avec un bouton pour se reconnecter (la page se recharge : si la session est encore
   ouverte, par un autre onglet, elle se réaffiche ; sinon la connexion est demandée). Rien n'est effacé de la
   tablette (les pointages pas encore envoyés restent gardés).

   Script commun réutilisable : window.SeniorsSession
   - secondesRestantes() : secondes avant la fin (inactivité) ;
   - avant(secondes, fonction) : appelle fonction(restant) une fois quand il reste moins de `secondes` (pour un
     avertissement avant la fin) ; rappelée de nouveau après une nouvelle activité ;
   - événements sur document : « seniors:session-bientot-finie » (detail.restant, à chaque avertissement) et
     « seniors:session-terminee ».

   Avertissement avant la fermeture par le serveur (audit du 21 décembre 2026, ACC-08). Le serveur ne compte comme
   activité que les pages ouvertes et les formulaires envoyés : un agent qui remplit longtemps un formulaire peut être
   déconnecté en l'envoyant. Le serveur donne aussi le temps qui reste vraiment (attribut data-restant : inactivité ou
   durée maximale d'une session, la plus proche). Deux minutes avant, le temps restant est relu sans rien prolonger
   (un autre onglet a pu servir) ; s'il est toujours court, une fenêtre « Votre session va se fermer » propose
   « Rester connecté », qui envoie une requête ordinaire (non automatique) : le serveur la compte comme une activité.
   Rien ne change aux règles de fermeture : la durée maximale d'une session ne se prolonge pas.

   Page de pointage hors connexion : sans réseau, le temps restant du serveur ne peut être ni relu ni prolongé. Le
   décompte n'y bloque donc pas l'agent qui pointe. Restent appliqués : l'écran masqué quand personne ne le touche
   (data-limite), la date limite signée (hors-connexion.js), et la fin de session dès que le serveur répond. */
'use strict';

(function () {
  var corps = document.body;
  if (!corps) return;
  var limite = parseInt(corps.getAttribute('data-limite'), 10);
  if (!(limite > 0)) return;  // page publique ou personne connectée : rien à faire
  var derniere = Date.now();
  var terminee = false;
  var avertissements = [];

  function maintenant() { return Date.now(); }

  function secondesRestantes() {
    return Math.max(0, Math.floor(limite - (maintenant() - derniere) / 1000));
  }

  function activite() {
    if (terminee) return;
    derniere = maintenant();
    avertissements.forEach(function (a) { a.fait = false; });
  }

  // motif (facultatif) : texte montré à la place de l'explication habituelle.
  function terminer(motif) {
    if (terminee) return;
    terminee = true;
    if (fenetre && fenetre.open) { try { fenetre.close(); } catch (e) { /* rien */ } }
    // Le contenu (noms, coordonnées…) est retiré de l'écran et du lecteur d'écran.
    Array.prototype.forEach.call(corps.children, function (el) {
      if (el.id === 'session-terminee' || el.tagName === 'SCRIPT') return;
      el.setAttribute('hidden', '');
      el.setAttribute('inert', '');
    });
    var ecran = document.createElement('div');
    ecran.id = 'session-terminee';
    ecran.className = 'session-terminee';
    ecran.setAttribute('role', 'alertdialog');
    ecran.setAttribute('aria-labelledby', 'session-terminee-titre');
    var boite = document.createElement('div');
    boite.className = 'session-terminee-boite';
    var titre = document.createElement('h1');
    titre.id = 'session-terminee-titre';
    titre.textContent = 'Session terminée';
    var texte = document.createElement('p');
    texte.textContent = typeof motif === 'string' ? motif
      : 'Personne n’a utilisé l’écran depuis un moment : la page est masquée pour protéger les '
        + 'informations des participants. Les pointages pas encore envoyés restent gardés sur l’appareil.';
    var bouton = document.createElement('button');
    bouton.type = 'button';
    bouton.className = 'btn btn-primary btn-lg';
    bouton.textContent = 'Se reconnecter';
    // Nouvelle visite de la même adresse (jamais un nouvel envoi d'un formulaire).
    bouton.addEventListener('click', function () { window.location.assign(window.location.href); });
    boite.appendChild(titre);
    boite.appendChild(texte);
    boite.appendChild(bouton);
    ecran.appendChild(boite);
    corps.appendChild(ecran);
    try { bouton.focus(); } catch (e) { /* rien */ }
    document.dispatchEvent(new CustomEvent('seniors:session-terminee'));
  }

  // --- Avertissement avant la fermeture par le serveur (ACC-08) ------------------------------------------------
  var AVANCE = 120;  // secondes
  var restantServeur = parseInt(corps.getAttribute('data-restant'), 10);
  var URL_MAINTIEN = corps.getAttribute('data-maintien');
  var finServeur = restantServeur >= 0 && URL_MAINTIEN ? maintenant() + restantServeur * 1000 : null;
  var fenetre = null;
  var lectureEnCours = false;
  var fenetreFermee = false;  // fermée par l'agent parce que le serveur ne répond pas : elle ne revient pas d'elle-même
  var ESSAI_HORS_RESEAU = 30000;  // millisecondes entre deux relectures quand le serveur ne répond pas
  var dernierEchec = 0;
  var dureeMaximaleAnnoncee = false;  // la fenêtre ne revient pas : rester connecté n'y changerait rien

  function pageHorsConnexion() { return !!document.getElementById('hors-connexion'); }

  function secondesServeur() {
    return finServeur === null ? Infinity : Math.floor((finServeur - maintenant()) / 1000);
  }

  // automatique : lit le temps restant sans le prolonger. Sinon : compte comme une activité de l'agent.
  function demanderRestant(automatique) {
    var entetes = { 'Accept': 'application/json' };
    if (automatique) entetes['X-Seniors-Automatique'] = '1';
    return fetch(URL_MAINTIEN, { credentials: 'same-origin', cache: 'no-store', headers: entetes })
      .then(function (r) {
        if (r.status === 401) { terminer(); throw new Error('session terminée'); }
        if (!r.ok) throw new Error('réponse ' + r.status);
        return r.json();
      })
      .then(function (d) {
        var restant = Math.max(0, parseInt(d.restant, 10) || 0);
        finServeur = maintenant() + restant * 1000;
        dernierEchec = 0;
        fenetreFermee = false;
        return restant;
      });
  }

  function ouvrirFenetre() {
    if (fenetre || terminee) return;
    fenetre = document.createElement('dialog');
    fenetre.className = 'modal';
    fenetre.id = 'session-bientot-finie';
    fenetre.setAttribute('aria-labelledby', 'session-bientot-finie-titre');
    fenetre.setAttribute('aria-describedby', 'session-bientot-finie-texte');
    var tete = document.createElement('div');
    tete.className = 'modal-head';
    var titre = document.createElement('h2');
    titre.id = 'session-bientot-finie-titre';
    titre.textContent = 'Votre session va se fermer';
    tete.appendChild(titre);
    var texte = document.createElement('div');
    texte.className = 'modal-body';
    texte.id = 'session-bientot-finie-texte';
    texte.textContent = 'Dans moins de deux minutes, vous serez déconnecté(e) pour protéger les informations des '
      + 'participants. Ce que vous êtes en train de saisir serait alors perdu.';
    var actions = document.createElement('div');
    actions.className = 'modal-actions';
    var rester = document.createElement('button');
    rester.type = 'button';
    rester.className = 'btn btn-primary btn-lg';
    rester.textContent = 'Rester connecté';
    actions.appendChild(rester);
    fenetre.appendChild(tete);
    fenetre.appendChild(texte);
    fenetre.appendChild(actions);
    corps.appendChild(fenetre);
    rester.addEventListener('click', function () {
      rester.disabled = true;
      demanderRestant(false).then(function (restant) {
        if (restant > AVANCE) {
          activite();
          fermerFenetre();
          if (typeof window.SeniorsMessage === 'function') window.SeniorsMessage('Vous restez connecté(e).', 'success');
          return;
        }
        // Durée maximale d'une session atteinte : elle ne se prolonge pas.
        dureeMaximaleAnnoncee = true;
        texte.textContent = 'Votre session a atteint sa durée maximale et va se fermer. Enregistrez dès maintenant ce '
          + 'que vous êtes en train de saisir, puis reconnectez-vous.';
        rester.textContent = 'Compris';
        rester.disabled = false;
        rester.onclick = fermerFenetre;
        try { rester.focus(); } catch (e) { /* rien */ }
      }, function () {
        if (terminee) return;
        texte.textContent = 'Le serveur ne répond pas. Touchez de nouveau « Rester connecté » quand la connexion '
          + 'revient, ou continuez sans attendre pour finir ce que vous faites.';
        rester.disabled = false;
        proposerDeContinuer(actions);
        try { rester.focus(); } catch (e) { /* rien */ }
      });
    });
    if (typeof fenetre.showModal === 'function') fenetre.showModal(); else fenetre.setAttribute('open', '');
    try { rester.focus(); } catch (e) { /* rien */ }
  }

  // Sans réponse du serveur, la fenêtre ne doit pas empêcher d'enregistrer (un pointage part alors dans la file).
  function proposerDeContinuer(actions) {
    if (actions.querySelector('.js-continuer')) return;
    var continuer = document.createElement('button');
    continuer.type = 'button';
    continuer.className = 'btn btn-secondary btn-lg js-continuer';
    continuer.textContent = 'Continuer sans attendre';
    continuer.addEventListener('click', function () { fenetreFermee = true; fermerFenetre(); });
    actions.appendChild(continuer);
  }

  function fermerFenetre() {
    if (!fenetre) return;
    var f = fenetre;
    fenetre = null;
    try { if (f.open) f.close(); } catch (e) { /* rien */ }
    f.remove();
  }

  function verifierServeur() {
    if (terminee || finServeur === null || lectureEnCours) return;
    var restant = secondesServeur();
    var horsConnexion = pageHorsConnexion();
    if (restant <= 0) {
      fermerFenetre();
      if (!horsConnexion) { terminer(); return; }
    }
    if (restant > AVANCE || fenetre || (restant > 0 && (dureeMaximaleAnnoncee || fenetreFermee))) return;
    if (horsConnexion && (!navigator.onLine || maintenant() - dernierEchec < ESSAI_HORS_RESEAU)) return;
    // Relire d'abord, sans prolonger : une autre page ouverte a pu garder la session active.
    lectureEnCours = true;
    demanderRestant(true).then(function (r) {
      lectureEnCours = false;
      if (r <= 0) { terminer(); return; }
      if (r <= AVANCE) ouvrirFenetre();
    }, function () {
      lectureEnCours = false;
      dernierEchec = maintenant();
      if (!terminee && !horsConnexion) ouvrirFenetre();
    });
  }

  function verifier() {
    verifierServeur();
    if (terminee) return;
    var restant = secondesRestantes();
    if (restant <= 0) { terminer(); return; }
    avertissements.forEach(function (a) {
      if (!a.fait && restant <= a.secondes) {
        a.fait = true;
        try { a.fonction(restant); } catch (e) { /* rien */ }
        document.dispatchEvent(new CustomEvent('seniors:session-bientot-finie', { detail: { restant: restant } }));
      }
    });
  }

  ['pointerdown', 'keydown', 'wheel', 'touchstart'].forEach(function (type) {
    document.addEventListener(type, activite, { capture: true, passive: true });
  });
  // Onglet remis au premier plan, appareil sorti de veille : vérifier tout de suite (les minuteurs ont pu dormir).
  document.addEventListener('visibilitychange', function () { if (!document.hidden) verifier(); });
  window.addEventListener('pageshow', verifier);
  window.addEventListener('focus', verifier);
  setInterval(verifier, 5000);

  window.SeniorsSession = {
    secondesRestantes: secondesRestantes,
    avant: function (secondes, fonction) { avertissements.push({ secondes: secondes, fonction: fonction, fait: false }); },
    terminer: terminer
  };
})();
