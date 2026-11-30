"""SOL144 static displacement and trim sweep visualization, without data edits."""
import math
import re
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import f06_geometry as G


def _fmt(value, spec='%.4g'):
    try:
        return spec % float(value)
    except (TypeError, ValueError):
        return '—'


def condition_line(conditions, sid):
    """Readable M / V / q / alpha for one SUBCASE (whatever the F06 printed)."""
    item = (conditions or {}).get(sid, {}) or {}
    parts = []
    if 'mach' in item: parts.append('M=%s' % _fmt(item['mach']))
    if 'v' in item: parts.append('V=%s m/s' % _fmt(item['v']))
    if 'q' in item: parts.append('q=%s Pa' % _fmt(item['q'], '%.6g'))
    if 'alpha' in item: parts.append('α=%s°' % _fmt(item['alpha']))
    return ' · '.join(parts)


def sweep_rows(data):
    cached = getattr(data, '_sweep_rows_cache', None)
    if cached is not None: return cached
    speeds={}
    for line,sid in data.subcase_markers:
        for text in data.lines[max(0,line-3):line+1]:
            match=re.search(r'\bV\s*=\s*([\d.+Ee-]+)\s*M\s*/\s*S',text,re.I)
            if match:speeds[sid]=float(match[1])
    alphas={}
    if data.trim:
        for row,sid in zip(data.trim.rows,data.trim.subcases):
            if len(row)>6 and str(row[1]).strip().upper()=='ANGLEA':
                try:alphas[sid]=float(row[6])
                except (TypeError,ValueError):pass
    maxima={}
    if data.displacement:
        for row,sid in zip(data.displacement.rows,data.displacement.subcases):
            if len(row)>=5 and row[1]=='G':
                try:value=math.sqrt(sum(float(v)*float(v) for v in row[2:5]))
                except (TypeError,ValueError):continue
                if not math.isfinite(value):continue
                if sid not in maxima or value>maxima[sid]:maxima[sid]=value
    conditions=getattr(data,'conditions',{}) or {}
    rows=[]
    for sid in (data.subcases or [None]):
        item=conditions.get(sid,{}) if sid is not None else {}
        rows.append((sid,speeds.get(sid,item.get('v')),alphas.get(sid,item.get('alpha')),
                     maxima.get(sid,0.),item.get('mach'),item.get('q')))
    data._sweep_rows_cache=rows
    return rows


def translations(data):
    if not data.displacement:return {}
    result={}
    for r in data.displacement.rows:
        if len(r)>=5 and r[1]=='G':
            value=tuple(float(v) for v in r[2:5])
            if not all(math.isfinite(x) for x in value):raise ValueError('Nonfinite displacement')
            gid=int(r[0])
            if gid in result and result[gid]!=value:raise ValueError('Multiple SUBCASE results mixed: select one case')
            result[gid]=value
    return result


def number(text):
    text=text.strip().replace('D','E').replace('d','e')
    if not text:return 0.
    if 'e' not in text.lower():text=re.sub(r'(?<=\d)([+-]\d+)$',r'E\1',text)
    value=float(text)
    if not math.isfinite(value):raise ValueError('Nonfinite coordinate')
    return value


def contour_values(data,field,modal=False):
    """Signed translations/rotations, with separate modal normalization groups."""
    values={}
    rows=[r for r in data.displacement.rows if len(r)>=8 and r[1]=='G'] if data.displacement else []
    rotating=field.startswith('R') or field=='|R|'
    offset=5 if rotating else 2
    denominator=max((abs(float(v)) for r in rows for v in r[offset:offset+3]),default=0.) or 1.
    for r in rows:
        if field in ('|U|','|R|'):value=math.sqrt(sum(float(x)**2 for x in r[offset:offset+3]))
        else:value=float(r[offset+int(field[1])-1])
        if not math.isfinite(value):raise ValueError('Nonfinite contour value')
        values[int(r[0])]=value/denominator if modal else math.degrees(value) if rotating else value
    unit='relative eigenvector amplitude' if modal else 'deg' if rotating else 'model length'
    return values,unit


