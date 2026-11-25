"""Testes do motor de provisionamento.

Cobrem apenas a logica pura (orçamento, eleição, excecoes por maquina, parser
do log do Ollama) para rodar em qualquer maquina, sem GPU nem Ollama.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(BASE_DIR / "backend"))

import provisioning as pv  # noqa: E402


def profile(vram: float, ram: float, disk: float = 200.0, confidence: str = "high",
            name: str = "GPU generica") -> dict:
    gpu = {"name": name, "vramGb": vram, "confidence": confidence,
           "backend": "cuda" if vram else "cpu", "source": "teste"}
    return {
        "gpu": gpu,
        "vramBudgetGb": pv.vram_budget(vram) if vram else 0.0,
        "gpuConfidence": confidence if vram else "low",
        "ramGb": ram,
        "diskFreeGb": disk,
        "existingServers": [],
        "ollamaRunning": False,
        "overrideNotes": [],
    }


class TestBudget(unittest.TestCase):
    def test_reserva_mais_em_placas_grandes(self):
        self.assertEqual(pv.vram_budget(4), 3.0)
        self.assertEqual(pv.vram_budget(8), 6.0)
        self.assertEqual(pv.vram_budget(16), 13.0)
        self.assertEqual(pv.vram_budget(24), 21.0)

    def test_sem_vram_nao_tem_orcamento(self):
        self.assertEqual(pv.vram_budget(0), 0.0)

    def test_orcamento_nunca_negativo(self):
        self.assertEqual(pv.vram_budget(0.5), 0.0)


class TestElection(unittest.TestCase):
    def test_8gb_eleva_7b(self):
        choice = pv.elect(profile(8, 16), on_gpu=True)
        self.assertIsNotNone(choice)
        self.assertEqual(choice.tag, "qwen2.5:7b-instruct-q4_K_M")

    def test_24gb_eleva_14b(self):
        choice = pv.elect(profile(24, 32), on_gpu=True)
        self.assertEqual(choice.tag, "qwen2.5:14b-instruct-q4_K_M")

    def test_4gb_fica_no_3b(self):
        choice = pv.elect(profile(4, 8), on_gpu=True)
        self.assertEqual(choice.tag, "qwen2.5:3b-instruct-q4_K_M")

    def test_cpu_ignora_modelo_lento(self):
        # 7B em CPU fica abaixo do minimo: tem que cair para 3B.
        choice = pv.elect(profile(0, 16), on_gpu=False)
        self.assertEqual(choice.tag, "qwen2.5:3b-instruct-q4_K_M")
        self.assertGreaterEqual(choice.cpu_tokens, pv.MIN_TOKENS_PER_SECOND)

    def test_ram_insuficiente_descarta_tudo(self):
        self.assertIsNone(pv.elect(profile(8, 4), on_gpu=True))

    def test_disco_apertado_desce_um_degrau(self):
        # 6 GB livres menos a reserva deixam 4 GB: cabe o 3B, nao o 14B.
        choice = pv.elect(profile(24, 32, disk=6.0), on_gpu=True)
        self.assertIsNotNone(choice)
        self.assertEqual(choice.tag, "qwen2.5:3b-instruct-q4_K_M")

    def test_disco_minimo_sem_espaco_desiste(self):
        self.assertIsNone(pv.elect(profile(24, 32, disk=2.0), on_gpu=True))


class TestRecommend(unittest.TestCase):
    def test_sem_candidato_vira_modo_none(self):
        plan = pv.recommend(profile(8, 4))
        self.assertEqual(plan["engine"], "none")
        self.assertIsNone(plan["model"])

    def test_gpu_nao_confirmada_pede_canario(self):
        plan = pv.recommend(profile(8, 16, confidence="medium", name="AMD Radeon RX 6600"))
        self.assertTrue(plan.get("needsCanary"))
        self.assertTrue(any("não consegui confirmar" in w.lower() for w in plan["warnings"]))

    def test_gpu_confirmada_nao_pede_canario(self):
        plan = pv.recommend(profile(8, 16, name="NVIDIA GeForce RTX 2060 Super"))
        self.assertFalse(plan.get("needsCanary"))

    def test_servidor_existente_nao_instala_nada(self):
        data = profile(8, 16)
        data["existingServers"] = [{"provider": "local-openai",
                                    "baseUrl": "http://127.0.0.1:8080/v1",
                                    "models": ["meu-modelo"], "label": "Servidor local"}]
        plan = pv.recommend(data)
        self.assertEqual(plan["engine"], "existing")
        self.assertEqual(plan["downloadGb"], 0.0)
        self.assertFalse(plan["installOllama"])

    def test_legendas_sempre_presentes(self):
        for ram in (4, 8, 32):
            plan = pv.recommend(profile(0, ram))
            self.assertIn(plan["whisper"]["model"], ("tiny", "base", "small"))


class TestOverrides(unittest.TestCase):
    """Isolado em diretorio temporario.

    Antes estes testes escreviam no arquivo REAL do projeto
    (backend/hardware_overrides.json). Dois problemas: em paralelo varios
    workers disputavam o mesmo arquivo e a suíte ficava intermitente; e uma
    falha no meio do teste podia deixar o arquivo real corrompido.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._real_path = pv.OVERRIDES_PATH
        self.path = self.root / "hardware_overrides.json"
        pv.OVERRIDES_PATH = self.path

    def tearDown(self):
        pv.OVERRIDES_PATH = self._real_path
        self._tmp.cleanup()
        # Recarrega o caminho real: sem isso as regras do teste vazam para
        # os outros testes que rodarem neste mesmo worker.
        pv.load_overrides(force=True)

    def _write(self, rules):
        self.path.write_text(json.dumps({"version": 1, "rules": rules}, ensure_ascii=False),
                             encoding="utf-8")
        pv.load_overrides(force=True)

    def test_teto_de_orcamento(self):
        self._write([{"match": "RTX 2060", "maxBudgetGb": 3.0, "note": "placa conservadora"}])
        data = profile(8, 16, name="NVIDIA GeForce RTX 2060 Super")
        notes = pv.apply_overrides(data)
        self.assertEqual(data["vramBudgetGb"], 3.0)
        self.assertEqual(notes, ["placa conservadora"])

    def test_corrige_sensor_de_vram(self):
        self._write([{"match": "RTX 5060 Ti", "vramGb": 16}])
        data = profile(4, 32, name="NVIDIA GeForce RTX 5060 Ti")
        pv.apply_overrides(data)
        self.assertEqual(data["gpu"]["vramGb"], 16)
        self.assertEqual(data["vramBudgetGb"], 13.0)

    def test_forca_cpu(self):
        self._write([{"match": "Radeon RX 580", "forceBackend": "cpu"}])
        data = profile(8, 16, name="AMD Radeon RX 580")
        pv.apply_overrides(data)
        self.assertEqual(data["vramBudgetGb"], 0.0)
        self.assertEqual(data["gpuConfidence"], "low")

    def test_desliga_ia_local(self):
        self._write([{"match": "Intel.*UHD", "disableLocal": True}])
        data = profile(8, 16, name="Intel(R) UHD Graphics 750")
        pv.apply_overrides(data)
        plan = pv.recommend(data)
        self.assertEqual(plan["engine"], "none")

    def test_regra_que_nao_casa_e_ignorada(self):
        self._write([{"match": "Quadro", "maxBudgetGb": 1.0}])
        data = profile(8, 16, name="NVIDIA GeForce RTX 2060 Super")
        pv.apply_overrides(data)
        self.assertEqual(data["vramBudgetGb"], 6.0)


