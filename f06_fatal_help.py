"""Small, versioned official-message index. Never infer a cause from a number alone."""
import re
import tkinter as tk
from tkinter import ttk
import webbrowser

MANUAL = 'https://help-be.hexagonmi.com/bundle/MSC_Nastran_2023.3_Error_Messages_Guide/raw/resource/enus/MSC_Nastran_2023.3_Error_Messages_Guide.pdf'
VERSION = 'MSC Nastran 2023.3 Error Messages Guide'
# Concise original summaries, not a redistributed copy of the manual.
# page = PDF page number (one based); entry = manual variant number.
ENTRIES = [
 dict(code='4698',entry='4698.0',page=457,title='矩阵分解主元比 / 负对角项警告',terms=('FACTOR DIAGONAL','DECOMPOSITION'),
      meaning='该警告列出分解中需要关注的自由度；是否列出异常节点和比值要继续查看后面的表。',
      checks='先看后续节点 / 自由度表是否真的有异常项，再查机构、刚度悬殊和约束。不能仅看到这条统计标题就判定求解失败或一律忽略。'),
 dict(code='2011',entry='2011.1 / 2011.2',page=202,title='单元属性或材料缺失',
      terms=('PROPERTY','MATERIAL'),meaning='该编号有多个变体，涉及单元找不到属性、属性找不到材料等引用问题。',
      checks='按消息正文列出的单元、属性和材料 ID 回查 BDF；检查 INCLUDE 是否实际读入。不要仅凭 2011 推断是哪种卡片缺失。'),
 dict(code='2012',entry='2012',page=202,title='重复节点定义',terms=('GRID','SPOINT'),
      meaning='节点定义出现重复；须结合正文辨认节点类型与 ID。',checks='检查 GRID / SPOINT 及 INCLUDE 合并后的编号空间。先查重复定义，避免盲目重编号破坏引用。'),
 dict(code='2016',entry='2016',page=203,title='未定义材料',terms=('MATERIAL',),
      meaning='输入中未找到所需的材料定义。',checks='核对材料卡、属性 MID、INCLUDE 路径和实际提交的 BDF。'),
 dict(code='2017',entry='2017.0',page=203,title='材料编号重复',terms=('MATERIAL',),
      meaning='材料 ID 出现重复定义。',checks='检查材料卡及 INCLUDE 重复读入；材料类型之间的编号规则须按对应版本核实。'),
 dict(code='2101',entry='2101.0 / 2101.2',page=231,title='自由度集合冲突 / MPC 节点问题',terms=('DEGREE','MPC','SET'),
      meaning='变体涉及自由度集合冲突或 MPC 使用非法节点；依赖自由度与单点约束的冲突是其中一种情形。',
      checks='结合模块与正文中的 GRID / 分量检查 SPC、MPC、刚体单元依赖自由度。不能把所有 SUPORT 与 SPC 的组合都判为冲突。'),
 dict(code='2104',entry='2104',page=232,title='引用未定义的坐标系',terms=('COORDINATE',),
      meaning='输入引用了不存在的坐标系。',checks='按正文 ID 检查 GRID 的 CP / CD 及其他坐标引用；基本坐标系 0 不需要另建坐标卡。'),
 dict(code='3060',entry='3060.2',page=298,title='许可证授权失败（此变体）',terms=('AUTHORIZATION','LICENSE'),
      meaning='该变体表示授权失败；应继续查看许可证相关日志。',checks='核对消息所需 feature、许可服务器地址、服务状态和授权版本。其他 3060 变体须另查原条目；不要据此认定 BDF 有错。'),
 dict(code='4276',entry='4276.0',page=368,title='系统资源 / 文件容量问题（此变体）',terms=('DISK','FILE','SPACE','GALLOC'),
      meaning='此系统错误条目涉及资源或文件容量限制；正文中的子代码和文件信息用于进一步定位。',
      checks='保留子代码、PID、文件名及日志；核对工作盘剩余空间、目录可写性和文件大小限制。不要只增加内存后就认定修复。'),
 dict(code='4282',entry='4282',page=370,title='刚体单元引用未定义节点',terms=('GRID','RIGID'),
      meaning='刚体单元引用了未定义的节点。',checks='按正文的单元 ID / 节点 ID 检查 RBE 等刚体卡及 INCLUDE。'),
 dict(code='4283',entry='4283',page=370,title='刚体约束病态',terms=('RIGID','CONSTRAINT'),
      meaning='刚体约束关系存在病态问题。',checks='检查依赖自由度重复、几何退化与约束环；结合正文定位具体刚体单元。'),
 dict(code='7620',entry='7620.51 / 7620.52',page=860,title='动态内存块损坏 / 校验和错误（此变体）',terms=('CHECKSUM','OVERWRITTEN'),
      meaning='这两个变体报告动态内存区被覆盖或校验失败；并不等同于普通的内存容量不足。',
      checks='先查看前面的第一条 FATAL / WARNING；保留原始 BDF、F06、LOG、软件版本和可复现步骤。检查同一输入是否稳定重现，再按对应版本向厂商支持核查。单靠该条无法判定是模型、安装还是求解器缺陷。'),
 dict(code='9050',entry='9050.0 等',page=968,title='矩阵分解 / 主元比异常（需核对变体）',terms=('PIVOT','SINGULAR'),
      meaning='部分变体报告矩阵分解中不良主元比或潜在奇异性；具体矩阵、节点和自由度见前文表格。',
      checks='检查连接断开、释放、刚度、单位和边界条件，保留原有物理约束含义。不要把 BAILOUT=-1 当作修复；其他 9050 变体含义可能不同。'),
 dict(code='9139',entry='9139.0',page=994,title='未找到特征值提取条目',terms=('CANNOT BE FOUND',),
      meaning='求解所需的特征值提取数据不存在或未找到。',checks='核对 Case Control 的 METHOD 引用及 Bulk Data 中 EIGR / EIGRL 的 SID；不要仅添加一张未被引用的卡。'),
 dict(code='9139',entry='9139.1',page=995,title='特征值提取上限为空或为零',terms=('BLANK OR ZERO',),
      meaning='该变体指所选特征值提取条目的上限设置为空或为零。',checks='核对正文指向的 EIGRL 的 V2 或 EIGR 的 F2；该要求与所使用的 Domain Solver 选项有关，不可套用于所有模态分析。'),
 dict(code='9245',entry='9245.0',page=1023,title='气动缩减基为空',terms=('BASIS VECTORS ARE NULL',),
      meaning='相关条目报告气动缩减基为空的情况。',checks='从消息上下文检查所选模态、气动载荷与结构 / 气动耦合是否参与该分析；须按原条目及前文定位，不能简单认定是某个 SET1 写错。'),
 dict(code='9245',entry='9245.1',page=1023,title='气弹分析没有气动载荷',terms=('NO AERODYNAMIC LOADS',),
      meaning='该变体报告气弹分析中没有气动载荷。',checks='核对是否使用内部 CAERO 气动模型，或外部提供的气动力数据；结合该次运行的实际输入继续定位。'),
]
for _entry in ENTRIES:
    _entry['modules']={'7620':'DMERROR MKZZXS','3060':'MSGWRT','2101':'USRMSG GP4','2011':'USRMSG MDG2E6 TA1A','4282':'RBSRHD','4698':'DCMPD'}.get(_entry['code'],'')


