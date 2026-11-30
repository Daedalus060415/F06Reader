"""Mode-shape views sharing the static viewer's layout and coordinate checks."""
import math
from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk
import f06_parser as P
from f06_static_view import StaticViewer,component_rows


COMPONENTS = {'实部': 'real', '虚部': 'imag', '幅值': 'mag',
              'Real': 'real', 'Imaginary': 'imag', 'Magnitude': 'mag'}


def modal_data(source, component='real'):
    data=P.F06Data();data.path=source.path;data.subcases=list(range(1,len(source.modes)+1))
    data.displacement=P.Table('displacement','Modal eigenvectors',['GRID','TYPE','T1','T2','T3','R1','R2','R3'])
    for index,mode in enumerate(source.modes,1):
        rows=P.mode_component_rows(mode,component)
        for i,row in enumerate(rows):data.displacement.add(list(row),mode.lines[i] if hasattr(mode,'lines') and i<len(mode.lines) else -1,index)
    return data


def relative_components(mode,component='real'):
    rows=[r for r in P.mode_component_rows(mode,component) if len(r)>=8 and r[1]=='G']
    tmax=max((abs(float(v)) for r in rows for v in r[2:5]),default=0.)
    rmax=max((abs(float(v)) for r in rows for v in r[5:8]),default=0.)
    return tmax,rmax


