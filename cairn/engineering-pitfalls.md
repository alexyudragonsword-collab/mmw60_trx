---
type: project_topic
status: active
summary: "开工前先读：vendored wifitrx 在 K ≠ 1 下会断在哪里、接收机里哪一步吃掉了多少 dB、YAML 浮点、numba 逐位相同的写法。"
tags: [mmw60, pitfalls, wifitrx, receiver]
contains: [pitfall, lesson, finding]
created: "2026-11-06"
updated: "2026-11-12"
related: [architecture-invariants.md, upclocking.md, external-validation.md]
authoring_mode: ai_generated
---

# 工程坑

## wifitrx 在 K ≠ 1 下的断点（都不改上游，在本库包一层）

- **`pilots._tables` 对 SCS 做精确相等匹配**（78.125e3 / 312.5e3），`tone_plan.standard`、`_ACTIVE_TONES*` 按 20/40/80/160/320e6 查表：
  把 `subcarrier_spacing_hz` 配成 312.5 kHz × K 直接 ValueError。→ 基准数字学 + `fs_eff`（upclocking.md §1）。
- **VHT 20 MHz 有 56 个有效音**（52 数据 + 4 导频），wifitrx 的 legacy 表给的是 11a 的 52：用 `tone_plan=contiguous(56)`，`pilot_positions` 在显式 plan 上按标准索引 ±7/±21 直接查，得到列 [21, 35, 7+28-1 …]；别用 `pilot_set="model"`。
- **`stf_waveform` 硬编码 0.8e-6 s 与 1.25e6 Hz**：在基准数字学上用没问题（K 只改 fs 的解释）。
- **wifitrx 的 `estimate_cfo` 只用 LTF 两段**（±SCS/2），STF 只是 AGC 激励："the estimators never look at it"。STF 粗估计是本库 `rx/cfo.py` 写的。
- **`run_full_cal` 在 K ≠ 1 直接失败**（第一步 `generate_ofdm_with_pilots`），另有绝对频偏探针（4.8 / 5.1 MHz、11 / 17 / 23 MHz）、固定样本窗（`max_lag = 32`）、320 MHz 调的阈值。里程碑 1 的校准表要逐项记这些。
- **更正（2026-11-11，wifitrx@96078aa）**：上面两条“导频表只认标准带宽”“`run_full_cal` 在 K ≠ 1 直接失败”对带导频的显式音计划已不成立：`TonePlan(..., pilots=)` / `contiguous(n, pilots=…)` 的导频跟着音计划走，
  `pilot_positions` 不再查表，任何 SCS 都能生成评分波形。本库的用法是 `calcheck.upclocked_scoring_config`（基准的音与导频 × K）。不带导频的音计划在非标准 SCS 上仍然 ValueError。
- **校准采集按符号数给，样本数随基准 FFT 点数变**：8 个符号在 11ac 20 MHz 基准上只有 1280 个样本，K = 32 时 GMP 拟合不够，DPD 一轮都不写入；采 32 个符号，仅发 EVM 好 2.9 dB（−21.9 → −24.8 dB，示例 03，预设工作点上；wifitrx 0.7.41 之前 5.8 dB、−27.7；2026-11-13 之前在默认驱动上是 −20.8 → −24.1；`topology-b.md` §3，`assumed.cal_capture_symbols`）。（这里原先写“DPD 之后比不开还差 3.5 dB”，那是 wifitrx ≤ 0.7.38 无条件写入最后一轮时的数，见下下条。）换基准或换 K 后先看采集了多少样本。
  **更正（2026-11-14）**：这条结论不成立。上面的数只是训练波形的一组随机数据（seed 0）。换 24 组数据，DPD 步写入的比例 K = 1 是 5/24（8 个符号）对 6/24（32 个），K = 32 是 2/24 对 6/24；PA 输出平均好 0.41 / 0.43 / 0.12 / 0.26 dB，中位都是 0（wifitrx 0.7.41 上重跑：K = 1 是 5/24 对 9/24、K = 32 是 1/24 对 4/24，平均 0.41 / 0.45 / 0.08 / 0.24 dB，中位仍是 0）。K = 1 上采集长度不起作用，K = 32 上作用很弱；在预设回退上 DPD 成不成主要看这一段数据（示例 03 灵敏度节，ROADMAP C8）。坑本身换了：**一个随机种子上的 DPD 读数不能当效果读**。
