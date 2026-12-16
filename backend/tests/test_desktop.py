"""Exercise the real Tk buttons with native dialogs and browser opening replaced."""
import sys
from time import monotonic, sleep

import httpx
import pytest


@pytest.mark.skipif(sys.platform!="win32",reason="Windows controller")
def test_controller(tmp_path,monkeypatch):
    import desktop
    root=desktop.tk.Tk()
    root.withdraw()
    data=tmp_path/"data"
    path=tmp_path/"备份.zip"
    opened=[]
    errors=[]
    monkeypatch.setattr(desktop,"DATA",data)
    monkeypatch.setattr(desktop.webbrowser,"open",lambda url: opened.append(url) or True)
    monkeypatch.setattr(desktop.filedialog,"asksaveasfilename",lambda **kw:str(path))
    monkeypatch.setattr(desktop.filedialog,"askopenfilename",lambda **kw:str(path))
    for name in ("askokcancel","askyesno","showinfo"):
        monkeypatch.setattr(desktop.messagebox,name,lambda *a,**kw:True)
    monkeypatch.setattr(desktop.messagebox,"showerror",lambda *a:errors.append(a))
    ui=desktop.Desktop(root)
    def settle():
        deadline=monotonic()+15
        while ui.busy and monotonic()<deadline:
            root.update()
            sleep(.02)
        assert not errors and not ui.busy
    try:
        settle()
        assert "使用手册" in httpx.get(opened[-1]+"guide",trust_env=False).text
        ui.buttons[3].invoke()
        settle()
        assert path.exists()
        (data/"old").touch()
        ui.buttons[4].invoke()
        settle()
        assert len(opened)==3 and not (data/"old").exists()
        assert next(tmp_path.glob("data-before-*/old")).exists()
        ui.buttons[5].invoke()
        settle()
        assert not ui.service.thread.is_alive()
    finally:
        ui.service.stop()

