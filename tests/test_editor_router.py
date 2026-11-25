"""A camada HTTP do editor.

Historicamente esses endpoints nao eram testados: os testes chamavam o
`suite` direto e pulavam a rota. Com o decorator `guarded` centralizando a
checagem de origem e o tratamento de erro, da para testar o contrato HTTP
de verdade — e, mais importante, travar por teste que nenhuma rota consiga
esquecer a protecao.

Roda na suíte rapida: nao usa FFmpeg (so cria e le projeto).
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from editor_suite import EditorSuite, create_editor_router

INTERNO = {"x-internal": "1"}


def _router(suite: EditorSuite) -> APIRouter:
    return create_editor_router(
        suite,
        is_internal_request=lambda request: request.headers.get("x-internal") == "1",
        forbidden_response=lambda: JSONResponse(
            status_code=403,
            content={"ok": False, "error": {"code": "FORBIDDEN", "message": "origem"}},
        ),
    )


def _app(suite: EditorSuite) -> FastAPI:
    app = FastAPI()
    app.include_router(_router(suite))
    return app


class RouterGuardTest(unittest.TestCase):
    """A protecao tem de valer para TODA rota, sem excecao esquecida."""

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

    def _rotas(self):
        # No FastAPI atual, app.routes guarda um _IncludedRouter; as rotas
        # individuais (com .endpoint) ficam no proprio APIRouter.
        return [r for r in _router(self.suite).routes if getattr(r, "endpoint", None)]

    def test_toda_rota_esta_protegida(self):
        """O guard e estrutural: rota sem ele e bug de seguranca.

        `guarded` usa functools.wraps, que define __wrapped__. Se alguem
        adicionar endpoint esquecendo o decorator, este teste quebra.
        """
        rotas = self._rotas()
        self.assertTrue(rotas, "nenhuma rota encontrada")
        desprotegidas = [
            getattr(r, "path", "?")
            for r in rotas
            if not hasattr(r.endpoint, "__wrapped__")
        ]
        self.assertEqual(
            desprotegidas,
            [],
            f"rotas sem @guarded (checagem de origem ausente): {desprotegidas}",
        )

    def test_origem_externa_e_barrada(self):
        client = TestClient(_app(self.suite))
        resposta = client.post(
            "/api/editor/projects",
            json={"name": "x", "width": 320, "height": 240, "fps": 24},
        )
        self.assertEqual(resposta.status_code, 403)
        self.assertEqual(resposta.json()["error"]["code"], "FORBIDDEN")

    def test_origem_interna_passa(self):
        client = TestClient(_app(self.suite))
        resposta = client.post(
            "/api/editor/projects",
            json={"name": "x", "width": 320, "height": 240, "fps": 24},
            headers=INTERNO,
        )
        self.assertEqual(resposta.status_code, 201, resposta.text)
        self.assertTrue(resposta.json()["ok"])
        self.assertIn("project", resposta.json())


class RouterGradeTest(unittest.TestCase):
    """Onda 7: a camada global de cor pelo contrato HTTP."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.suite = EditorSuite(
            self.root / "editor",
            ffmpeg=shutil.which("ffmpeg") or "ffmpeg",
            ffprobe=shutil.which("ffprobe") or "ffprobe",
        )
        self.client = TestClient(_app(self.suite))
        created = self.client.post(
            "/api/editor/projects",
            json={"name": "grade", "width": 320, "height": 240, "fps": 24},
            headers=INTERNO,
        )
        self.project = created.json()["project"]
        self.project_id = self.project["projectId"]

    def tearDown(self):
        self.suite.shutdown()
        self.temp_dir.cleanup()

    def test_projeto_novo_abre_com_grade_desligada(self):
        self.assertFalse(self.project["grade"]["enabled"])

    def test_grade_options_devolve_campos_e_presets(self):
        resposta = self.client.get("/api/editor/grade-options", headers=INTERNO)
        self.assertEqual(resposta.status_code, 200, resposta.text)
        corpo = resposta.json()
        self.assertTrue(corpo["fields"])
        self.assertTrue(corpo["presets"])
        for campo in corpo["fields"]:
            self.assertIn("key", campo)
            self.assertIn("min", campo)

    def test_aplica_preset_e_liga_a_camada(self):
        resposta = self.client.put(
            f"/api/editor/projects/{self.project_id}/grade",
            json={"expectedRevision": self.project["revision"], "preset": "cinema"},
            headers=INTERNO,
        )
        self.assertEqual(resposta.status_code, 200, resposta.text)
        grade = resposta.json()["project"]["grade"]
        self.assertTrue(grade["enabled"])
        self.assertEqual(grade["contrast"], 1.22)

    def test_revisao_errada_devolve_409(self):
        resposta = self.client.put(
            f"/api/editor/projects/{self.project_id}/grade",
            json={"expectedRevision": 999, "brightness": 0.2},
            headers=INTERNO,
        )
        self.assertEqual(resposta.status_code, 409)
        self.assertEqual(resposta.json()["error"]["code"], "REVISION_CONFLICT")

    def test_campo_fora_de_faixa_e_rejeitado(self):
        resposta = self.client.put(
            f"/api/editor/projects/{self.project_id}/grade",
            json={"expectedRevision": self.project["revision"], "brightness": 9.0},
            headers=INTERNO,
        )
        self.assertEqual(resposta.status_code, 422)

    def test_grade_volta_normalizada_na_leitura(self):
        aplicado = self.client.put(
            f"/api/editor/projects/{self.project_id}/grade",
            json={"expectedRevision": self.project["revision"], "vignette": 0.5},
            headers=INTERNO,
        ).json()["project"]
        lido = self.client.get(
            f"/api/editor/projects/{self.project_id}", headers=INTERNO
        ).json()["project"]
        self.assertEqual(lido["grade"]["vignette"], aplicado["grade"]["vignette"])
        self.assertEqual(lido["grade"]["ui"]["vignette"], 50.0)


