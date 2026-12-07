from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from main.models import Category, OrganizationSubmission
from organizer.models import Kegiatan

User = get_user_model()
BASE = "/api/v1/"


def register(client, email, role, name="Nama Lengkap", **extra):
    body = {"username": email, "name": name, "password1": "Sandi-kuat-123", "password2": "Sandi-kuat-123",
            "role": role, "phone_number": "+62 812 3456 7890", "city": "Depok", "terms": True, **extra}
    return client.post(BASE + "auth/register/", body, format="json")


def authed(token):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Token {token}")
    return c


class ApiFlowTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Penanaman pohon")
        self.anon = APIClient()

    def test_full_flow(self):
        # --- Modul 1: register + login + profil
        r = register(self.anon, "relawan@x.id", "volunteer")
        self.assertEqual(r.status_code, 201, r.content)
        vol = authed(r.json()["token"])
        r = register(self.anon, "org@x.id", "organizer", name="Komunitas Hijau",
                     organization_type="campus", organization_description="Tentang kami")
        self.assertEqual(r.status_code, 201, r.content)
        org = authed(r.json()["token"])
        self.assertEqual(register(self.anon, "relawan@x.id", "volunteer").status_code, 400)

        r = self.anon.post(BASE + "auth/login/", {"username": "relawan@x.id", "password": "Sandi-kuat-123"},
                           format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["user"]["role"], "volunteer")
        r = self.anon.post(BASE + "auth/login/", {"username": "relawan@x.id", "password": "salah"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.anon.get(BASE + "auth/me/").status_code, 401)
        r = vol.patch(BASE + "auth/me/", {"name": "Budi", "phone_number": "081234567890", "city": "Bogor"},
                      format="json")
        self.assertEqual((r.status_code, r.json()["name"], r.json()["city"]), (200, "Budi", "Bogor"))

        # --- Modul 5: admin verifikasi organisasi
        User.objects.create_user("admin", password="pw", is_staff=True)
        admin = authed(self.anon.post(BASE + "auth/login/", {"username": "admin", "password": "pw"},
                                      format="json").json()["token"])
        self.assertEqual(vol.get(BASE + "admin/summary/").status_code, 403)
        sub = OrganizationSubmission.objects.get(contact_email="org@x.id")
        self.assertEqual(admin.post(BASE + f"admin/organizations/{sub.pk}/decision/",
                                    {"decision": "approve"}, format="json").json()["status"], "verified")

        # --- Modul 4: organizer ajukan kegiatan -> admin terbitkan
        when = (timezone.now() + timedelta(days=5)).isoformat()
        r = org.post(BASE + "organizer/activities/", {
            "nama": "Tanam Mangrove", "deskripsi": "Menanam", "kategori": self.category.pk,
            "tanggal_mulai": when, "nama_lokasi": "Pantai", "kota": "Jakarta", "kuota": 1}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        aid = r.json()["id"]
        self.assertEqual(r.json()["status_publikasi"], "draft")
        self.assertEqual(vol.get(BASE + "organizer/activities/").status_code, 403)
        self.assertEqual(self.anon.get(BASE + f"activities/{aid}/").status_code, 404)  # belum terbit
        r = admin.post(BASE + f"admin/activities/organizer/{aid}/decision/", {"decision": "approve"},
                       format="json")
        self.assertEqual(r.json()["status"], "approved")

        # --- Modul 2: eksplorasi publik + arsip
        r = self.anon.get(BASE + "activities/?q=Tanam Mangrove&kota=Jakarta")
        self.assertIn(aid, [a["id"] for a in r.json()["results"]])
        r = self.anon.get(BASE + "activities/?kota=Kota-Tidak-Ada")
        self.assertEqual(r.json()["count"], 0)
        self.assertEqual("Penanaman pohon" in [c["name"] for c in self.anon.get(BASE + "categories/").json()], True)
        self.assertTrue(vol.put(BASE + f"bookmarks/{aid}/").json()["is_archived"])
        self.assertEqual(len(vol.get(BASE + "bookmarks/").json()), 1)
        detail = vol.get(BASE + f"activities/{aid}/").json()
        self.assertTrue(detail["is_archived"])

        # --- Modul 3: relawan daftar, kuota habis, batal
        r = vol.post(BASE + f"volunteer/activities/{aid}/register/", {"motivasi": "pendek"}, format="json")
        self.assertEqual(r.status_code, 400)
        body = {"motivasi": "Saya peduli lingkungan", "kontak_darurat": "+62 811 1111 2222"}
        r = vol.post(BASE + f"volunteer/activities/{aid}/register/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        rid = r.json()["id"]
        self.assertEqual(vol.post(BASE + f"volunteer/activities/{aid}/register/", body, format="json").status_code, 400)
        self.assertEqual(self.anon.get(BASE + f"activities/{aid}/").json()["sisa_kuota"], 0)
        self.assertEqual(org.post(BASE + f"volunteer/activities/{aid}/register/", body, format="json").status_code, 403)

        # --- Modul 4: organizer terima pendaftar
        r = org.patch(BASE + f"organizer/applications/{rid}/", {"status": "ACCEPTED", "pesan": "Sampai jumpa"},
                      format="json")
        self.assertEqual(r.json()["status"], "ACCEPTED")
        self.assertEqual(len(org.get(BASE + f"organizer/activities/{aid}/applications/").json()), 1)
        self.assertEqual(org.patch(BASE + f"organizer/applications/{rid}/", {"status": "COMPLETED"},
                                   format="json").status_code, 400)  # acara belum berlangsung
        self.assertEqual(org.get(BASE + "organizer/summary/").json()["terbit"], 1)

        # relawan ubah info & batalkan
        r = vol.patch(BASE + f"volunteer/registrations/{rid}/", {"motivasi": "Motivasi baru saya"}, format="json")
        self.assertEqual(r.json()["motivasi"], "Motivasi baru saya")
        self.assertEqual(vol.post(BASE + f"volunteer/registrations/{rid}/cancel/", {}, format="json").status_code, 400)
        r = vol.post(BASE + f"volunteer/registrations/{rid}/cancel/", {"alasan_pembatalan": "Ada acara lain"},
                     format="json")
        self.assertEqual(r.json()["status"], "CANCELLED")
        self.assertEqual(vol.get(BASE + "volunteer/registrations/?status=cancelled").json()[0]["id"], rid)

        # riwayat + dampak: majukan acara ke masa lalu
        Kegiatan.objects.filter(pk=aid).update(tanggal_mulai=timezone.now() - timedelta(days=1))
        self.assertEqual(vol.get(BASE + "volunteer/history/").json()["total_kegiatan_diikuti"], 0)
        r = org.put(BASE + f"organizer/activities/{aid}/impact/",
                    {"sampah_terkumpul_kg": "12.5", "pohon_ditanam": 40, "area_dibersihkan_m2": 100,
                     "catatan": "ok"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(org.get(BASE + f"organizer/activities/{aid}/").json()["dampak"]["pohon_ditanam"], 40)

        # --- Modul 5: kategori & laporan
        r = admin.post(BASE + "admin/categories/", {"name": "abc"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = admin.post(BASE + "admin/categories/", {"name": "Bersih sungai"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(admin.delete(BASE + f"admin/categories/{self.category.pk}/").status_code, 400)  # dipakai
        r = vol.post(BASE + "admin/reports/", {"subject": "Spam", "details": "Kegiatan palsu"}, format="json")
        self.assertEqual(r.status_code, 201)
        rep = r.json()["id"]
        self.assertEqual(admin.patch(BASE + f"admin/reports/{rep}/", {"status": "resolved"},
                                     format="json").json()["status"], "resolved")
        self.assertEqual(vol.get(BASE + "admin/reports/").status_code, 403)
        approved = admin.get(BASE + "admin/activities/?status=approved").json()
        self.assertIn(aid, [a["id"] for a in approved if a["source"] == "organizer"])

        # logout mencabut token
        self.assertEqual(vol.post(BASE + "auth/logout/").status_code, 204)
        self.assertEqual(vol.get(BASE + "auth/me/").status_code, 401)


class GoogleLoginTests(TestCase):
    """auth/google/ dengan verifikasi token Google yang dipalsukan."""

    def setUp(self):
        from unittest import mock
        self.anon = APIClient()
        self.env = mock.patch.dict("os.environ", {"GOOGLE_CLIENT_IDS": "web-client"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.claims = {"aud": "web-client", "iss": "https://accounts.google.com",
                       "email": "Sari@Gmail.com", "email_verified": "true", "name": "Sari"}
        patcher = mock.patch("api.views_auth.verify_google_token", side_effect=lambda t: self.claims)
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, token="abc"):
        return self.anon.post(BASE + "auth/google/", {"id_token": token}, format="json")

    def test_email_baru_dibuat_sebagai_relawan(self):
        r = self.post()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["created"])
        self.assertEqual(r.json()["user"]["role"], "volunteer")
        self.assertFalse(User.objects.get(email="sari@gmail.com").has_usable_password())
        # Masuk kedua kali memakai akun yang sama.
        r = self.post()
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["created"])
        self.assertEqual(User.objects.filter(email__iexact="sari@gmail.com").count(), 1)

    def test_email_terdaftar_masuk_ke_akun_lama(self):
        register(self.anon, "sari@gmail.com", "organizer", organization_type="campus")
        r = self.post()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["user"]["role"], "organizer")

    def test_token_untuk_aplikasi_lain_ditolak(self):
        self.claims["aud"] = "aplikasi-lain"
        self.assertEqual(self.post().status_code, 401)

    def test_email_belum_terverifikasi_ditolak(self):
        self.claims["email_verified"] = "false"
        self.assertEqual(self.post().status_code, 401)

    def test_tanpa_konfigurasi_server(self):
        from unittest import mock
        with mock.patch.dict("os.environ", {"GOOGLE_CLIENT_IDS": ""}):
            self.assertEqual(self.post().status_code, 503)
