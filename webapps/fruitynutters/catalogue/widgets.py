from django import forms
from django.conf import settings
from django.utils.safestring import mark_safe


class WYMEditor(forms.Textarea):
    class Media:
        js = (
            # Listed so Django orders it before our own jQuery. jquery.init.js
            # calls noConflict(true); loaded after ours, it removes the jQuery
            # that WYMeditor needs and the editor never appears.
            "admin/js/jquery.init.js",
            "javascript/jquery/jquery.js",
            "javascript/wymeditor/jquery.wymeditor.js",
        )

    def __init__(self, language=None, attrs=None):
        self.language = language or settings.LANGUAGE_CODE[:2]
        default_attrs = {"class": "wymeditor"}
        if attrs:
            default_attrs.update(attrs)
        super().__init__(default_attrs)

    def render(self, name, value, attrs=None, renderer=None):
        rendered = super().render(name, value, attrs, renderer)
        return rendered + mark_safe(
            f"""<script type="text/javascript">
            jQuery('#id_{name}').wymeditor({{
                updateSelector: '.submit-row input[type=submit]',
                updateEvent: 'click',
                lang: '{self.language}',
            }});
            </script>"""
        )
