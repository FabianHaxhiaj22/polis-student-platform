from django import forms
from django.utils.translation import gettext_lazy as _

from .uploads import validate_material_file


class MaterialForm(forms.Form):
    """Title and file only. Course and uploader are set on the server, never by the client."""

    title = forms.CharField(label=_("Title"), max_length=200)
    file = forms.FileField(label=_("File"), allow_empty_file=False)

    def clean_file(self) -> forms.fields.FileField:
        file = self.cleaned_data["file"]
        validate_material_file(file)
        return file
