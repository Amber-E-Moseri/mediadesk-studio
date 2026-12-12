"""Regression tests for failure reporting and recovery; synthetic media only."""
import os, tempfile, threading, time
from pathlib import Path
from unittest.mock import patch
import engine
from MediaDesk import App
from test_v15 import make

def main():
    tools=engine.resolve_tools(); ff,fp=tools; cancel=threading.Event()
    with tempfile.TemporaryDirectory() as d:
        root=Path(d); out=root/'out'; out.mkdir()
        mixed=root/'short-audio.mp4'; tiny=root/'low-bitrate.m4a'; source=root/'high-quality.mp4'
        make(ff,['-f','lavfi','-i','testsrc2=size=320x240:rate=15:duration=6','-f','lavfi','-i','sine=frequency=440:duration=2','-c:v','libx264','-preset','ultrafast','-c:a','aac'],mixed)
        r=engine.process_media(mixed,out,dict(mode='Audio',format='MP3',bitrate='96',require_smaller=False),tools,cancel)
        assert 1.9<r['duration']<2.2, r
        print('PASS MP4 with 6s video/2s audio -> MP3; selected audio duration verified')
        make(ff,['-f','lavfi','-i','sine=frequency=440:duration=4','-c:a','aac','-b:a','32k'],tiny)
        with patch.object(engine,'run_process',side_effect=AssertionError('unexpected encoding')):
            try: engine.process_media(tiny,out,dict(mode='Audio',format='MP3',bitrate='320',require_smaller=True),tools,cancel)
            except engine.NotSmaller as e: assert 'preflight' in str(e)
            else: raise AssertionError('impossible MP3 target accepted')
        print('PASS clearly oversized MP3 compression rejected before encoding')
        make(ff,['-f','lavfi','-i','testsrc2=size=640x360:rate=25:duration=5','-c:v','libx264','-crf','10'],source)
        options=dict(mode='Video',format='MP4 (H.264)',resolution='240',quality='Balanced',speed='fast',decode=True,require_smaller=True)
        baseline=engine.process_media(source,out,options,tools,cancel)
        assert baseline['size']<baseline['original']
        # Simulate average-bitrate encoder overshoot, using real valid encoded media.
        original_command=engine.command
        def overshoot(ff,src,tmp,info,opts):
            return original_command(ff,src,tmp,info,{k:v for k,v in opts.items() if k!='target_bytes'})
        with patch.object(engine,'command',side_effect=overshoot):
            r=engine.process_media(source,out,dict(options,target_bytes=baseline['size']//2),tools,cancel)
        assert r['target_missed'] and r['target_bytes']<r['size']<r['original'] and '_target_missed' in r['path'].name
        assert r['path'].exists() and not list(out.glob(engine.TEMP_PREFIX+'*'))
        print('PASS smaller, verified target-miss output retained and explicitly named')
        os.environ['LOCALAPPDATA']=str(root/'settings'); a=App();a.withdraw();a.mode.set('Audio');a.switch_workspace();a.fmt.set('MP3');a.out.set(str(root/'batch'))
        bad=root/'bad.m4a';bad.write_text('not media');a.add_paths([bad,tiny]);a.start()
        def wait():
            end=time.monotonic()+30
            while a.busy and time.monotonic()<end:a.update();time.sleep(.025)
            assert not a.busy
        wait(); assert len(a.completed)==2 and len(a.errors)==1 and len(list((root/'batch').glob('*.mp3')))==1
        assert str(a.errorbtn.cget('state'))=='normal'; a.show_errors();a.update()
        assert any(getattr(w,'title',lambda:None)()=='MediaDesk · Processing report' for w in a.winfo_children() if w.winfo_class()=='Toplevel')
        a.add_paths([mixed]);a.start();wait();assert len(a.errors)==1 and len(list((root/'batch').glob('*.mp3')))==2
        a.shutdown();print('PASS real batch continues after invalid source; report opens and earlier error survives later batch')
    print('ALL V1.7 REGRESSION TESTS PASSED')
if __name__=='__main__':main()
