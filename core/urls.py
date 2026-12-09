from django.urls import path

from . import views

urlpatterns = [
    path("r/<slug:slug>/menu", views.menu),
    path("r/<slug:slug>/tables/<int:number>/join", views.join_table),
    path("session/<str:token>", views.session_state),
    path("session/<str:token>/orders", views.place_order),
    path("session/<str:token>/call", views.call_waiter),
    path("session/<str:token>/bill", views.request_bill),
]