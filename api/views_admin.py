"""Modul 5 - Admin Panel & Integrasi Data (khusus akun staff)."""
from django.db import IntegrityError
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_panel.models import ActivityModeration, UserReport
from main.models import Category, OrganizationSubmission
from organizer.models import Kegiatan

from .common import IsAdminUser, category_data, fail, organizer_name

Org = OrganizationSubmission


def _org(o):
    return {"id": o.pk, "name": o.name, "type": o.type, "contact_email": o.contact_email, "city": o.city,
            "description": o.description, "website": o.website, "status": o.status,
            "status_label": o.get_status_display(), "submitted_at": o.submitted_at.isoformat(),
            "verified_at": o.verified_at.isoformat() if o.verified_at else None, "verified_by": o.verified_by}


def _report(r):
    return {"id": r.pk, "reporter": r.reporter, "subject": r.subject, "details": r.details,
            "status": r.status, "status_label": r.get_status_display(), "created_at": r.created_at.isoformat()}


_STATUS_MAP = {
    Kegiatan.StatusPublikasi.DRAFT: "pending",
    Kegiatan.StatusPublikasi.PUBLISHED: "approved",
    Kegiatan.StatusPublikasi.ARCHIVED: "rejected",
}


def _activity_rows():
    rows = []
    for m in ActivityModeration.objects.select_related("category"):
        rows.append({"source": "moderation", "id": m.pk, "title": m.title, "organizer_name": m.organizer_name,
                     "category": str(m.category) if m.category else None, "event_date": str(m.event_date or ""),
                     "location": m.location, "status": m.status, "moderator_note": m.moderator_note})
    for a in Kegiatan.objects.select_related("organizer", "organizer__profile", "kategori"):
        rows.append({"source": "organizer", "id": a.pk, "title": a.nama, "organizer_name": organizer_name(a),
                     "category": a.kategori.name, "event_date": a.tanggal_mulai.isoformat(),
                     "location": a.nama_lokasi, "status": _STATUS_MAP[a.status_publikasi],
                     "moderator_note": ""})
    return rows


class Summary(APIView):
    """GET /api/v1/admin/summary/ - angka ringkasan dashboard admin."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({
            "kategori_aktif": Category.objects.filter(is_active=True).count(),
            "organisasi_menunggu": Org.objects.filter(status=Org.Status.PENDING).count(),
            "kegiatan_menunggu": ActivityModeration.objects.filter(status=ActivityModeration.Status.PENDING).count()
            + Kegiatan.objects.filter(status_publikasi=Kegiatan.StatusPublikasi.DRAFT).count(),
            "laporan_terbuka": UserReport.objects.exclude(status=UserReport.Status.RESOLVED).count(),
        })


# ------------------------------------------------------------- kategori
def _save_category(category, data):
    name = str(data.get("name", "")).strip()
    if not name:
        return fail("Nama kategori wajib diisi.")
    if len(name) < 5:
        return fail("Panjang Nama Kategori harus lebih besar sama dengan 5")
    category.name = name
    category.description = str(data.get("description", category.description)).strip()
    if "is_active" in data:
        category.is_active = bool(data["is_active"])
    try:
        category.save()
    except IntegrityError:
        return fail("Nama kategori sudah dipakai.")
    return None


class CategoryList(APIView):
    """GET semua kategori, POST tambah kategori."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response([category_data(c) for c in Category.objects.all()])

    def post(self, request):
        category = Category()
        error = _save_category(category, request.data)
        return error or Response(category_data(category), status=201)


class CategoryDetail(APIView):
    """PUT ubah, DELETE hapus (ditolak bila masih dipakai kegiatan)."""
    permission_classes = [IsAdminUser]

    def put(self, request, pk):
        category = get_object_or_404(Category, pk=pk)
        error = _save_category(category, request.data)
        return error or Response(category_data(category))

    def delete(self, request, pk):
        category = get_object_or_404(Category, pk=pk)
        try:
            category.delete()
        except ProtectedError:
            return fail("Kategori sudah dipakai kegiatan. Nonaktifkan kategori ini jika tidak ingin dipakai lagi.")
        return Response(status=204)


