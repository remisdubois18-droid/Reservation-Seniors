/* Activités Seniors — comportements communs (sans bibliothèque, sans compilation).
   Tout fonctionne aussi sans JavaScript : ces scripts ne font qu'améliorer le confort. */
'use strict';

(function () {
  // Hors session (page de connexion, session expirée) : les noms des inscrits gardés pour le mode hors connexion
  // n'ont plus rien à faire sur l'appareil. La file des pointages non envoyés est gardée : elle partira dès que
  // l'agent se reconnecte.
  if (document.body && !document.body.dataset.agent) {
    try { localStorage.removeItem('seniors.hc.donnees'); localStorage.removeItem('seniors.hc.rafraichi'); }
    catch (e) { /* rien */ }
  }

  // Messages courts : disparaissent seuls après quelques secondes.
  function fondreMessages() {
    document.querySelectorAll('#toasts .toast').forEach(function (t) {
      setTimeout(function () { t.classList.add('fin'); setTimeout(function () { t.remove(); }, 450); }, 4500);
    });
  }

  // Fenêtre de confirmation commune : window.SeniorsConfirmer(titre, texte, bouton, classe, siOui).
  // Les formulaires <form data-confirmer="Question ?" data-confirmer-texte="…" data-confirmer-bouton="Oui, …">
  // l'utilisent automatiquement. Sans JavaScript, ils sont envoyés sans cette étape.
  var siOui = null;
  function confirmer(titre, texte, bouton, classe, rappel) {
    var dialog = document.getElementById('confirmation');
    if (!dialog || typeof dialog.showModal !== 'function') { rappel(); return; }
    document.getElementById('confirmation-titre').textContent = titre;
    document.getElementById('confirmation-texte').textContent = texte || '';
    var oui = document.getElementById('confirmation-oui');
    oui.querySelector('span').textContent = bouton || 'Oui, confirmer';
    oui.className = 'btn ' + (classe || 'btn-green');
    siOui = rappel;
    dialog.showModal();
  }
  window.SeniorsConfirmer = confirmer;

  function confirmations() {
    var dialog = document.getElementById('confirmation');
    if (!dialog) return;
    document.getElementById('confirmation-oui').addEventListener('click', function () {
      dialog.close();
      var rappel = siOui; siOui = null;
      if (rappel) rappel();
    });
    dialog.querySelectorAll('[data-fermer]').forEach(function (b) {
      b.addEventListener('click', function () { dialog.close(); siOui = null; });
    });
    document.addEventListener('submit', function (e) {
      var form = e.target;
      if (!form.dataset || !form.dataset.confirmer || form.dataset.confirme === '1') return;
      e.preventDefault();
      var bouton = e.submitter || null;
      confirmer(form.dataset.confirmer, form.dataset.confirmerTexte, form.dataset.confirmerBouton,
        form.dataset.confirmerClasse, function () {
          form.dataset.confirme = '1';
          if (bouton && bouton.name) {
            var champ = document.createElement('input');
            champ.type = 'hidden'; champ.name = bouton.name; champ.value = bouton.value;
            form.appendChild(champ);
          }
          form.submit();
        });
    });
  }

  // Filtre instantané d'une liste : <input data-filtre="#liste"> ; éléments filtrés : [data-nom].
  function filtres() {
    document.querySelectorAll('input[data-filtre]').forEach(function (champ) {
      var liste = document.querySelector(champ.dataset.filtre);
      if (!liste) return;
      var vide = document.querySelector(champ.dataset.filtreVide || '#rien');
      var normaliser = function (s) {
        return (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
      };
      var appliquer = function () {
        var q = normaliser(champ.value);
        var n = 0;
        liste.querySelectorAll('[data-nom]').forEach(function (el) {
          var ok = !q || normaliser(el.dataset.nom).indexOf(q) !== -1;
          el.hidden = !ok;
          if (ok) n++;
        });
        if (vide) vide.hidden = n !== 0;
      };
      champ.addEventListener('input', appliquer);
      appliquer();
    });
  }

  // Boutons « Imprimer »
  function impressions() {
    document.querySelectorAll('[data-imprimer]').forEach(function (b) {
      b.addEventListener('click', function () { window.print(); });
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    fondreMessages();
    confirmations();
    filtres();
    impressions();
  });
})();
