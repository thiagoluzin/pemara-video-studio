"""Cobre o que a ponte de IA conta para a interface sobre o provedor ativo.

O editor ja exibiu "Ollama sem modelo" com um modelo carregado, porque a
interface perguntava `assistant.ollama` — falso para qualquer provedor local
que nao seja Ollama nem LM Studio. O conserto tem duas metades: o backend
manda o rotulo real do catalogo e a interface decide a prontidao pela lista
de modelos. Estes testes travam a metade do backend.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(BASE_DIR / "backend"))

import ai_bridge  # noqa: E402
from ai_bridge import PemaraEditorSuite, _provider_label  # noqa: E402
from config import AiSettings  # noqa: E402
from providers import CATALOG  # noqa: E402


def _config(mode: str = "local", provider: str = "local-openai",
            model: str = "Gemma-4-26B.i1-IQ3_S.gguf") -> SimpleNamespace:
    """Config completa o bastante para a sonda em segundo plano nao explodir.

    `capabilities()` agenda uma sondagem assincrona quando a lista de modelos
    esta vazia; se a config falsa nao tiver todos os campos de `AiSettings`,
    a thread morre com AttributeError e suja a saida do teste.
    """
    return SimpleNamespace(
        initialized=True,
        ai=AiSettings(
            mode=mode,
            provider=provider,
            base_url="http://127.0.0.1:8080/v1",
            api_key="",
            model=model,
        ),
    )


class TestProviderLabel(unittest.TestCase):
    def test_provedor_local_usa_o_rotulo_do_catalogo(self):
        self.assertEqual(
            _provider_label("local-openai"),
            CATALOG["local-openai"].label,
        )
        self.assertIn("llama.cpp", _provider_label("local-openai"))

    def test_ollama_e_lmstudio_continuam_com_rotulo_proprio(self):
        self.assertEqual(_provider_label("ollama"), CATALOG["ollama"].label)
        self.assertEqual(_provider_label("lmstudio"), CATALOG["lmstudio"].label)

    def test_endpoint_proprio_mostra_o_id_em_vez_de_mentir(self):
        self.assertEqual(_provider_label("meu-servidor"), "meu-servidor")

    def test_rotulo_nunca_volta_vazio(self):
        self.assertEqual(_provider_label(""), "IA local")
        self.assertEqual(_provider_label(None), "IA local")
        self.assertEqual(_provider_label("   "), "IA local")

    def test_rotulo_ignora_caixa_e_espaco(self):
        self.assertEqual(
            _provider_label("  LOCAL-OPENAI  "),
            CATALOG["local-openai"].label,
        )


class TestCapabilitiesDoProvedor(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.suite = PemaraEditorSuite(
            self.root / "editor",
            ffmpeg=shutil.which("ffmpeg") or "ffmpeg",
            ffprobe=shutil.which("ffprobe") or "ffprobe",
        )

    def tearDown(self):
        self.suite.shutdown()
        self.temp_dir.cleanup()

    def _seed_models(self, models, provider="local-openai", mode="local"):
        """Fixa o cache de modelos e a config, sem tocar na rede."""
        config = _config(mode=mode, provider=provider)
        self.suite._ensure_model_context(config)
        with self.suite._model_cache_lock:
            self.suite._model_cache["models"] = list(models)
            self.suite._model_cache["at"] = time.time()
            self.suite._model_cache["refreshing"] = False
        patcher_config = unittest.mock.patch.object(
            ai_bridge, "load_config", return_value=config
        )
        patcher_configured = unittest.mock.patch.object(
            ai_bridge, "is_configured", return_value=True
        )
        # A sondagem em segundo plano nao pode sair na rede de verdade: se o
        # provedor estiver no ar nesta maquina, o teste deixaria de ser
        # hermetico e ficaria lento.
        patcher_provider = unittest.mock.patch.object(
            ai_bridge.PemaraEditorSuite,
            "_provider",
            side_effect=ai_bridge.ProviderError("OFFLINE", "provedor fora do ar"),
        )
        patcher_config.start()
        patcher_configured.start()
        patcher_provider.start()
        self.addCleanup(patcher_config.stop)
        self.addCleanup(patcher_configured.stop)
        self.addCleanup(patcher_provider.stop)

    def test_llamacpp_com_modelo_nao_se_apresenta_como_ollama(self):
        self._seed_models(["C:/ARMS_Models/Gemma-4-26B.i1-IQ3_S.gguf"])
        assistant = self.suite.capabilities()["assistant"]
        # A mentira antiga: `ollama` e falso, e a interface traduzia isso
        # como "sem modelo".
        self.assertFalse(assistant["ollama"])
        self.assertEqual(len(assistant["models"]), 1)
        self.assertEqual(assistant["provider"], "local-openai")
        self.assertEqual(assistant["providerLabel"], CATALOG["local-openai"].label)
        self.assertEqual(assistant["providerKind"], "local")
        self.assertTrue(assistant["configured"])
        self.assertFalse(assistant["disabled"])

    def test_provedor_de_nuvem_tambem_vem_rotulado(self):
        self._seed_models(["llama-3.3-70b-versatile"], provider="groq", mode="cloud")
        assistant = self.suite.capabilities()["assistant"]
        self.assertEqual(assistant["providerLabel"], CATALOG["groq"].label)
        self.assertEqual(assistant["providerKind"], "cloud")
        self.assertFalse(assistant["ollama"])

    def test_modo_none_avisa_que_o_copiloto_esta_desligado(self):
        self._seed_models([], mode="none")
        assistant = self.suite.capabilities()["assistant"]
        self.assertTrue(assistant["disabled"])
        self.assertFalse(assistant["configured"])
        self.assertEqual(assistant["models"], [])
        # O rotulo continua presente: a interface escreve a mensagem certa.
        self.assertEqual(assistant["providerLabel"], CATALOG["local-openai"].label)

    def test_sem_modelo_e_sem_provedor_o_rotulo_nao_mente(self):
        self._seed_models([], provider="meu-servidor")
        assistant = self.suite.capabilities()["assistant"]
        self.assertEqual(assistant["providerLabel"], "meu-servidor")
        self.assertEqual(assistant["models"], [])

    def test_prontidao_da_interface_bate_com_os_modelos(self):
        """A regra que a interface usa: pronto == tem modelo."""
        self._seed_models(["modelo.gguf"])
        assistant = self.suite.capabilities()["assistant"]
        pronto = (
            assistant["configured"]
            and not assistant["disabled"]
            and bool(assistant["models"])
        )
        self.assertTrue(pronto)

    def test_nao_pronto_quando_o_provedor_nao_responde(self):
        self._seed_models([])
        assistant = self.suite.capabilities()["assistant"]
        pronto = (
            assistant["configured"]
            and not assistant["disabled"]
            and bool(assistant["models"])
        )
        self.assertFalse(pronto)
        # Ainda assim a interface sabe de quem esta falando.
        self.assertEqual(assistant["providerLabel"], CATALOG["local-openai"].label)


if __name__ == "__main__":
    unittest.main()
