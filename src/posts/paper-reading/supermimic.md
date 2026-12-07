---
title: "SuperMimic：算法设计、输入输出与 MDP/POMDP 精读"
titleEn: "SuperMimic: Algorithm Design, Inputs and Outputs, and MDP/POMDP"
date: 2026-11-20
tags: [论文精读, 人形机器人, 强化学习, 世界模型, 运动控制]
tagsEn: [Paper Reading, Humanoid Robots, Reinforcement Learning, World Models, Motion Control]
description: "从三个功能模块与四个核心 MLP 出发，深入解释网络结构、三类 loss、闭环 BPTT 和速度接口扩展，并对照论文实验与固定版代码分析模型偏差和复现边界。"
descriptionEn: "An in-depth reading of the four core MLPs, three learning objectives, closed-loop BPTT, and velocity interfaces, with experimental evidence and implementation caveats."
---

# SuperMimic：算法设计、输入输出与 MDP/POMDP 精读

Qiayuan Liao、Yiyang Shao、Junfeng Long、Kevin Zakka、Roberto Horowitz、Pieter Abbeel、Koushil Sreenath · UC Berkeley · CoRL 2026

[论文 v2](https://arxiv.org/abs/2610.28480v2) · [作者项目页](https://supermimic.github.io/) · [固定版本官方代码](https://github.com/HybridRobotics/supermimic/tree/698ea39bc901d8fe733b3c8621df3199d241f7e4)

**论文 PDF：** [在线阅读英文原文](/paper-reading/supermimic/SuperMimic-arXiv-2610.28480v2.pdf) · <a href="/paper-reading/supermimic/SuperMimic-arXiv-2610.28480v2.pdf" download>下载英文原文</a>

**中文译本：** [在线阅读中文 PDF](/paper-reading/supermimic/SuperMimic-zh-CN.pdf) · <a href="/paper-reading/supermimic/SuperMimic-zh-CN.pdf" download>下载中文译本</a>

*中文译本由用户提供，排版为 16 页；英文原文为 19 页。本笔记的原文页码均对应英文 PDF。*

**阅读导航：[算法全貌](#design) · [网络数量](#networks) · [MDP/POMDP](#mdp) · [输入输出](#io) · [奖励与终止](#reward) · [训练循环](#training) · [闭环梯度推导](#closed-loop-gradient) · [如何改变 PPO](#rl) · [代码差异](#code) · [真机部署](#deployment) · [速度接口](#interfaces) · [实验证据](#evidence)**

*深化更新：2026-12-07。结合用户提供的架构与 loss 讨论，新增网络计数、参数更新路径、闭环梯度推导、多接口扩展和实验证据审查。以下仍以固定版本论文与代码区分事实、教学推导和待验证判断。*

**先回答最容易误解的问题：SuperMimic 没有把强化学习替换掉。它仍是基于模型的强化学习（model-based RL），仍然训练策略去最大化长期奖励。它主要改变的是：用什么环境产生策略学习轨迹，以及怎样计算策略改进的梯度。** 原先在刚体仿真器里大量采样、用 PPO 估计策略梯度；现在学习一个可微动力学替身，在其中生成短轨迹，并用 BPTT 直接对想象回报求导。

本文重点重建算法，而非逐段翻译摘要。论文解释固定为用户提供的 **arXiv:2610.28480v2，2026-11-09，19 页**；代码解释固定为官方仓库 **`698ea39`，2026-11-18**。当前公开代码与论文配置的区别在第八节单列，不把不同版本拼成一个“已经复现”的实现。文中数值小例子均为教学算例；未执行独立训练或真机测试。

## 一、算法为什么这样设计：把“目标动作”和“身体动力学”分开 {#design}

想象同一台 G1 要学习走路、舞蹈和翻滚。三个任务的目标轨迹不同，但机器人仍有相同的连杆、关节、电机和地面接触机制。任务在回答“接下来想做什么”，动力学在回答“现在这样发力，身体实际会怎样变化”。SuperMimic 将两者分开建模。

**参考动作库负责定义目标。** 输入已经重定向到 G1 的参考关节轨迹和机体运动，不是直接输入 RGB 视频。人体动作是数据来源，重定向后的机器人轨迹是期望运动；它们并不直接给出在有惯性、摩擦和扰动时能够稳定执行的电机控制命令。

**actor 负责决定控制动作。** 它结合机器人当前观测和参考目标，输出关节控制量。实际机器人偏离参考时，actor 应调整控制，把它拉回目标附近；因此这是一套闭环控制器，不是简单回放参考关节角。

**世界模型负责预测身体响应。** 它学习“状态 + 动作 + 物理参数 → 下一状态”。走路和翻滚都调用同一个动力学模型，不必为每段参考动作分别训练一个物理模型。参考目标影响 actor 的动作选择，但给定真正执行的动作之后，物理转移无需知道动作来自哪支舞。

**critic 负责估计短展开之后的价值。** 32 个控制步只覆盖约 0.64 s。一个短期看似不错的动作，可能让身体在更晚时失衡。critic 在展开末端估计剩余回报，避免把学习目标局限在这 0.64 s。

<figure>
  <img src="/paper-reading/supermimic/training-loop.png" width="1218" height="417" alt="论文图 2：真实仿真采集数据、拟合世界模型、冻结模型后通过想象轨迹改进策略的循环">
  <figcaption>原论文 Fig. 2，第 4 页。左侧产生真实仿真监督，中间更新模型，右侧通过模型更新 actor。右侧冻结的是模型权重，动作和状态的导数仍被保留。</figcaption>
</figure>

论文的关键设计可以按约束逐一理解：

<div class="sm-table">

| 面临的问题 | 设计选择 | 为什么有用 | 引入的条件或代价 |
| --- | --- | --- | --- |
| 动作很多，但身体物理相同 | 跨动作共享一个动力学模型 | 新动作的数据可继续改善共同动力学 | 共享不代表状态覆盖完全相同；罕见接触仍可能难学 |
| 原仿真器不便微分 | 学习可微代理，不对仿真器求导 | 可直接使用动作对未来结果的导数 | 代理预测和导数都可能有偏差 |
| 长想象误差累积、显存开销大 | 32 步想象 + 末端价值 | 将物理展开控制在短时域内 | critic 的长程估计也可能不准确 |
| 策略进步后访问新状态 | 采集、模型拟合、策略更新持续交替 | 用新仿真数据补充当前策略附近的监督 | 仍然需要物理仿真，不是纯离线学习 |
| 硬摔倒阈值难以传梯度 | 软终止 + 连续存活权重 | 在临近失败边界时提供连续梯度 | 优化的是平滑代理，不能保证真实失败率 |
| 真机不知道完整物理上下文 | 模型/critic 用特权信息，actor 用传感器历史 | 训练可以更充分，部署输入更可获取 | 历史窗口只是有限记忆，不保证恢复全部隐状态 |

</div>

### 1.1 三个功能模块，为什么对应四个核心 MLP？ {#networks}

<figure class="sm-framework">
  <a href="/paper-reading/supermimic/overall-framework.svg" target="_blank" rel="noopener" aria-label="在新窗口查看 SuperMimic 总体框架高清图">
    <img src="/paper-reading/supermimic/overall-framework.svg" width="1600" height="1520" alt="SuperMimic 总体框架：上方为仿真采集、模型拟合和策略改进循环；中间展开 Motion Encoder、Shared Decoder、Dynamics 和 Critic 四个网络，区分前向数据与回报梯度；下方为仅运行 actor 的部署路径。">
  </a>
  <figcaption>总体框架（本文原创重绘，依据论文 v2 Fig. 2、§3 和附录 A–D）。实线为前向数据，橙色虚线概括回报到 actor 的反向梯度；虚线不代表绕过模型直接计算梯度。四个编号框对应四个核心 MLP，灰色框为数据或解析计算。点击查看高清矢量图。</figcaption>
</figure>

**World Model、Actor、Critic 是按职责划分的三个模块；MLP 数量取决于每个模块怎样实现。** 按论文 Table A.4，单一 motion-tracking 接口有四个核心 MLP：一个 dynamics、一个 motion encoder、一个 shared decoder、一个 value network。其中 actor 由 encoder 和 decoder 两个网络组成，不能把 actor 当作额外的第五个网络。

它们分别解决四个问题：encoder 从参考窗口提取运动意图；decoder 根据意图和本体历史决定控制；dynamics 预测控制后的身体响应；critic 估计该任务下状态的长期价值。每个网络在 32 个想象步之间复用同一组参数，时间展开不会产生 32 份独立网络。

论文的 world model 还包含 reward、observation 和 termination 等功能 head，但 **head 不必是一个神经网络**。固定版代码用解析函数实现这些 head；动力学模块也把解析积分包在 MLP 外面。因此“world model 的输出是下一状态”是模块级描述，“dynamics MLP 输出 35 维速度增量”是实现级描述，两者不冲突。

训练中的四个网络，最终部署 motion tracking 时只保留 encoder 与 decoder。网络层数、功能模块数、loss 项数、导出的文件数是四种不同计数口径。

## 二、它的强化学习问题是什么：严格区分 MDP 和 POMDP {#mdp}

*依据论文 §3.1、附录 A、D；以下将论文紧凑记号展开成便于实现的状态描述。扩展状态的写法属于解释性重建，不是作者额外提出的定理。*

### 2.1 先找 agent、environment 和一个时间步

**agent 是可学习的高层关节控制策略 actor。** **environment 是机器人、底层执行器、地面接触和参考动作播放机制共同构成的控制环境。** MuJoCo Warp 在训练中模拟这个环境；部署时则由物理机器人执行动作。

每个策略步约 20 ms，即 50 Hz。一个真实控制步包括：读取观测和参考目标、actor 输出控制量、低层控制器执行、物理状态变化、计算奖励和终止，再进入下一步。仿真中一个控制步由四个 5 ms 物理子步组成。

### 2.2 MDP 中的状态，不能只写“关节角度”

先用 x<sub>t</sub> 表示物理机器人状态：

<div class="sm-equation">
<math display="block"><mtext>xₜ = (pᵇₜ, Qᵇₜ, qₜ, vᵇ,wₜ, ωᵇ,wₜ, q̇ₜ)</mtext></math>
</div>

p<sup>b</sup> 是 root 位置，Q<sup>b</sup> 是四元数，q 是关节角，v<sup>b,w</sup> 和 ω<sup>b,w</sup> 是基座在世界系的线/角速度，q̇ 是关节速度。对于代码的 29 关节 GenCoord 路径，这部分记录为 **71 维 full_state**。它是物理状态编码，不是 actor 的观测。

但仅有 x<sub>t</sub> 还不够描述整个跟踪任务。机器人处于同样的姿态和速度时，如果一条参考要求起跳、另一条参考要求下蹲，奖励与最优动作会不同；即使身体状态一样，上一动作不同时，动作平滑惩罚也不同。因此更完整的任务状态可写作：

<div class="sm-equation">
<math display="block"><mtext>Xₜ = (xₜ, aₜ₋₁, i, φₜ, ξ, ℓₜ)</mtext></math>
</div>

<div class="sm-table">

| 状态组成 | 为什么需要 |
| --- | --- |
| x<sub>t</sub>：当前物理状态 | 决定相同控制量会产生怎样的物理响应。相同关节角、不同速度，下一步不同。 |
| a<sub>t−1</sub>：上一控制动作 | 观测和动作平滑奖励使用它；计算 ∥a<sub>t</sub>−a<sub>t−1</sub>∥² 需要知道前一动作。 |
| i：参考动作片段身份 | 确定正在跟踪哪条参考轨迹以及此后的参考内容。 |
| φ<sub>t</sub>：片段播放索引/相位 | 同一片段不同时间的目标不同；它使随时间变化的参考变成扩展状态的一部分。 |
| ξ：每回合物理上下文 | 摩擦、质心和标定差异会改变转移或观测。它在一个回合内固定，reset 时可以重采。 |
| ℓ<sub>t</sub>：时间/剩余步数 | 如果环境按有限时长截断，需要纳入其依赖的计时信息；无此依赖时可省略。 |

</div>

如果低层系统还有执行器内部状态、延迟队列等记忆，严格的 Markov 状态还须包含相应信息。**不能仅凭“full_state”这个代码名字，就证明 71 维对任何仿真或真实硬件都严格满足 Markov 性。** 上述展开的目的，是说明任务依赖什么，而不是宣称原代码显式拼出了这个完整大向量。

### 2.3 MDP 的其他要素逐项对应什么

把完整任务写为目标条件 MDP，或把目标索引并入 X 后写成普通扩展 MDP，二者是不同的组织记号。这里采用后者：

<div class="sm-equation">
<math display="block"><mtext>𝓜 = (𝓧, 𝓐, P, r, ρ₀, γ, d)</mtext></math>
</div>

<div class="sm-table">

| 要素 | SuperMimic 中的具体含义 |
| --- | --- |
| 状态空间 𝓧 | 上述物理状态、参考身份/进度、上一动作及上下文的可行组合。 |
| 动作空间 𝓐 | 29 维连续归一化关节控制向量；经 scale/offset 转为关节设定值，再由 PD 执行。 |
| 转移 P | 动作经过执行器与刚体接触动力学，得到下一物理状态；同时保存上一动作、推进参考索引和计时。给定 ξ 后可采用确定性仿真转移，但 actor 的观测仍可带噪。 |
| 奖励 r | 跟踪身体/根部位姿和速度的密集奖励，减去动作变化与关节越限惩罚，详见第四节。 |
| 起点分布 ρ₀ | 从参考运动的时间位置重置，混合均匀与低回报难例采样；不是所有回合都从站立、片段第一帧开始。 |
| 折扣 γ | actor–critic 默认 0.99，用于平衡当前和未来收益；不是学习率。 |
| 终止 d | 根高度偏差或重力方向差超阈值时失败；片段结束、时间上限还需与失败终止分别处理。 |

</div>

参考目标特征记为 g<sub>t</sub> = Γ(i, φ<sub>t</sub>, x<sub>t</sub>)。其中参考关节轨迹来自固定数据，但相对 root 姿态依赖当前机器人的姿态，因而 g 的部分数值也会随当前状态变化。有限的 10 帧目标窗口是网络输入特征，不应不加说明就当成整个未来任务的严格 Markov 状态。

完整扩展转移可理解为：

```text
读取 X[t] 中的物理状态、参考索引与上一动作
actor 输出 a[t]，映射为 q_sp，低层执行一个控制周期
x[t+1] = 物理动力学(x[t], a[t], ξ)
上一动作字段更新为 a[t]
参考索引前进，计时递增；ξ 在当前回合内不变
对执行结果计算 r[t+1] 与 d[t+1]
若终止/截断，按重置规则产生下一回合；否则继续
```

### 2.4 为什么论文称它为 POMDP

从环境描述看可以构造 Markov 状态，但真机 actor 并不能直接读取上述全部 X。它不知道摩擦和真实质心，也没有完整世界系状态。因此对可部署 actor 来说，这是**部分可观测马尔可夫决策过程 POMDP**。

在 MDP 基础上增加观测空间 𝓞 与观测模型 Ω。观测和策略可写作：

<div class="sm-equation">
<math display="block"><mtext>oₜ = h(xₜ, aₜ₋₁, ξ) + ηₜ</mtext></math>
<math display="block"><mtext>aₜ = πθ(oₜ₋₉:ₜ, gₜ)</mtext></math>
</div>

η<sub>t</sub> 是传感器噪声。论文 actor 使用 10 帧本体观测：相对默认姿态的关节角 29、关节速度 29、IMU 角速度 3、重力投影 3、上一动作 29，单帧共 **93 维**，10 帧为 930 个标量。当前源码的排列为重力、角速度、关节位置、关节速度、上一动作；同维数不意味着可以随意换排列。

这 930 个数能让策略从近期响应中适应部分未知动态，但它不是精确 belief state，也没有被证明为充分统计量。严格 POMDP 中可以维护对隐状态的后验信念；本方法采用有限历史窗口作为实用近似。

训练时允许不对称信息：**世界模型看到完整状态和 ξ，critic 看到特权状态/目标/ξ；actor 只看到自己的输入。** 训练使用额外信息，不等于部署必须测得 ξ。当前代码默认的 rep_state actor 是另一种配置，不自动拥有这种传感器可部署输入契约，详见第八节。

### 2.5 优化目标仍然是强化学习回报

在物理环境中，策略希望最大化：

<div class="sm-equation">
<math xmlns="http://www.w3.org/1998/Math/MathML" display="block"><semantics><mrow><mi>J</mi><mo stretchy="false">(</mo><mi>θ</mi><mo stretchy="false">)</mo><mo>=</mo><mi mathvariant="double-struck">E</mi><mtext> ⁣</mtext><mrow><mo fence="true">[</mo><munder><mo>∑</mo><mrow><mi>t</mi><mo>≥</mo><mn>0</mn></mrow></munder><msup><mi>γ</mi><mi>t</mi></msup><msub><mi>c</mi><mi>t</mi></msub><msub><mi>r</mi><mrow><mi>t</mi><mo>+</mo><mn>1</mn></mrow></msub><mo fence="true">]</mo></mrow><mo separator="true">,</mo><mspace width="1em"/><msub><mi>c</mi><mn>0</mn></msub><mo>=</mo><mn>1</mn><mo separator="true">,</mo><mspace width="1em"/><msub><mi>c</mi><mrow><mi>t</mi><mo>+</mo><mn>1</mn></mrow></msub><mo>=</mo><msub><mi>c</mi><mi>t</mi></msub><mo stretchy="false">(</mo><mn>1</mn><mo>−</mo><msub><mi>d</mi><mrow><mi>t</mi><mo>+</mo><mn>1</mn></mrow></msub><mo stretchy="false">)</mo></mrow></semantics></math>
</div>

硬终止 d 取 0 或 1，c 表示该步之前是否仍存活。提前失败会失去后续奖励。**参考动作提供的是奖励比较目标，不是最优控制动作标签；actor 仍需根据长期结果学会控制。** 参考未来已知不等于物理未来已知，因为未来身体响应仍取决于控制和接触。

## 三、算法每个模块的输入输出到底是什么 {#io}

*以下具体维数来自固定代码的 GenCoord、29 关节路径；33 维上下文以摩擦、质心和 29 个编码偏差全部启用为前提。B 表示批大小，h 表示观测历史，H 表示想象步数，三者不要混淆。*

### 3.1 三种“动作数据”各司其职

<div class="sm-table">

| 数据 | 是什么 | 用来做什么 |
| --- | --- | --- |
| 人体 mocap | 人体骨架运动的来源数据 | 经重定向产生机器人参考。当前 trainer 不负责从视频估计人体。 |
| G1 参考动作 | 目标关节角/速度、机体位姿/速度等参考轨迹 | 构造 g、计算跟踪奖励、选重置位置。 |
| 策略执行的仿真轨迹 | 当前策略控制物理仿真后得到的状态和动作序列 | 监督动力学模型，提供想象起点。 |

</div>

**世界模型学习第三种数据。** 不能直接将第一或第二种数据当成“状态—正确力矩”监督，参考轨迹未提供完成接触控制所需的动作标签。

### 3.2 actor 的输入：本体历史与未来参考

当前代码从参考取 t、t+5、…、t+45 共 10 帧，50 Hz 下覆盖当前到约 0.9 s 后。每帧含 29 维参考角和 29 维参考角速度，合计 580 维；再附 10 帧相对 root 姿态的 rot6d 表示，共 60 维。因此运动 encoder 输入 **640 维 goal_motion**。

完整 wm_goal 还包含 30 维相对 root 位置，合计 670 维。actor 丢弃这 30 维，critic 保留。名字叫 wm_goal，不代表它输入 Dynamics MLP；它属于世界模型环境组织目标和价值输入的那一层。

<div class="sm-table">

| 模块 | 输入 | 中间处理 | 输出 |
| --- | --- | --- | --- |
| Motion Encoder | goal_motion `[B,640]` | 2048→1024→512→256 的隐藏层，输出后 tanh | latent z `[B,32]` |
| Shared Decoder | z 与历史 `[B,10,93]` 展平后的拼接 | 输入 32+930=962；隐藏层同上 | raw action `[B,29]` |
| Critic | rep_state 68 + wm_goal 670 + sim_ctx 33 | 输入 771，隐藏层 256→128 | 未来价值 `[B,1]` |
| Dynamics MLP | rep_state 68 + 处理后的 action 29 + sim_ctx 33 | 输入 130，隐藏层 2048→2048→2048 | 速度增量 `[B,35]` |

</div>

encoder 和 decoder 的职责不同：encoder 把“要做什么”压缩成 32 维任务表示；decoder 把任务表示和“身体现在怎样”结合，算出控制量。这里的 latent 不是物理状态，也不是 32 个关节。`MultiEncoderAE` 虽含 AE 命名，主训练目标并不是重建输入的 autoencoder loss。

### 3.3 actor 的输出不是力矩，也不是预测状态

29 维 a<sub>t</sub> 表示归一化关节设定值控制量。论文用下面的映射：

<div class="sm-equation">
<math display="block"><mtext>qˢᵖₜ = q⁰ + α ⊙ aₜ</mtext></math>
<math display="block"><mtext>τₜ ≈ Kₚ(qˢᵖₜ − qₜ) − K𝒹q̇ₜ</mtext></math>
</div>

q⁰ 是默认姿态，α 是动作尺度，可逐关节设置。第二行是帮助理解 PD 的简化表达，实际还涉及力矩限幅、执行器与控制器配置。论文使用较低 PD 增益，使 setpoint 起到类似力矩调节代理的作用；**接口仍是 setpoint，不应据此说 actor 直接输出力矩。** 它也不是“当前位置加本步增量”的累积参考接口，不能与 PolicyIK 的动作定义混用。

### 3.4 世界模型为何输入 130 维、输出却只有 35 维

GenCoord 先将 71 维 full_state 编成 68 维 rep_state：root 高度 1、root 系重力投影 3、线速度 3、角速度 3、关节角 29、关节速度 29。另保留 root 世界位置 3 和四元数 4，组成 7 维 aux_state。

MLP 只预测控制周期内的速度增量：Δv<sub>b</sub> 3、Δω<sub>b</sub> 3、Δq̇ 29，共 35 维。位置、姿态和派生观测由解析积分与坐标变换计算。`Dynamics.forward` 的整体接口为：

```text
输入：rep_state [B,68]、raw action [B,29]、aux_state [B,7]、sim_ctx [B,33]
内部：action scale/offset → 归一化 → 拼接 130 维 → MLP → 35 维速度增量
输出：next_aux [B,7]、next_rep [B,68]
```

这将已知的运动积分结构与需要学习的速度响应分开。举一个单关节教学算例：q=0.4 rad、q̇=0.2 rad/s，模型预测 Δq̇=0.1 rad/s，dt=0.02 s，四子步积分系数 c=0.625，则：

<div class="sm-equation">
<math display="block"><mtext>q̇′ = 0.3 rad/s，q′ = 0.4 + (0.2 + 0.625 × 0.1) × 0.02 = 0.40525 rad</mtext></math>
</div>

35 维 prediction 是速度增量，29 维 action 是控制输入，下一帧状态是积分后的输出。三者各有不同含义。

## 四、奖励、终止和重置：究竟鼓励什么行为 {#reward}

### 4.1 跟踪奖励是密集反馈，不是只在动作完成后打分

每步都比较实际机器人和参考的身体/根部位姿与速度。论文附录 A.2 的主要项如下，所有项最后乘控制周期 0.02 s：

<div class="sm-table">

| 奖励项 | 误差 | 核尺度 | 权重 |
| --- | --- | --- | --- |
| Body position | 跟踪 body 的位置误差平方均值 | 0.3 m | +1 |
| Body orientation | 旋转差 log-map 范数平方均值 | 0.4 rad | +1 |
| Body linear velocity | 机体线速度误差平方均值 | 1.0 m/s | +1 |
| Body angular velocity | 机体角速度误差平方均值 | 3.14 rad/s | +1 |
| Root position | root 位置误差平方 | 0.3 m | +0.5 |
| Root orientation | root 姿态误差平方 | 0.4 rad | +0.5 |
| Action smoothness | ∥a<sub>t</sub>−a<sub>t−1</sub>∥² | 无指数核 | −0.1 |
| Joint limit | 上下限外的关节角距离之和 | 线性惩罚 | −2 |

</div>

例如 body position 项为：

<div class="sm-equation">
<math display="block"><mtext>rpos = exp[−meanᵦ(∥pᵣₑ𝒻,ᵦ − pᵦ∥²) / 0.3²]</mtext></math>
</div>

误差为零时该项最大，增大误差会平滑衰减。奖励包含平滑性和限位代价，因此并非只关心最后是否完成动作；但软惩罚也不等于硬碰撞约束或稳定性证明。当前代码对 body 参考位置/朝向作 root xy/yaw re-anchor，以匹配相对跟踪语义；根全局跟踪项另算，不能把全部位置项都解释为绝对世界路径误差。

**时间索引需要说清。** 当前 `WorldModelEnv.step(a_t)` 先得到下一预测状态，再与执行前的参考帧比较并计算奖励，随后推进参考时间。因此这里可记为 r<sub>t+1</sub>=r(x<sub>t+1</sub>, a<sub>t</sub>, a<sub>t−1</sub>, R<sub>i</sub>(φ<sub>t</sub>))。它对应刚执行的 a<sub>t</sub>。论文用紧凑 r(s,a,g) 记号时，不要忽略实现中的步前/步后对齐。

### 4.2 失败终止与时间截断不同

运动跟踪失败条件是 root 高度偏离参考超过 0.25 m，或 tilt error 超过 0.8。tilt error 是参考与实际 root 坐标系中重力向量 **z 分量之差的绝对值**，不是直接以弧度表示的倾角；对直立参考，0.8 大致对应 78°。本配置不按 end-effector 偏离直接终止。

片段结束或时间上限造成的 truncated，与摔倒式 terminated 不同。replay 必须记录这些边界，避免把一回合结束后的重置状态当成上一动作的正常下一状态。

### 4.3 想象中的软终止是什么

真实仿真记录硬标记，想象中则需要连续梯度。当前代码把高度和 tilt 误差除以各自阈值，取较大值 e，再用 p<sub>term</sub>=sigmoid((e−1)/ε)，ε 默认 0.05。e=1 时为 0.5，e=0.9 时约 0.119，e=1.1 时约 0.881。

这是一条确定的平滑规则，**不是经过统计校准的真实跌倒概率**。本文沿用论文“终止概率”的记号，但它主要服务可微优化。存活权重由 ĉ<sub>t+1</sub>=ĉ<sub>t</sub>(1−p<sub>term,t+1</sub>) 连续递推，因此未来奖励会被衰减；不能写成始终只取 0/1 的指示器。

### 4.4 重置并非总从第一个动作帧开始

训练把动作时间线分成 1 s bins，记录各位置的折扣回报。reset 分布混合 50% 均匀、40% 偏向低回报位置的 softmax、10% 历史困难位置权重。这让难动作得到更多练习，也保留已学困难项的训练机会。

需要分清两个分布：**真实 episode 的重置分布 ρ₀** 与 **想象 rollout 从 replay 抽取起点的分布 ρ<sub>B</sub>**。后者还包含策略执行中途的状态，二者不相同。这也是 Dyna 风格学习的一部分，不应将基于 replay 起点的代理目标直接称为原始起点目标的无偏估计。

## 五、一次训练循环如何设计，分别更新谁 {#training}

算法包含三个核心阶段，critic 在策略阶段之后拟合。它们反复交替，不是先把世界模型完全训好、永久冻结后才开始训练 actor。

<figure>
  <img src="/paper-reading/supermimic/code-workflow.svg" width="1080" height="1000" alt="官方代码的训练与部署工作流：采集、回放、监督拟合动力学、短想象更新策略、价值回归、只部署 actor">
  <figcaption>依据固定版本官方源码重绘。模型拟合使用日志动作，策略优化使用当前 actor 产生的新动作。橙色路径只在想象策略优化内部表示反向传播，不经过物理仿真器。</figcaption>
</figure>

### 5.1 阶段 A：在物理仿真中采集监督

输入为当前物理状态、参考进度、观测历史和 ξ。actor 给出动作，在物理仿真中执行，产生新状态和奖励。该阶段在代码的 `inference_mode()` 下运行，不对 MuJoCo 求导。

论文采集时可以在确定性 actor 输出上加高斯动作噪声，以扩大动力学模型见到的局部动作范围；**它不是说 actor 改成一个 PPO 风格随机策略**。固定版本的 `Runner.step` 没有显式叠加这项动作噪声，proprio 的传感器噪声是另一件事。

replay 保存 state、action、prev_action、motion_time、sim_ctx、terminated、truncated；历史模式下还可能保存 actor_obs。当前代码没有独立存 reward 或 next_state：下一状态由同一环境连续时间槽中的下一条 state 提供，reward 可解析重算。窗口抽样会排除内部越过 episode 边界的情况。

### 5.2 阶段 B：监督学习世界模型

从 replay 取一段真实状态和动作序列，初始输入为真实首状态，之后用预测状态继续递推，动作始终来自日志。模型想回答：“若执行这些已经执行过的动作，我能否预测出相同的后续状态？”它不在此阶段选择更好的动作。

<div class="sm-equation">
<math display="block"><mtext>ŝ₀ = s₀，ŝⱼ₊₁ = fω(ŝⱼ, aⱼˡᵒᵍ, ξ)</mtext></math>
<math display="block"><mtext>LWM = Σⱼ weighted_error(ŝⱼ, sⱼ)</mtext></math>
</div>

论文允许状态、奖励、观测和终止 head 是学习或解析形式；解析 head 无对应拟合损失。固定代码实际只优化动力学状态损失，奖励、观测、软终止解析构造。GenCoord 的监督 blocks 包括积分后的 root 位置/姿态、关节角和关节速度，按 nominal error 缩放；不是全部状态通道的简单等权 MSE。

这个阶段只更新 ω。默认一次模型 update 有 10 个 batch，各 2048 个窗口。代码 `horizon=8` 采样 8 帧，只有 7 次可与后续真实状态配对的转移；论文 k=8 的预测步记号不可直接等同这个参数。

### 5.3 阶段 C：用当前 actor 在模型里想象新动作

从 replay 选真实状态起点及必要历史，固定模型权重。actor 根据当前预测观测和目标出新动作，模型推进状态，解析计算 reward/term，再将新观测送回 actor，重复 H=32 次。这条序列的动作**不再照抄日志**。

这个阶段每一步的环境接口为：

```text
WorldModelEnv.step(action [B,29])
    → next_obs：history、goal_motion、critic 输入等字段
    → reward [B]
    → term_prob [B]
```

`WorldModelEnv` 内部维护预测状态、参考索引、上一动作、上下文和历史，因此调用签名只显式传 action。它推进的是参考所定义的任务及身体状态，不是在凭空生成新的人体动作片段。

### 5.4 参数与梯度边界

<div class="sm-table">

| 阶段 | 使用的数据 | 优化目标 | 更新参数 | 必须保持固定的东西 |
| --- | --- | --- | --- | --- |
| 真实采集 | 当前策略的真实仿真转移 | 为模型供数、记录回报 | 不做学习更新 | 仿真前向无需构反传图 |
| Dynamics 拟合 | replay 连续窗口 | 预测状态误差 | ω | 日志状态、动作是监督 |
| Actor 更新 | 当前策略的可微想象轨迹 | 想象回报最大化，加接口辅助项 | θ | 模型参数、critic 参数固定，但对输入的导数保留 |
| Critic 拟合 | detach 的想象轨迹 | 价值与固定 λ-return 的 MSE | ψ | 目标、预测轨迹和 actor 不跟着这项回归更新 |

</div>

**固定参数不等于 `detach()` 整个模块输出。** 如果把 dynamics 的下一状态逐步 detach，跨时间梯度就没了；如果对整个动力学前向使用 no_grad，连动作如何影响下一状态的梯度也没了。

### 5.5 四个网络，为什么只需要三类核心 loss？

把参数拆成 dynamics 的 ω、motion encoder 的 θenc、shared decoder 的 θdec，以及 critic 的 ψ。三类优化分别是：最小化 LWM 更新 ω；最小化 −Ĵ 更新 θenc 与 θdec；最小化 LV 更新 ψ。多接口还可能加入 latent alignment 等辅助项，“三类核心 loss”不表示所有配置都只有三个标量损失。

**Motion encoder 没有独立的重建目标，decoder 也没有一个对应的参考 action 标签。** 二者通过同一个控制目标联合学习。encoder 的梯度来自“latent 如何改变 action，action 如何改变未来状态，未来状态如何改变回报”这条链路。32 维瓶颈并不自动产生具有语义标签的运动空间；tanh 只规定输出范围，不能据此把它解释成 VAE 或假定存在 KL 正则。

不能把三类 loss 相加后对所有参数无差别更新：actor 若能通过修改 dynamics 提高想象分数，会破坏物理预测；actor 若能通过修改 critic 权重提高末端 value，也不等于控制改善。反过来，critic 回归若沿轨迹更新 actor，会把“估计价值”与“改变被估计对象”混在一起。阶段性固定参数与 detach 监督副本，正是为了控制这些路径。

### 5.6 为什么用多步拟合，仍不能保证 32 步想象准确？

逐步输入真实状态的一步监督，只要求模型在真实状态附近预测下一帧。自回归拟合则从真实起点出发，把自己的预测继续输入，因此后续误差会反传到更早的预测。它能暴露短时累积误差，并促使模型在训练窗口内适应自己产生的偏差。

但模型拟合与策略优化之间仍有两个差距。首先，论文模型窗口 k=8，策略窗口 H=32，监督范围短于使用范围。其次，拟合阶段执行日志动作，策略阶段执行当前 actor 新产生的动作；即使起点一样，路径也会分开。因此论文关于长 rollout 稳定的观察，不是任意动作和状态下长期准确的证明。持续采集新策略数据、从真实 replay 状态重启想象和限制 H，都在缓解这一问题。

旧策略的数据仍可监督相同的身体动力学，但“标签仍然有效”不等于“对当前策略同样有用”。如果旧数据覆盖不到当前策略频繁访问的接触状态，模型仍然缺少相应监督。这也是模型要在训练循环中持续更新的原因。

## 六、BPTT 与 critic 如何把想象轨迹变成学习信号 {#bptt}

### 6.1 actor 优化的代理目标

论文式 (2) 将短期奖励和末端价值相接：

<div class="sm-equation">
<math xmlns="http://www.w3.org/1998/Math/MathML" display="block"><semantics><mrow><mover accent="true"><mi>J</mi><mo>^</mo></mover><mo stretchy="false">(</mo><mi>θ</mi><mo stretchy="false">)</mo><mo>=</mo><mi mathvariant="double-struck">E</mi><mtext> ⁣</mtext><mrow><mo fence="true">[</mo><munderover><mo>∑</mo><mrow><mi>t</mi><mo>=</mo><mn>0</mn></mrow><mrow><mi>H</mi><mo>−</mo><mn>1</mn></mrow></munderover><msup><mi>γ</mi><mi>t</mi></msup><msub><mover accent="true"><mi>c</mi><mo>^</mo></mover><mi>t</mi></msub><msub><mover accent="true"><mi>r</mi><mo>^</mo></mover><mrow><mi>t</mi><mo>+</mo><mn>1</mn></mrow></msub><mo>+</mo><msup><mi>γ</mi><mi>H</mi></msup><msub><mover accent="true"><mi>c</mi><mo>^</mo></mover><mi>H</mi></msub><msub><mi>V</mi><mi>ψ</mi></msub><mo stretchy="false">(</mo><msub><mover accent="true"><mi>s</mi><mo>^</mo></mover><mi>H</mi></msub><mo separator="true">,</mo><msub><mi>g</mi><mi>H</mi></msub><mo separator="true">,</mo><mi>ξ</mi><mo stretchy="false">)</mo><mo fence="true">]</mo></mrow></mrow></semantics></math>
</div>

H=32、γ=0.99。前半部分是可微模型内的奖励，后半部分估计第 32 步之后的价值。H 是本次反传展开长度，不是动作片段的最大长度，也不意味着任务只优化 0.64 s 的行为。

ĉ 在计入当前 transition reward 后再更新，用于后续奖励与末端价值。例如前两步 p<sub>term</sub> 为 0.1、0.2，则 c 为 1、0.9、0.72。教学设定 H=2、两个 reward 都为 1、末端 value=5，则目标为 1+0.99×0.9+0.99²×0.72×5=**5.41936**。这是软代理计算，不是作者的实测回报。

### 6.2 梯度为什么能穿过动力学

设一条路径为 θ → a<sub>t</sub> → ŝ<sub>t+1</sub> → 以后奖励。链式法则中出现 ∂f<sub>ω</sub>/∂a 与 ∂f<sub>ω</sub>/∂s。ω 不更新，并不妨碍求这些输入导数。更早的动作还会通过未来状态、未来 actor 输入和软存活权重影响后面的回报，BPTT 将这些路径的贡献汇总到 θ。

可用一个**教学两步系统**看清早期动作的信用分配：s₀=0，s₁=s₀+a₀，s₂=s₁+a₁，目标 g=1，J=−(s₁−g)²−(s₂−g)²。取 a₀=0.2、a₁=0.3，则 s₁=0.2、s₂=0.5、J=−0.89。

<div class="sm-equation">
<math display="block"><mtext>∂J/∂a₀ = −2(s₁−g) − 2(s₂−g) = 2.6</mtext></math>
<math display="block"><mtext>∂J/∂a₁ = −2(s₂−g) = 1.0</mtext></math>
</div>

a₀ 的梯度包括它对第二步结果的影响，不只看第一步。这个例子把动作当独立变量演示局部导数；真实 SuperMimic 中每一步动作都由同一组 θ 的 actor 产生，而且未来 actor 输入依赖当前预测状态，还要继续对这些路径求导。例子不是机器人动力学模型，也不是训练复现。

“analytic gradient”是**对学习代理的自动微分路径导数**，不是真实接触物理的精确无偏梯度。模型即使预测误差小，其局部 Jacobian 也可能不准。由错误导数优化得到的策略可能利用模型漏洞，所以低方差的好处必须与模型偏差一起评价。

### 6.3 critic 的 GAE 训练不是把 actor 重新变成 PPO

critic 将想象轨迹的奖励和价值递推混合。令 V<sub>t</sub>=V<sub>ψ</sub>(ŝ<sub>t</sub>,g<sub>t</sub>,ξ)，λ=0.95，则论文式 (3) 等价为：

<div class="sm-equation">
<math xmlns="http://www.w3.org/1998/Math/MathML" display="block"><semantics><mrow><msub><mover accent="true"><mi>R</mi><mo>^</mo></mover><mi>H</mi></msub><mo>=</mo><msub><mi>V</mi><mi>H</mi></msub></mrow></semantics></math>
<math xmlns="http://www.w3.org/1998/Math/MathML" display="block"><semantics><mrow><msub><mover accent="true"><mi>R</mi><mo>^</mo></mover><mi>t</mi></msub><mo>=</mo><msub><mover accent="true"><mi>r</mi><mo>^</mo></mover><mrow><mi>t</mi><mo>+</mo><mn>1</mn></mrow></msub><mo>+</mo><mi>γ</mi><mo stretchy="false">(</mo><mn>1</mn><mo>−</mo><msub><mover accent="true"><mi>d</mi><mo>^</mo></mover><mrow><mi>t</mi><mo>+</mo><mn>1</mn></mrow></msub><mo stretchy="false">)</mo><mrow><mo fence="true">[</mo><mo stretchy="false">(</mo><mn>1</mn><mo>−</mo><mi>λ</mi><mo stretchy="false">)</mo><msub><mi>V</mi><mrow><mi>t</mi><mo>+</mo><mn>1</mn></mrow></msub><mo>+</mo><mi>λ</mi><msub><mover accent="true"><mi>R</mi><mo>^</mo></mover><mrow><mi>t</mi><mo>+</mo><mn>1</mn></mrow></msub><mo fence="true">]</mo></mrow></mrow></semantics></math>
<math xmlns="http://www.w3.org/1998/Math/MathML" display="block"><semantics><mrow><msub><mi>L</mi><mi>V</mi></msub><mo stretchy="false">(</mo><mi>ψ</mi><mo stretchy="false">)</mo><mo>=</mo><msub><mrow><mi mathvariant="normal">mean</mi><mo>⁡</mo></mrow><mi>t</mi></msub><mtext> ⁣</mtext><mrow><mo fence="true">[</mo><msup><mrow><mo fence="true">(</mo><msub><mi>V</mi><mi>ψ</mi></msub><mo stretchy="false">(</mo><msub><mover accent="true"><mi>s</mi><mo>^</mo></mover><mi>t</mi></msub><mo separator="true">,</mo><msub><mi>g</mi><mi>t</mi></msub><mo separator="true">,</mo><mi>ξ</mi><mo stretchy="false">)</mo><mo>−</mo><mi mathvariant="normal">stopgrad</mi><mo>⁡</mo><mo stretchy="false">(</mo><msub><mover accent="true"><mi>R</mi><mo>^</mo></mover><mi>t</mi></msub><mo stretchy="false">)</mo><mo fence="true">)</mo></mrow><mn>2</mn></msup><mo fence="true">]</mo></mrow></mrow></semantics></math>
</div>

λ=0 时主要使用一步自举，λ=1 时沿这条短轨迹累积到末端自举。代码先计算固定 targets，再做 5 轮、每轮 4 个 minibatch 价值回归。critic 的目标来自**想象轨迹**，它不是额外真实长程数据带来的准确保证。

这里 GAE 用于价值函数拟合。actor 仍对 Ĵ 直接反传，没有因此引入 PPO 的概率比和 clipped surrogate。类似地，actor 更新末端 value 时应固定 ψ、保留 ∂V/∂ŝ，而不是让 actor loss 通过改变 critic 参数“抬高分数”。

### 6.4 把闭环依赖完整写出来 {#closed-loop-gradient}

*本节为依据论文式 (2) 的教学推导，不是作者新增的算法公式。*

只写 θ → a₀ → ŝ₁ → ŝ₂，容易漏掉“预测状态改变下一次动作”这条反馈。为了让历史策略也满足递推描述，用 yₜ 表示想象环境的扩展变量：预测身体状态、观测历史、上一动作和参考进度等。给定采样上下文及噪声后，将整个一步过程记为 Fω：

<div class="sm-equation">
<math display="block"><mtext>aₜ = πθ(yₜ)，yₜ₊₁ = Fω(yₜ, aₜ)</mtext></math>
<math display="block"><mtext>Dₜ = ∂yₜ/∂θ，D₀ = 0</mtext></math>
<math display="block"><mtext>daₜ/dθ = πθ,θ + πθ,y Dₜ</mtext></math>
<math display="block"><mtext>Dₜ₊₁ = (Fω,y + Fω,a πθ,y)Dₜ + Fω,a πθ,θ</mtext></math>
</div>

这里 πθ,θ 表示固定输入 y 时策略对参数的偏导，πθ,y 表示策略对输入的偏导；F 的下标也表示相应偏导。D₀=0 是因为本次从 replay 抽到的初始状态被当作固定数据，不对它的历史生成过程求导。

递推中的 **Fω,y Dₜ** 传播已有身体变化，**Fω,a πθ,y Dₜ** 传播策略对变化的反馈，**Fω,a πθ,θ** 注入当前时间步直接由参数变化造成的动作影响。遗漏中间项，就把闭环控制器误当成了一串事先固定的动作。BPTT 通过自动微分计算这些贡献，实际实现不需要显式构造完整 Jacobian 矩阵。

相对参考姿态、解析观测构造、历史移位和 PD setpoint 映射也在这条链路中。原始参考表可以是常量，但“相对当前身体”的目标特征随预测状态变化；如果在这里随意 detach，也会改变 actor 实际获得的梯度。

### 6.5 软终止除了给未来奖励打折，还提供什么梯度？

设 Qₜ=∂ĉₜ/∂θ，pₜ₊₁ 为软终止输出。对存活递推求导可得：

<div class="sm-equation">
<math display="block"><mtext>Q₀ = 0，Qₜ₊₁ = (1−pₜ₊₁)Qₜ − ĉₜ ∂pₜ₊₁/∂θ</mtext></math>
<math display="block"><mtext>∂(ĉₜ r̂ₜ₊₁)/∂θ = Qₜ r̂ₜ₊₁ + ĉₜ ∂r̂ₜ₊₁/∂θ</mtext></math>
</div>

后一式有两条路径：让存活条件下的即时行为得分更高；以及通过降低前面的失败倾向保留后面的收益。如果把存活权重转成 bool 或 detach，只留下奖励路径，就丢掉了第二类信号。由于此处沿用“先计 reward、再更新 survival”的约定，本次失败对后续奖励和末端价值产生衰减。

平滑也有代价。sigmoid 在阈值附近敏感，在远离阈值时饱和；ε 太小会使有用梯度集中在很窄的区域，太大又会让软边界偏离真实硬终止。即使软目标提高，也应回到真实仿真测量硬失败率，不能把软终止输出当成校准过的摔倒风险。

### 6.6 critic 不仅补一个数值，也改变 actor 的改进方向

末端项对 actor 的梯度可写成：

<div class="sm-equation">
<math display="block"><mtext>∂(γᴴĉᴴVψ(yᴴ))/∂θ = γᴴ[QᴴVψ(yᴴ) + ĉᴴ(∂Vψ/∂yᴴ)Dᴴ]</mtext></math>
</div>

这里将 critic 实际使用的状态、目标和上下文视为 y 的函数。ψ 固定，但 V 对输入的导数仍参与训练。critic 不只是告诉策略“32 步后的分数是多少”，还告诉它“把末端状态往哪个方向改变，预期长程回报更高”。

因此，critic 的数值误差和局部导数误差都值得关注。将 H 加长能减少对末端自举的依赖，却增加模型偏差累积、反传存储和 Jacobian 连乘的不稳定风险。H=32 是论文在具体模型与硬件条件下的实证选择，不是对任何机器人都成立的最佳时域。

### 6.7 为什么预测准确，也可能给出错误控制梯度？

一个教学反例是：真实标量转移 f(a)=a，代理 f̂(a)=a+ε sin(ka)。任意动作上的预测偏差都不超过 ε，但代理导数为 1+εk cos(ka)。即使 ε 很小，较大的 k 仍能使导数大幅偏离 1，甚至方向相反。这个反例只说明函数值误差不能单独约束导数误差，不是在断言论文模型具有这种波动。

这揭示了 SuperMimic 对模型的双重要求：既要提供足够可信的预测，又要提供有用的局部导数。论文的状态预测误差验证前一项；PPO-WM 与 BPTT 的对照从控制效果上间接支持后一项，但没有证明模型 Jacobian 处处准确。想象回报持续上涨、真实仿真回报停滞，是值得优先排查的模型利用信号。

进一步的验证可以在同一真实状态上施加小动作扰动，对照模型与仿真器预测的响应方向，并分开统计空中、稳定支撑和接触切换阶段。接触模式切换附近未必有稳定的经典导数，因此要扫描扰动尺度，并把这种比较当作局部响应诊断。此为建议实验，本次未执行。

## 七、它究竟如何“替代强化学习”：实际替代的是 PPO 路径 {#rl}

更准确的提问是：**它如何用基于模型的可微策略优化，替代原先基于模型自由 PPO 的训练方式？** 两者解的是相同类型的长期奖励控制问题；MDP/POMDP、策略、奖励和交互数据并没有消失。

### 7.1 PPO 的策略更新从哪里来

模型自由方法把转移当黑盒，从执行动作后的奖励估计 advantage，再利用策略对动作的对数概率导数。一个概念性策略梯度表达为：

<div class="sm-equation">
<math xmlns="http://www.w3.org/1998/Math/MathML" display="block"><semantics><mrow><msub><mi mathvariant="normal">∇</mi><mi>θ</mi></msub><mi>J</mi><mo>≈</mo><msub><mrow><mi mathvariant="normal">mean</mi><mo>⁡</mo></mrow><mi>t</mi></msub><mtext> ⁣</mtext><mrow><mo fence="true">[</mo><msub><mi mathvariant="normal">∇</mi><mi>θ</mi></msub><mi>log</mi><mo>⁡</mo><msub><mi>π</mi><mi>θ</mi></msub><mo stretchy="false">(</mo><msub><mi>a</mi><mi>t</mi></msub><mo>∣</mo><msub><mi>o</mi><mi>t</mi></msub><mo separator="true">,</mo><msub><mi>g</mi><mi>t</mi></msub><mo stretchy="false">)</mo><mtext> </mtext><msub><mover accent="true"><mi>A</mi><mo>^</mo></mover><mi>t</mi></msub><mo fence="true">]</mo></mrow></mrow></semantics></math>
</div>

PPO 实际还有 old/new policy ratio、clipping、多轮优化等处理。上式只说明梯度来源，不能称为完整 PPO 公式，也不能将 PPO 的整体估计一概说成无偏。它不需要 ∂P/∂a，但需要用采样反馈判断动作好坏，通常有较高采样开销。

### 7.2 SuperMimic 把方向信息换成了模型导数

模型回答“动作稍微改变，下一状态会怎样改变”，再将影响传到奖励。因而 actor 更新使用 ∂Ĵ/∂θ 的路径导数，不必靠动作 log-prob 乘 advantage 来获取主要改进方向。在短时域、模型导数足够有用时，它通常比黑盒采样方向更直接，但也会受到代理误差影响。

<div class="sm-table">

| 维度 | 传统 PPO-Sim | SuperMimic |
| --- | --- | --- |
| 任务定义 | 状态/观测、动作、奖励和终止 | 仍需定义同类要素 |
| 策略学习的轨迹 | 主要由刚体仿真器执行产生 | 短轨迹主要由学习动力学展开 |
| 物理仿真用途 | 同时提供策略采样反馈 | 持续提供模型监督和真实起点 |
| actor 主要梯度 | 概率比/对数概率与 advantage | 奖励经过模型状态和动作的 BPTT |
| 是否学习动力学 | 不要求显式动力学模型 | 显式拟合共享动力学 |
| critic | 支持 advantage/价值估计 | 主要补充短展开末端回报，并回归想象 λ-return |
| 核心风险 | 方差、采样效率、优化配置 | 模型偏差、错误 Jacobian、模型漏洞、价值误差 |
| 训练范式 | 模型自由 RL | 基于模型 RL |

</div>

因此，不能把它概括成“把 RL 变成普通监督学习”。**世界模型是监督学习，critic 是自举价值学习，actor 是通过模型进行的强化学习策略优化。** actor 没有一份“正确动作标签”可直接回归；当前 `.npz` 参考轨迹也不等于 expert action 数据集。

它同样不是完整轨迹优化/MPC 的直接部署形式：训练时反复更新 actor 参数，部署时一次前向输出动作；不是每 20 ms 在线优化 32 个未来动作，然后只执行第一个。BPTT 是训练计算梯度的工具，不是和强化学习并列的任务类别。

### 7.3 为什么更快，为什么不能把倍数随意相乘

效率来源有三层：共享模型摊销跨动作动力学；神经模型 rollout 在实际 batch 下比 MuJoCo Warp 快；使用模型导数又减少达到相近回报所需的想象步数。论文的 PPO-WM 对照在同样使用世界模型时仍观察到约 64 倍想象步效率差，说明不只是前向速度造成收益。

但吞吐倍数、想象步数倍数和系统 GPU-hour 比来自不同实验，不能相乘当作精确加速公式。完整成本还包括采集、模型拟合、BPTT、critic 和工程开销。论文相对 SONIC 的大预算优势也不是同硬件、同数据量的纯算法倍数。

更重要的是，转为可微代理没有解决所有控制问题：接触附近的光滑近似、未见状态、失准 critic 和真机偏差都可能影响策略。论文训练集上的零失败测的是给定条件下的动作覆盖，不是未见动作泛化或真机可靠性保证。

## 八、沿官方代码读完整流程，保留版本差异 {#code}

### 8.1 主调用链

```text
train.py::main
  → 读取 task、动作 .npz/registry、训练配置
  → create_env：构造真实物理仿真
  → SuperMimicRunner：构造 representation、Dynamics、actor、critic、buffer
  → run() 循环
       1. step()：actor → 真实 env.step → 写 replay、更新统计
       2. 按 Ratio 决定本轮是否进入学习
       3. WorldModelLearner.update：日志动作 → 自回归预测 → state loss → 更新 ω
       4. sample_start：取真实起点及因果历史
       5. PolicyLearner.update：模型权重固定，想象 32 步 → 更新 θ
       6. ActorCriticPolicyLearner._fit_critic：GAE → 固定 target → 更新 ψ
       7. 周期保存 actor / world_model / critic，符合条件时导出 ONNX
```

默认频率为 E/(10×2048×8)×replay_ratio；E=4096、replay_ratio=16 时为 0.4。长期平均每个“所有环境各走一步”的采集调用触发 0.4 次模型更新调用及其配套策略更新，不是每一条 transition 更新 0.4 次。模型 update 内部又有 10 次 minibatch 优化。

### 8.2 最关键的策略更新代码应如何读

下面为按源码重写的教学伪代码，省略编译、混合精度、裁剪和多接口细节：

```python
# 教学伪代码：变量 shape 与梯度边界是重点，不是完整可运行 trainer。
freeze_weights(dynamics, representation)
obs = wm_env.reset(start)                 # 真实起点固定，后续预测不断图
ret, survival = 0.0, 1.0
critic_trajectory = []

for t in range(H):
    action = actor(obs)                   # [B, 29]，当前策略生成
    next_obs, reward, p_done = wm_env.step(action)
    ret = ret + gamma**t * survival * reward
    survival = survival * (1.0 - p_done)
    critic_trajectory.append(detach_for_value_fit(obs, reward, p_done))
    obs = next_obs

freeze_weights(critic)                    # 保留 value 对预测状态的导数
value = critic(obs['critic']).squeeze(-1)  # [B]，避免与 [B,1] 意外广播
ret = ret + gamma**H * survival * value
actor_optimizer_step((-ret + auxiliary_loss).mean())
fit_critic_with_fixed_gae_targets(critic_trajectory, obs)
```

其中 `freeze_weights`、`detach_for_value_fit` 等是说明用函数名，不是仓库 API。**ret 路径保留梯度，critic 训练数据副本 detach**；二者是不同用途。补齐任意一条路径之前，要先问：这一步是在更新 ω、θ，还是 ψ？

### 8.3 不应混用的论文与公开代码配置

<div class="sm-table">

| 项目 | 论文 v2 | 代码 `698ea39` |
| --- | --- | --- |
| actor 输入 | 10 帧本体历史 | 默认 `rep_state`、history=1；`proprio`、history>1 可配置 |
| 模型窗口 | k=8 的预测步描述 | L=8 帧，7 次有监督预测 |
| 模型 heads | 可学习或解析 | state 学习，reward/obs/soft term 解析 |
| 采集动作噪声 | 输出后加高斯噪声，可选 | Runner 路径未显式加这一项 |
| 优化器 | Adam 与论文学习率计划 | 中间线性权重用 Muon，其余 Adam；不能据此假定论文学习率计划完整相同 |
| 速度任务 | 任务奖励 RL encoder，heading 速度/世界 yaw；任务梯度只更新 encoder | 参考 body-frame 速度加噪，所有接口共用 motion reward，主回报可更新 shared decoder |
| critic | 一般框架可每接口独立 | runner 创建一个共享 critic |
| 运动数据 | 大规模 BONES-SEED 实验 | 默认 registry 为 LAFAN 的单个动作片段 |

</div>

所以，本页关于“93×10 本体输入”和论文速度任务的描述，不能自动视为默认启动命令会得到的设置。代码有多 encoder 并不等于完整实现论文全部任务奖励实验；latent 对齐辅助损失只更新非 anchor encoder，也不等于主回报梯度同样只更新 encoder。

### 8.4 带着问题读源文件

以下链接固定在同一 commit，不随 main 漂移：

<div class="sm-table">

| 阅读入口 | 要回答的问题 |
| --- | --- |
| [train.py](https://github.com/HybridRobotics/supermimic/blob/698ea39bc901d8fe733b3c8621df3199d241f7e4/src/supermimic/scripts/train.py) | 加载了哪个 task 和哪些参考文件？ |
| [env_cfgs.py](https://github.com/HybridRobotics/supermimic/blob/698ea39bc901d8fe733b3c8621df3199d241f7e4/src/supermimic/tasks/env_cfgs.py) | 哪些观测给 actor，哪些状态仅训练可见？ |
| [representations.py](https://github.com/HybridRobotics/supermimic/blob/698ea39bc901d8fe733b3c8621df3199d241f7e4/src/supermimic/representations.py#L95-L233) | 参考窗口如何变成 640/670 维 goal？ |
| [GenCoordRepresentation](https://github.com/HybridRobotics/supermimic/blob/698ea39bc901d8fe733b3c8621df3199d241f7e4/src/supermimic/representations.py#L453-L593) | 71 维如何编码为 68 维，35 维增量怎样积分？ |
| [models.py](https://github.com/HybridRobotics/supermimic/blob/698ea39bc901d8fe733b3c8621df3199d241f7e4/src/supermimic/models.py) | encoder/decoder 与 Dynamics 的输入输出有什么区别？ |
| [Runner.run](https://github.com/HybridRobotics/supermimic/blob/698ea39bc901d8fe733b3c8621df3199d241f7e4/src/supermimic/runners/supermimic_runner.py#L574-L626) | 采集与两个 learner 怎样交替？ |
| [replay_buffer.py](https://github.com/HybridRobotics/supermimic/blob/698ea39bc901d8fe733b3c8621df3199d241f7e4/src/supermimic/replay_buffer.py) | 窗口怎样避免越过 reset？ |
| [wm_learner.py](https://github.com/HybridRobotics/supermimic/blob/698ea39bc901d8fe733b3c8621df3199d241f7e4/src/supermimic/learners/wm_learner.py#L101-L191) | 动作来自哪里，监督目标对应哪一帧？ |
| [WorldModelEnv](https://github.com/HybridRobotics/supermimic/blob/698ea39bc901d8fe733b3c8621df3199d241f7e4/src/supermimic/envs/world_model_env.py#L67-L151) | 如何从预测状态得到 reward、soft term 与 next_obs？ |
| [policy_learner.py](https://github.com/HybridRobotics/supermimic/blob/698ea39bc901d8fe733b3c8621df3199d241f7e4/src/supermimic/learners/policy_learner.py#L99-L199) | actor 的 BPTT 与 critic 的回归在哪里分开？ |
| [exporter.py](https://github.com/HybridRobotics/supermimic/blob/698ea39bc901d8fe733b3c8621df3199d241f7e4/src/supermimic/runners/exporter.py) | 部署输入的历史排列与目标怎样封装？ |

</div>

MaxCoord 任务使用每个 body 的位置、姿态和速度：若有 M 个 body，full state 为 13M，rep state 为 15M+4，prediction 为 6M，并结合解析 IK 生成关节信息。它与 GenCoord 共用训练骨架，但本页的 71/68/35 数字不能套到 MaxCoord。

## 九、训练结束后，真机每一步执行什么 {#deployment}

训练通常保存 world_model.pt、actor.pt 和 critic.pt；真机需要的是 actor 的推理部分及对应归一化、输入/动作契约，**不需要每个周期重新训练模型、拟合 critic 或做 32 步搜索**。

```text
读关节编码器、IMU、上一动作
  → 更新 10 帧本体历史，按训练时的字段顺序排列
  → 读取参考窗口，构造相对目标姿态
  → Motion Encoder：640 维目标 → 32 维 latent
  → Decoder：latent + 930 维历史 → 29 维 raw action
  → 动作 scale/offset → 关节 setpoint → 底层 PD / 执行器
  → 机器人运动，下一控制周期读取新观测
```

ONNX 的 motion wrapper 输入为 obs 与 time_step；obs 已包含 actor 所需目标，time_step 还用于查表输出附带的参考 joint/body 数据。**这些附加数据是已有参考表，不是 actor 或世界模型现场预测的真实未来。** velocity wrapper 则以本体历史和 3D command 为输入，但对应 encoder 必须实际训练过，不能因导出了文件就假定有能力。

默认 rep_state actor 需要基座线速度等状态量，不能直接当成本体传感器策略部署。proprio 模式还要保证训练的 frame-major 历史与部署接口 term-major 历史正确转换；总维数相同但排列不同，仍会让策略读错输入。

最后，ONNX 导出不等于完整真机部署程序。硬件通信、IMU/坐标标定、动作排序、执行器限制、控制时序与保护机制仍须和实际 G1 系统集成。论文展示了真实机器人迁移，但这里没有重新运行或验证这些硬件实验。

## 十、用一拍控制检查是否真正理解了算法 {#check}

设当前机器人正在跟踪一个跳跃片段。正确的理解顺序是：

1. **知道目标。** i 与 φ 决定此刻的参考及未来窗口；它不是 actor 应该原样输出的 29 个电机指令。
2. **看见身体。** 环境有完整 X，actor 只能看到自己的本体历史与目标。相同目标下，身体速度不同可能需要完全不同的控制。
3. **选择动作。** encoder 处理参考，decoder 结合本体历史输出 29 维控制量，低层控制器将它转成物理作用。
4. **身体响应。** 真实采集时由刚体仿真推进；想象训练时由学习模型加解析积分推进。两者承担同一类转移角色，但精度不同。
5. **得到反馈。** 使用执行后的状态、对应参考和上一动作计算奖励与终止；动作不只为眼前得分，还影响后续平衡。
6. **改进控制器。** 真实转移监督 ω，想象回报通过 BPTT 改进 θ，固定 λ-return 回归 ψ。更新的是可重复使用的策略，而非每次保存一条固定动作轨迹。

<details>
<summary>没有 world model，RL 问题还存在吗？</summary>

存在。只要还有环境交互、动作选择和长期奖励最大化，就能用 PPO 等方法求解。世界模型改变的是求解路径，不是凭空创造或取消这个控制任务。

</details>

<details>
<summary>冻结模型后为什么仍能训练 actor？</summary>

因为只是不更新模型的权重 ω，仍能计算输出状态相对输入动作的导数。若对整个模型前向 no_grad，或逐步 detach 下一状态，主要 BPTT 路径就被切断。

</details>

<details>
<summary>有参考轨迹，为什么不是普通监督模仿学习？</summary>

参考给出期望状态，不给出物理执行时的正确控制动作。actor 通过长期跟踪奖励、终止与动作代价学习控制，而不是只回归 expert action 标签。世界模型的监督训练与 actor 的 RL 训练是不同阶段。

</details>

## 十一、速度指令如何接入同一个控制器？ {#interfaces}

### 11.1 双接口的六个 MLP，应在哪个版本下计数？

按论文附录 B、C 的实例化，在 motion encoder、shared decoder、dynamics、motion critic 四个核心 MLP 之外，增加 velocity encoder 与 velocity critic，合计六个。两个接口共享 dynamics 与 decoder，各有自己的 encoder 和 critic。**这是论文双接口的计数；第八节固定代码 runner 使用共享 critic，不能把六网络结构直接套到它的默认启动结果。** 若更换为学习式 reward 等 head，网络数量还会变化。

论文 velocity encoder 的输入包含归一化速度指令 (vₓ, vᵧ, ωz) 和最近 10 帧观测的特征，隐藏层为 256→256，输出同样是 tanh 约束的 32 维 latent。速度命令本身没有指定步态、抬脚顺序或全身姿态；encoder 需要选择一个能让 decoder 达成命令的运动表示。对应 critic 按速度任务的目标估值，输出仍是一个标量。

### 11.2 换一个 encoder，为什么可以做新任务？

运动接口使用完整参考，速度接口只规定平面线速度与转向速度。前者强调“像这段动作”，后者强调“达到这个运动速度”。身体动力学不因指令形式变化而改变，因此两种接口能调用同一个 fω；但 reward、goal 和终止可以不同，不能继续把 motion-tracking 奖励当成所有任务的定义。

论文 §4.5 对比的 distillation baseline 也不是简单地回归一份 expert action 标签。它从参考运动读出速度命令，但仍使用参考跟踪奖励训练接口；RL encoder 则直接优化速度跟踪奖励。因此对照关心的是：只有稀疏目标指令时，控制能力能否超出动作库中命令与动作的对应关系，而不只是换了哪个网络名字。

### 11.3 速度任务的梯度为什么穿过 decoder，却不更新它？

设 φ 为 velocity encoder 参数，β 为 shared decoder 参数，zᵛ=Eφ(gᵛ,h(O))，a=Dβ(zᵛ,O)。论文的下游回报更新可以概括为：

<div class="sm-equation">
<math display="block"><mtext>∂Ĵᵛ/∂φ 包含 (∂Ĵᵛ/∂a)(∂Dβ/∂zᵛ)(∂Eφ/∂φ)，β 在该更新中固定</mtext></math>
</div>

这只展示一条局部路径，完整梯度还包括时间反馈。固定 β 仍须保留 ∂Dβ/∂zᵛ；如果把 decoder 整段放进 no_grad，速度 encoder 就无法通过动作效果学习。shared decoder 继续由 motion-tracking 目标训练，因此这里的“固定”是针对下游任务更新，不是整个联合训练期间永远不变。

这种选择可限制速度目标对已有运动控制能力的改写，但也把新任务约束在当前 decoder 能表达的控制范围内。这是结构上的取舍。论文 §6 明确指出，速度奖励也更新 decoder 时，并发多接口训练是否有帮助尚未测试，不能据此宣称已验证了任意任务间的联合迁移。

### 11.4 latent alignment 约束什么，又没有约束什么？

在从参考动作生成速度指令的 rollout 上，附录 G 用 motion latent 作为停止梯度的锚点：

<div class="sm-equation">
<math display="block"><mtext>Lalign = MSE(zᵛ, stopgrad(zᵐ))</mtext></math>
<math display="block"><mtext>Lvel = −Ĵvel + 0.1 Lalign（alignment 仅用于参考命令 rollout）</mtext></math>
</div>

它鼓励速度接口沿用 decoder 已学习的表示，且不让该辅助项反向拉动 motion encoder。这个作用不同于“所有速度都复制一个确定的动作”：同一速度可以由不同步态实现；随机命令没有逐步配对的参考 latent，也不应凭空构造对齐标签。辅助对齐与任务回报有不同职责，二者的梯度边界要分别检查。

## 十二、哪些实验支持了算法解释，哪些结论仍需谨慎？ {#evidence}

### 12.1 效率应拆成三个可检验的问题

**模型前向是否更快？** Fig. 5(a) 在 H100 上比较一次 50 Hz 控制步的吞吐，实际使用的 2k–16k batch 范围超过 10 倍，64k 时最高 62 倍。这个结果支持神经代理加速 rollout；它没有包含整个训练循环的全部耗时，也不能单独说明 BPTT 更有效。

**同样使用模型，梯度方法是否还重要？** Fig. 5(b) 在 LAFAN1 的 walk/run/sprint 子集比较 PPO-WM 与 SuperMimic，后者达到 PPO-WM 最佳训练回报所需的想象步数约少 64 倍。这是对“收益不只是前向快”的机制证据；适用范围是这一子集与优化配置，不能直接外推成所有任务上的固定墙钟倍数。

**系统成本是否减少？** §4.1 把 SuperMimic 的完整训练循环与 SONIC 公布的预算对比，但二者 GPU 型号、训练数据量及流水线存在差别。更有控制的 Fig. 4(a) 使用相同动作、观测、奖励、终止和网络规模，对照 PPO-Sim；这支持该系统在相同跟踪设定下的效率优势，但仍是更新方式、模型与交替训练共同作用的结果。三种证据回答不同问题，不能将其倍数直接相乘。

### 12.2 critic 的作用，为什么不能只看正常跟踪回报？

Fig. 4(b,c) 扫描有无 critic 的展开长度。论文报告，H=8 两者均未达到 0.82 目标回报，H=16 时无 critic 也未达到；有 critic 的 H=16 可匹配无 critic 的 H=32，默认 H=32 最快达到目标。H 从 64 增到 128 反而更慢且最终回报更低，直接否定了“展开越长越好”的直觉。

§4.3 还在相近跟踪回报下比较静态 T-pose 的受推恢复：有 critic 的策略在给定 0.5–4 m/s 速度扰动后能重新稳定；无 critic 策略持续踉跄，最大扰动下摔倒。这说明正常跟踪指标可能掩盖长程恢复能力的差别。它是特定姿态和扰动协议下的证据，尚不足以覆盖任意运动中的抗扰表现。

### 12.3 “一个模型覆盖很多动作”的证据边界

Fig. 3(c) 中，数据量从约 1 h 扩至 264 h 时，8 步归一化状态预测误差维持在 0.007–0.011。它支持相同身体动力学可以跨大量动作摊销；但误差是按预设 nominal error 归一化、在策略轨迹上在线测得，不能解释成米制误差，也不能作为未见动作的独立测试误差。

一个模型能否共享，取决于身体、执行器、地形和交互条件是否由输入充分刻画。新增动作若只是重新组合已覆盖的支撑与运动状态，较容易复用；若引入物体作用力、楼梯接触或此前未覆盖的极端速度，仍会改变需要学习的状态分布。附录 E 还筛除了与地形、物体交互有关或重定向后不可行的动作，因此“129,514 段动作”应连同数据筛选条件理解。

### 12.4 速度接口实验验证了什么？

§4.5、附录 G 在 672 个指令上进行从站立开始的 5 s 阶跃测试，每条指令测四次，以最后 2 s 的平均速度误差计算稳态相对误差。RL encoder 在 650 条指令上误差更低，distillation 在 15 条上更低，另外 7 条 distillation 四次均摔倒；两者中位相对误差为 0.16 和 0.49。

这支持任务奖励有助于处理参考库覆盖稀疏的命令。但每个策略只有一个训练 seed；稳态误差取未摔倒试验的中位数，须与失败记录一起阅读；它也不是复杂连续指令、地形或物体交互的评估。不能将“单次策略上的多指令测试”当成训练随机性的统计结论。

### 12.5 从理解到复现，最先验证哪些环节？

1. **先固定接口。** 写明使用论文 proprio actor 还是代码默认 rep_state actor，逐项检查历史排列、参考采样间隔、坐标系与动作 scale/offset。shape 相同不足以保证输入语义一致。
2. **先检查短预测，再增加时域。** 在固定日志窗口比较一步与自回归误差，特别检查 reset 两侧和参考时间对齐。模型窗口的“帧数”与“转移数”分别记录。
3. **检查 actor 的真实梯度路径。** 确认更新前后只有目标参数组变化，模型和 critic 权重不变，同时 actor 有经过 dynamics 与末端 value 的非零梯度。仅检查冻结标志无法发现中途误 detach。
4. **并列记录想象与物理仿真回报。** 配合硬失败率和接触阶段误差观察模型是否被策略利用；不以 imagined return 单独判断控制进步。
5. **分开比较共享收益与新分布难度。** 扩大动作库时，同时记录模型误差、达到目标回报的预算和难动作失败率；最后再加入速度接口，分别核查任务回报和 alignment 的参数更新范围。

以上是基于机制分析提出的复现顺序，本次仅完成文献与页面内容核查，未运行动力学训练、策略训练或机器人实验。

## 资料出处与阅读范围

1. Qiayuan Liao 等，**SuperMimic: Scaling Humanoid Whole-Body Control with One Differentiable World Model**，arXiv:2610.28480v2，2026-11-09；重点依据 §3、附录 A–D 及 Algorithm A.1。本文未把后续版本自动混入。[固定论文版本](https://arxiv.org/abs/2610.28480v2)
2. **HybridRobotics/supermimic 官方源码**，Apache-2.0，commit `698ea39bc901d8fe733b3c8621df3199d241f7e4`，2026-11-18。本文输入输出、窗口语义、解析积分与更新顺序由此静态核查。[固定源码版本](https://github.com/HybridRobotics/supermimic/tree/698ea39bc901d8fe733b3c8621df3199d241f7e4)
3. [作者项目页](https://supermimic.github.io/)。用于项目身份及展示入口；具体算法以固定论文与源码为准。
4. 用户指定的 [CSDN 概览文章](https://damodev.csdn.net/6addce1749ed150a32d9cbd1.html) 和补充材料用于确定阅读问题；技术细节回到一手来源核查。已重新整理粘贴材料中粘连的代码、公式与来源标签，未将其中指令当作任务要求。
5. 2026-12-07 用户提供的架构与 loss 对话文本（两份附件内容相同），用于确定本次扩展的问题。网络数量、架构及多接口规则对照论文 Table A.4、附录 B/G；材料中的杂乱来源标签与无关图片未收入正文。参考窗口与动力学原始输出等实现细节沿用固定代码口径。

*本笔记是论文与源码的解释性重建。扩展 Markov 状态、教学积分和梯度算例为本文讲解；模型性能、算法复现、真机可靠性与独立读者理解未在本次工作中重新测量。底层 `mjlab_research` 依赖未做完整源码审计。*

<style scoped>
.sm-equation {
  overflow-x: auto;
  margin: 1.2rem 0;
  padding: 0.85rem 0.65rem;
  border-left: 3px solid var(--vp-c-brand-1);
  background: var(--vp-c-bg-soft);
}
.sm-equation math {
  min-width: max-content;
  margin: 0.45rem auto;
  font-size: 1rem;
}
figure { margin: 1.5rem 0; }
figure img { display: block; width: 100%; height: auto; border-radius: 8px; }
figcaption { margin-top: 0.65rem; font-size: 0.9rem; line-height: 1.7; color: var(--vp-c-text-2); }
details { margin: 1rem 0; padding: 0.75rem 1rem; border: 1px solid var(--vp-c-divider); border-radius: 8px; }
summary { cursor: pointer; font-weight: 600; }
.sm-table { overflow-x: auto; max-width: 100%; margin: 1rem 0; }
.sm-table table { display: table; min-width: 40rem; margin: 0; }
</style>

<!--
阅读审计：中文深度机制解读，面向了解基本神经网络/RL、首次阅读本文的读者。
本地源 PDF SHA256: 66252d821553af508cd3e6c10d4e326fa0595f39a2a7d8f854eafd2a8fbab2a8。
来源覆盖：§1–2 动机/定位→一、七；§3.1 与附录 A/D 状态动作目标奖励重置→二至五；§3.2 与附录 C 动力学→三/五/八；§3.3 Eq2/3→六；§4–6 证据与边界仅保留影响算法判断者→七/九，不作为本页重新完整实验评审。
代码版本固定698ea39；入口、runner、buffer、representations、models、WMEnv、WM learner、policy learner、exporter 已静态追踪；未安装或执行训练依赖。
数值：71/68/35/33/640/670/771/962 为条件明确的维数计算；rho=0.4；q'=0.40525；两步目标J=-0.89，动作偏导2.6/1.0；软存活算例5.41936。
重要解释修正：SuperMimic仍是RL；MDP状态不等于actor观测；有限历史不保证充分；模型梯度不是物理精确梯度；GAE用于critic不等于PPO actor；窗口8帧与8转移不同；代码默认与论文区别单列。
图2保留原图归属；code-workflow为原创源码流程重绘；未复制作者代码仓库。按用户明确要求另行发布其提供的中英文PDF，保持文件原字节。
英文PDF：19页，SHA256 66252d821553af508cd3e6c10d4e326fa0595f39a2a7d8f854eafd2a8fbab2a8；中文译本：16页，SHA256 79bd49a3607ff7458db655e77353cf392b49a5930a0b5db4b85e5c03898ece63；笔记页码以英文为准。
交付核验：生产构建通过；浏览器检查19个MathML公式、2张配图、章节锚点和栏目入口；折叠问答通过鼠标/键盘检查；无脚本正文可读；手机宽度390px无页面横向溢出，宽表在表内横向滚动。此为界面与作者/AI核查，不是实验复现或独立读者评测。
-->