- **wifitrx ≤ 0.7.39 的 `ScaledPA` 在幅度斜坡上找小信号增益**：`ReferencePA(fs=, fir_fs=)` 的抽头隔 ≥ 2 个样本时它只读到主抽头（g0 = 1.0000，逐样本时 1.2295），同一颗 PA 的小信号增益被定高 1.80 dB；Psat 的锚不受影响。
  本库报告后对方在 0.7.40 修掉（B41：带记忆的模型逐电平读稳态，四种抽头间隔的 g0 都是 1.2301），`pamemory.memory_pa` 里的绕法已去掉。留着这条是因为它说明了一件事：两个模型的静态曲线相同不等于它们过同一个定标器得到同一个结果，要量。
- **wifitrx ≤ 0.7.38 的 DPD 步无条件写入最后一轮**：软压缩的 PA、采集太短、PA 记忆够不着时第 2 轮会比第 1 轮甚至比不加还差，旧版照写。0.7.39 起留观测通路上最好的一轮（B40）。
  旧数字里凡是“开了 DPD 反而更差”的格（示例 03 的 640 MHz 列、示例 06 的 60 GHz 观测整套序列、示例 07 的若干格）都是这个行为，不是器件的结论；本库据此下过一个错的推广（`topology-b.md` 被推翻的判断 7）。
- **wifitrx 默认驱动（`final_drive_scale` 0.12）不在预设回退上（当时 8 dB，现在 7.5 dB），而且落点跟着 PA 的增益走**：驱动定的是输入电平。预设换成测量的 PA（增益 23.2 dB，多 3.2 dB）后，它落在离 Psat 6.92 dB（Pout 7.68 dBm，P1dB 之下 2.3 dB）；换之前 11ad EM 的 Rapp（增益 20 dB）上是 10.4–10.7 dB（示例 03 / 08 是 10.73 dB，Pout 4.27 dBm）。不同的 PA 模型在同一驱动下还差约 1 dB。
  于是示例 03 / 08 的校准读数换 PA 后变差了（K = 8 回环 / 仅发 / 仅收 −29.0 / −26.7 / −27.5 → −21.0 / −20.4 / −27.5 dB，DPD 步各列 degraded），但那是工作点从远离压缩挪到了贴近压缩，不是 PA 变差：在同一回退 8 dB 上重跑整套序列，新 PA 仅发 EVM 不开 / 开 DPD −22.2 / −24.2 dB，旧的 −18.8 / −19.6 dB（示例 09 §4）。
  ROADMAP C8 原先担心的是“回退多了 2.5 dB、读数偏乐观”，换 PA 后反过来偏悲观（`topology-b.md` 被推翻的判断 9）。要在指定回退上读 DPD / 最终 EVM 用 `run_cal_at(obo_db=…)`（整套序列重跑到落点对上）；换 PA 或改增益后，先看默认驱动落在哪。
  2026-11-13 起示例 03 / 08 都这样做，落在预设的 7.5 dB 上（示例 03 六列 7.43–7.51 dB，2.56 GHz 列跑两遍）。示例 03 留了一行默认驱动的对照（K = 8：落在 6.92 dB，回环 / 仅发 −21.0 / −20.4 dB，与换工作点之前的表逐位相同），说明那时的差别全是工作点。
