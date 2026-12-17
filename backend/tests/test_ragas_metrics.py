"""Rumus dan pengurai metrik RAGAS (eval/ragas_metrics.py) serta endpoint /embed yang dipakainya."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

import ragas_metrics as rm  # noqa: E402

import app.rag_service as rag  # noqa: E402


def test_faithfulness_proporsi_pernyataan_didukung():
    assert rm.faithfulness([1, 1, 0, 1]) == 0.75
    assert rm.faithfulness([]) is None


@pytest.mark.parametrize(
    ("verdicts", "expected"),
    [
        ([1, 1, 0, 0], 1.0),  # semua yang berguna di atas
        ([0, 0, 1, 1], (1 / 3 + 2 / 4) / 2),  # yang berguna di bawah
        ([1, 0, 1, 0], (1 + 2 / 3) / 2),
        ([0, 0, 0, 0], 0.0),
        ([0, 1], 0.5),
    ],
)
def test_context_precision_average_precision(verdicts, expected):
    assert rm.context_precision(verdicts) == pytest.approx(expected)


def test_answer_relevancy_rata_rata_cosine_dan_noncommittal():
    q = [1.0, 0.0]
    gen = [[1.0, 0.0], [0.0, 1.0]]
    assert rm.answer_relevancy(q, gen, noncommittal=False) == pytest.approx(0.5)
    assert rm.answer_relevancy(q, gen, noncommittal=True) == 0.0
    assert rm.answer_relevancy(q, [], noncommittal=False) is None
    assert rm.cosine([3.0, 4.0], [3.0, 4.0]) == pytest.approx(1.0)
    assert rm.cosine([0.0, 0.0], [1.0, 0.0]) == 0.0


def test_parse_json_toleran_terhadap_blok_kode_dan_pengantar():
    assert rm.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert rm.parse_json('Berikut hasilnya: {"a": [1, 2]} semoga membantu') == {"a": [1, 2]}
    with pytest.raises(ValueError):
        rm.parse_json("tidak ada json")
    with pytest.raises(ValueError):
        rm.parse_json("[1, 2]")


def test_verdicts_diurutkan_dan_jumlah_harus_cocok():
    data = {"penilaian": [{"no": 2, "verdict": 0}, {"no": 1, "alasan": "ada", "verdict": "1"}]}
    assert rm.verdicts(data, 2) == [1, 0]
    assert rm.verdicts(data, 3) is None  # pernyataan ketiga tidak dinilai: minta ulang, jangan dianggap 0
    assert rm.verdicts({"penilaian": [{"no": 1, "verdict": 2}]}, 1) is None
    assert rm.verdicts({"penilaian": "x"}, 1) is None
    # Tanpa "no": urutan entri dipakai.
    assert rm.verdicts({"penilaian": [{"verdict": 1}, {"verdict": 0}]}, 2) == [1, 0]


def test_prompt_tanpa_nomor_sitasi_dan_konteks_bernomor():
    msgs = rm.statements_prompt("Berapa poin TAK?", "Minimal 60 poin [1]. Berlaku 2026 [2].")
    assert "[1]" not in msgs[1]["content"] and "Minimal 60 poin." in msgs[1]["content"]
    ctx = [{"title": "Pedoman TAK", "page_number": 3, "text": "Minimal 60 poin."}]
    assert "[1] Pedoman TAK (halaman 3)\nMinimal 60 poin." in rm.faithfulness_prompt(["Minimal 60 poin."], ctx)[1]["content"]
    assert rm.mean([0.5, None, 1.0]) == 0.75 and rm.mean([None]) is None


def test_embed_memakai_model_yang_sudah_dimuat(monkeypatch):
    class FakeEmbedder:
        def embed_query(self, text):
            return [float(len(text)), 1.0]

    monkeypatch.setattr(rag, "_state", {"embedder": FakeEmbedder(), "collection": object()})
    out = rag.embed(rag.EmbedRequest(texts=["ab", "abcd"]))
    assert out == {"vectors": [[2.0, 1.0], [4.0, 1.0]]}
    with pytest.raises(ValueError):
        rag.EmbedRequest(texts=[])
