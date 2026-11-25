"""Painel de Controle de Qualidade (item 351).

Antes de exportar, reune os problemas que o Premiere mostra no QC:

* ``offlineMedia``      -- asset sem arquivo no disco;
* ``missingProxies``    -- proxy referenciado e ausente;
* ``missingFonts``      -- fonte de legenda que nao existe no disco;
* ``blackGaps``         -- buracos na trilha de video (preto);
* ``wrongSequenceSize`` -- midia com dimensao diferente da sequencia;
* ``clippedAudio``      -- ganho acima de 1.0 (risco de estouro);
* ``overexposure``      -- luma media alta (so no modo `deep`, com FFmpeg).

As checagens puras (gaps, tamanho, ganho, fonte) sao testaveis sem FFmpeg. O
`deep` liga a medicao de luma, que abre cada video.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Dict, List

from .common import *  # noqa: F401,F403

__all__ = [
    "QC_CHECKS",
    "timeline_gaps",
    "size_mismatches",
    "hot_gain_clips",
    "missing_fonts",
    "QCMixin",
]

QC_CHECKS = (
    "offlineMedia",
    "missingProxies",
    "missingFonts",
    "blackGaps",
    "wrongSequenceSize",
    "clippedAudio",
    "overexposure",
)

_LUMA = re.compile(r"lavfi\.signalstats\.YAVG=([0-9.]+)")


def _saida_do_clipe(clip: Dict[str, Any]) -> tuple[float, float]:
    inicio = _float(clip.get("timelineStart"), 0.0)
    velocidade = max(0.1, _float(clip.get("speed"), 1.0))
    fim = inicio + _float(clip.get("duration"), 0.0) / velocidade
    return inicio, fim


def timeline_gaps(
    clips: List[Dict[str, Any]],
    duration: float,
    track: str = "video",
    min_gap: float = 0.1,
) -> List[Dict[str, float]]:
    """Intervalos sem nenhum clipe na trilha (preto na sequencia)."""
    intervalos = [
        _saida_do_clipe(clip)
        for clip in clips
        if str(clip.get("track") or "") == track
    ]
    intervalos.sort()
    buracos: List[Dict[str, float]] = []
    cursor = 0.0
    for inicio, fim in intervalos:
        if inicio - cursor > min_gap:
            buracos.append({"start": round(cursor, 3), "end": round(inicio, 3)})
        cursor = max(cursor, fim)
    total = max(cursor, _float(duration, cursor))
    if total - cursor > min_gap:
        buracos.append({"start": round(cursor, 3), "end": round(total, 3)})
    return buracos


def _dimensoes(project: Dict[str, Any]) -> tuple[int, int]:
    """Dimensoes da sequencia (mora em `settings`; cai no topo se preciso)."""
    settings = project.get("settings") if isinstance(project.get("settings"), dict) else {}
    largura = int(_float(settings.get("width", project.get("width")), 0.0))
    altura = int(_float(settings.get("height", project.get("height")), 0.0))
    return largura, altura


def size_mismatches(project: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Clipes de video cuja dimensao difere da sequencia."""
    largura, altura = _dimensoes(project)
    if largura <= 0 or altura <= 0:
        return []
    assets = {
        str(a.get("assetId") or ""): a for a in project.get("assets", [])
    }
    achados: List[Dict[str, Any]] = []
    for clip in project.get("clips", []):
        if str(clip.get("track") or "") not in ("video", "overlay"):
            continue
        asset = assets.get(str(clip.get("assetId") or "")) or {}
        aw = int(_float(asset.get("width"), 0.0))
        ah = int(_float(asset.get("height"), 0.0))
        if aw > 0 and ah > 0 and (aw != largura or ah != altura):
            achados.append(
                {
                    "clipId": str(clip.get("clipId") or ""),
                    "assetId": str(asset.get("assetId") or ""),
                    "assetWidth": aw,
                    "assetHeight": ah,
                    "sequenceWidth": largura,
                    "sequenceHeight": altura,
                }
            )
    return achados


def hot_gain_clips(
    project: Dict[str, Any], threshold: float = 1.0
) -> List[Dict[str, Any]]:
    """Clipes com ganho acima do limiar (risco de clipping no audio)."""
    limite = float(threshold)
    achados = []
    for clip in project.get("clips", []):
        ganho = _float(clip.get("volume"), 1.0)
        if ganho > limite + 1e-9:
            achados.append(
                {
                    "clipId": str(clip.get("clipId") or ""),
                    "volume": round(ganho, 4),
                }
            )
    return achados


def missing_fonts(
    project: Dict[str, Any], exists: Callable[[str], bool]
) -> List[str]:
    """Fontes de legenda referenciadas que nao existem no disco."""
    fontes: set[str] = set()
    estilo_padrao = project.get("captionStyle")
    if isinstance(estilo_padrao, dict) and estilo_padrao.get("font"):
        fontes.add(str(estilo_padrao["font"]))
    for clip in project.get("clips", []):
        estilo = clip.get("captionStyle")
        if isinstance(estilo, dict) and estilo.get("font"):
            fontes.add(str(estilo["font"]))
    faltando = [fonte for fonte in fontes if not exists(fonte)]
    faltando.sort()
    return faltando