- **DPD 抽头间隔不能直接取 fs_eff / fir_fs，也不能默认 1**：要在自己的链路上、自己的回退上量（`pamemory.candidate_spacings`，`topology-b.md` §3b）。对方在 wifi_trx_cal#5 给的经验法则：PA 抽头间距远大于发射基带低通的记忆时取匹配间隔，两者相当时间隔 1 可能更好。本库 K = 8 上哪个好还随回退变（7.0–8.5 dB 互有胜负，9 dB 以上匹配）；对方的链路上没有这个交叉，匹配间隔处处好，所以这条也是链路相关的。`run_cal_at` 记下的 `dpd_tap_spacing` 是 DPD 步自己写进 `estimated` 的值，不是传进去的值。
- **不要在 DPD 的崖上比两颗 PA**：DPD 的收益在 PA 接近饱和时断崖式消失（参考 PA 上回退 7.0 → 7.5 dB 之间 EVM 差 4.0 dB；2026-11-18 预设换成 60 GHz 接收前端之前 3.4 dB；wifitrx 0.7.41 之前 4.2 dB），预设的回退就在崖上（2026-11-13 之前的 8 dB 在崖顶，现在的 7.5 dB 在崖口：无记忆的预设 PA 在 K = 8 上 DPD 拿回 0.0 dB，8 dB 时 2.2 dB；2026-11-18 预设换成 60 GHz 接收前端之前 2.0 dB）。两颗 PA 的崖只要错开 1–2 dB，单点上就读出 4–6 dB 的 EVM 差。（2026-11-17 更正：每 0.1 dB 扫过，它是 6.8–7.5 dB 一段约 7 dB/dB 的陡坡，不是跳变；成因是 wifitrx ILA 在饱和附近的收敛边，不是“留最好的一轮”在翻。扫 DPD 后的 EVM 时网格要比 0.5 dB 细，`tools/diag_c8_dpd_cliff.py`。）
- **按样本数定死的窗口，升频后会不够**（wifi_trx_cal#7，2026-11-17）：wifitrx ≤ 0.7.43 的回环对齐只搜 ±32 个样本；6 ns 的回环在 5.12 GS/s 上是 31–34 个样本。评分捕获越界 2 个样本，isolation 读法读成 −13.6 dB（真值 −22.6）；DPD 训练捕获正压在窗边，错位 0.2–1.7 个样本，K = 32 上“记忆代价 0.2–0.6 dB”的结论就是这么读出来的（对齐后 1.6–1.7 dB，`topology-b.md` §3b）。教训两条：凡是秒定义的量（回环时延、PA 记忆、滤波器群时延）碰到按样本定义的参数，升频时都要查一遍；一个只在最宽那一列上成立的好结论，先当成那一列的测量有问题。0.7.46 起对齐按全部 lag 上的相关峰重搜，`tests/test_calcheck.py`、`tests/test_ay_link.py` 守着斜坡。重新 pin 上游后本地要连慢测一起跑（`pytest -m slow`）：这次守着旧 K = 32 读数的正是一条慢测，只跑快测看不见，CI 才红。
  示例 07 因此连着下了两个错结论（`topology-b.md` 被推翻的判断 7、8）。做法：先扫回退看曲线，再在同一个 EVM 上比各自要退多少（`pamemory.backoff_penalty`）。
- **git worktree 里裸跑 pytest 测的是主目录的代码**：本库以可编辑方式装着，导入 `mmw60` 时可编辑安装胜过 `tests/conftest.py` 往 `sys.path` 里加的 worktree 路径。在 worktree 里跑测试要 `PYTHONPATH=src python -m pytest …`（示例与工具一直是 `PYTHONPATH=src` 跑的，不受影响）。2026-11-17 第一次跑 B43 的新测试时，读到的是主目录的旧行为。
- **`TDLChannel.k_db` 只让第一个 tap 变 Rician**，尾部功率不变；要 LOS 占优（抑制 GI 之外的 ISI）用本库 `channel.ExponentialTdl(los_k_db=…)`。
- `EvmBudget` 默认 `t_fft_s = 12.8e-6`：用时必须传 `1/SCS_eff`。

## 11be 编码路径里踩到的（A2，2026-11-07）

- **RX 自混频 DC 杀的不是 EVM 而是 CFO 估计**：−25 dBc 的 DC 在 EVM 上只在 CFO 把它搬进数据音后才显（−30 dB），但它在 CFO 校正之前就坐在 L-STF 自相关的输入里：
  SNR 5 dB 时估计偏 602 kHz（11be 80 MHz × 8 的 SCS 625 kHz，几乎整整一个子载波），SNR 2 dB 时偏 1.2 MHz，包全错；去掉 RX DC 项估计误差回到 3 kHz。
  修法是接收机的事，不是前端的：`RxConfig.dc_removal` 在突发前加一段静默（`N_SILENCE` 1024 样本），接收机在那上面量 DC 再减掉——这正是 wifitrx `rx_dc_offset` 校准步的量法。
  **第一版用整帧均值估 DC 是错的**：CFO 把一个数据音搬到离 0 Hz 只有 80 kHz（2.5 MHz − 2.42 MHz），16 个符号的短帧上 sinc(80 kHz × 8 µs) ≈ 0.47，半个数据音被当成 DC 减掉，
  11ac 40 × 8 "仅 CFO" 的隔离 EVM 从 −40 掉到 −26 dB；编码长帧看不出来，示例 02 的 EVM-only 短帧看得出来。默认关（里程碑 0 指纹），零中频预设开。`test_dc_removal_keeps_the_stf_estimator_honest_at_low_snr`。