# ------------------------------------------------------------- organisasi
class OrganizationList(APIView):
    """GET /api/v1/admin/organizations/?status=pending|verified|rejected"""
    permission_classes = [IsAdminUser]

    def get(self, request):
        qs = Org.objects.all()
        status = request.query_params.get("status")
        if status in Org.Status.values:
            qs = qs.filter(status=status)
        return Response([_org(o) for o in qs])


class OrganizationDecision(APIView):
    """POST /api/v1/admin/organizations/<id>/decision/ {decision: approve|reject}"""
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        decision = request.data.get("decision")
        if decision not in {"approve", "reject"}:
            return fail("decision harus 'approve' atau 'reject'.")
        org = get_object_or_404(Org, pk=pk)
        org.status = Org.Status.VERIFIED if decision == "approve" else Org.Status.REJECTED
        org.verified_at = timezone.now()
        org.verified_by = request.user.get_username()
        org.save(update_fields=["status", "verified_at", "verified_by"])
        return Response(_org(org))


# ------------------------------------------------------------- kegiatan
class ActivityList(APIView):
    """GET /api/v1/admin/activities/ - antrean moderasi (gabungan ActivityModeration & kegiatan organizer)."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        rows = _activity_rows()
        status = request.query_params.get("status")
        if status:
            rows = [r for r in rows if r["status"] == status]
        return Response(rows)


class ActivityDecision(APIView):
    """POST /api/v1/admin/activities/<source>/<id>/decision/ {decision, moderator_note?}

    source: organizer | moderation. Kegiatan organizer hanya terbit bila organisasinya sudah terverifikasi.
    """
    permission_classes = [IsAdminUser]

    def post(self, request, source, pk):
        decision = request.data.get("decision")
        if decision not in {"approve", "reject"}:
            return fail("decision harus 'approve' atau 'reject'.")
        approve = decision == "approve"
        if source == "organizer":
            activity = get_object_or_404(Kegiatan, pk=pk)
            verified = Org.objects.filter(contact_email__iexact=activity.organizer.email,
                                          status=Org.Status.VERIFIED).exists()
            if approve and not verified:
                return fail("Verifikasi organisasi harus selesai sebelum kegiatan diterbitkan.")
            activity.status_publikasi = (Kegiatan.StatusPublikasi.PUBLISHED if approve
                                         else Kegiatan.StatusPublikasi.ARCHIVED)
            activity.save(update_fields=["status_publikasi", "diperbarui_pada"])
            return Response({"status": _STATUS_MAP[activity.status_publikasi]})
        if source == "moderation":
            item = get_object_or_404(ActivityModeration, pk=pk)
            item.status = ActivityModeration.Status.APPROVED if approve else ActivityModeration.Status.REJECTED
            item.moderator_note = str(request.data.get("moderator_note", "")).strip()
            item.reviewed_by = request.user
            item.reviewed_at = timezone.now()
            item.save()
            return Response({"status": item.status})
        return fail("source harus 'organizer' atau 'moderation'.", 404)


# ------------------------------------------------------------- laporan
class ReportList(APIView):
    """GET (admin) daftar laporan; POST (pengguna mana pun yang login) kirim laporan baru."""

    def get_permissions(self):
        return [IsAdminUser()] if self.request.method == "GET" else super().get_permissions()

    def get(self, request):
        return Response([_report(r) for r in UserReport.objects.all()])

    def post(self, request):
        subject = str(request.data.get("subject", "")).strip()
        details = str(request.data.get("details", "")).strip()
        if not subject or not details:
            return fail("Subjek dan detail laporan wajib diisi.")
        report = UserReport.objects.create(reporter=request.user.get_username(), subject=subject[:200],
                                           details=details)
        return Response(_report(report), status=201)


class ReportDetail(APIView):
    """PATCH /api/v1/admin/reports/<id>/ {status: open|reviewing|resolved}"""
    permission_classes = [IsAdminUser]

    def patch(self, request, pk):
        report = get_object_or_404(UserReport, pk=pk)
        status = request.data.get("status")
        if status not in UserReport.Status.values:
            return fail("Status laporan tidak valid.")
        report.status = status
        report.save(update_fields=["status"])
        return Response(_report(report))
