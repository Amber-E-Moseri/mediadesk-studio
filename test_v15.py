"""Offline regression checks for the upgraded release. No paid calls."""
import os, tempfile, threading, subprocess, json, time
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import engine, deepgram_client as dg
from MediaDesk import App

def make(ff,args,path):
    subprocess.run([ff,'-v','error','-y']+args+[str(path)],check=True)

def main():
    tools=engine.resolve_tools(); ff,fp=tools; cancel=threading.Event()
    with tempfile.TemporaryDirectory() as d:
        root=Path(d); out=root/'out'; source=root/'input.m4a'; second=root/'second.m4a'; third=root/'third.m4a'; tiny=root/'tiny.mp3'; video=root/'video.mp4'
        make(ff,['-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','3','-c:a','aac','-b:a','96k'],source)
        make(ff,['-f','lavfi','-i','sine=frequency=550:sample_rate=44100','-t','3','-c:a','aac','-b:a','96k'],second)
        make(ff,['-f','lavfi','-i','sine=frequency=660:sample_rate=44100','-t','3','-c:a','aac','-b:a','96k'],third)
        make(ff,['-f','lavfi','-i','sine=frequency=440:sample_rate=22050','-t','3','-c:a','libmp3lame','-b:a','16k'],tiny)
        result=engine.process_media(source,out,dict(mode='Audio',format='MP3',bitrate='128',require_smaller=False),tools,cancel)
        assert engine.probe(result['path'],fp)['audio']['codec_name']=='mp3'; print('PASS actual M4A -> MP3 conversion (larger conversion permitted)')
        old=set(out.iterdir())
        try:engine.process_media(tiny,out,dict(mode='Audio',format='MP3',bitrate='320',require_smaller=True),tools,cancel)
        except engine.NotSmaller:pass
        else:raise AssertionError('larger output accepted')
        assert set(out.iterdir())==old; print('PASS larger compression output rejected and temp cleaned')
        make(ff,['-f','lavfi','-i','testsrc2=size=640x360:rate=25','-t','8','-c:v','libx264','-crf','12','-pix_fmt','yuv420p'],video)
        r=engine.process_media(video,out,dict(mode='Video',format='MP4 (H.264)',target_reduction=35,require_smaller=True,resolution='240',speed='fast'),tools,cancel)
        assert r['size']<=r['original']*.65; print('PASS target reduction on actual MP4')
        q=parse_qs(urlsplit(dg.build_query('multi',True,['Loveworld','cell leader'])).query); assert q['keyterm']==['Loveworld','cell leader'] and q['model']==['nova-3'] and q['language']==['multi']
        sample={'metadata':{'request_id':'MOCK'},'results':{'channels':[{'alternatives':[{'transcript':'Hello world.','words':[{'word':'hello','punctuated_word':'Hello','start':0,'end':.3,'confidence':.96,'speaker':0},{'word':'world','punctuated_word':'world.','start':.4,'end':.9,'confidence':.91,'speaker':0}]}]}]}}
        with patch.object(dg,'request',return_value=sample) as request:
            dest,report=dg.transcribe(source,root/'transcripts',root/'ledger',tools,'test-key','multi',True,[],cancel,lambda _:None,3.1)
            assert report['words']==2 and (dest/'raw.json').exists() and (dest/'subtitles.srt').exists()
            try: dg.transcribe(source,root/'transcripts',root/'ledger',tools,'test-key','multi',True,[],cancel,lambda _:None,3.1)
            except FileExistsError:pass
            else:raise AssertionError('duplicate submitted')
            assert request.call_count==1
        with patch.object(dg,'request',side_effect=TimeoutError('simulated timeout')) as request:
            for attempt in range(2):
                try:dg.transcribe(second,root/'transcripts',root/'ledger',tools,'test-key','en',False,[],cancel,lambda _:None,3.1)
                except (TimeoutError,FileExistsError):pass
            assert request.call_count==1
        print('PASS mocked Deepgram exports, persistent duplicate protection and ambiguous-request protection')
        zero=dg.export({'results':{'channels':[{'alternatives':[{'transcript':'','words':[]}]}]}},root/'empty',600); assert zero['flags'] and zero['words']==0; print('PASS zero-word quality flag')
        # Actual Tk queue, real FFmpeg conversion and explicit redo.
        os.environ['LOCALAPPDATA']=str(root/'appdata'); app=App(); app.withdraw(); app.mode.set('Audio'); app.switch_workspace(); app.fmt.set('MP3'); app.out.set(str(root/'gui')); app.bitrate.set('96'); app.add_paths([source]); first=list(app.files.values())[0][1]
        def wait():
            end=time.monotonic()+30
            while app.busy and time.monotonic()<end:app.update();time.sleep(.03)
            assert not app.busy
        app.start(); app.add_paths([second]); wait(); assert first in app.completed and len(app.completed)==1
        app.start(); wait(); assert len(app.completed)==2; assert len(list((root/'gui').glob('*.mp3')))==2
        app.add_paths([third]); app.start(); wait(); assert len(list((root/'gui').glob('*.mp3')))==3 and len(app.completed)==3
        app.tree.selection_set(first); app.redo_selected(); app.start(); wait(); assert len(list((root/'gui').glob('*.mp3')))==4 and len(app.completed)==3
        app.shutdown(); print('PASS GUI: add during run, add after completion, skip completed, explicit redo')
    print('ALL V1.5 TESTS PASSED (NO LIVE API REQUESTS)')
if __name__=='__main__': main()
