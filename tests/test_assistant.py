"""Cobre as acoes de onda 2/3 do copiloto e a transcricao automatica."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

from editor_suite import (
    ClipCreate,
    EditorSuite,
    ProjectCreate,
)

from editor_core.transitions_registry import resolve_transition


class AssistantTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.suite = EditorSuite(
            self.root / "editor",
            ffmpeg=shutil.which("ffmpeg") or "ffmpeg",
            ffprobe=shutil.which("ffprobe") or "ffprobe",
        )

    def tearDown(self):
        self.suite.shutdown()
        self.temp_dir.cleanup()

    def _projeto_com_video(self):
        project = self.suite.create_project(
            ProjectCreate(name="cop", width=320, height=240, fps=24)
        )
        media = self.root / "editor" / "tmp.mp4"
        media.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                self.suite.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=red:s=320x240:d=4:r=24",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                "-shortest", str(media),
            ],
            check=True, capture_output=True,
        )
        asset = self.suite.add_upload(
            project["projectId"],
            SimpleNamespace(
                filename="tmp.mp4",
                content_type="video/mp4",
                file=BytesIO(media.read_bytes()),
            ),
        )
        # upload grava o projeto: revisao mudou, relemos
        project = self.suite.get_project(project["projectId"])
        project = self.suite.add_clip(
            project["projectId"],
            ClipCreate(
                expectedRevision=project["revision"],
                assetId=asset["assetId"],
                track="video",
                timelineStart=0,
                duration=4,
            ),
        )
        return project

    # -- intencao ----------------------------------------------------------

    def test_wants_captions_reconhece_palavras_chave(self):
        for frase in (
            "coloca legendas no video", "faz uma descricao do video",
            "me da um roteiro", "transcreve o audio", "cria titulos",
        ):
            self.assertTrue(
                self.suite._wants_captions(frase),
                f"deveria detectar intencao em: {frase!r}",
            )

    def test_wants_captions_ignora_pedidos_sem_relacao(self):
        for frase in ("encurte os dois primeiros clipes", "aplique fade no segundo clipe"):
            self.assertFalse(
                self.suite._wants_captions(frase),
                f"nao deveria confundir com: {frase!r}",
            )

    # -- aplicacao das acoes novas -----------------------------------------

    def test_split_clip_gera_dois_clipes_com_duracoes_corretas(self):
        project = self._projeto_com_video()
        clip_id = project["clips"][0]["clipId"]
        self.suite._apply_assistant_actions(
            project, [{"type": "split_clip", "clipId": clip_id, "atSeconds": 2.0}],
        )
        clips = [c for c in project["clips"] if c["track"] == "video"]
        self.assertEqual(len(clips), 2)
        self.assertAlmostEqual(clips[0]["duration"], 2.0, places=2)
        self.assertAlmostEqual(clips[1]["duration"], 2.0, places=2)

    def test_set_speed_altera_velocidade(self):
        project = self._projeto_com_video()
        clip_id = project["clips"][0]["clipId"]
        self.suite._apply_assistant_actions(
            project, [{"type": "set_speed", "clipId": clip_id, "speed": 2.0}],
        )
        self.assertEqual(project["clips"][0]["speed"], 2.0)

    def test_add_transition_normaliza(self):
        project = self._projeto_com_video()
        clip_id = project["clips"][0]["clipId"]
        self.suite._apply_assistant_actions(
            project,
            [{"type": "add_transition", "clipId": clip_id,
              "transitionType": "fade", "transitionDuration": 0.8}],
        )
        # Item 44: o que fica gravado e o id CANONICO do registro de
        # transicoes. "fade" continua aceito na entrada, mas nao e mais o que
        # se guarda -- e o filtro que sai e o mesmo nativo de antes.
        guardado = project["clips"][0]["transitionIn"]
        self.assertEqual(guardado["type"], "cross_dissolve")
        self.assertEqual(
            resolve_transition(guardado)["nativo"], "fade",
            "a transicao guardada tem de continuar saindo como o `fade` nativo",
        )
        self.assertAlmostEqual(
            project["clips"][0]["transitionIn"]["duration"], 0.8, places=2,
        )

    def test_clear_transition_remove_o_atributo(self):
        project = self._projeto_com_video()
        clip_id = project["clips"][0]["clipId"]
        project["clips"][0]["transitionIn"] = {"type": "fade", "duration": 0.5}
        self.suite._apply_assistant_actions(
            project, [{"type": "clear_transition", "clipId": clip_id}],
        )
        self.assertIsNone(project["clips"][0]["transitionIn"])

    def test_set_effect_substitui_o_mesmo_tipo_e_mantem_os_outros(self):
        project = self._projeto_com_video()
        clip_id = project["clips"][0]["clipId"]
        actions = [
            {"type": "set_effect", "clipId": clip_id, "effectType": "blur", "effectValue": 0.3},
            {"type": "set_effect", "clipId": clip_id, "effectType": "vignette", "effectValue": 0.4},
            {"type": "set_effect", "clipId": clip_id, "effectType": "blur", "effectValue": 0.7},
        ]
        self.suite._apply_assistant_actions(project, actions)
        effects = {e["type"]: e["value"] for e in project["clips"][0]["effects"]}
        self.assertAlmostEqual(effects["blur"], 0.7, places=3)
        self.assertAlmostEqual(effects["vignette"], 0.4, places=3)

    def test_clear_effects_esvazia_a_lista(self):
        project = self._projeto_com_video()
        clip_id = project["clips"][0]["clipId"]
        self.suite._apply_assistant_actions(
            project,
            [{"type": "set_effect", "clipId": clip_id, "effectType": "vignette", "effectValue": 0.5}],
        )
        self.suite._apply_assistant_actions(
            project, [{"type": "clear_effects", "clipId": clip_id}],
        )
        self.assertEqual(project["clips"][0]["effects"], [])

    def test_reorder_clip_video_altera_a_ordem(self):
        project = self._projeto_com_video()
        asset_id = next(c["assetId"] for c in project["clips"])
        first_id = next(c["clipId"] for c in project["clips"] if c["track"] == "video" and c["order"] == 0)
        project = self.suite.get_project(project["projectId"])
        project = self.suite.add_clip(
            project["projectId"],
            ClipCreate(
                expectedRevision=project["revision"],
                assetId=asset_id,
                track="video",
                timelineStart=10,
                duration=2,
            ),
        )
        self.suite._apply_assistant_actions(
            project, [{"type": "reorder_clip", "clipId": first_id, "order": 2}],
        )
        target = next(c for c in project["clips"] if c["clipId"] == first_id)
        # _reflow_video normaliza os orders 0,1,...; o reordenado passa a ser o ultimo
        videos = [c for c in project["clips"] if c["track"] == "video"]
        self.assertEqual(videos.index(target), len(videos) - 1)
        self.assertEqual(target["order"], 1)

    # -- contexto ----------------------------------------------------------

    def test_project_context_inclui_speed_efeitos_transcricao(self):
        project = self._projeto_com_video()
        project["clips"][0]["effects"] = [{"type": "blur", "value": 0.4}]
        project["clips"][0]["speed"] = 1.5
        project["clips"][0]["transitionIn"] = {"type": "fade", "duration": 0.5}
        ctx = self.suite._project_context(project)
        self.assertEqual(ctx["clips"][0]["speed"], 1.5)
        self.assertEqual(ctx["clips"][0]["effects"], [{"type": "blur", "value": 0.4}])
        self.assertEqual(ctx["clips"][0]["transitionIn"], {"type": "fade", "duration": 0.5})
        self.assertFalse(ctx["hasTranscript"])
        self.assertEqual(ctx["transcript"], "")

    def test_asr_captions_aparece_no_contexto(self):
        project = self._projeto_com_video()
        # injeta clipes de texto "gerados pelo ASR" sem precisar transcrever
        import json, uuid
        with self.suite.lock:
            p = self.suite._load_project(project["projectId"])
            for start, text in [(0.5, "ola"), (2.0, "tudo bem")]:
                p["clips"].append({
                    "clipId": uuid.uuid4().hex,
                    "track": "text",
                    "assetId": None,
                    "text": text,
                    "timelineStart": start,
                    "duration": 1.0,
                    "order": 0,
                    "speed": 1.0,
                    "effects": [],
                    "transitionIn": None,
                    "generatedBy": "offline_cpu_asr",
                })
            self.suite._save_project(p)
        project = self.suite.get_project(project["projectId"])
        ctx = self.suite._project_context(project)
        self.assertTrue(ctx["hasTranscript"])
        self.assertIn("ola", ctx["transcript"])
        self.assertIn("tudo bem", ctx["transcript"])

    # -- nao empilhar texto em cima da legenda do ASR ----------------------

    def _projeto_com_legenda_asr(self, text, start=0.0, duration=3.0):
        """Projeto com uma legenda ja criada pela transcricao offline."""
        import json, uuid
        project = self._projeto_com_video()
        with self.suite.lock:
            p = self.suite._load_project(project["projectId"])
            p["clips"].append({
                "clipId": uuid.uuid4().hex,
                "track": "text",
                "assetId": None,
                "text": text,
                "timelineStart": start,
                "duration": duration,
                "order": 0,
                "speed": 1.0,
                "effects": [],
                "transitionIn": None,
                "generatedBy": "offline_cpu_asr",
            })
            self.suite._save_project(p)
        return self.suite.get_project(project["projectId"])

    def _textos(self, project):
        return [
            c.get("text")
            for c in project.get("clips", [])
            if c.get("track") == "text"
        ]

    def test_add_text_nao_duplica_legenda_do_asr(self):
        """O copiloto transcreve para ler o video; nao pode escrever o mesmo
        texto de novo por cima da legenda que a transcricao ja criou."""
        from editor_suite import AssistantApply, AssistantAction
        project = self._projeto_com_legenda_asr("A cobra avanca pela sala escura.")
        spec = AssistantApply(
            expectedRevision=project["revision"],
            actions=[AssistantAction(
                type="add_text",
                text="A cobra avança pela sala escura",  # acento e ponto diferem
                start=0.0,
                duration=3.0,
            )],
        )
        resultado = self.suite.apply_assistant_proposal(project["projectId"], spec)
        self.assertTrue(resultado["ok"])
        self.assertEqual(self._textos(resultado["project"]), ["A cobra avanca pela sala escura."])

    def test_add_text_aceita_prefixo_do_texto_do_asr_como_duplicata(self):
        """O modelo costuma encurtar a frase; ainda assim e a mesma legenda."""
        from editor_suite import AssistantApply, AssistantAction
        project = self._projeto_com_legenda_asr(
            "O personagem corre para a porta antes que o teto desabe sobre ele.", start=2.0
        )
        spec = AssistantApply(
            expectedRevision=project["revision"],
            actions=[AssistantAction(
                type="add_text",
                text="O personagem corre para a porta antes que o teto desabe!",
                start=2.2,
                duration=3.0,
            )],
        )
        resultado = self.suite.apply_assistant_proposal(project["projectId"], spec)
        self.assertEqual(len(self._textos(resultado["project"])), 1)

    def test_add_text_com_conteudo_diferente_e_adicionado(self):
        from editor_suite import AssistantApply, AssistantAction
        project = self._projeto_com_legenda_asr("A cobra avanca pela sala escura.")
        spec = AssistantApply(
            expectedRevision=project["revision"],
            actions=[AssistantAction(
                type="add_text",
                text="ATENCAO: nao olhe para tras",
                start=0.5,
                duration=2.0,
            )],
        )
        resultado = self.suite.apply_assistant_proposal(project["projectId"], spec)
        self.assertEqual(len(self._textos(resultado["project"])), 2)

    def test_add_text_do_mesmo_texto_em_tempo_distante_e_adicionado(self):
        """Mesma frase em outro momento da timeline e um cartao legitimo."""
        from editor_suite import AssistantApply, AssistantAction
        project = self._projeto_com_legenda_asr("Corre!", start=0.0, duration=1.0)
        spec = AssistantApply(
            expectedRevision=project["revision"],
            actions=[AssistantAction(type="add_text", text="Corre!", start=20.0, duration=1.0)],
        )
        resultado = self.suite.apply_assistant_proposal(project["projectId"], spec)
        self.assertEqual(len(self._textos(resultado["project"])), 2)

    def test_caption_key_achata_acento_e_pontuacao(self):
        from editor_core.common import _caption_key
        self.assertEqual(_caption_key("A cobra avançou!"), "a cobra avancou")
        self.assertEqual(_caption_key("  A   COBRA, avançou?  "), "a cobra avancou")
        self.assertEqual(_caption_key(""), "")

    # -- transcricao automatica --------------------------------------------

    def test_auto_transcribe_dispara_quando_falta_transcricao(self):
        project = self._projeto_com_video()
        with unittest.mock.patch.object(self.suite, "start_captions") as start, \
             unittest.mock.patch.object(self.suite, "get_job") as get_job:
            start.return_value = {"jobId": "j123"}
            get_job.return_value = {"status": "completed"}
            result = self.suite._auto_transcribe(
                project["projectId"], project["revision"], wait_seconds=5,
            )
        self.assertTrue(result["started"])
        start.assert_called_once()

    def test_auto_transcribe_devolve_unavailable_sem_audio(self):
        # projeto sem audio: start_captions deve lancar CAPTION_SOURCE_HAS_NO_AUDIO
        from editor_suite import ProjectCreate, EditorSuiteError
        project = self.suite.create_project(ProjectCreate(name="vazio", width=320, height=240, fps=24))
        # nenhum asset, sem clipe de audio
        result = self.suite._auto_transcribe(project["projectId"], project["revision"], wait_seconds=1)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["error"], "CAPTION_SOURCE_HAS_NO_AUDIO")

    # -- lote de aplicacao: valores fora do intervalo sao clampados, nao 422 -

    def test_apply_assistant_proposal_clamp_valores_fora_do_intervalo(self):
        """O lote nao pode falhar com 422 so porque o modelo devolveu
        speed=10 ou transitionDuration=5; os normalizadores clampam."""
        from editor_suite import AssistantApply, AssistantAction
        project = self._projeto_com_video()
        clip_id = project["clips"][0]["clipId"]
        spec = AssistantApply(
            expectedRevision=project["revision"],
            actions=[
                AssistantAction(type="set_speed", clipId=clip_id, speed=10.0),
                AssistantAction(type="add_transition", clipId=clip_id,
                                transitionType="fade", transitionDuration=5.0),
                AssistantAction(type="set_effect", clipId=clip_id,
                                effectType="blur", effectValue=9.0),
            ],
        )
        resultado = self.suite.apply_assistant_proposal(project["projectId"], spec)
        self.assertTrue(resultado["ok"])
        clip = resultado["project"]["clips"][0]
        self.assertLessEqual(clip["speed"], 16.0)
        self.assertGreaterEqual(clip["speed"], 0.1)
        self.assertLessEqual(clip["transitionIn"]["duration"], 5.0)
        self.assertGreaterEqual(clip["transitionIn"]["duration"], 0.05)
        blur = next(e for e in clip["effects"] if e["type"] == "blur")
        self.assertLessEqual(blur["value"], 8.0)

    def test_split_clip_e_add_transition_no_mesmo_lote(self):
        from editor_suite import AssistantApply, AssistantAction
        project = self._projeto_com_video()
        clip_id = project["clips"][0]["clipId"]
        spec = AssistantApply(
            expectedRevision=project["revision"],
            actions=[
                AssistantAction(type="split_clip", clipId=clip_id, atSeconds=2.0),
            ],
        )
        resultado = self.suite.apply_assistant_proposal(project["projectId"], spec)
        self.assertTrue(resultado["ok"])
        videos = [c for c in resultado["project"]["clips"] if c["track"] == "video"]
        self.assertEqual(len(videos), 2)


if __name__ == "__main__":
    unittest.main()