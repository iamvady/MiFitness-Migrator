"""Windows login dialog. Worker threads never perform health requests or access Tk."""
import queue, threading, time, sys, os, webbrowser
from urllib.parse import urlsplit
from project_version import DISPLAY_NAME

def open_account(url):
    p=urlsplit(url)
    if not (p.scheme=='https' and p.netloc==p.hostname and p.hostname and
            (p.hostname=='account.xiaomi.com' or p.hostname.endswith('.account.xiaomi.com')) and
            not p.fragment and not any(ord(ch)<33 or ch in '"\\' for ch in url)):
        raise ValueError('LOGIN_DOMAIN')
    if os.name=='nt':os.startfile(url)
    elif not webbrowser.open_new_tab(url):raise OSError('BROWSER')

class Attempt:
    def __init__(self):
        self.pending=queue.Queue()
        self.cancel=threading.Event()
    def start(self,login,uid):
        def notice(url,_):
            if self.cancel.is_set():raise InterruptedError
            self.pending.put(('show',url,time.monotonic()))
        def worker():
            try:
                session=login(uid,notice,self.cancel)
                if not self.cancel.is_set():
                    self.pending.put(('ok',session,None))
            except Exception as e:
                if not self.cancel.is_set():
                    self.pending.put(('error',e,None))
        threading.Thread(target=worker,daemon=True).start()
    def next(self):
        if self.cancel.is_set():return None
        try:return self.pending.get_nowait()
        except queue.Empty:return None
    def close(self):
        self.cancel.set()

def auth_window(login,uid,error_text,stop):
    import tkinter as tk
    import qrcode
    root=tk.Tk()
    root.title(f'{DISPLAY_NAME}  •  Singapore')
    root.configure(bg='#f6f7fa')
    root.resizable(False,False)
    width=min(470,root.winfo_screenwidth()-40)
    size=min(365,width-16,max(180,root.winfo_screenheight()-365))
    def label(text,font=('Segoe UI',10),color='#21304a'):
        w=tk.Label(root,text=text,bg='#f6f7fa',fg=color,font=font,wraplength=width-28)
        w.pack(pady=3)
        return w
    label('Sign in to Xiaomi',('Segoe UI',15,'bold')).pack_configure(pady=(10,3))
    label('On your phone, open Settings → Xiaomi Account → Scanner.\nWhen ready, select Create QR code.')
    canvas=tk.Canvas(root,width=size,height=size,bg='white',highlightthickness=0)
    canvas.pack(pady=4)
    status=label('No code requested yet.',('Segoe UI',10,'bold'))
    info=label('For error 70036, wait two minutes before requesting a new code.')
    box=tk.Frame(root,bg='#f6f7fa')
    box.pack(pady=4)
    result=[]
    current=None
    started=None
    cooling=0
    mode='qr'
    def screen(text):
        canvas.delete('all')
        canvas.create_text(size/2,size/2,width=size-20,text=text,justify='center',
                           fill='#334567',font=('Segoe UI',11))
    def draw(url):
        code=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L,border=4)
        code.add_data(url)
        code.make(fit=True)
        matrix=code.get_matrix()
        scale=max(1,size//len(matrix))
        offset=(size-scale*len(matrix))//2
        canvas.delete('all')
        for y,line in enumerate(matrix):
            for x,black in enumerate(line):
                if black:
                    a,b=offset+x*scale,offset+y*scale
                    canvas.create_rectangle(a,b,a+scale,b+scale,fill='black',outline='')
    def reset():
        nonlocal current,started
        if current:current.close()
        current=started=None
        refresh.configure(state='disabled')
        for w in (new,web,account):w.configure(state='normal')
    def problem(reason):
        nonlocal cooling
        reset()
        print('Sign-in failed',reason,flush=True)
        if reason=='API_70036':cooling=time.monotonic()+120
        if reason in ('WRONG_ACCOUNT','XIAOMI_EXTRA_CONFIRMATION','LOGIN_DOMAIN'):
            result.append(stop(reason))
            root.destroy()
            return
        screen('No data was uploaded.\nRequest a new code here after the waiting period.')
        status.configure(text='Session stopped • '+reason)
        info.configure(text='For error 70036, wait two full minutes before trying again.')
    def prepare():
        try:open_account('https://account.xiaomi.com/')
        except Exception:
            status.configure(text='Could not open the browser.')
            return
        status.configure(text='Sign in on the Xiaomi website, then select Use web.')
        info.configure(text='Use a private browser. Never share links or JSON.')
    def begin(kind):
        nonlocal current,mode
        if current or time.monotonic()<cooling:return
        mode=kind
        for w in (new,web,account):w.configure(state='disabled')
        screen('Requesting a new code from Xiaomi…')
        status.configure(text='Connecting…')
        info.configure(text='Close this window to cancel before sign-in completes.')
        current=Attempt()
        current.start(login,uid)
    def abandon():
        nonlocal cooling
        if current:
            reset()
            screen('Code discarded.\nFor error 70036, wait two minutes.\nYou do not need to reopen the ZIPs.')
            status.configure(text='Stopped waiting for the old code.')
            info.configure(text='If the code expired, select Create QR code when ready.')
    def tick():
        nonlocal started
        if cooling:
            left=int(cooling-time.monotonic()+0.99)
            for w in (new,web):w.configure(state='disabled' if left>0 or current else 'normal')
            if left>0:info.configure(text=f'Try again in {left} seconds.')
            elif not current:info.configure(text='Ready to create a new code.')
        event=current.next() if current else None
        if event:
            action,value,when=event
            if action=='show':
                started=when
                try:
                    if mode=='qr':draw(value)
                    else:
                        open_account(value)
                        screen('Confirm on the Xiaomi website.\nIf you see JSON, close the tab and discard this code. Do not copy the contents.')
                    info.configure(text='Waiting for Xiaomi. Confirm on your phone or in the browser.')
                    refresh.configure(state='normal')
                except Exception:problem('DISPLAY_OR_BROWSER')
            elif action=='error':problem(error_text(value))
            elif action=='ok':
                result.append(value)
                root.destroy()
                return
        if started is not None:
            status.configure(text=f'Waited {int(time.monotonic()-started)} seconds • Xiaomi sets the expiry time')
        root.after(100,tick)
    def close():
        if current:current.close()
        root.destroy()
    def button(name,call,primary=False):
        w=tk.Button(box,text=name,command=call,padx=9,pady=4,bd=0,font=('Segoe UI',10),
             bg='#1555ba' if primary else '#e2e9f3',fg='white' if primary else '#16263e')
        w.pack(side='left',padx=3)
        return w
    new=button('Create QR code',lambda:begin('qr'),True)
    refresh=button('Discard code',abandon)
    refresh.configure(state='disabled')
    account=button('Open Xiaomi',prepare)
    web=button('Use web',lambda:begin('web'))
    label('Check the selected command before signing in. The legacy pilot can upload one sleep session automatically. Close this window to cancel.',color='#88381b').pack_configure(pady=(4,10))
    screen('Both ZIPs have been read.\nCreate a code when you are ready.')
    root.protocol('WM_DELETE_WINDOW',close)
    root.after(100,tick)
    root.mainloop()
    if not result:raise stop('QR_CANCELLED')
    if isinstance(result[0],Exception):raise result[0]
    return result[0]