- **11be 的 N_DBPS 不一定是整数**：996 音 RU 上 MCS 9 / 11（980 × 8 × 5/6 = 6533⅓、980 × 10 × 5/6）；规范就是这样写的，预 FEC 填充吃掉小数。`EhtMcs.n_dbps_exact` 是 Fraction，符号数用 ceil、载荷位数用 floor。
- **LDPC PPDU 流程的"加一个符号"分支会在短包上触发**：20 MHz MCS0 装 10 字节 → 1 个符号 234 个可用位、648 码缩短 207 删余 207 → 删余超过校验位的 10 % 且缩短不足 → 加符号、改为重复 27 位。写测试时按直觉猜"1 个符号"是错的，流程说 2 个。
- **4096-QAM 的 LLR 不能暴力搜**：n × 4096 距离矩阵在 980 音 × 几十符号上是 GB 级；wifitrx 的 Gray 方形星座前 m/2 位只看 I、后 m/2 位只看 Q，按轴搜是精确的（Q 项在两个假设下相同、相减抵消），`mapper.llr` 在 > 256 阶走这条，≤ 256 阶保持原算术（指纹）。

## 接收机里每一步的代价（K = 8、flat、MCS0、PER = 1e-2 处的 SNR；`tests/test_link.py`）

| 配置 | SNR@1e-2 |
|---|---|
| BCC 并集界（d_free = 10，32768 bit） | ≈ 2.0 dB |
| genie CSI、不做 CPE、不估 CFO（解码器本身） | 1.5–2 dB（压在并集界上） |
| genie CSI + 逐符号 4 导频 CPE | ≈ 4.4 dB |
| L-LTF 信道估计（平滑 3 音）+ CPE + STF/LTF CFO 估计（默认接收机） | ≈ 4.9 dB |
| 同上，不平滑 | ≈ 6.0 dB |
| 同上，平滑 9 音 | ≈ 4.1 dB |
| 改进的一档：跨符号 CPE 合并（17 符号）+ 平滑跨度自动选（示例 00 的 flat rx+，带 CFO / 相噪 / PA） | 2.54 dB [2.43, 2.62]（同一次运行里程碑 0 的接收机 5.25） |

- **逐符号导频 CPE 的代价来自尾部，不是方差**：4 个导频在 SNR 3 dB 下相位估计 σ ≈ 14°，平均损失只有 0.3 dB，但一个符号的 4 导频和碰巧抵消时整符号 52 bit 被转掉，交织只在符号内，Viterbi（d_free 10）救不回 → 这包就错。1262 符号 × 每符号 ~1e-4 的尾概率就是 PER 量级。跨符号合并已作为 `RxConfig.cpe_window_symbols` 落地（下节）。
- **CFO 估计开着就必须开 CPE**：估计残差（~0.02 SCS）的相位斜坡跨 1262 符号累积到多个弧度，没有 CPE 整包必错（`genie CSI, CPE off, CFO est on` → PER = 1）。
- **信道估计平滑要和相干带宽比**：K = 16 时音距 5 MHz，15 ns rms 的信道相干带宽 ~10 MHz，3 音平滑把估计拉偏到 EVM −7 dB；LOS 占优的默认信道纹波小才无妨。跨度逐包自动选已作为 `RxConfig.ce_smooth_auto` 落地（下节）。

## 改进接收机时踩到的（C1–C3，2026-11-11；`rx/tracking.py`、`tests/test_tracking.py`）

