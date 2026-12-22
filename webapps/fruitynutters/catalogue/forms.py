from django import forms

from .models import Page
from .widgets import WYMEditor


class PageAdminModelForm(forms.ModelForm):
    body = forms.CharField(widget=WYMEditor())

    class Meta:
        model = Page
        fields = ("name", "title", "body")
