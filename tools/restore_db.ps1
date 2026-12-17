<#
.SYNOPSIS
  Memulihkan basis data dari file cadangan buatan backup_db.ps1. MENIMPA seluruh data saat ini.

.DESCRIPTION
  Urutan: hentikan backend, worker, dan rag (supaya tidak ada yang menulis) -> salin file ke container ->
  pg_restore --clean -> nyalakan lagi.

  Vektor ChromaDB tidak ada di cadangan. Bila cadangannya lebih lama dari isi ChromaDB (mis. ada dokumen yang
  dihapus/diganti sejak cadangan dibuat), pakai -Reindex: semua dokumen ditandai "pending" lalu di-index ulang
  oleh worker (beberapa menit untuk ratusan dokumen). Selama itu asisten tetap menjawab dari indeks lama.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\restore_db.ps1 -File backups\kms-20261217-020000.dump

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\restore_db.ps1 -File backups\kms-20261217-020000.dump -Reindex -Yes

.EXAMPLE
  # Memeriksa isi cadangan lama tanpa menyentuh data aktif: pulihkan ke database terpisah.
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\restore_db.ps1 -File backups\kms-20261217-020000.dump -Database kms_arsip
#>
param(
  [Parameter(Mandatory = $true)][string]$File,
  [switch]$Reindex,
  [switch]$Yes,
  # Kosong = database aplikasi. Nama lain = database terpisah (dibuat bila belum ada); layanan tidak dihentikan.
  [ValidatePattern('^[a-z_][a-z0-9_]{0,62}$')][string]$Database = ""
)

# Jangan pakai $ErrorActionPreference = "Stop": di PowerShell 5.1 baris stderr dari docker (mis. "Copying ...")
# menjadi galat fatal bila keluaran dialihkan (Task Scheduler + log), padahal perintahnya berhasil.
# Kegagalan perintah native diperiksa lewat $LASTEXITCODE.
function Invoke-Quiet([scriptblock]$Command) {
  & $Command 2>&1 | ForEach-Object { "$_" }
}

$root = Split-Path -Parent $PSScriptRoot
$source = (Resolve-Path -LiteralPath $File -ErrorAction Stop).Path
$inside = "/tmp/pemulihan.dump"
$live = -not $Database
$db = if ($live) { '$POSTGRES_DB' } else { $Database }

if ($live -and -not $Yes) {
  Write-Output "Seluruh data aplikasi akan DIGANTI dengan isi $source."
  $answer = Read-Host "Ketik PULIHKAN untuk melanjutkan"
  if ($answer -cne "PULIHKAN") { Write-Output "Dibatalkan."; exit 1 }
}

Push-Location $root
try {
  if ($live) {
    Invoke-Quiet { docker compose stop backend worker rag }
    if ($LASTEXITCODE -ne 0) { throw "Gagal menghentikan layanan (kode $LASTEXITCODE)." }
  }
  else {
    Invoke-Quiet { docker compose exec -T postgres sh -c "createdb -U `$POSTGRES_USER $Database 2>/dev/null || true" } | Out-Null
  }

  Invoke-Quiet { docker compose cp "$source" "postgres:$inside" }
  if ($LASTEXITCODE -ne 0) { throw "Menyalin file ke container gagal (kode $LASTEXITCODE)." }

  Invoke-Quiet { docker compose exec -T postgres sh -c "pg_restore -U `$POSTGRES_USER -d $db --clean --if-exists --no-owner $inside" }
  if ($LASTEXITCODE -ne 0) { throw "pg_restore gagal (kode $LASTEXITCODE). Periksa pesan di atas; isi database mungkin belum lengkap, ulangi pemulihan." }

  if ($Reindex) {
    # SQL lewat stdin: PowerShell 5.1 merusak argumen yang memuat tanda kutip ganda.
    Invoke-Quiet { "UPDATE documents SET status = 'pending', error_message = NULL;" |
      docker compose exec -T postgres sh -c "psql -v ON_ERROR_STOP=1 -U `$POSTGRES_USER -d $db" }
    if ($LASTEXITCODE -ne 0) { throw "Gagal menandai dokumen untuk di-index ulang (kode $LASTEXITCODE)." }
  }
}
finally {
  Invoke-Quiet { docker compose exec -T postgres rm -f $inside } | Out-Null
  if ($live) { Invoke-Quiet { docker compose start backend worker rag } }
  Pop-Location
}

Write-Output "Pemulihan selesai dari $source ke database $(if ($live) { 'aplikasi' } else { $Database })."
if ($Reindex -and $live) { Write-Output "Semua dokumen sedang di-index ulang oleh worker; pantau di halaman Basis Pengetahuan." }
