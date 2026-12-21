/* Recherche dans la liste des participants (MET-04).

   La recherche est faite par le serveur à partir de 2 lettres : seules les fiches trouvées (50 au plus) arrivent sur
   l'appareil. Le texte cherché part dans l'en-tête X-Recherche, jamais dans l'adresse (le journal du serveur web garde
   les adresses). Sans JavaScript, « Entrée » envoie le formulaire (POST). */
'use strict';

(function () {
  document.addEventListener('DOMContentLoaded', function () {
    var form = document.getElementById('recherche-fiches');
    var zone = document.getElementById('liste-fiches');
    if (!form || !zone || !window.fetch) return;
    var champ = form.querySelector('input[name="q"]');
    var annonce = document.getElementById('annonce-fiches');
    var vue = form.querySelector('input[name="vue"]').value;
    var initial = zone.innerHTML;
    var minuterie = null;
    var numero = 0;

    function chercher() {
      var texte = champ.value.trim().replace(/\s+/g, ' ');
      if (texte.length < 2) {
        numero++;
        zone.innerHTML = initial;
        if (annonce) annonce.textContent = '';
        return;
      }
      var n = ++numero;
      fetch(form.action + (vue === 'desactivees' ? '?vue=desactivees' : ''), {
        credentials: 'same-origin',
        headers: { 'X-Recherche': encodeURIComponent(texte), 'Accept': 'text/html' }
      }).then(function (r) {
        // Session terminée : la page de connexion ne doit pas s'afficher dans la liste.
        if (r.redirected || !r.ok) { window.location.reload(); throw new Error('session'); }
        return r.text();
      }).then(function (html) {
        if (n !== numero) return;  // une recherche plus récente est partie
        zone.innerHTML = html;
        var compte = zone.querySelector('p');
        if (annonce) annonce.textContent = compte ? compte.textContent : '';
      }).catch(function () { /* rien */ });
    }

    champ.addEventListener('input', function () {
      clearTimeout(minuterie);
      minuterie = setTimeout(chercher, 300);
    });
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      clearTimeout(minuterie);
      chercher();
    });
  });
})();
