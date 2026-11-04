from django.shortcuts import render


def jour(request):
    request.section = "accueil"
    return render(request, "accueil/jour.html", {})
