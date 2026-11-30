"""Readable flutter plots: condition groups, explicit filters and point inspection."""
import math
import csv
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
import numpy as np


def flight_key(point):return (point.subcase,point.mach,point.rho,point.method,point.config)


def group_label(key):
    sid,mach,rho,method,config=key
    return '%s | M=%s | rho/rhoref=%s | %s%s'%('SC '+str(sid) if sid is not None else 'GLOBAL',
        '%g'%mach if mach is not None else '?','%g'%rho if rho is not None else '?',method or '?',' | '+config if config else '')


def valid(value):return value is not None and math.isfinite(value)


def sample_positive(rows,threshold=.001):
    return next((r for r in rows if valid(r.velocity) and valid(r.damping) and valid(r.frequency) and r.damping>threshold and abs(r.frequency)>1e-6),None)


class FlutterDashboard:
    ALL='全部工况组（各组分别连线）'
    def __init__(self,host,data,kind):
        self.host=host;self.data=data;self.kind=kind;self.points=list(data.flutter_points);self.cids=[];self.busy=False
        self.groups=[]
        for p in self.points:
            key=flight_key(p)
            if key not in self.groups:self.groups.append(key)
        for name,default in [('flight_group',''),('flutter_display','总览'),('frequency_low',''),('frequency_high','')]:
            if not hasattr(host,name):setattr(host,name,tk.StringVar(value=default))
        if not hasattr(host,'show_arrows'):host.show_arrows=tk.BooleanVar(value=False)
        groupnames=[group_label(g) for g in self.groups]
        legacy=host.flutter_branch.get() if kind=='flutter' else host.root_branch.get()
        legacy_points=[p for p in self.points if host._branch_label(p)==legacy]
        if legacy_points:host.flight_group.set(group_label(flight_key(legacy_points[0])))
        if host.flight_group.get() not in groupnames+[self.ALL]:host.flight_group.set(groupnames[0] if groupnames else self.ALL)
        ttk.Label(host.ctrl,text='工况组').pack(side='left')
        ttk.Button(host.ctrl,text='读图帮助',command=lambda:host.app.show_learning('SOL 145')).pack(side='right',padx=3)
        box=ttk.Combobox(host.ctrl,textvariable=host.flight_group,values=groupnames+[self.ALL],state='readonly',width=44)
        box.pack(side='left',padx=5);box.bind('<<ComboboxSelected>>',lambda e:self.rebuild())
        ttk.Checkbutton(host.ctrl,text='包含零频 / 实根分支',variable=host.include_rigid,command=self.rebuild).pack(side='left',padx=5)
        if kind=='flutter':ttk.Checkbutton(host.ctrl,text='V 对数轴',variable=host.log_x,command=self.redraw).pack(side='left')
        else:
            for text,value in [('Re–Im','complex'),('f–g','gf')]:
                ttk.Radiobutton(host.ctrl,text=text,value=value,variable=host.root_plane,command=self.redraw).pack(side='left')
        outer=ttk.Panedwindow(host.plot_holder,orient='horizontal');outer.pack(fill='both',expand=True)
        panel=ttk.Frame(outer,width=270);outer.add(panel,weight=0)
        plot=ttk.Frame(outer);outer.add(plot,weight=1)
        ttk.Label(panel,text='分支列表：Ctrl / Shift 多选').pack(anchor='w',padx=5,pady=5)
        options=ttk.Combobox(panel,textvariable=host.flutter_display,values=['总览','仅所选','所选+背景'],state='readonly',width=22)
        options.pack(fill='x',padx=5);options.bind('<<ComboboxSelected>>',lambda e:self.redraw())
        filters=ttk.Frame(panel);filters.pack(fill='x',padx=5,pady=5)
        ttk.Label(filters,text='f 范围').grid(row=0,column=0)
        ttk.Entry(filters,textvariable=host.frequency_low,width=7).grid(row=0,column=1)
        ttk.Label(filters,text='至').grid(row=0,column=2)
        ttk.Entry(filters,textvariable=host.frequency_high,width=7).grid(row=0,column=3)
        ttk.Label(panel,text='周/模型时间（SI: Hz）；留空不裁剪',wraplength=260).pack(anchor='w',padx=5)
        actions=ttk.Frame(panel);actions.pack(fill='x',padx=5,pady=3)
        ttk.Button(actions,text='应用范围',command=self.rebuild).pack(side='left')
        ttk.Button(actions,text='恢复总览',command=self.reset).pack(side='left',padx=3)
        ttk.Label(panel,text='查找分支（如 P5 / M=0.06）').pack(anchor='w',padx=5)
        self.search=tk.StringVar();entry=ttk.Entry(panel,textvariable=self.search);entry.pack(fill='x',padx=5,pady=3)
        entry.insert(0,'');self.search.trace_add('write',lambda *a:self.rebuild())
        treebox=ttk.Frame(panel);treebox.pack(fill='both',expand=True,padx=5)
        self.tree=ttk.Treeview(treebox,columns=('point','freq','g'),show='headings',selectmode='extended',height=9)
        for name,title,width in [('point','分支',105),('freq','f 范围',105),('g','g 最大',75)]:
            self.tree.heading(name,text=title);self.tree.column(name,width=width,anchor='w',stretch=False)
        ys=ttk.Scrollbar(treebox,orient='vertical',command=self.tree.yview);xs=ttk.Scrollbar(treebox,orient='horizontal',command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set,xscrollcommand=xs.set)
        self.tree.grid(row=0,column=0,sticky='nsew');ys.grid(row=0,column=1,sticky='ns');xs.grid(row=1,column=0,sticky='ew')
        treebox.rowconfigure(0,weight=1);treebox.columnconfigure(0,weight=1)
        self.tree.bind('<<TreeviewSelect>>',self.select)
        self.tree.bind('<Control-a>',lambda e:(self.tree.selection_set(self.tree.get_children()),'break')[-1])
        if kind=='root_locus':ttk.Checkbutton(panel,text='选中分支显示末段箭头',variable=host.show_arrows,command=self.redraw).pack(anchor='w',padx=5,pady=4)
        self.count=tk.StringVar();ttk.Label(panel,textvariable=self.count,wraplength=270).pack(fill='x',padx=5,pady=4)
        self.info=tk.Text(panel,height=7,width=30,wrap='word',state='disabled',font=('Microsoft YaHei UI',9));self.info.pack(fill='x',padx=5,pady=3)
        buttons=ttk.Frame(panel);buttons.pack(fill='x',padx=5,pady=4)
        ttk.Button(buttons,text='跳到 F06 样点',command=self.raw).pack(side='left')
        ttk.Button(buttons,text='导出分支表',command=self.export).pack(side='left',padx=3)
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg,NavigationToolbar2Tk
        self.fig=Figure(figsize=(10,6),dpi=100,facecolor='white');host.fig=self.fig
        self.canvas=FigureCanvasTkAgg(self.fig,master=plot);host.canvas=self.canvas
        NavigationToolbar2Tk(self.canvas,plot);self.canvas.get_tk_widget().pack(fill='both',expand=True)
        self.cids=[self.canvas.mpl_connect('motion_notify_event',self.hover_event),self.canvas.mpl_connect('button_press_event',self.click)]
        self.active_row=None;self.active_point=None;self.inspect_points=[];self.hover=None;self.last_hover=None
        self.rebuild(legacy_points=legacy_points)

    def limits(self):
        values=[]
        for variable in (self.host.frequency_low,self.host.frequency_high):
            text=variable.get().strip();value=float(text) if text else None
            if value is not None and (not math.isfinite(value) or value<0):raise ValueError('频率范围需为非负有限数。')
            values.append(value)
        if all(v is not None for v in values) and values[0]>values[1]:raise ValueError('频率下界不能大于上界。')
        return values

    def row_allowed(self,row):
        lo,hi=self._limits
        if lo is None and hi is None:return True
        return valid(row.frequency) and (lo is None or abs(row.frequency)>=lo) and (hi is None or abs(row.frequency)<=hi)

    def rebuild(self,legacy_points=None):
        try:self._limits=self.limits()
        except ValueError as exc:messagebox.showerror('频率范围',str(exc),parent=self.host);return
        self.busy=True;selected=set(self.tree.selection());self.tree.delete(*self.tree.get_children());self.visible=[]
        for i,p in enumerate(self.points):
            if self.host.flight_group.get()!=self.ALL and group_label(flight_key(p))!=self.host.flight_group.get():continue
            if not self.host.include_rigid.get() and not any(valid(r.frequency) and abs(r.frequency)>1e-6 for r in p.rows):continue
            if not any(self.row_allowed(r) for r in p.rows):continue
            text=('P%d'%p.point)+(' M=%g'%p.mach if self.host.flight_group.get()==self.ALL and p.mach is not None else '')
            if self.search.get().lower() not in (text+' '+group_label(flight_key(p))).lower():continue
            fs=[abs(r.frequency) for r in p.rows if valid(r.frequency)];gs=[r.damping for r in p.rows if valid(r.damping)]
            self.tree.insert('','end',iid=str(i),values=(text,'%.3g–%.3g'%(min(fs),max(fs)) if fs else '—','%.4g'%max(gs) if gs else '—'))
            self.visible.append(i)
        if legacy_points:
            selected={str(i) for i,p in enumerate(self.points) if any(p is target for target in legacy_points)}
            self.host.flutter_display.set('仅所选')
        self.tree.selection_set([key for key in selected if self.tree.exists(key)])
        if not any(self.points[i] is self.active_point for i in self.visible):
            self.active_point=None;self.active_row=None
            self.info.configure(state='normal');self.info.delete('1.0','end');self.info.configure(state='disabled')
        if not self.tree.selection() and self.host.flutter_display.get()!='总览':self.host.flutter_display.set('总览')
        self.busy=False;self.redraw()

    def select(self,event=None):
        if self.busy:return
        if self.tree.selection() and self.host.flutter_display.get()=='总览':self.host.flutter_display.set('所选+背景')
        self.redraw()

    def reset(self):
        self.host.frequency_low.set('');self.host.frequency_high.set('');self.search.set('')
        self.host.flutter_display.set('总览');self.tree.selection_remove(*self.tree.selection());self.rebuild()

    def redraw(self):
        self.fig.clear();self.inspect_points=[];self.last_hover=None;self.hover=None
        selected={int(i) for i in self.tree.selection()};mode=self.host.flutter_display.get()
        display=[i for i in self.visible if mode!='仅所选' or i in selected]
        if self.kind=='flutter':
            ax=self.fig.add_subplot(211);other=self.fig.add_subplot(212,sharex=ax);axes=[ax,other]
            ax.axhline(0,color='#475569',lw=1);ax.set_ylabel('g',fontsize=10);ax.set_title('V–g',fontsize=11)
            other.set_ylabel('f (cycles/model time; SI: Hz)',fontsize=10);other.set_xlabel('V (model velocity unit; SI: m/s)',fontsize=10);other.set_title('V–f',fontsize=11)
            ax.tick_params(labelbottom=False)
            if self.host.log_x.get():
                for a in axes:a.set_xscale('log')
        else:
            ax=self.fig.add_subplot(111);axes=[ax]
            if self.host.root_plane.get()=='complex':
                ax.axvline(0,color='#64748b',ls='--',lw=1);ax.set_xlabel('Re(λ) (1/model time)',fontsize=10);ax.set_ylabel('Im(λ) (1/model time)',fontsize=10)
            else:
                ax.axhline(0,color='#64748b',ls='--',lw=1);ax.set_xlabel('f (cycles/model time; SI: Hz)',fontsize=10);ax.set_ylabel('g',fontsize=10)
        import matplotlib
        from matplotlib.colors import Normalize
        from matplotlib.cm import ScalarMappable
        cmap=matplotlib.colormaps['viridis'];palette=matplotlib.colormaps['turbo']
        velocities=[r.velocity for i in display for r in self.points[i].rows if valid(r.velocity) and self.row_allowed(r)]
        vmin=min(velocities) if velocities else 0;vmax=max(velocities) if velocities else 1
        norm=Normalize(vmin,vmax if vmax>vmin else vmin+1)
        for i in display:
            p=self.points[i];focus=i in selected;back=mode=='所选+背景' and not focus
            color='#c1c9d4' if back else palette((max(p.point,1)*.61803398875)%1)
            alpha=.35 if back else .8;lw=2.1 if focus else .9
            rows=list(p.rows) # printing order; never connect different Mach/density groups
            sample=sample_positive(rows)
            if self.kind=='flutter':
                xs=[r.velocity if valid(r.velocity) and self.row_allowed(r) and (not self.host.log_x.get() or r.velocity>0) else np.nan for r in rows]
                for a,field in ((axes[0],'damping'),(axes[1],'frequency')):
                    ys=[getattr(r,field) if valid(getattr(r,field)) and self.row_allowed(r) else np.nan for r in rows]
                    a.plot(xs,ys,color=color,alpha=alpha,lw=lw,marker='o' if focus or len(display)<=8 else None,ms=3,
                           label=self.host._branch_label(p))
                    for x,y,r in zip(xs,ys,rows):
                        if valid(x) and valid(y):self.inspect_points.append((a,x,y,i,r))
                if sample and not back and self.row_allowed(sample):
                    axes[0].scatter([sample.velocity],[sample.damping],marker='*',s=65,color=color,zorder=5)
            else:
                if self.host.root_plane.get()=='complex':pairs=[(r.real,r.imag) for r in rows]
                else:pairs=[(r.frequency,r.damping) for r in rows]
                mask=[valid(x) and valid(y) and valid(r.velocity) and self.row_allowed(r) for (x,y),r in zip(pairs,rows)]
                xs=[x if ok else np.nan for (x,y),ok in zip(pairs,mask)];ys=[y if ok else np.nan for (x,y),ok in zip(pairs,mask)]
                ax.plot(xs,ys,color='#334155' if focus else '#cbd5e1',lw=lw,alpha=alpha,label=self.host._branch_label(p))
                use=[(x,y,r) for (x,y),r,ok in zip(pairs,rows,mask) if ok]
                if use:
                    ax.scatter([x for x,y,r in use],[y for x,y,r in use],c=[r.velocity for x,y,r in use],norm=norm,cmap=cmap,
                               s=28 if focus else 12,alpha=.25 if back else .75,edgecolors='none')
                    self.inspect_points.extend((ax,x,y,i,r) for x,y,r in use)
                    if focus and len(selected)<=8:
                        x,y,r=use[0];ax.annotate('P%d'%p.point,(x,y),xytext=(5,6),textcoords='offset points',fontsize=9)
                    if focus and len(selected)<=8 and self.host.show_arrows.get() and len(rows)>1 and all(mask[-2:]):
                        ax.annotate('',xy=pairs[-1],xytext=pairs[-2],arrowprops=dict(arrowstyle='->',color='#334155',lw=1))
                if sample and focus and self.row_allowed(sample):
                    x=sample.real if self.host.root_plane.get()=='complex' else sample.frequency
                    y=sample.imag if self.host.root_plane.get()=='complex' else sample.damping
                    if valid(x) and valid(y):ax.scatter([x],[y],marker='*',s=90,color='#dc2626',zorder=6)
        for a in axes:self.host._style_axes(a)
        if self.kind=='root_locus' and velocities:
            cbar=self.fig.colorbar(ScalarMappable(norm=norm,cmap=cmap),ax=ax,pad=.02,fraction=.035)
            cbar.set_label('V (model velocity unit)',fontsize=9)
        label=self.host.flight_group.get()
        self.fig.suptitle(('V–g / V–f' if self.kind=='flutter' else 'Root locus')+' · '+label,fontsize=11)
        note='Star: first printed g > 0.001 sample; NOT an interpolated flutter boundary.'
        self.fig.text(.02,.025,note+'\nPOINT is an output branch ID; mode continuity must be checked.',fontsize=8,color='#64748b')
        self.fig.subplots_adjust(left=.11,right=.96 if self.kind=='flutter' else .9,top=.9,bottom=.16,hspace=.32)
        if not display:ax.text(.5,.5,'No branch selected / no data under filter',transform=ax.transAxes,ha='center')
        self.count.set('当前组 %d 条；显示 %d 条；选中 %d 条。\n点击曲线 / 样点查看参数和原文；没有隐藏的频率裁剪。'%(len(self.visible),len(display),len(selected)))
        self.canvas.draw_idle()

    def nearest(self,event):
        if event.inaxes is None or event.x is None:return None
        candidates=[entry for entry in self.inspect_points if entry[0] is event.inaxes]
        if not candidates:return None
        display=event.inaxes.transData.transform([(x,y) for a,x,y,i,r in candidates])
        dist=(display[:,0]-event.x)**2+(display[:,1]-event.y)**2
        index=int(np.argmin(dist));return candidates[index] if dist[index]<=100 else None

    def hover_event(self,event):
        entry=self.nearest(event)
        if entry is None:
            if self.hover is not None and self.hover.get_visible():self.hover.set_visible(False);self.canvas.draw_idle()
            self.last_hover=None;return
        ax,x,y,i,row=entry;token=(i,row.line,id(ax))
        if self.last_hover==token:return
        if self.hover is not None:self.hover.remove()
        p=self.points[i]
        fmt=lambda value:'%g'%value if valid(value) else '?'
        text='P%s · M=%s · rho/rhoref=%s\nV=%s  g=%s  f=%s\nF06 line %s'%(p.point,p.mach,p.rho,fmt(row.velocity),fmt(row.damping),fmt(row.frequency),row.line+1)
        self.hover=ax.annotate(text,(x,y),textcoords='offset points',xytext=(10,10),fontsize=9,
            bbox=dict(boxstyle='round',fc='white',ec='#94a3b8',alpha=.96),zorder=20,annotation_clip=False)
        self.last_hover=token;self.canvas.draw_idle()

    def click(self,event):
        toolbar=getattr(self.canvas,'toolbar',None)
        if toolbar is not None and toolbar.mode:return
        entry=self.nearest(event)
        if entry is None:return
        a,x,y,i,row=entry;self.active_row=row;self.active_point=self.points[i]
        self.tree.selection_set(str(i));self.tree.see(str(i));self.host.flutter_display.set('所选+背景')
        p=self.points[i]
        body=group_label(flight_key(p))+'\nPOINT %s\nV=%s\ng=%s\nf=%s\nRe=%s · Im=%s\nF06 行 %s'%(p.point,row.velocity,row.damping,row.frequency,row.real,row.imag,row.line+1)
        self.info.configure(state='normal');self.info.delete('1.0','end');self.info.insert('1.0',body);self.info.configure(state='disabled')
        self.redraw()

    def raw(self):
        if self.active_row is not None:self.host.app.open_raw(self.active_row.line,'FLUTTER SUMMARY sample')
        elif self.tree.selection():
            p=self.points[int(self.tree.selection()[0])]
            if p.rows:self.host.app.open_raw(p.rows[0].line,'FLUTTER SUMMARY POINT '+str(p.point))

    def export(self):
        path=filedialog.asksaveasfilename(parent=self.host,defaultextension='.csv',filetypes=[('CSV','*.csv')])
        if not path:return
        with open(path,'w',encoding='utf-8-sig',newline='') as handle:
            writer=csv.writer(handle);writer.writerow(['SUBCASE','POINT','Mach','density ratio','method','V','g','f','Re','Im','F06 line'])
            for i in self.visible:
                p=self.points[i]
                for r in p.rows:
                    if self.row_allowed(r):writer.writerow([p.subcase,p.point,p.mach,p.rho,p.method,r.velocity,r.damping,r.frequency,r.real,r.imag,r.line+1])

    def close(self):
        for cid in self.cids:self.canvas.mpl_disconnect(cid)


def show(host,data,kind):
    host.kind=kind;host._clear_ctrl();host._clear_plot()
    host.title_lbl.configure(text='V–g / V–f · 分组与分支检查' if kind=='flutter' else '根轨迹 · 点选检查')
    if not data.flutter_points:host._empty('未解析到 FLUTTER SUMMARY');return
    host._flutter_dashboard=FlutterDashboard(host,data,kind)
