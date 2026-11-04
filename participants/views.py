from django.shortcuts import render


def liste(request):
    request.section = "participants"
    return render(request, "core/erreur.html", {"titre": "En construction", "texte": ""})
