const STEPS = [
  {
    number: "01",
    title: "Tulis pertanyaan dengan jelas",
    description:
      'Sebut topiknya secara spesifik, misalnya "syarat sidang tugas akhir S1" atau "ketentuan cuti akademik".',
  },
  {
    number: "02",
    title: "Cek sumbernya",
    description:
      "Klik nomor sumber pada jawaban SIAI untuk melihat dokumen resmi dan halaman rujukannya.",
  },
  {
    number: "03",
    title: "Belum puas? Teruskan ke staf",
    description:
      'Gunakan tombol "Hubungi Admin" di bawah jawaban untuk membuka livechat atau tiket.',
  },
];

export default function AskGuide() {
  return (
    <section id="panduan-siai" className="scroll-mt-6 space-y-5 border-t border-zinc-200/80 pt-8">
      <h2 className="text-lg font-bold tracking-tight text-zinc-900 md:text-xl">
        Cara bertanya ke SIAI
      </h2>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
        {STEPS.map((step) => (
          <div key={step.number} className="space-y-2">
            <div className="text-2xl font-light tracking-tight text-zinc-300 tabular-nums">
              {step.number}
            </div>
            <h3 className="text-sm font-semibold text-zinc-900">{step.title}</h3>
            <p className="text-sm leading-relaxed text-zinc-600">{step.description}</p>
          </div>
        ))}
      </div>

      <p className="text-xs leading-relaxed text-zinc-500">
        Catatan privasi: nomor identitas (NIM/NIK), nomor telepon, dan alamat surel otomatis disamarkan sebelum diproses.
      </p>
    </section>
  );
}
