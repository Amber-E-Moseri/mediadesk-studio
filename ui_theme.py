"""Small, dependency-free nine-slice surfaces for the MediaDesk reference UI."""
import tkinter as tk

def install_rounding(root, style, bg, card, line, green):
    images=[]
    def rounded(fill, stroke, radius=8, outside=None):
        n=2*radius+5
        p=tk.PhotoImage(master=root,width=n,height=n)
        for y in range(n):
            for x in range(n):
                cx=max(radius,min(n-radius-1,x));cy=max(radius,min(n-radius-1,y))
                d=((x-cx)**2+(y-cy)**2)**.5
                if d>radius and outside is not None: p.put(outside,(x,y))
                if d<=radius:
                    border=(d>radius-1 or x==0 or y==0 or x==n-1 or y==n-1)
                    p.put(stroke if border else fill,(x,y))
        images.append(p);return p
    def element(name,fill,stroke,r=8,states=(),outside=None):
        p=rounded(fill,stroke,r,outside)
        args=[]
        for state,f,b in states:args.append((state,rounded(f,b,r,outside)))
        style.element_create(name,'image',p,*args,border=r+1,padding=0,sticky='nsew')
    element('Studio.Card',card,line,9,outside=bg)
    style.layout('Card.TFrame',[('Studio.Card',{'sticky':'nsew'})])
    style.configure('Card.TFrame',background=card,relief='flat',borderwidth=0)
    style.configure('FlatCard.TFrame',background=card,borderwidth=0,relief='flat')
    def button(sty,name,fill,stroke,fg,hover,disabled,focus=None,outside=card):
        element(name,fill,stroke,6, [('disabled',disabled,stroke),('active',hover,stroke)]+([('focus',fill,focus)] if focus else []),outside=outside)
        style.layout(sty,[(name,{'sticky':'nsew','children':[('Button.padding',{'sticky':'nsew','children':[('Button.label',{'sticky':'nsew'})]})]})])
        style.configure(sty,foreground=fg,background=outside,relief='flat',borderwidth=0)
    button('TButton','Studio.Button',card,line,'#25424a','#edf5f2','#f1f5f4','#399b83')
    button('Accent.TButton','Studio.Accent',green,green,'#ffffff','#248d6d','#a1b2ad','#126c4d')
    element('Studio.Nav','#102027','#102027',7,[('selected','#203f3c','#203f3c'),('active','#1b3535','#1b3535')],outside='#102027')
    style.layout('Nav.Toolbutton',[('Studio.Nav',{'sticky':'nsew','children':[('Toolbutton.padding',{'sticky':'nsew','children':[('Toolbutton.label',{'sticky':'nsew'})]})]})])
    button('Transcribe.TButton','Studio.TransNav','#102027','#102027','#d2dce0','#203f3c','#102027',outside='#102027')
    button('TranscribeActive.TButton','Studio.TransActive','#203f3c','#203f3c','#ffffff','#244a45','#203f3c',outside='#102027')
    style.configure('TranscribeActive.TButton',padding=(12,9),anchor='w',font=root.ui_font(11))
    element('Studio.Entry','#f8fbfa',line,6,[('focus','#ffffff','#2fa581')],outside=card)
    style.layout('TEntry',[('Studio.Entry',{'sticky':'nsew','children':[('Entry.padding',{'sticky':'nsew','children':[('Entry.textarea',{'sticky':'nsew'})]})]})])
    style.configure('TEntry',fieldbackground='#f8fbfa',padding=(8,7))
    # A rounded combobox field with its native arrow and keyboard navigation.
    element('Studio.Combo','#f8fbfa',line,6,[('focus','#ffffff','#2fa581')],outside=card)
    style.layout('TCombobox',[('Studio.Combo',{'sticky':'nsew','children':[('Combobox.downarrow',{'side':'right','sticky':'ns'}),('Combobox.padding',{'sticky':'nsew','children':[('Combobox.textarea',{'sticky':'nsew'})]})]})])
    # Checkboxes use the existing ttk state and command semantics.
    def check_image(on,disabled=False):
        p=tk.PhotoImage(master=root,width=16,height=16)
        fill=('#a4b9b2' if disabled else green) if on else '#ffffff'
        for y in range(16):
            for x in range(16):
                cx=max(3,min(12,x));cy=max(3,min(12,y));d=((x-cx)**2+(y-cy)**2)**.5
                if d<=3:p.put(fill if on or (d<=2 and 0<x<15 and 0<y<15) else line,(x,y))
        if on:
            for x,y in [(4,8),(5,9),(6,10),(7,9),(8,8),(9,7),(10,6),(11,5)]:
                p.put('#ffffff',(x,y));p.put('#ffffff',(x,y+1))
        images.append(p);return p
    style.element_create('Studio.Check','image',check_image(False),('selected disabled',check_image(True,True)),('selected',check_image(True)),border=0,sticky='')
    style.layout('TCheckbutton',[('Checkbutton.padding',{'sticky':'nsew','children':[('Studio.Check',{'side':'left','sticky':''}),('Checkbutton.label',{'side':'left','sticky':'w'})]})])
    style.configure('TCheckbutton',padding=(0,4))
    # Keep scrollbar narrow and quiet.
    style.configure('TCombobox',fieldbackground='#f8fbfa',arrowcolor='#657f86',background='#f8fbfa',bordercolor=line,lightcolor='#f8fbfa',darkcolor='#f8fbfa')
    style.map('TCombobox',fieldbackground=[('readonly','#f8fbfa'),('disabled',bg)])
    style.configure('Vertical.TScrollbar',arrowsize=9,width=9,background='#c6d5d2',troughcolor='#edf5f2',bordercolor='#edf5f2',lightcolor='#c6d5d2',darkcolor='#c6d5d2',relief='flat')
    style.configure('Horizontal.TScrollbar',arrowsize=9,width=9,background='#c6d5d2',troughcolor='#edf5f2',bordercolor='#edf5f2',lightcolor='#c6d5d2',darkcolor='#c6d5d2',relief='flat')
    style.configure('Horizontal.TProgressbar',thickness=5,troughcolor='#e2eee9',bordercolor='#e2eee9',background=green,lightcolor=green,darkcolor=green)
    # The link is intentionally not a boxed button.
    style.layout('Link.TButton',[('Button.padding',{'sticky':'nsew','children':[('Button.label',{'sticky':'w'})]})])
    return images
