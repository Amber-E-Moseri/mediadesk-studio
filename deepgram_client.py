"""Explicitly approved prerecorded Deepgram requests. No automatic retries or secrets on disk."""
import hashlib
import http.client
import json
import mimetypes
import os
import ssl
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode
import engine

LIMIT = 2_000_000_000
AUDIO_TYPES = {'.mp3':'audio/mpeg','.m4a':'audio/mp4','.wav':'audio/wav','.flac':'audio/flac','.ogg':'audio/ogg','.opus':'audio/ogg','.aac':'audio/aac'}


def fingerprint(path, cancel):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024), b''):
            if cancel.is_set(): raise engine.Cancelled('Cancelled')
            h.update(chunk)
    return h.hexdigest()


def write_json(path, value):
    path=Path(path)
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')
    os.replace(tmp,path)


def build_query(language, diarize, keyterms):
    args=[('model','nova-3'),('language',language),('smart_format','true'),('punctuate','true'),('utterances','true'),('diarize',str(bool(diarize)).lower()),('multichannel','false')]
    args.extend(('keyterm',term) for term in keyterms)
    return '/v1/listen?'+urlencode(args)


def request(path, key, query, cancel, progress):
    """Stream the body from disk over TLS. A transport error may still be billable."""
    path=Path(path); length=path.stat().st_size
    if length <= 0 or length >= LIMIT: raise ValueError('Audio must be nonempty and below 2 GB per request.')
    conn=http.client.HTTPSConnection('api.deepgram.com',timeout=1200,context=ssl.create_default_context())
    try:
        conn.putrequest('POST',query)
        conn.putheader('Authorization','Token '+key)
        conn.putheader('Content-Type',AUDIO_TYPES.get(path.suffix.lower(),'application/octet-stream'))
        conn.putheader('Content-Length',str(length))
        conn.endheaders()
        sent=0
        with path.open('rb') as f:
            while True:
                if cancel.is_set(): raise engine.Cancelled('Upload stopped; submitted request may still be billed.')
                b=f.read(1024*1024)
                if not b: break
                conn.send(b); sent+=len(b)
                progress(f'Uploading {sent/length:.0%}')
        progress('Deepgram processing (no reliable ETA)')
        response=conn.getresponse()
        body=response.read()
        if response.status != 200:
            raise RuntimeError(f'Deepgram returned HTTP {response.status}; check your console before retrying.')
        return json.loads(body)
    finally:
        conn.close()


def stamp(s, comma=False):
    ms=max(0,round(float(s)*1000)); h,rem=divmod(ms,3600000); m,rem=divmod(rem,60000); sec,ms=divmod(rem,1000)
    return f'{h:02}:{m:02}:{sec:02}{"," if comma else "."}{ms:03}'


def export(data, folder, seconds):
    folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
    write_json(folder/'raw.json',data)
    res=data.get('results',{}); alts=res.get('channels',[{}])[0].get('alternatives',[{}]); a=alts[0] if alts else {}
    words=a.get('words',[]); transcript=a.get('transcript','')
    utterances=res.get('utterances') or []
    if not utterances:
        utterances=[]; chunk=[]
        for w in words:
            if chunk and (len(chunk)>=30 or w.get('speaker')!=chunk[-1].get('speaker')):
                utterances.append(dict(start=chunk[0]['start'],end=chunk[-1]['end'],speaker=chunk[0].get('speaker'),transcript=' '.join(x.get('punctuated_word',x.get('word','')) for x in chunk))); chunk=[]
            chunk.append(w)
        if chunk: utterances.append(dict(start=chunk[0]['start'],end=chunk[-1]['end'],speaker=chunk[0].get('speaker'),transcript=' '.join(x.get('punctuated_word',x.get('word','')) for x in chunk)))
    (folder/'transcript.txt').write_text(transcript,encoding='utf-8')
    lines=[]; srt=[]; vtt=['WEBVTT\n']
    for i,u in enumerate(utterances,1):
        text=u.get('transcript',''); speaker=u.get('speaker'); tag='' if speaker is None else f'Speaker {speaker}: '
        start=u.get('start',0); end=u.get('end',start)
        lines.append(f'[{stamp(start)} – {stamp(end)}] {tag}{text}')
        srt.append(f'{i}\n{stamp(start,True)} --> {stamp(end,True)}\n{tag}{text}\n')
        vtt.append(f'{stamp(start)} --> {stamp(end)}\n{tag}{text}\n')
    (folder/'timestamped.txt').write_text('\n\n'.join(lines),encoding='utf-8')
    (folder/'subtitles.srt').write_text('\n'.join(srt),encoding='utf-8')
    (folder/'subtitles.vtt').write_text('\n'.join(vtt),encoding='utf-8')
    confidences=[float(w['confidence']) for w in words if 'confidence' in w]
    gaps=[]; last=0
    for w in words:
        start=float(w.get('start',last))
        if start-last>=60: gaps.append([round(last,1),round(start,1)])
        last=max(last,float(w.get('end',start)))
    if seconds-last>=60: gaps.append([round(last,1),round(seconds,1)])
    count=len(words) or len(transcript.split())
    flags=[]
    if not count: flags.append('Zero recognized words; investigate, not confirmed silence.')
    elif seconds>120 and count/(seconds/60)<15: flags.append('Unusually low recognized word rate; review audio.')
    if gaps: flags.append('Unrecognized intervals ≥60s; may be silence, music or missed speech.')
    low=sum(c<.75 for c in confidences)
    if low: flags.append(f'{low} words below 0.75 confidence; review recommended.')
    report={'words':count,'mean_confidence':sum(confidences)/len(confidences) if confidences else None,'duration_seconds':seconds,'gaps_seconds':gaps,'flags':flags,'status':'Review recommended' if flags else 'Ready for review (not human verified)'}
    write_json(folder/'quality_report.json',report)
    return report


