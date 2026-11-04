/* Activités Seniors — comportements communs (sans bibliothèque, sans compilation).
   Tout fonctionne aussi sans JavaScript : ces scripts ne font qu'améliorer le confort. */
'use strict';

(function () {
  // Messages courts : disparaissent seuls après quelques secondes.
  function fondreMessages() {
    document.querySelectorAll('#toasts .toast').forEach(function (t) {
      setTimeout(function () { t.classList.add('fin'); setTimeout(function () { t.remove(); }, 450); }, 4500);
    });
  }

  // Confirmation : <form data-confirmer="Question ?" data-confirmer-texte="…" data-confirmer-bouton="Oui, …">
  function confirmations() {
    var dialog = document.getElementById('confirmation');
    if (!dialog || typeof dialog.showModal !== 'function') return;
    var enCours = null;
    document.addEventListener('submit', function (e) {
      var form = e.target;
      if (!form.dataset || !form.dataset.confirmer || form.dataset.confirme === '1') return;
      e.preventDefault();
      enCours = { form: form, bouton: e.submitter || null };
      document.getElementById('confirmation-titre').textContent = form.dataset.confirmer;
      document.getElementById('confirmation-texte').textContent = form.dataset.confirmerTexte || '';
      var oui = document.getElementById('confirmation-oui');
      oui.querySelector('span').textContent = form.dataset.confirmerBouton || 'Oui, confirmer';
      oui.className = 'btn ' + (form.dataset.confirmerClasse || 'btn-green');
      dialog.showModal();
    });
    document.getElementById('confirmation-oui').addEventListener('click', function () {
      if (!enCours) return;
      var form = enCours.form, bouton = enCours.bouton;
      form.dataset.confirme = '1';
      dialog.close();
      if (bouton && bouton.name) {
        var champ = document.createElement('input');
        champ.type = 'hidden'; champ.name = bouton.name; champ.value = bouton.value;
        form.appendChild(champ);
      }
      form.submit();
    });
    dialog.querySelectorAll('[data-fermer]').forEach(function (b) {
      b.addEventListener('click', function () { dialog.close(); enCours = null; });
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
