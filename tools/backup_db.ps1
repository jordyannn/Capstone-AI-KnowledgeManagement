<#
.SYNOPSIS
  Cadangan basis data PostgreSQL (NFR keandalan: cadangan harian), disimpan di folder backups/ proyek.

.DESCRIPTION
  Membuat file pg_dump format custom (terkompresi), lalu menyisakan -Keep file terbaru.
  Dump dibuat di dalam container dan disalin keluar dengan "docker compose cp", tanpa bind mount dan tanpa pipe
  (PowerShell 5.1 merusak data biner yang lewat pipe).

  Yang dicadangkan: seluruh tabel aplikasi (pengguna, dokumen beserta teks per halaman, percakapan, bantuan staf,
  tautan layanan, log audit). Vektor di ChromaDB tidak ikut karena bisa dibangun ulang dari teks dokumen
  (lihat restore_db.ps1 -Reindex).

  File cadangan berisi data pribadi (email, isi percakapan). Folder backups/ sudah di-.gitignore; jangan dibagikan.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\backup_db.ps1

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\backup_db.ps1 -Keep 30 -OutDir D:\cadangan-kms
#>
param(
  [int]$Keep = 14,
  [string]$OutDir = ""
)

# Jangan pakai $ErrorActionPreference = "Stop": di PowerShell 5.1 baris stderr dari docker (mis. "Copying ...")
# menjadi galat fatal bila keluaran dialihkan (Task Scheduler + log), padahal perintahnya berhasil.
# Kegagalan perintah native diperiksa lewat $LASTEXITCODE.
function Invoke-Quiet([scriptblock]$Command) {
  & $Command 2>&1 | ForEach-Object { "$_" }
}

$root = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $root "backups" }
New-Item -ItemType Directory -Force -Path $OutDir -ErrorAction Stop | Out-Null

$name = "kms-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".dump"
$inside = "/tmp/$name"
$target = Join-Path $OutDir $name

Push-Location $root
try {
  # User dan nama database diambil dari environment container, jadi skrip ini tidak perlu membaca .env.
  Invoke-Quiet { docker compose exec -T postgres sh -c "pg_dump -U `$POSTGRES_USER -d `$POSTGRES_DB --format=custom --file=$inside" }
  if ($LASTEXITCODE -ne 0) { throw "pg_dump gagal (kode $LASTEXITCODE). Apakah container postgres berjalan?" }

  Invoke-Quiet { docker compose cp "postgres:$inside" "$target" }
  if ($LASTEXITCODE -ne 0) { throw "Menyalin cadangan dari container gagal (kode $LASTEXITCODE)." }
}
finally {
  Invoke-Quiet { docker compose exec -T postgres rm -f $inside } | Out-Null
  Pop-Location
}

$file = Get-Item -LiteralPath $target -ErrorAction Stop
if ($file.Length -lt 1024) { throw "File cadangan terlalu kecil ($($file.Length) byte). Periksa keluaran di atas." }

# Rotasi: nama file memuat tanggal-jam, jadi urutan nama = urutan waktu.
$old = Get-ChildItem -LiteralPath $OutDir -Filter "kms-*.dump" | Sort-Object Name -Descending | Select-Object -Skip $Keep
foreach ($f in $old) { Remove-Item -LiteralPath $f.FullName -Force -ErrorAction Stop }

$mb = [math]::Round($file.Length / 1MB, 2)
Write-Output "Cadangan dibuat: $($file.FullName) ($mb MB). Disimpan $Keep cadangan terbaru."
