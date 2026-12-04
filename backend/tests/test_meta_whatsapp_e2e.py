"""End-to-End WhatsApp Integration Test Suite for Milestone 2.

Simulates all 12 BiConnect conversational and operational services
over official Meta WhatsApp Cloud API webhook fixtures:
1. Menu Utama 8 Layanan
2. Katalog 8 Paket Internet Resmi (5 Mbps, 5GB = Rp11.000)
3. Detail Paket & Resolusi Ambiguitas Angka
4. Pembelian Paket Voucher (Simulasi Order)
5. Pembuatan Order
6. Pembayaran Sandbox
7. Penerbitan Voucher Demo Simulasi
8. Cek Kuota & Masa Aktif
9. Informasi Perangkat Terhubung (MAC)
10. Pengajuan Unbind MAC (Simulasi Tiket, Ruijie WRITE Blocked)
11. Riwayat Transaksi & Pembelian Ulang (Repurchase)
12. Menu Bantuan & Admin Command Guardrail (Non-admin Denied)
"""
import hashlib
import hmac
import json
import unittest
import uuid
import httpx

from app.core.config import Settings
from app.api.meta_webhook import process_meta_webhook
from app.domain.packages import PACKAGES


class TestMetaWhatsAppE2E(unittest.TestCase):

    def setUp(self):
        self.app_secret = "test-meta-app-secret-32-chars-long-123"
        self.verify_token = "biconnect-meta-verify-token-secure"
        self.settings = Settings(
            environment="test",
            stop_sale_enabled=False,
            meta_provider_mode="PILOT",
            meta_app_secret=self.app_secret,
            meta_verify_token=self.verify_token,
            meta_phone_number_id="109283746",
            meta_access_token="EAAG_test_token_not_real_secret",
            meta_webhook_test_enabled=True,
        )
        self.dispatched_messages = []
        self.mock_transport = httpx.MockTransport(self._capture_outbound)
        self.test_customer = "628999111222"

    def _capture_outbound(self, request: httpx.Request):
        data = json.loads(request.content.decode("utf-8"))
        self.dispatched_messages.append(data)
        return httpx.Response(200, json={"messages": [{"id": f"wamid.OUT_{len(self.dispatched_messages)}"}]})

    def _send_inbound(self, text: str = "", selected_id: str = ""):
        wamid = f"wamid.IN_{uuid.uuid4().hex[:8]}"
        msg_obj = {
            "from": self.test_customer,
            "id": wamid,
            "timestamp": "1730560000",
        }
        if selected_id:
            msg_obj["type"] = "interactive"
            msg_obj["interactive"] = {
                "type": "button_reply",
                "button_reply": {"id": selected_id, "title": text or selected_id}
            }
        else:
            msg_obj["type"] = "text"
            msg_obj["text"] = {"body": text}

        payload = {
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "field": "messages",
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {"phone_number_id": "109283746"},
                        "messages": [msg_obj]
                    }
                }]
            }]
        }
        raw_body = json.dumps(payload).encode("utf-8")
        sig = "sha256=" + hmac.new(self.app_secret.encode(), raw_body, hashlib.sha256).hexdigest()

        return process_meta_webhook(
            raw_body=raw_body,
            x_hub_signature_256=sig,
            settings=self.settings,
            transport=self.mock_transport,
        )

    def test_complete_12_services_conversation_journey(self):
        # 1. Menu Utama 8 Layanan
        res = self._send_inbound("Halo")
        self.assertEqual(res["status"], "ok")
        out1 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("Menu Utama Layanan WiFi", out1)
        self.assertIn("Beli Voucher WiFi", out1)
        self.assertIn("Cek Kuota & Masa Aktif", out1)
        self.assertIn("Kelola Perangkat", out1)

        # 2. Katalog 8 Paket Internet (Choice 1 opens catalog)
        self._send_inbound("1")
        out2 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("Katalog 8 Paket Internet", out2)
        self.assertIn("Rp11.000", out2)  # 5GB canonical price
        self.assertIn("190 GB / 30 Hari (3 HP)", out2)

        # 3. Detail Paket: Pilihan 5 di dalam katalog harus membuka 50 GB / 14 hari
        self._send_inbound("5")
        out3 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("14HARI_50GB", out3)
        self.assertIn("Rp65.000", out3)
        self.assertIn("50 GB", out3)
        self.assertIn("14 Hari", out3)

        # 4. Pembelian Paket Voucher (Simulasi Order)
        self._send_inbound("Beli")  # Choice 'Beli'
        out4 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("KONFIRMASI PESANAN VOUCHER", out4)
        self.assertIn("ORD-", out4)
        self.assertIn("50 GB / 14 Hari", out4)

        # 5 & 6. Pembuatan Order & Pembayaran Sandbox -> Penerbitan Voucher Demo
        self._send_inbound("BAYAR")
        out5 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("SIMULASI PEMBAYARAN BERHASIL", out5)
        self.assertIn("VC-50GB-", out5)
        self.assertIn("BiConnect Hotspot", out5)

        # 7. Cek Kuota & Masa Aktif (Choice 2 from Menu)
        self._send_inbound("Menu")
        self._send_inbound("2")
        out6 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("CEK KUOTA & MASA AKTIF", out6)
        self.assertIn("VC-50GB-", out6)
        self.assertIn("Sisa Kuota:", out6)

        # 8. Kelola Perangkat (Choice 3 from Menu)
        self._send_inbound("Menu")
        self._send_inbound("3")
        out7 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("KELOLA PERANGKAT", out7)
        self.assertTrue("MAC Terikat:" in out7 or "perangkat (MAC)" in out7)

        # 9. Pengajuan Unbind MAC (Choice 'Unbind' in Kelola Perangkat then 'Ya')
        self._send_inbound("Unbind")
        out8_prompt = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("PERMINTAAN LEPAS MAC", out8_prompt)
        self._send_inbound("Ya")
        out8 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("PERMINTAAN LEPAS MAC", out8)
        self.assertIn("UNB-", out8)

        # 10. Riwayat Transaksi (Choice 4 from Menu)
        self._send_inbound("Menu")
        self._send_inbound("4")
        out9 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("RIWAYAT TRANSAKSI", out9)
        self.assertTrue("ORD-SIM-" in out9 or "ORD-SBX-" in out9, f"Order prefix missing in: {out9}")

        # 11. Pembelian Ulang (Repurchase, Choice 5 from Menu)
        self._send_inbound("Menu")
        self._send_inbound("5")
        out10 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("BELI LAGI / PERPANJANG", out10)

        # 12. Menu Bantuan & Admin Guard (Choice 6 from Menu)
        self._send_inbound("Menu")
        self._send_inbound("6")
        out11 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("BANTUAN & CS BICONNECT", out11)
        self.assertIn("0851-2111-4667", out11)

        # Negative Security Test: Admin command from customer number MUST be denied
        self._send_inbound("RINGKASAN_JARINGAN")
        out12 = self.dispatched_messages[-1]["text"]["body"]
        self.assertIn("AKSES DITOLAK", out12)
        self.assertIn("nomor operator terdaftar", out12)

        # Verify dispatched messages count matches all inbound requests
        self.assertEqual(len(self.dispatched_messages), 18)


if __name__ == "__main__":
    unittest.main()