def query(text):
    header=re.search(r'\b(?:FATAL|WARNING|INFORMATION)\s+MESSAGE\s+(\d+)',text,re.I)
    if header:text=header.group(1)
    tokens=text.lower().strip().split()
    return [e for e in ENTRIES if all(t in (' '.join(str(v) for v in e.values())).lower() for t in tokens)]


def candidates(message):
    code=str(message.code or '').split('.')[0]
    body=' '.join([message.text]+list(message.body)).upper()
    found=[e for e in ENTRIES if e['code']==code]
    return sorted([(e,any(term in body for term in e['terms'])) for e in found],key=lambda item:not item[1])


def explain(message):
    found=candidates(message)
    if not found:
        return '本地速查尚未收录该编号。没有经过核对的官方解释，不能自动推断原因。请查看对应版本手册及本条消息前后文。'
    parts=[]
    for e,matched in found:
        parts.append(('正文关键词吻合；仍需核对版本与变体。' if matched else '仅编号匹配：正文尚未确认此变体，不可直接套用。')+
            '\n官方条目摘要：'+e['meaning']+'\n排查建议（本软件编写）：'+e['checks']+
            '\n来源：'+VERSION+'，条目 '+e['entry']+'，PDF 第 '+str(e['page'])+' 页。')
    return '\n\n'.join(parts)


