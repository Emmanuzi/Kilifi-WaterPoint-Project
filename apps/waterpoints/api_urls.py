from django.urls import path

from . import api_views

urlpatterns = [
    path(
        "waterpoints/",
        api_views.WaterPointListView.as_view(),
        name="api-waterpoint-list",
    ),
    path(
        "waterpoints/nearby/",
        api_views.NearbyWaterPointListView.as_view(),
        name="api-waterpoint-nearby",
    ),
]
