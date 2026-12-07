"""Forms and file validations for Client Management and Brand Assets."""

from pathlib import Path

from django import forms

from accounts.forms import BootstrapFormMixin

from .models import Client, ClientBrandAsset

MAX_LOGO_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_ASSET_SIZE_BYTES = 25 * 1024 * 1024  # 25 MB
ALLOWED_ASSET_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".svg",
    ".pdf",
    ".zip",
    ".ai",
    ".psd",
    ".ttf",
    ".otf",
}


class ClientForm(BootstrapFormMixin, forms.ModelForm):
    """Form for creating and editing Client profiles and brand metadata."""

    class Meta:
        model = Client
        fields = (
            "name",
            "industry",
            "contact_person",
            "email",
            "phone",
            "alternate_phone",
            "website",
            "address",
            "logo",
            "brand_colors",
            "brand_guidelines",
            "notes",
            "is_active",
        )
        widgets = {
            "brand_guidelines": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()
        self.fields["name"].widget.attrs.setdefault("placeholder", "e.g., Everest Mart")
        self.fields["industry"].widget.attrs.setdefault("placeholder", "e.g., Retail & E-commerce")
        self.fields["brand_colors"].widget.attrs.setdefault("placeholder", "e.g., #0F2342, #2563EB")

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        qs = Client.objects.filter(name__iexact=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A client with this name already exists.")
        return name

    def clean_email(self):
        return (self.cleaned_data.get("email") or "").strip().lower()

    def clean_phone(self):
        phone = (self.cleaned_data.get("phone") or "").strip()
        if len(phone) < 7:
            raise forms.ValidationError("Please enter a valid contact phone number.")
        return phone

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if logo and getattr(logo, "size", 0) > MAX_LOGO_SIZE_BYTES:
            raise forms.ValidationError("Client logo file size must not exceed 5 MB.")
        return logo


class ClientBrandAssetForm(BootstrapFormMixin, forms.ModelForm):
    """Form for uploading validated brand assets for a client."""

    class Meta:
        model = ClientBrandAsset
        fields = ("title", "asset_type", "file", "notes")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()
        self.fields["title"].widget.attrs.setdefault("placeholder", "e.g., Primary Vector Logo Pack")
        self.fields["notes"].widget.attrs.setdefault("placeholder", "Usage notes (optional)")

    def clean_file(self):
        uploaded = self.cleaned_data.get("file")
        if not uploaded:
            return uploaded
        if uploaded.size > MAX_ASSET_SIZE_BYTES:
            raise forms.ValidationError("Brand asset file size must not exceed 25 MB.")
        ext = Path(uploaded.name).suffix.lower()
        if ext not in ALLOWED_ASSET_EXTENSIONS:
            allowed_list = ", ".join(sorted(ALLOWED_ASSET_EXTENSIONS))
            raise forms.ValidationError(
                f"Unsupported file type '{ext}'. Allowed formats: {allowed_list}."
            )
        return uploaded