- **跨度选择的噪声估计不能用抛物线外推**：用 R(1)、R(2) 抛物线外推 R(0) 得信道功率 P，在选择性信道上把 P 读低（15 ns rms、5 MHz 音距：0.91 对 1.0），差额被记成“可平滑的噪声”，K = 16 Rayleigh 上选了 3 音。改成指数时延谱的自相关 P/(1 + a²d²) 拟合。
- **偏差只靠模型不行**：模型不知道链路自己滤波器的滚降。第二版在理想 20 MHz 链上选到 9 音，11ac MCS8 的门限从 25.9 掉到 28.0 dB。现在模型只决定 1 音还是 3 音；再宽要看实测的 mean|H_S − H|² 减去噪声份额后剩下的偏差，并且多让一个估计自身的散布 W₃·√(2/N)。
- **平手不等于不平滑**：看不到噪声（W 截在 0）且模型判平坦时，第三版落在“偏差 ≥ 节省”的等号上取 1 音，无噪声的 11be 20 MHz 链从固定 3 音的 −45.6 dB 掉到 −41.2 dB（LTF 估计里有一份 −41 dB 的音间不相关误差，W 的分辨力看不到它）。等号改归 3 音；示例 02 的隔离列（conv / cfo）当时读到的其实是这个底板。
- **窗口为 1 必须直接走 wifitrx 的 `correct_cpe_pilots`**：自己的实现在 window = 1 时算术等价但不逐位相同，里程碑 0 的指纹会动。
- **残余 CFO 的相位斜坡要先拿掉再平均**：否则 17 个符号的窗内相量互相抵消；用滞后 1 的乘积粗估、再用半窗滞后细化，平均后把斜坡加回去。
- **bootstrap 区间可能不含点估计**：下括点零错包时重抽的 PER 永远是 Jeffreys 后验的正数，插值点系统偏右。区间按定义放宽到包含点估计。
- **时域 EVM 列是接收机读到的 EVM**：换接收机它就动（≤ 2.56 GHz 的格低了 0.1–1.2 dB），解析列不动。拿它当“前端底板”时要记得里面有信道估计的份额。
- **归因先量再写**：2.56 GHz MCS0 从 5.42 到 1.06 dB，动手前猜是跨符号 CPE 的功劳；拆开量是自动平滑 3.4 dB、CPE 2.0 dB（理想链上反过来：0.85 / 1.7 dB）。

## 拓扑 A 踩到的（A1，2026-11-11；`src/mmw60/ifext.py`、`tests/test_ifext.py`）

- **wifitrx 的 `ipn_dbc` 是单边带口径**（相位功率 / 2，`impairments/phase_noise.py` 的 docstring 写着）：相位方差 = 2 × 10^(dBc/10)。A3 把 10^(dBc/10) 直接喂给 `EvmBudget.ipn_rad2`，
  相噪项读低 3.0 dB，当时还给它找了个物理解释（“不含 100 MHz 以上的底板”）。**一个恒定的 3.0 dB 差先查因子 2，再找物理。**
- **`BoundedDPD` 不能 `copy.deepcopy`**：它的 `__getattr__` 把未知属性转给 `self.model`，deepcopy 重建对象时 `model` 还没设，无限递归。预失真器是拟合好的无状态可调用对象，复制链时共享它。
- **`tx_power` 步的目标功率是在 wifitrx 自己的参考驱动（0.25 rms）上定义的**：链路跑在 0.15，差 4.4 dB。配置里的 `chip_pout_dbm` 指链路驱动下的输出，建链时换算。这颗芯片的增益码到 18.9 dBm 封顶。
- **整套校准不能照搬到 60 GHz 观测回环**：第二级 PA（OBO 8 dB）在观测通路里，IQ 校准把它的失真当镜像修（IRR 55.7 → 37.8 dB，当时的 11ad EM Rapp；2026-11-12 换成测量的 PA 后示例 06 是 55.67 → 48.35 dB，2026-11-13 回退改成 7.5 dB 后 55.67 → 47.48 dB），DPD 的 ILA 发散后 wifitrx 照样把它写进链里（芯片输出 EVM −9.6 dB）。
  只把 DPD 一步放到 60 GHz 观测上，并且与已有的预失真器在同一观测通路上比过再决定写不写。
- **“这颗 PA 做不了 DPD”之前先扫迭代次数**：wifitrx 的 `calibrate_dpd` 默认迭代 2 次，在软压缩的 Rapp 上靠近饱和时第二次迭代把第一次的成果丢掉（8 dB 回退：1 / 2 / 3 次 −20.7 / −14.1 / +3.6 dB，11ad EM 的 Rapp 上量的，2026-11-12 换 PA 之前）。第一版只跑默认值，把发散归给了 PA。算法有旋钮时，结论要在旋钮的两端都成立才算 PA 的性质。比较候选时要放回同一输出功率：预失真把增益补回来，输出功率会变。
- **`ideal()` 改的是配置，芯片在缓存里**：拓扑 A 的理想链靠 `ifext.chip = "frontend"`（共享前端自己的 1× 链），不是把校准过的 wifitrx 芯片“关掉损伤”。铁律 2 的理想对比还要在同一过采样倍数上比（芯片 4 倍、拓扑 B 2 倍，LPF 群时延的份额不同：−43.0 对 −39.9 dB）。
- **拓扑 A 的 K = 1 @60.48 GHz 行与拓扑 B 的 K = 1 行硬件上看起来一样，差别全在 CFO**：B 的 K = 1 失锁（+13 dB），A 靠 MLO 预补偿（示例 06 −21.04 dB；2026-11-12 换成测量的 PA 之前 −18.2 dB）。

