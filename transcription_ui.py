"""MediaDesk transcription workspace. API key stays in this process only."""
import math, os, queue, threading, webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import engine, deepgram_client as dg

class Window(ttk.Frame):
    def __init__(self,parent):
        super().__init__(parent.workspace_host); self.parent=parent
        self.jobs={}; self.busy=False; self.cancel=threading.Event(); self.events=queue.Queue(); self.key=tk.StringVar(value=parent.dg_key); self.lang=tk.StringVar(value='multi'); self.diarize=tk.BooleanVar(value=True); self.terms=tk.StringVar(); self.rate=tk.StringVar(value='0.0052'); self.out=tk.StringVar(value=str(Path.home()/'Documents'/'MediaDesk_Transcripts')); self.cost=tk.StringVar(value='$0.00 USD'); self.status=tk.StringVar(value='Add recordings to estimate cost. No requests are automatic.'); self.ledger=parent.settings_path.parent/'deepgram_history'
        f=ttk.Frame(self,padding=(24,16,16,14)); f.pack(fill='both',expand=True); f.columnconfigure(0,weight=1); f.rowconfigure(3,weight=1)
        ttk.Label(f,text='TRANSCRIPTION / DEEPGRAM',style='Muted.TLabel').grid(row=0,column=0,sticky='w'); ttk.Label(f,text='Transcription studio',font=parent.ui_font(23,'bold')).grid(row=1,column=0,sticky='w',pady=(2,8))
        top=ttk.Frame(f); top.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(0,8)); ttk.Button(top,text='+ Add recordings',command=self.add,style='Accent.TButton').pack(side='left'); ttk.Button(top,text='Remove selected',command=self.remove).pack(side='left',padx=6); ttk.Button(top,text='Open history',command=lambda:self.open_path(self.ledger)).pack(side='right'); ttk.Button(top,text='Deepgram pricing',command=lambda:webbrowser.open('https://deepgram.com/pricing')).pack(side='right',padx=5)
        left=ttk.Frame(f,style='Card.TFrame',padding=10); left.grid(row=3,column=0,sticky='nsew',padx=(0,12)); left.columnconfigure(0,weight=1); left.rowconfigure(1,weight=1)
        self.tree=ttk.Treeview(left,columns=('file','duration','state'),show='headings',selectmode='extended'); self.tree.grid(row=1,column=0,sticky='nsew'); scroll=ttk.Scrollbar(left,command=self.tree.yview); scroll.grid(row=1,column=1,sticky='ns'); self.tree.configure(yscrollcommand=scroll.set)
        for c,label,w in [('file','Recording',250),('duration','Minutes',85),('state','Status',180)]: self.tree.heading(c,text=label,anchor='w'); self.tree.column(c,width=w,minwidth=60,stretch=c=='file')
        summary=ttk.Frame(left,style='FlatCard.TFrame',borderwidth=0); summary.grid(row=0,column=0,columnspan=2,sticky='ew',pady=(0,10)); ttk.Label(summary,text='ESTIMATED BATCH COST',style='Field.TLabel').pack(side='left'); ttk.Label(summary,textvariable=self.cost,style='Card.TLabel',font=parent.ui_font(20,'bold')).pack(side='right')
        self.tree.bind('<Double-1>',self.open_result)
        side=ttk.Frame(f,style='Card.TFrame',padding=14,width=330); side.grid(row=3,column=1,sticky='nsew'); side.columnconfigure(0,weight=1)
        ttk.Label(side,text='API & transcription settings',style='Section.TLabel').pack(anchor='w')
        self.controls=[]
        def field(label,var,values=None,secret=False):
            ttk.Label(side,text=label,style='Field.TLabel').pack(anchor='w',pady=(6,2)); w=ttk.Combobox(side,textvariable=var,values=values,state='readonly',width=28) if values else ttk.Entry(side,textvariable=var,show='•' if secret else '',width=30); w.pack(fill='x'); self.controls.append(w); return w
        field('DEEPGRAM API KEY',self.key,secret=True); ttk.Label(side,text='Session only; not saved to disk.',style='CardMuted.TLabel').pack(anchor='w')
        field('NOVA-3 LANGUAGE (multi = multilingual)',self.lang,['multi','en']); c=ttk.Checkbutton(side,text='Speaker diarization',variable=self.diarize,command=self.default_rate); c.pack(anchor='w',pady=(7,0)); self.controls.append(c)
        field('KEYTERMS (comma-separated, optional)',self.terms); field('ESTIMATED TOTAL USD / MINUTE',self.rate); ttk.Label(side,text='Editable estimate, not a billing quote.\nDec 11, 2026 batch PAYG defaults.\nVerify rates before approval.',style='CardMuted.TLabel',justify='left').pack(anchor='w',pady=(3,6))
        tk.Label(side,text='Audio is sent to Deepgram only after approval.',bg='#edf8f2',fg='#31594e',font=parent.ui_font(9),wraplength=280,justify='left',padx=10,pady=9).pack(fill='x',pady=(6,0))
        dest=ttk.Frame(f,style='Card.TFrame',padding=7); dest.grid(row=4,column=0,columnspan=2,sticky='ew',pady=10); ttk.Label(dest,text='Output folder',style='Card.TLabel').pack(side='left'); self.dest=ttk.Entry(dest,textvariable=self.out); self.dest.pack(side='left',fill='x',expand=True,padx=8); ttk.Button(dest,text='Browse',command=self.browse).pack(side='left'); ttk.Button(dest,text='Open',command=lambda:self.open_path(Path(self.out.get()))).pack(side='left',padx=5); self.controls.append(self.dest)
        bottom=ttk.Frame(f,style='Card.TFrame',padding=8); bottom.grid(row=5,column=0,columnspan=2,sticky='ew'); ttk.Label(bottom,textvariable=self.status,wraplength=450,style='CardMuted.TLabel').pack(side='left',fill='x',expand=True); self.stopbtn=ttk.Button(bottom,text='Stop batch',command=self.stop,state='disabled'); self.stopbtn.pack(side='right',padx=5); self.go=ttk.Button(bottom,text='Review cost & transcribe',style='Accent.TButton',command=self.start); self.go.pack(side='right')
        self.lang.trace_add('write',lambda *_:self.default_rate()); self.terms.trace_add('write',lambda *_:self.default_rate()); self.rate.trace_add('write',lambda *_:self.recalc()); self.after(120,self.drain)
    def default_rate(self):
        self.rate.set(f'{(.0052 if self.lang.get()=="multi" else .0043)+(.0013 if self.terms.get().strip() else 0):.4f}')
    def pending(self): return [(i,j) for i,j in self.jobs.items() if j['state']=='Ready']
    def recalc(self):
        try:
            rate=float(self.rate.get()); assert math.isfinite(rate) and rate>0
            self.cost.set(f'${sum(j["seconds"] for _,j in self.pending())/60*rate:.2f} USD')
        except (ValueError,AssertionError): self.cost.set('Invalid rate')
    def add(self):
        if self.busy: return
        paths=filedialog.askopenfilenames(parent=self,title='Choose recordings');
        if not paths: return
        try: tools=engine.resolve_tools(self.parent.ffpath.get())
        except Exception as e: return messagebox.showerror('FFmpeg',str(e),parent=self)
        errors=[]
        for p in paths:
            path=Path(p).resolve()
            if any(j['path']==path for j in self.jobs.values()): continue
            try:
                info=engine.probe(path,tools[1]); sec=info['duration']; assert sec>0 and info['audio'], 'No readable audio'
                i=self.tree.insert('', 'end',values=(path.name,f'{sec/60:.1f}','Ready')); self.jobs[i]={'path':path,'seconds':sec,'state':'Ready'}
            except Exception as e: errors.append(f'{path.name}: {e}')
        self.recalc()
        if errors: messagebox.showwarning('Skipped recordings','\n'.join(errors),parent=self)
    def remove(self):
        if self.busy:return
        for i in self.tree.selection(): self.jobs.pop(i,None); self.tree.delete(i)
        self.recalc()
    def browse(self):
        if self.busy:return
        d=filedialog.askdirectory(parent=self)
        if d:self.out.set(d)
    def open_path(self,p):
        p=Path(p); p.mkdir(parents=True,exist_ok=True)
        if os.name=='nt':os.startfile(str(p))
        else:webbrowser.open(p.resolve().as_uri())
    def open_result(self,_=None):
        selected=self.tree.selection()
        if selected:
            job=self.jobs[selected[0]]
            if job.get('output'): self.open_path(job['output'])
            elif job.get('error'): messagebox.showinfo('Job details',job['error'],parent=self)
    def start(self):
        if self.busy:return
        jobs=self.pending(); key=self.key.get().strip()
        if not jobs or not key:return messagebox.showinfo('Missing information','Add pending recordings and paste your Deepgram API key.',parent=self)
        try:
            rate=float(self.rate.get()); assert rate>0 and math.isfinite(rate)
            tools=engine.resolve_tools(self.parent.ffpath.get()); out=Path(self.out.get()).expanduser(); out.mkdir(parents=True,exist_ok=True)
        except Exception as e:return messagebox.showerror('Check settings',str(e) or 'Enter a positive estimate rate.',parent=self)
        terms=[t.strip() for t in self.terms.get().split(',') if t.strip()]; language=self.lang.get(); diarize=self.diarize.get(); total=sum(j['seconds'] for _,j in jobs)/60*rate
        if not messagebox.askyesno('Approve paid requests',f'{len(jobs)} pending recording(s)\nEstimated cost: ${total:.2f} USD\nAudio will be sent to Deepgram. Actual charges may differ. No automatic retries. Proceed?',parent=self):return
        self.parent.dg_key=key; self.busy=True; self.cancel.clear(); self.go.configure(state='disabled'); self.stopbtn.configure(state='normal'); self.parent.awake.set(True); self.parent.settingsbtn.configure(state="disabled"); [w.configure(state="disabled") for w in self.parent.modebuttons]
        for w in self.controls:w.configure(state='disabled')
        def worker():
            for i,j in jobs:
                if self.cancel.is_set():break
                try:
                    dest,report=dg.transcribe(j['path'],out,self.ledger,tools,key,language,diarize,terms,self.cancel,lambda s:self.events.put(('progress',i,s)),j['seconds']); self.events.put(('done',i,str(dest),report['status']))
                except FileExistsError:self.events.put(('error',i,'Duplicate / prior submission: skipped'))
                except Exception as e:self.events.put(('error',i,str(e).replace(key,'[redacted]')))
            self.events.put(('finish',))
        threading.Thread(target=worker,daemon=True).start()
    def stop(self):
        self.cancel.set(); self.status.set('Stop requested; any in-flight request may still be billed. Waiting for response.')
    def drain(self):
        try:
            while True:
                typ,*a=self.events.get_nowait()
                if typ=='progress':self.tree.set(a[0],'state',a[1]); self.status.set(a[1])
                elif typ=='done':
                    i,dest,state=a; self.jobs[i].update(state='Done',output=dest); self.tree.set(i,'state',state); self.status.set('Saved '+dest)
                elif typ=='error':
                    i,msg=a; self.jobs[i].update(state='Stopped',error=msg); self.tree.set(i,'state','Skipped / check history'); self.status.set(msg)
                elif typ=='finish':
                    self.busy=False; self.parent.awake.set(False); self.parent.settingsbtn.configure(state="normal"); [w.configure(state="normal") for w in self.parent.modebuttons]; self.go.configure(state='normal'); self.stopbtn.configure(state='disabled')
                    for w in self.controls:w.configure(state='readonly' if isinstance(w,ttk.Combobox) else 'normal')
                    self.status.set('Batch ended. Double-click a saved result to open it. Review skipped jobs in history before retrying.'); self.recalc()
        except queue.Empty:pass
        self.after(120,self.drain)
    def close(self):
        if self.busy:return messagebox.showinfo('Request in progress','Stop the batch and allow any in-flight response to finish. Closing now could lose the response to a paid request.',parent=self)
        self.parent.dg_key=self.key.get().strip(); self.parent.show_media()
