#!/usr/bin/env python3
import tkinter as tk
from tkinter import ttk
import subprocess, pathlib, threading, re, os
rootdir=pathlib.Path(__file__).resolve().parents[1]
root=tk.Tk()
root.title("NeuroVRAM | BC-250 allocation demo")
root.geometry("850x560")
enabled=tk.BooleanVar(value=True)
fixture=tk.StringVar(value="opaque")
status=tk.StringVar(value="Ready")
metrics=tk.StringVar(value="Run a test")
ttk.Label(root,text="NeuroVRAM • Vulkan allocation A/B",font=("Sans",20)).pack(pady=16)
bar=ttk.Frame(root);bar.pack()
ttk.Checkbutton(bar,text="Compression ON / OFF",variable=enabled).pack(side="left",padx=12)
ttk.Combobox(bar,textvariable=fixture,values=["opaque","gradient","transparent"],state="readonly").pack(side="left")
ttk.Label(root,textvariable=metrics,font=("Sans",15),justify="left").pack(pady=18)
log=tk.Text(root,height=14);log.pack(fill="both",expand=True,padx=16,pady=8)
def finish(output,mode,code):
    log.delete("1.0","end");log.insert("end",output)
    saved=re.search(r"saved=(\d+) bytes",output)
    psnr=re.search(r"estimated PSNR=([^ ]+)",output)
    ms=re.search(r"wall ms=([^\n]+)",output)
    alpha=re.search(r"max alpha error=([^\n]+)",output)
    n=int(saved.group(1)) if saved and mode and code==0 else 0
    metrics.set(f"Source: 1024 KiB | Retained image: {(1048576-n)/1024:.0f} KiB\nSaved: {n/1024:.0f} KiB ({n/1048576:.0%})\nPSNR: {psnr.group(1) if psnr else 'N/A'} | Alpha error: {alpha.group(1) if alpha else 'N/A'}\nUpload + dispatch: {ms.group(1) if ms else 'N/A'} ms")
    if code: metrics.set("Test failed — see log")
    status.set(("Finished" if code==0 else "Failed")+" | transient probe; no persistent residency")
    run.configure(state="normal")
def start():
    mode=enabled.get(); f=fixture.get();run.configure(state="disabled");status.set("Running Vulkan test...")
    def worker():
        try:
            exe="/tmp/neurovram-replace" if mode else "/tmp/neurovram-probe"
            args=[exe,"/tmp/neurovram-pca.spv",f"/tmp/neurovram-{f}.bc7"] if mode else [exe]
            p=subprocess.run(args,capture_output=True,text=True,timeout=60,cwd=rootdir)
            root.after(0,finish,p.stdout+p.stderr,mode,p.returncode)
        except Exception as e: root.after(0,finish,str(e),mode,1)
    threading.Thread(target=worker,daemon=True).start()
run=ttk.Button(bar,text="Run test",command=start);run.pack(side="left",padx=12)
ttk.Label(root,textvariable=status).pack(pady=6)
ttk.Label(root,text="OFF: allocation-only baseline (all probe sizes). ON: selected 1024² fixture. Not a live renderer.").pack(pady=4)
root.mainloop()