## 文献对不上时的几个"口径"而非"参数"

- **OBO 参考点**：11ad EM 的 CMOS Rapp（p = 0.81）P1dB 在 Psat 以下 9.5 dB；"OBO 8 dB" 相对 Psat 是平均功率在 P1dB 之上 1.5 dB（孤立 EVM −18.1 dB，示例 09 §2），从 P1dB 回退 8 dB 是 −32.9 dB。两种都跑，哪种是原文的意思写进 external-validation。
  拓扑 A / B 的预设自 2026-11-12 起是测量的 PA（Rapp p = 1.286，P1dB 在 Psat 下 4.6 dB）：同样离 Psat 8 dB，平均功率在 P1dB 之下 3.4 dB，孤立 EVM −22.1 dB。“从 Psat 回退 8 dB”原本是和 11ad 形状配套的（Liu 用的就是这一对，示例 00 / 01 不换）；换了形状，同一个回退数字不再是同一个工作点。
  2026-11-13 起预设的回退来自一条规则（`assumed.pa60_operating_rule`：PA 单独刚好 −21 dB），7.5 dB 是这条规则在测量形状上的读数（`derived.pa60_obo_at_evm_limit_db`，测试复算）。换形状要重读这条规则，回退不会自己跟着变：测量形状 7.5 dB（P1dB 之下 2.9 dB），11ad 形状 10.0 dB（P1dB 之下 0.5 dB）。教训：回退数字只有和 PA 形状一起报才有意义，单报“OBO 8 dB”不说明工作点。
  （这里原先写“孤立 EVM −17 dB，相对 P1dB 则是 −26 dB 量级”；示例 09 §2 的读数是上面两个数。）
- **SNR 口径**：每有效子载波 Es/N0 与每样本 SNR 差 10·log10(os·N_FFT/N_active) = 3.59 dB（os = 2，64 点，56 音）。
- **信道**："802.11ad CR 信道"在没有 tap 表时只能用 PDP 代替；选 rms / LOS 比的依据是原文曲线自己给出的可观测事实（16× 不比 8× 差 ⇒ 50 ns 之外能量可忽略；曲线 3 dB 内从 1 到 1e-3 ⇒ 近 AWGN）。

## 工具层

- **PyYAML 把 `73.44e9` 读成字符串**（YAML 1.1 要求有小数点且指数带符号）：spec 表里的浮点一律写成 `73.44e+9`；`spec.py` 的测试会在算术时暴露。
- **numba 与 numpy 内核逐位相同的写法**：两边都是"每个候选 = 一次加法 (metric[prev] + (a·la + b·lb))、严格 `c1 < c0` 选路"，不用 `np.minimum` 以外的归约、不改运算顺序；`MMW60_NO_JIT=1` 走 numpy 内核，`tests/test_phy.py` 比对解码比特。
- **polar_tx 的 vendor_check 会剥掉所有前导 `# ` 行**，而 wifitrx 自己的文件就以 `# Vendored from PA_DPD…` 开头：本库的检查器只剥自己加的两行头（`_strip_header`），并检查 `__init__.py`。
- `tools/example_drift.py` 与 `fingerprint_walk.py` 是 d2d_link 的文件原样（ruff 对它们放开 E501）。
  （2026-11-18 更正：`fingerprint_walk.py` 不再是原样，`commits()` 改了，见下一条。）
