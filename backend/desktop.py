"""Standalone local Windows controller. No console or installed runtime is needed."""
import ctypes
import logging
import os
import socket
import sys
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from queue import Queue,Empty
from tkinter import filedialog, messagebox
from zipfile import BadZipFile

import uvicorn
from app.backup import backup,restore,recover
from app.main import create_app

HOME=Path(sys.executable).resolve().parent if getattr(sys,"frozen",False) else Path(__file__).resolve().parents[1]
TITLE="公文解析台"
DATA=HOME/"data"


class LocalServer:
    def __init__(self,data,port=18765):
        self.data=data
        self.port=port
        self.thread=None

    def start(self):
        recover(self.data)
        app=create_app(self.data)
        sock=socket.socket()
        try:
            try:
                sock.bind(("127.0.0.1",self.port))
            except OSError:
                sock.bind(("127.0.0.1",0))
            self.port=sock.getsockname()[1]
            self.url=f"http://127.0.0.1:{self.port}/"
            self.server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=self.port,
                loop="asyncio",http="h11",ws="none",log_config=None,access_log=False))
            self.thread=threading.Thread(target=self.server.run,kwargs={"sockets":[sock]},daemon=True)
            self.thread.start()
            for _ in range(600):
                if self.server.started:
                    return self.url
                if not self.thread.is_alive():
                    break
                time.sleep(.05)
            self.stop()
            raise RuntimeError("本地服务启动失败，请检查程序目录及磁盘空间")
        except Exception:
            sock.close()
            raise

    def stop(self):
        if self.thread and self.thread.is_alive():
            self.server.should_exit=True
            self.thread.join(120)
            if self.thread.is_alive():
                raise RuntimeError("尚有任务正在结束，未更改数据，请稍后重试")