def static_geometry(path,text=None):
    """Basic-coordinate wireframe; never pretend CP/CD vectors are basic."""
    geom=G.BdfGeometry(path=str(path));geom.entry_counts={};pending=[]
    def flush():
        if not pending:return
        fields=pending[:];pending.clear();name=fields[0].upper()
        geom.entry_counts[name]=geom.entry_counts.get(name,0)+1
        if name.startswith('GRID*'):raise ValueError('此静力视图暂不支持 GRID* 大字段；请选择规范化小字段/自由字段 BDF。')
        if name=='GRDSET' and any(x.strip() and x.strip()!='0' for x in (fields+['']*9)[2:3]+(fields+['']*9)[6:7]):
            raise ValueError('GRDSET 使用非基本坐标系，暂不能可靠显示。')
        if name=='INCLUDE':raise ValueError('请先提供展开 INCLUDE 后的 BDF，避免显示不完整几何。')
        if name=='GRID':
            fields+=['']*max(0,10-len(fields))
            if int(fields[2] or 0)!=0 or int(fields[7] or 0)!=0:
                raise ValueError('GRID %s 使用非基本 CP/CD，暂不支持此静力视图的坐标转换。'%fields[1])
            geom.nodes[int(fields[1])]=tuple(number(v) for v in fields[3:6])
        elif name in ('CBEAM','CBAR','CROD','RBAR'):
            geom.beams.append((int(fields[1]),name,int(fields[3] if name!='RBAR' else fields[2]),int(fields[4] if name!='RBAR' else fields[3])))
        elif name=='CONROD':geom.beams.append((int(fields[1]),name,int(fields[2]),int(fields[3])))
        elif name=='RBE2':
            for value in fields[4:]:
                if value.strip().isdigit():geom.beams.append((int(fields[1]),name,int(fields[2]),int(value)))
                elif value.strip():break  # Optional real ALPHA/TREF, not node IDs.
        elif name in ('CQUAD4','CTRIA3'):
            count=4 if name=='CQUAD4' else 3
            geom.shells.append((int(fields[1]),name,tuple(int(x) for x in fields[3:3+count])))
    for raw in (text if text is not None else Path(path).read_text(encoding='utf-8-sig',errors='replace')).splitlines():
        body=raw.split('$',1)[0].rstrip()
        if not body.strip():continue
        if ',' in body:
            parts=[x.strip() for x in body.split(',')]
        else:parts=[body[i:i+8].strip() for i in range(0,72,8)]
        if parts[0] in ('','+','*') or parts[0].startswith('+'):
            pending.extend(parts[1:])
        else:flush();pending.extend(parts)
    flush()
    if not geom.nodes:raise ValueError('BDF has no usable GRID coordinates')
    return geom


def displaced_points(geometry,displacement,scale):
    scale=float(scale)
    if not math.isfinite(scale) or scale<0:raise ValueError('放大倍数必须是有限非负数。')
    return {g:tuple(p[i]+scale*displacement[g][i] for i in range(3)) for g,p in geometry.nodes.items() if g in displacement}


def component_rows(data,geometry,axis=1,translation=2,node_ids=None):
    """Signed nodal components; no averaging, normalization or rigid-motion removal."""
    if node_ids is None:
        node_ids={g for _,kind,a,b in geometry.beams if kind not in ('RBAR','RBE2') for g in (a,b)}
        if not node_ids:node_ids=set(geometry.nodes)
    rows=[]
    if data.displacement:
        for r in data.displacement.rows:
            gid=int(r[0])
            if gid in node_ids and gid in geometry.nodes and r[1]=='G' and len(r)>=8:
                rows.append((gid,geometry.nodes[gid][axis],float(r[2+translation]),math.degrees(float(r[5+axis]))))
    return sorted(rows,key=lambda r:(r[1],r[0]))


def rotation_markers(data,geometry,component,scale):
    """Orientation glyphs only: nodal angles do not define centerline translations."""
    scale=float(scale)
    if scale<0 or not math.isfinite(scale):raise ValueError('显示倍率必须为有限非负数')
    values={int(r[0]):float(r[5+component]) for r in data.displacement.rows if len(r)>=8 and r[1]=='G'}
    ids=sorted(set(values)&set(geometry.nodes))
    ids=ids[::max(1,math.ceil(len(ids)/35))]
    length=max(geometry.diagonal()*.018,1e-6)
    original=[];rotated=[]
    for gid in ids:
        p=geometry.nodes[gid];angle=values[gid]*scale
        if not math.isfinite(angle):raise ValueError('Nonfinite rotation')
        for j in range(3):
            if j==component:continue
            v=[0.,0.,0.];v[j]=length
            axis=[0.,0.,0.];axis[component]=1.
            cross=(axis[1]*v[2]-axis[2]*v[1],axis[2]*v[0]-axis[0]*v[2],axis[0]*v[1]-axis[1]*v[0])
            end=tuple(p[k]+v[k]*math.cos(angle)+cross[k]*math.sin(angle) for k in range(3))
            original.append((p,tuple(p[k]+v[k] for k in range(3))))
            rotated.append((p,end))
    return original,rotated


