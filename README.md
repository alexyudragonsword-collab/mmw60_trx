# mmw60_trx

60 GHz（57–71 GHz 免许可段）WiFi 收发机行为级仿真框架。两种拓扑在同一个引擎里同台：

- **A = IF 延伸**：WiFi 7 芯片原样，5–7 GHz 射频输出当实 IF，一级固定 LO（×3 / ×4 / ×9）60 GHz 上下变频 + 镜像滤波 + PA / LNA；波形是芯片自己的，或只改数字基带升频（芯片信道以内）。（已建：示例 06、11）
- **B = IMMW upclocking**（Liu 等，"Wi-Fi 8: Embracing the Millimeter-Wave Era"，IEEE Comm. Mag. 2025-03）：PHY / MAC 不动，时钟 ×K，带宽和子载波间距同乘，宽带零中频 60 GHz transceiver。（里程碑 0 已建）

引擎是 vendored 的 [`wifi_trx_cal`](https://github.com/alexyudragonsword-collab/wifi_trx_cal)（`src/mmw60/vendor/wifitrx/`，按完整 SHA pin，整包 verbatim）；本库加的是 upclocking 层、VHT 数据域编解码（PER）、Rapp PA、L-STF 粗 CFO 估计、1 极 1 零相噪、信道与接收机组合。

## 安装与运行

```bash
pip install -e ".[test,jit]"          # numba 可选；MMW60_NO_JIT=1 走纯 numpy，结果逐位相同
pytest -q -m "not slow"               # 约 5 分钟
python examples/00_liu2025_per_vs_snr.py --quick     # 冒烟；去掉 --quick 全量约 100 分钟（4 核），加 --cache DIR 可分段跑完
python tools/external_check.py        # 与 Liu 2025 刊出版 Fig. 3 的读图值对表（有损伤 / ideal 两组）
python examples/12_liu2025_channel_sensitivity.py   # 原文 MCS4 平台：信道 K 因子扫描、逐项关 PA / 相噪（约 12 分钟）
python examples/13_liu2025_pa_share.py   # 原文平台用它自己的 ideal 曲线反推损伤份额，对本库字面工作点（约 17 分钟）
python examples/14_liu2025_ideal_receiver_candidates.py   # 原文 ideal 16-QAM 门槛：信道 / 接收机候选逐项量，再看组合（4 核约 63 分钟，--cache 可分段）
python examples/15_ay_on_the_shared_front_end.py   # 802.11ay 两种波形在共享前端上：PAPR、单开各项、底板与合规上限、同 PA 上 SC 对 OFDM 的回退与速率、校准链与逐项残差、速率 × 距离、多径（约 4.5 分钟）
python examples/16_ay_sc_cfo_residual.py   # ay 单载波接收机的载波频偏估计残差按 SNR：估计器本身（白噪声）、加预设的 LO 相噪、整条校准链三行进条目 derived.ay_sc_cfo_residual_hz，旁列一阶公式与 CRB；另列不影响它的与没校准时影响它的各项（4 核机器上串行约 30 分钟；mmw60_trx#97，jcas60 发来）
python examples/17_decoder_cap_on_calibrated_chains.py --jobs 4   # 同台表里校准链上的解码器上限用 PER 复核：11be 九行在表的前端、表的校准上各扫上限 MCS 与高一档，折回“等效底板”再判；旁列逐符号误差的尾巴与关 LO 相噪的对照（4 核约 85 分钟，`--cache DIR` 可分段；`--lo-off --rows ...` 是关相噪的诊断）
python examples/18_decoder_cap_coverage.py --jobs 4   # 示例 17 没扫到的各处补上：11ac 的十行（A）、802.11ay 两行（B：先发无噪声的编码包，再扫；带 SC 块内误差分布）、11be 行在预设信道上（C）、未校准的一列（D / E / F）；`--part B` 只跑一部分，`--cache DIR` 可分段，全量是几个小时
python tools/vendor_check.py --strict --siblings wifi_trx_cal=/path/to/wifi_trx_cal
```

每个示例第一行打印引擎名：这是线性化的时域基带引擎，杂散 / 互调结论不能背书。

## 里程碑 0：对外校验（示例 00 / 01）

按 Liu 2025 Table II 配置拓扑 B：VHT 20 MHz × K、MCS 0 / 1 / 4、4096 B、73.44 GHz、40 ppm、相噪 −93 dBc/Hz（1 MHz / 100 MHz）、modified Rapp OBO 8 dB，K = 4 / 8 / 16 的 PER–SNR 曲线。
结果、与原文 Fig. 3（刊出版；arXiv v1 的 Fig. 4）的逐条差值、以及原文没说而本库自己定的每一个假设（`grep "source: assumed" src/mmw60/data/spec/survey.yaml`；外部的数在 vendored 的共享库 spec_sources，`src/mmw60/vendor/spec_sources/data/`）见 `cairn/external-validation.md` 与 `examples/expected/`。

示例 01 回答原文没问的问题：把 L-LTF 的整数子载波模糊解开后，K = 4 能不能活。

## 里程碑 1-B：拓扑 B 的 60 GHz 零中频前端（示例 02 / 03）

`frontend.model: zero_if_chain` 把 wifitrx 的 `TxChain`/`RxChain` 跑在 `fs_eff` 上——转换器位数按 ENOB(fs_eff)、IQ 失配按绝对 ps、PA 回退由模拟 VGA 调到位——这正是"WiFi 7 芯片的零中频架构时钟 ×K"。
示例 02 是 "基准带宽 × K" 网格（11ac 20–160、11be 20–320 MHz × K 4–32）：每格解析底板与时域 EVM 交叉核对、能/不能 + 原因、MCS 上限、DPD pJ/bit；
示例 03 把 wifitrx 的校准序列在每个 K 上逐步真跑。结论见 `cairn/topology-b.md`。

## PA 的电记忆与 DPD 抽头间隔（示例 07）

预设的 60 GHz PA 没有记忆。示例 07 把一颗带电记忆的参考 PA（wifitrx / PA_DPD 的 `ReferencePA`，假设）放进拓扑 B 的链路，在 K = 4 / 8 / 32 上真跑 wifitrx 的校准序列，回答两个问题：
PA 的记忆是随信号缩放还是按秒固定，代价差多少；DPD 基函数的抽头间隔该取多少（在链路上量，不直接取 fs_eff / fir_fs）。每一行都落在预设的输出回退上。

```bash
python examples/07_pa_memory_dpd.py                       # 全量约 5 分钟（默认最多 4 个进程，--jobs 可改）；--quick 冒烟
```

结论见 `cairn/topology-b.md` §3b：代价按回退读。达到同样的 DPD 后 EVM，记忆按秒固定（12.5 ns）的 PA 要多退 0.2–2.3 dB；预设回退（从 Psat 7.5 dB）正好在 DPD 的崖口，在这一个点上读到的 EVM 差（最多 6 dB）不是代价。

## 前端的三个面：接收前端、收发隔离、天线增益（示例 08）

链路预算和雷达（fmcw_radar，mmw60_trx#14）要从共享的 `Frontend60` 读三样东西：60 GHz 接收前端在最高增益档的增益 / NF / 输入压缩点（`fe.rx_front`；压缩点分带内 `p1db_inband_dbm` 与带外 `p1db_oob_dbm` 两个量）、收发隔离（`fe.tx_rx_isolation_db`、`fe.leakage_budget()`）、发 / 收天线增益（两个字段）。
预设带三个面里的两个（2026-11-18 起，ROADMAP C9）：接收前端是一颗 60 GHz 通信收发机的数（增益 27 dB、NF 6.1 dB、IIP3 −20 dBm，`config.surveyed_rx_front`，`assumed.preset_rx_front`），天线是同一颗收发机的封装内天线 2 dBi（收发同一副；阵列上是每个单元的增益；`config.surveyed_antenna_gain_dbi`，`assumed.preset_antenna`）；隔离未指定。`config.surveyed_frontend(cfg)` 再加上隔离（20 dB）。`config.unspecified_antenna(cfg)` 换回 2026-11-18 之前预设的 0 dBi“未指定”天线，作灵敏度行。`config.wifi7_rx_ladder(cfg)` 换回 2026-11-18 之前预设用的 wifitrx 的 WiFi 7 梯子（NF 3.5 dB，`fe.rx_front.sourced` 为 False，不是 60 GHz 前端的数），作灵敏度行；同台表里 6 GHz 的 K = 1 行单独仿真时仍是它。

```bash
python examples/08_frontend_faces.py                      # 全量约 15 秒；--quick 冒烟
```

**出处**：基准档的接收机与天线取同一颗 60 GHz 通信收发机，读过论文原文；隔离取自一篇论文的摘要。另有三条只读到搜索摘要，示例里逐行标着 `[survey, unverified]`，只作灵敏度档。结论见 `cairn/topology-b.md` §5：接收 NF 动的是灵敏度（1 dB 对 1 dB）和校准表，不动 SNR 轴上的链路 EVM；隔离 20 dB 时发射泄漏比通信接收前端的**带内**压缩点高 16.2 dB（全双工的读法；时分双工链路看不到）。雷达的泄漏碰到的是带外压缩点，通信文献没有给，这一格是“未指定”。

## 60 GHz PA：预设用测量的 PA 与按 EVM 限值定的工作点（示例 09）

拓扑 A / B 的预设（`zero_if_60ghz` 及建在它上面的）从 2026-11-12 起用一颗读过原文的 60 GHz CMOS PA：Psat 14.6 dBm、增益 23.2 dB、P1dB 10.0 dBm、峰值 PAE 16.3 %，Rapp 的平滑度由它的 Psat − P1dB（4.6 dB）算出。AM/PM 仍是 11ad 的（三篇原文都没给）。Liu 的预设 `liu2025_table2`（示例 00 / 01）不变。`config.tgad_em_pa(cfg)` 把换之前的 PA（11ad 评估方法学的形状，假设的 Psat 15 dBm、增益 20 dB，Liu 的回退 8 dB）放回去。

换的理由在示例 09：旧 PA 的 Psat 在测量范围里，形状不在（P1dB 在 Psat 下 9.5 dB，测量中位 3.3 dB），回退 8 dB 时已在 P1dB 之上。

回退从 2026-11-13 起是从 Psat 7.5 dB（平均输出 7.1 dBm，P1dB 之下 2.9 dB），规则是 `assumed.pa60_operating_rule`：PA 单独在 OFDM 包络上 EVM 刚好到 −21 dB 的那个回退。−21 dB 是 802.11ad 16-QAM 的发射 EVM 限值；读过原文的 60 GHz 收发机就是按“碰到这条线时的平均输出”给 Pout 的（`pa60.wu_isscc2015`）。只看 PA 单独，是为了让同台表各行共用一个前端实例（铁律 2）。同一条规则放在 11ad 那颗 PA 上要 10.0 dB，Liu 的 8 dB 在那颗上已经过了限值。示例 03 / 08 的校准也跑在这个工作点上（`run_cal_at(obo_db=…)`），不再跑在 wifitrx 的默认驱动上。

```bash
python examples/09_pa_against_the_literature.py           # 全量约 2 分钟；--quick 冒烟
```

结论见 `cairn/comparison-table.md` §8：换 PA 让同台表里 K ≤ 4 与拓扑 A 的行升一档 MCS（2026-11-15 门限加逼近之前拓扑 A 升两档），K ≥ 8 的行不动（受 IQ 镜像限）。回退从 8 dB 改成 7.5 dB 后 PA 项从 −22.1 变成 −21.1 dB：合规上限下 11be 80 MHz × 4 从 MCS3 降到 MCS2，解码器上限下 K = 1 @6 GHz 从 MCS6 降到 MCS5，其余行的上限不动；校准后的列只有 2.56 GHz 一行降一档（合规 MCS3 → 2、解码器 MCS6 → 5）。7.5 dB 正好在 wifitrx DPD 的崖口：K = 8 上 DPD 拿回 0.0 dB，8 dB 上拿回 2.0 dB（ROADMAP C8、C10）。

## 里程碑 1 · A1：拓扑 A，IF 延伸（示例 06）

芯片是 wifitrx 自己的收发机（K = 1），按它自己的配方随机化损伤并跑完 14 步校准；60 GHz 级（间级电平、IF 带通、固定 LO 混频、共享前端的 PA）显式插在它的 RF 输出之后（`src/mmw60/ifext.py`）。
CFO 靠多链路的 sub-7 估计乘频率比预补偿（`impairments/cfo.py::MloCfo`）。示例 06 出八张表：频率规划、逐步校准（芯片耦合器 / 60 GHz 观测回环）、有无观测回环的 DPD、MCS 上限随 LO 相噪、级联回退、CFO、假设的灵敏度、PER 复核。

```bash
python examples/06_topology_a_if_extender.py --jobs 4     # 全量约 4 分钟；--quick 冒烟
```

只改数字基带的升频（A × be_upclocked，示例 11）：芯片的模拟与校准不动，数字跑基准 PHY、时钟 ×K，K × 基准带宽要落在芯片的信道上（≤ 320 MHz）。上限不变（PA 限），换来的是 K ≥ 8 时芯片自己的 L-STF 接住 60 GHz 的 CFO，不靠 MLO（K = 4 余量 3 %，低 SNR 下按包丢）。

```bash
python examples/11_topology_a_digital_upclock.py           # 全量约 17 分钟（多半是 §2b 的失锁统计）；--quick 冒烟
```

结论见 `cairn/topology-a.md`（§7b 是只改数字基带的升频）。

## 里程碑 1 · A3：同台表（示例 04、`tools/budget_report.py`）

`mmw60.compare` 把每种方案（拓扑 × 波形，8 格全部点名；不成立的写明理由）放在**同一个** `Frontend60` 实例上：K = 1 的 WiFi 7 链、拓扑 B 的 K = 1 … 32、拓扑 A，
以及拓扑 B 上的两种 802.11ay 波形（示例 04 §1b：时域底板，原始链与真跑过校准的链各一列，合规上限与 be 行同一条余量规则），
be 行也在真跑过校准的链上读一次时域（§1b 下半；示例 03 IRR 查表的读法留作对照列）——同口径下单天线的 ay 对 be 最好的一行（11be 80 MHz × 32 MCS3）是打平的（`cairn/ay.md` 开头），
每行 MCS 上限、吞吐、b/s/Hz、EIRP 余量、pJ/bit（`mmw60.power`，Halo 示例 41 口径，读比值）；解析底板 / 时域 EVM / wifitrx `EvmBudget` 三方对账；
LO 三种剖面（11ad pole-zero、WiFi 7 频综、pllsim 6.048 GHz ×10 剖面，带倍频器底噪的四档）并排；`--sensitivity` 列出哪些系数和假设改写结论。

```bash
python examples/04_comparison_table.py                       # 约 1.5 分钟（4 核）；写 examples/output/04_comparison_table.md
python tools/budget_report.py --base 11be:80e6 --k 4,8,16,32 --sensitivity -o table.md --json table.json
```

结论见 `cairn/comparison-table.md`。

## 解码器上限（示例 02 的 dec 列、示例 04 §4b）

网格和同台表里的“MCS 上限”有两个口径并排：**合规口径**（EVM 底板比规范的 TX EVM 要求低 3 dB——发射机过不过认证）和**解码器口径**
（底板当一层噪声，对着本库接收机实测的 ideal 门限 `data/spec/per_thresholds.yaml`——链路带不带得动）。后者高 1–3 档，示例 05 逐格用 PER 复核。未校准的解码器上限从解析底板与该格时域 EVM 中较差的一个起算。
校准后的解码器上限同台表里有两列：查表的（解析和里的 IQ 项换成示例 03 实测的 IRR），和 2026-12-10 起从实跑底板起算的（校准过的链上 12 个包的时域 EVM，加上 GI 之外的 ISI；示例 04 §4b 竖线右侧）。实跑的那列上 11be 各行是 MCS6（2.56 GHz 压在线上，MCS5–6），比查表高一档的有五行（`cairn/comparison-table.md` §2b-1）。**这一列 2026-12-22 用 PER 复核过（示例 17，§2b-2）：九行里四行站得住、一行压线、四行站不住**——拓扑 A × 4 与零中频 K = 8 / 16 / 32 按 PER 折回的等效底板是 MCS5（在 MCS6 的线外 0.16–0.81 dB）。MCS6 九行都解得出来，没守住的是 3 dB 余量；原因是 LO 相噪留下的误差在符号之间起伏、K 越大起伏越大，EVM 均值看不到。表里那一列的读法没有换（仍从 EVM 均值起算，仍印 MCS6），旁边三列 `PER` / `line` / `verdict` 标出复核的档位、离线多少与判定（存在本地表 `derived.decoder_cap_per_check`，只标扫过的九行；那一列的速率与 pJ/bit 仍按 MCS6）。
改了接收机要重量门限：`python tools/measure_thresholds.py --jobs 4 --cache DIR`（4 核约 2.3 小时；夹住 1e-2 的两点续跑到 60 个错包，每个门限的 95 % 区间写进文件的 `ci_db`；`--cache` 让被停掉的一次接着跑），`--check` 只比对不写。

## 接收机两档与 PER 的置信区间（C1–C3）

`RxConfig` 有两档接收机。里程碑 0 的一档（逐符号导频 CPE、固定 3 音平滑）留给 `liu2025_table2` 预设，对外校验和数值指纹都钉在它上面。
`zero_if_60ghz` 预设用改进的一档（`config.improved_rx`）：导频公共相位跨符号 MMSE 合并（`cpe_window_symbols`），信道估计平滑跨度逐包按估计自己的音间自相关选（`ce_smooth_auto`），实现在 `rx/tracking.py`。
`per_sweep(refine_errors=…)` 把夹住 PER 1e-2 的两个点续跑到指定错包数，`snr_at_per_ci` 给 bootstrap 95 % 区间；`tools/external_check.py` 的判决有三态（within / OUTSIDE / 这个精度下分不出）。

## 里程碑 1 · A2：11be 编码 PER（示例 05）

11be 的每个带宽现在都带 EHT 数据域（`phy/ldpc.py` 的 12 个 802.11 LDPC 码 + `phy/eht.py` 的 PPDU 编码流程、音映射、段解析、到 4096-QAM 的 LLR），
`LinkSim` 对 11be 基准解出 PER 而不只是 EVM。示例 05 跑 80 MHz × 4 / 8、MCS 0 / 4 / 7 的 PER–SNR（ideal / impaired / no-PA），并对照示例 04 的解析 MCS 上限。
接收机多了一步 DC 去除（`RxConfig.dc_removal`，在突发前的静默段上量）：没有它，−25 dBc 的 RX DC 在低 SNR 下把 L-STF 的 CFO 估计偏掉一个子载波。

```bash
python examples/05_11be_ldpc_per.py --jobs 4      # 全量约 5 分钟（4 核）；--quick 冒烟
```

## 里程碑 2：阵列层（示例 10）

每端 N 个单元，每个都是共享的 `Frontend60`（同一颗 PA、同一个接收面），几何与阵列因子来自 vendored 的 array_tx（`arraytx` @ `286609e`，只拷几何与波束两个文件），移相器量化、训练码本、EIRP 与接收阵列增益在本库（`frontend/array60.py`、`arraylink.py`）。
示例 10：阵列的增益 / 扫描损失 / 量化损失；EIRP 上限下的逐单元工作点（N = 64 时每单元退到 3.9 dBm，PA 更线性，解码器上限升一档）；数据链路能承受的最大路径损耗；MLO 触发的扇区扫描训练所需的 SNR、TX 扫与 RX 扫的预算和扫描时长；移相器斜视；阵列各行的 pJ/bit（N 颗 PA + 每单元一个移相器）；TX 扫要重复几次训练场才够到 MCS0 的边。
结论在 `cairn/array-layer.md`：N ≥ 16 时“对端单个单元接收”的 TX 扫用一段训练场到不了 MCS0 的边，上限 MCS 的范围内训练都够；把训练场重复 R 次（非相干累加）补上，N = 16 要 4–16 次（TX 扫 0.26–1.7 ms），N = 64 要 64–256 次（16–111 ms）。阵列买的是距离不是速率：B 11be 80 MHz × 4 的 pJ/bit 在 N = 16 / 64 是单元件的 ×4.9 / ×11.9。结论以路径损耗为准；换成距离时加了 15 dB/km 的氧吸收估算（没有原文），N ≥ 16 的距离对它很敏感。

```bash
python examples/10_array_link_and_training.py    # 全量约 10 分钟（多半是 §4b / §4c 的重复次数搜索；§3d、§4d 是 802.11ay 两种波形的阵列预算与扇区扫描）；--quick 冒烟
```

## 图形界面：结果浏览器（`mmw60-gui`）

```bash
pip install -e .
mmw60-gui            # 本机 127.0.0.1 上起一个页面：有 Chromium 系浏览器就开应用窗口（关窗即停），否则开标签页
mmw60-gui --no-window --port 8765     # 只起服务，自己用浏览器开
```

它是**算好的结果的浏览器**，不是实时工作台：一打开就是同台表（随包带着预设那套完整规模的结果，不用现算），点一行看 EVM 分项、校准每一步、功耗分块和可复现卡；
另有系统框图、校准、阵列、SC 对 OFDM、运行台、出处几屏。改表单（共享的 18 个旋钮）**不清数**，只把读了那个旋钮的结果标过期——细到同台表的列；
重算是后台任务（校准约 40 s、同台表 1–2 分钟、SC 对 OFDM 4–9 分钟、阵列 10–27 分钟，4 核），算完的结果落在 `MMW60_HOME`（默认用户缓存目录下的 `mmw60/`）。
页面只画不算：每个数都来自 `mmw60.guiutil`，页面里不写任何结果数字。两份解码门限（几小时的 PER 曲线）不能在界面里重算，过期时页面给出重量的命令。
同台表可以先只算解析列看个大概（约 24 s）：它只换解析列，时域列和 ay 两行留在上一份完整结果上、标着过期，不会消失。
手机上是同一个页面：`android/` 是 Chaquopy + WebView 的外壳（`android/README.md`），CI 构建 APK 并在模拟器上跑自检；真机还没跑过（`ROADMAP.md` F）。
`python -m mmw60.appbridge` 在任何机器上回答“这台机器算出来的数与随包的那套一样吗”；页面的运行台上有同一个自检的入口，顺带量出这台机器重算解析列用了多久（界面上的预计时长是 4 核桌面量的，旁边会写这台机器自己跑过的时间）。
页面有中英两种语言；引擎带着数字拼出来的句子（功耗分块的注、校准一步的明细）只有英文，原样显示并标出来。

同一批数据命令行也能直接取（页面读的就是这些字典）：

```bash
python tools/gui_report.py table --no-time-domain --json table.json   # 同台表的解析列（约 24 s）
python tools/gui_report.py table --row "be_upclocked 11ac 20M K=32 @60.48 GHz" --no-time-domain
python tools/gui_report.py calibration --json cal.json                # 校准序列真跑六列（约 40 s）
python tools/gui_report.py system                                     # 系统框图的事实
python tools/gui_report.py form --set frontend.pa.obo_db=9.5          # 22 个旋钮、出处标签、谁读谁
python tools/gui_report.py freshness --set rx.cpe_window_symbols=33   # 这样改之后哪些结果过期
python tools/gui_baseline.py check                                    # 随包的那套结果还和代码对得上吗
```

`--set 旋钮=值` 是表单：共享旋钮里与预设不同的取值，对同台表的每一行同时生效。每类结果声明自己读哪些旋钮，表单一改就知道哪些存下来的数还能信；
这张依赖表由测试用运行时追踪守着。改过的数出处标签变 assumed。阵列页与 SC 对 OFDM 页的数据是 `guiutil.array_report` / `ay_report`（就是示例 10 / 15 的数）。细节在 `cairn/gui.md`。

## 读什么

- `AGENTS.md`：规则与七条铁律（每条有测试守着）。
- `ROADMAP.md`：只写没做的。
- 发版：在 `main` 上手动触发 `release` 工作流（`cairn/engineering-pitfalls.md` §发版）；`python tools/release_check.py check <版本>` 先在本地看这棵树能不能按那个版本发。
- `cairn/LOG.md`：每轮的数字原值与被推翻的判断。
- `cairn/upclocking.md`：K 的建模方式与 5.88 MHz / 4.7 门槛的推导。
- `cairn/topology-a.md`、`cairn/topology-b.md`、`cairn/comparison-table.md`：两条拓扑各自的结论与同台表。
- `cairn/gui.md`：图形界面的形态、计算层的数据接口、依赖表怎么守、结果放哪、宿主与队列、页面的规矩、手机外壳。
- `src/mmw60/vendor/spec_sources/data/*.yaml`：每一个规范 / 文献数字的出处与标签（共享库 spec_sources，按完整 SHA vendor）；`src/mmw60/data/spec/survey.yaml`：本库自己的假设与产出。

## CI

lint、测试（jit / no-jit）、页面测试（真 Chromium 对真宿主；没有浏览器在这里算失败，不算跳过）、示例冒烟、vendor 漂移（wifitrx 与 spec_sources 两个 pin；spec_sources 是公开库，wifi_trx_cal 是 private，需要 `SIBLING_READ_TOKEN` secret，否则该作业按设计是红的）、数值指纹（base vs head，`(numbers-move)` 标记是逃生口）。

MIT License。
