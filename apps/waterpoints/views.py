from django.shortcuts import render


def home(request):
    """Render the public home page."""
    return render(request, "home.html")