class StaticViewer(tk.Toplevel):
    def __init__(self,app,data,selected=None):
        super().__init__(app);self.title('SOL144 静力变形与配平曲线');self.geometry('1150x800')
        try:
            from f06_reader_app import setup_matplotlib
            setup_matplotlib()
        except Exception:
            pass
        self.data=data;self.geom=None;self.rows=sweep_rows(data)
        self.ids=[row[0] for row in self.rows];self.sid=tk.StringVar(value=str(selected if selected in self.ids else self.ids[0]))
        self.scale=tk.StringVar(value='1');self.path=tk.StringVar(value='尚未加载 BDF；曲线无需几何')
        self.status=tk.StringVar()
        self.show_nodes=tk.BooleanVar(value=False);self.show_node_ids=tk.BooleanVar(value=False)
        self.show_element_ids=tk.BooleanVar(value=False);self.show_original=tk.BooleanVar(value=True)
        self.fit_active=tk.BooleanVar(value=True)
        self._drag=None;self._fit_next=True;self._label_artists=[]
        self._last_view=None;self._components_drawn=False
        self._sweep_painted=False
        top=ttk.Frame(self);top.pack(fill='x',padx=10,pady=8)
        self.case_label=ttk.Label(top,text='工况 SUBCASE');self.case_label.pack(side='left')
        self.top_controls=top
        box=ttk.Combobox(top,textvariable=self.sid,values=[str(x) for x in self.ids],state='readonly',width=8);box.pack(side='left',padx=5)
        box.bind('<<ComboboxSelected>>',lambda e:self.draw())
        ttk.Label(top,text='变形放大倍数').pack(side='left',padx=(10,3))
        self.scale_entry=ttk.Entry(top,textvariable=self.scale,width=9);self.scale_entry.pack(side='left')
        self.scale_entry.bind('<Return>',lambda e:self.draw())
        ttk.Button(top,text='更新',command=self.draw).pack(side='left',padx=5)
        ttk.Button(top,text='恢复 1 倍',command=self.reset_scale).pack(side='left')
        ttk.Button(top,text='选择 BDF 几何',command=self.load_bdf).pack(side='left',padx=5)
        ttk.Button(top,text='导出工况汇总 CSV',command=self.export_csv).pack(side='left',padx=5)
        ttk.Label(self,textvariable=self.path).pack(fill='x',padx=10)
        self.condition_var=tk.StringVar(value='')
        ttk.Label(self,textvariable=self.condition_var,font=('Microsoft YaHei UI',10,'bold'),
                  foreground='#0f172a').pack(fill='x',padx=10,pady=(2,0))
        colors=ttk.Frame(self);colors.pack(fill='x',padx=10,pady=4)
        self.cloud_field=tk.StringVar(value='|U|');self.shape_field=tk.StringVar(value='ALL')
        for title,variable,options in [('云图分量',self.cloud_field,('|U|','T1','T2','T3','|R|','R1','R2','R3')),('几何变形方向',self.shape_field,('ALL','T1','T2','T3','R1','R2','R3'))]:
            ttk.Label(colors,text=title).pack(side='left',padx=(0,5))
            choice=ttk.Combobox(colors,textvariable=variable,values=options,state='readonly',width=8)
            choice.pack(side='left',padx=(0,16));choice.bind('<<ComboboxSelected>>',lambda e:self.draw())
        ttk.Label(colors,text='T1/T2/T3 = X/Y/Z 平移；R1/R2/R3 = 绕 X/Y/Z 转角。颜色与几何分开选择。').pack(side='left')
        display=ttk.Frame(self);display.pack(fill='x',padx=10,pady=3)
        for title,var in [('原形线框',self.show_original),('节点点标记',self.show_nodes),('节点号（可见区避让）',self.show_node_ids),('梁/刚体单元号（可见区避让）',self.show_element_ids)]:
            ttk.Checkbutton(display,text=title,variable=var,command=self.draw).pack(side='left',padx=(0,10))
        if getattr(self,'is_modal',False):
            ttk.Checkbutton(display,text='适配振型区域',variable=self.fit_active,
                            command=self.draw).pack(side='left',padx=(0,10))
        ttk.Button(display,text='适应模型',command=self.fit_model).pack(side='left')
        controls=ttk.Frame(self);controls.pack(fill='x',padx=10,pady=4)
        self.span_axis=tk.StringVar(value='Y');self.bending_component=tk.StringVar(value='T3')
        self.line_nodes=tk.StringVar(value='')
        ttk.Label(controls,text='展向轴').pack(side='left')
        for variable,options in ((self.span_axis,('X','Y','Z')),(self.bending_component,('T1','T2','T3'))):
            combo=ttk.Combobox(controls,textvariable=variable,values=options,state='readonly',width=5)
            combo.pack(side='left',padx=5);combo.bind('<<ComboboxSelected>>',lambda e:self.draw())
        ttk.Label(controls,text='测线节点 ID（逗号分隔；留空自动选梁节点）').pack(side='left')
        ttk.Entry(controls,textvariable=self.line_nodes,width=30).pack(side='left',padx=5)
        ttk.Button(controls,text='更新分量视图',command=self.draw).pack(side='left')
        nb=ttk.Notebook(self);self.notebook=nb;nb.pack(fill='both',expand=True,padx=10,pady=5)
        frame=ttk.Frame(nb);sweep=ttk.Frame(nb);components=ttk.Frame(nb);projections=ttk.Frame(nb)
        nb.add(frame,text='结构静力变形');nb.add(sweep,text='速度—迎角 / 位移')
        nb.add(components,text='弯曲 / 扭转分量');nb.add(projections,text='三向正交投影')
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg,NavigationToolbar2Tk
        self.fig=Figure(figsize=(8,5));self.canvas=FigureCanvasTkAgg(self.fig,master=frame)
        NavigationToolbar2Tk(self.canvas,frame);self.canvas.get_tk_widget().pack(fill='both',expand=True)
        self.sweep_fig=Figure(figsize=(8,5));self.sweep_canvas=FigureCanvasTkAgg(self.sweep_fig,master=sweep)
        NavigationToolbar2Tk(self.sweep_canvas,sweep);self.sweep_canvas.get_tk_widget().pack(fill='both',expand=True)
        self.component_fig=Figure(figsize=(8,5));self.component_canvas=FigureCanvasTkAgg(self.component_fig,master=components)
        NavigationToolbar2Tk(self.component_canvas,components);self.component_canvas.get_tk_widget().pack(fill='both',expand=True)
        self.component_note=ttk.Label(components,text='平移分量显示弯曲趋势，转角取绕所选展向轴的 R 分量（度）。未扣除刚体运动；曲线不乘三维放大倍数。',wraplength=1000)
        self.component_note.pack(fill='x')
        self.projection_fig=Figure(figsize=(8,5));self.projection_canvas=FigureCanvasTkAgg(self.projection_fig,master=projections)
        NavigationToolbar2Tk(self.projection_canvas,projections);self.projection_canvas.get_tk_widget().pack(fill='both',expand=True)
        for canvas in (self.canvas,self.projection_canvas):
            canvas.mpl_connect('scroll_event',self._scroll)
            canvas.mpl_connect('button_press_event',self._press)
            canvas.mpl_connect('motion_notify_event',self._motion)
            canvas.mpl_connect('button_release_event',self._release)
        table=ttk.Treeview(sweep,columns=('case','mach','v','alpha','q','u'),show='headings',height=7)
        self.summary_table=table
        for key,label,width in zip(('case','mach','v','alpha','q','u'),
                                   ('SUBCASE','MACH','V (m/s)','ANGLEA (deg)','q (Pa)','Max |U| (model length)'),
                                   (80,80,100,110,110,180)):
            table.heading(key,text=label,anchor='w');table.column(key,anchor='w',width=width)
        for row in self.rows:
            sid,mach,v,alpha,q,u=row[0],row[4],row[1],row[2],row[5],row[3]
            table.insert('','end',values=tuple('' if x is None else x for x in (sid,mach,v,alpha,q,u)))
        table.pack(fill='x')
        ttk.Label(self,textvariable=self.status,wraplength=1050).pack(fill='x',padx=10,pady=5)
        self.protocol('WM_DELETE_WINDOW',self.close)
        self._geometry_prompt=None
        source=getattr(self,'mode_source',self.data)
        cached_geometry=getattr(source,'_static_geometry_cache',None)
        if cached_geometry is not None:
            # Re-validating the same F06/BDF pair on every open cost about 0.9 s.
            self.geom,scope=cached_geometry
            self.path.set(scope)
        else:
            from f06_geometry_check import embedded_geometry
            try:
                echo=embedded_geometry(source)
                if echo:self._accept_geometry(echo)
            except Exception as exc:self.path.set(str(exc))
            path=G.find_bdf_for_f06(data.path)
            if not path:
                candidates=[p for p in Path(data.path).parent.iterdir() if p.suffix.lower() in ('.bdf','.dat','.nas')]
                if len(candidates)==1:path=str(candidates[0])
            if path and self.geom is None:
                try:self._accept_geometry(static_geometry(path))
                except Exception as exc:self.path.set(str(exc))
            if self.geom is not None:
                source._static_geometry_cache=(self.geom,self.path.get())
        if self.geom is None:self._geometry_prompt=self.after(200,self._request_geometry)
        self._refresh_condition()
        self.notebook.bind('<<NotebookTabChanged>>',self._tab_changed)
        self.draw()

    def _accept_geometry(self,geom):
        from f06_geometry_check import validate_geometry
        scope=validate_geometry(getattr(self,'mode_source',self.data),geom)
        self.geom=geom;self.path.set(geom.path+' | '+scope)

    def _request_geometry(self):
        self._geometry_prompt=None
        messagebox.showinfo('请导入并校验 BDF','F06 未提供可用的完整模型几何，或候选 BDF 未通过校验。\n请选择生成这份 F06 的 BDF；取消后不显示三维模型。',parent=self)
        self.load_bdf()

    def close(self):
        if self._geometry_prompt is not None:self.after_cancel(self._geometry_prompt);self._geometry_prompt=None
        self.update_idletasks()
        import matplotlib.pyplot as plt
        for canvas in (self.canvas,self.sweep_canvas,self.component_canvas,self.projection_canvas):
            timer=getattr(canvas,'_idle_draw_id',None)
            if timer:
                try:canvas.get_tk_widget().after_cancel(timer)
                except tk.TclError:pass
        for figure in (self.fig,self.sweep_fig,self.component_fig,self.projection_fig):plt.close(figure)
        self.destroy()

    def load_bdf(self):
        path=filedialog.askopenfilename(parent=self,filetypes=[('BDF','*.bdf *.dat *.nas'),('All','*.*')])
        if not path:return
        try:
            geom=static_geometry(path);self._accept_geometry(geom)
        except Exception as exc:messagebox.showerror('不能显示几何',str(exc),parent=self);return
        self.draw()

    def export_csv(self):
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.csv',filetypes=[('CSV','*.csv')])
        if not path:return
        import csv
        with open(path,'w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream);writer.writerow(('SUBCASE','V_m_per_s','ANGLEA_deg','Max_translation_model_length','MACH','q_Pa'))
            writer.writerows(self.rows)

    def draw_sweep(self):
        self.sweep_fig.clear();axes=self.sweep_fig.subplots(2,1)
        speeds=[r[1] for r in self.rows]
        machs=[r[4] for r in self.rows]
        if all(v is not None for v in speeds) and len({round(v,9) for v in speeds})>1:
            pick=lambda r:(r[1],'V (m/s)')
        elif all(m is not None for m in machs) and len({round(m,9) for m in machs})>1:
            pick=lambda r:(r[4],'MACH')
        else:
            pick=lambda r:((r[0] or 1),'SUBCASE')
        xlabel=pick(self.rows[0])[1] if self.rows else 'SUBCASE'
        for ax,index,label in ((axes[0],2,'ANGLEA (deg)'),(axes[1],3,'Max |U| (model length)')):
            points=sorted((pick(r)[0],r[index]) for r in self.rows if r[index] is not None)
            if points:ax.plot([r[0] for r in points],[r[1] for r in points],'-o',markersize=4)
            ax.set_ylabel(label);ax.grid(True,alpha=.3)
        axes[1].set_xlabel(xlabel + ('  (F06 未输出 V，按可用条件绘制)' if xlabel!='V (m/s)' else ''))
        self.sweep_fig.tight_layout();self.sweep_canvas.draw_idle()

    def draw(self):
        camera=None
        limits=None
        self._last_view=None
        if self.fig.axes and hasattr(self.fig.axes[0],'elev'):
            camera=(self.fig.axes[0].elev,self.fig.axes[0].azim)
            if not self._fit_next:
                old=self.fig.axes[0];limits=(old.get_xlim(),old.get_ylim(),old.get_zlim())
        self._fit_next=False
        self.fig.clear()
        self.component_fig.clear();self.projection_fig.clear()
        if self.geom is None:
            ax=self.fig.add_subplot(111);ax.axis('off');ax.text(.1,.5,'Select the BDF used to generate this F06.\nNo node coordinates are invented.')
            for canvas in (self.canvas,self.component_canvas,self.projection_canvas):canvas.draw_idle()
            return
        sid=None if self.sid.get()=='None' else int(self.sid.get())
        try:
            view=self.data.subset(sid);u=translations(view)
            shape=u
            rotating=self.shape_field.get().startswith('R')
            if rotating:
                shape={gid:(0.,0.,0.) for gid in u}
            elif self.shape_field.get()!='ALL':
                component=int(self.shape_field.get()[1])-1
                shape={gid:tuple(value[i] if i==component else 0. for i in range(3)) for gid,value in u.items()}
            points=displaced_points(self.geom,shape,self.scale.get())
            scalars,unit=contour_values(view,self.cloud_field.get(),getattr(self,'is_modal',False))
            if not points:raise ValueError('该 BDF 与 F06 没有匹配节点，请核对文件。')
        except Exception as exc:self.status.set(str(exc));self.canvas.draw_idle();return
        from mpl_toolkits.mplot3d.art3d import Line3DCollection
        ax=self.fig.add_subplot(111,projection='3d')
        self._ax=ax;ax.mouse_init(rotate_btn=[],pan_btn=[],zoom_btn=[])
        ax.grid(False)
        for dimension in (ax.xaxis,ax.yaxis,ax.zaxis):dimension.pane.fill=False;dimension.pane.set_edgecolor('#dddddd')
        if camera:ax.view_init(*camera)
        segments=[(a,b) for a,b in self.geom.segments() if a in points and b in points]
        originals=[[self.geom.nodes[a],self.geom.nodes[b]] for a,b in segments]
        deformed=[[points[a],points[b]] for a,b in segments]
        if self.show_original.get():ax.add_collection3d(Line3DCollection(originals,colors='#c4c4c4',linewidths=.45))
        signed=self.cloud_field.get() not in ('|U|','|R|')
        maximum=max((abs(scalars[g]) for g in points),default=0.) or 1.
        from matplotlib.colors import Normalize
        norm=Normalize(-maximum if signed else 0,maximum)
        cmap='coolwarm' if signed else 'viridis'
        if segments:
            collection=Line3DCollection(deformed,cmap=cmap,norm=norm,linewidths=.7,antialiaseds=True)
            collection.set_array(__import__('numpy').array([(scalars[a]+scalars[b])/2 for a,b in segments]))
            ax.add_collection3d(collection)
        self._rotation_reference=[];self._rotation_glyphs=[]
        if rotating:
            reference,glyphs=rotation_markers(view,self.geom,int(self.shape_field.get()[1])-1,self.scale.get())
            self._rotation_reference=reference;self._rotation_glyphs=glyphs
            ax.add_collection3d(Line3DCollection(reference,colors='#aaaaaa',linewidths=.7))
            ax.add_collection3d(Line3DCollection(glyphs,colors='#d97706',linewidths=1.3))
        gids=list(points)
        if self.show_nodes.get() or not segments:
            ax.scatter(*zip(*(points[g] for g in gids)),c=[scalars[g] for g in gids],cmap=cmap,norm=norm,s=3,depthshade=False)
        from matplotlib.cm import ScalarMappable
        self.fig.colorbar(ScalarMappable(norm=norm,cmap=cmap),ax=ax,shrink=.65,label='%s (%s)'%(self.cloud_field.get(),unit))
        all_points=list(points.values())+[self.geom.nodes[g] for g in points]
        fitted=False
        if getattr(self,'is_modal',False) and self.fit_active.get() and u:
            peak=max((math.sqrt(sum(float(x)**2 for x in u[g])) for g in u),default=0.)
            active=[g for g in points if math.sqrt(sum(float(x)**2 for x in u.get(g,(0.,0.,0.)))) > max(peak*1e-6,1e-12)]
            active_points=[points[g] for g in active]
            if active_points:
                active_extent=max(max(p[i] for p in active_points)-min(p[i] for p in active_points)
                                  for i in range(3))
                # Crop either when only a minority of nodes move, or when the
                # moving region is a small part of a big model (winglet,
                # control surface, local mode).  A pure count test missed the
                # second case and left the mode as a tiny mark in empty space.
                if (len(active)<max(1,len(points))*0.85
                        or active_extent<self.geom.diagonal()*0.55):
                    all_points=active_points
                    fitted=True
        lower=[min(p[i] for p in all_points) for i in range(3)];upper=[max(p[i] for p in all_points) for i in range(3)]
        extent=[max(upper[i]-lower[i],1e-9) for i in range(3)]
        # Pad each axis by the same physical amount.  The previous cubic
        # centre+-radius limits left a long wing filling only a thin diagonal
        # of an otherwise empty cube.
        pad=max(max(extent)*.08,self.geom.diagonal()*0.006,1e-9)
        for i,setter in enumerate((ax.set_xlim,ax.set_ylim,ax.set_zlim)):
            setter(lower[i]-pad,upper[i]+pad)
        # Use the physical extents instead of a cube.  A wing is long and thin;
        # forcing a cube wastes most of the canvas and is what made the mode
        # look like a tiny blob or a one-pixel strip.
        aspect=(extent[0],extent[1],max(extent[2],max(extent[0],extent[1])*.06))
        try:ax.set_box_aspect(aspect,zoom=1.25)
        except TypeError:ax.set_box_aspect(aspect)
        ax.set_xlabel('X');ax.set_ylabel('Y');ax.set_zlabel('Z')
        if limits:
            for setter,bounds in zip((ax.set_xlim,ax.set_ylim,ax.set_zlim),limits):setter(bounds)
        self._display_points=points
        info=condition_line(getattr(self.data,'conditions',{}),sid)
        ax.set_title('SUBCASE %s | %s | deformation x%s'
                     % (sid,info or 'F06 未输出该工况的 M/V/q/α',self.scale.get()))
        if fitted:ax.set_title(ax.get_title()+' | fit mode region')
        ax.set_title(ax.get_title()+'\nColor: %s | Geometry: %s'%(self.cloud_field.get(),self.shape_field.get()))
        self.status.set('鱼骨线框，无填充面。匹配 %d/%d 个位移节点。左键旋转，中键/右键平移，滚轮缩放；“适应模型”恢复范围。节点号/单元号独立开关，可见区域内自动避让。'%(len(points),len(u)))
        if rotating:self.status.set('转动单分量视图：中心线保持原位，灰色为参考方向，橙色为节点截面方向标记，转角乘显示倍率。方向标记为示意，不是实体截面或重新计算的结构位移。')
        self.fig.tight_layout();self.canvas.draw();self._labels();self.canvas.draw_idle()
        self._refresh_condition()
        # Only paint the hidden tabs when they are actually opened; drawing all
        # four panels up front was a visible part of the "slow to open" feeling.
        self._last_view=(sid,points,segments,view)
        self._components_drawn=False
        self._fill_components_tab()

    def _fill_components_tab(self):
        index=self.notebook.index('current')
        if index in (2,3) and self._last_view is not None:
            self.draw_components();self._components_drawn=True
        if index==1 and not self._sweep_painted:
            self.draw_sweep();self._sweep_painted=True

    def _tab_changed(self,_event=None):
        try:index=self.notebook.index('current')
        except tk.TclError:return
        if index==1 and not getattr(self,'_sweep_painted',False):
            self.draw_sweep();self._sweep_painted=True
        elif index in (2,3) and not self._components_drawn and self._last_view is not None:
            self.draw_components();self._components_drawn=True

    def _refresh_condition(self):
        if getattr(self,'is_modal',False):
            self.condition_var.set('模态振型：位移/转角为相对幅值，不涉及 M/V/q/α')
            return
        sid=None if self.sid.get()=='None' else int(self.sid.get())
        text=condition_line(getattr(self.data,'conditions',{}),sid)
        self.condition_var.set(('工况条件：'+text) if text else
                               '工况条件：F06 未输出 M/V/q/α（可看下方表格中已有的列）')

    def reuse(self,data,selected):
        """Fast path for re-opening: same F06, so only switch the case."""
        if data is not self.data:return False
        target=str(selected if selected in self.ids else self.ids[0])
        if target!=self.sid.get():
            self.sid.set(target);self.draw()
        else:
            self._refresh_condition()
        return True

    def fit_model(self):
        self._fit_next=True;self.draw()

    def reset_scale(self):
        self.scale.set('1');self.draw()

    @staticmethod
    def _basis(ax):
        a=math.radians(ax.azim);e=math.radians(ax.elev)
        return (-math.sin(a),math.cos(a),0.),(-math.sin(e)*math.cos(a),-math.sin(e)*math.sin(a),math.cos(e))

    def _interactive(self,event):
        ax=getattr(event,'inaxes',None)
        if ax is None:return None
        if ax is not getattr(self,'_ax',None) and ax not in self.projection_fig.axes:return None
        toolbar=getattr(event.canvas,'toolbar',None)
        return None if toolbar is not None and toolbar.mode else ax

    def _scroll(self,event):
        ax=self._interactive(event)
        if ax is None:return
        factor=.8 if event.button=='up' else 1.25
        for i,(getter,setter) in enumerate(((ax.get_xlim,ax.set_xlim),(ax.get_ylim,ax.set_ylim))):
            low,high=getter();cursor=getattr(event,'xdata' if i==0 else 'ydata',None)
            center=(low+high)/2 if hasattr(ax,'get_zlim') or cursor is None else cursor
            setter(center+(low-center)*factor,center+(high-center)*factor)
        if hasattr(ax,'get_zlim'):
            low,high=ax.get_zlim();center=(low+high)/2;ax.set_zlim(center+(low-center)*factor,center+(high-center)*factor)
            self._labels()
        event.canvas.draw_idle()

    def _press(self,event):
        ax=self._interactive(event)
        if ax is None or event.button not in (1,2,3):return
        self._drag=(ax,event.button,event.x,event.y,ax.get_xlim(),ax.get_ylim(),ax.get_zlim() if hasattr(ax,'get_zlim') else None,getattr(ax,'elev',None),getattr(ax,'azim',None))

    def _motion(self,event):
        if not self._drag or event.x is None or event.y is None:return
        ax,button,x,y,xlim,ylim,zlim,elev,azim=self._drag
        dx=event.x-x;dy=event.y-y
        if button==1 and zlim is not None:
            ax.view_init(max(-85,min(85,elev-dy*.35)),azim-dx*.45)
        elif button in (2,3):
            sx=dx/max(1,ax.bbox.width);sy=dy/max(1,ax.bbox.height)
            if zlim is not None:
                right,up=self._basis(ax);span=max(xlim[1]-xlim[0],ylim[1]-ylim[0],zlim[1]-zlim[0])
                for i,(setter,bounds) in enumerate(zip((ax.set_xlim,ax.set_ylim,ax.set_zlim),(xlim,ylim,zlim))):
                    shift=span*(sx*right[i]+sy*up[i]);setter(bounds[0]-shift,bounds[1]-shift)
            else:ax.set_xlim(xlim[0]-sx*(xlim[1]-xlim[0]),xlim[1]-sx*(xlim[1]-xlim[0]));ax.set_ylim(ylim[0]-sy*(ylim[1]-ylim[0]),ylim[1]-sy*(ylim[1]-ylim[0]))
        event.canvas.draw_idle()

    def _release(self,event):
        self._drag=None
        if getattr(self,'_ax',None) is not None:self._labels();self.canvas.draw_idle()

    def _labels(self):
        for artist in self._label_artists:
            try:artist.remove()
            except (ValueError,AttributeError,NotImplementedError):pass
        self._label_artists=[]
        if not (self.show_node_ids.get() or self.show_element_ids.get()):return
        from mpl_toolkits.mplot3d import proj3d
        ax=self._ax;points=self._display_points;occupied=set()
        def label(position,text,color):
            px,py,_=proj3d.proj_transform(*position,ax.get_proj());x,y=ax.transData.transform((px,py))
            if not ax.bbox.contains(x,y):return
            key=(int(x//36),int(y//15))
            if key in occupied:return
            occupied.add(key);self._label_artists.append(ax.text(*position,text,fontsize=7,color=color))
        if self.show_node_ids.get():
            for gid,p in points.items():label(p,'G%s'%gid,'#153e75')
        if self.show_element_ids.get():
            occupied.clear()
            for eid,kind,a,b in self.geom.beams:
                if a in points and b in points:label(tuple((x+y)/2 for x,y in zip(points[a],points[b])),'E%s'%eid,'#8c2d04')

    def draw_components(self):
        if self._last_view is None:return
        sid,points,segments,view=self._last_view
        axes=self.component_fig.subplots(2,1,sharex=True)
        axis='XYZ'.index(self.span_axis.get());component=int(self.bending_component.get()[1])-1
        try:
            ids=None if not self.line_nodes.get().strip() else {int(x) for x in re.split(r'[,;\s]+',self.line_nodes.get().strip()) if x}
            rows=component_rows(view,self.geom,axis,component,ids)
            if not rows:raise ValueError('没有匹配的测线节点。')
            unique=len({r[1] for r in rows})==len(rows)
            for ax,index,label in ((axes[0],2,self.bending_component.get()+' (model length)'),(axes[1],3,'R%d about %s (deg)'%(axis+1,self.span_axis.get()))):
                ax.plot([r[1] for r in rows],[r[index] for r in rows],'-o' if unique else 'o',markersize=3)
                ax.set_ylabel(label);ax.grid(True,alpha=.3)
            axes[0].set_title('SUBCASE %s | %d nodes | unscaled signed components'%(sid,len(rows)))
            axes[1].set_xlabel('Reference %s (model length)'%self.span_axis.get())
        except ValueError as exc:axes[0].text(.05,.5,str(exc),transform=axes[0].transAxes)
        self.component_fig.tight_layout();self.component_canvas.draw_idle()
        from matplotlib.collections import LineCollection
        projections=self.projection_fig.subplots(1,3)
        for ax,(i,j) in zip(projections,((0,1),(1,2),(0,2))):
            original=[[(self.geom.nodes[g][i],self.geom.nodes[g][j]) for g in pair] for pair in segments]
            deformed=[[(points[g][i],points[g][j]) for g in pair] for pair in segments]
            if self.show_original.get():ax.add_collection(LineCollection(original,colors='#aaaaaa',linewidths=.45))
            ax.add_collection(LineCollection(deformed,colors='#2563eb',linewidths=.7))
            if self._rotation_glyphs:
                for group,color in ((self._rotation_reference,'#aaaaaa'),(self._rotation_glyphs,'#d97706')):
                    ax.add_collection(LineCollection([[(p[i],p[j]) for p in pair] for pair in group],colors=color,linewidths=1.))
            if not segments and points:ax.scatter([p[i] for p in points.values()],[p[j] for p in points.values()],s=3)
            ax.autoscale();ax.set_aspect('equal',adjustable='box');ax.grid(True,alpha=.3)
            ax.set_xlabel('XYZ'[i]);ax.set_ylabel('XYZ'[j]);ax.set_title('XYZ'[i]+'XYZ'[j]+' | x'+self.scale.get())
        self.projection_fig.tight_layout();self.projection_canvas.draw_idle()