- **断言的期望值不能取自被测函数自己的输出**（contains: 空守卫、变异、多径距离）：多径距离的测试原来写成“多径距离 = flat 距离 × 10^(−d/20)，d = 两次调用返回的门限之差”。把距离函数改成无视 `channel` 后，d = 0、两个距离相等，断言照样成立——变异没让它变红。我当时已经把“break-check 变红”写进了提交说明，是在看结果之前写的。改法：期望的移动量从门限文件里读，再另断言多径距离严格更短；同一个变异下变红，还原转绿。教训两条：守卫的期望要有独立来源；变异的结果看到了再写进记录（2026-11-18，`tests/test_ay_link.py`）。
- **指纹守卫的两个盲区，同一天露出来**（contains: 指纹、numbers-move、PR 合并提交、ay 配置）：
  - 指纹只跑 `configs/*.yaml`，当时只有两个 be 配置。ay OFDM 接收机整个改完，指纹与 main 逐位相同；它同样看不见 SC 动没动，“SC 逐位不变（指纹）”这句守卫是空的。补法：ay 两种波形各加一个配置；SC 不变另用 main 的工作树直接比。教训：守卫说“不变”之前，先确认它看得见会变的那一边（变异一次：改 OFDM，指纹必须动）。
  - PR 事件下 CI 检出的是 GitHub 合成的合并提交，第一父提交就是 base；`fingerprint_walk.commits` 按 first-parent 走 base..HEAD 只得到这一个提交，它的消息没有标记，于是报“范围内没有提交带 (numbers-move)”。PR #76 是第一个动了指纹的 PR，之前这条路径没走到过（push 事件一直是对的）。补法：head 是“PR 并入 base”的合并提交时走第二父提交的历史；测试在合成仓库上验，换回旧规则变红。

- **在第二份检出里跑 pytest，测的是装进环境的那一份**（contains: 工作树、快照、editable、filterwarnings；2026-12-22）：`pyproject.toml` 的 `filterwarnings` 写了本包的一个类名，pytest 读配置时就把包 import 了——早于 `tests/conftest.py` 往 `sys.path` 前面插这棵树的 `src`。可编辑安装的 `.pth` 指着 `/home/user/mmw60_trx/src`，于是在草稿工作树里跑的整套测试读的是主检出的源码，一个字不报（那一次唯一的红是 `test_android` 的路径断言，看上去像别的毛病）。同时主检出正在被改，那次“全量结果”因此不能算任何一个提交的。
  现在 `conftest.py` 发现包已经从别处 import 就直接报错，并给出要设的 `PYTHONPATH`。普通脚本（示例、`tools/`）自己先插 `src`，不受影响——只有 pytest 这条路会走错。
- **“这些测试与 JIT 无关”要量，不能按文件名猜**（contains: CI 切分、解码内核、子进程、缓存；2026-12-22，ROADMAP C13）：关 JIT 只改两个解码内核（BCC Viterbi、LDPC min-sum），别处不 import numba。`conftest.py` 给三个内核入口和“另起解释器”（`subprocess.Popen`、multiprocessing 的 spawn）各挂一个计数；fork 出去的子进程靠 O_APPEND 的文件继续计。量出来与直觉不同的：`test_examples.py` 自己一次解码都没有（全在子进程里），`test_guiutil.py` 74 条里只有 15 条解码、但另有 8 条起进程，`test_diag_a3.py` 的解码全在一个模块级 fixture 里。
  三个洞各有一招：① 子进程里的解码数不到 → 起进程的测试一律不算无关；② fixture 里的解码落在测试自己的窗口之外 → 按 fixture 的建立过程记账，用它的测试连坐；③ 前面的文件把结果留在缓存里，后面的文件一次解码都不用做 → CI 把清单里的文件放在**单独的进程**里跑（`--kernel-free-only`），那里没有别人算过东西。清单按文件不按条：一条测试看上去没解码，可能只是同文件的前一条替它算了。
  守卫双向验过：清单里放进解码的 / 起进程的 / 靠解码 fixture 的测试各自变红并说出原因，三个内核的计数各去掉一个都红（第一版用的那条用例 JIT 开着走 numba，去掉 numpy 的计数照样绿——用例要按内核各挑一条），CI 的两步各改一处都红，还原后绿。
- **`per_sweep` 的“never”有两种，印出来一样**（contains: 粗扫、零错即停、续跑、交点；2026-12-22）：一种是真扫到网格尽头也没到目标；另一种是粗扫在某一点 200 包零错就停，续跑到 3000 包后那一点回到目标之上，夹不住，而网格后面还有点没扫。真实 PER 1.1 % 时 200 包零错的概率约 11 %，不稀罕。后一种的记号：交点是 never，区间却有数且两端相等（示例 05 的 `never [28.51, 28.51]`）或落在网格中段（示例 17 的 `never [23.39, 24.58]`）。两处重跑的结果不同：示例 05 那一条接着扫到网格尽头 34.5 dB 仍没有交点（现在印 `never [28.51, 34.50]`——是真的 never，只是以前停早了）；示例 17 那一条有交点。
  2026-12-22 起续跑后末点仍在目标之上、又夹不住，就沿网格接着扫（`sweep_on=True`，默认）。ay 的门限工具自己用换种子重扫来应对同一件事，所以它传 `sweep_on=False`，读数不变。普查：各示例期望输出里打印了逐点 PER 的 never 都停在各自网格的最后一点（示例 00 / 05 / 12 / 13 / 14：16 / 3 / 13 / 2 / 2 条），受影响的只有不印逐点的两处——示例 05 上限复核一节与示例 17。
  **不是这个毛病的**：门限表里唯一没有交点的 11be 20 MHz MCS12，修好的扫描照样读 never（它是理想链自身的底板，C6）。

