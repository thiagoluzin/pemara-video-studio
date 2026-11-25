"""Biblioteca de presets do usuario (itens 45 e 82).

Preset e do USUARIO, nao do projeto. O mesmo look vale para todos os projetos
e existe justamente para sair por arquivo e entrar na maquina de outra pessoa
-- por isso mora em `root/presets`, ao lado de `projects/`, e nao dentro de um
projeto.

Duas decisoes que valem explicacao:

* **Um arquivo ruim nao derruba a biblioteca.** Um preset que nao le mais vira
  uma entrada em `invalidos`, com o motivo. Sumir calado seria pior: o usuario
  veria o preset desaparecer sem saber por que.
* **Preset de fabrica nao pode ser sombreado.** Salvar por cima de um id de
  fabrica trocaria o significado de um preset que o usuario conhece, e um
  arquivo compartilhado com esse id passaria a aplicar outra coisa.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from .common import *  # noqa: F401,F403  (EditorSuiteError, _atomic_json, _now_iso)
from .presets import (
    DECLARADOS,
    PRESETS,
    Preset,
    id_estavel,
    kind_specs,
    preset_from_json,
    preset_specs,
    validate_preset,
)

__all__ = ["PresetsMixin"]

SUFIXO = ".pvs.json"


def _nome_de_arquivo(preset_id: str) -> str:
    """Nome de arquivo estavel para um id qualquer.

    Um preset vindo de fora pode ter id curto (`x`) ou com caractere que nao
    vale em nome de arquivo. O id DENTRO do documento nao muda -- o que muda e
    so o nome do arquivo, e ele e derivado do id, entao importar o mesmo preset
    duas vezes sobrescreve o mesmo arquivo em vez de acumular copias.
    """
    limpo = str(preset_id or "").strip()
    if 8 <= len(limpo) <= 80 and all(c.isalnum() or c in "-_" for c in limpo):
        return limpo + SUFIXO
    return f"u_{id_estavel(limpo)}{SUFIXO}"


class PresetsMixin:
    @property
    def presets_root(self) -> Path:
        caminho = self.root / "presets"
        caminho.mkdir(parents=True, exist_ok=True)
        return caminho

    def _preset_path(self, preset_id: str) -> Path:
        raiz = self.presets_root.resolve()
        caminho = (raiz / _nome_de_arquivo(preset_id)).resolve()
        if caminho.parent != raiz:
            raise EditorSuiteError("INVALID_ID", "Preset invalido.", 400)
        return caminho

    def _preset_do_usuario(self, preset_id: str) -> Optional[Preset]:
        caminho = self._preset_path(preset_id)
        if not caminho.exists():
            return None
        with self.lock:
            dados = _read_json(caminho)
        resultado = validate_preset(dados)
        if not resultado["ok"]:
            raise EditorSuiteError(
                "CORRUPT_STATE",
                f"O preset salvo esta invalido: {resultado['erros'][0]}",
                500,
            )
        return resultado["preset"]

    # ------------------------------------------------------------------
    # leitura
    # ------------------------------------------------------------------

    def list_presets(self) -> Dict[str, Any]:
        """Os de fabrica mais os do usuario, com os tipos para a interface."""
        usuario: List[Preset] = []
        invalidos: List[Dict[str, str]] = []
        for caminho in sorted(self.presets_root.glob(f"*{SUFIXO}")):
            try:
                dados = _read_json(caminho)
            except EditorSuiteError as exc:
                invalidos.append({"arquivo": caminho.name, "motivo": str(exc)})
                continue
            resultado = validate_preset(dados)
            if resultado["ok"]:
                usuario.append(resultado["preset"])
            else:
                invalidos.append({"arquivo": caminho.name, "motivo": resultado["erros"][0]})
        todos = [*DECLARADOS, *usuario]
        return {
            "presets": preset_specs(todos),
            "kinds": kind_specs(),
            "invalidos": invalidos,
        }

    def get_preset(self, preset_id: str) -> Dict[str, Any]:
        """Ficha de um preset, de fabrica ou do usuario."""
        de_fabrica = PRESETS.get(str(preset_id or ""))
        if de_fabrica is not None:
            return {"preset": de_fabrica.para_spec(), "documento": de_fabrica.para_documento()}
        do_usuario = self._preset_do_usuario(preset_id)
        if do_usuario is None:
            raise EditorSuiteError("NOT_FOUND", "Preset nao encontrado.", 404)
        return {"preset": do_usuario.para_spec(), "documento": do_usuario.para_documento()}

    def preset_effect_stack(self, preset_id: str) -> Dict[str, Any]:
        """O preset inteiro -- e o que a ponte precisa para aplicar.

        Devolve o objeto `Preset`, nao um dict: quem aplica e `apply_preset`,
        que confere o tipo. Devolver `campos` solto obrigava a ponte a
        remontar o preset e a chave faltava (KeyError dentro do slot).
        """
        de_fabrica = PRESETS.get(str(preset_id or ""))
        if de_fabrica is not None:
            return {"preset": de_fabrica}
        do_usuario = self._preset_do_usuario(preset_id)
        if do_usuario is None:
            raise EditorSuiteError("NOT_FOUND", "Preset nao encontrado.", 404)
        return {"preset": do_usuario}

    # ------------------------------------------------------------------
    # escrita
    # ------------------------------------------------------------------

    def save_preset(self, preset: Preset) -> Dict[str, Any]:
        if preset.id in PRESETS:
            raise EditorSuiteError(
                "INVALID_ID",
                f"'{preset.label}' usa o id de um preset de fabrica: escolha outro nome.",
                400,
            )
        documento = preset.para_documento()
        documento["salvoEm"] = _now_iso()
        with self.lock:
            _atomic_json(self._preset_path(preset.id), documento)
        return {"preset": preset.para_spec()}

    def delete_preset(self, preset_id: str) -> Dict[str, Any]:
        if str(preset_id or "") in PRESETS:
            raise EditorSuiteError(
                "INVALID_OPERATION",
                "Preset de fabrica nao pode ser apagado.",
                400,
            )
        caminho = self._preset_path(preset_id)
        if not caminho.exists():
            raise EditorSuiteError("NOT_FOUND", "Preset nao encontrado.", 404)
        with self.lock:
            caminho.unlink()
        return {"deleted": str(preset_id)}

    # ------------------------------------------------------------------
    # compartilhar
    # ------------------------------------------------------------------

    def export_preset(self, preset_id: str, destino: str) -> Dict[str, Any]:
        """Escreve o preset num arquivo que outra pessoa pode importar."""
        alvo = Path(str(destino or "")).expanduser()
        if not alvo.name:
            raise EditorSuiteError("INVALID_PATH", "Informe o arquivo de destino.", 400)
        if alvo.suffix.lower() != ".json":
            alvo = alvo.with_suffix(".pvs.json")
        dados = self.get_preset(preset_id)["documento"]
        with self.lock:
            _atomic_json(alvo, dados)
        return {"arquivo": str(alvo), "id": dados["id"], "label": dados["label"]}

    def read_preset_file(self, caminho: str) -> Dict[str, Any]:
        """Le um arquivo de fora SEM guardar. Devolve o preset e o que nao entrou.

        Os `avisos` nao sao decoracao: um preset compartilhado pode citar um
        efeito que esta versao nao tem, e o usuario tem de saber que aplicou
        parte dele -- nao descobrir olhando a tela.
        """
        origem = Path(str(caminho or "")).expanduser()
        if not origem.is_file():
            raise EditorSuiteError("NOT_FOUND", "Arquivo de preset nao encontrado.", 404)
        try:
            texto = origem.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise EditorSuiteError("READ_FAILED", f"Nao foi possivel ler: {exc}", 400) from exc
        resultado = preset_from_json(texto)
        if not resultado["ok"]:
            raise EditorSuiteError("INVALID_PRESET", resultado["erros"][0], 400)
        return {
            "preset": resultado["preset"].para_spec(),
            "documento": resultado["preset"].para_documento(),
            "avisos": resultado["avisos"],
        }

    def import_preset(self, caminho: str) -> Dict[str, Any]:
        """Le E guarda na biblioteca -- e o que "importar" quer dizer.

        Sem guardar, o preset apareceria na tela e sumiria no proximo
        arranque: o pior tipo de defeito, porque parece que funcionou.
        """
        info = self.read_preset_file(caminho)
        resultado = validate_preset(info["documento"])
        if not resultado["ok"]:  # pragma: no cover - read_preset_file ja validou
            raise EditorSuiteError("INVALID_PRESET", resultado["erros"][0], 400)
        salvo = self.save_preset(resultado["preset"])
        return {**info, "preset": salvo["preset"], "guardado": True}
