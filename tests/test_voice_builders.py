"""Construtores puros de voz: teste sem gerar um byte de audio.

Eram 410 linhas de `_voice_worker` onde cada motor montava seu comando no
meio da orquestracao — o unico jeito de testar era sintetizar audio de
verdade (lento, e depende de motor instalado). Depois de extrair os
construtores para funcoes puras, o contrato de cada motor fica testavel
em milissegundos, igual ja acontece com render_graph.py.

Roda na suíte rapida (ver tests/conftest.py).
"""

from __future__ import annotations

import unittest
from pathlib import Path

from editor_core.voice import (
    _build_chatterbox_invocation,
    _build_system_tts_invocation,
    _build_voice_normalize_args,
    _chatterbox_cache_env,
    _post_synth_speed,
    _system_tts_rate,
)


class SystemTtsRateTest(unittest.TestCase):
    """O SAPI do Windows so aceita -10..10; o resto e speed 0..2."""

    def test_speed_neutro_e_rate_zero(self):
        self.assertEqual(_system_tts_rate(1.0), 0)

    def test_conversao_conhecida(self):
        self.assertEqual(_system_tts_rate(1.5), 5)
        self.assertEqual(_system_tts_rate(0.5), -5)

    def test_extremos_sao_limitados(self):
        """Acima de 2.0 ou abaixo de 0.0 o SAPI quebraria; tem de clampar."""
        self.assertEqual(_system_tts_rate(9.0), 10)
        self.assertEqual(_system_tts_rate(-5.0), -10)


class PostSynthSpeedTest(unittest.TestCase):
    """Quanto acelerar depois da sintese depende do motor."""

    def test_chatterbox_recebe_o_speed_inteiro(self):
        self.assertAlmostEqual(_post_synth_speed("chatterbox", {"speed": 1.5}), 1.5)

    def test_elevenlabs_desconta_o_que_a_nuvem_ja_aplicou(self):
        spec = {"speed": 1.5, "voiceProvenance": {"providerSpeed": 1.2}}
        self.assertAlmostEqual(_post_synth_speed("elevenlabs_cloud", spec), 1.25)

    def test_outros_motores_nao_levam_speed(self):
        self.assertEqual(_post_synth_speed("system", {"speed": 1.5}), 1.0)

    def test_provider_speed_zero_nao_estoura_divisao(self):
        """Provedor pode devolver 0; antes isso viraria ZeroDivisionError."""
        spec = {"speed": 1.5, "voiceProvenance": {"providerSpeed": 0}}
        self.assertAlmostEqual(_post_synth_speed("elevenlabs_cloud", spec), 1.5)

    def test_sem_speed_usa_neutro(self):
        self.assertEqual(_post_synth_speed("chatterbox", {}), 1.0)


class ChatterboxInvocationTest(unittest.TestCase):
    def _invoke(self, spec, reference=None):
        return _build_chatterbox_invocation(
            python="python-chatterbox",
            worker=Path("/cli/chatterbox_cli.py"),
            text_path=Path("/work/text.txt"),
            raw_output=Path("/work/voice_raw.audio"),
            spec=spec,
            reference=reference,
        )

    def test_comando_traz_entrada_saida_idioma_e_controles(self):
        cmd, _ = self._invoke({"language": "pt"})
        self.assertEqual(cmd[0], "python-chatterbox")
        self.assertEqual(cmd[1], str(Path("/cli/chatterbox_cli.py")))
        self.assertIn("--language", cmd)
        self.assertEqual(cmd[cmd.index("--language") + 1], "pt")
        for flag in (
            "--exaggeration",
            "--cfg-weight",
            "--temperature",
            "--repetition-penalty",
            "--min-p",
            "--top-p",
        ):
            self.assertIn(flag, cmd, f"controle ausente: {flag}")

    def test_idioma_padrao_e_portugues(self):
        cmd, _ = self._invoke({})
        self.assertEqual(cmd[cmd.index("--language") + 1], "pt")

    def test_sem_perfil_de_voz_nao_manda_reference(self):
        cmd, _ = self._invoke({})
        self.assertNotIn("--reference", cmd)

    def test_com_perfil_de_voz_manda_reference(self):
        cmd, _ = self._invoke({}, reference=Path("/vozes/minha.wav"))
        self.assertIn("--reference", cmd)
        self.assertEqual(cmd[cmd.index("--reference") + 1], str(Path("/vozes/minha.wav")))

    def test_caches_de_modelo_ficam_fora_do_projeto(self):
        _, env = self._invoke({})
        self.assertIn("HF_HOME", env)
        self.assertIn("TORCH_HOME", env)
        self.assertTrue(env["HF_HOME"])


class ChatterboxCacheEnvTest(unittest.TestCase):
    def test_nao_mutacao_dicionario_do_chamador(self):
        """Passar os.environ e receber um novo dict: nunca editar o original."""
        original = {"PATH": "/bin", "HOME": "/home/x"}
        env = _chatterbox_cache_env(original, Path("/cache"))
        self.assertNotIn("HF_HOME", original)
        self.assertEqual(env["PATH"], "/bin")


class SystemTtsInvocationTest(unittest.TestCase):
    def test_variaveis_de_ambiente_levam_voz_rate_e_caminhos(self):
        _, env = _build_system_tts_invocation(
            voice="Maria",
            rate=-3,
            text_path=Path("/work/text.txt"),
            raw_output=Path("/work/voice_raw.audio"),
            base_env={"PATH": "/bin"},
        )
        self.assertEqual(env["PEMARA_TTS_VOICE"], "Maria")
        self.assertEqual(env["PEMARA_TTS_RATE"], "-3")
        self.assertEqual(env["PEMARA_TTS_OUTPUT"], str(Path("/work/voice_raw.audio")))
        self.assertEqual(env["PEMARA_TTS_TEXT"], str(Path("/work/text.txt")))
        self.assertEqual(env["PATH"], "/bin")

    def test_comando_e_powershell_com_script_codificado(self):
        cmd, _ = _build_system_tts_invocation(
            voice="Maria",
            rate=0,
            text_path=Path("/t/text.txt"),
            raw_output=Path("/t/out.audio"),
            base_env={},
        )
        self.assertEqual(cmd[0], "powershell")
        self.assertIn("-EncodedCommand", cmd)
        self.assertIn("-NonInteractive", cmd)
        self.assertIn("-WindowStyle", cmd)
        # O script vai codificado: nunca em texto puro na linha de comando.
        self.assertNotIn("Add-Type", " ".join(cmd))


class NormalizeArgsTest(unittest.TestCase):
    def _args(self, post_speed):
        return _build_voice_normalize_args(
            ffmpeg="ffmpeg",
            raw_output=Path("/work/voice_raw.audio"),
            final_output=Path("/work/voice.wav"),
            post_speed=post_speed,
        )

    def test_speed_neutro_nao_aplica_atempo(self):
        self.assertNotIn("-filter:a", self._args(1.0))

    def test_speed_alterado_aplica_atempo(self):
        args = self._args(1.25)
        self.assertIn("-filter:a", args)
        self.assertEqual(args[args.index("-filter:a") + 1], "atempo=1.2500")

    def test_saida_e_wav_estereo_48k(self):
        args = self._args(1.0)
        self.assertEqual(args[0], "ffmpeg")
        self.assertIn("-f", args)
        self.assertEqual(args[args.index("-f") + 1], "wav")
        self.assertEqual(args[args.index("-ar") + 1], "48000")
        self.assertEqual(args[args.index("-ac") + 1], "2")


if __name__ == "__main__":
    unittest.main()