## 发版（0.3.0，2026-11-20；`tools/release_check.py`、`.github/workflows/release.yml`、`tests/test_release.py`）

发版是在 `main` 上手动触发 `release` 工作流（Actions → release → Run workflow，填版本号）。它是**唯一有写权限的工作流，且只有最后一个作业有**；前面每一步都过了才打 tag、建 Release 页面：
`check`（下面那张清单）→ `package`（`python -m build`，wheel 装进干净环境、在仓库之外跑自检）与 `apk`（原样调用 Android 工作流：构建、读包内容、模拟器上两条设备测试）→ `publish`（`gh release create`，附 wheel、sdist、APK）。
改这个工作流或检查脚本的 PR 上，除了发布那一步之外全部照跑一遍当演练。

**一个版本在这棵树里说了几处**（`release_check.py check <版本>` 逐条核，`tests/test_release.py` 每条各破坏一次）：

- `pyproject.toml`、`mmw60.__version__`、APK 的 `versionName`；
- `CHANGELOG.md` 的最新版本标题就是它，且“未发布”下面是空的（不然那几条会不声不响地跟着发出去）；
- 随包基线四份文件的出处版本（页面上每份结果显示的那个）——发版前要 `tools/gui_baseline.py build` 重算；
- **每个示例期望输出的第 2 行**（contains: 版本串、示例第 2 行）：示例把版本号印在第 2 行。只改版本号，基线守卫（示例 10 / 15 的打印函数在基线上重放、与期望输出逐行比）就红。0.2.0 和 0.3.0 都是只改这一行、不全部重跑，再抽几个完整重跑核对；
- tag `v<版本>` 还不存在。

**做 0.3.0 时踩到的**：

- **重算基线要在一个停住的工作树里**（contains: 基线、提交号、worktree）：基线在每个任务结束时记当时的 HEAD。在发版分支上边算边提交，记下的就是分支上的提交，压缩合并之后那个提交不在 `main` 上。在 `git worktree add --detach <目录> <main 上的提交>` 里改版本号、重算，再把四份文件拷回来。
- **Android 工作流按路径触发，漏掉了真正的发版提交**（contains: 路径过滤、手动触发）：改版本号的提交动了 `android/` 所以跑了，带着重算后基线的那个提交没动 `android/`、没触发，而 APK 里装的正是那份新基线。当时手动补触发了一次；现在发版工作流自己调 Android 工作流，不靠路径。
- **这个环境的会话推不了 tag**（HTTP 403，只能推分支），手头的 GitHub 工具也没有建 tag / Release 的；0.3.0 合并后 tag 没打上，这才有了发版工作流。tag 由仓库自己的令牌在工作流里打。
- tag 指向的是工作流运行的那个 `main` 提交，不一定是“Release x.y.z”那个合并提交：0.3.0 的 tag 落在加了发版工作流之后的提交上，两者之间只差工作流、检查脚本、测试和文档。

- **演练不问“只有发版那天才成立”的事**（2026-11-21）：改发版工作流的 PR 会跑演练（`release_check.py check --dry-run`）。第一版演练只放过“tag 已存在”，没放过“未发布不为空”——而两次发版之间，每个合并的改动都写在“未发布”下面，于是 0.3.0 之后第一个碰工作流的 PR（#88）在自己的 CHANGELOG 条目上演练失败，后面的打包与 APK 两个作业跟着不跑。第一次演练（#87）恰好是在“未发布”清空的那一刻做的，所以没露出来。现在演练两样都不问；真发版照旧都问。测试用的“可发版的树”也改成把当下的“未发布”挪开再查，免得测试随仓库处在哪个阶段而红绿。