class Desktop:
    def __init__(self,root):
        self.root=root
        self.service=LocalServer(DATA)
        self.events=Queue()
        self.busy=False
        root.title(TITLE+"  /  本机服务")
        root.configure(bg="#f1f5f9")
        root.resizable(False,False)
        root.protocol("WM_DELETE_WINDOW",self.quit)
        banner=tk.Frame(root,bg="#16334d",padx=24,pady=17)
        banner.pack(fill="x")
        tk.Label(banner,text=TITLE,bg="#16334d",fg="white",font=("Microsoft YaHei UI",18,"bold")).pack(side="left")
        tk.Label(banner,text="Windows 本地版    M8.6 目录版",bg="#16334d",fg="#c3d9e9",font=("Segoe UI",10)).pack(side="right")
        body=tk.Frame(root,bg="#f1f5f9",padx=24,pady=17)
        body.pack(fill="both")
        self.status=tk.StringVar(value="正在启动…")
        tk.Label(body,textvariable=self.status,anchor="w",font=("Microsoft YaHei UI",11,"bold"),
                 bg="#f1f5f9",fg="#00685c").pack(fill="x")
        def note(text):
            tk.Label(body,text=text,bg="#f1f5f9",fg="#425c72",justify="left",anchor="w",
                     font=("Microsoft YaHei UI",10),wraplength=465,pady=6).pack(fill="x")
        note("关闭浏览器不会停止批量任务。使用期间请保留此窗口。")
        bar=tk.Frame(body,bg="#f1f5f9")
        bar.pack(fill="x",pady=(6,9))
        self.buttons=[]
        def button(label,cmd,row,col,accent=False):
            b=tk.Button(bar,text=label,width=17,command=cmd,relief="flat",cursor="hand2",pady=7,
                        font=("Microsoft YaHei UI",10),bg="#006b60" if accent else "white",
                        fg="white" if accent else "#16334d")
            b.grid(row=row,column=col,padx=3,pady=3)
            self.buttons.append(b)
        button("打开工作台",self.open,0,0,True)
        button("使用手册",lambda:os.startfile(str(HOME/"使用手册.html")),0,1)
        button("示例文件",lambda:os.startfile(str(HOME/"examples")),0,2)
        button("备份数据",self.save,1,0)
        button("恢复备份",self.load,1,1)
        button("退出程序",self.quit,1,2)
        note("本机数据保存在程序旁的 data 文件夹。备份含原件和提取内容，请妥善保管。")
        self.run("启动",self.service.start)
        self.root.after(100,self.poll)

    def open(self):
        if not webbrowser.open(self.service.url):
            messagebox.showinfo(TITLE,"请在浏览器打开 "+self.service.url)

    def run(self,action,fn):
        if self.busy:
            return
        self.busy=True
        self.status.set("正在"+action+"，请稍候…")
        for b in self.buttons:
            b.config(state="disabled")
        def worker():
            try:
                self.service.stop()
                result=fn()
                self.events.put((action,result,None))
            except Exception as exc:
                logging.exception("Desktop operation failed")
                self.events.put((action,None,exc))
        threading.Thread(target=worker,daemon=True).start()

    def poll(self):
        try:
            action,result,error=self.events.get_nowait()
        except Empty:
            self.root.after(100,self.poll)
            return
        self.busy=False
        for b in self.buttons:
            b.config(state="normal")
        if error:
            reason="备份压缩包损坏或格式不符" if isinstance(error,BadZipFile) else str(error)
            messagebox.showerror(TITLE,action+"失败\n"+reason)
            if action=="启动":
                self.root.destroy()
                return
            if action=="退出":
                self.status.set("请稍后再退出")
            else:
                self.run("启动",self.service.start)
        elif action=="退出":
            self.root.destroy()
            return
        elif action=="启动":
            self.status.set("运行中    "+result)
            self.open()
        else:
            text="已备份到\n"+str(result) if action=="备份" else "已恢复。原数据保留在\n"+str(result)
            messagebox.showinfo(TITLE,text+"\n请使用即将打开的新页面，关闭旧页面。")
            self.run("启动",self.service.start)
        self.root.after(100,self.poll)

    def confirm(self):
        return messagebox.askokcancel(TITLE,"请先保存规则和映射，结束上传、下载和直接填表，并关闭旧工作台页面。\n操作期间将暂停服务，未完成的后台任务可稍后继续。")

    def save(self):
        path=filedialog.asksaveasfilename(title="选择一个新文件名",defaultextension=".zip",
            initialfile="公文解析台备份-"+datetime.now().strftime("%Y%m%d-%H%M%S")+".zip",
            filetypes=[("ZIP 备份","*.zip")])
        if path and self.confirm():
            self.run("备份",lambda:backup(DATA,Path(path)) or path)

    def load(self):
        path=filedialog.askopenfilename(title="仅选择自己保管的可信备份",filetypes=[("ZIP 备份","*.zip")])
        if path and self.confirm() and messagebox.askyesno(TITLE,
                "确认用此备份切换整套数据？\n"+path+"\n原数据将保留在 data-before-日期 文件夹。请仅恢复可信来源的备份。",default="no"):
            self.run("恢复",lambda:restore(DATA,Path(path)))

    def quit(self):
        if not self.busy and messagebox.askokcancel(TITLE,"退出将停止本机服务。请先保存未提交的修改。后台任务可在下次启动后继续。"):
            self.run("退出",lambda:None)


def main():
    ctypes.windll.user32.SetProcessDPIAware()
    root=tk.Tk()
    root.withdraw()
    mutex=ctypes.windll.kernel32.CreateMutexW
    mutex.restype=ctypes.c_void_p
    key=sha256(str(HOME).lower().encode()).hexdigest()
    handle=mutex(None,False,"Local\\GovPdf"+key)
    if not handle or ctypes.windll.kernel32.GetLastError()==183:
        messagebox.showinfo(TITLE,"此目录的工作台已在运行，请从任务栏打开「公文解析台」窗口。")
        return
    try:
        logging.basicConfig(filename=HOME/"service.log",level=logging.WARNING,encoding="utf8")
        if "--verify" in sys.argv:
            from app.verify import verify
            verify(HOME,LocalServer)
            return
        Desktop(root)
        root.deiconify()
        root.mainloop()
    except Exception as exc:
        logging.exception("startup")
        if "--verify" in sys.argv:
            sys.exit(1)
        messagebox.showerror(TITLE,"启动失败，请先解压到可写入的本机文件夹。\n"+str(exc))


if __name__=="__main__":
    main()