class ModalViewer(StaticViewer):
    def __init__(self,app,data,mode_index=0,f06_path=''):
        self.mode_source=data;self._last_mode=None;self.mode_index=mode_index;self.is_modal=True
        self._classic=None
        self.complex_modes=any(getattr(m,'is_complex',False) for m in data.modes)
        self.complex_component='real'
        super().__init__(app,modal_data(data),mode_index+1)
        self.title('SOL145 颤振复模态 / 弯曲与扭转' if getattr(data,'sol',None)==145 else 'SOL103 模态振型 / 弯曲与扭转')
        self.case_label.configure(text='模态列表序号')
        self.notebook.tab(0,text='三维振型');self.notebook.tab(1,text='模态频率 / 相对幅值')
        self.component_note.configure(text='模态平移、转角分别按各自全模型最大分量归一化；无物理变形单位，不能据此比较平移与转角能量。')
        if self.complex_modes:
            ttk.Label(self.top_controls,text='复模态分量').pack(side='left',padx=(10,3))
            self.component_var=tk.StringVar(value='实部')
            combo=ttk.Combobox(self.top_controls,textvariable=self.component_var,state='readonly',
                               values=('实部','虚部','幅值'),width=6)
            combo.pack(side='left')
            combo.bind('<<ComboboxSelected>>',self._complex_component_changed)
        table=self.summary_table;table.delete(*table.get_children());table.configure(columns=('index','mode','case','frequency'))
        for key,label in zip(('index','mode','case','frequency'),('列表序号','实际模态号','SUBCASE','频率 Hz')):table.heading(key,text=label,anchor='w');table.column(key,anchor='w',width=150)
        for i,mode in enumerate(data.modes,1):
            table.insert('','end',values=(i,mode.mode,mode.subcase if mode.subcase is not None else '',mode.cycles))
        ttk.Button(self.top_controls,text='动画 / 节点拾取',command=self.open_classic).pack(side='left',padx=5)
        ttk.Button(self.top_controls,text='自动放大',command=self.auto_scale).pack(side='left')
        # Eigenvector amplitudes are arbitrary.  Showing scale 1 on a 30-unit
        # model made a valid mode look like a flat line, so start with a
        # readable automatic scale (the user can still type any multiplier).
        # Use the available screen height for the 3D window: a taller canvas
        # gives a larger square plot while keeping the X/Y/Z coordinate box.
        height=max(800,min(1000,self.winfo_screenheight()-70))
        self.geometry('1200x%d+20+20'%height)
        self.update_idletasks()
        if self.geom is not None:
            self.auto_scale()
        self._compact_buttons()
        self.update_idletasks()

    def _compact_buttons(self):
        """Keep the dense 3D toolbar on one line while the main UI uses larger text."""
        style=ttk.Style(self)
        short=('Microsoft YaHei UI',9)
        style.configure('Modal.TButton',font=short,padding=(9,5))
        style.configure('Modal.TLabel',font=short)
        style.configure('Modal.TCheckbutton',font=short)
        style.configure('Modal.TRadiobutton',font=short)
        style.configure('Modal.TCombobox',font=short)
        style.configure('Modal.TEntry',font=short)
        styles={ttk.Button:'Modal.TButton',ttk.Label:'Modal.TLabel',
                ttk.Checkbutton:'Modal.TCheckbutton',ttk.Radiobutton:'Modal.TRadiobutton',
                ttk.Combobox:'Modal.TCombobox',ttk.Entry:'Modal.TEntry'}
        def walk(widget):
            for child in widget.winfo_children():
                for kind,name in styles.items():
                    if isinstance(child,kind):child.configure(style=name);break
                walk(child)
        walk(self)

    def _complex_component_changed(self,_event=None):
        self.complex_component=COMPONENTS.get(self.component_var.get(),'real')
        self.data=modal_data(self.mode_source,self.complex_component)
        self.draw()

    def open_classic(self):
        from f06_mode_view import ModeShapeViewer
        if self._classic is not None and self._classic.winfo_exists():self._classic.close()
        self._classic=ModeShapeViewer(self,self.mode_source,int(self.sid.get())-1,self.mode_source.path)
        if self.geom:
            self._classic.geometry_data=self.geom
            self._classic.bdf_lbl.configure(text=self.geom.path)
            self._classic._prepare_mode();self._classic._render()

    def draw_sweep(self):
        self.sweep_fig.clear();ax=self.sweep_fig.add_subplot(111)
        modes=self.mode_source.modes
        ax.bar(range(1,len(modes)+1),[m.cycles or 0. for m in modes],color='#2563eb')
        ax.set_xlabel('Mode list index (see table)');ax.set_ylabel('Frequency (Hz)');ax.grid(True,axis='y',alpha=.3)
        self.sweep_fig.tight_layout();self.sweep_canvas.draw_idle()

    def draw(self):
        index=int(self.sid.get())-1;mode=self.mode_source.modes[index];self.mode_index=index
        super().draw()
        if self.geom is None:return
        ax=self.fig.axes[0]
        kind='COMPLEX mode' if getattr(mode,'is_complex',False) else 'Mode'
        extra=''
        if getattr(mode,'is_complex',False):
            comp={'real':'real part','imag':'imaginary part','mag':'magnitude'}.get(self.complex_component,'real part')
            extra=' | %s'%comp
            if getattr(mode,'velocity',None) is not None:
                extra+=' | V=%.6g'%mode.velocity
        ax.set_title('%s %s | SUBCASE %s | f=%.6g Hz%s | arbitrary eigenvector amplitude\nColor: %s | Geometry: %s'%(kind,mode.mode,mode.subcase,mode.cycles or 0.,extra,self.cloud_field.get(),self.shape_field.get()))
        if relative_components(mode,self.complex_component)[0]==0 and self.cloud_field.get() in ('|U|','T1','T2','T3') and len(self.fig.axes)>1:
            self.fig.delaxes(self.fig.axes[1])
        for axis in self.projection_fig.axes:axis.set_title(axis.get_title()+' (modal display scale)')
        if not self.shape_field.get().startswith('R'):self.status.set('模态振幅任意，打开时已按模型尺寸自动放大（倍率见工具栏）；可自行输入倍率或点击“自动放大”。平移与转角曲线分组归一化，不能作为两者能量比例。')
        self.canvas.draw_idle()

    def load_bdf(self):
        super().load_bdf()
        if self.geom is not None:
            self.auto_scale()

    def auto_scale(self):
        if self.geom is None:return
        mode=self.mode_source.modes[int(self.sid.get())-1]
        if self.shape_field.get().startswith('R'):
            maximum=relative_components(mode,self.complex_component)[1];scale=.35/maximum if maximum else 1.
        else:
            maximum=max((math.sqrt(sum(float(v)**2 for v in r[2:5])) for r in P.mode_component_rows(mode,self.complex_component) if len(r)>=5),default=0.)
            scale=.08*self.geom.diagonal()/maximum if maximum else 1.
        self.scale.set('%.6g'%scale);self.draw()

    def draw_components(self,sid,points,segments):
        super().draw_components(sid,points,segments)
        mode=self.mode_source.modes[sid-1]
        rows=P.mode_component_rows(mode,self.complex_component)
        tmax,rmax=relative_components(mode,self.complex_component)
        a,b=self.component_fig.axes
        for line in a.lines:line.set_ydata([float(v)/(tmax or 1.) for v in line.get_ydata()])
        for line in b.lines:line.set_ydata([math.radians(float(v))/(rmax or 1.) for v in line.get_ydata()])
        a.set_ylabel(self.bending_component.get()+' / max|T component|')
        b.set_ylabel('R%d / max|R component|'%('XYZ'.index(self.span_axis.get())+1))
        for ax in (a,b):ax.relim();ax.autoscale_view()
        rms=[sum(float(r[i])**2 for r in rows if len(r)>=8 and r[1]=='G') for i in range(2,8)]
        translation=max(range(3),key=lambda i:rms[i]);rotation=max(range(3),key=lambda i:rms[i+3])
        kind='COMPLEX mode' if getattr(mode,'is_complex',False) else 'Mode'
        a.set_title('%s %s | translation: %s | rotation: %s | inspect curves for bending/torsion coupling'%(kind,mode.mode,'T%d'%(translation+1) if sum(rms[:3]) else 'zero','R%d'%(rotation+1) if sum(rms[3:]) else 'zero'))
        self.component_fig.tight_layout();self.component_canvas.draw_idle()

    def export_csv(self):
        from tkinter import filedialog
        import csv
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.csv',filetypes=[('CSV','*.csv')])
        if not path:return
        with open(path,'w',encoding='utf-8-sig',newline='') as stream:
            w=csv.writer(stream);w.writerow(('Mode','SUBCASE','Frequency_Hz','Tmax_component_relative','Rmax_component_relative'))
            for mode in self.mode_source.modes:w.writerow((mode.mode,mode.subcase,mode.cycles,*relative_components(mode,self.complex_component)))

    def close(self):
        if self._classic is not None and self._classic.winfo_exists():self._classic.close()
        super().close()
