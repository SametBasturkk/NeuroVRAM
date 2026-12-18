"""NeuroVRAM desktop interface (Tk 8.6+, Linux)."""
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from batch import run_game
from toolchain import bundled_cooked,resolve_binary

BG='#0b1320'; PANEL='#121e2e'; FIELD='#0e1826'; BORDER='#26364c'
TEXT='#eef4fa'; MUTED='#9aaec4'; ACCENT='#36d6bc'; DARK='#062e2b'; RED='#ff9b91'
PROFILE_INFO={'quality':'SSIM ≥ 0.98 · PSNR ≥ 40 dB','balanced':'SSIM ≥ 0.95 · PSNR ≥ 35 dB','extreme':'SSIM ≥ 0.90 · PSNR ≥ 30 dB','maximum':'Maximum Coverage · SSIM ≥ 0.85 · PSNR ≥ 27 dB'}

def readable_bytes(n):
    for unit in ('B','KiB','MiB','GiB','TiB'):
        if n<1024 or unit=='TiB':return f'{n:.1f} {unit}' if unit!='B' else f'{int(n)} B'
        n/=1024

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('NeuroVRAM — Game Texture Optimizer')
        self.geometry('1150x850');self.minsize(990,800);self.configure(bg=BG)
        self.sources=tk.StringVar();self.destination=tk.StringVar(value=str(Path.home()/'NeuroVRAM-output'))
        self.repak=tk.StringVar(value=resolve_binary('repak'))
        self.profile=tk.StringVar(value='balanced');self.size=tk.StringVar(value='2048');self.workers=tk.StringVar(value='0');self.target_savings=tk.StringVar(value='0')
        self.archive_key=None;self.bc1=tk.BooleanVar(value=False);self.cooked_bc1=tk.BooleanVar(value=False);self.adaptive=tk.BooleanVar(value=False);self.advanced=tk.BooleanVar(value=False);self.permission=tk.BooleanVar(value=False)
        self.cooked_script=tk.StringVar(value=bundled_cooked() or '');self.ue_version=tk.StringVar(value='');self.retoc=tk.StringVar(value=resolve_binary('retoc'));self.asset_filter=tk.StringVar(value='')
        self.progress=tk.DoubleVar(value=0);self.status=tk.StringVar(value='Oyun klasörünü seçin.')
        self.metrics={k:tk.StringVar(value='—') for k in ('pak','dds','saved','patches')}
        self.messages=queue.Queue();self.stop=threading.Event();self.running=False;self.last_output=None
        self._style();self._build();self.after(80,self._poll)
        self.protocol('WM_DELETE_WINDOW',self._close)

    def _style(self):
        s=ttk.Style(self);s.theme_use('clam')
        self.option_add('*Font',('DejaVu Sans',10))
        s.configure('TEntry',fieldbackground=FIELD,foreground=TEXT,insertcolor=TEXT,bordercolor=BORDER,
                    lightcolor=BORDER,darkcolor=BORDER,padding=9)
        s.configure('TCombobox',fieldbackground=FIELD,foreground=TEXT,background=PANEL,
                    bordercolor=BORDER,arrowcolor=TEXT,padding=8)
        s.map('TCombobox',fieldbackground=[('readonly',FIELD)],foreground=[('readonly',TEXT)])
        s.configure('TCheckbutton',background=PANEL,foreground=TEXT,focuscolor=PANEL)
        s.map('TCheckbutton',background=[('active',PANEL)],foreground=[('disabled',MUTED)])
        s.configure('TButton',background=FIELD,foreground=TEXT,bordercolor=BORDER,lightcolor=BORDER,
                    darkcolor=BORDER,padding=(13,9),font=('DejaVu Sans',10,'bold'))
        s.map('TButton',background=[('active','#22354b'),('disabled',PANEL)],foreground=[('disabled',MUTED)])
        s.configure('Primary.TButton',background=ACCENT,foreground=DARK,bordercolor=ACCENT,lightcolor=ACCENT,darkcolor=ACCENT)
        s.map('Primary.TButton',background=[('active','#7be8d5'),('disabled','#25423f')],foreground=[('disabled',MUTED)])
        s.configure('Horizontal.TProgressbar',troughcolor=FIELD,background=ACCENT,bordercolor=FIELD,
                    lightcolor=ACCENT,darkcolor=ACCENT,thickness=7)
        self.option_add('*TCombobox*Listbox.background',FIELD)
        self.option_add('*TCombobox*Listbox.foreground',TEXT)
        self.option_add('*TCombobox*Listbox.selectBackground','#285b60')

    def _label(self,parent,text=None,*,var=None,size=10,color=TEXT,bold=False,bg=PANEL,**kwargs):
        return tk.Label(parent,text=text,textvariable=var,bg=bg,fg=color,anchor='w',
                        font=('DejaVu Sans',size,'bold' if bold else 'normal'),**kwargs)

    def _card(self,parent):
        return tk.Frame(parent,bg=PANEL,highlightbackground=BORDER,highlightthickness=1,padx=18,pady=15)

    def _path(self,parent,label,var,chooser):
        self._label(parent,label,color=MUTED,bold=True,size=9).pack(fill='x',pady=(11,5))
        line=tk.Frame(parent,bg=PANEL);line.pack(fill='x')
        entry=ttk.Entry(line,textvariable=var);entry.pack(side='left',fill='x',expand=True)
        button=ttk.Button(line,text='Seç',command=chooser);button.pack(side='left',padx=(7,0))
        self.controls.extend([entry,button])

    def _build(self):
        mast=tk.Frame(self,bg=BG,padx=25,pady=17);mast.pack(fill='x')
        logo=tk.Canvas(mast,width=46,height=46,bg=BG,highlightthickness=0)
        logo.pack(side='left',padx=(0,12))
        logo.create_rectangle(3,3,43,43,outline=ACCENT,width=2)
        logo.create_rectangle(13,13,33,33,fill=ACCENT,outline='')
        for n in (12,22,32):
            logo.create_line(n,0,n,7,fill=ACCENT,width=2);logo.create_line(n,39,n,46,fill=ACCENT,width=2)
            logo.create_line(0,n,7,n,fill=ACCENT,width=2);logo.create_line(39,n,46,n,fill=ACCENT,width=2)
        header=tk.Frame(mast,bg=BG);header.pack(side='left')
        self._label(header,'NeuroVRAM',size=24,bold=True,bg=BG).pack(fill='x')
        self._label(header,'Offline Game Texture Optimizer',size=10,color=MUTED,bg=BG).pack(fill='x')
        self._label(mast,'v0.17.1  /  Linux CPU',color=ACCENT,bg=BG,bold=True).pack(side='right')

        body=tk.Frame(self,bg=BG,padx=25);body.pack(fill='both',expand=True)
        body.columnconfigure(0,minsize=390,weight=0);body.columnconfigure(1,weight=1);body.rowconfigure(0,weight=1)
        config=self._card(body);config.grid(row=0,column=0,sticky='nsew',padx=(0,12))
        self.controls=[]
        self._label(config,'Optimizasyon ayarları',size=15,bold=True).pack(fill='x')
        self._path(config,'OYUN KLASÖRÜ',self.sources,lambda:self._choose_dir(self.sources))
        self._path(config,'ÇIKTI KLASÖRÜ',self.destination,lambda:self._choose_dir(self.destination))
        self._path(config,'REPAK ÇALIŞTIRILABİLİR DOSYASI',self.repak,self._choose_repak)

        self._label(config,'KALİTE PROFİLİ',color=MUTED,size=9,bold=True).pack(fill='x',pady=(16,7))
        profiles=tk.Frame(config,bg=PANEL);profiles.pack(fill='x')
        self.profile_buttons={}
        for code,label in [('quality','Quality'),('balanced','Balanced'),('extreme','Extreme'),('maximum','Max+')]:
            b=tk.Button(profiles,text=label,command=lambda c=code:self._set_profile(c),relief='flat',
                        bd=0,font=('DejaVu Sans',10,'bold'),padx=8,pady=9,cursor='hand2')
            b.pack(side='left',expand=True,fill='x',padx=(0,3));self.profile_buttons[code]=b;self.controls.append(b)
        self.profile_hint=self._label(config,'',color=MUTED,size=9);self.profile_hint.pack(fill='x',pady=(6,0))
        self._set_profile('balanced')
        self._label(config,'HEDEF TEXTURE BOYUTU',color=MUTED,bold=True,size=9).pack(fill='x',pady=(15,5))
        cb=ttk.Combobox(config,textvariable=self.size,values=('64','128','256','512','1024','2048','4096','8192'),state='readonly')
        cb.pack(fill='x');self.controls.append(cb)
        parallel=tk.Frame(config,bg=PANEL);parallel.pack(fill='x',pady=(8,0))
        self._label(parallel,'PARALEL İŞ (0 = AUTO)',color=MUTED,size=9,bold=True).pack(side='left')
        workers=ttk.Combobox(parallel,textvariable=self.workers,values=tuple(str(i) for i in range(9)),width=5,state='readonly')
        workers.pack(side='right');self.controls.append(workers)
        budget=tk.Frame(config,bg=PANEL);budget.pack(fill='x',pady=(5,0))
        self._label(budget,'PAK KAZANÇ HEDEFİ MiB (0=tümü)',color=MUTED,size=9).pack(side='left')
        entry=ttk.Entry(budget,textvariable=self.target_savings,width=7);entry.pack(side='right');self.controls.append(entry)
        cb1=ttk.Checkbutton(config,text='BC1 dönüşümü (yalnızca doğrulanmış renk texture’ları)',variable=self.bc1)
        cb1.pack(fill='x',pady=(13,3));self.controls.append(cb1)
        cb2=ttk.Checkbutton(config,text='Cooked BC dönüşümü (UE5.0 deneysel dahil)',variable=self.cooked_bc1)
        cb2.pack(anchor='w');self.controls.append(cb2)
        cb3=ttk.Checkbutton(config,text='Adaptif: RAW / normal / materyal / ikili alpha',variable=self.adaptive)
        cb3.pack(anchor='w');self.controls.append(cb3)
        cb4=ttk.Checkbutton(config,text='Sabit texture / ara boyut (UE5.0 deneysel dahil)',variable=self.advanced)
        cb4.pack(anchor='w');self.controls.append(cb4)
        auth=ttk.Checkbutton(config,text='Bu oyunun dosyalarını modifiye etme iznim var',variable=self.permission)
        auth.pack(fill='x',pady=(3,8));self.controls.append(auth)

        advanced=ttk.Button(config,text='Unreal ayarları ve AES-256',command=self._cooked_settings)
        advanced.pack(fill='x',pady=(5,0));self.controls.append(advanced)
        self._label(config,'Orijinal dosyalar değiştirilmez. IoStore için deneysel\ndesteği ayarlardan etkinleştirin.',color=MUTED,size=9,justify='left').pack(fill='x',pady=(9,0))
        actions=tk.Frame(config,bg=PANEL);actions.pack(fill='x',side='bottom')
        self.start=ttk.Button(actions,text='Optimize et ve PAK oluştur',style='Primary.TButton',command=lambda:self._start(True))
        self.start.pack(fill='x',pady=(8,7))
        self.scan=ttk.Button(actions,text='Yalnızca analiz et',command=lambda:self._start(False));self.scan.pack(fill='x')

        right=tk.Frame(body,bg=BG);right.grid(row=0,column=1,sticky='nsew')
        stats=tk.Frame(right,bg=BG);stats.pack(fill='x')
        for i,(key,label) in enumerate([('pak','PAK paketi'),('dds','Bağımsız DDS'),('saved','Texture tasarrufu'),('patches','Doğrulanmış patch')]):
            stats.columnconfigure(i,weight=1,uniform='stat')
            b=self._card(stats);b.grid(row=0,column=i,sticky='nsew',padx=(0,7 if i<3 else 0))
            self._label(b,label,color=MUTED,size=9).pack(fill='x')
            self._label(b,var=self.metrics[key],size=17,color=ACCENT if key=='saved' else TEXT,bold=True).pack(fill='x',pady=(9,0))
        work=self._card(right);work.pack(fill='x',pady=(12,12))
        self._label(work,'İşlem durumu',size=13,bold=True).pack(fill='x')
        self._label(work,var=self.status,color=MUTED,wraplength=550,justify='left').pack(fill='x',pady=(8,6))
        ttk.Progressbar(work,variable=self.progress,maximum=100).pack(fill='x')
        self.detail=self._label(work,'Hazır',color=MUTED,size=9,wraplength=550,justify='left')
        self.detail.pack(fill='x',pady=(8,0))

        history=self._card(right);history.pack(fill='both',expand=True)
        heading=tk.Frame(history,bg=PANEL);heading.pack(fill='x',pady=(0,8))
        self._label(heading,'İşlem günlüğü',size=13,bold=True).pack(side='left')
        self.open_output=ttk.Button(heading,text='Çıktıyı aç',state='disabled',command=self._open)
        self.open_output.pack(side='right')
        frame=tk.Frame(history,bg=FIELD);frame.pack(fill='both',expand=True)
        self.log=tk.Text(frame,bg=FIELD,fg=TEXT,insertbackground=TEXT,relief='flat',bd=0,
                         font=('DejaVu Sans Mono',9),padx=12,pady=10,wrap='word',state='disabled',height=8)
        scroll=ttk.Scrollbar(frame,command=self.log.yview);self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');self.log.pack(side='left',fill='both',expand=True)
        self.log.tag_configure('muted',foreground=MUTED);self.log.tag_configure('error',foreground=RED)
        self._append('Oyun klasörü seçildiğinde PAK ve loose DDS taraması başlayabilir.','muted')
        foot=tk.Frame(self,bg=BG,padx=25,pady=12);foot.pack(fill='x')
        self._label(foot,'CPU OFFLINE  •  NO RUNTIME INTEGRATION',bg=BG,color=MUTED,size=9).pack(side='left')
        self.cancel=ttk.Button(foot,text='İptal',state='disabled',command=self._cancel)
        self.cancel.pack(side='right')

    def _set_profile(self,code):
        self.profile.set(code)
        if code=='maximum':
            self.adaptive.set(True)
            self.advanced.set(True)
        for k,b in self.profile_buttons.items():
            b.configure(bg=ACCENT if k==code else FIELD,fg=DARK if k==code else TEXT,
                        activebackground='#7be8d5' if k==code else '#22354b',activeforeground=DARK if k==code else TEXT)
        self.profile_hint.configure(text=PROFILE_INFO[code])

    def _cooked_settings(self):
        dialog=tk.Toplevel(self);dialog.title('Unreal cooked texture desteği')
        dialog.configure(bg=PANEL);dialog.transient(self);dialog.grab_set();dialog.geometry('700x660')
        box=tk.Frame(dialog,bg=PANEL,padx=20,pady=15);box.pack(fill='both',expand=True)
        self._label(box,'UE4-DDS-Tools (isteğe bağlı)',size=14,bold=True).pack(fill='x')
        self._label(box,'Güvenilen src/main.py dosyası ve oyunun doğrulanmış UE sürümü.',color=MUTED).pack(fill='x',pady=(6,12))
        line=tk.Frame(box,bg=PANEL);line.pack(fill='x')
        ttk.Entry(line,textvariable=self.cooked_script).pack(side='left',fill='x',expand=True)
        def select():
            p=filedialog.askopenfilename(parent=dialog,title='UE4-DDS-Tools src/main.py')
            if p:self.cooked_script.set(p)
        ttk.Button(line,text='Seç',command=select).pack(side='left',padx=(7,0))
        self._label(box,'UE sürümü (tahmin etmeyin)',color=MUTED).pack(fill='x',pady=(12,5))
        ttk.Combobox(box,textvariable=self.ue_version,values=tuple([f'4.{i}' for i in range(28)]+[f'5.{i}' for i in range(5)]),state='readonly').pack(fill='x')
        self._label(box,'IoStore / Zen (deneysel)',size=12,bold=True).pack(fill='x',pady=(16,5))
        self._label(box,'retoc (paket sürümü otomatik seçilir; filtre girerek etkinleştirin)',color=MUTED).pack(fill='x')
        rtl=tk.Frame(box,bg=PANEL);rtl.pack(fill='x',pady=(3,8))
        ttk.Entry(rtl,textvariable=self.retoc).pack(side='left',fill='x',expand=True)
        def select_retoc():
            p=filedialog.askopenfilename(parent=dialog,title='Güvenilen retoc çalıştırılabilir dosyası')
            if p:self.retoc.set(p)
        ttk.Button(rtl,text='Seç',command=select_retoc).pack(side='left',padx=(7,0))
        self._label(box,'Texture yol filtresi (ör. /Textures/T_Rock; büyük/küçük harf duyarlı)',color=MUTED).pack(fill='x')
        ttk.Entry(box,textvariable=self.asset_filter).pack(fill='x',pady=(3,0))
        from archive_key import ArchiveKey
        self._label(box,'AES-256 • Yalnızca sonraki işlem için (hex veya Base64)',color=MUTED).pack(fill='x',pady=(12,4))
        keyline=tk.Frame(box,bg=PANEL);keyline.pack(fill='x')
        value=tk.StringVar(dialog)
        visible=tk.BooleanVar(dialog)
        authorized=tk.BooleanVar(dialog)
        field=ttk.Entry(keyline,name='aes',textvariable=value,show='*',exportselection=False)
        field.pack(side='left',fill='x',expand=True)
        status=tk.StringVar(dialog)
        def validate(*_):
            valid=True
            message='Anahtar hazır' if self.archive_key else 'Anahtar isteğe bağlı'
            if value.get():
                try:
                    ArchiveKey(value.get())
                    message='Biçim geçerli. Anahtar arşiv okunurken doğrulanacak.'
                except ValueError:
                    valid=False
                    message='64 hex karakter (0x isteğe bağlı) veya 32 baytlık Base64 girin.'
            status.set(message)
            enabled=valid and (not value.get() or authorized.get())
            done.configure(state='normal' if enabled else 'disabled')
        def clear():
            self.archive_key=None
            value.set('')
            authorized.set(False)
            visible.set(False)
            field.configure(show='*')
        def accept():
            if value.get():
                if not authorized.get():return
                self.archive_key=ArchiveKey(value.get())
            value.set('')
            dialog.destroy()
        ttk.Checkbutton(keyline,name='reveal',text='Göster',variable=visible,
                        command=lambda:field.configure(show='' if visible.get() else '*')).pack(side='left')
        ttk.Button(keyline,text='Sil',command=clear).pack(side='left')
        ttk.Label(box,textvariable=status).pack(anchor='w')
        ttk.Checkbutton(box,name='authorized',text='Bu anahtarla arşivi okumaya yetkiliyim. Çıktının şifresiz olacağını biliyorum.',
                        variable=authorized,command=validate).pack(anchor='w')
        buttons=tk.Frame(box,bg=PANEL);buttons.pack(fill='x',pady=(13,0))
        ttk.Button(buttons,text='Devre dışı bırak',command=lambda:(clear(),self.ue_version.set(''),self.asset_filter.set(''),dialog.destroy())).pack(side='left')
        done=ttk.Button(buttons,name='confirm',text='Tamam',style='Primary.TButton',command=accept)
        done.pack(side='right')
        value.trace_add('write',validate)
        validate()
    def _choose_dir(self,var):
        value=filedialog.askdirectory(parent=self)
        if value:var.set(value)

    def _choose_repak(self):
        value=filedialog.askopenfilename(parent=self,title='Güvenilen repak çalıştırılabilir dosyası')
        if value:self.repak.set(value)

    def _append(self,text,tag=None):
        self.log.configure(state='normal');self.log.insert('end',text+'\n',tag or '')
        self.log.see('end');self.log.configure(state='disabled')

    def _busy(self,busy):
        self.running=busy
        for c in [*self.controls,self.scan,self.start]:
            c.configure(state='disabled' if busy else 'readonly' if isinstance(c,ttk.Combobox) else 'normal')
        self.cancel.configure(state='normal' if busy else 'disabled')

    def _start(self,build):
        if self.running:return
        source=self.sources.get().strip()
        if not source or not Path(source).is_dir():
            messagebox.showerror('Oyun klasörü','Geçerli bir oyun klasörü seçin.');return
        if build and not self.permission.get():
            messagebox.showwarning('İzin gerekli','Yalnızca değişikliğe izin verilen offline oyunlarda patch oluşturun.');return
        if build and not self.destination.get().strip():
            messagebox.showerror('Çıktı','Çıktı klasörünü seçin.');return
        try:
            target=int(self.target_savings.get())
            if target<0:raise ValueError()
        except ValueError:
            messagebox.showerror('Kazanç hedefi','Sıfır veya pozitif tam sayı girin.');return
        config=dict(source=source,output=self.destination.get().strip() if build else None,
                    profile=self.profile.get(),max_size=int(self.size.get()),allow_bc1=self.bc1.get(),allow_cooked_bc1=self.cooked_bc1.get(),adaptive=self.adaptive.get() or self.advanced.get(),advanced=self.advanced.get(),workers=int(self.workers.get()),target_saved_bytes=target*1024**2,
                    repak=self.repak.get().strip() or None,cooked_tool=(self.cooked_script.get().strip() or None) if self.ue_version.get() else None,ue_version=self.ue_version.get() or None,retoc=(self.retoc.get().strip() or None) if self.asset_filter.get().strip() else None,asset_filter=self.asset_filter.get().strip() or None)
        if self.archive_key:
            from toolchain import bundled_binary
            for tool in ('repak','retoc'):
                if tool=='retoc' and not config['asset_filter']:continue
                trusted=bundled_binary(tool)
                if not trusted or config[tool] not in (None,trusted):
                    messagebox.showerror('AES-256','AES için paketle gelen repak ve retoc araçlarını kullanın.')
                    return
                config[tool]=trusted
        config['archive_key']=self.archive_key
        self.archive_key=None
        self.stop.clear();self.last_output=None;self.open_output.configure(state='disabled')
        self._busy(True);self.progress.set(0);self.status.set('Oyun klasörü taranıyor…')
        for v in self.metrics.values():v.set('—')
        self.log.configure(state='normal');self.log.delete('1.0','end');self.log.configure(state='disabled')
        self._append('Başlatıldı: '+source)
        def worker():
            try:
                result=run_game(**config,notify=self.messages.put,cancel=self.stop.is_set)
                self.messages.put({'type':'done','result':result})
            except Exception as exc:
                self.messages.put({'type':'error','message':str(exc)})
        threading.Thread(target=worker,daemon=True).start()

    def _poll(self):
        # Limit work per callback to keep resize/input responsive.
        for _ in range(100):
            try:e=self.messages.get_nowait()
            except queue.Empty:break
            typ=e['type']
            if typ=='inventory':
                self.metrics['pak'].set(str(e['counts']['.pak']))
                self.metrics['dds'].set(str(e['counts']['.dds']))
                self._append(f"{e['total']} iş; {e['counts']['.utoc']} IoStore TOC bulundu.")
            elif typ=='progress':
                self.progress.set(100*e['current']/max(1,e['total']))
                self.status.set(f"{e['current']} / {e['total']} · {e['message']}")
            elif typ=='detail':
                self.detail.configure(text=e['message']);self._append(e['message'])
            elif typ=='stats':
                self.metrics['saved'].set(readable_bytes(e['saved']));self.metrics['patches'].set(str(e['patches']))
            elif typ=='done':
                r=e['result'];self._busy(False)
                if not r['cancelled']:self.progress.set(100)
                self.last_output=r['output']
                if self.last_output:self.open_output.configure(state='normal')
                self.metrics['saved'].set(readable_bytes(r['payload_saved_bytes']))
                self.metrics['patches'].set(str(r['patches']))
                if r['cancelled']: status='İptal edildi (tamamlanan çıktılar korundu).'
                elif r['failed']:status=f"Tamamlandı — {len(r['failed'])} dosya/paket atlandı veya başarısız."
                elif not r['changed']:status='Tamamlandı — uygun optimizasyon bulunamadı.'
                else:status=f"Tamamlandı — {r['changed']} texture, {r['patches']} patch."
                self.status.set(status);self.detail.configure(text='Sonuçlar hazır.')
                self._append(status)
                if r['counts']['.utoc'] and not r.get('iostore_jobs'):
                    self._append('IoStore için deneysel retoc ayarlarını etkinleştirin veya hata kayıtlarını kontrol edin.','error')
                elif r['cooked_in_pak'] and not self.ue_version.get():
                    self._append('Cooked texture için Unreal araç ayarlarını etkinleştirin.','error')
                cache=r.get('disk_cache',{})
                if cache:self._append(f"Disk cache: {cache.get('disk_hits',0)} hit / {cache.get('disk_misses',0)} miss / {cache.get('disk_errors',0)} error")
                if r['output']:self._append('Rapor: '+str(Path(r['output'])/'report.json'))
            elif typ=='error':
                self._busy(False);self.status.set('İşlem başarısız');self.detail.configure(text=e['message']);self._append(e['message'],'error')
        self.after(80,self._poll)

    def _cancel(self):
        self.stop.set();self.cancel.configure(state='disabled');self.detail.configure(text='Mevcut güvenli adım tamamlandıktan sonra duracak.')

    def _open(self):
        if self.last_output:
            try:subprocess.Popen(['xdg-open',self.last_output],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            except OSError as exc:messagebox.showerror('Çıktı',str(exc))

    def _close(self):
        if self.running:
            if messagebox.askyesno('İşlem çalışıyor','İşlemi iptal edip güvenli şekilde durmasını beklemek ister misiniz?'):
                self._cancel()
            return
        self.destroy()

if __name__=='__main__':App().mainloop()
