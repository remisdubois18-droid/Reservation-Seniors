"""Administration : page d'accueil « Je veux… » (7.7), complétée au lot 7."""

from django.shortcuts import render

from core.decorators import exige


@exige(lambda d: d.peut_administrer())
def accueil(request):
    request.section = "administration"
    return render(request, "administration/accueil.html", {})
