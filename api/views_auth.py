"""Modul 1 - Autentikasi & Profil."""
from django.contrib.auth.forms import PasswordChangeForm
from django.db import IntegrityError, transaction
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from main.forms import LoginForm, ProfileSettingsForm, RegistrationForm
from main.models import OrganizationSubmission, Profile

from .common import fail, form_errors, organization_submission, user_data


class RegisterView(APIView):
    """POST /api/v1/auth/register/ - buat akun relawan/penyelenggara."""
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        data = dict(request.data)
        data.setdefault("username", data.get("email", ""))
        if "password" in data:
            data.setdefault("password1", data["password"])
            data.setdefault("password2", data["password"])
        form = RegistrationForm(data)
        if not form.is_valid():
            return form_errors(form)
        try:
            user = form.save()
        except IntegrityError:
            return fail("Email ini sudah terdaftar.")
        token, _ = Token.objects.get_or_create(user=user)
        return Response({"token": token.key, "user": user_data(user)}, status=201)


class LoginView(APIView):
    """POST /api/v1/auth/login/ {username, password, role?} -> token."""
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        form = LoginForm(None, data=request.data)
        if not form.is_valid():
            return form_errors(form)
        user = form.get_user()
        token, _ = Token.objects.get_or_create(user=user)
        return Response({"token": token.key, "user": user_data(user)})


class LogoutView(APIView):
    """POST /api/v1/auth/logout/ - cabut token saat ini."""

    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response(status=204)


class MeView(APIView):
    """GET/PATCH /api/v1/auth/me/ - lihat dan ubah profil."""

    def get(self, request):
        return Response(user_data(request.user))

    def patch(self, request):
        profile = getattr(request.user, "profile", None)
        if profile is None:
            return fail("Profil akun belum tersedia.", 404)
        submission = organization_submission(request.user)
        form = ProfileSettingsForm(request.data, user=request.user, profile=profile, submission=submission)
        if not form.is_valid():
            return form_errors(form)
        data = form.cleaned_data
        with transaction.atomic():
            profile.phone_number = data["phone_number"]
            profile.city = data["city"].strip()
            if profile.role == Profile.Role.ORGANIZER:
                profile.organization_name = data["name"].strip()
                profile.organization_type = data["organization_type"]
                description = data["organization_description"].strip()
                if submission is None:
                    OrganizationSubmission.objects.create(
                        name=profile.organization_name, type=profile.get_organization_type_display(),
                        contact_email=request.user.email, city=profile.city, description=description,
                    )
                else:
                    changed = (
                        submission.name != profile.organization_name
                        or submission.type != profile.get_organization_type_display()
                        or submission.city != profile.city
                        or submission.description != description
                    )
                    submission.name = profile.organization_name
                    submission.type = profile.get_organization_type_display()
                    submission.city = profile.city
                    submission.description = description
                    if changed:  # perubahan data organisasi perlu diverifikasi ulang admin
                        submission.status = OrganizationSubmission.Status.PENDING
                        submission.verified_at = None
                        submission.verified_by = ""
                    submission.save()
            else:
                request.user.first_name = data["name"].strip()
                request.user.save(update_fields=["first_name"])
            profile.save()
        return Response(user_data(request.user))


class PasswordView(APIView):
    """POST /api/v1/auth/password/ {old_password, new_password1, new_password2}."""

    def post(self, request):
        form = PasswordChangeForm(request.user, request.data)
        if not form.is_valid():
            return form_errors(form)
        form.save()
        Token.objects.filter(user=request.user).delete()
        token = Token.objects.create(user=request.user)
        return Response({"token": token.key})
