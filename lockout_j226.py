"""J226: project inventory and bounded, informational AI activity. No protection authority here."""
import ctypes, difflib, json, os, threading, time, tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox
import lockout as lo
import lockout_shell
from lockout_ui import (Table, PillButton, style_window, brand, BG_APP, BG_CARD, BG_INPUT, BG_SIDE, BORDER, FG, DIM, GRN, GRN_H, RED, SLATE, SLATE_H, BLU, BLU_H)

SKIP = {'.git','node_modules','__pycache__','build','dist','.venv','venv','.next','_internal','target','.turbo','.cache'}
GROUPS = {
 'Who & Where': [('project','Project',1),('file','File Name',1),('folder','Folder Path',0),('ai','AI Assistant',1),('job','Chat / Job Name',0)],
 'Activity & Timing': [('action','Current Action',1),('elapsed','How Long Active',1),('started','Started At',0),('last','Last Touched',1),('edits','Edit Count',0)],
 'Changes & Diffs': [('lines','Lines Changed',1),('summary','Plain-Language Summary',0),('flags','Side-Effect Flag',1),('size','File Size / Delta',0)],
 'Protection & Safety': [('rule','Lock Rule',1),('copy','Saved Copy Available?',0),('human','Human Only?',0),('test','Test / Check Status',0)]}
HEADERS = {k:t for group in GROUPS.values() for k,t,_ in group}
DEFAULT = [k for group in GROUPS.values() for k,_,on in group if on]
MAX_BYTES=256*1024; MAX_EVENTS=500; MAX_FILE=64*1024; IDLE=60

def inside(path, root):
    try: return os.path.commonpath([lo.norm(path),lo.norm(root)]) == lo.norm(root)
    except (ValueError, OSError): return False

def marker_name(p):
    try:
        raw=(Path(p)/'.lockout-project').read_text(encoding='utf-8-sig')[:256].strip()
        if raw.startswith('{'): raw=json.loads(raw).get('name','')
        return str(raw).strip()[:80] or Path(p).name
    except (OSError, ValueError, TypeError, AttributeError): return Path(p).name or str(p)

def discover(roots):
    projects={}
    for raw in roots:
        r=Path(raw)
        try:
            children=[p for p in r.iterdir() if p.is_dir() and not p.is_symlink() and not p.name.startswith(('.','$')) and p.name.lower() not in SKIP]
        except OSError: continue
        if any((r/m).exists() for m in ('.lockout-project','.git','package.json','pyproject.toml')) or not children:
            projects[str(r)]=marker_name(r); continue
        for p in children:
            projects[str(p)]=marker_name(p)
            if p.name.startswith('_'):
                try:
                    for q in p.iterdir():
                        if q.is_dir() and not q.is_symlink() and ((q/'.lockout-project').is_file() or q.name=='desk2'):
                            projects[str(q)]='AI Desk' if q.name=='desk2' and not (q/'.lockout-project').is_file() else marker_name(q)
                except OSError: pass
        try:
            if any(p.is_file() for p in r.iterdir()): projects[str(r)]=marker_name(r)
        except OSError: pass
    return projects

def owner(path, projects):
    matches=[p for p in projects if inside(path,p)]
    return max(matches,key=len) if matches else None

def inventory(roots, stop=None):
    projects=discover(roots); files={p:[] for p in projects}; by_key={lo.norm(p):p for p in projects}
    # Walk each protected root once; do not follow junctions/symlinks or enumerate generated trees.
    for root in roots:
        for dp, dirs, names in os.walk(root, followlinks=False):
            if stop is not None and stop.is_set(): return {}, {}
            dirs[:]=[d for d in dirs if d.lower() not in SKIP and not Path(dp,d).is_symlink() and not getattr(Path(dp,d),'is_junction',lambda:False)()]
            for n in names:
                if stop is not None and stop.is_set(): return {}, {}
                path=os.path.join(dp,n); key=lo.norm(dp); p=None
                while key:
                    if key in by_key: p=by_key[key]; break
                    parent=os.path.dirname(key)
                    if parent==key: break
                    key=parent
                if p and not Path(path).is_symlink(): files[p].append(path)
    return projects, files

def rules(state):
    return ({lo.norm(e['path']):e for e in (state.get('locks') or {}).values()}, {lo.norm(e['path']):e for e in (state.get('temp') or {}).values()})

