"""Check geometry against information actually available in an F06."""
import re

_MISSING = object()


def embedded_geometry(data):
    cached = getattr(data, '_embedded_geometry_cache', _MISSING)
    if cached is not _MISSING:
        return cached
    from f06_static_view import static_geometry
    cards=[]
    pattern=re.compile(r'^\s*(?:\d+\s+)?((?:GRID\*?|CBEAM|CBAR|CROD|CONROD|RBAR|RBE2|CQUAD4|CTRIA3|CONM2|CORD2R|GRDSET|[+*])(?:\s|,).*)$',re.I)
    # A cheap substring pre-filter keeps the expensive per-line pattern off the
    # hundreds of thousands of result lines (scan cost ~0.45 s -> ~0.12 s).
    tags=('GRID','CBEAM','CBAR','CROD','CONROD','RBAR','RBE2','CQUAD4','CTRIA3',
          'CONM2','CORD2R','GRDSET')
    for line in data.lines:
        upper=line.upper()
        if not any(tag in upper for tag in tags):continue
        match=pattern.match(line)
        if match:
            body=match[1]
            fields=body.split(',') if ',' in body else [body[i:i+8].strip() for i in range(0,len(body),8)]
            name=fields[0].strip().upper()
            if name not in ('+','*','GRDSET') and (len(fields)<2 or not fields[1].strip().isdigit()):continue
            if name=='GRID' and (len(fields)<6 or not any(x.strip() for x in fields[3:6])):continue
            cards.append(body)
    if not any(re.match(r'GRID(?:\s|,)',line,re.I) for line in cards):
        data._embedded_geometry_cache = None
        return None
    geometry = static_geometry(data.path+' [F06 bulk echo]',text='\n'.join(cards))
    data._embedded_geometry_cache = geometry
    return geometry


def validate_geometry(data,geometry):
    errors=[];expected=set()
    for mode in data.modes:
        expected.update(int(r[0]) for r in mode.rows if len(r)>1 and r[1]=='G')
    if data.displacement:
        expected.update(int(r[0]) for r in data.displacement.rows if len(r)>1 and r[1]=='G')
    if not expected:raise ValueError('F06 中没有可核对的节点位移/振型数据，不能验证几何。')
    missing=expected-set(geometry.nodes)
    if missing:errors.append('BDF 缺少 F06 结果节点：'+', '.join(map(str,sorted(missing)[:15])))
    counts=getattr(geometry,'entry_counts',{})
    for name,count in data.model_summary:
        name=name.upper().strip()
        if name in ('GRID','CBEAM','CBAR','CROD','CONROD','RBAR','RBE2','CTRIA3','CQUAD4','CONM2') and counts.get(name,0)!=int(count):
            errors.append('%s 数量不一致：F06=%s，BDF=%s'%(name,count,counts.get(name,0)))
    elements={eid:(kind,a,b) for eid,kind,a,b in geometry.beams}
    elements.update((eid,(kind,*gids)) for eid,kind,gids in geometry.shells)
    for eid,connection in elements.items():
        if any(g not in geometry.nodes for g in connection[1:]):errors.append('BDF 单元 %s 的连接引用缺失节点'%eid)
    checked_elements=set()
    for table in (data.beam_force,data.beam_stress):
        if not table:continue
        for row in table.rows:
            try:eid=int(row[0])
            except (ValueError,TypeError):continue
            checked_elements.add(eid)
            if eid not in elements:errors.append('BDF 缺少结果单元 %s'%eid);continue
            try:gid=int(row[1])
            except (ValueError,TypeError,IndexError):continue
            if gid and gid not in elements[eid][1:]:errors.append('单元 %s 的结果节点 %s 与 BDF 连接不符'%(eid,gid))
    # When coordinates/connectivity were echoed, IDs alone are insufficient.
    echo=embedded_geometry(data)
    if echo:
        for gid,p in echo.nodes.items():
            q=geometry.nodes.get(gid)
            if q is None or any(abs(a-b)>1e-7*max(1.,abs(a),abs(b)) for a,b in zip(p,q)):
                errors.append('节点 %s 与 F06 回显坐标不符'%gid)
        echo_elements={eid:(kind,a,b) for eid,kind,a,b in echo.beams}
        echo_elements.update((eid,(kind,*gids)) for eid,kind,gids in echo.shells)
        for eid,connection in echo_elements.items():
            if elements.get(eid)!=connection:errors.append('单元 %s 与 F06 回显连接不符'%eid)
    if errors:raise ValueError('几何校验失败，未启用可视化：\n'+'\n'.join(dict.fromkeys(errors))[:2400])
    scope='节点 ID：%d；结果单元 ID：%d；%s'%(len(expected),len(checked_elements),'已核对 F06 回显坐标/连接' if echo else 'F06 未提供完整坐标/连接，无法证明几何完全一致')
    if not data.model_summary and not checked_elements and not echo:scope+='；未输出单元信息，单元无法核验'
    return scope
