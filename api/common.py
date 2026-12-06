"""Helper bersama untuk REST API: izin per peran, format error, dan serializer ringkas."""
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from main.models import OrganizationSubmission, Profile


# ---------------------------------------------------------------- izin
def _role(user):
    profile = getattr(user, "profile", None)
    return profile.role if profile else None


class IsVolunteer(BasePermission):
    message = "Fitur ini hanya tersedia untuk akun relawan."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and not request.user.is_staff
                    and _role(request.user) == Profile.Role.VOLUNTEER)


class IsOrganizer(BasePermission):
    message = "Fitur ini hanya tersedia untuk akun penyelenggara."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated
                    and _role(request.user) == Profile.Role.ORGANIZER)


class IsAdminUser(BasePermission):
    message = "Fitur ini hanya tersedia untuk akun admin (staff)."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_staff)


# ---------------------------------------------------------------- error
def form_errors(form):
    errors = {}
    for field, items in form.errors.get_json_data().items():
        errors[field] = [item["message"] for item in items]
    first = next(iter(errors.values()), ["Data tidak valid."])[0]
    return Response({"detail": first, "errors": errors}, status=400)


def fail(message, status=400):
    return Response({"detail": message}, status=status)


# ---------------------------------------------------------------- input
def clean_payload(data):
    """Salin payload JSON dan normalkan tanggal ISO agar diterima KegiatanForm."""
    payload = dict(data)
    raw = payload.get("tanggal_mulai")
    if isinstance(raw, str):
        parsed = parse_datetime(raw)
        if parsed is not None:
            if timezone.is_aware(parsed):
                parsed = timezone.localtime(parsed)
            payload["tanggal_mulai"] = parsed.strftime("%Y-%m-%dT%H:%M")
    return payload


# ---------------------------------------------------------------- serializer
def organization_submission(user):
    if _role(user) != Profile.Role.ORGANIZER:
        return None
    return OrganizationSubmission.objects.filter(contact_email__iexact=user.email).first()


def user_data(user):
    profile = getattr(user, "profile", None)
    role = "admin" if user.is_staff else (profile.role if profile else None)
    data = {
        "id": user.pk,
        "username": user.get_username(),
        "email": user.email,
        "name": (profile.organization_name if profile and profile.role == Profile.Role.ORGANIZER
                 else user.first_name) or user.get_username(),
        "role": role,
        "phone_number": profile.phone_number if profile else "",
        "city": profile.city if profile else "",
        "organization_name": profile.organization_name if profile else "",
        "organization_type": profile.organization_type if profile else "",
        "organization_description": "",
        "organization_status": None,
    }
    submission = organization_submission(user)
    if submission:
        data["organization_status"] = submission.status
        data["organization_description"] = submission.description
    return data


def category_data(category):
    return {"id": category.pk, "name": category.name, "description": category.description,
            "is_active": category.is_active}


def organizer_name(activity):
    profile = getattr(activity.organizer, "profile", None)
    return profile.organization_name if profile and profile.organization_name else activity.organizer.get_username()


def activity_data(activity, detail=False):
    """Kegiatan -> dict. `sisa_kuota` memakai properti model (satu query per kegiatan)."""
    data = {
        "id": activity.pk,
        "nama": activity.nama,
        "kategori": {"id": activity.kategori_id, "name": activity.kategori.name},
        "tanggal_mulai": activity.tanggal_mulai.isoformat(),
        "nama_lokasi": activity.nama_lokasi,
        "kota": activity.kota,
        "latitude": float(activity.latitude) if activity.latitude is not None else None,
        "longitude": float(activity.longitude) if activity.longitude is not None else None,
        "kuota": activity.kuota,
        "sisa_kuota": activity.sisa_kuota,
        "status_publikasi": activity.status_publikasi,
        "sudah_lewat": activity.sudah_lewat,
        "penyelenggara": organizer_name(activity),
    }
    if detail:
        data["deskripsi"] = activity.deskripsi
        data["alamat"] = activity.alamat
    return data


def impact_data(impact):
    if impact is None:
        return None
    return {
        "sampah_terkumpul_kg": float(impact.sampah_terkumpul_kg),
        "pohon_ditanam": impact.pohon_ditanam,
        "area_dibersihkan_m2": impact.area_dibersihkan_m2,
        "catatan": impact.catatan,
    }


def registration_data(reg, include_volunteer=False):
    """PendaftaranRelawan -> dict."""
    data = {
        "id": str(reg.id),
        "kegiatan": {
            "id": reg.kegiatan_id, "nama": reg.kegiatan.nama,
            "tanggal_mulai": reg.kegiatan.tanggal_mulai.isoformat(),
            "nama_lokasi": reg.kegiatan.nama_lokasi, "kota": reg.kegiatan.kota,
            "kategori": reg.kegiatan.kategori.name,
        },
        "status": reg.status,
        "status_label": reg.get_status_display(),
        "motivasi": reg.motivasi,
        "kontak_darurat": reg.kontak_darurat,
        "pengalaman_relevan": reg.pengalaman_relevan,
        "kebutuhan_khusus": reg.kebutuhan_khusus,
        "pesan_penyelenggara": reg.pesan,
        "bisa_diubah": reg.bisa_diubah_informasinya,
        "bisa_dibatalkan": reg.bisa_dibatalkan,
        "alasan_pembatalan": reg.alasan_pembatalan,
        "hadir": reg.hadir,
        "jam_kontribusi": reg.jam_kontribusi,
        "catatan_dampak": reg.catatan_dampak,
        "refleksi_relawan": reg.refleksi_relawan,
        "masuk_riwayat": reg.masuk_riwayat_partisipasi,
        "waktu_daftar": reg.waktu_daftar.isoformat(),
    }
    if include_volunteer:
        data["relawan"] = {
            "id": reg.relawan_id, "username": reg.relawan.get_username(),
            "nama": reg.relawan.first_name or reg.relawan.get_username(),
        }
    return data
