"""Resize/render regression check; no private media or paid requests."""
import os, tempfile, time, statistics
from pathlib import Path
from MediaDesk import App

def main():
    with tempfile.TemporaryDirectory() as d:
        os.environ['LOCALAPPDATA']=d
        app=App()
        try:
            app.tk.call('tk','scaling',2.0)
            app.update()
            files=[]
            for n in range(30):
                p=Path(d)/(str(n)+'_'+('LONG NAME '*16)+'.mp4')
                p.write_bytes(b'1');files.append(p)
            app.add_paths(files)
            app.strategy.set('Compress · target %');app.update_mode();app.update()
            results=[]
            for w,h in [(1120,760),(1120,850),(1366,768),(1500,860),(1100,720)]*4:
                t=time.monotonic();app.geometry(f'{w}x{h}');app.update()
                results.append(time.monotonic()-t)
            med=statistics.median(results)
            print(f'Redraw median {med*1000:.1f} ms; max {max(results)*1000:.1f} ms',flush=True)
            assert med < .15, 'Large-surface rendering regression (median >=150 ms)'
            assert max(results)<1.0, 'Redraw took >=1 second'
            for mode in ['Audio','Video','Image','ZIP archive','Video']:
                app.mode.set(mode);app.switch_workspace();app.update()
            app.transcription();app.update();assert app.dg_view.winfo_ismapped()
            app.mode.set('Video');app.switch_workspace();app.update();assert app.media_outer.winfo_ismapped()
            print('PASS resize and workspace navigation',flush=True)
        finally: app.shutdown()
if __name__=='__main__': main()
