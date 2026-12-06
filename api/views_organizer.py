"""Modul 4 - Dashboard Penyelenggara (kegiatan, pendaftar, kehadiran, dampak)."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from organizer.forms import DampakForm, KegiatanForm
from organizer.models import DampakKegiatan, Kegiatan
from volunteer.models import PendaftaranRelawan

from .common import (
    IsOrganizer, activity_data, clean_payload, fail, form_errors, impact_data,
    organization_submission, registration_data,
)

Status = PendaftaranRelawan.Status


def _mine(user):
    return Kegiatan.objects.filter(organizer=user).select_related("kategori", "organizer", "organizer__profile")


def _activity_payload(activity):
    data = activity_data(activity, detail=True)
    data["jumlah_pendaftar"] = activity.pendaftaran_volunteer.count()
    data["pendaftar_menunggu"] = activity.pendaftaran_volunteer.filter(status=Status.PENDING).count()
    data["dampak"] = impact_data(getattr(activity, "dampak", None))
    data["bisa_catat_dampak"] = (activity.status_publikasi == Kegiatan.StatusPublikasi.PUBLISHED
                                 and activity.tanggal_mulai <= timezone.now())
    return data


class Summary(APIView):
    """GET /api/v1/organizer/summary/ - ringkasan dashboard."""
    permission_classes = [IsOrganizer]

    def get(self, request):
        activities = list(_mine(request.user))
        submission = organization_submission(request.user)
        now = timezone.now()
        published = [a for a in activities if a.status_publikasi == Kegiatan.StatusPublikasi.PUBLISHED]
        return Response({
            "organization_status": submission.status if submission else None,
            "total_kegiatan": len(activities),
            "draft": sum(a.status_publikasi == Kegiatan.StatusPublikasi.DRAFT for a in activities),
            "terbit": len(published),
            "perlu_laporan_dampak": sum(a.tanggal_mulai <= now and not hasattr(a, "dampak") for a in published),
            "pendaftar_menunggu": PendaftaranRelawan.objects.filter(
                kegiatan__organizer=request.user, status=Status.PENDING).count(),
        })


class ActivityList(APIView):
    """GET daftar kegiatan milik organizer, POST ajukan kegiatan (masuk draft untuk ditinjau admin)."""
    permission_classes = [IsOrganizer]

    def get(self, request):
        return Response([_activity_payload(a) for a in _mine(request.user)])

    def post(self, request):
        form = KegiatanForm(clean_payload(request.data), instance=Kegiatan(organizer=request.user))
        if not form.is_valid():
            return form_errors(form)
        activity = form.save(commit=False)
        activity.organizer = request.user
        activity.status_publikasi = Kegiatan.StatusPublikasi.DRAFT
        activity.save()
        return Response(_activity_payload(_mine(request.user).get(pk=activity.pk)), status=201)


class ActivityDetail(APIView):
    """GET / PUT ubah draft / DELETE hapus draft."""
    permission_classes = [IsOrganizer]

    def get(self, request, pk):
        return Response(_activity_payload(get_object_or_404(_mine(request.user), pk=pk)))

    def put(self, request, pk):
        activity = get_object_or_404(_mine(request.user), pk=pk)
        if activity.status_publikasi != Kegiatan.StatusPublikasi.DRAFT:
            return fail("Kegiatan yang sudah terbit atau diarsipkan tidak dapat diedit.")
        form = KegiatanForm(clean_payload(request.data), instance=activity)
        if not form.is_valid():
            return form_errors(form)
        form.save()
        return Response(_activity_payload(_mine(request.user).get(pk=pk)))

    def delete(self, request, pk):
        activity = get_object_or_404(_mine(request.user), pk=pk)
        if activity.status_publikasi != Kegiatan.StatusPublikasi.DRAFT:
            return fail("Hanya kegiatan yang menunggu tinjauan yang dapat dihapus.")
        activity.delete()
        return Response(status=204)


class ActivityApplications(APIView):
    """GET /api/v1/organizer/activities/<id>/applications/ - pendaftar sebuah kegiatan."""
    permission_classes = [IsOrganizer]

    def get(self, request, pk):
        activity = get_object_or_404(_mine(request.user), pk=pk)
        rows = PendaftaranRelawan.objects.filter(kegiatan=activity).select_related(
            "kegiatan", "kegiatan__kategori", "relawan").order_by("status", "waktu_daftar")
        return Response([registration_data(r, include_volunteer=True) for r in rows])


class ApplicationUpdate(APIView):
    """PATCH /api/v1/organizer/applications/<uuid>/ {status, pesan?, jam_kontribusi?, catatan_dampak?}

    status: ACCEPTED | REJECTED (sebelum acara), COMPLETED | ABSENT (setelah acara).
    """
    permission_classes = [IsOrganizer]

    def patch(self, request, pk):
        with transaction.atomic():
            app = get_object_or_404(
                PendaftaranRelawan.objects.select_for_update().select_related(
                    "kegiatan", "kegiatan__kategori", "relawan"),
                pk=pk, kegiatan__organizer=request.user)
            target = request.data.get("status")
            note = str(request.data.get("pesan", "")).strip()
            if len(note) > 500:
                return fail("Catatan penyelenggara maksimal 500 karakter.")
            over = app.kegiatan.tanggal_mulai <= timezone.now()
            if target == Status.ACCEPTED:
                allowed = app.status == Status.PENDING and not over
            elif target == Status.REJECTED:
                allowed = app.status in {Status.PENDING, Status.ACCEPTED} and not over
            elif target in {Status.COMPLETED, Status.ABSENT}:
                allowed = app.status == Status.ACCEPTED and over
            else:
                allowed = False
            if not allowed:
                return fail("Status pendaftaran tidak dapat diubah ke pilihan tersebut.")
            if target == Status.COMPLETED:
                try:
                    app.tandai_selesai(jam_kontribusi=request.data.get("jam_kontribusi", 3),
                                       catatan_dampak=request.data.get("catatan_dampak", ""))
                except ValidationError as exc:
                    return fail("; ".join(exc.messages))
            else:
                app.status = target
                if target in {Status.ACCEPTED, Status.REJECTED}:
                    app.pesan = note
                app.save()
        return Response(registration_data(app, include_volunteer=True))


class ActivityImpact(APIView):
    """GET / PUT /api/v1/organizer/activities/<id>/impact/ - laporan dampak kegiatan."""
    permission_classes = [IsOrganizer]

    def get(self, request, pk):
        activity = get_object_or_404(_mine(request.user), pk=pk)
        return Response({"dampak": impact_data(getattr(activity, "dampak", None))})

    def put(self, request, pk):
        activity = get_object_or_404(_mine(request.user), pk=pk)
        if not (activity.status_publikasi == Kegiatan.StatusPublikasi.PUBLISHED
                and activity.tanggal_mulai <= timezone.now()):
            return fail("Dampak dapat dicatat setelah kegiatan terbit dan waktu kegiatannya terlewati.")
        form = DampakForm(request.data, instance=DampakKegiatan.objects.filter(kegiatan=activity).first())
        if not form.is_valid():
            return form_errors(form)
        report = form.save(commit=False)
        report.kegiatan = activity
        report.save()
        return Response({"dampak": impact_data(report)})