def transcribe(path, out, ledger, tools, key, language, diarize, keyterms, cancel, progress, approved_seconds):
    path=Path(path); ledger=Path(ledger); out=Path(out)
    progress('Checking duplicate history')
    digest=fingerprint(path,cancel)
    ledger.mkdir(parents=True,exist_ok=True)
    claim=ledger/digest
    if claim.exists():
        raise FileExistsError('Already submitted or reserved for transcription. Check local history and Deepgram billing; no automatic resubmission.')
    info=engine.probe(path,tools[1]); seconds=info['duration']
    if not info['audio'] or seconds<=0: raise ValueError('No readable audio duration.')
    if seconds > approved_seconds+0.1: raise ValueError('Duration changed since approval; re-add file and approve again.')
    with tempfile.TemporaryDirectory(prefix='mediadesk-dg-') as tmp:
        prepared=path
        # Video or unsupported container: prepare first audio track locally, no video encoding.
        if path.suffix.lower() not in AUDIO_TYPES or path.stat().st_size>=LIMIT or info['video']:
            progress('Preparing audio locally')
            aac=info['audio'].get('codec_name')=='aac' and path.stat().st_size<LIMIT
            prepared=Path(tmp)/('audio.m4a' if aac else 'audio.flac')
            cmd=[tools[0],'-v','error','-nostdin','-n','-i',str(path),'-map','0:a:0','-vn','-sn','-dn','-c:a','copy' if aac else 'flac',str(prepared)]
            engine.run_process(cmd,cancel)
            if prepared.stat().st_size>=LIMIT:
                prepared=Path(tmp)/'audio.mp3'
                engine.run_process([tools[0],'-v','error','-nostdin','-n','-i',str(path),'-map','0:a:0','-vn','-ac','1','-c:a','libmp3lame','-b:a','96k',str(prepared)],cancel)
        if prepared.stat().st_size>=LIMIT: raise ValueError('Prepared audio exceeds 2 GB. Split into smaller recordings before transcription.')
        if fingerprint(path,cancel)!=digest: raise ValueError('Source changed during preparation.')
        if cancel.is_set(): raise engine.Cancelled('Cancelled before upload')
        dest=out/(path.stem+'_'+digest[:12]); dest.mkdir(parents=True,exist_ok=True)
        claim.mkdir()  # atomic reservation; blocks another process from submitting same bytes
        receipt={'source':str(path),'output':str(dest),'status':'submitted_or_uncertain','seconds':seconds,'created':time.strftime('%Y-%m-%d %H:%M:%S')}
        write_json(claim/'receipt.json',receipt)
        try:
            data=request(prepared,key,build_query(language,diarize,keyterms),cancel,progress)
            report=export(data,dest,seconds)
            receipt.update(status='response_saved',request_id=data.get('metadata',{}).get('request_id'),report=report)
            write_json(claim/'receipt.json',receipt)
            return dest,report
        except Exception:
            # Reservation deliberately stays after a possibly billable request.
            raise
