"""Modul 2 - Eksplorasi Kegiatan & Pemetaan."""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from eksplorasi.models import ArsipKegiatan
from eksplorasi.views import PUBLISHED, filter as filter_activities
from main.models import Category
from organizer.models import Kegiatan
from volunteer.models import PendaftaranRelawan

from .common import IsVolunteer, activity_data, category_data


def _optional_user(request):
    """Endpoint publik tetap mengenali pemilik token bila header Authorization dikirim."""
    try:
        result = TokenAuthentication().authenticate(request)
    except Exception:
        return None
    return result[0] if result else None


class CategoryList(APIView):
    """GET /api/v1/categories/ - kategori aktif untuk filter."""
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response([category_data(c) for c in Category.objects.filter(is_active=True)])


class ActivityList(APIView):
    """GET /api/v1/activities/?q=&kategori=&kota=&dari=&sampai=&periode=upcoming|past|all"""
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        qs, _ = filter_activities(request.query_params)
        periode = request.query_params.get("periode", "upcoming")
        now = timezone.now()
        if periode == "upcoming":
            qs = qs.filter(tanggal_mulai__gte=now)
        elif periode == "past":
            qs = qs.filter(tanggal_mulai__lt=now)
        items = [activity_data(a) for a in qs.order_by("tanggal_mulai")[:200]]
        cities = sorted(set(Kegiatan.objects.filter(status_publikasi=PUBLISHED).exclude(kota="")
                            .values_list("kota", flat=True)))
        return Response({"count": len(items), "cities": cities, "results": items})


class ActivityDetail(APIView):
    """GET /api/v1/activities/<id>/ - detail, koordinat peta, status arsip & pendaftaran milik pengguna."""
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, pk):
        activity = get_object_or_404(
            Kegiatan.objects.select_related("kategori", "organizer", "organizer__profile"),
            pk=pk, status_publikasi=PUBLISHED,
        )
        data = activity_data(activity, detail=True)
        data["is_archived"] = False
        data["my_registration"] = None
        user = _optional_user(request)
        if user:
            data["is_archived"] = ArsipKegiatan.objects.filter(pengguna=user, kegiatan=activity).exists()
            reg = PendaftaranRelawan.objects.filter(relawan=user, kegiatan=activity).first()
            if reg:
                data["my_registration"] = {"id": str(reg.id), "status": reg.status,
                                           "status_label": reg.get_status_display()}
        return Response(data)


class BookmarkList(APIView):
    """GET /api/v1/bookmarks/ - arsip kegiatan relawan."""
    permission_classes = [IsVolunteer]

    def get(self, request):
        rows = ArsipKegiatan.objects.filter(pengguna=request.user).select_related(
            "kegiatan", "kegiatan__kategori", "kegiatan__organizer", "kegiatan__organizer__profile")
        return Response([activity_data(r.kegiatan) for r in rows])


class BookmarkToggle(APIView):
    """PUT /api/v1/bookmarks/<activity_id>/ simpan, DELETE hapus dari arsip."""
    permission_classes = [IsVolunteer]

    def put(self, request, pk):
        activity = get_object_or_404(Kegiatan, pk=pk, status_publikasi=PUBLISHED)
        ArsipKegiatan.objects.get_or_create(pengguna=request.user, kegiatan=activity)
        return Response({"is_archived": True})

    def delete(self, request, pk):
        ArsipKegiatan.objects.filter(pengguna=request.user, kegiatan_id=pk).delete()
        return Response({"is_archived": False})