class RouterErrorContractTest(unittest.TestCase):
    """EditorSuiteError vira resposta HTTP com o code certo."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.suite = EditorSuite(
            self.root / "editor",
            ffmpeg=shutil.which("ffmpeg") or "ffmpeg",
            ffprobe=shutil.which("ffprobe") or "ffprobe",
        )
        self.client = TestClient(_app(self.suite))

    def tearDown(self):
        self.suite.shutdown()
        self.temp_dir.cleanup()

    def test_projeto_inexistente_devolve_404_com_code(self):
        resposta = self.client.get(
            "/api/editor/projects/naoexiste123", headers=INTERNO
        )
        self.assertEqual(resposta.status_code, 404)
        corpo = resposta.json()
        self.assertFalse(corpo["ok"])
        # _load_project levanta NOT_FOUND (nao PROJECT_NOT_FOUND).
        self.assertEqual(corpo["error"]["code"], "NOT_FOUND")

    def test_erro_nao_vaza_como_500_generico(self):
        """O contrato e erro tipificado, nunca traceback."""
        resposta = self.client.get(
            "/api/editor/projects/naoexiste123", headers=INTERNO
        )
        self.assertNotEqual(resposta.status_code, 500)
        self.assertIn("code", resposta.json().get("error", {}))


class RouterCaptionImportTest(unittest.TestCase):
    """Item 123: importar legenda (SRT/VTT/ASS/SSA) pelo contrato HTTP."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.suite = EditorSuite(
            self.root / "editor",
            ffmpeg=shutil.which("ffmpeg") or "ffmpeg",
            ffprobe=shutil.which("ffprobe") or "ffprobe",
        )
        self.client = TestClient(_app(self.suite))
        criado = self.client.post(
            "/api/editor/projects",
            json={"name": "cap", "width": 320, "height": 240, "fps": 24},
            headers=INTERNO,
        )
        self.project_id = criado.json()["project"]["projectId"]

    def tearDown(self):
        self.suite.shutdown()
        self.temp_dir.cleanup()

    def test_import_srt_pela_rota(self):
        revision = self.suite.get_project(self.project_id)["revision"]
        resposta = self.client.post(
            f"/api/editor/projects/{self.project_id}/captions/import",
            json={
                "expectedRevision": revision,
                "filename": "fala.srt",
                "content": "1\n00:00:01,000 --> 00:00:02,000\nOla\n",
            },
            headers=INTERNO,
        )
        self.assertEqual(resposta.status_code, 200, resposta.text)
        corpo = resposta.json()
        self.assertTrue(corpo["ok"])
        self.assertEqual(corpo["format"], "srt")
        self.assertEqual(corpo["imported"], 1)

    def test_import_formato_invalido_tipificado(self):
        revision = self.suite.get_project(self.project_id)["revision"]
        resposta = self.client.post(
            f"/api/editor/projects/{self.project_id}/captions/import",
            json={
                "expectedRevision": revision,
                "filename": "x.xyz",
                "content": "nada",
            },
            headers=INTERNO,
        )
        self.assertEqual(resposta.status_code, 422, resposta.text)
        self.assertEqual(
            resposta.json()["error"]["code"], "UNSUPPORTED_CAPTION_FORMAT"
        )

    def test_export_srt_pela_rota(self):
        revision = self.suite.get_project(self.project_id)["revision"]
        self.client.post(
            f"/api/editor/projects/{self.project_id}/captions/import",
            json={
                "expectedRevision": revision,
                "filename": "fala.srt",
                "content": "1\n00:00:01,000 --> 00:00:02,000\nOla\n",
            },
            headers=INTERNO,
        )
        destino = self.root / "saida.srt"
        resposta = self.client.post(
            f"/api/editor/projects/{self.project_id}/captions/export",
            json={"filename": "saida.srt", "destination": str(destino)},
            headers=INTERNO,
        )
        self.assertEqual(resposta.status_code, 200, resposta.text)
        corpo = resposta.json()
        self.assertTrue(corpo["ok"])
        self.assertEqual(corpo["format"], "srt")
        self.assertEqual(corpo["count"], 1)
        self.assertTrue(destino.is_file())
        self.assertIn("Ola", destino.read_text(encoding="utf-8"))


