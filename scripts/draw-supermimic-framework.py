"""Draw an original, editable SVG overview of the paper's motion interface."""
from pathlib import Path
from html import escape
import re

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'src/public/paper-reading/supermimic/overall-framework.svg'
parts = ['''<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1520" viewBox="0 0 1600 1520" role="img" aria-labelledby="title desc">
<title id="title">SuperMimic 总体框架：训练循环、四个核心网络与部署</title>
<desc id="desc">原创重绘。仿真交互提供回放数据，动力学用日志动作监督拟合；策略在固定模型中展开32步，经跟踪奖励、软存活和末端价值反传，更新运动编码器与共享解码器。价值网络单独拟合。部署只运行编码器与解码器。</desc>
<defs>
<marker id="forward" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 10 5 0 10Z" fill="#526477"/></marker>
<marker id="gradient" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 10 5 0 10Z" fill="#b54e2d"/></marker>
<style>
text{font-family:'Microsoft YaHei','Noto Sans CJK SC',sans-serif;fill:#203247}
.title{font-size:36px;font-weight:700}.subtitle{font-size:20px;fill:#637185}
.section{font-size:25px;font-weight:700}.node-title{font-size:23px;font-weight:700}
.body{font-size:20px}.small{font-size:18px;fill:#5b6878}.tag{font-size:17px;font-weight:700}
.flow{fill:none;stroke:#526477;stroke-width:2.8;stroke-linejoin:round;marker-end:url(#forward)}
.grad{fill:none;stroke:#b54e2d;stroke-width:3;stroke-dasharray:9 7;stroke-linejoin:round;marker-end:url(#gradient)}
</style></defs>
<rect width="1600" height="1520" fill="#fff"/>
''']

def rect(x,y,w,h,fill='#f7f9fc',stroke='#d7dfe8',rx=14):
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')

def text(x,y,s,cls='body',fill=None):
    sizes={'title':36,'subtitle':20,'section':25,'node-title':23,'body':20,'node-body':18,'small':18,'tag':17}
    color=fill or ('#637185' if cls in ('subtitle','small') else '#203247')
    weight=700 if cls in ('title','section','node-title','tag') else 400
    parts.append(f'<text x="{x}" y="{y}" font-family="Microsoft YaHei, sans-serif" font-size="{sizes[cls]}" font-weight="{weight}" fill="{color}">{escape(s)}</text>')

def path(d,grad=False):
    color='#b54e2d' if grad else '#526477'
    dash=' stroke-dasharray="9 7"' if grad else ''
    parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.8" stroke-linejoin="round"{dash}/>')
    points=[]
    tokens=re.findall(r'[MHV]|-?\d+(?:\.\d+)?',d)
    i=0; x=y=0
    while i<len(tokens):
        cmd=tokens[i]; i+=1
        if cmd=='M': x,y=float(tokens[i]),float(tokens[i+1]); i+=2
        elif cmd=='H': x=float(tokens[i]); i+=1
        elif cmd=='V': y=float(tokens[i]); i+=1
        points.append((x,y))
    if len(points)>1:
        px,py=points[-2]; dx,dy=x-px,y-py; length=(dx*dx+dy*dy)**0.5
        ux,uy=dx/length,dy/length
        bx,by=x-11*ux,y-11*uy
        parts.append(f'<polygon points="{x},{y} {bx-5*uy},{by+5*ux} {bx+5*uy},{by-5*ux}" fill="{color}"/>')

def node(x,y,w,h,title,lines,kind='plain',tag=None):
    colors={'plain':('#f7f9fc','#d7dfe8'),'actor':('#edf4ff','#9cbce6'),
            'model':('#eaf6f1','#8dbfa8'),'critic':('#f3effb','#b7a5d4'),
            'loss':('#fff3e9','#ddb090')}
    rect(x,y,w,h,*colors[kind])
    text(x+20,y+34,title,'node-title')
    for i,line in enumerate(lines): text(x+20,y+65+i*27,line,'node-body')
    if tag: text(x+w-36,y+31,tag,'tag')

text(55,62,'SuperMimic  /  总体框架','title')
text(55,99,'Motion tracking · 三个功能模块 / 四个核心 MLP · 依据论文 v2 原创重绘','subtitle')
path('M1125 68 H1180'); text(1195,75,'前向数据','small')
path('M1340 68 H1395',True); text(1410,75,'回报梯度','small')

rect(35,130,1530,275,'#fafbfd')
text(60,171,'A   交替训练：模型与策略在同一循环中改进','section')
node(65,200,440,125,'① 物理仿真采集',[
    '当前 actor → MuJoCo Warp → replay',
    '记录执行动作、状态、上下文与边界'])
