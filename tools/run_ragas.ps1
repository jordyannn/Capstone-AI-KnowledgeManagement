<#
.SYNOPSIS
  Menjalankan evaluasi RAGAS (backend/eval/run_ragas.py) di dalam container backend, lalu menyalin hasilnya
  ke backend/eval/results/.

.DESCRIPTION
  Semua argumen diteruskan ke run_ragas.py. Hemat kuota: coba dulu dengan --limit 3.
  Satu set lengkap (+-30 soal) memakai +-30-60 panggilan model penjawab (Gemini, kuota harian dipakai bersama
  pengguna) dan +-120 panggilan penilai (Groq). Bila kuota harian penilai habis, jalankan lagi esok hari dengan
  --resume /tmp/eval/results/<berkas>.jsonl (berkas dari backend/eval/results/ ikut tersalin ke container).

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\run_ragas.ps1 --limit 3 --label coba

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\run_ragas.ps1 --label lengkap --resume /tmp/eval/results/20261217-1600-ragas-lengkap.jsonl
#>
param(
  [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest
)

# Jangan pakai $ErrorActionPreference = "Stop": di PowerShell 5.1 baris stderr dari docker (mis. "Copying ...")
# menjadi galat fatal bila keluaran dialihkan (Task Scheduler + log), padahal perintahnya berhasil.
# Kegagalan perintah native diperiksa lewat $LASTEXITCODE.
function Invoke-Quiet([scriptblock]$Command) {
  & $Command 2>&1 | ForEach-Object { "$_" }
}

$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
  # File hasil "docker compose cp" milik root, sedangkan exec berjalan sebagai pengguna aplikasi: hapus sebagai root.
  # Tanpa itu, salinan baru bersarang di /tmp/eval/eval dan yang dijalankan tetap kode lama.
  Invoke-Quiet { docker compose exec -T -u root backend rm -rf /tmp/eval } | Out-Null
  Invoke-Quiet { docker compose cp backend/eval/. backend:/tmp/eval } | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "Gagal menyalin folder eval ke container backend. Apakah stack berjalan?" }

  Invoke-Quiet { docker compose exec -T backend python /tmp/eval/run_ragas.py @Rest }
  $code = $LASTEXITCODE

  New-Item -ItemType Directory -Force -Path backend/eval/results -ErrorAction Stop | Out-Null
  Invoke-Quiet { docker compose cp backend:/tmp/eval-results/. backend/eval/results/ } | Out-Null
  Write-Output "Hasil disalin ke backend/eval/results/ (kode keluar evaluasi: $code)."
}
finally {
  Pop-Location
}
exit $code
