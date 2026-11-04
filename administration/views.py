from django.shortcuts import render


def accueil(request):
    request.section = "administration"
    return render(request, "core/erreur.html", {"titre": "En construction", "texte": ""})
