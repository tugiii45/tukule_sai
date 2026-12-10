from django.urls import path

from . import payment_views, staff_views, views

urlpatterns = [
    # guests
    path("r/<slug:slug>/menu", views.menu),
    path("r/<slug:slug>/tables/<int:number>/join", views.join_table),
    path("session/<str:token>", views.session_state),
    path("session/<str:token>/orders", views.place_order),
    path("session/<str:token>/call", views.call_waiter),
    path("session/<str:token>/bill", views.request_bill),
    path("r/<slug:slug>/assistant", views.assistant),
    path("session/<str:token>/pay/mpesa", payment_views.pay_mpesa),
    path("session/<str:token>/pay/mpesa/check", payment_views.check_payment),
    path("mpesa/callback/<str:secret>", payment_views.mpesa_callback),
    path("health", views.health),
    # staff (need the X-Staff-Pin header)
    path("staff/<slug:slug>/floor", staff_views.floor),
    path("staff/<slug:slug>/tables/<int:number>", staff_views.table_detail),
    path("staff/<slug:slug>/orders/<int:order_id>/accept", staff_views.accept_order),
    path("staff/<slug:slug>/items/<int:item_id>/status", staff_views.set_item_status),
    path("staff/<slug:slug>/kitchen", staff_views.station_items),
    path("staff/<slug:slug>/calls/<int:call_id>/resolve", staff_views.resolve_call),
    path("staff/<slug:slug>/sessions/<int:session_id>/close", staff_views.close_session),
    path("staff/<slug:slug>/menu/<int:item_id>/availability", staff_views.set_availability),
    path("staff/<slug:slug>/qr-links", staff_views.qr_links),
]
