# Lezza Craft — *tiny craft, sweet moment.*

Aplikasi web e-commerce, portofolio kreatif, booking **Pop-Up Class**, dan pengajuan kolaborasi untuk **Lezza Craft** (kerajinan tangan kawat bulu / pipe cleaner handmade — **Situbondo, Jawa Timur**).

Panduan arsitektur lengkap & standar pengembangan tersedia di [AGENT.md](AGENT.md).

## Arsitektur & Stack
- **Arsitektur**: Layered Modular Monolith (`app/models/`, `app/schemas/`, `app/security/`, `app/services/`, `app/routers/`, `app/utils/`, `templates/`, `data/`, `alembic/`, `tests/`)
- **Backend**: Python **FastAPI** + **SQLAlchemy 2.0** (`psycopg2-binary` untuk Neon PostgreSQL, fallback lokal SQLite `local_dev.db`)
- **Frontend**: **Jinja2 Templates** + **Tailwind CSS (CDN)** + **Alpine.js** + **Lucide Icons**
- **Object Storage**: **Vercel Blob** (`BLOB_READ_WRITE_TOKEN`) untuk gambar yang diunggah dari Admin Panel (fallback lokal `static/uploads/`)
- **Deployment**: **Vercel Python Serverless** (`api/index.py` & `vercel.json`) + **Neon PostgreSQL**

## Fitur Utama
1. **Situs Publik Multi-Halaman**:
   - **Beranda (`/`)**: Hero Section, Preview About Us, Produk Unggulan, Preview Pop-Up Class, Testimoni, Banner Kolaborasi, dan FAQ Accordion.
   - **Tentang Kami (`/about`)**: Latar belakang, *Why*, dan *How* di balik Lezza Craft.
   - **Katalog Produk (`/products`)**: Katalog lengkap dengan filter kategori, pencarian, status stok, pesan via WhatsApp CS, serta keranjang belanja persisten (kode promo & pilihan DP 50% / Lunas).
   - **Pop-Up Class (`/classes`)**: Galeri momen (lightbox), jadwal kelas, kebijakan reschedule/refund, dan formulir pendaftaran dengan **auto-select** kelas dari `?session_id=`.
   - **Kolaborasi (`/collaborate`)**: Paket kolaborasi & formulir dengan Date Picker (min. H+3) dan Dropdown Sesi Waktu.
2. **Admin Panel (`/admin`)**:
   - **Dashboard Ringkasan (`/admin`)**: Tingkat kehadiran, *drop rate*, kelas selesai, pesanan selesai vs dibatalkan, tren 14 hari, dan filter periode termasuk **Custom Date Range**.
   - **Manajemen Operasional**: Pesanan Produk, Pop-Up Class (tab urgensi, detail peserta, check-in, pengingat WA, reschedule, refund), Kolaborasi, Katalog Produk (tab & arsip), Promo & Diskon (cakupan Global / Produk / Kelas), Data Pelanggan (beserta profil riwayat transaksi & kelas), Ulasan (tambah manual, edit, moderasi, unggulan), Pengaturan (Rekening Bank, 1 nomor WhatsApp CS aktif, ganti PIN PBKDF2), serta Log Aktivitas Sistem terpisah.

## Menjalankan Secara Lokal
```powershell
.\.venv\Scripts\Activate.ps1
uvicorn api.index:app --reload --port 8000
pytest -v
```