class QCMixin:
    def run_quality_check(
        self,
        project_id: str,
        deep: bool = False,
        luma_threshold: float = 200.0,
        luma_seconds: float = 30.0,
    ) -> Dict[str, Any]:
        """Roda as checagens do item 351 e devolve os achados por categoria."""
        project = self._load_project(project_id)
        project_dir = self._project_dir(project_id)
        assets = list(project.get("assets", []))

        offline: List[Dict[str, Any]] = []
        proxies: List[Dict[str, Any]] = []
        for asset in assets:
            rel = str(asset.get("relativePath") or "")
            if not (rel and (project_dir / rel).is_file()):
                offline.append(
                    {
                        "assetId": str(asset.get("assetId") or ""),
                        "name": str(asset.get("name") or ""),
                    }
                )
            proxy_rel = str(asset.get("proxyPath") or "")
            if proxy_rel and not (project_dir / proxy_rel).is_file():
                proxies.append(
                    {
                        "assetId": str(asset.get("assetId") or ""),
                        "proxyPath": proxy_rel,
                    }
                )

        fontes = missing_fonts(project, lambda caminho: Path(caminho).is_file())
        buracos = timeline_gaps(
            project.get("clips", []), _float(project.get("duration"), 0.0)
        )
        tamanhos = size_mismatches(project)
        ganho = hot_gain_clips(project)
        superexpostos = (
            self._overexposed_assets(project_dir, assets, luma_threshold, luma_seconds)
            if deep
            else []
        )

        findings: Dict[str, List[Any]] = {
            "offlineMedia": offline,
            "missingProxies": proxies,
            "missingFonts": fontes,
            "blackGaps": buracos,
            "wrongSequenceSize": tamanhos,
            "clippedAudio": ganho,
            "overexposure": superexpostos,
        }
        counts = {chave: len(findings[chave]) for chave in QC_CHECKS}
        return {
            "projectId": project_id,
            "ok": all(valor == 0 for valor in counts.values()),
            "deep": bool(deep),
            "counts": counts,
            "findings": findings,
        }

    def preflight_export(
        self, project_id: str, deep: bool = False
    ) -> Dict[str, Any]:
        """Item 352: portao antes de exportar -- bloqueia ou avisa."""
        relatorio = self.run_quality_check(project_id, deep=deep)
        project = self._load_project(project_id)
        bloqueios: List[Dict[str, Any]] = []
        if not project.get("clips"):
            bloqueios.append(
                {"code": "NO_CONTENT", "message": "A sequencia esta vazia."}
            )
        for item in relatorio["findings"]["offlineMedia"]:
            bloqueios.append(
                {
                    "code": "OFFLINE_MEDIA",
                    "message": f"Mídia offline: {item.get('name') or item.get('assetId')}",
                }
            )
        for fonte in relatorio["findings"]["missingFonts"]:
            bloqueios.append(
                {"code": "MISSING_FONT", "message": f"Fonte ausente: {fonte}"}
            )
        avisos: List[Dict[str, Any]] = []
        for chave in ("blackGaps", "wrongSequenceSize", "clippedAudio", "overexposure"):
            for item in relatorio["findings"][chave]:
                avisos.append({"code": chave.upper(), "detail": item})
        return {
            "projectId": project_id,
            "ok": not bloqueios,
            "blockers": bloqueios,
            "warnings": avisos,
            "qc": relatorio["counts"],
        }

    def _mean_luma(self, path: Path, seconds: float) -> float:
        """Luma media (YAVG) dos primeiros `seconds` do video, via signalstats."""
        cmd = [
            self.ffmpeg, "-hide_banner", "-loglevel", "info",
            "-t", f"{max(1.0, float(seconds)):.1f}", "-i", str(path),
            "-vf", "signalstats,metadata=print:key=lavfi.signalstats.YAVG",
            "-an", "-f", "null", "-",
        ]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=600,
            )
        except (OSError, subprocess.SubprocessError):
            return -1.0
        valores = [float(m.group(1)) for m in _LUMA.finditer(proc.stderr or "")]
        if not valores:
            return -1.0
        return sum(valores) / len(valores)

    def _overexposed_assets(
        self,
        project_dir: Path,
        assets: List[Dict[str, Any]],
        threshold: float,
        seconds: float,
    ) -> List[Dict[str, Any]]:
        achados: List[Dict[str, Any]] = []
        for asset in assets:
            if str(asset.get("kind") or "") != "video":
                continue
            rel = str(asset.get("relativePath") or "")
            if not rel:
                continue
            caminho = project_dir / rel
            if not caminho.is_file():
                continue
            luma = self._mean_luma(caminho, seconds)
            if luma >= float(threshold):
                achados.append(
                    {
                        "assetId": str(asset.get("assetId") or ""),
                        "name": str(asset.get("name") or ""),
                        "meanLuma": round(luma, 2),
                    }
                )
        return achados