class RouterAutomationTest(unittest.TestCase):
    """Item 381: Automation API sobre as ferramentas do copiloto."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.suite = EditorSuite(
            self.root / "editor",
            ffmpeg=shutil.which("ffmpeg") or "ffmpeg",
            ffprobe=shutil.which("ffprobe") or "ffprobe",
        )
        self.client = TestClient(_app(self.suite))
        criado = self.client.post(
            "/api/editor/projects",
            json={"name": "auto", "width": 320, "height": 240, "fps": 24},
            headers=INTERNO,
        )
        self.project_id = criado.json()["project"]["projectId"]

    def tearDown(self):
        self.suite.shutdown()
        self.temp_dir.cleanup()

    def test_lista_ferramentas(self):
        resposta = self.client.get("/api/editor/automation/tools", headers=INTERNO)
        self.assertEqual(resposta.status_code, 200, resposta.text)
        ferramentas = resposta.json()["tools"]
        self.assertIn("project.rename", ferramentas)
        self.assertIn("render.export_frame", ferramentas)

    def test_chama_uma_ferramenta(self):
        resposta = self.client.post(
            "/api/editor/automation/call",
            json={
                "projectId": self.project_id,
                "tool": "project.rename",
                "args": {"name": "Pela API"},
            },
            headers=INTERNO,
        )
        self.assertEqual(resposta.status_code, 200, resposta.text)
        corpo = resposta.json()
        self.assertTrue(corpo["ok"])
        self.assertEqual(
            self.suite.get_project(self.project_id)["name"], "Pela API"
        )


if __name__ == "__main__":
    unittest.main()