class FatalLookup(tk.Toplevel):
    def __init__(self,app,message=None):
        super().__init__(app);self.app=app;self.title('F06 Reader — FATAL 快速查询');self.geometry('1050x740');self.minsize(800,550)
        self.current=None;self.entry=None
        ttk.Label(self,text='先看最早的 FATAL 及其前文，再看结束消息。编号相同不保证原因相同。',wraplength=950).pack(anchor='w',padx=12,pady=10)
        row=ttk.Frame(self);row.pack(fill='x',padx=12)
        ttk.Label(row,text='编号 / 模块 / 中英文关键词').pack(side='left')
        self.search=tk.StringVar();ttk.Entry(row,textvariable=self.search,width=35).pack(side='left',padx=6)
        ttk.Button(row,text='官方手册',command=lambda:webbrowser.open(MANUAL)).pack(side='right')
        book=ttk.Notebook(self);self.book=book;book.pack(fill='both',expand=True,padx=12,pady=8)
        index=ttk.Frame(book);loaded=ttk.Frame(book);book.add(index,text='官方条目速查');book.add(loaded,text='当前文件的 FATAL / WARNING')
        self.index=self.make_tree(index,('code','entry','title'),('编号','官方变体','主题'))
        self.messages=self.make_tree(loaded,('severity','code','line','module'),('级别','编号','F06 行','模块'))
        self.index.bind('<<TreeviewSelect>>',self.select_entry);self.messages.bind('<<TreeviewSelect>>',self.select_message)
        detail_box=ttk.Frame(self);detail_box.pack(fill='both',expand=True,padx=12)
        self.detail=tk.Text(detail_box,height=15,wrap='word',font=('Microsoft YaHei UI',10))
        detail_scroll=ttk.Scrollbar(detail_box,command=self.detail.yview);self.detail.configure(yscrollcommand=detail_scroll.set)
        self.detail.pack(side='left',fill='both',expand=True);detail_scroll.pack(side='right',fill='y')
        bar=ttk.Frame(self);bar.pack(fill='x',padx=12,pady=8)
        ttk.Button(bar,text='定位 F06 原文',command=self.raw).pack(side='left')
        ttk.Button(bar,text='打开本条官方来源',command=self.source).pack(side='left',padx=6)
        ttk.Button(bar,text='关闭',command=self.destroy).pack(side='right')
        ttk.Label(self,text='速查覆盖常见条目，不是全量错误数据库。MSC / NX 与不同版本的编号含义可能不同。',wraplength=950).pack(anchor='w',padx=12,pady=(0,8))
        data=getattr(app,'data',None);self.data=data
        self.msgs=sorted([m for m in data.messages if m.severity in ('FATAL','WARNING')],key=lambda m:m.line) if data else []
        for i,m in enumerate(self.msgs):self.messages.insert('','end',iid=str(i),values=(m.severity,m.code,m.line_no,m.module))
        self.search.trace_add('write',lambda *a:self.rebuild());self.rebuild()
        if message is not None and message in self.msgs:
            book.select(loaded);self.messages.selection_set(str(self.msgs.index(message)));self.select_message()
        elif self.msgs:
            book.select(loaded);self.messages.selection_set('0');self.select_message()

    def make_tree(self,parent,columns,labels):
        tree=ttk.Treeview(parent,columns=columns,show='headings',height=6)
        for c,label in zip(columns,labels):tree.heading(c,text=label);tree.column(c,width=125,anchor='w')
        scroll=ttk.Scrollbar(parent,orient='vertical',command=tree.yview);tree.configure(yscrollcommand=scroll.set)
        tree.pack(side='left',fill='both',expand=True);scroll.pack(side='right',fill='y');return tree

    def write(self,text):
        self.detail.configure(state='normal');self.detail.delete('1.0','end');self.detail.insert('1.0',text);self.detail.configure(state='disabled')

    def rebuild(self):
        if self.search.get().strip():self.book.select(0)
        self.index.delete(*self.index.get_children());self.results=query(self.search.get())
        for i,e in enumerate(self.results):self.index.insert('','end',iid=str(i),values=(e['code'],e['entry'],e['title']))
        if self.results:self.index.selection_set('0');self.select_entry()
        else:self.current=None;self.entry=None;self.write('未收录 / 无匹配。请打开官方手册，按完整消息及对应版本查阅；不能从相近编号猜测。')

    def select_entry(self,event=None):
        sel=self.index.selection()
        if not sel:return
        e=self.results[int(sel[0])];self.current=None;self.entry=e
        self.write(e['title']+'\n\n官方条目摘要：'+e['meaning']+'\n\n排查建议（本软件编写）：'+e['checks']+
            '\n\n来源：'+VERSION+'\n条目 '+e['entry']+'；PDF 第 '+str(e['page'])+' 页\n'+MANUAL+
            '\n\n此处是条目摘要，不是对当前文件的自动诊断。检查正文、模块及版本后再使用。')

    def select_message(self,event=None):
        sel=self.messages.selection()
        if not sel:return
        m=self.msgs[int(sel[0])];self.current=m;matches=candidates(m);self.entry=matches[0][0] if matches else None
        self.write('F06 原文 · 行 '+str(m.line_no)+'\n'+m.text+'\n'+'\n'.join(m.body)+'\n\n'+explain(m))

    def raw(self):
        if self.app.data is not self.data:
            self.write('主窗口已换文件。本窗口保留的是先前文件的消息；请关闭并重新打开速查，避免跳到另一文件的同一行。');return
        if self.current is not None:self.app.open_raw(self.current.line,'FATAL / WARNING 原文');self.lift()

    def source(self):webbrowser.open(MANUAL+('#page='+str(self.entry['page']) if self.entry else ''))
