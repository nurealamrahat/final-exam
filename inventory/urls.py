from django.urls import path
from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.product_list, name="product_list"),
    path("products/add/", views.product_add, name="product_add"),
    path("movements/add/", views.movement_add, name="movement_add"),
    path("movements/", views.movement_list, name="movement_list"),
]
