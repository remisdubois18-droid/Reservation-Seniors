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
     « seniors:session-terminee ». */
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

  function terminer() {
    if (terminee) return;
    terminee = true;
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
    texte.textContent = 'Personne n’a utilisé l’écran depuis un moment : la page est masquée pour protéger les '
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

  function verifier() {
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
