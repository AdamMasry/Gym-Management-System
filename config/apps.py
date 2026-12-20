from django.contrib.admin.apps import AdminConfig


class NabdAdminConfig(AdminConfig):
    default_site = "config.admin.NabdAdminSite"
