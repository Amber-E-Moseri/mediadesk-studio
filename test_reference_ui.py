"""Offline checks for the integrated workspace and its existing settings."""
import os,tempfile
from pathlib import Path
from MediaDesk import App
with tempfile.TemporaryDirectory() as d:
    os.environ['LOCALAPPDATA']=d
    a=App();a.geometry('1100x720');a.update()
    a.strategy.set('Compress · target %');a.update_mode();a.update()
    assert a.rows['target'].winfo_ismapped()
    a.transcription();a.update();t=a.dg_view
    assert t.winfo_ismapped() and not a.media_outer.winfo_ismapped()
    t.key.set('test-placeholder-not-a-real-key');t.lang.set('en');t.terms.set('example');t.recalc()
    assert t.controls[0].cget('show')=='•'
    a.mode.set('Audio');a.switch_workspace();a.update()
    assert a.media_outer.winfo_ismapped() and not t.winfo_ismapped()
    a.transcription();a.update();assert a.dg_view is t and t.key.get()=='test-placeholder-not-a-real-key' and t.lang.get()=='en'
    a.save_settings();assert 'test-placeholder' not in a.settings_path.read_text()
    a.shutdown()
print('PASS embedded transcription navigation, session-only key, target mode, smaller-window UI; no paid requests')
