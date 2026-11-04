"""Administration : page d'accueil « Je veux… » (7.7), complétée au lot 7."""

from django.shortcuts import render

from core.decorators import exige


@exige(lambda d: d.peut_administrer())
def accueil(request):
    request.section = "administration"
    return render(request, "administration/accueil.html", {})


@exige(lambda d: d.peut_gerer_donnees_personnelles())
def rgpd_fiche(request, uuid):
    from django.http import Http404

    raise Http404