class TestOllamaLogParser(unittest.TestCase):
    def setUp(self):
        # Mesma historia do TestOverrides: o log real fica em dados/, e
        # escrever nele durante o teste e disputa garantida em paralelo.
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._real_path = pv.SERVE_LOG
        self.path = self.root / "ollama-serve.log"
        pv.SERVE_LOG = self.path

    def tearDown(self):
        pv.SERVE_LOG = self._real_path
        self._tmp.cleanup()

    def test_le_vram_do_log(self):
        self.path.write_text(
            'level=INFO msg="inference compute" name="NVIDIA GeForce RTX 5060 Ti" '
            'total="15.9 GiB" available="15.0 GiB"',
            encoding="utf-8",
        )
        memory = pv.read_ollama_gpu_memory()
        self.assertEqual(memory["totalGb"], 15.9)
        self.assertEqual(memory["availableGb"], 15.0)

    def test_converte_mib(self):
        self.path.write_text('msg="inference compute" total="512 MiB"', encoding="utf-8")
        self.assertEqual(pv.read_ollama_gpu_memory()["totalGb"], 0.5)

    def test_sem_log_devolve_vazio(self):
        # O diretorio temporario comeca vazio: o log simplesmente nao existe.
        self.assertEqual(pv.read_ollama_gpu_memory(), {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
