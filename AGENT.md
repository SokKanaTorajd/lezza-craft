# AGENT.md — Lezza Craft

Panduan konteks, arsitektur **Layered Modular Monolith**, aturan bisnis, dan standar keamanan proyek **Lezza Craft** (*"tiny craft, sweet moment."* — Situbondo, Jawa Timur) untuk seluruh agen AI.

---

## 1. Ringkasan Proyek & Arsitektur
- **Brand**: **Lezza Craft** — kerajinan tangan kawat bulu (*pipe cleaner*) handmade & **Pop-Up Class** kreatif di Situbondo, Jawa Timur (`@lezza.craf`).
- **Stack**: Python **FastAPI** + **Jinja2 Templates** + **Tailwind CSS (CDN)** + **Alpine.js** + **Lucide Icons** + **SQLAlchemy 2.0** (`psycopg2-binary` untuk Neon PostgreSQL, fallback SQLite `local_dev.db`) + **Vercel Python Serverless** (`api/index.py` & `vercel.json`).
- **Arsitektur**: **Layered Modular Monolith** — lapisan `models/`, `schemas/`, `security/`, `services/`, `routers/`, `utils/`, `templates/public/`, `templates/admin/`, `data/`, `alembic/`, dan `tests/` dipisah per domain agar mudah dirawat dan diuji.
- **Bahasa UI**: Seluruh teks antarmuka, badge status, pesan validasi, dan template pesan WhatsApp wajib memakai **Bahasa Indonesia** yang hangat, persuasif, dan berorientasi pengalaman pelanggan (hindari kalimat kaku).

---

## 2. Manajemen Aset, Gambar & Seeding
- **Git Hygiene**: Folder mentah `photos/`, `products/`, dan fallback upload lokal `static/uploads/` wajib berada di `.gitignore`. Hanya aset web terkompresi di `static/images/{products,classes,brand}/` yang masuk repository.
- **Penyimpanan Upload Gambar Admin (`app/services/storage_service.py`)**:
  - Gambar dari Admin Panel **tidak boleh** disimpan sebagai BLOB di database maupun di filesystem ephemeral Vercel.
  - Database hanya menyimpan **URL gambar** (`image_url` / `cover_image_url`).
  - Di production (Vercel), upload dikirim ke **Vercel Blob** (`BLOB_READ_WRITE_TOKEN`); di lokal jatuh ke `static/uploads/`. Magic bytes (JPEG/PNG/WebP, maks. 3 MB) selalu divalidasi.
- **JSON Seeding (`data/seed/*.json` & `data/content/faq.json`)**:
  - Data starter & demo disimpan modular di `data/seed/catalog.json`, `data/seed/classes.json`, dan `data/seed/commerce.json`.
  - Dikontrol oleh `SEED_DEMO_DATA` (default `true` di dev/test, `false` di `ENV=production`).

---

## 3. Struktur Situs Publik (Multi-Page)
- **`/` (`public/home.html`)**: 1. Hero Section → 2. About Us Preview → 3. Featured Products Preview (maks. 6) → 4. Upcoming Pop-Up Classes Preview (tombol *"Daftar Kelas"* langsung memilih sesi di `/classes`) → 5. Customer Reviews / Testimoni → 6. Collaboration CTA Banner → 7. FAQ Accordion.
- **`/about` (`public/about.html`)**: Latar belakang, *Why* (misi & nilai kerajinan tangan), dan *How* (proses handmade & pengalaman workshop).
- **`/products` (`public/products.html`)**: Katalog lengkap dengan filter kategori, pencarian, status stok/pre-order, tombol WhatsApp CS, serta keranjang persisten.
- **`/classes` (`public/classes.html`)**: Galeri momen (lightbox), daftar jadwal, kebijakan ganti jadwal/refund, dan formulir pendaftaran ala checkout dengan **auto-select** `?session_id=` serta promo khusus kelas.
- **`/collaborate` (`public/collaborate.html`)**: Paket kolaborasi + formulir dengan **Date Picker** (minimal H+3) dan **Dropdown Waktu** (`Pagi 09:00–12:00`, `Siang 13:00–15:00`, `Sore 15:30–18:00`).
- **`/order/{order_code}`, `/kelas/{reg_code}`, `/cek-status`**: Magic tracking link dengan PII masking.

---

## 4. Arsitektur Admin Panel (`/admin`)
- **Branding & Header**: Subtitle sidebar bertuliskan **Admin Panel**; judul header dinamis per menu aktif; **jangan** tampilkan nomor rekening di header setiap halaman.
- **Navigasi Sidebar**:
  - *Utama*: Dashboard (`/admin`), Pesanan Produk (`/admin/orders`), Pop-Up Class (`/admin/classes`), Kolaborasi (`/admin/collaborations`).
  - *Manajemen*: Katalog Produk (`/admin/products`), Promo & Diskon (`/admin/promos`), Data Pelanggan (`/admin/customers`), Ulasan (`/admin/reviews`).
  - *Sistem & Keamanan*: Pengaturan (`/admin/settings`), Log Aktivitas (`/admin/audit-logs`).
- **KPI Kontekstual & Filter Periode**: Setiap menu menampilkan kartu KPI sesuai konteks halamannya. Dashboard & Pesanan memiliki pemilih periode termasuk **Custom Date Range** (`Kustom`).
- **Dual Pagination & Search**: Daftar data menampilkan kontrol pagination di **atas dan bawah** tabel/grid (`templates/admin/_pagination.html`).
- **Pengaturan Terpusat**: Rekening bank (tambah/edit/hapus/pilih 1 aktif) dan Nomor WhatsApp CS (kelola & pilih **1 nomor aktif**) dikelola di `/admin/settings`.
- **Promo Scoped**: Promo mendukung target `GLOBAL`, `PRODUCTS` (multi-select), atau `CLASSES` (multi-select), dengan tab `Aktif`, `Terjadwal`, `Kedaluwarsa / Nonaktif`.
- **Privasi Peserta Kelas**: Hanya menyimpan & menampilkan **Kategori Usia** (`Anak-anak (6–12 tahun)`, `Remaja (13–17 tahun)`, `Dewasa (18+ tahun)`), bukan tanggal lahir/umur eksak.

---

## 5. Guardrail Keamanan OWASP
- **Harga & Diskon Server-Side**: `POST /api/orders`, `POST /api/workshops/register`, dan `POST /api/promos/validate` memakai Pydantic `extra="forbid"` dan selalu menghitung harga/diskon dari DB.
- **Anti-Enumerasi & Masking PII**: Kode `LZC-XXXXXX`, `CLS-XXXXXX`, `CLB-XXXXXX` dibuat dengan `secrets`. Halaman publik menyensor nama & nomor HP.
- **Autentikasi & CSRF**: PIN Admin di-hash **PBKDF2-HMAC-SHA256**, rate limiting login & publik berbasis DB, cookie `HttpOnly` + `SameSite=Lax` + `Secure` (di `ENV=production`), dan seluruh `POST /admin/*` wajib verifikasi CSRF token.
- **Hardening**: `SecurityHeadersMiddleware` aktif; `/docs`, `/redoc`, `/openapi.json` nonaktif saat `ENV=production`; sanitasi formula CSV di `/admin/export-csv`.

---

## 6. Perintah Pengembangan & Pengujian Lokal
```powershell
.\.venv\Scripts\Activate.ps1
uvicorn api.index:app --reload --port 8000
python -m compileall -q api app tests alembic
pytest -v
```
