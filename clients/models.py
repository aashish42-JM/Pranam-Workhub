"""Database models for Client Management and Brand Assets."""

from django.conf import settings
from django.db import models

from pranam_workhub.storage import private_media_storage


class Client(models.Model):
    """Represents a client organization managed by Pranam IT Solutions."""

    name = models.CharField(max_length=150, unique=True)
    industry = models.CharField(
        max_length=100,
        blank=True,
        help_text="Client sector (e.g., Retail, Healthcare, Automotive, Tech).",
    )
    contact_person = models.CharField(max_length=150)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30)
    alternate_phone = models.CharField(max_length=30, blank=True)
    website = models.URLField(blank=True)
    address = models.CharField(max_length=255, blank=True)

    logo = models.ImageField(
        upload_to="clients/logos/",
        storage=private_media_storage,
        blank=True,
        null=True,
    )
    brand_colors = models.CharField(
        max_length=150,
        blank=True,
        help_text="Primary hex codes or palette notes (e.g., #0F2342, #2563EB).",
    )
    brand_guidelines = models.TextField(
        blank=True,
        help_text="Tone of voice, fonts, visual style, and creative guidelines.",
    )
    notes = models.TextField(blank=True)

    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_clients",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_active", "name"]
        verbose_name = "Client"
        verbose_name_plural = "Clients"

    @property
    def initials(self) -> str:
        """Return 1-2 character uppercase initials for logo fallback badges."""
        parts = [part for part in self.name.strip().split() if part]
        if len(parts) >= 2:
            return f"{parts[0][0]}{parts[1][0]}".upper()
        return self.name[:2].upper()

    def __str__(self) -> str:
        return self.name


class ClientBrandAsset(models.Model):
    """Downloadable brand asset (logos, PDFs, templates, fonts) belonging to a Client."""

    class AssetType(models.TextChoices):
        LOGO = "LOGO", "Logo Pack"
        GUIDELINE = "GUIDELINE", "Brand Guideline"
        FONT = "FONT", "Typography / Font"
        TEMPLATE = "TEMPLATE", "Design Template"
        MEDIA = "MEDIA", "Media Kit"
        OTHER = "OTHER", "Other"

    client = models.ForeignKey(
        Client,
        on_delete=models.CASCADE,
        related_name="brand_assets",
    )
    title = models.CharField(max_length=150)
    asset_type = models.CharField(
        max_length=20,
        choices=AssetType.choices,
        default=AssetType.OTHER,
        db_index=True,
    )
    file = models.FileField(
        upload_to="clients/brand_assets/%Y/%m/",
        storage=private_media_storage,
    )
    notes = models.CharField(max_length=255, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_brand_assets",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Client Brand Asset"
        verbose_name_plural = "Client Brand Assets"

    def __str__(self) -> str:
        return f"{self.client.name} — {self.title}"
