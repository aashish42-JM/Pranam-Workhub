"""Views for Client Management and Brand Assets."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from accounts.permissions import ActiveLoginRequiredMixin, AdminRequiredMixin, admin_required
from pranam_workhub.private_files import (
    private_download_response,
    private_image_response,
)

from .forms import ClientBrandAssetForm, ClientForm
from .models import Client, ClientBrandAsset


def _can_access_client(user, client):
    return user.is_admin or (
        client.is_active
        and client.projects.filter(assigned_employees=user).exists()
    )


@login_required
def client_logo_view(request, pk):
    client = get_object_or_404(Client, pk=pk)
    if not _can_access_client(request.user, client):
        raise PermissionDenied("You do not have access to this client.")
    if not client.logo:
        raise Http404("This client has no logo.")
    return private_image_response(client.logo)


@login_required
def brand_asset_download_view(request, pk, asset_pk):
    asset = get_object_or_404(
        ClientBrandAsset.objects.select_related("client"),
        pk=asset_pk,
        client_id=pk,
    )
    if not _can_access_client(request.user, asset.client):
        raise PermissionDenied("You do not have access to this client.")
    return private_download_response(asset.file)


class ClientListView(ActiveLoginRequiredMixin, ListView):
    """List clients with search and filtering (scoped to assigned projects for Employees)."""

    model = Client
    template_name = "clients/client_list.html"
    context_object_name = "clients"
    paginate_by = 12

    def get_queryset(self):
        user = self.request.user
        qs = Client.objects.annotate(
            project_count=Count("projects", distinct=True),
            asset_count=Count("brand_assets", distinct=True),
        )
        if not user.is_admin:
            qs = qs.filter(is_active=True, projects__assigned_employees=user).distinct()

        query = (self.request.GET.get("q") or "").strip()
        status = (self.request.GET.get("status") or "").strip()
        industry = (self.request.GET.get("industry") or "").strip()

        if query:
            qs = qs.filter(
                Q(name__icontains=query)
                | Q(industry__icontains=query)
                | Q(contact_person__icontains=query)
                | Q(email__icontains=query)
                | Q(phone__icontains=query)
            )
        if user.is_admin:
            if status == "active":
                qs = qs.filter(is_active=True)
            elif status == "inactive":
                qs = qs.filter(is_active=False)

        if industry:
            qs = qs.filter(industry__iexact=industry)

        return qs.order_by("-is_active", "name")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        base_qs = Client.objects.all()
        if not self.request.user.is_admin:
            base_qs = base_qs.filter(
                is_active=True, projects__assigned_employees=self.request.user
            ).distinct()

        industries = (
            base_qs.exclude(industry="")
            .values_list("industry", flat=True)
            .distinct()
            .order_by("industry")
        )
        context.update(
            {
                "active_nav": "clients",
                "page_title": "Clients",
                "page_subtitle": "Manage client accounts, contacts, logos, and brand assets.",
                "search_query": (self.request.GET.get("q") or "").strip(),
                "selected_status": (self.request.GET.get("status") or "").strip(),
                "selected_industry": (self.request.GET.get("industry") or "").strip(),
                "industries": industries,
                "total_clients": base_qs.count(),
                "active_clients": base_qs.filter(is_active=True).count(),
                "inactive_clients": base_qs.filter(is_active=False).count()
                if self.request.user.is_admin
                else 0,
            }
        )
        return context


class ClientDetailView(ActiveLoginRequiredMixin, DetailView):
    """Display client contact details, brand guidelines, assets, and projects."""

    model = Client
    template_name = "clients/client_detail.html"
    context_object_name = "client"

    def get_object(self, queryset=None):
        client = super().get_object(queryset)
        if not _can_access_client(self.request.user, client):
            raise PermissionDenied("You do not have access to this client.")
        return client

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        projects = self.object.projects.prefetch_related("assigned_employees")
        if not user.is_admin:
            projects = projects.filter(assigned_employees=user)

        context.update(
            {
                "active_nav": "clients",
                "page_title": self.object.name,
                "page_subtitle": self.object.industry or "Client Profile & Brand Kit",
                "client_projects": projects,
                "brand_assets": self.object.brand_assets.select_related("uploaded_by"),
                "asset_form": ClientBrandAssetForm() if user.is_admin else None,
            }
        )
        return context


class ClientCreateView(AdminRequiredMixin, CreateView):
    """Admin-only view to create a new Client."""

    model = Client
    form_class = ClientForm
    template_name = "clients/client_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "active_nav": "clients",
                "page_title": "Add Client",
                "page_subtitle": "Register a new client organization and brand identity.",
                "is_edit": False,
            }
        )
        return context

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, f"Client '{self.object.name}' has been created.")
        return response

    def get_success_url(self):
        return reverse("clients:client_detail", kwargs={"pk": self.object.pk})


class ClientUpdateView(AdminRequiredMixin, UpdateView):
    """Admin-only view to edit an existing Client."""

    model = Client
    form_class = ClientForm
    template_name = "clients/client_form.html"
    context_object_name = "client"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "active_nav": "clients",
                "page_title": f"Edit Client: {self.object.name}",
                "page_subtitle": "Update contact info, brand guidelines, or status.",
                "is_edit": True,
            }
        )
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"Client '{self.object.name}' has been updated.")
        return response

    def get_success_url(self):
        return reverse("clients:client_detail", kwargs={"pk": self.object.pk})


@admin_required
@require_POST
def toggle_client_active_view(request, pk):
    """Activate or deactivate a client (Admin-only, POST-only)."""
    client = get_object_or_404(Client, pk=pk)
    client.is_active = not client.is_active
    client.save(update_fields=["is_active", "updated_at"])

    state = "activated" if client.is_active else "deactivated"
    messages.success(request, f"Client '{client.name}' has been {state}.")

    if request.POST.get("next") == "list":
        return redirect("clients:client_list")
    return redirect("clients:client_detail", pk=client.pk)


@admin_required
@require_POST
def upload_brand_asset_view(request, pk):
    """Upload a brand asset file to a client (Admin-only, POST-only)."""
    client = get_object_or_404(Client, pk=pk)
    form = ClientBrandAssetForm(request.POST, request.FILES)
    if form.is_valid():
        asset = form.save(commit=False)
        asset.client = client
        asset.uploaded_by = request.user
        asset.save()
        messages.success(request, f"Brand asset '{asset.title}' uploaded.")
    else:
        error_text = "; ".join(
            f"{field}: {', '.join(errs)}" for field, errs in form.errors.items()
        )
        messages.error(request, f"Could not upload brand asset. {error_text}")
    return redirect("clients:client_detail", pk=client.pk)


@admin_required
@require_POST
def delete_brand_asset_view(request, pk, asset_pk):
    """Remove a brand asset belonging to a client (Admin-only, POST-only)."""
    client = get_object_or_404(Client, pk=pk)
    asset = get_object_or_404(ClientBrandAsset, pk=asset_pk, client=client)
    title = asset.title
    if asset.file:
        asset.file.delete(save=False)
    asset.delete()
    messages.success(request, f"Brand asset '{title}' removed.")
    return redirect("clients:client_detail", pk=client.pk)
