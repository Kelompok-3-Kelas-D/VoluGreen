"""Modul 3 - Alur Relawan (pendaftaran, status, pembatalan, riwayat)."""
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from organizer.models import Kegiatan
from volunteer.forms import (
    PembatalanPendaftaranForm,
    PendaftaranCreateForm,
    PendaftaranUpdateForm,
    RefleksiRiwayatForm,
)
from volunteer.models import PESAN_DUPLIKAT, PendaftaranRelawan, StatusPendaftaran

from .common import IsVolunteer, fail, form_errors, registration_data

_RELATED = ("kegiatan", "kegiatan__kategori", "relawan")


def _own_registration(user, pk, lock=False):
    qs = PendaftaranRelawan.objects.select_related(*_RELATED)
    if lock:
        qs = qs.select_for_update()
    return get_object_or_404(qs, pk=pk, relawan=user)


class RegistrationList(APIView):
    """GET /api/v1/volunteer/registrations/?status=&q= - status pendaftaran milik relawan."""
    permission_classes = [IsVolunteer]

    def get(self, request):
        qs = PendaftaranRelawan.objects.filter(relawan=request.user).select_related(*_RELATED)
        status = request.query_params.get("status", "").upper()
        if status in StatusPendaftaran.values:
            qs = qs.filter(status=status)
        q = request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(Q(kegiatan__nama__icontains=q) | Q(kegiatan__kota__icontains=q))
        return Response([registration_data(r) for r in qs])


class ActivityRegister(APIView):
    """POST /api/v1/volunteer/activities/<id>/register/ {motivasi, kontak_darurat, ...}."""
    permission_classes = [IsVolunteer]

    def post(self, request, pk):
        try:
            with transaction.atomic():
                activity = get_object_or_404(Kegiatan.objects.select_for_update(), pk=pk)
                form = PendaftaranCreateForm(data=request.data, relawan=request.user, kegiatan=activity)
                if not form.is_valid():
                    return form_errors(form)
                reg = form.save()
        except IntegrityError:
            return fail(PESAN_DUPLIKAT)
        reg = _own_registration(request.user, reg.pk)
        return Response(registration_data(reg), status=201)


class RegistrationDetail(APIView):
    """GET detail, PATCH ubah informasi pendaftaran."""
    permission_classes = [IsVolunteer]

    def get(self, request, pk):
        return Response(registration_data(_own_registration(request.user, pk)))

    def patch(self, request, pk):
        with transaction.atomic():
            reg = _own_registration(request.user, pk, lock=True)
            if not reg.bisa_diubah_informasinya:
                return fail("Pendaftaran ini tidak dapat diubah lagi.")
            data = {f: request.data.get(f, getattr(reg, f)) for f in
                    ("motivasi", "kontak_darurat", "pengalaman_relevan", "kebutuhan_khusus")}
            form = PendaftaranUpdateForm(data=data, instance=reg)
            if not form.is_valid():
                return form_errors(form)
            reg = form.save()
        return Response(registration_data(reg))


class RegistrationCancel(APIView):
    """POST /api/v1/volunteer/registrations/<uuid>/cancel/ {alasan_pembatalan}."""
    permission_classes = [IsVolunteer]

    def post(self, request, pk):
        with transaction.atomic():
            reg = _own_registration(request.user, pk, lock=True)
            if not reg.bisa_dibatalkan:
                return fail(f"Pendaftaran berstatus '{reg.get_status_display()}' atau jadwal telah lewat "
                            "tidak dapat dibatalkan.")
            form = PembatalanPendaftaranForm(data={
                "alasan_pembatalan": request.data.get("alasan_pembatalan", request.data.get("alasan", ""))})
            if not form.is_valid():
                return form_errors(form)
            reg.batalkan(alasan=form.cleaned_data["alasan_pembatalan"])
        return Response(registration_data(reg))


class RegistrationReflection(APIView):
    """POST /api/v1/volunteer/registrations/<uuid>/reflection/ {refleksi_relawan}."""
    permission_classes = [IsVolunteer]

    def post(self, request, pk):
        reg = _own_registration(request.user, pk)
        if not reg.masuk_riwayat_partisipasi:
            return fail("Refleksi hanya dapat diisi setelah kamu menyelesaikan kegiatan.")
        form = RefleksiRiwayatForm(data=request.data, instance=reg)
        if not form.is_valid():
            return form_errors(form)
        return Response(registration_data(form.save()))


class History(APIView):
    """GET /api/v1/volunteer/history/ - riwayat partisipasi + metrik dampak."""
    permission_classes = [IsVolunteer]

    def get(self, request):
        base = PendaftaranRelawan.objects.filter(relawan=request.user).select_related(*_RELATED)
        done = base.filter(Q(status=StatusPendaftaran.COMPLETED) | Q(hadir=True)).order_by(
            "-waktu_selesai_partisipasi", "-waktu_daftar")
        metrics = done.aggregate(total=Count("id"), jam=Coalesce(Sum("jam_kontribusi"), 0))
        inactive = base.filter(status__in=[StatusPendaftaran.CANCELLED, StatusPendaftaran.REJECTED,
                                           StatusPendaftaran.ABSENT]).order_by("-waktu_diperbarui")
        return Response({
            "total_kegiatan_diikuti": metrics["total"],
            "total_jam_kontribusi": metrics["jam"],
            "riwayat": [registration_data(r) for r in done],
            "tidak_aktif": [registration_data(r) for r in inactive],
        })
