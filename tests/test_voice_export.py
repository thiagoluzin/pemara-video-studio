"""Save real generated WAV bytes without losing an existing file or editing data."""
import wave

import pytest

from editor_suite import EditorSuite, ProjectCreate


@pytest.fixture
def narration(tmp_path):
    suite = EditorSuite(tmp_path / "editor")
    project = suite.create_project(ProjectCreate(name="Salvar narração"))
    pid = project["projectId"]
    folder = suite._project_dir(pid)
    source = folder / "media" / "voice.wav"
    with wave.open(str(source), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(24000)
        stream.writeframes(b"\x01\x02" * 2400)
    asset = {"assetId": "voice-result", "relativePath": "media/voice.wav", "kind": "audio",
             "mediaType": "audio/wav", "source": "tts:omnivoice"}
    with suite.lock:
        raw = suite._load_project(pid)
        raw["assets"].append(asset)
        suite._save_project(raw)
    yield suite, pid, source, tmp_path / "narração com espaços.wav"


def test_saved_wav_is_identical_and_project_is_unchanged(narration):
    suite, pid, source, destination = narration
    before = suite.get_project(pid)
    result = suite.save_voice_audio(pid, "voice-result", str(destination))
    assert destination.read_bytes() == source.read_bytes()
    assert result["bytes"] == source.stat().st_size
    assert result["assetId"] == "voice-result" and result["outputPath"] == str(destination)
    assert suite.get_project(pid) == before
    assert not list(destination.parent.glob(".pvs-voice-*.tmp"))


def test_existing_destination_requires_explicit_replacement(narration):
    suite, pid, source, destination = narration
    destination.write_bytes(b"keep existing")
    with pytest.raises(FileExistsError):
        suite.save_voice_audio(pid, "voice-result", str(destination))
    assert destination.read_bytes() == b"keep existing"
    suite.save_voice_audio(pid, "voice-result", str(destination), overwrite=True)
    assert destination.read_bytes() == source.read_bytes()


@pytest.mark.parametrize("destination", ["", "wrong.mp3", "absent/final.wav"])
def test_invalid_destination_cannot_modify_the_source(narration, destination):
    suite, pid, source, output = narration
    before = source.read_bytes()
    target = str(output.parent / destination) if destination else ""
    with pytest.raises((ValueError, FileNotFoundError)):
        suite.save_voice_audio(pid, "voice-result", target)
    assert source.read_bytes() == before


def test_internal_asset_cannot_be_replaced_even_when_confirmed(narration):
    suite, pid, source, _ = narration
    before = source.read_bytes()
    with pytest.raises(ValueError, match="dados internos"):
        suite.save_voice_audio(pid, "voice-result", str(source), overwrite=True)
    assert source.read_bytes() == before


def test_partial_copy_failure_preserves_existing_file_and_cleans_temporary(narration, monkeypatch):
    from editor_core import voice
    suite, pid, source, destination = narration
    destination.write_bytes(b"original")

    def interrupted(audio, target, **kwargs):
        target.write(audio.read(30))
        raise OSError("Disco indisponível")

    monkeypatch.setattr(voice.shutil, "copyfileobj", interrupted)
    with pytest.raises(OSError, match="Disco"):
        suite.save_voice_audio(pid, "voice-result", str(destination), overwrite=True)
    assert destination.read_bytes() == b"original"
    assert source.is_file() and not list(destination.parent.glob(".pvs-voice-*.tmp"))


def test_competing_file_is_never_silently_replaced(narration, monkeypatch):
    from editor_core import voice
    suite, pid, _, destination = narration
    link = voice.os.link

    def competing_writer(source, target):
        destination.write_bytes(b"competing file")
        return link(source, target)

    monkeypatch.setattr(voice.os, "link", competing_writer)
    with pytest.raises(FileExistsError):
        suite.save_voice_audio(pid, "voice-result", str(destination))
    assert destination.read_bytes() == b"competing file"
    assert not list(destination.parent.glob(".pvs-voice-*.tmp"))


def test_non_generated_asset_is_not_treated_as_narration(narration):
    suite, pid, _, destination = narration
    with suite.lock:
        raw = suite._load_project(pid)
        raw["assets"][0]["source"] = "import"
        suite._save_project(raw)
    with pytest.raises(ValueError, match="gerada"):
        suite.save_voice_audio(pid, "voice-result", str(destination))
    assert not destination.exists()
