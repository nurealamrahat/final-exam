from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import F, Q
from django.shortcuts import redirect, render

from .models import Category, Product, StockMovement

class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ["sku", "name", "category", "unit_price", "reorder_level"]
        widgets = {
            "sku": forms.TextInput(attrs={"class": "form-control"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "unit_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "reorder_level": forms.NumberInput(attrs={"class": "form-control"}),
        }

    def clean_unit_price(self):
        price = self.cleaned_data["unit_price"]
        if price <= 0:
            raise forms.ValidationError("Unit price must be greater than 0.")
        return price


class MovementForm(forms.ModelForm):
    class Meta:
        model = StockMovement
        fields = ["product", "movement_type", "quantity", "reference_note"]
        widgets = {
            "product": forms.Select(attrs={"class": "form-select"}),
            "movement_type": forms.Select(attrs={"class": "form-select"}),
            "quantity": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "reference_note": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean_quantity(self):
        qty = self.cleaned_data["quantity"]
        if qty < 1:
            raise forms.ValidationError("Quantity must be at least 1.")
        return qty

    def clean(self):
        cleaned = super().clean()
        product = cleaned.get("product")
        mtype = cleaned.get("movement_type")
        qty = cleaned.get("quantity")
        if product and mtype == StockMovement.OUT and qty and qty > product.current_stock:
            raise forms.ValidationError(
                f"Insufficient stock for {product.name}: only "
                f"{product.current_stock} available, but {qty} requested."
            )
        return cleaned


def product_list(request):
    products = Product.objects.select_related("category")

    q = request.GET.get("q", "").strip()
    category_id = request.GET.get("category", "")
    low_only = request.GET.get("low") == "on"

    if q:
        products = products.filter(Q(name__icontains=q) | Q(sku__icontains=q))
    if category_id:
        products = products.filter(category_id=category_id)
    if low_only:
        products = products.filter(current_stock__lte=F("reorder_level"))

    context = {
        "products": products,
        "categories": Category.objects.all(),
        "q": q,
        "selected_category": category_id,
        "low_only": low_only,
    }
    return render(request, "inventory/product_list.html", context)


def product_add(request):
    if request.method == "POST":
        form = ProductForm(request.POST)
        if form.is_valid():
            product = form.save()
            messages.success(request, f"Product '{product.name}' added.")
            return redirect("inventory:product_list")
    else:
        form = ProductForm()
    return render(request, "inventory/product_form.html", {"form": form})


def movement_add(request):
    if request.method == "POST":
        form = MovementForm(request.POST)
        if form.is_valid():
            product = form.cleaned_data["product"]
            mtype = form.cleaned_data["movement_type"]
            qty = form.cleaned_data["quantity"]
            try:
                with transaction.atomic():
                    # Lock the row and re-check stock to avoid race conditions
                    locked = Product.objects.select_for_update().get(pk=product.pk)
                    if mtype == StockMovement.OUT and qty > locked.current_stock:
                        raise ValueError(
                            f"Insufficient stock: only {locked.current_stock} available."
                        )
                    movement = form.save()
                    if mtype == StockMovement.IN:
                        Product.objects.filter(pk=product.pk).update(
                            current_stock=F("current_stock") + qty
                        )
                    else:
                        Product.objects.filter(pk=product.pk).update(
                            current_stock=F("current_stock") - qty
                        )
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(
                    request,
                    f"Stock {movement.get_movement_type_display()} recorded: "
                    f"{qty} x {product.name}.",
                )
                return redirect("inventory:movement_list")
    else:
        form = MovementForm()
    return render(request, "inventory/movement_form.html", {"form": form})


def movement_list(request):
    movements = StockMovement.objects.select_related("product").order_by("-created_at")
    mtype = request.GET.get("type", "")
    if mtype in (StockMovement.IN, StockMovement.OUT):
        movements = movements.filter(movement_type=mtype)
    return render(
        request,
        "inventory/movement_list.html",
        {"movements": movements, "selected_type": mtype},
    )
