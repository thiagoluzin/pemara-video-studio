"""One-click caption commits preserve the captured source and replacement targets."""
from .audio_streams import media_source_key
from .common import EditorSuiteError
from .program_audio import signature,asset_signature


def validate_apply(suite,current,snapshot,spec):
    if current['activeSequenceId']!=snapshot['activeSequenceId']:
        raise EditorSuiteError('TRANSCRIPT_SEQUENCE_CHANGED','A sequência ativa mudou durante a transcrição.',409)
    if spec.get('source')=='project':
        if signature(suite,current)!=spec['_programSignature']:
            raise EditorSuiteError('TRANSCRIPT_SEQUENCE_CHANGED','A mixagem mudou durante a transcrição; aplicação recusada.',409)
    else:
        old=suite._asset(snapshot,spec['assetId']);new=suite._asset(current,spec['assetId'])
        if media_source_key(old)!=media_source_key(new) or old.get('audioStream',0)!=new.get('audioStream',0):
            raise EditorSuiteError('TRANSCRIPT_SOURCE_CHANGED','A fonte da transcrição mudou; aplicação recusada.',409)
        if spec.get('_assetSignature') is not None and tuple(spec['_assetSignature'])!=asset_signature(suite,current,spec['assetId']):
            raise EditorSuiteError('TRANSCRIPT_SOURCE_CHANGED','O arquivo de áudio mudou durante a transcrição.',409)
    if not spec.get('replaceExisting'):return set()
    def targets(project):return [c for c in project['clips'] if c.get('generatedBy')=='offline_cpu_asr' and not c.get('compositionGroupIds')]
    before=targets(snapshot);after=targets(current)
    suite._edit_member_tracks(current,after)
    if before!=after:
        raise EditorSuiteError('TRANSCRIPT_CAPTIONS_CHANGED','As legendas existentes foram editadas durante a transcrição e foram preservadas.',409)
    return {c['clipId'] for c in after}