node(580,200,440,125,'② 监督拟合动力学',[
    '日志动作驱动短窗口自回归预测',
    '最小化 LWM，只更新模型参数 ω'],'model')
node(1095,200,440,125,'③ 想象中改进控制',[
    '32 步 rollout + BPTT 更新 actor θ',
    '固定 λ-return，另行回归 critic ψ'],'actor')
path('M505 260 H580'); path('M1020 260 H1095')
path('M1315 325 V370 H285 V325')
rect(545,351,510,36,'#fafbfd','#fafbfd',0)
text(565,376,'新策略重新采集；模型并非永久冻结','small')

rect(35,435,1530,825,'#fff')
text(60,479,'B   单步想象计算图：沿时间展开 H = 32 步','section')
text(60,511,'下图按论文的本体历史策略组织；四个编号框是核心 MLP，其余为数据或解析计算。','small')

node(65,560,245,110,'参考目标 gₜ',[
    '10 帧参考窗口',
    '目标关节与相对姿态'])
node(370,560,260,110,'Motion Encoder',[
    '2048 / 1024 / 512 / 256',
    'tanh → 32 维 latent zₜ'],'actor',tag='①')
node(730,560,340,110,'Shared Decoder',[
    'zₜ + 本体历史 → 控制动作',
    '2048 → 1024 → 512 → 256'],'actor',tag='②')
node(1160,560,340,110,'29 维动作 aₜ',[
    '归一化 joint setpoint',
    '经动作映射，由底层 PD 执行'])
path('M310 615 H370'); path('M630 615 H730'); path('M1070 615 H1160')
text(660,598,'zₜ','small')

node(370,710,260,92,'本体观测历史 Oₜ',[
    '10 × 93 维；更新历史窗口'])
path('M630 750 H900 V670')

node(1160,710,340,92,'当前状态 ŝₜ + 上下文 ξ',[
    'ξ：摩擦、标定、质心偏移'])
node(1160,850,340,140,'Dynamics',[
    'MLP：2048 → 2048 → 2048',
    '学习速度响应 + 解析状态更新',
    'actor 更新期间固定参数 ω'],'model',tag='③')
path('M1330 802 V850')
path('M1500 615 H1535 V920 H1500')

node(730,850,340,140,'预测下一状态 ŝₜ₊₁',[
    '构造下一帧无噪声观测',
    '重新加入传感器噪声',
    '推进参考时间，进入下一步'])
path('M1160 920 H1070')
path('M820 850 V825 H500 V802')
rect(650,807,150,30,'#fff','#fff',0)
text(655,829,'反馈至策略','small')

node(370,850,260,140,'解析任务反馈',[
    '跟踪奖励 r̂ₜ₊₁',
    '软终止 pₜ₊₁',
    '存活权重 ĉₜ₊₁'])
path('M730 920 H630')

node(730,1045,340,130,'Critic',[
    '状态 + 目标 + ξ → 标量价值',
    'MLP：256 → 128 → 1',
    '另用固定 λ-return 更新 ψ'],'critic',tag='④')
path('M900 990 V1045')
text(920,1024,'末端 H','small')
node(370,1045,260,130,'Actor objective',[
    '折扣奖励 × 软存活',
    '+ 末端存活 × γᴴVψ',
    '最大化 Ĵ，更新 θ'],'loss')
path('M500 990 V1045'); path('M730 1110 H630')

path('M370 1110 H330 V540 H490 V560',True)
path('M490 540 H900 V560',True)
text(65,880,'反向传播','tag',fill='#b54e2d')
text(65,912,'虚线概括 loss','small')
text(65,939,'到 actor 的梯度；','small')
text(65,966,'实际经过模型、','small')
text(65,993,'反馈和价值路径。','small')
text(65,1226,'参数固定 ≠ 切断计算图：保留 ∂f/∂a、∂f/∂s 与 ∂V/∂s，让回报梯度穿过模型和 critic。','body')

rect(35,1290,1530,160,'#edf4ff','#9cbce6')
text(60,1333,'C   部署：只保留 Actor，50 Hz 闭环控制','section')
text(60,1375,'参考目标 → Motion Encoder → 32 维 latent + 本体历史 → Shared Decoder → 29 维动作 → PD → G1','body')
text(60,1412,'不需要在线调用 Dynamics / Critic，也不在每个控制周期重新优化未来 32 步。','small')
text(55,1491,'来源：SuperMimic arXiv:2610.28480v2，Fig. 2、§3、附录 A–D、Table A.4。本文重绘，非作者原图。','small')
parts.append('</svg>')
OUT.write_text('\n'.join(parts),encoding='utf-8')
print(OUT)
