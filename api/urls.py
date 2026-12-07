from django.urls import path

from . import views_admin as adm
from . import views_auth as auth
from . import views_explore as exp
from . import views_organizer as org
from . import views_volunteer as vol

app_name = "api"

urlpatterns = [
    # Modul 1 - Autentikasi & Profil
    path("auth/register/", auth.RegisterView.as_view()),
    path("auth/login/", auth.LoginView.as_view()),
    path("auth/google/", auth.GoogleLoginView.as_view()),
    path("auth/logout/", auth.LogoutView.as_view()),
    path("auth/me/", auth.MeView.as_view()),
    path("auth/password/", auth.PasswordView.as_view()),
    # Modul 2 - Eksplorasi
    path("categories/", exp.CategoryList.as_view()),
    path("activities/", exp.ActivityList.as_view()),
    path("activities/<int:pk>/", exp.ActivityDetail.as_view()),
    path("bookmarks/", exp.BookmarkList.as_view()),
    path("bookmarks/<int:pk>/", exp.BookmarkToggle.as_view()),
    # Modul 3 - Relawan
    path("volunteer/registrations/", vol.RegistrationList.as_view()),
    path("volunteer/activities/<int:pk>/register/", vol.ActivityRegister.as_view()),
    path("volunteer/registrations/<uuid:pk>/", vol.RegistrationDetail.as_view()),
    path("volunteer/registrations/<uuid:pk>/cancel/", vol.RegistrationCancel.as_view()),
    path("volunteer/registrations/<uuid:pk>/reflection/", vol.RegistrationReflection.as_view()),
    path("volunteer/history/", vol.History.as_view()),
    # Modul 4 - Organizer
    path("organizer/summary/", org.Summary.as_view()),
    path("organizer/activities/", org.ActivityList.as_view()),
    path("organizer/activities/<int:pk>/", org.ActivityDetail.as_view()),
    path("organizer/activities/<int:pk>/applications/", org.ActivityApplications.as_view()),
    path("organizer/activities/<int:pk>/impact/", org.ActivityImpact.as_view()),
    path("organizer/applications/<uuid:pk>/", org.ApplicationUpdate.as_view()),
    # Modul 5 - Admin
    path("admin/summary/", adm.Summary.as_view()),
    path("admin/categories/", adm.CategoryList.as_view()),
    path("admin/categories/<int:pk>/", adm.CategoryDetail.as_view()),
    path("admin/organizations/", adm.OrganizationList.as_view()),
    path("admin/organizations/<int:pk>/decision/", adm.OrganizationDecision.as_view()),
    path("admin/activities/", adm.ActivityList.as_view()),
    path("admin/activities/<str:source>/<int:pk>/decision/", adm.ActivityDecision.as_view()),
    path("admin/reports/", adm.ReportList.as_view()),
    path("admin/reports/<int:pk>/", adm.ReportDetail.as_view()),
]
