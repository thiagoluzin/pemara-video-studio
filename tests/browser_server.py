"""Servidor isolado para testes de navegador. Nunca usa dados/modelos do usuario."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


def main():
    import uvicorn
    with tempfile.TemporaryDirectory(prefix="pemara-browser-") as directory:
        root = Path(directory)
        os.environ["PEMARA_EDITOR_DATA"] = str(root / "data")
        os.environ["PEMARA_EDITOR_CONFIG"] = str(root / "config.json")
        (root / "config.json").write_text(json.dumps({"initialized": True, "ai": {
            "mode": "local", "provider": "local-openai", "base_url": "http://127.0.0.1:9/v1", "model": "teste-1"
        }}), encoding="utf-8")
        import server
        from config import AiSettings

        class TestProvider:
            def __init__(self):
                self.settings = AiSettings(mode="local", model="teste-1")

            def list_models(self, **kwargs):
                return ["teste-1", "teste-2"]

            def chat_json(self, messages):
                if "demore" in messages[-1]["content"]:
                    time.sleep(5)
                return {"summary": "Atualizar nome", "reply": f"Proposta do modelo {self.settings.model}.",
                        "actions": [{"type": "rename_project", "name": "Projeto revisado"}]}

        suite = server.suite
        suite._provider = TestProvider
        suite._model_cache.update(models=["teste-1", "teste-2"], at=time.time())
        suite._resolve_offline_whisper_model = lambda: root
        suite._transcribe_cpu = lambda *args, **kwargs: {"language": "pt", "segments": [
            {"start": 0, "end": 1.5, "text": "Esta e uma transcricao sintetica para teste."}
        ]}
        suite._chatterbox_python = lambda: None
        suite._system_voices = lambda: []
        suite._elevenlabs_capabilities = lambda: {"configured": False, "enabled": False}
        original_capabilities = suite.capabilities

        def capabilities():
            result = original_capabilities()
            result["captions"]["offlineCpuAsr"] = True
            return result

        suite.capabilities = capabilities
        server.provisioning.release_vram_for_render = lambda: None
        server.LOG_PATH = root / "server.log"
        runner = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=8034, log_level="warning"))

        @server.app.post("/__test_shutdown")
        def shutdown():
            runner.should_exit = True
            return {"ok": True}

        try:
            runner.run()
        finally:
            suite.shutdown()


if __name__ == "__main__":
    main()