def rule(path, state=None, now=None):
    a,b=rules(lo.state() if state is None else state); k=lo.norm(path)
    if k in b: return 'Lock (Open %dm)' % max(0,int((b[k]['relock_at']-(time.time() if now is None else now)+59)//60))
    return 'Lock' if k in a else 'Keep unlocked'

def suggested(path, project, skipped):
    k=lo.norm(path)
    return not any(inside(k,x) for x in skipped) and not lockout_shell.is_living(path,project) and Path(path).suffix.lower() in {'.py','.pyw','.js','.jsx','.ts','.tsx','.rs','.go','.c','.cpp','.h','.cs','.java','.ps1','.html','.css','.png','.svg','.blend'}

def set_rule(paths, lock):
    """Never writes project content/ACLs. The guard handles protected rule changes after approval."""
    st=lo.state(); a,b=rules(st); roots=st.get('roots') or []
    paths=list(dict.fromkeys(str(p) for p in paths if any(inside(p,r) for r in roots) and Path(p).is_file()))
    if not paths: return 'Select files inside a protected folder.'
    if lock:
        paths=[p for p in paths if lo.norm(p) not in a]
        if not paths: return 'These files are already locked.'
        if any(any(inside(p,x) and lo.norm(p)!=lo.norm(x) for x in lo.nolock_list()) for p in paths):
            return 'A parent folder is on Keep unlocked. Remove that folder rule in Settings before locking individual files.'
        lo.ask('propose_lock',paths,'You','Set selected files to Lock',wait=0,split_rule='lock')
        return 'Lock request sent. The rule changes when you approve it.'
    protected=[p for p in paths if lo.norm(p) in a or lo.norm(p) in b]
    open_files=[p for p in paths if p not in protected]
    if open_files: lo.send_request({'kind':'skip_list','add':open_files,'remove':[],'by':'You'})
    if protected: lo.ask('ask_unlock',protected,'You','Set selected files to Keep unlocked permanently',minutes=0,wait=0,split_rule='keep')
    return 'Keep unlocked requested. Protected files need your red approval.' if protected else 'Keep unlocked list update requested.'

def visible(win):
    """Tk mapped and not minimized/withdrawn; never start a walk for a resident-only dashboard."""
    try: return bool(win.winfo_viewable()) and win.state() in ('normal','zoomed')
    except tk.TclError: return False

class Inventory:
    def __init__(self):
        self.result=({},{}); self.started=0; self.busy=False; self._stop=None; self.completed=False
    def cancel(self):
        if self.busy and self._stop is not None:
            self._stop.set(); self.started=0
    def start(self, roots):
        if self.busy or (self.started and time.monotonic()-self.started<60): return
        self.started=time.monotonic(); self.busy=True; stop=self._stop=threading.Event()
        def work():
            try:
                result=inventory(tuple(roots),stop)
                if not stop.is_set(): self.result=result; self.completed=True
            finally: self.busy=False
        threading.Thread(target=work,daemon=True).start()
    def update_visible(self, roots, shown):
        if shown: self.start(roots)
        else: self.cancel()

def _event_file(): return lo.SETTINGS/'live_activity.jsonl'

def read_events(path=None):
    try:
        with open(path or _event_file(),'rb') as f:
            size=f.seek(0,2); f.seek(max(0,size-MAX_BYTES)); data=f.read(MAX_BYTES)
        out=[]
        for l in data.splitlines()[-MAX_EVENTS:]:
            try:
                e=json.loads(l)
                if isinstance(e,dict) and isinstance(e.get('path'),str) and isinstance(e.get('t'),(float,int)): out.append(e)
            except (ValueError, UnicodeError): pass
        return out
    except OSError: return []

def snapshot(path):
    # Do not read secrets or binary/large files; avoid retaining raw content on disk.
    if lo.is_secret_name(path) or any(e.get('secret') and lo.norm(e.get('path',''))==lo.norm(path) for e in (lo.state().get('locks') or {}).values()): return None
    try:
        with open(path,'rb') as f: data=f.read(MAX_FILE+1)
        if len(data)>MAX_FILE or b'\0' in data: return None
        text=data.decode('utf-8-sig')
        if any(x in text.casefold() for x in ('-----begin private key-----','-----begin rsa private key-----','sk_live_','api_key=', 'secret_key=')): return None
        return text
    except (OSError, UnicodeError): return None

# One open lock/index and append stream per process. The index is shared across
# short-lived hooks, and is only a hint: if the file size changes unexpectedly,
# a bounded recount restores the exact record cap. The first byte is the existing
# cross-process lock; the remaining bytes are a memory-mapped size/count record.
import mmap, struct
_INDEX = struct.Struct('<8sQQ')
_INDEX_MAGIC = b'AICL770\0'
_RING = None
_RING_THREAD = threading.Lock()


def _append_stream(path):
    if os.name != 'nt': return open(path,'ab',buffering=0)
    # Normal Windows access checks remain in force. Share-delete is necessary
    # only so a concurrent ring compaction can replace the old telemetry file.
    import msvcrt
    from ctypes import wintypes as wt
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    create=kernel.CreateFileW
    create.argtypes=[wt.LPCWSTR,wt.DWORD,wt.DWORD,ctypes.c_void_p,wt.DWORD,wt.DWORD,wt.HANDLE]
    create.restype=wt.HANDLE
    handle=create(str(path),0x40000000,7,None,4,0x80,None)
    if handle==ctypes.c_void_p(-1).value: raise ctypes.WinError(ctypes.get_last_error())
    try: fd=msvcrt.open_osfhandle(handle,os.O_WRONLY|os.O_APPEND|os.O_BINARY)
    except BaseException:
        kernel.CloseHandle.argtypes=[wt.HANDLE]; kernel.CloseHandle(handle); raise
    try: return os.fdopen(fd,'ab',buffering=0)
    except BaseException:
        os.close(fd); raise


class _EventRing:
    def __init__(self,dest):
        self.dest=dest; self.index=None; self.stream=None; self.identity=None
        dest.parent.mkdir(parents=True,exist_ok=True)
        self.mutex=open(dest.with_suffix('.lock'),'a+b',buffering=0)
    def acquire(self):
        self.mutex.seek(0)
        if os.name=='nt':
            import msvcrt
            end=time.monotonic()+.08
            while True:
                try: msvcrt.locking(self.mutex.fileno(),msvcrt.LK_NBLCK,1); return True
                except OSError:
                    if time.monotonic()>=end: return False
                    time.sleep(.005)
        else:
            import fcntl; fcntl.flock(self.mutex,fcntl.LOCK_EX); return True
    def release(self):
        self.mutex.seek(0)
        if os.name=='nt':
            import msvcrt; msvcrt.locking(self.mutex.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl; fcntl.flock(self.mutex,fcntl.LOCK_UN)
    def close_stream(self):
        if self.stream is not None: self.stream.close(); self.stream=None
        self.identity=None
    def close(self):
        self.close_stream()
        if self.index is not None: self.index.close()
        self.mutex.close()
    def append(self,line):
        if not self.acquire(): return
        try:
            if self.index is None:
                if os.fstat(self.mutex.fileno()).st_size<32: self.mutex.truncate(32)
                self.index=mmap.mmap(self.mutex.fileno(),32,access=mmap.ACCESS_WRITE)
            try:
                st=self.dest.stat(); size=st.st_size; identity=(st.st_dev,st.st_ino)
            except FileNotFoundError: size=0; identity=None
            if self.stream is not None and identity!=self.identity: self.close_stream()
            magic,saved_size,count=_INDEX.unpack_from(self.index,8)
            old=None
            if magic!=_INDEX_MAGIC or saved_size!=size or count>MAX_EVENTS:
                if size:
                    with open(self.dest,'rb') as stream:
                        stream.seek(max(0,size-MAX_BYTES)); old=stream.read(MAX_BYTES)
                    count=old.count(b'\n') if size<=MAX_BYTES else MAX_EVENTS
                else: count=0
            if size<MAX_BYTES and size+len(line)<=MAX_BYTES and count<MAX_EVENTS:
                if self.stream is None:
                    self.stream=_append_stream(self.dest)
                    if identity is None:
                        st=self.dest.stat(); identity=(st.st_dev,st.st_ino)
                    self.identity=identity
                self.stream.write(line); size+=len(line); count+=1
            else:
                self.close_stream()
                if old is None:
                    with open(self.dest,'rb') as stream:
                        stream.seek(max(0,size-MAX_BYTES)); old=stream.read(MAX_BYTES)
                if size>MAX_BYTES: old=old.partition(b'\n')[2]
                lines=[x+b'\n' for x in old.splitlines()[-MAX_EVENTS//2:]]+[line]
                total=sum(map(len,lines))
                while total>MAX_BYTES and lines: total-=len(lines.pop(0))
                tmp=self.dest.with_suffix('.tmp'); tmp.write_bytes(b''.join(lines)); os.replace(tmp,self.dest)
                size=total; count=len(lines)
            _INDEX.pack_into(self.index,8,_INDEX_MAGIC,size,count)
        finally: self.release()


def emit(path, ai, action, chat='', roots=None):
    """Record bounded informational activity; failures never affect protection."""
    global _RING
    try:
        p=os.path.abspath(str(path)); roots=lo.state().get('roots',[]) if roots is None else roots
        if inside(p,lo.ROOT) or not any(inside(p,r) for r in roots) or any(s.lower() in SKIP for s in Path(p).parts) or p.lower().endswith('.tmp'): return
        if os.path.isdir(p): return
        e={'t':time.time(),'path':p,'ai':str(ai)[:80],'action':str(action)[:40],'job':str(chat)[:120]}
        if action=='Editing' and any(inside(os.path.realpath(p),os.path.realpath(r)) for r in roots):
            before=snapshot(p)
            if before is not None and len(before.encode())<=16000: e['before']=before
        line=json.dumps(e,ensure_ascii=True,separators=(',',':')).encode()+b'\n'
        dest=_event_file()
        with _RING_THREAD:
            if _RING is None or _RING.dest!=dest:
                if _RING is not None: _RING.close()
                _RING=_EventRing(dest)
            _RING.append(line)
    except (OSError,ValueError,TypeError): pass

class Sessions:
    def __init__(self): self.rows={}; self.seen=set(); self.last=0
    def update(self, events):
        # A single bounded row per path; don't invent AI attribution for disk-only activity.
        ids=set()
        for e in sorted(events,key=lambda x:x['t']):
            t=e['t']; path=e['path']; token=(t,path,e.get('ai'),e.get('action')); ids.add(token)
            if token in self.seen or t<self.last-1: continue
            k=lo.norm(path); old=self.rows.get(k); active=old and t-old['last']<=IDLE
            r=old if active else {'path':path,'first':t,'edits':0,'before':None,'diff':'','lines':'','size':'','ai':'Unknown','job':''}
            r['last']=t; r['action']=e.get('action','Reading'); ai=e.get('ai') or 'Unknown'
            if ai!='Unknown': r['ai']=ai; r['job']=e.get('job',''); r['ai_t']=t
            elif t-r.get('ai_t',0)>5: r['ai']='Unknown'; r['job']=''
            if 'before' in e and not r.get('diff'): r['before']=e['before']
            if r['action'] in ('Works','Broken'): r['test']=r['action']
            if r['action'] in ('Changed','Created','Deleted','Renamed','Edited'):
                r['edits']+=1; self.change(r)
            self.rows[k]=r; self.last=max(self.last,t)
        self.seen=ids
        for k in sorted(self.rows,key=lambda x:self.rows[x]['last'],reverse=True)[MAX_EVENTS:]: self.rows.pop(k,None)
    def change(self,r):
        before=r.get('before'); after=snapshot(r['path'])
        if before is None or after is None:
            r['diff']='No earlier text snapshot is available.'
            if after is not None: r['before']=after
            return
        r['after']=after
        lines=list(difflib.unified_diff(before.splitlines(),after.splitlines(),fromfile='Before',tofile='Now',lineterm=''))
        r['diff']='\n'.join(lines)[:MAX_FILE]; r['lines']='+%d / -%d'%(sum(x.startswith('+') and not x.startswith('+++') for x in lines),sum(x.startswith('-') and not x.startswith('---') for x in lines)); r['size']=str(len(after.encode()))+' B (%+d)'%(len(after.encode())-len(before.encode()))
    def clear(self): self.rows={k:r for k,r in self.rows.items() if time.time()-r['last']<=IDLE}

def columns():
    c=lo.read(lo.SETTINGS/'live_columns.json',DEFAULT)
    return [k for k in HEADERS if k in c] if isinstance(c,list) else DEFAULT[:]

def save_columns(selected):
    p=lo.SETTINGS/'live_columns.json'; p.parent.mkdir(parents=True,exist_ok=True); t=p.with_suffix('.tmp'); t.write_text(json.dumps(selected),encoding='utf-8'); os.replace(t,p)

def elapsed(n): return '%dm %02ds'%(max(0,int(n))//60,max(0,int(n))%60)

def scrolltable(parent, cols, multi=False):
    frame=tk.Frame(parent,bg=BG_CARD); frame.pack(fill='both',expand=True)
    tv=Table(frame,style='Modern.Treeview',columns=cols,show='headings',selectmode='extended' if multi else 'browse')
    sb=ttk.Scrollbar(frame,orient='vertical',command=tv.yview); sb.pack(side='right',fill='y'); tv.configure(yscrollcommand=sb.set); tv.pack(fill='both',expand=True); return tv

def studio_window(w):
    brand(w); style_window(w,border_hex=BORDER,caption_hex=BG_SIDE)

def studio_entry(parent, **kw):
    return tk.Entry(parent,bg=BG_INPUT,fg=FG,insertbackground=FG,selectbackground=SLATE_H,selectforeground=FG,relief='flat',highlightbackground=BORDER,highlightcolor=BLU,highlightthickness=1,**kw)

def studio_check(parent, **kw):
    return tk.Checkbutton(parent,bg=BG_APP,fg=FG,activebackground=SLATE,activeforeground=FG,selectcolor=BG_INPUT,highlightthickness=0,**kw)

def studio_button(parent,text,command,primary=False,green=False):
    bg,hover=(GRN,GRN_H) if green else (BLU,BLU_H) if primary else (SLATE,SLATE_H)
    return PillButton(parent,text=text,command=command,bg=bg,hover=hover,fg='#081018' if green else FG,parent_bg=BG_APP,pad_x=9,height=30)

class ReviewTimers:
    """Keep only one callback per purpose and cancel all work on window destruction."""
    def __init__(self,w,inv):
        self.w=w; self.inv=inv; self.jobs={}; self.closed=False
        w.bind('<Destroy>',self.destroy,add='+')
    def schedule(self,key,delay,fn):
        if self.closed: return
        if key in self.jobs: self.w.after_cancel(self.jobs.pop(key))
        def run():
            self.jobs.pop(key,None)
            if not self.closed: fn()
        self.jobs[key]=self.w.after(delay,run)
    def destroy(self,event):
        if event.widget is not self.w: return
        self.closed=True; self.inv.cancel()
        for job in self.jobs.values():
            try: self.w.after_cancel(job)
            except tk.TclError: pass
        self.jobs.clear()

def review(app):
    p=app.choose_project('Review Lock rules','Pick a project to review every file.');
    if not p: return
    w=tk.Toplevel(app.root); w.title('Lock / Keep unlocked'); w.geometry('800x520'); w.configure(bg=BG_APP); studio_window(w)
    q=tk.StringVar(); fl=tk.StringVar(value='All'); status=tk.StringVar(value='Loading files…'); files=[]; last_rules=[None]; loaded=[False]
    bar=tk.Frame(w,bg=BG_APP); bar.pack(fill='x'); studio_entry(bar,textvariable=q).pack(side='left',fill='x',expand=True,ipady=4,padx=(4,4)); ttk.Combobox(bar,textvariable=fl,values=['All','Lock','Keep unlocked','Suggested to Lock'],state='readonly',width=20).pack(side='right')
    tools=tk.Frame(w,bg=BG_APP); tools.pack(side='bottom',fill='x'); tk.Label(w,textvariable=status,bg=BG_APP,fg=DIM,wraplength=600).pack(side='bottom',fill='x')
    tv=scrolltable(w,('file','rule','suggested'),True)
    for k,t in [('file','File / folder'),('rule','Rule'),('suggested','Suggested to Lock')]: tv.heading(k,text=t); tv.column(k,width=180)
    tv.tag_configure('Lock',foreground=GRN); mapping={}; folder_members={}
    def fill(*_):
        if timers.closed or not visible(w): return
        st=lo.state(); a,b=rules(st); skipped=lo.nolock_list(); needle=q.get().casefold(); old={mapping.get(i) for i in tv.selection()}; tv.delete(*tv.get_children()); mapping.clear(); folder_members.clear()
        listed=[]
        for f in files:
            k=lo.norm(f); label='Lock (Open %dm)'%max(0,int((b[k]['relock_at']-time.time()+59)//60)) if k in b else 'Lock' if k in a else 'Keep unlocked'; cand=label=='Keep unlocked' and suggested(f,p,skipped); rel=os.path.relpath(f,p)
            if needle not in rel.casefold() or (fl.get()=='Lock' and not label.startswith('Lock')) or (fl.get()=='Keep unlocked' and label!='Keep unlocked') or (fl.get()=='Suggested to Lock' and not cand): continue
            listed.append((f,rel,label,cand))
        # Display directory rules and make each directory selectable in the same in-app table.
        by_folder={}
        for f,rel,label,cand in listed:
            folder=str(Path(rel).parent)
            if folder!='.': by_folder.setdefault(folder,[]).append((f,label))
        for folder,items in sorted(by_folder.items()):
            n=sum(label.startswith('Lock') for _,label in items)
            text='Lock' if n==len(items) else 'Keep unlocked' if not n else f'{n} Lock · {len(items)-n} Keep unlocked'
            i=tv.insert('','end',values=(folder+os.sep,text,'Folder'),tags=('Lock',) if text=='Lock' else ())
            mapping[i]=os.path.join(p,folder)+os.sep; folder_members[i]=[f for f,_ in items]
            if mapping[i] in old: tv.selection_add(i)
        for f,rel,label,cand in listed:
            i=tv.insert('', 'end',values=(rel,label,'Yes' if cand else ''),tags=('Lock',) if label.startswith('Lock') else ()); mapping[i]=f
            if f in old: tv.selection_add(i)
    def apply(lock):
        targets=[f for i in tv.selection() if i in mapping for f in folder_members.get(i,[mapping[i]])]
        status.set(set_rule(targets,lock)); timers.schedule('fill',1000,fill)
    for text,cmd in [('Set to Lock',lambda:apply(True)),('Set to Keep unlocked',lambda:apply(False)),('Select all shown',lambda:tv.selection_set(tv.get_children())),('Refresh',fill)]: studio_button(tools,text,cmd,green=text=='Set to Lock').pack(side='left',padx=3,pady=4)
    inv=Inventory(); timers=ReviewTimers(w,inv)
    q.trace_add('write',fill); fl.trace_add('write',fill)
    def poll():
        if timers.closed: return
        shown=visible(w)
        if not shown:
            inv.cancel(); timers.schedule('poll',1000,poll); return
        if not loaded[0] and not inv.completed: inv.start([p])
        if not inv.busy and not loaded[0] and inv.completed:
            files.extend(f for fs in inv.result[1].values() for f in fs); loaded[0]=True; status.set(f'{len(files)} files. Choose one or more to change the rule.'); fill()
        st=lo.state(); signature=(st.get('locks'),st.get('temp'),lo.nolock_list())
        if loaded[0] and signature!=last_rules[0]: last_rules[0]=signature; fill()
        timers.schedule('poll',1000,poll)
    timers.schedule('poll',100,poll)
    w.bind('<Unmap>',lambda e:inv.cancel() if e.widget is w else None,add='+')

def show_live_work_without_focus(window):
    from ctypes import wintypes as wt

    user32 = ctypes.windll.user32
    user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
    user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
    user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    user32.EnableWindow.argtypes = [wt.HWND, wt.BOOL]
    ex_style, no_activate = -20, 0x08000000  # GWL_EXSTYLE, WS_EX_NOACTIVATE
    hwnd = int(window.wm_frame(), 16)
    user32.SetWindowLongW(hwnd, ex_style, user32.GetWindowLongW(hwnd, ex_style) | no_activate)
    # Tk can explicitly request activation while mapping. A disabled shell cannot receive it.
    user32.EnableWindow(hwnd, False)
    # Show the shell without activating it before mapping Tk's child widgets.
    user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
    window.state("normal")
    window.update_idletasks()

    current = int(window.wm_frame(), 16)
    user32.SetWindowLongW(current, ex_style, user32.GetWindowLongW(current, ex_style) | no_activate)
    window.attributes("-disabled", False)
    user32.EnableWindow(current, True)
    user32.SetForegroundWindow.argtypes = [wt.HWND]
    activation_binding = None

    def activate(_event=None):
        nonlocal activation_binding
        target = int(window.wm_frame(), 16)
        style = user32.GetWindowLongW(target, ex_style)
        user32.SetWindowLongW(target, ex_style, style & ~no_activate)
        user32.SetForegroundWindow(target)
        if activation_binding:
            window.unbind("<Button-1>", activation_binding)
            activation_binding = None

    # Keep the flag until the user clicks the window or opens Live Work manually.
    activation_binding = window.bind("<Button-1>", activate, add="+")
    return activate


class LiveWork:
    def __init__(self,app):
        self.app=app; self.sessions=Sessions(); self.win=None; self.paused=False; self.last_open=0; self.selected=columns(); self.known={}
        self._activate = None
        self._stopped=False; self._event_stamp=None; self._timer=app.root.after(125,self.tick)
        app.root.bind('<Destroy>',self._destroy,add='+')
    def _destroy(self,event):
        if event.widget is self.app.root:
            self._stopped=True
            if self._timer is not None:
                try: self.app.root.after_cancel(self._timer)
                except tk.TclError: pass
                self._timer=None
    def tick(self):
        self._timer=None
        if self._stopped: return
        try:
            paths=(_event_file(),lo.PUBLIC/'live_disk.jsonl')
            def stamp(path):
                try:
                    st=path.stat(); return (st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_ino)
                except OSError: return None
            signature=tuple(stamp(path) for path in paths)
            # Hidden monitor checks metadata only until a ring changes. Do not scan projects.
            if self.win is None and signature==self._event_stamp: return
            self._event_stamp=signature
            events=read_events(paths[0])+read_events(paths[1]); now=time.time()
            self.sessions.update([e for e in events if now-86400<=e['t']<=now+5])
            ai_events=[e['t'] for e in events if e.get('ai') not in (None,'Unknown') and now-e['t']<=IDLE]
            newest=max(ai_events,default=0)
            if newest>self.last_open and not self.paused and self.win is None:
                self.last_open=newest; self.open(auto=True)
            elif self.win is not None: self.refresh()
        finally:
            if not self._stopped: self._timer=self.app.root.after(125 if self.win is None else 750,self.tick)
    def close(self):
        self.last_open=max([self.last_open]+[r['last'] for r in self.sessions.rows.values()]); self.win.destroy(); self.win=None
    def open(self,auto=False):
        if self.win is not None:
            if not auto:
                self.win.lift()
                if self._activate:
                    self._activate()
            return
        w=self.win=tk.Toplevel(self.app.root); w.withdraw(); w.title('Live Work — what AIs are touching'); w.configure(bg=BG_APP)
        sw,sh=w.winfo_screenwidth(),w.winfo_screenheight(); w.geometry(f'{min(1050,sw-40)}x{min(650,sh-100)}+20+30'); w.protocol('WM_DELETE_WINDOW',self.close)
        self.status=tk.StringVar(); self.q=tk.StringVar(); self.fl=tk.StringVar(value='Active now'); self.pin=tk.BooleanVar(); self.auto=tk.BooleanVar(value=not self.paused)
        tk.Label(w,textvariable=self.status,bg=BG_APP,fg=FG,font=('Segoe UI Semibold',12),anchor='w').pack(fill='x',padx=8,pady=4)
        row=tk.Frame(w,bg=BG_APP); row.pack(fill='x',padx=8)
        studio_entry(row,textvariable=self.q).pack(side='left',fill='x',expand=True,ipady=4,padx=(0,4)); ttk.Combobox(row,textvariable=self.fl,state='readonly',values=['Active now','All today'],width=12).pack(side='right')
        bar=tk.Frame(w,bg=BG_APP); bar.pack(fill='x',padx=8,pady=4)
        studio_button(bar,'Columns',self.settings,primary=True).pack(side='left',padx=(0,4)); studio_button(bar,'Clear idle',lambda:(self.sessions.clear(),self.refresh())).pack(side='left',padx=(0,4))
        studio_check(bar,text='Auto-open',variable=self.auto,command=lambda:setattr(self,'paused',not self.auto.get())).pack(side='left'); studio_check(bar,text='Pin',variable=self.pin,command=lambda:w.attributes('-topmost',self.pin.get())).pack(side='left')
        details=tk.Frame(w,bg=BG_APP); details.pack(side='bottom',fill='x',padx=8,pady=4)
        self.detail=tk.Text(details,height=7,wrap='none',bg=BG_CARD,fg=FG,font=('Consolas',10)); self.detail.pack(fill='both',expand=True); self.detail.tag_configure('plus',foreground=GRN); self.detail.tag_configure('minus',foreground=RED); self.detail.configure(state='disabled')
        actions=tk.Frame(details,bg=BG_APP); actions.pack(fill='x',pady=(4,0)); studio_button(actions,'Lock',lambda:self.act(True),green=True).pack(side='left',padx=(0,4)); studio_button(actions,'Keep unlocked',lambda:self.act(False)).pack(side='left',padx=(0,4)); studio_button(actions,'Undo this change',self.undo).pack(side='left',padx=(0,4)); studio_button(actions,'Save a Copy',self.save_copy).pack(side='left',padx=(0,4))
        self.tv=scrolltable(w,tuple(HEADERS)); self.mapping={}
        for k,t in HEADERS.items(): self.tv.heading(k,text=t,anchor='w'); self.tv.column(k,width=120,stretch=False)
        self.tv.configure(displaycolumns=self.selected); self.tv.bind('<<TreeviewSelect>>',lambda e:self.show_detail()); self.q.trace_add('write',lambda *_:self.refresh()); self.fl.trace_add('write',lambda *_:self.refresh())
        passive = auto and os.name == "nt"
        if passive:
            w.attributes("-disabled", True)
        studio_window(w)
        self._activate = None
        if passive:
            self._activate = show_live_work_without_focus(w)
        else:
            w.deiconify()
        self.refresh()

    def refresh(self):
        if self.win is None: return
        now=time.time(); st=lo.state(); a,b=rules(st); projects=discover(st.get('roots') or []) if not self.known else self.known; self.known=projects
        active=[r for r in self.sessions.rows.values() if now-r['last']<=IDLE]; ais=sorted({r['ai'] for r in active if r['ai']!='Unknown'}); self.status.set(f'{len(active)} files active' + (' · '+', '.join(ais) if ais else ''))
        sel=self.current(); needle=self.q.get().casefold(); wanted=[]
        for k,r in sorted(self.sessions.rows.items(),key=lambda x:x[1]['last'],reverse=True):
            age=now-r['last']; live=age<=IDLE; p=r['path']; project=owner(p,projects); flags=side_flags(r.get('diff','')); label='Lock (Open)' if k in b else 'Lock' if k in a else 'Keep unlocked';
            if self.fl.get()=='Active now' and not live or time.localtime(r['last']).tm_yday!=time.localtime(now).tm_yday or needle not in (p+' '+r['ai']).casefold(): continue
            row=dict(project=projects.get(project,''),file=Path(p).name,folder=str(Path(p).parent),ai=r['ai'],job=r['job'],action=r['action'] if live else 'Idle',elapsed=elapsed(r['last']-r['first'] if not live else now-r['first']),started=time.strftime('%H:%M:%S',time.localtime(r['first'])),last=elapsed(age)+' ago',edits=r['edits'],lines=r['lines'],summary=('Changed lines: '+r['lines']) if r['lines'] else 'No verified text change',flags=flags,size=r['size'],rule=label,copy='Yes' if k in a else 'Not known',human='Yes' if a.get(k,{}).get('human_only') else 'No',test=r.get('test','Not run'))
            wanted.append((k,tuple(row[x] for x in HEADERS)))
        old=set(self.tv.get_children()); new={k for k,_ in wanted}
        for i in old-new: self.tv.delete(i)
        for pos,(k,values) in enumerate(wanted):
            if k in old: self.tv.item(k,values=values); self.tv.move(k,'',pos)
            else: self.tv.insert('',pos,iid=k,values=values)
        if sel and sel['path'] in [self.sessions.rows[k]['path'] for k in new]: self.show_detail()
    def current(self):
        if self.win is None or not self.tv.selection(): return None
        return self.sessions.rows.get(self.tv.selection()[0])
    def show_detail(self):
        r=self.current(); self.detail.configure(state='normal'); self.detail.delete('1.0','end')
        if r:
            self.detail.insert('end',r['path']+'\n'+r['ai']+' · '+r['action']+'\n'+(side_flags(r.get('diff','')) or 'No obvious side-effect flags')+'\n')
            import re
            old_no=new_no=0
            for l in (r.get('diff') or 'No verified text changes yet.').splitlines():
                m=re.match(r'@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@',l)
                if m: old_no,new_no=map(int,m.groups()); prefix=''
                elif l.startswith(('+++','---')): prefix=''
                elif l.startswith('-'): prefix=f'{old_no:5}       '; old_no+=1
                elif l.startswith('+'): prefix=f'      {new_no:5} '; new_no+=1
                elif l.startswith(' '): prefix=f'{old_no:5} {new_no:5} '; old_no+=1; new_no+=1
                else: prefix=''
                self.detail.insert('end',prefix+l+'\n','plus' if l.startswith('+') else 'minus' if l.startswith('-') else '')
        self.detail.configure(state='disabled')
    def act(self,lock):
        r=self.current()
        if r: messagebox.showinfo('Live Work',set_rule([r['path']],lock),parent=self.win)
    def undo(self):
        r=self.current()
        if not r or r.get('before') is None or not r.get('lines'): return messagebox.showinfo('Live Work','No verified earlier text is available to restore.',parent=self.win)
        p=r['path']; current=snapshot(p)
        if current is None or current!=r.get('after'): return messagebox.showwarning('Live Work','The file changed again. Review the newest change first.',parent=self.win)
        if not messagebox.askyesno('Live Work','Restore the exact earlier text? Later changes will not be overwritten.',parent=self.win): return
        st=lo.state(); a,b=rules(st); k=lo.norm(p)
        section=any(lo.norm(e.get('path',''))==k for e in (st.get('sections') or {}).values())
        if k in a or section:
            lo.ask('propose_edit',[p],'You','Undo this exact Live Work change',wait=0,edits=[{'old':current,'new':r['before']}]); return
        try:
            with open(p,'r+b') as stream:
                raw=stream.read(MAX_FILE+1)
                if raw.decode('utf-8-sig')!=current: return messagebox.showwarning('Live Work','The file changed again. Nothing was restored.',parent=self.win)
                prefix=b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
                stream.seek(0); stream.write(prefix+r['before'].encode('utf-8')); stream.truncate()
        except (OSError,UnicodeError):
            return messagebox.showwarning('Live Work','The file could not be restored. No lock was bypassed.',parent=self.win)
        messagebox.showinfo('Live Work','Earlier text restored.',parent=self.win)
    def save_copy(self):
        r=self.current()
        if r:
            project=owner(r['path'],discover(lo.state().get('roots') or []))
            if project and messagebox.askyesno('Live Work','Save a working copy of this project?',parent=self.win): lo.ask('seal',[project],'You','Save a working copy from Live Work',wait=0,lock=False)
    def settings(self):
        w=tk.Toplevel(self.win); w.title('Live Work columns'); w.transient(self.win); w.configure(bg=BG_APP); w.geometry(f'{min(620,w.winfo_screenwidth()-40)}x{min(650,w.winfo_screenheight()-100)}'); studio_window(w)
        buttons=tk.Frame(w,bg=BG_APP); buttons.pack(side='bottom',fill='x',padx=6,pady=6)
        body=tk.Frame(w,bg=BG_APP); body.pack(fill='both',expand=True); c=tk.Canvas(body,bg=BG_APP,highlightthickness=0); c.pack(side='left',fill='both',expand=True); sb=ttk.Scrollbar(body,orient='vertical',command=c.yview); sb.pack(side='right',fill='y'); c.configure(yscrollcommand=sb.set); inner=tk.Frame(c,bg=BG_APP); iid=c.create_window(0,0,window=inner,anchor='nw'); inner.bind('<Configure>',lambda e:c.configure(scrollregion=c.bbox('all'))); c.bind('<Configure>',lambda e:c.itemconfigure(iid,width=e.width)); vs={k:tk.BooleanVar(value=k in self.selected) for k in HEADERS}; masters={}
        def update():
            for g,items in GROUPS.items():
                n=sum(vs[k].get() for k,_,_ in items); v,b=masters[g]; v.set(n==len(items)); b.configure(text=f'{g} ({n}/{len(items)})')
        def toggle(g):
            v,_=masters[g]
            for k,_,_ in GROUPS[g]: vs[k].set(v.get())
            update()
        for g,items in GROUPS.items():
            v=tk.BooleanVar(); b=studio_check(inner,variable=v,command=lambda g=g:toggle(g),font=('Segoe UI Semibold',11)); b.pack(anchor='w',padx=8,pady=(8,0)); masters[g]=(v,b)
            for k,t,_ in items: studio_check(inner,text=t,variable=vs[k],command=update).pack(anchor='w',padx=25)
        def reset():
            for k in vs: vs[k].set(k in DEFAULT)
            update()
        def save():
            selected=[k for k in HEADERS if vs[k].get()]
            try: save_columns(selected)
            except OSError: return messagebox.showerror('Live Work','Could not save columns.',parent=w)
            self.selected=selected; self.tv.configure(displaycolumns=selected); self.tv.fit_soon(); w.destroy()
        for label,cmd in [('Save',save),('Reset to Defaults',reset),('Cancel',w.destroy)]: studio_button(buttons,label,cmd,primary=label=='Save').pack(side='left',padx=4)
        update(); w.grab_set()

def side_flags(diff):
    low=diff.casefold(); return ', '.join(label for label,terms in [('Price',('price','pricing','stripe')),('Tax',('tax','vat')),('Sign-in',('login','sign-in','password','auth')),('Keys',('api_key','private_key','secret_key')),('Delete',('delete','removeitem','unlink'))] if any(x in low for x in terms))
