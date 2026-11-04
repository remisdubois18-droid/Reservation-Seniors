from django.shortcuts import render


def jour(request, uuid=None):
    request.section = "accueil"
    return render(request, "accueil/jour.html", {})
