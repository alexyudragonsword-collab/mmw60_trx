# 变更记录 / Changelog

按里程碑记录。每条写**做了什么**和**为什么**；数字原值在 `cairn/LOG.md`。

## 未发布

### 重新 pin wifitrx 到 `fc4cefb`（0.7.54，mmw60_trx#103）（2026-12-23）—— 带 DPD 的校准读数动；指纹逐位相同
- vendored wifitrx 换成 `fc4cefb`（0.7.51–0.7.54）：107 个文件换头，其中 8 个文件体有改动。与本库有关的是 0.7.53：校准序列的 `dpd` 步在自己的突发上训练（至少 6528 个奈奎斯特样点，不够就多发符号），不再用调用方给的那几个符号。`vendor_check --strict` 118 个文件全 verbatim。
- **动的只有“带 DPD 的校准”**。示例 03 六列的 DPD 步训练在 82 / 21 / 11 / 8 / 82 / 8 个符号上（采集仍是 8 个）：K = 1 一列 dpd −24.39 → −21.97、最终回环 −21.37 → −23.32 dB；640 MHz 一列 dpd −22.4 → −22.8、最终 −21.86 → −21.49 dB；K = 4 / 8 两列 dpd 读数动 0.2 / 0.1 dB、最终读数在一位小数上不动；K = 16 与 2.56 GHz 两列的 8 个符号本来就够 6528 个样点。拓扑 A 的芯片校准采 4 个符号，DPD 步在 20 / 40 / 80 MHz 上训练 24 / 12 / 6 个符号（160 / 320 MHz 逐位不变）：同台表三条拓扑 A 行的实跑底板 −19.95 → −20.10、−20.03 → −20.04、−20.20 → −20.21 dB，档位不变。不带 DPD 的校准、ay 的校准、指纹的 122 个值逐位相同。
- **采集长度的旧结论改写**（`cairn/topology-b.md` §3，带日期的更正）：“640 MHz 列的 DPD 由采集长度决定”（2026-10）与“采集长度不决定 DPD 步写不写入”（2026-11-14）说的都是 DPD 步在采集上训练的时候；现在训练突发与采集无关，24 组训练数据里 K = 1 写入 17 / 18 组、K = 32 写入 14 / 13 组（之前 5 / 6 与 1 / 5 组）。
- **示例 06 有一格反过来了**（`cairn/topology-a.md` §2，带日期的更正）：整套序列搬到 60 GHz 观测回环上，60 GHz PA 输出的 TX EVM −22.24 → −24.73 dB，现在比在芯片耦合器上校的（−23.00）好 1.73 dB，之前差 0.83 dB。这一格的正负号前后变过三次，不再当结论引用；“整套序列不要照搬到观测回环上”只靠芯片自己的输出被校坏（−42.46 → −14.19 dB）。§3 有无观测回环的 DPD 一表随芯片校准动，收敛的各格 ≤ 0.21 dB（60 GHz 观测回环的 DPD 在回退 8 dB 上值 +1.62 dB，之前 +1.63），结论不变；`train_dpd_mmw` 自己的 8 个符号本来就够长，它调的 `calibrate_dpd` 没有变。级联一表里芯片残差 −32.5 → −35.9 dB（芯片回退 9.1 dB 一行）。
- **示例 09**：K = 8、回退 8 dB 上 DPD 拿回的少了（11ad 形状 1.3 → 0.0 dB，测量形状 2.2 → 1.8 dB；训练从 8 个符号变 11 个）。
- **PER 存档**（`derived.decoder_cap_per_check`）按示例 17 / 18 在新 pin 上的全量重跑改写：只动拓扑 A 三行的 15 个数（离线 +0.22 → +0.23、+2.16 → +2.55、+1.80 → +1.76 dB），18 条判定都不变；`derived.ay_decoder_cap_per_check` 逐位不变。
- **`CalRun.dpd_train_symbols` / `dpd_train_peak_db`**：一次校准的 DPD 步训练了几个符号、训练突发的峰均比，从 wifitrx 的 `estimated` 里读。示例 03 每列多印一行 `capture:`，采集长度灵敏度一节多一列 `dpd on`、多一行“采 32 个符号、不开 DPD”。校准页多一列“DPD 训练符号数”和一句说明（下限 6528 来自报告字段 `dpd_min_train_samples`，页面里不写数）。
- 期望输出换了 8 份（03、04、06、09、10、11、17、18）；07、08、15、16 全量重跑逐字相同。00、01、02、05、12、13、14 运行时不导入任何改动过的 wifitrx 模块（`--quick` 下查 `sys.modules`），没有重跑。随包基线四份重建。
- 新发现的记在 ROADMAP A2 末条：640 MHz 列 seed 0 上，采 8 个符号时 DPD 步写入的预失真器在评分波形上比不加还差 0.4 dB（−21.5 对 −21.9），采 32 个符号时好 2.5 dB，两次训练一样长；原因没拆。

## 0.4.0 —— 校准链上的解码器上限：实跑的底板、PER 复核与旁标；ay 的 L-CEF 与频偏残差；界面跟上（2026-12-23）

**这一版是什么**：0.3.0 之后的一个月。① 同台表的校准后一列从查表变成实跑：be 行在校准过的链上读时域、读 12 个包的均值，解码器上限从这个底板起算（这两条数动过，`(numbers-move)`）。② 那一列用编码包的 PER 复核（示例 17、18），结果存成旁标放在表和页面上，读法本身不换：11be 九行里四行没守住 3 dB 余量、一行压线；11ac 九行都站得住；ay 两行都要降档；**在表自己的预设信道上 11be 九行都站不住**（没有进旁标，ROADMAP A3）。③ 802.11ay：标准的 L-CEF 做成能单独拷走的模块，SC 接收机的频偏残差（示例 16）。④ 界面零碎一轮，页面画出实跑读数与旁标。⑤ 重新 pin wifitrx（0.7.50）与 spec_sources（`0189ee4`）；CI 的测试作业上限 60 分钟，关 JIT 的一项少跑与它无关的。

### 发版本身（2026-12-23，用户定“都做”）—— 数字不动，指纹逐位相同
- 版本号 0.4.0（`pyproject.toml`、`mmw60.__version__`、APK 的 `versionName`；`versionCode` 400）。
- 随包基线按 0.4.0 在停在 `d62425d` 的工作树里重算（四个任务并排 656 s），页面上每份结果的出处写 0.4.0 与 `d62425d`。四份报告与重算前逐项相同，只差阵列与 SC 对 OFDM 两份报告头里的版本串。
- 示例的期望输出只改了第 2 行的版本串（19 个文件各一行），没有全部重跑；抽了示例 04、08、13 按完整规模重跑核对（见 `cairn/LOG.md` 同日一条），示例 03 / 04 / 10 / 15 另由基线守卫覆盖。
- 发版时 wifitrx 仍 pin 在 0.7.50：wifi_trx_cal 0.7.54 会动带 DPD 的校准读数（mmw60_trx#103），重新 pin 排在这一版之后。

### 示例 18：PER 复核补到示例 17 没看的各处；11ac 九行与 ay 两行带上旁标（2026-12-22，ROADMAP A3）—— 已有的数不动，指纹逐位相同
- **为什么**：示例 17 只扫了 11be 九行的校准链、flat 信道。同一条规则给的上限还用在 11ac 的行、ay 两行、未校准的一列上，信道也只有一项解析的尾巴，都没有用编码包验过。
- **新增**：`examples/18_decoder_cap_coverage.py`（六部分，`--part` 分开跑，`--cache` 可续，4 核全量约 4.5 小时；`--quick --all-rows` 把每一行走一遍，464 s）；`capcheck` 的 `build(..., standard, chain, above)`、`build_channel`、`build_ay`、`accepted(几份报告)`、`accepted_ay`、`sc_block_profile`；`compare.ay_per_checked_cap`；本地表条目 `derived.ay_decoder_cap_per_check`。
- **读数**（表的前端；判定按区间）：
  - A. 11ac 九行，校准链，flat：**都站得住**（MCS4，离线 +1.46 … +2.16 dB）；等效底板比 EVM 差 0.47–1.76 dB，同样随 K 变大，表上原有的余量够。
  - B. ay 两行，校准链：OFDM 的 MCS18 站不住（−1.00 dB），按 PER 是 MCS17（5471 Mb/s）；SC 的 MCS21 无噪声丢 131/400，按 PER 是 MCS16（5390 Mb/s，压线）。原因是 SC 块内直线内插留下的相噪（`cairn/ay.md` §9i）。
  - C. 11be 九行，校准链，**预设信道：都站不住**（−0.23 … −1.74 dB）；理想链在信道上的交点就比 flat 门限高 0.5–1.0 dB，表里没有这一项。
  - D / E. 未校准的一列：11be 七行站得住、一行压线、一行站不住（与校准列同一条链的拓扑 A × 4）；11ac 八行站得住、一行压线。表自己的未校准列没有读高的。
  - F. 未校准的 ay：OFDM 的 MCS6 站得住；SC 的 MCS8 站不住（−1.27 dB），按 PER 是 MCS7，原因没查。
- **表与页面**：`derived.decoder_cap_per_check` 从九行变十八行（加 11ac 九行）；示例 04 §4b 的三列在 11ac 行上不再印 “—”，§1b 多出 ay 两行的复核与脚注；ay 行多六个字段（`dec_mcs_cal_per` 等），页面的表格与行详情画出旁标，“SC 对 OFDM”多一项按 PER 复核的速率（OFDM 快 1.5 %，原读法是 SC 快）。读法照旧不换：上限、速率、pJ/bit 仍按 EVM 底板。
- **顺带修的**：`Mmw60Config.ideal()` 在芯片 PA 旁路的行上报错（理想芯片是共享前端的链，没有芯片 PA 可旁路，旁路标志却留着）——示例 18 的全量第一次就崩在这一行，冒烟尺寸每部分只跑一行没碰到。
- **没动的**：预设信道上的结果没有进旁标（存下来的复核是 flat 的；要不要按信道给没有定，ROADMAP A3）。
- **随包基线**重建（`table`、`calibration_be`、`ay`、`array` 四个 part 动了）。

### 页面画出“校准后实跑”的读数与 PER 旁标（2026-12-22，ROADMAP F）—— 只动页面，不动数
- **为什么**：同台表的校准后一列在数据层早就有两种读法（IRR 查表的解析和；校准链实跑的底板）和一个 PER 复核的旁标，页面只画了第一种，“最快 / 最省”也只按它标。
- **表格页**：底板格多一行“校准后实跑 x dB · n 包”；上限格多一行实跑底板上的上限（合规口径是 `max_mcs_cal_td`，解码器口径是 `dec_cap_cal_td_display`，后者旁边是 PER 旁标：档位、判定、离线多少与区间）；“最快 / 最省”两个标记同时写出两种读法各自的档位。802.11ay 两行在解码器口径下画自己的旁标（无噪声丢包数在内）。
- **行详情页**：两种上限各多一行实跑读数与该处的 pJ/bit，工作点从四个变六个；有旁标画旁标，没有的写“这条链没有扫过”。
- **规矩照旧**：页面不算数——判定的中英文词是页面的，数都是结果里的；每个新画的字段都经 `svf` 挂在它所属的 part 上，旋钮一动跟着变灰。
- **测试**：`tests/test_webui.py` 新增一条浏览器测试（19 行的实跑行、两种口径的上限、两个标记、旁标的三种判定、行详情、六个工作点、改回退后变灰的条数）；六处变异各自变红，还原变绿。Firefox / WebKit 只在 CI 上跑。
- **过程中踩到的**：`core.js` 与 `pages.js` 各声明了一个同名 `const`，整段脚本不执行、表格一片空白，控制台只有一行 SyntaxError（`cairn/gui.md` §6）。

### 关 JIT 的 CI 作业不再跑不碰解码内核的测试（2026-12-22，ROADMAP C13）—— 只动测试与 CI
- **为什么**：那一项为的只是 `MMW60_NO_JIT=1` 下逐位相同，却把整套测试用 numpy 内核再跑一遍，摆在 21–42 分钟。
- **怎么分**：`tests/conftest.py` 给三个解码内核入口（BCC 的 numpy / numba Viterbi、LDPC 译码）和“另起解释器”各挂一个计数；`tools/ci_split.py` 把一次带 `--decoding-report` 的全量跑成清单 `tests/kernel_free.txt`（按文件：没有一条测试解码、起进程、用到解码过的 fixture，文件里也不提 JIT）。`ci.yml` 的测试拆成两步：`pytest --decoding-only`（三项都跑）与 `pytest --kernel-free-only`（只在带 JIT 的两项跑，单独一个进程）。
- **量到的**：清单 10 个文件、92 条测试，占关 JIT 全量 1858 s 里的 190 s——**约 10 %**，比预想的少得多。大头是真要解码的：`test_examples.py` 641 s（35 %）、`test_guiutil.py` 302 s、`test_compare.py` 183 s、`test_tracking.py` 169 s。用户同日定了：关 JIT 的作业也不再跑示例冒烟（每个示例一条，共 19 条；带 JIT 的两项与 `examples` 作业照跑）。代价是“没有装 numba 时每个示例都跑得起来”不再有 CI 守着。
- **守卫**：清单里的测试一旦解码、起进程或用到解码过的 fixture，当场失败并说出原因（`tests/test_ci_split.py` 九条：三个内核各一条用例、进程、fixture、两种选择互补、`ci.yml` 的两步）；十处变异各自变红，还原变绿。
- **顺带**：`conftest.py` 发现 `mmw60` 已经从别的检出 import 就报错——在第二份检出里跑 pytest 测到的是可编辑安装指着的那一份（`cairn/engineering-pitfalls.md` §工具层）。

### `per_sweep` 不再把“粗扫零错就停”读成没有交点；`compare.build` 不传前端就报错（2026-12-22，ROADMAP A3）—— 指纹逐位相同
- **`per_sweep`**：粗扫在某一点 200 包零错就停，续跑到 3000 包后那一点回到目标之上、又夹不住时，以前就此返回、交点读成 never；现在沿网格接着扫（`sweep_on=True`，默认）。真实 PER 1.1 % 时 200 包零错的概率约 11 %。`tools/measure_ay_thresholds.py` 自己换种子重扫，传 `sweep_on=False`，读数不变。
- **动了的数**：示例 17 拓扑 A × 4 的 MCS7（“扫到 24.59 未到”→ 有交点，见示例 17 的期望输出）；示例 05 全量重跑（56 分钟）只动一行——上限复核里 ×16 MCS4 的 `never [28.51, 28.51]` 变成 `never [28.51, 34.50]`，扫到网格尽头仍没有交点。门限表、同台表、指纹（122 个值）都没有动。
- **不是它的**：门限表里唯一没有交点的 11be 20 MHz MCS12 用修好的扫描照样没有交点。复量这一档带宽时发现门限表相对现在的代码旧了一点（MCS11 33.50 → 32.88 dB，另三档差 0.01–0.03 dB），与扫描的停法无关，没有重写表（ROADMAP C6）。
- **`compare.build`**：不传前端时以前用第一行的配置建一个，与示例 04 的前端（`zero_if_60ghz(k=8)`）不是同一个，读数会悄悄不同；现在报 `ValueError`。库内的调用点都显式传。

### 同台表的校准上限列旁标 PER 复核的档位；CI 测试作业上限 60 分钟（2026-12-22，用户定）—— 已有的数不动，指纹逐位相同
- **为什么**：示例 17 量到四行的 3 dB 余量没守住、一行压线，而示例 04 那一列仍印 MCS6。三种读法里用户选了改动最小的：读法不换，旁边标出来。
- **新增**：本地表条目 `derived.decoder_cap_per_check`（九行：复核起算的底板、表的上限与门限、等效底板、PER 给的档位、离线多少及区间、判定；数字是示例 17 期望输出印出来的，测试逐位对着；本地表 derived 4 → 5，合并表 262 → 263）；`capcheck.accepted`（报告 → 条目的形状）；`compare.per_checked_cap` 与行上四个字段 `dec_mcs_cal_td_per` / `dec_cal_td_per_margin_db` / `dec_cal_td_per_margin_ci_db` / `dec_cal_td_per_verdict`（`guiutil` 归在 `table.td+thresholds.be`）。
- **示例 04 §4b**：竖线右边多三列 `PER` / `line` / `verdict` 与两行脚注；其余各列逐字不变。九行有旁标（holds 4、on the line 1、does not hold 4），其余印 “—”。
- **旁标什么时候算数**：只对扫过的那条链——行名、校准底板（差 0.01 dB 以内）、不带信道尾巴的上限、规则的余量都对得上才标；变了就不标，不拿没量过的链冒充。动校准底板的改动因此要重跑示例 17（约 85 分钟）。
- **没动的**：`dec_mcs_cal_td`、那一列的速率与 pJ/bit、“最快 / 最省”仍按 EVM 底板（站不住的四行按等效底板是 × 8/9、× 9/8）；页面没画这几个字段。
- **随包基线**重建（spec 表动了）：`table` 每行多四个字段；其余的数只在末位动（1e-14 量级，换了一台机器算，印出来的各位不变——`tests/test_guistore.py` 对着期望输出核）。
- **CI**：`ci.yml` 的 `test` 作业 `timeout-minutes` 40 → 60。关 JIT 的那一项在没改代码的提交上就摆在 20.9–38.9 分钟，`6ff56e5` 上 40.3 分钟被取消过一次。

### 示例 17：校准链上的解码器上限用 PER 复核（2026-12-22，ROADMAP A3）—— 新增，已有的数不动，指纹逐位相同
- **为什么**：同台表里校准链上的解码器上限（示例 04 §4b 竖线右侧，2026-12-10）是从 EVM 均值推的预测，11be 九行都落在 MCS6、离线 0.34–1.17 dB，从没在校准过的链上跑过编码包。
- **新增**：`mmw60.capcheck`（`build` / `table_rows` / `spreads` / `symbol_spread` / `lo_off` / `equivalent_floor_db` / `summary`）、`examples/17_decoder_cap_on_calibrated_chains.py`（4 核约 85 分钟，`--quick` 冒烟，`--lo-off` / `--rows` 诊断）、`compare.calibrated_run` / `calibrated_link`（表读校准底板用的那条链，单独拿得到）、`sim.link.per_sweep(sim=)`、`sim.curves.CurveSpec.calibrated_on`。
- **读数**（flat 信道；扫描是门限表自己的做法；等效底板 = 把 PER 1e-2 的交点放到实测位置的那层噪声）：
  - 九行里**四行站得住**（K = 1 @6 GHz、拓扑 A 的 80M / 320M / PA 旁路：余 0.58 / 0.22 / 0.31 / 0.24 dB）、**一行压线**（零中频 K = 4：+0.10，区间 −0.02 … +0.28）、**四行站不住**（拓扑 A × 4、零中频 K = 8 / 16 / 32：−0.16 / −0.38 / −0.80 / −0.81 dB，按等效底板是 MCS5）。MCS6 九行都解得出来（19.14–20.65 dB），没守住的是 3 dB 余量。
  - 等效底板比 EVM 底板差 +0.10 … +1.98 dB，零中频行上随 K 变大（+0.14 / +0.61 / +1.18 / +1.71 / +1.98），EVM 底板随 K 却变好。平均误差功率没读错（标称 SNR 上与功率和差 ≤ 0.10 dB）。
  - 差在逐符号误差的尾巴：一个包里最差的符号在第 99 百分位上比均值差 1.24 → 3.12 dB（K = 1 → 32）；关掉 LO 相噪是 1.45–1.51 dB（80 MHz 的七行），不随 K 变；K = 8 / 32 关相噪后等效 − EVM 在该前端的上限 MCS7 上是 −0.02 / +0.15 dB。
- **没动的**：同台表那一列仍从 EVM 均值起算（换不换读法当时待定；同日定了旁标，见上一条）；`compare.calibrated_td` 改成经 `calibrated_run` 调同一次校准，读数逐位相同。
- **过程中发现、没修的**（ROADMAP A3）：`per_sweep` 粗扫零错就停会把交点读成 never；`compare.build` 不传前端时默认前端不是示例 04 的那个。

### 示例 16：ay 单载波接收机的载波频偏估计留下多少（2026-12-12，mmw60_trx#97）—— 新增，已有的数不动，指纹逐位相同
- **为什么**：jcas60 的双站行把“接收机没估掉的频偏”借成 5 kHz，来问本库的接收机实际留下多少。本库以前只报估不估得住，没报过误差。
- **新增**：`mmw60.ay.cfo_residual`（`build` / `accepted` / `analytic_rms_hz` / `crb_rms_hz`）、`examples/16_ay_sc_cfo_residual.py`（全量约 26 分钟，`--quick` 冒烟）、本地表条目 `derived.ay_sc_cfo_residual_hz`。
- **读数**（每点 4000 包；误差 = 链路自己的估计 − 真值，真值 +2.4192 MHz，flat 信道，SNR 按码片；rms，Hz，SNR 0 / 5 / 10 / 15 / 20 / 30 dB）：
  - 估计器本身（理想链、白噪声）：39849 / 14220 / 5777 / 2708 / 1432 / 434，与一阶公式差 2 % 以内，是同长单音 CRB 的 1.9–5.3 倍；
  - 只开预设的 LO 相噪：42577 / 18194 / 12924 / 11978 / 11642 / 11649——15 dB 以上停在 11.6 kHz；
  - 预设整条链、校准后：43516 / 18403 / 13198 / 11992 / 11596 / 11593，与上一行差 3 % 以内。
- **读条目**：`spec.ref('derived.ay_sc_cfo_residual_hz#rms_hz@snr_db=20')`；三组列是 `rms_hz` / `rms_phase_noise_hz` / `rms_calibrated_chain_hz`（各配一列 `p95_abs_*`）。自己另建相噪的读者取第一组。
- **要知道的**：估计跑在本库的训练场上（128 码片 × 16），不是标准的 L-STF；只有这一步，没有更细的第二步。没校准的 IQ 失配单独留下 −72 kHz 的偏置（主要是 150 ps 群时延失配），TX LO 泄漏 −2.06 kHz；校准后都没有。
- 合并表 261 → 262 条（derived 17 → 18）；随包基线因规范摘要变了而重建，四份报告的数不动。测试 `tests/test_ay_cfo_residual.py` 7 项，十条变异双向验过。

### 重新 pin spec_sources 到 `0189ee4`：标准的 Golay 序列换成定稿的（2026-12-11）—— 指纹逐位相同；`edmg.l_cef` 的波形变了
- **为什么**：上一个 pin（`65ff5e4`）落后 19 个提交，其间上游对照标准更正了本库在读的 `dmg.golay_sequences`（#57：原先取的是 2010 年草案的序列）。
- **变了什么**：`ay.edmg.golay_pair_128` 与建在它上面的 `l_cef` / `l_cef_prefix`。Ga128、Gb128 各 64 个码片不同，L-CEF 的 1152 个码片里 576 个不同（SC、OFDM 两种排法都是）。**2026-11-25（mmw60_trx#89）到这次之间从本库取的 L-CEF 是草案的，要重取。**
- **没变的**：链路仿真不发 legacy 部分，指纹 122 个值逐位相同，同台表、阵列表、ay 各行与随包基线的数都不动（基线因规范摘要变了而重建，只动 provenance 与耗时）。`dmg.phy_timing` 的 `brpifs_s` 上游也更正了（20 → 44 µs），本库不读这个字段。
- vendor 的 9 个文件里 3 张表变了（`ieee80211` 58 → 68 条、`frontend60` 7 → 28、`regulatory` 4 → 16）；合并表 218 → 261 条，未核实 4 → 5（32 长的 Golay 对移到新键 `dmg.golay_sequences_32`，上游标未核实）。`vendor_check --strict`：118 个文件全 verbatim，没有过时的 pin。CI 的 `vendor-drift` 作业里 spec_sources 的检出同步换了提交。
- 测试：`tests/test_ay_preamble.py` 钉住读到的是定稿那一组（D、W 的值，以及与草案序列的差别）；旧表放回去 4 条红。

### 页面：重画不再把正被按住的按钮换掉（2026-12-11）—— 修 bug，数字不动
- **现象**：点“重算 / 取消”等按钮偶尔没有任何反应，任务没提交、也没有提示。CI 上表现为 `test-gui (firefox)` 偶发超时（2026-11-25 两次，2026-12-11 两次）。
- **原因**：页面的重画跟着请求的回答来，落在鼠标按下与抬起之间时，被按住的按钮已被换掉，浏览器不再把 `click` 发给任何按钮。本地 Chromium 上按下 → `render()` → 抬起，到宿主的任务 0 个（不重画 1 个）。
- **修法**（`webui/www/core.js`、`app.js`、`runs.js`）：主键、手指或笔按下期间，整屏、队列、表单三个重画先搁着，抬起并且点击送达后补画；点击本身要的重画照旧立刻画；页面没看到的抬起由鼠标移动与窗口失焦兜底。
- 新页面测试 `test_a_redraw_that_lands_while_a_button_is_pressed_does_not_lose_the_click`；等任务的页面测试超时时都带现场（这次的原因就是靠它读出来的：任务没到宿主，页面没进入提交）。

### 解码器上限从实跑底板起算；校准读数改读 12 个包的均值（2026-12-10，ROADMAP A3）—— 数字动（numbers-move）：示例 04 §1b / §4b 与随包基线
- **校准链上的时域读数是 12 个包的均值**（新条目 `assumed.cal_td_packets`，功率平均；每个包留在 `td_cal_packets_db`）。此前读一个包：11ac 20 MHz 基准上包间散 0.45–0.95 dB，而那个包在五个零中频 11ac 行上都是 12 个里最差的。11ac 零中频各行好 0.27–0.61 dB（× 4：−19.22 → −19.81 dB），11be 零中频各行动 −0.05 … +0.06 dB，拓扑 A −0.12 … +0.19 dB；**合规上限一行不动**（都是 MCS3），“最快也最省的一行”与 ay 对 be 的倍数（1.0 / 1.1）不动。示例 04 §1b 加两列：第一个包、各包的最小 … 最大。未校准的时域列（`td_evm_db`）没有改，仍是一个包，逐位相同。
- **解码器上限多一组建在实跑底板上的字段**：`dec_floor_cal_td_db` / `dec_mcs_cal_td` / `dec_mcs_cal_td_range` / `dec_cal_td_next_margin_db` / `dec_rate_cal_td_mbps` / `power_dec_cal_td`，示例 04 §4b 竖线右侧。查表那一组（`dec_mcs_cal` 等）留作对照，没有改。
- **实跑读数先加上 GI 之外的 ISI 再问解码器**（`compare.calibrated_decoder_floor_db`）：读数是 flat 信道上的，解码器问的是预设信道上的链路，别的解码器列都带着这一项。只在 640 MHz（11ac × 32）与 2.56 GHz 上有分量（−25.9 dB，抬底板 1.15 / 1.16 dB）。不加这一项的上限在 `dec_mcs_cal_td_flat`，示例 04 印出它改了哪几行。
- **结果**：11ac 各行仍是 MCS4；11be 九行里五行的点估计升一档——拓扑 A 的四行 MCS5 → MCS6（320 MHz：865 → 768 pJ/bit，PA 旁路 481 → 427），2.56 GHz MCS5 → MCS5–6（点估计 MCS6：10376 Mb/s、100 pJ/bit；MCS5 是 9224 / 113）。原来压在 MCS6 线上的那一族（查表底板 −19.5 … −19.8 dB，三行标 MCS5–6）离开了线 0.34–0.87 dB；2.56 GHz 一行加上 ISI 后自己压到了线上（差 0.01 dB）。这些是从底板推的预测，校准链上没有用 PER 复核（ROADMAP A3）。
- **界面计算层**：`table.td` 多了上游 `thresholds.be`，新字段组 `table.td+thresholds.be`；`assemble_table` 把时域部件的全部行字段（`guiutil.TD_ROW_FIELDS`）从完整结果里取。**此前存下的完整同台表结果，时域部件会读成过期**（它没有记录建在哪份门限上），重跑一次同台表即可。页面没有改（ROADMAP F）。随包基线四份重建（规范表多了一条，摘要变了）。
- 示例 04 从约 1.7 分钟到约 3 分钟（每个零中频行 12 个包）。vendor 没动。

### 诊断：两种校准读法在两种基准上符号相反的原因（2026-12-10，ROADMAP A3）—— 数字不动，指纹逐位相同
- 新工具 `tools/diag_a3_readings_sign.py`（约 3 分钟）：隔离法加 genie 估计，把“实跑 − 查表”按行拆成 PA 的带外份额、接收机信道估计、导频相位三项。库本身没有改。
- 结论（`cairn/comparison-table.md` §2c）：查表的解析和把 PA 失真全算进带内（多算 1.76 dB），又没有接收机估计带回来的误差（11ac 20 MHz 基准 +1.4 … +1.7 dB，11be 80 MHz 基准 +0.3 … +0.4 dB）；前者在 11ac 上被后者抵消，在 11be 上抵不掉。相噪 ICI 的解析式在两种子载波间隔上都对（此前记的候选不成立）。
- 同时发现表里的实跑读数只读一个包，11ac 基准上包间散 0.45–0.95 dB，表里那个包是 12 个里最差的：“11ac × 4 离 MCS3 的线只剩 0.22 dB”按 12 个包的均值是 0.81 dB。表本身这次没改（ROADMAP A3）。
- 测试 `tests/test_diag_a3.py`（三条，双向变异验证）。

### 重新 pin wifitrx 到 `be9b129`（0.7.50，mmw60_trx#92）（2026-12-10）—— 数字不动，指纹逐位相同
- vendored wifitrx 换成 `be9b129`（0.7.47–0.7.50）：校准各步按步取种子（0.7.49，`seed=0` 逐位相同）、AGC 超量程告警（0.7.48）、cal-state schema 1.4、新文件 `dpd/record.py` 等；两个 pin 之间上游改了 19 个文件。`vendor_check --strict` 118 个文件全 verbatim。
- 本库调用校准入口的 24 处都不传 `seed`（默认 0）；AGC 超量程告警在指纹与整套测试里出现 0 次；建链的三处都自己设 LPF 拐点，不受默认值影响。
- 随包基线四份重建：除 provenance（提交、wifitrx 版本与 pin）与耗时外每个数相同。
- 示例全尺寸重跑 16 个里的 14 个（01–11、13–15），输出与 `examples/expected` 逐字相同；00 与 12 单个就超过本机 2 小时的后台上限，只跑了 smoke（通过），未在全尺寸上核。

### be 行也在校准过的链上读时域（2026-12-05，ROADMAP A3“校准列”；用户定做）—— 数字动（numbers-move）：示例 04 §1b 与随包基线
- **`LinkSim(cfg, frontend, chains=)`**：be 的链路可以接收外面校准好的一对链（以前只有 ay 有）。不传时行为不变；传入新建的链与不传逐位相同，测试守着（`tests/test_link.py`）。只对零中频链开放，拓扑 A 的链自己建、自己校准，传了报错。
- **`compare.calibrated_td`**：同台表每个 be 行多一组字段 `td_cal_*` / `max_mcs_cal_td` / `rate_cal_td_mbps` / `power_cal_td`：零中频行在自己的链上真跑 wifitrx 序列（`calcheck.run_cal_at`，预设回退、不带 DPD），在校准过的链上读时域 EVM（flat、无噪声），与 ay 两行同一种读法；拓扑 A 的芯片建链时就校准，取它的时域读数。
- **示例 04 §1b 用实跑的数**：表的左半是实跑，右半是 §1 的 IQcal 查表（留作对照），末列是两者之差。**只有 2.56 GHz（11be 80 MHz × 32）一行换档**：查表底板 −18.95 dB（MCS2、3459 Mb/s、272 pJ/bit），实跑 −20.85 dB（MCS3、4612 Mb/s、215 pJ/bit）；其余各行两种读法下都是 MCS3（PA 单独 −21.1 dB 封顶）。
- **ay 对 be 的倍数**：实跑读法下 ay SC 对 be 最好的一行速率 1.0 倍、每比特省 1.1 倍（OFDM 1.0 / 1.1），即单天线上打平；查表读法下是 1.3 与 1.4（之前写的结论）。`cairn/ay.md` 开头、`cairn/comparison-table.md` §2c、README 随之改。
- 表报告（`guiutil.table_report`）多一个键 `be_best_at_calibrated_cap_measured`，`table.td` 一组字段加了 `td_cal_*`；随包基线的同台表一份重算。页面没有改（还画查表读法；ROADMAP F）。
- 示例 04 慢了约 12 s（每个零中频行跑一遍校准序列，1–3 s）。vendor 没动：spec_sources 的 pin 仍是 `65ff5e4`。

### 标准的 L-CEF 做成能单独拷走的模块（2026-11-25，mmw60_trx#89，jcas60 的请求；用户定“做吧”）—— 数字不动，指纹逐位相同
- 新模块 `mmw60.ay.preamble`：802.11ad / ay 的 Golay 信道估计场（L-CEF，SC 与 OFDM 两种排法）、它前面要站的 128 码片循环前缀、π/2 码片旋转、以及说明这个场性质的那一个相关。**只 import numpy 与 `ay/golay.py`，不读规范表**：规范的数都是参数。
  本库自己的调用层是 `ay.edmg.l_cef` / `l_cef_prefix` / `golay_pair_128`（读 spec_sources 的 `dmg.golay_sequences`、`dmg.cef_golay_layout`）。
- 算出来并由测试守着的：带上前缀，相关在 ±128 码片（±72.7 ns）内除滞后 0 外恰好是零；Gu512 / Gv512 单独不是互补对；过多径信道时读出的就是各径复增益。
- 没有接进任何链路：本库仍不发 EDMG PPDU 的 legacy 部分，SC 的训练序列没换。`ay/training.py` 的拆分（请求的第 2 项）与 L-STF / TRN 记在 ROADMAP。

### 界面：一个回答时就已跑完的任务，页面不再漏掉（2026-11-25，PR #90 的 CI 上查出来的）
- 宿主回答 `run` 时在队列的锁里拷任务状态，回答恒为 `queued`；以前在锁外拷，任务够快时回答已是 `running` / `done`。页面把刚提交的任务一律记作 `queued`，所以任务在第一次轮询前就结束也会被当作“刚结束”、照常刷新结果。
- 这是查 PR #90 上 Firefox 偶发失败时找到的；那两次失败的原因没有查明（对照重跑是绿的），等任务结果的页面测试现在超时会印出现场。记在 ROADMAP F。

### 界面零碎一轮（2026-11-21，用户定“先集中把界面零碎做完吧”）—— 数字不动，指纹逐位相同
- **本振一节自成一个 part**（`table.lo`）：改表单的本振旋钮不再把它标过期（它自己的注一直说这些旋钮到不了它）；每个模型一条中英文名、倍频器底噪、积分相噪。同台表由最多四份结果拼成，报告说每一节取自哪个 part。结果格式版本 1 → 2，随包基线重算（四个任务并排 785 s）。
- **预览的提醒落到行上**：哪几行的解码器上限在完整结果里可能更低，按上一份完整结果里那一行“时域 EVM − 解析底板”是否为正来标。第一版拿存着的时域 EVM 比预览的新底板（两个 study 相比），底板一动 19 行亮 18 行，换掉了。
- **一种语言就是一种语言**：行的结论与原因、校准机理、口径、任务耗时的注、“为什么没有这一行”、结果与代码不同步的原因等固定句子都成对（`mmw60.guitext`）；引擎带着数字拼的句子只有英文，报告声明、页面标出。
- **敏感度旋钮端按出处的单位显示**（Walden FoM 用 fJ/转换步，PAE 用 %）。
- **ay 行在系统框图上点亮模块**：SC 对 OFDM 报告里“只开一项”的每个损伤对到模块（`system.yaml`），带理想链的读数作参照；新损伤没有对应会报错。
- **页面上有自检的入口**（运行台）：`mmw60.selfcheck` 是队列里的一个任务，结论留在宿主里；顺带量出本机重算解析列的时间。任务的预计时长旁边给出“这台机器自己跑过多久”。
- **换了规范表或 pin 之后，用户目录里的旧结果让位**给与代码同步的那份（`Store.pick_part` 的排序把“同步”放在最前）。
- **装成 wheel 也知道自己的提交**：发版工作流在构建时把提交写进包里并在干净环境里核对。
- **手机外壳跟随系统深色模式**（API 29 起），旋转不重载页面；设备测试 2 → 5 条（返回键、旋转、深色）。
- **页面在三种浏览器内核上测**：CI 的 `test-gui` 按 Chromium / Firefox / WebKit 各跑一遍（`MMW60_BROWSER`）。
- **守卫与它们抓到的**：
  - 逐档再追踪依赖（每个 choice / bool 旋钮拨一档，12 档）：没有新的漏声明，但撞出表单的相噪模型有一个选不得的选项 `profile`（要剖面文件，表单没有这个旋钮，选了任何任务都失败），已去掉。
  - 任务的引用耗时必须是注里解释过的数：同台表写着 126 s，注和 LOG 都是 106 s，改了。
  - 示例 04 §3 / §4 的 149 个分项与 151 个功耗格对着报告的小数位核对。
  - 设备测试里返回键第一版用 JS 点击换屏，按返回直接退出了应用（没有用户手势的历史条目 Chromium 不算数）；改成真实点按与真实返回键。
  - 发版演练（改发版工作流的 PR 上跑）把“未发布”下有条目当成不可发版，而两次发版之间它必然有；演练现在不问这一条，真发版照旧问。

## 0.3.0 —— 图形界面（结果浏览器 `mmw60-gui`、手机外壳）、预设换成 60 GHz 的接收前端与天线（2026-11-20）

**这一版是什么**：0.2.0 之后的两件事。① 预设的接收侧换成 60 GHz 自己的前端并带上 2 dBi 天线（下面最后两条，数动过，`(numbers-move)`）。② 图形界面：算好的结果的浏览器——
计算层、随包的预设结果、宿主与队列、页面、手机外壳（前四条，数不动）。界面一轮轮都逐位核对过指纹；没有验证的（真机、arm64、手机上的耗时）在 `ROADMAP.md` F。

### 发版本身（2026-11-20，用户定“发吧”；页面用户看过，“OK”）—— 数字不动，指纹逐位相同
- 版本号 0.3.0（`pyproject.toml`、`mmw60.__version__`、APK 的 `versionName`；`versionCode` 300，随版本号走，测试守着）。
- 随包基线按 0.3.0 重算一遍（四个任务并排 819 s），页面上每份结果的出处从此写 0.3.0 与 `c411f87`。四份报告与重算前逐项相同，只差阵列与 SC 对 OFDM 两份报告头里的版本串；对示例 03 / 04 / 10 / 15 已验收输出的守卫照旧通过。
- 示例的期望输出只改了第 2 行的版本串（16 个文件各一行），没有全部重跑；抽了示例 04、08、13 按完整规模重跑，与改过的期望输出一致，示例 10 / 15 由基线守卫覆盖（它们的打印函数在重算出来的基线上重放）。
- 构建出的 wheel 装进一个干净环境（Python 3.12、numpy 2.5.5、scipy 1.18.1）、在仓库之外跑自检：777 个数与随包基线全部逐位相同；`mmw60-gui` 入口在。
- **发版工作流**（`.github/workflows/release.yml`，用户定“加一个发版工作流”）：0.3.0 合并为 `bbbd895` 之后 tag 没打上——会话推 tag 被拒（HTTP 403）。现在发版是在 `main` 上手动触发这个工作流：
  `tools/release_check.py` 先核版本号的每一处（上面三条就是它查的，外加 CHANGELOG 的“未发布”为空、tag 尚不存在），再构建安装包并在干净环境里自检、原样调用 Android 工作流，全过了才由最后一个作业打 tag、建 Release 页面并附上 wheel、sdist、APK。
  它是唯一有写权限的工作流，写权限只在最后一个作业上；`tests/test_release.py` 8 项守着（15 条变异双向验过）。0.3.0 的 tag 因此落在加了这个工作流之后的 `main` 提交上。

### 界面余下四项：本振并排、ay 解码器上限、秒级预览、手机外壳（2026-11-20，用户定“按顺序 1-4 都做完”）—— 数字不动，指纹逐位相同
- **本振模型并排**进了同台表报告和页面：`compare.lo_comparison`（示例 04 §5 现在从它印，完整重跑与已验收输出逐行一致）→ `guiutil.lo_models_report`。每个模型各建自己的前端，所以表单的本振旋钮到不了这一节，报告和页面都照实说。
- **ay 两行自己带解码器上限**（上限、速率、pJ/bit、余量；`compare.evaluate_ay`），与阵列层 N = 1 的判法由测试对齐；`table.ay` 多了上游 `thresholds.ay`。页面不再从阵列结果借这几格。
- **秒级预览回来了，而且不藏东西**：结果按 part 选（`guistore.Store.pick_part`），同台表由最多三份结果拼成（`guiutil.assemble_table`）。只算解析列约 24 s（完整约 55 s）；
  预览只换解析列，时域列、本振一节、ay 两行留在上一份完整结果上并标过期；页面按 part 各给一行出处，并注明预览里的解码器上限只从解析底板出发、可能比完整结果高一档。
- **手机外壳** `android/`：Chaquopy（CPython 3.10）+ WebView，一个不承载功能的 Activity，页面就是桌面那一份，不申请权限。库以源码进包；numpy / scipy 的版本写在 `android/phone-stack.txt`（1.23.3 / 1.8.1，低于桌面声明的下限）。
  - `appbridge.self_check()` / `python -m mmw60.appbridge [--jobs]`：把同台表的解析列在本机重算一遍与随包基线逐数比（`guiutil.analytic_agreement`）。
  - CI：`.github/workflows/android.yml` 构建 APK、读包内容（`android/tools/check_apk.py`）、在模拟器上跑两条设备测试并按精确条数核对；`ci.yml` 新增 `test-phone-stack`，在 Python 3.10 上只装手机那组版本跑桥路径、五个任务的试算档和自检。
  - 量到的：模拟器（API 34，x86_64）上自检 777 个数里 570 个与基线逐位相同、最大偏差 3.6e-15、27 s；页面经桥画出 21 行。真机没跑过。
  - 第一次构建用 `--no-deps`，APK 构建成功却在模拟器上 `libopenblas.so not found`；改成带依赖安装，包内容检查现在核对每个 wheel 的依赖。
- 测试：`tests/test_android.py`（8 项，十条变异双向验过）、`tests/test_guistore.py` 与 `tests/test_webhost.py` 按 part 选与拼表、`tests/test_webui.py` +1（本振 18 列、ay 行细节、预览后的出处与过期标记）。
- **没做的**（ROADMAP F）：真机与 arm64；手机上各任务的耗时；页面上的自检入口；ay 行在框图上点亮哪些块。

### 界面缺的几块数据补上（2026-11-20，用户定“开始下一步”）—— 数字不动，指纹逐位相同
- **为什么**：页面只画不算，所以上一轮凡是载荷里没有的东西页面都留了空。这一轮把其中五块在计算层算出来，页面再画。
- **做了什么**（`src/mmw60/guiutil.py`、`compare.py`）：
  - 哪些猜测改变排名（`sensitivity_report`，就是示例 04 §6 的那份数；同台表任务带上，整表连它 47 s）；每个旋钮端带单位、是绝对值 / 相对值 / 倍数、规范表键；“动了上限的”与“改了排名的”两张名单。
  - EVM 各分项占底板功率的比例（`terms_share`；各分项功率和等于底板，核到 1e-9 dB）。
  - 行的“能不能用”：未校准的链与校准后的链各一个标记（`usable` / `usable_cal`）；校准后的解码器上限上的功耗分块（`power_dec_cal`）。
  - SC 对 OFDM 逐项表（`sc_vs_ofdm_items`）：`cairn/ay.md` 开头那张 15 行的表由同台表、阵列、SC 对 OFDM 三份报告算出来，每行带出自哪个 part、百分比、谁在前；不设“打平”的门限。
- **页面**：敏感度一节、行细节里的占比条、不能用的行排在后面不占名次、SC 对 OFDM 页的逐项表（子代理做，逐格对过样例）。
- **示例 15 §3 的标题**把 SC 的负载写成 π/2-64-QAM，实际是预设的 MCS16（π/2-16-QAM）：改成从报告头里的预设读。重跑（262 s）只差这一行，已重新验收；随包基线跟着重建。
- **更正的数**：`cairn/ay.md` 那张表里 pJ/bit（N = 64）一行写的 −5.4 % 是拿取整后的 660 / 698 算的，全精度是 −5.5 %。敏感度里“PA 回退”的出处写的还是 `liu2025.pa_obo_db`——预设 2026-11-13 就不用那个回退了，改成预设自己的键。
- **子代理报回、这一轮修掉的**：只有一个“能不能用”标记时，2.56 GHz 那一行（未校准不能用、校准后最快）被排到最后还挂着“最快”；`decides` 名单把每个旋钮都列了进去。
- 测试：`tests/test_guiutil.py` +3、`tests/test_guistore.py` +3（敏感度一节逐行对示例 04 的文本、逐项表对文档印的数、19 行的新字段）、`tests/test_webui.py` +1。`tools/gui_baseline.py build --only JOB` 只重算一份。
- **没做的**（ROADMAP F）：三种本振模型并排；ay 行的解码器上限进同台表；ay 行在框图上点亮哪些块；秒级预览；手机外壳。

### 图形界面：结果浏览器 `mmw60-gui`（2026-11-19，用户定“继续”）—— 数字不动，指纹逐位相同
- **为什么**：计算层有了，但没有东西保管算出来的结果、排重算的队、把它们画出来。这一轮把这三样做齐：一打开就是算好的同台表，改表单只标过期，重算走后台。
- **结果仓库与随包基线**（`src/mmw60/guistore.py`、`src/mmw60/data/gui/baseline/`、`tools/gui_baseline.py`）：四个任务在预设上按完整规模跑出来的结果随包发，页面不用现算；用户重算的落在 `MMW60_HOME`。页面画哪一份只有一条规则（`Store.pick`）。
  基线是代码生成的数据，守卫把它和已验收输出绑在一起：阵列与 SC 对 OFDM 两份把示例 10 / 15 的打印函数在基线上重放、要求与 `examples/expected` 逐行相同；同台表逐行对示例 04；校准逐列逐步对示例 03（6 × 12 格）。规范表或 pin 变了、缺文件、不是预设，都红。
- **宿主与队列**（`src/mmw60/webhost.py`、`appbridge.py`，命令 `mmw60-gui`）：照 array_tx——与传输无关的 `Api`、进程 / 线程两种后端的 `JobQueue`、标准库 HTTP 服务、应用窗口。`report` 从不计算；`run` 只排四个完整任务，同台表出队时才找本 study 的校准。
- **页面**（`src/mmw60/webui/www/`，十个文件 248 kB）：照效果图合并稿，由子代理对着真实接口样例做；系统框图、同台表、行细节、校准、阵列、SC 对 OFDM、运行台、出处、表单抽屉，中英双语，明暗两套，手机宽度。只画不算，页面里不写任何结果数字（测试守着）。
- **计算层改了的（都是做页面查出来的）**：`run_job`（一个任务算什么的唯一定义，命令行与队列共用）；结果照实记录建在哪份上游上（`built_on`；之前改了回退、没重做校准就算的同台表会在校准重做后被判成新鲜）；
  `freshness(accepted=False)` 给出 `missing`；表头的接收前端三个数原来是空的（要了 `faces()` 没有的键），现在是 27 dB / 6.1 dB / −20 dBm；表单里载频的预设值不再跟着 study 变；报告带上 `absent_below_db` 与校准读数的 `unit`，页面不再自己定。
- **一个写错的数**：`JOBS` 里“校准六列 809 s”是示例 03 整个脚本的时间；任务本身实测 42 s（四个任务并排，4 核）。现在记的是任务自己的：校准 42 s、同台表 106 s、SC 对 OFDM 224 / 428 / 563 s、阵列 560 / 893 / 1650 s。
- 测试：`tests/test_guistore.py`（11）、`tests/test_webhost.py`（15：两种后端的队列、取消、失败、真实的校准与同台表任务、API、HTTP、手机桥）、`tests/test_webui.py`（11：4 条文本规则 + 7 条真 Chromium）、`tests/test_guiutil.py` +4。CI 多一个 `test-gui` 作业（没有浏览器算失败）。
- **没做的**：手机的应用外壳；门限仍不能在界面里重算；合并稿里没有数据支撑的几块（ROADMAP F、`cairn/gui.md` §5）。

### 图形界面的计算层 `guiutil`（2026-11-19，用户定“开始吧”）—— 数字不动，指纹逐位相同
- **为什么**：界面定成“结果浏览 + 后台重算”（一次校准几分钟）。要浏览算好的结果，就得说得清一个存下来的数依赖什么、表单改了之后哪些还能信；效果图阶段这些是手整理的数据，其中依赖表有一处写反、校准判定有一处写错。
- **做了什么**：`src/mmw60/guiutil.py`，只返回可 JSON 的字典。表单 = study（共享旋钮里与预设不同的取值，对同台表每一行和共用的前端同时生效；4 个行旋钮只选行）；结果按 part 拆开，各自声明读哪些旋钮、建在哪些 part 上；`signature` / `envelope` / `job_result` / `freshness` / `field_states` 判新鲜度，能落到同台表的字段组；`provenance`（版本、提交、vendored 的版本与 pin、规范表摘要）与配置哈希；出处标签在取值被表单改掉之后变 assumed。报告：`table_report`（就是 `compare.build`，行保持原字段名，加口径、哈希、交叉核对、每个字段的显示位数）、`calibration_report`（真跑 wifitrx 的序列，两种判定分成 `status_wifitrx` / `status_summary`）、`row_detail`、`system_report`（系统框图的事实，由 `data/gui/system.yaml` 的描述解析，描述里不写数）、`form`、`sources`。命令行 `tools/gui_report.py`。
- **依赖表是量出来的**：`tests/config_trace.py` 记录一次计算实际读了配置的哪些字段，测试要求“追踪到的 ⊆ 声明的”。它推翻了效果图阶段的一处：同台表的解析列读信道（ISI 项）、CFO 估计方式和晶振，不是只读前端。
- **顺带的库内改动（数字不变）**：`compare.default_matrix`（示例 04 的方案表搬进库，示例与界面读同一份）、`compare.build(irr_table=)` / `measured_irr_after_cal_db(table=)`（接一份校准结果的 IRR）、`compare.row_dict` 不再把 scheme 的配置整个转一遍；`calcheck.DEFAULT_PLAN` / `QUICK_PLAN`（示例 03 的列）、`calcheck.irr_after_cal`（已验收的 IRR 表就是这么读出来的：K = 1 / 4 两列 53.6 / 53.8 dB）、`compare_runs` 多给 `wifitrx_by_k`。示例 03、04 重跑，输出与 `examples/expected` 逐字节相同。
- **示例 10、15 改成“先出数据、再印”**：`src/mmw60/arrayreport.py::build` 与 `src/mmw60/ay/report.py::build` 返回示例印的每一个数（全精度、可 JSON），示例只做格式化；`guiutil.array_report` / `ay_report` 把 study 套上去跑同一个函数，另给每个阵列方案对应同台表的哪一行、EIRP 上限从多少个单元起作用（预设回退下 36）。`sc_vs_ofdm_headline` 由阵列结果算“谁赢、赢多少”：已验收的 N = 64 行算出 +8 %（16-QAM 3/4）与 +9 %（各取解码器上限），不再抄文档。验收：两个示例完整重跑与 `examples/expected` 逐字节一致（示例 10 560 / 567 s，示例 15 443 s）。
- **看到、没有动的**：示例 15 §3 的标题把 SC 的负载印成 π/2-64-QAM，实际是 MCS16 的 π/2-16-QAM；数没有错（ROADMAP 里程碑 3）。
- **没做的**：宿主、队列、页面、结果存放与基线（ROADMAP F）。`guispec.py` 没动。

### 预设带上那颗收发机的天线：2 dBi（2026-11-18，ROADMAP C9，用户定“要进”）—— 示例与文档里的数变化，指纹不动
- **为什么**：上一条只换了接收前端，天线仍是 0 dBi“未指定”，留在 ROADMAP C9 第一条等用户定；用户定进。
- **做了什么**：`zero_if_60ghz`（以及 `if_extender_60ghz`、`ay_60ghz`）的天线增益取 `config.surveyed_antenna_gain_dbi()`——与接收前端同一颗 60 GHz 通信收发机的封装内天线，2 dBi（`rx60.comm_asada2011`，读过原文），收发同一副（时分双工）。新 assumed `preset_antenna` 记取舍（合并表 216 → 217）：阵列上它是每个单元的增益，叠在单元方向图之上——这是代码里原有的并法（`frontend/array60.py`），原文没给它在阵列里当单元时的增益，标成假设；6 GHz 的 K = 1 行单独仿真时仍 0 dBi。新 `config.unspecified_antenna(cfg)` 把 0 dBi 放回去，作灵敏度行（示例 15）。收发隔离仍不进预设。
- **动了什么**：EIRP +2 dB、离上限的余量 33 → 31 dB（同台表这一列）；单天线能承受的路径损耗 +4 dB、距离 ×1.58（ay 16-QAM 3/4 预设回退：SC 1.26 → 1.99 m、OFDM 1.17 → 1.86 m）。阵列：顶到 40 dBm 上限的单元数 N > 44 → N > 35；N = 64 时每单元多退 2 dB（10.74 → 12.74 dB），PA 单独 −27.8 → −32.2 dB，三个 be 方案的解码器上限都到 MCS7（B 11be 80M × 4：MCS6 → MCS7、1297 → 1441 Mb/s、4279 → 3381 pJ/b，PA 总直流 3290 → 2613 mW）；ay 顶到上限的最小阵列 30 / 45 / 43 → 24 / 36 / 34 个单元。
- **结论里动了一个数**（`cairn/ay.md` 开头）：N = 64 各取解码器上限时，SC 的净吞吐 × 距离优势 15 % → 9 %（SC 8.09 Gb/s 到 153 m，OFDM 7.66 Gb/s 到 148 m）。多退的 2 dB 给 OFDM 的底板 1.5 dB（−25.2 → −26.7），SC 的停在相噪上（−26.4 → −26.6）。16-QAM 3/4 那一条仍是 8 %（322 对 316 m）；“SC 赢、赢得不多”不变。对 be 最好一行：速率 3.2 倍（之前 3.6）、距离 111 %（之前 91 %）。
- **没动的**：指纹逐位相同（天线不在链里）；链路 EVM、校准、门限；同台表除 EIRP 余量外每一列；示例 06 的输出。重跑并验收示例 04 / 08 / 09 / 10 / 15。
- 测试：守预设的那条改名 `test_law2_presets_carry_the_60ghz_receive_front_end_and_antenna_and_not_the_isolation`，多核对 EIRP 检查与阵列单元读的是同一个数；阵列增益与同台表 EIRP 余量两条断言带上单元增益。
- ROADMAP：C9“天线没进预设”一条换成“封装内天线在阵列里当单元时的增益是假设；隔离仍没进预设”；B 节“氧吸收”一条的距离补上（上一条 PR 漏改，仍写着换接收前端之前的数）。

### 预设换成 60 GHz 自己的接收前端（2026-11-18，ROADMAP C9）—— 数值变化（`(numbers-move)`）
- **为什么**：预设的接收梯子是 wifitrx 自己的、sub-7 GHz WiFi 7 芯片的表（最高增益档 37 dB / NF 3.5 dB），每张距离表都带着“不是 60 GHz 的数”这句话。用户 2026-11-18 定换（推翻 2026-11-14 的“预设不换”）。
- **做了什么**：`zero_if_60ghz`（以及建在它上面的 `if_extender_60ghz`、`ay_60ghz`）带 `config.surveyed_rx_front()`——wifitrx 的梯子整体平移到一颗 60 GHz 通信收发机的高增益档：变频增益 27 dB、NF 6.1 dB、IIP3 −20 dBm（`rx60.comm_asada2011`，读过原文）。新 assumed `preset_rx_front` 记这个取舍：三个面里只取接收前端，**天线仍是 0 dBi、收发隔离仍留空**（`config.surveyed_frontend` 加这两个）；6 GHz 的 K = 1 行（`wifi7_chain_k1`）单独仿真时仍是芯片自己的梯子。新 `config.wifi7_rx_ladder(cfg)` 把旧梯子放回去，作灵敏度行（示例 08、15）。合并表 215 → 216。
- **动了什么**：灵敏度 2.60 dB（dB 对 dB）；全部距离——单天线 ×0.74，N = 64 上氧吸收占一部分、短 9–21 %（越远短得越少）（阵列表 MCS0：B 11be × 4 1052 → 943 m；ay N = 64、16-QAM 3/4：SC 337 → 277 m、OFDM 329 → 270 m）；经接收机观测的校准读数（校准后 IRR 低 0.3–3.9 dB，`derived.irr_after_cal_measured_db` 重导：57.5 / 55.7 / 52.9 / 52.3 / 47.2 / 39.6 → 53.6 / 53.8 / 50.5 / 51.7 / 46.9 / 38.6 dB；2.56 GHz 列最终回环 EVM −22.4 → −20.9 dB）。
- **没动的**：SNR 轴上的链路 EVM；同台表每一行的 MCS 上限、速率、pJ/bit；`cairn/ay.md` 的结论（SC 对 OFDM 谁赢、赢多少：乘积高 8 % / 15 %，之前 8 % / 14 %，差在米数取整）；Liu 预设与 K = 1 基线的指纹。已存的 PER 门限没有重量：同一批种子在两种前端上的错包数逐点相同（6 个点 × 3 个 SNR × 200 包）。
- **过程中发现并修的**：① 拓扑 A 的理想行（`ifext.chip: frontend`，芯片取共享前端自己的链）在 60 GHz 前端下把同一个前端算了两遍——链的梯子已经是它，前面又串一级 LNA——读 −39.4 dB 对 K = 1 链的 −43.0 dB，被铁律 2 的理想实例测试抓到；现在只在芯片有自己的梯子（`chip: wifitrx`）时串。② 接收直流（`assumed.rx_dc_dbc`）是混频器输出处的绝对电平，前端增益低 10 dB 后相对信号高约 8 dB：不做数字去直流时 EVM −30.2 → −21.8 dB；预设开着数字去直流，不受影响。该不该随增益缩放没有出处，记 ROADMAP C9。
- 指纹：22 个值动，全在两份 ay 配置里（接收输入 −68.02 → −65.42 dBm，EVM 动 0.002 dB）。重跑并验收示例 02–11、15。测试：`test_law2_presets_carry_the_60ghz_receive_front_end_and_nothing_else_of_the_three_faces`、`test_law2_the_wifi7_ladder_is_still_wifitrx_own_on_the_k1_row_and_as_a_sensitivity_row` 换下原来守“预设是 WiFi 7 梯子”的那条；接收直流的测试改成两种前端都读。
- ROADMAP：“当前优先级”清空（C9 做完）；C9 一节加本轮发现的五条（天线没进预设、接收直流、校准读数随观测通路动、门限没重量、`diag_c8` 没重跑），删掉“查到的前端不在数值指纹里”（现在在了）。

## 0.2.0 —— 里程碑 1 收尾、里程碑 2（阵列层）、里程碑 3（802.11ay）（2026-11-18）
0.1.0（里程碑 1-B）之后的全部条目，新的在上。**没有打 tag、没有发 release**（用户定）。一句话：拓扑 A 与同台表建成，外部的数迁到 spec_sources，阵列层进来，802.11ay 的两种波形在拓扑 B 的硬件上跑到编码 PER、距离与阵列预算；结论在 `cairn/ay.md` 开头。

### 里程碑 3 收尾：结论、ROADMAP 两组、版本号 0.2.0（2026-11-18）—— 数值不动
- `cairn/ay.md` 开头加“结论”一节：先结论再前提。单信道、同一前端、同一阵列、同一 EIRP 上限下，净吞吐 × 距离 SC 赢（N = 64、16-QAM 3/4：SC 4.62 Gb/s 到 337 m，OFDM 4.38 Gb/s 到 329 m，乘积高 8 %；各取解码器上限时高 14 %）；三项（速率、距离、pJ/bit）列成一张表，同台表按 3 dB 余量的合规上限上两者打平；和 be 最好一行的对比；被推翻的五条预期。§10“剩下的”重写。
- ROADMAP 里程碑 3 整理成两组：外部阻塞 4 条（OFDM 的交织置换与填充规则、EDMG 接收灵敏度、short SSW 用哪种 PPDU、发射频谱模板），按需 9 条。“预设回退不是 16-QAM 射程最远的回退”一条删掉（是观察，不是待办，在 `cairn/ay.md` §7）。“当前优先级”改成 C9（60 GHz 自己的接收前端进预设）；2026-11-14 那条“预设不换”从“明确不做”里移出。
- 版本号 0.1.0 → 0.2.0（`pyproject.toml`、`mmw60.__version__`）。示例期望输出第 2 行的版本串跟着改（16 个文件，只这一处；没有重跑）。门限文件 `cite` 里的“mmw60 0.1.0”是测量时的版本，不改。

### ay 距离表：多径一列，SC 低阶档的回退从 0 dB 起（2026-11-18）—— flat 的门限表不变；距离表的 flat 数在末位动
**为什么**：ay 的距离表只有 flat、视距、AWGN 门限；SC 低阶档的最佳回退卡在网格最小的 1 dB 上，SC MCS1 的 16.70 m 只是下限。里程碑 3 收尾的第三件。
- `tools/measure_ay_thresholds.py --channel multipath`：同一条理想链，flat 信道换成预设的 CR 替身（rms 7 ns，K 10 dB，每包一个实现）；写进 `ay_per_thresholds.yaml` 新的 `multipath` 一节（**文件多了一节**；flat 的表、区间与表头逐字不动）。SC 的 21 档量了：比 flat 高 0.29–1.56 dB，随调制阶数涨（BPSK 0.44–0.67、QPSK 0.64–0.77、16-QAM 0.99–1.15、64-QAM 1.22–1.56）。
- 新 assumed `ay_ofdm_multipath_margin_db` = 0.85 dB：OFDM 不量（16 / 64-QAM 的符号内交织置换没有公开），多径一列用 flat 门限加这个数；合并表 214 → 215。
- `spec.ay_per_threshold_db(..., channel=)`、`ay.edmg.threshold_db(..., channel=)`、`arraylink.ay_mcs_ranges(..., channel=)`、`ay.coding.threshold_config(..., channel=)`（**公开签名多了一个带缺省值的参数**，缺省 flat，行为不变）；`ArrayBudget.range_multipath_by_mcs`（新字段）。
- 示例 15 §9：网格在 1 dB 以下加要 0 / 0.25 / 0.5 / 0.75 dB 四个点；距离按 PA 实际落到的功率算（原来按要的功率）；多一列多径门限与距离；“每个距离上的最快速率”多两列；末尾一张对照表（OFDM 若按 SC 实测的代价算）。示例 10 §3d：两张表各多一列 16-QAM 3/4 的多径距离。示例 15 的 §1–§8、§10 与示例 10 的其余各节输出不变。

| 量 | before | after |
|---|---|---|
| SC MCS1 最佳回退 / 距离 | 1.0 dB（网格边）/ 16.70 m | 0.04 dB（PA 的极限）/ 18.50 m |
| SC π/2-QPSK 1/2 最佳回退 / 距离 | 1.0 dB（网格边）/ 10.18 m | 0.18 dB / 10.95 m |
| OFDM MCS1 最佳回退 / 距离 | 1.0 dB（网格边）/ 13.01 m | 0.11 dB（PA 的极限）/ 13.87 m |
| SC MCS14（16-QAM 3/4）最佳距离 | 2.19 m | 2.20 m（落到的功率） |
| SC MCS1 预设回退的距离 | 8.07 m | 8.09 m（落到的功率） |
| 16-QAM 3/4 多径距离，SC / OFDM（单天线，最佳回退） | — | 1.91 / 1.60 m（flat 2.20 / 1.86） |
| N = 64、16-QAM 3/4 多径距离，SC / OFDM | — | 311 / 308 m（flat 337 / 329） |
| 最小阵列、预设回退、16-QAM 3/4 多径距离，SC / OFDM | — | 275 / 265 m（flat 299 / 286） |

- **两列不同口径**：SC 的多径代价是逐档量的，OFDM 的是一个 assumed 数；16-QAM 起 SC 实测的代价比 0.85 dB 大，多径一列在高阶上偏向 OFDM（N = 64 上差从 8 m 缩到 3 m，缩掉的就是口径差）。没有翻。
- 新测试 2 条（一条慢测试复量一个多径门限）；变异：距离函数无视信道 → 红。第一版的断言是空的（期望取自被测函数的输出），已改并记进 `engineering-pitfalls.md`。

### ay OFDM 接收机：规范的 EDMG 训练场、跨符号公共相位、按估计加权的 LLR（2026-11-18）—— **OFDM 的数动了（numbers-move）；SC 与 be 各行逐位不变**
**为什么**：OFDM 的实测门限比 SC 同调制同码率高 0.42–1.69 dB，其中多少是本库接收机自己的，决定了 SC 对 OFDM 的结论站不站得住。里程碑 3 收尾里唯一会改结论的一件。
- **重新 pin spec_sources 到 `65ff5e4`**（#48 → #49）：`data/ieee80211.yaml` 新增 6 条（EDMG OFDM PPDU 的结构、EDMG-CEF、EDMG-STF、hFilt、DMG CEF 的拼法、Golay 序列），原有条目不动；合并表 208 → 214，未核实仍 4；换 pin 本身指纹不变。对方的答复改了做法：EDMG OFDM 包的数据信道用 EDMG-CEF 估，不是 DMG 的混合速率前导。
- `mmw60.ay.training`（新）：EDMG-STF / EDMG-CEF 从规范的序列生成；信道估计是两个 CEF 符号逐音最小二乘，再把窗内 108 个抽头拟合到 352 个音上，只留带内分得开的 82 个方向。
- `AyConfig` 新增三个字段（**配置的形状变了**）：`ofdm_training: edmg | golay_pair`（后者是改前的训练场，留作对照）、`ofdm_ce_rcond`（1e-3）、`ofdm_llr_weights: estimate | uniform`。`assumed.ay_preamble` 改写（只剩 SC 的序列与 OFDM 的两条假设），`assumed.ay_receiver` 加两个值。`AyLinkSim` 多了 `ce_hook`（诊断用）与 `data_tone_estimate`。
- `ay.ofdm.receive(cpe_window=)`：be 行的 `rx.tracking.smoothed_cpe` 原样用，窗取 `rx.cpe_window_symbols`（17）。
- `ay.coding.coded_packet`：OFDM 的 LLR 按信道估计的 |H|² 逐音加权。之前各音同权，估计带噪时带边上估计偏小的音给出又大又错的 LLR；这是查“DCM BPSK 五档为什么不动”时找到的。
- 指纹加了两个 ay 配置（`configs/ay_sc_ch2_mcs14.yaml`、`configs/ay_ofdm_ch2_mcs13.yaml`）：之前指纹只跑 be 的两个配置，看不见 ay。
- 诊断脚本：`tools/diag_ay_ofdm_receiver.py`（理想链上逐项的损失、带边的估计噪声、拟合门槛的灵敏度）、`tools/diag_ay_ofdm_low_snr.py`（低 SNR 上把估计逐个换成真值）。预期都先写在里面。

**每个数的 before → after**（OFDM；SC 的对应数不变，列在旁边）：

| 量 | before | after | SC |
|---|---|---|---|
| 理想链 13 dB、16-QAM 3/4 上 EVM 比 SNR 多丢 | 0.79 dB | 0.54 dB | 0.30 |
| 信道估计噪声（相对一个数据音） | 0.153 | 0.1165 | 0.070 |
| 实测门限 MCS 1 / 2 / 3 / 4 / 5（DCM BPSK） | 1.65 / 2.39 / 3.45 / 4.56 / 5.17 dB | 0.46 / 1.78 / 3.01 / 4.21 / 4.91 | 0.12 / 1.46 / 2.81 / 4.02 / 4.75 |
| 实测门限 MCS 6–10（DCM QPSK） | 4.72 / 5.83 / 7.04 / 7.86 / 8.60 | 3.32 / 4.71 / 6.03 / 7.29 / 7.94 | 3.03 / 4.44 / 5.89 / 7.15 / 7.87 |
| 实测门限 MCS 11–15（16-QAM） | 9.49 / 11.23 / 12.93 / 14.15 / 14.94 | 8.73 / 10.60 / 12.28 / 13.69 / 14.45 | 8.52 / 10.44 / 12.17 / 13.58 / 14.35 |
| 实测门限 MCS 16–20（64-QAM） | 14.07 / 16.23 / 18.44 / 19.83 / 20.81 | 13.52 / 15.79 / 17.81 / 19.47 / 20.38 | 13.34 / 15.61 / 17.59 / 19.22 / 20.18 |
| OFDM − SC（20 档的范围，平均） | 0.42–1.69（0.84）dB | 0.07–0.34（0.19）dB | — |
| 示例 04：校准后底板 / 合规上限 / Mb/s / pJ/bit | −20.83 dB / MCS13 / 4377 / 203 | −20.99 / MCS14 / 4742 / 188 | −24.31 / MCS14 / 4620 / 189 |
| 示例 04：原始底板 | −6.21 dB | −7.45 | −8.14 |
| 示例 10 §3d：N = 64 的 16-QAM 3/4 距离 | 312 m | 329 m | 337 |
| 示例 10 §3d：N = 64 的 MCS1 距离 / 上限的距离 | 654 / 142 m | 697 / 149 m | 765 / 161 |
| 示例 10 §3d：预设回退 N ≤ 16 的解码器上限 | MCS17，5471 Mb/s | MCS18，6565 | MCS21，8085 |
| 示例 10 §3d：自己的工作点 / 最小阵列的 16-QAM 3/4 距离 | 7.12 dB / 263 m | 7.02 dB / 280 m | 3.97 dB / 253 |
| 示例 10 §4d：发端扫描对 MCS1 的边，N = 4 / 16 / 64 | +7.6 / +1.0 / −4.7 dB | +6.4 / −0.2 / −5.9 | +4.6 / −2.0 / −7.7 |
| 示例 15 §3：理想链 / PA / 相噪 / 转换器 单开 | −36.86 / −21.73 / −27.69 / −35.60 dB | −37.24 / −21.91 / −27.86 / −36.04 | — |
| 示例 15 §3：未校准的 IQ / 泄漏 + CFO 单开 | −3.99 / −32.10 dB | +0.31 / −34.49 | — |
| 示例 15 §5 / §8：同调制同码率 SC 少退（16-QAM） | 0.50–0.68 / 0.36–0.55 dB | 0.29–0.43 / 0.21–0.34 | — |
| 示例 15 §9：MCS13 预设 / 最佳回退的距离 | 1.44 / 1.61 m | 1.58 / 1.86 m | MCS14 1.70 / 2.19 |
| 示例 15 §9：MCS1 最佳回退的距离 | 10.96 m | 13.01 m | 16.70 |
| 示例 15 §10：12 dB 上 SC 比 OFDM 好，flat / CR 7 ns | 0.43 / 0.51 dB | 0.13 / 0.20 | — |

- **翻了一处**：同台表的合规上限 OFDM 4742 Mb/s、188 pJ/bit 对 SC 4620、189（之前 SC 快 5.6 %、省 6.9 %）。靠 0.05 dB 过线，不留余量时仍是 SC 领先；按打平读。**没翻**：N = 64 的 16-QAM 3/4 距离（SC 337 对 OFDM 329 m）与解码器上限（SC MCS21 对 OFDM MCS20）。
- 守卫：SC 用 main 的工作树直接比过（3 个 MCS × 3 种配置逐位相同）；新测试 4 条（训练场、估计器、理想链的损失、LLR 的权），三个 break-check（训练场换回 Golay 对、关平滑、LLR 换回同权）都先红后绿。

### 重新 pin array_tx 到 `286609e`，只拷 import 到的文件（2026-11-17）—— 指纹与示例输出不变
- `vendor/arraytx`：135 个文件 → 2 个。`geometry.py`、`beam.py` 原样（两个 pin 之间上游没改它们）；没有 `__init__.py`（PEP 420 命名空间包，`pyproject.toml` 写明 `namespaces = true`），vendor 里每个文件仍是 verbatim。
- **不再可用**：`mmw60.vendor.arraytx` 下除 `geometry`、`beam` 以外的模块（`coupling`、`sim`、`config`、嵌套的 `vendor.polartx` 等）；本库自己没有用过它们。
- AGENTS.md 的 vendor 规矩、`vendor/__init__.py`、`cairn/array-layer.md`、README 同步。

### 重新 pin wifitrx 到 `a8edf50`（0.7.46，wifi_trx_cal#7）：宽带回环的捕获对齐（2026-11-17）—— 指纹不变；2.56 GHz 的校准与记忆研究读数变了
- vendored wifitrx 换成 `a8edf50`（0.7.42–0.7.46）：对齐搜索跟着相关峰走（B47）、isolation 读法先均衡（B46）、DPD 步与 RX 读数的口径（B38 / B45）、`BoundedDPD` 可深拷贝（B44）。
- `calcheck.loopback_views`：`isolation_eq_first_db` **改名并改义**为 `isolation_cpe_first_db`（wifitrx 0.7.44 之前的顺序，同一个 EVM 定义）；wifitrx 自己的 isolation 读法现在就是先均衡。
- `derived.irr_after_cal_measured_db` 的 2.56 GHz：39.4 → 39.6 dB（同台表一格没动）。
- 读数：2.56 GHz 回环 isolation −13.6 → −22.6 dB、最终 TX −24.1 → −22.8 dB；ay 2.16 GHz isolation −7.63 → −21.79 dB；示例 07 的 K = 32 记忆代价 0.2 / 0.6 → 1.6 / 1.7 dB（以前的数是在错位的 DPD 训练捕获上读的）。
- 测试：`test_the_2p56ghz_loopback_capture_is_aligned_and_the_isolation_view_reads_the_chain`（替换原来守着偏差的那条）、铁律 4 的 ay 测试加斜坡断言；双向变异验证。慢测 `test_fixed_memory_costs_the_sample_spaced_basis_most_at_the_widest_clock` 从回退 8 dB 挪到 10 dB（8 dB 上的旧读数是错位的训练捕获读出来的）。
- 示例 03 的三种读法表列名 `EQ first` → `CPE first`；示例 15 §7 的说明句改了。示例 02–11、15 重跑并接受。

### 诊断：D5 报 wifi_trx_cal#7；C8 的 DPD“崖”（2026-11-17）—— 只加诊断脚本与文档，数值不动
- `tools/diag_d5_views.py`：两条宽链（2.56 GHz、ay 2.16 GHz）上回环三种读法、斜坡、残余时延、相干度。
- `tools/repro_d5_wifitrx.py`：只用 vendored wifitrx 的最小复现（对齐窗 `max_lag = 32` 在 5.12 GS/s 上不够）。
- `tools/diag_c8_dpd_cliff.py`：逐回退记 DPD 步留哪一轮、每轮的观测 / PA 输出 EVM、最终 TX EVM；可选 PA、ILA 轮数、GMP 阶数、直看 PA 输出等诊断覆盖（只在脚本里包一层，vendor 原样）。
- ROADMAP D5 改指向 wifi_trx_cal#7；C8 写入诊断结论。

### 重新 pin spec_sources 到 `25b2c5e`；SC MCS 1 的重复编码与实测门限（spec_sources#43，2026-11-17）—— 指纹不变；SC MCS 1 的距离变了
- vendored spec_sources 换成 `25b2c5e`：只有 `ieee80211` 的 `dmg.data_encoding` 变了（rho = 2 的说明按原文更正，新字段 `sc_rho2_codeword`、`sc_rho2_pn`）。
- `ay.coding.RepetitionCode`、`rho2_code`（新，`__all__`）：SC MCS 1 的 rho = 2 码字 (数据 168, 数据 ⊕ PN 168, 校验 336)，PN 是扰码 LFSR 从全 1 起；接收端两份 LLR 相加、补的零已知。`ay_code` / `threshold_config` 对重复 2 的档用它（**行为变化**：以前报 `NotImplementedError`）。
- `data/spec/ay_per_thresholds.yaml` 多 SC MCS 1：−1.23 dB（[−1.31, −1.12]）；两种波形每档都是实测，孪生规则只留作 `rule="twin"` 的读法。`assumed.ay_sensitivity` 的说明随之改。
- 示例 10 §3d / §4d、示例 15 §9 重跑：只有 SC MCS 1 的数动了——单元件最佳距离 17.19 → 16.70 m，阵列表 SC MCS1 的距离短 1–3 %（N = 16 自己的工作点 406 → 399 m），扇区扫描对 SC MCS1 的边近 0.25–0.3 dB（N = 4 / 16 / 64：+4.6 / −2.0 / −7.7 dB）；标题与图例改成“每档实测”。数值指纹逐位不变，vendor 250 个文件全部逐字一致。

### 重新 pin wifitrx 到 `681ce4b`（0.7.41，wifi_trx_cal#6，2026-11-17）—— 指纹不变；校准读数与依赖它们的示例数字变了
- vendored wifitrx 换成 `681ce4b`：`cal/tx_lo_leak`（RX-LO 偏置放到 FFT 网格上，B42）、`chain/tx`（新 `TxChain.set_gain`，按增益变化反缩 `dc_pre`，B43）、`cal/tx_power`（改增益码走 `set_gain`）、`__init__`。250 个 vendor 文件 verbatim。
- `Frontend60.set_vga_for_obo`（链路建好后为回退修 VGA）改走 `tx.set_gain`：校准后的 LO 泄漏零点不再被破坏（**行为变化**）。`calcheck` 的两处修 VGA 也改走它（在序列之前，`dc_pre = 0`，逐位不变）。
- `derived.irr_after_cal_measured_db` 按示例 03 重导：57.5 / 55.7 / 52.9 / 52.3 / 47.2 / 39.4 dB（原 57.3 / 55.9 / 53.4 / 51.9 / 48.1 / 40.2）；同台表的格与上限不动。
- 示例 15 §8b 的直接读数改成关 DAC 读泄漏（零输入经 9 bit DAC 读会封底）；§8 那一行与 §8b 的结论文字改写。`calcheck` 里泄漏步的机理说明更正。
- 测试：`test_the_tx_lo_leak_calibration_holds_only_at_its_gain_state` 换成 `test_the_tx_lo_leak_null_survives_a_vga_change_through_set_gain`（`set_gain` 时一次校准在 15 dB 照样成立；换回直接赋值时差 6 dB 以上）。
- 读数：ay 链泄漏步 −38.1 → −58.9 dBc；SC 在校准链上多出的损失 0.38 / 0.79 → 0.12 / 0.45 dB（剩 IQ 残差）；示例 03 2.56 GHz 泄漏 −39.8 → −59.3 dBc。示例 02–11、15 重跑，03 / 04 / 06 / 07 / 09 / 10 / 15 的期望输出重新接受（02、05、08、11 只动计时行）。

### 编码的 EDMG OFDM DCM 载荷（MCS 1–10，spec_sources#43）与实测门限（2026-11-17）—— 指纹不变；OFDM 低档的距离变了
- `ay/dcm.py`（新）：`edmg.ofdm_modulation_mapping` 的 DCM BPSK / DCM QPSK，静态配对 P(k) = k + N_SD/2；`map_bits`、联合 max-log 的 `llr`（逐子载波权重）、`pairs`。
- `AyLinkSim.transmit(bits=)` 对 DCM 档也接受比特（**公开行为变化**：以前报 `NotImplementedError`）；不传比特时随机抽取与原来逐位相同。
- `ay.coding`：DCM 不再拒收，`coded_packet` 对 DCM 一对子载波联合解映射。
- `tools/measure_ay_thresholds.py`：OFDM 每档都量；`data/spec/ay_per_thresholds.yaml` 多 OFDM MCS 1–10。
- `ay.edmg.threshold_db(rule="measured")` 的孪生规则只剩 SC MCS 1；`assumed.ay_sensitivity`、`assumed.ay_ofdm_tone_order` 的说明随之改。
- 示例 10 §3d / §4d、示例 15 §9 的期望输出重新接受：OFDM MCS1 的距离变短（单天线 12.90 → 10.90 m，N = 64 阵列 700 → 654 m），OFDM 发端扫描在 N = 16 时够得着 MCS1 的边（−0.2 → +1.0 dB）；3 m 处 OFDM 保住的速率 2.188 → 2.553 Gb/s（MCS10 有了门限）。
- 读到的：孪生规则在 DCM 档上偏乐观 0–1.44 dB；本库 OFDM 接收机比 SC 差得随码率降低而变大（7/8 时 0.4–0.7、1/2 时 1.5–1.7 dB）。

### 重新 pin spec_sources 到 `563cff4`（spec_sources#43，2026-11-17）—— 指纹与预设不变；ay 的扇区扫描时长变长
- vendored spec_sources 换成 `563cff4`：只有 `ieee80211` 内容变了。新键 `dmg.control_phy_encoding`、`dmg.sc_ppdu_chips`、`edmg.sc_siso_preamble`、`edmg.control_mode_encoding`、`edmg.ofdm_modulation_mapping`；合并表 203 → 208，`unverified()` 仍 4。
- #33 的三条被上游更正：控制 PHY 的 STF 5120 → 6400 码片、控制前导 3.564 → 4.291 µs、数据前导 1.745 → 1.891 µs，`edmg.short_ssw` 的位宽。
- `arraylink.control_phy_codewords`、`control_phy_ppdu_s`（新，`__all__`）：控制 PHY PPDU 的码字切分与时长。`ssw_frame_s` 改走它们，由下限变成精确值，12.582 → 14.909 µs；示例 10 §4d 的 ay 扫描时长 N = 64 时 1738.5 → 2036.4 µs。
- `assumed.ay_sector_sweep` 的 `timing` 与说明、`assumed.ay_ofdm_tone_order` 的说明（规范的 tone placement 也是顺序的，缺的是 16 / 64-QAM 的符号内交织置换）。
- 示例 10 的期望输出重新接受。

### 里程碑 3 第三段 9d 续：编码的 EDMG OFDM 载荷与 OFDM 实测门限（2026-11-17）—— 指纹不变；OFDM 的距离与阵列表变了
- `AyLinkSim.transmit(rng, bits=None)`：OFDM 的非 DCM 档（16-QAM / 64-QAM，MCS 11–20）也接受 `bits`，码字比特按顺序放到每个符号的数据子载波上（新 assumed `ay_ofdm_tone_order`）；不传时随机抽取与原来逐位相同。OFDM 的 DCM 档给 `bits` 报 `NotImplementedError`，比特数不对报 `ValueError`（**公开行为变化**）。
- `ay.coding`：`ay_code`、`coded_packet`（两种波形；`sc_code`、`coded_sc_packet` 留作别名）；`payload_bits` 支持 OFDM；`threshold_config(mcs, packet_bytes=None, waveform="ay_sc")`（**公开签名加参数**）。
- `tools/measure_ay_thresholds.py`：`--waveform ay_sc | ay_ofdm | both`，量一种时保留另一种的表；95 % 区间宽于 0.5 dB 时，交叉点两侧的点也续跑到 60 错或 3000 包。
- `data/spec/ay_per_thresholds.yaml` 多 OFDM MCS 11–20 的门限与区间（SC 的不变）。
- `ay.edmg.threshold_db(rule="measured")`：OFDM 有实测的档也取实测；孪生规则只剩 OFDM 的 DCM 档（MCS 1–10，配对不在 spec_sources，已请求 spec_sources#43）与 SC MCS 1。`assumed.ay_sensitivity` 的说明随之改，并更正“OFDM 高阶档很可能也一样悲观”。
- 示例 10 §3d、示例 15 §9 的期望输出重新接受：OFDM 的距离变短（16-QAM 3/4 预设回退 1.55 → 1.44 m，N = 64 阵列 326 → 312 m），阵列上限 N ≤ 16 时 MCS18 → MCS17、N = 64 时 MCS19 → MCS20。
- 读到的：孪生规则对 OFDM 偏乐观 0.44–1.10 dB（SC 上偏悲观 1.35–4.34 dB）；本库的 OFDM 接收机比 SC 差 0.57–0.97 dB（ROADMAP 一条）。
- 上游：开了 spec_sources#43（控制 PHY 码字切分、EDMG PPDU 前导长度、DCM 配对、tone mapping）与 wifi_trx_cal#6（TX LO 泄漏校准后的残差）。

### 重新 pin spec_sources 到 `a9af261`（0.6.0，mmw60_trx#63，2026-11-17）—— 指纹与预设不变
- vendored spec_sources 换成 `a9af261`：`deepscale.node_scale_45_to_7nm` 0.175 → 0.1746（同台表 7 nm 灵敏度一行，倍率与排名不变）；`horowitz2014.*`、`rx60.comm_iscas2015`、`antenna60.okada2013_dbi` 由 survey 改 spec；`pa60` 多 6 条原文。`spec.unverified()` 9 → 4。
- 新 assumed `rx_nf_dsb_to_ssb_db`（3 dB）：示例 08 §2 多一行 ISCAS 2015 接收机折成单边带的 NF（原文是双边带）。
- 新 assumed `pa60_table1_pae_excluded`：示例 09 §1 的峰值 PAE 统计剔掉原文没给效率的 [5]（中位 8.5 → 8.8 %），原表读数并列。
- 示例 04 / 08 / 09 的期望输出重新接受。

### 里程碑 3 第三段：接上 spec_sources#33 的键——DMG / EDMG 的码、EDMG SC 实测门限、扩展 SC 档、扇区扫描时长（2026-11-16）—— 指纹不变；SC 的距离与阵列上限变了
- `ay.coding`：`dmg_code`（`dmg.ldpc_matrices` 的四个码率；7/8 是 `dmg.ldpc_r7_8_punctured` 的打孔码，新类 `PuncturedCode`）、`edmg_code`（7/8 用 `edmg.ldpc_672_r7_8`）、`sc_code`、`codewords_for`、`threshold_config`、`sweep_packet`；`coded_sc_packet` 加 `n_codewords`；**删掉 `PendingSpec`**（公开名字变化）。
- `phy.ldpc.qc_code`：一格可以是一组移位（其和）；相等移位拒收；802.11 的码逐位不变。
- `sim.link.per_sweep` 加 `packet=` 钩子（**公开签名加参数**；不传时逐位不变）。
- 新工具 `tools/measure_ay_thresholds.py`（`--cache` 可续跑、`--check`）与新数据文件 `data/spec/ay_per_thresholds.yaml`（derived）：EDMG SC 各档（重复 1）的 PER 1e-2 门限与 95 % 区间；`spec.ay_per_threshold_db` / `ay_per_threshold_ci_db` / `ay_per_threshold_document`（新）。
- `ay.edmg.threshold_db(…, rule="measured" | "twin")`（新）：预设 SC 取实测、OFDM 与 SC MCS 1 取孪生规则；`dmg_twin` 也在 `dmg.sc_mcs_extended` 里找（EDMG SC MCS 11、15、16、18–21 有了孪生档）。`arraylink.ay_mcs_ranges` 加 `rule`，每档带 `source`（**返回值加键**）。
- `arraylink.ssw_frame_s`、`ay_sweep_time_s`（新）：控制 PHY 的 SSW 帧与一轮扫描的时长（下限）。
- `assumed.ay_sensitivity` 的说明改为只管 OFDM 与 SC MCS 1；`assumed.ay_sector_sweep` 的 `timing` 写上规则。
- 示例 10 §3d（SC 用实测门限）、§4d（多两列扫描时长）；示例 15 §9（门限来源列、SC 的孪生规则灵敏度行、孪生对实测对 11be 的门限对照）。

### 重新 pin spec_sources 到 `76ee72a`（spec_sources#33，连同 0.5.0 与第 7 批，2026-11-16）—— 指纹不变；pJ/bit 涨 0.1–1 %
- vendored spec_sources 换成 `76ee72a`：新键 `dmg.ldpc_matrices`、`dmg.ldpc_r7_8_punctured`、`dmg.sc_mcs_extended`、`dmg.data_encoding`、`dmg.control_phy`、`dmg.phy_timing`、`dmg.ssw_frame`、`edmg.ldpc_672_r7_8`、`edmg.ldpc_1344_lifting`、`edmg.sc_encoding`、`edmg.short_ssw`（本 PR 只 pin，不接线）；11 条 survey 读成原文，`spec.unverified()` 20 → 9。
- `adc_survey.walden_fom_fj` 70 → 70.815、区间 [38.36, 120.19]：转换器功耗 ×1.0116，示例 02 / 04 / 06 / 09 / 10 / 11 的期望输出重新接受，文档引用的数跟着改；MCS 上限、底板、排名不动。
- `compare.knob_value_text`（新，`__all__`）：敏感度表 `at` 列的数按 12 位有效数字打印；Walden 系数在示例 04 与 `power` 的说明里按 `:g` 打印。

### 里程碑 3 第三段 9d：802.11ay 编码 PER 的机器（2026-11-16）—— 已发布的数、预设与指纹不变
- `phy.ldpc.qc_code`（新）：任意准循环基矩阵 + 提升因子；`phy.ldpc.code` 改走它，结果逐位相同。
- `ay/coding.py`（新）：`dmg_code`（矩阵等 spec_sources#33，没到时报 `PendingSpec`）、`payload_bits`、`coded_sc_packet`、`per`。
- `AyLinkSim.transmit(rng, bits=None)`（**公开签名加参数**；SC 才接受 `bits`，不传时与原来逐位相同）。
- 新测试：替身码下的编码 SC 通路、`qc_code` 与 `code` 一致、没有矩阵时不出 EDMG 的 PER。

### 里程碑 3 第三段 9c：802.11ay 扇区扫描能扫多远（2026-11-16）—— 已发布的数、预设与指纹不变；示例 10 多 §4d
- `ay.edmg.dmg_threshold_db`、`control_threshold_db`（新）；`ideal_threshold_db` 改走同一个函数，数值不变。
- 新 assumed `ay_sector_sweep`。
- 示例 10 §4d：ay 的发端 / 收端扫描在 §3d 的阵列上能扛的路径损耗，对 ay 数据链路的边、与 be 行靠 MLO 的训练并列。
- 结论：N ≥ 16 时两种训练都够不到最慢数据档的边，缺口相当；扫描时长等 spec_sources#33。

### 里程碑 3 第三段 9b：多径下的 802.11ay；SC MMSE 噪声标度修正（2026-11-16）—— 已发布的数、预设与指纹不变；示例 15 多 §10
- 修正：`AyLinkSim` 的 SC MMSE 噪声方差按信道估计的标度给（mean|h|²/SNR），原来是 1/SNR（多径下多正则化 16 倍）。
- 新配置项 `AyConfig.sc_equalizer`（`mmse` 默认 / `zf`；**配置 schema 变化**）；`assumed.ay_receiver` 的说明随之更新。
- 示例 15 §10：CR 替身信道下的 EVM（不加噪声、20 / 12 dB），rms 15 ns、长 GI、SC 用 ZF 三行灵敏度。
- 新测试：多径下 MMSE 好过 ZF，flat 上两者一样。

### 里程碑 3 第三段 9a：SC 校准残差逐项（2026-11-16）—— 源码、预设与指纹不变；示例 15 多 §8b
- 示例 15 §8b：在校准过的链上逐项隔离 TX IQ、TX 泄漏、RX IQ、RX DC 的残差；泄漏不带 CFO、不去前导直流两行；直接读出 `dc_pre` 之后的泄漏与 TX 镜像抑制随频率；整条链上序列的 `dc_pre` 对“恰好抵消”的 `dc_pre`。
- 结论：SC 的缺口是 wifitrx 泄漏校准留下的 −42 dBc 残差（7.5 dB 时为主）与 IQ 残差（15 dB 时相当）；泄漏恰好抵消时 7.5 dB 的缺口从 0.38 缩到 0.13 dB。残差和哪项损伤一起起作用还没定位（ROADMAP）。
- 外部请求：spec_sources#33。

### 里程碑 3 第二段 2b（末）：802.11ay 两种波形上阵列（2026-11-16）—— be 各行、预设与指纹不变；示例 10 多 §3d
- `arraylink.ay_array_budget`、`ay_operating_obo_db`、`ay_pa_alone_evm_db`（新）；`array_power_report` 认得 ay 的预算；`ArrayBudget` 加 `floor_by_order`、`rate_by_mcs`（**公开数据类加字段**，有默认值）。
- 新 assumed `ay_operating_point`：预设的回退规则用在各波形自己的 16-QAM 包络上。
- 示例 10 §3d：两种波形在预设回退与各自工作点上的阵列预算，以及最少几个单元顶到 EIRP 上限、它们的代价。
- 结论：顶到上限时 PA 直流与工作点几乎无关；SC 回退小，省下的是单元与移相器，代价是接收增益。里程碑 3 第二段至此完成。

### 里程碑 3 第二段 2b（下）：按功率换距离（2026-11-16）—— 预设、同台表与指纹不变；示例 15 多 §9
- 新 assumed `ay_sensitivity`：EDMG 门限借 DMG 同档灵敏度，参考接收机的 NF 与实现损耗拿掉；没有对应档的 EDMG MCS 不给门限。
- `ay.edmg.dmg_twin`、`ay.edmg.ideal_threshold_db`、`arraylink.ay_mcs_ranges`（新）。
- 示例 15 §9：每档射程最远的回退、每个距离上最快的速率、三行灵敏度（实现损耗留着、查到的 60 GHz 前端、对本库实测 11be 门限）。
- 结论：单天线时近处两种波形相当，5 m 起 SC 领先（低阶星座能把回退压到 1 dB）；SC 的高阶档缺 DMG 对应档，记 ROADMAP。

### 里程碑 3 第二段 2b（中）：同台表的两行 802.11ay（2026-11-16）—— 指纹与 be 各行的数不变；示例 04 多 §1b
- `compare.evaluate_ay`（新）：底板读时域，原始链与 `calcheck.run_cal_ay` 校准过的链各一列；合规上限照 be 行的余量规则（`assumed.mcs_evm_margin_db`），另给不留余量的读法；pJ/bit 不计解码器。`compare.build` 的报告多 `ay_rows`（**报告 JSON 加键**），`compare.PENDING` 清空，`scheme_matrix` 给出 ay 两行。
- `compare.Row` 加 `power_cal`：be 行在校准后上限处的功耗（**报告 JSON 加键**），用来和 ay 行同口径比。
- `power_report` 认得 ay 波形（变换按 512 点、按 OFDM 符号 / SC 块计；解码器记为未计）。
- `compare.sensitivity` 不再重跑 ay 行（它们没有解析侧）；示例 04 与 `tools/budget_report.py` 多基准时 ay 两行只出现一次。
- 结论：同在校准后上限，ay SC 4620 Mb/s、188 pJ/bit，be 最好的一行（11be 80 MHz × 32）3459 Mb/s、270 pJ/bit。两边校准读法不对称，见 `cairn/comparison-table.md` §2c 与 ROADMAP A3。

### 里程碑 3 第二段 2b（上）：§8 每个回退点各校一次（2026-11-16）—— 源码、预设与指纹不变；示例 15 §8 的数更正
- 示例 15 §8：每个回退点各跑一次 `run_cal_ay`，不再只在预设回退校准一次；另加一行，给出单次校准跑到 15 dB 时读成什么。
- 更正：同调制同码率时 SC 少退 0.14–0.32 dB（16-QAM），不是 #51 的 0.01–0.15 dB。原因是 wifitrx 的 TX LO 泄漏抵消只对它校准时的增益状态成立。
- 新测试 `test_the_tx_lo_leak_calibration_holds_only_at_its_gain_state`。

### 里程碑 3 第二段 2a：在 ay 的链上真跑 wifitrx 的校准（2026-11-16）—— be 方案与指纹不变；示例 15 多 §7–§8
- `calcheck.ay_probe_config`、`calcheck.run_cal_ay`（新）；新 assumed `ay_cal_probe`。
- `LinkSim(cfg, frontend=, chains=)`：ay 配置可以传进一对建好的（校准过的）链（**公开签名加参数**，be 不接受）；`describe()` 多 `calibrated`。
- 示例 15 §7：校准步骤表；§8：校准过的链上的底板、合规上限，以及同调制同码率的回退。结论更正：SC 的回退优势只剩 0.01–0.15 dB。

### 里程碑 3 第一段：两种 802.11ay 波形接上 EDMG 数字，跑在共享前端上（2026-11-16）—— be 方案、预设与指纹不变；新示例 15
- `config.WAVEFORMS_BUILT` 加 `ay_ofdm`、`ay_sc`。新增 `AY_WAVEFORMS`、`AyConfig`（`Mmw60Config.ay`，**配置 schema 变化**）、预设 `ay_60ghz`。ay 只在拓扑 B、EDMG 信道中心、K = 1 上，配置拒绝其余组合。
- `mmw60.ay.edmg`（新）：EDMG 单信道数字学（导频随信道）、MCS 表、限值、速率、合规上限（限值不单调，取通过的里最快的）、共用的链速率。
- `mmw60.sim.ay_link`（新）：`LinkSim(cfg)` 遇到 ay 时构造 `AyLinkSim`，调用方不用改。帧是 STF + Golay 对 CEF + 载荷；接收机是 STF 估 CFO、截到 GI 的信道估计、SC MMSE 加 GI 间插值的相位跟踪、OFDM ZF 加导频。
- `ay.sc` 加 `pair_estimate`、`window_estimate`，`equalize` 加 `track_phase="interp"`；`ay.ofdm.receive` 加 `h=`，`modulate` 可以不带训练场。
- 新 assumed 五条：`ay_chain_rate`、`ay_sc_pulse`、`ay_preamble`、`ay_evm_payload`、`ay_receiver`。`assumed.pa60_operating_rule` 的值改成指向 `dmg.tx_evm_db#evm_db@mcs=12` 的引用（**值的形状变化**；读它用 `frontend.grid.operating_rule_evm_limit_db()`），回退不变。
- 铁律 3 的 ay 一句更正。`compare.PENDING` 的 ay 两格改成“第二段：同台表行”。

### spec_sources 重新 pin 到 3123b65（2026-11-16，spec_sources#29）—— 代码读的键值、预设、同台表与指纹不变
- vendor 副本跟进 spec_sources#30：`ieee80211.yaml` 新增 DMG / EDMG 单信道 PHY 的 14 个键（2 个 derived），`dmg.sensitivity_assumptions` 与 `ieee80211ay.channel_centres_ghz` 改为 spec；其余 8 个文件只改出处头。
- 示例 08：`dmg.sensitivity_assumptions` 一行的标签变为 `[spec]`。ROADMAP C9 的未核实条数改成 20、没读到原文的剩两条；C10 记下 −21 dB 已有条文出处。

### C12：原文 ideal 16-QAM 门槛的候选逐项量（2026-11-16）—— 预设、引擎默认路径与指纹不变；新示例 14
- `RxConfig` 新字段（默认值即原行为）：`ce_ltf_symbols`（1 = 只用第一个 L-LTF 估信道）、`llr_channel_weighting`（False = LLR 不乘 |H|²）、`hard_decision`（只送 LLR 符号进 Viterbi，仅 BCC）；`phy.ppdu.decode_data_field(hard=)`（**公开签名加参数**，默认不变）。
- 示例 14：原文 ideal 定义下逐项改信道 K 因子 / 信道估计 / LLR 加权 / 硬判决，再看改进接收机 + 硬判决对原文。结论：三类候选单独都不偏罚 16-QAM（最大选择性 1.05 dB，原文要 4.42）；组合对上原文 MCS0 / 1（≤ 0.04 dB），MCS4 仍差 2.3–3.0 dB。
- ROADMAP：C12 从优先级里删掉，正文改成剩下一个候选（解映射幅度基准）。

### 里程碑 3 骨架：802.11ay 与数字无关的部分（2026-11-16）—— 引擎、预设、同台表与指纹不变
- `mmw60.ay`（新包）：`golay`（D / W 递推的 Golay 互补对）、`sc`（带已知 G 的单载波块、互补对信道估计、ZF / 去偏 MMSE 频域均衡、尾 G 相位跟踪）、`ofdm`（任意子载波排布、训练符号估计、导频去公共相位、给定信道的隔离读法）、`papr`（理想插值 / 抽取、RRC 成形与匹配滤波、CCDF、`obo_for_evm`）。数字学全是参数；ay 两种波形仍未接进 `LinkSim`。
- 合成数字学上：SC 对 OFDM 的回退差等于 PAPR 差（同为 16-QAM 2.7 对 2.9 dB）；"低 3–4 dB"只对低阶星座成立，ROADMAP 的验收线随之改写。
- 新专题文档 `cairn/ay.md`；ROADMAP 里程碑 3 记明卡在 spec_sources#29，第一轮只做 EVM 口径与单信道。

### B：两级波束训练（2026-11-16）—— 引擎、预设与指纹不变；示例 10 多 §4c
- `arraylink.hierarchical_training`（新）与 `required_training_snr_db(candidates=)`（新参数，默认不变）。
- 结论：两级扫描在 N = 64 的 MCS0 边上补不了距离（宽扫子阵少 9–15 dB EIRP），只在有余量的距离上快 1.8–3.2 倍；边上缩短训练要的是不靠 60 GHz SNR 的粗方向（第二级只扫 4 个扇区时快 16 倍）。
- ROADMAP：删优先级第 1 条（分层训练），B 的“N = 64 的训练太长”改写成“粗方向来自 sub-7 链路”一档（待测向精度的出处）。

### C7：2.56 GHz 列两种读法差 10 dB 的原因（2026-11-16）—— 引擎、预设与指纹不变；示例 03 多两节
- `calcheck.loopback_views`（新）：最终检查的回环三种读法（wifitrx 的 isolation、先均衡的 isolation、modem）与信道相位斜坡、公共相位的相干度；`CalRun.chains`（新字段）留下校准后的链。
- **被推翻的判断**：2.56 GHz 上 genie（isolation）比 modem 差 10 dB 不是接收机吸收的线性项，是 isolation 读法在回环残余时延（6.06 rad 相位斜坡）下的估计偏差；先均衡读 −24.4 dB（modem −23.4）。
- 示例 03：“read three ways”一节与“calibrated column in a link over multipath”一节（IQ 缩到同台表用的校准后残差；2.56 GHz 多径只多 0.7 dB，即 ISI）。
- 测试守住这个上游现象；ROADMAP 删 C7 第一条、优先级重编号，D 节加候选 D5（是否报 wifi_trx_cal 待定）。

### C6：解码器上限标出踩在门限区间里的格（2026-11-16）—— 上限、速率、pJ/bit 与指纹不变；示例 02 / 04 的列格式变
- `frontend/grid.py::decoder_cap` 的返回多 `mcs_range`、`next_margin_db` 两键（**公开返回值变化**，原有键不变）；新 `format_cap`。`Cell` 与 `compare.Row` 多四个字段（区间两端的上限与离下一档的余量，未校准 / 校准后）。
- 示例 02：dec / dec-cal 两端不同时印 MCS5–6（5 格）。示例 04 §4b 与 markdown：同样标注，另加 next 列。
- ROADMAP：优先级按用户 2026-11-16 定的顺序重排（C7 → B 分层训练 → 里程碑 3 → C12），删 C6 里这一条。

### B：阵列的功率列按 N 计，重复训练场补到 MCS0 的边（2026-11-15）—— 同台表、预设与指纹不变；示例 10 多 §3c 与 §4b
- `arraylink.array_power_report`（新）：N_tx 颗 PA 按 EIRP 上限留下的每单元输出计直流，TX / RX 每单元一个移相器（`assumed.array_phase_shifter_power_mw`，新，15 mW），其余同单元件列；N = 1 逐位等于同台表的列。`PowerCoefficients.phase_shifter_w`（新字段，只有阵列行用）。
- `arraylink.required_training_snr_db(repetitions=, combining=)`、`repetitions_to_reach`、`transmit_sweep_reach_db`（新）；`sweep_time_s(repetitions=)`。`assumed.array_training_repetition`（新）：非相干累加，R 取 2 的幂到 256。R = 1 与原来逐位相同。
- 数：B 11be 80 × 4 的 pJ/bit 在 N = 4 / 16 / 64 是单元件的 ×1.8 / ×4.9 / ×11.9（358 → 4277）；EIRP 上限之后 PA 总直流保持约 3.3 W，N = 64 多出来的主要是移相器。TX 扫够到 MCS0 要 R = 4–16（N = 16）、64–256（N = 64，一个方向 16–111 ms）。
- ROADMAP：删优先级第 1 条与 B 的“功率列不知道阵列”，“训练到不了 MCS0 的边”换成“N = 64 的训练太长”（分层训练待做）。

### A2：拓扑 B 在 K = 4 的 CFO 丢包（2026-11-15）—— 引擎、预设与指纹不变；示例 11 多 B 行
- 示例 11 §2b：每个拓扑 A 的 K = 4 / 8 块后面加拓扑 B 同基准 × K 的行（同一前端实例、同样两种信道、每格 400 包），B 没有 MLO 预补偿。
- 数：B 11ac 20 × 4 在 3 dB 丢 0.5 / 1.0 %（flat / CR 替身），0 dB 丢 11 %；11be 80 × 4 只在 0 dB 丢 0.25–0.5 %；K = 8 不丢——与 A 关 MLO 同量。上限 MCS 在 10 dB 以上不丢，同台表与网格不动；付的是 MCS0 的灵敏度边。
- **被推翻的猜测**：A 在 0 dB 上 CR 替身少丢（27 对 46）不是估计器的性质，B 两种信道同是 45；记进 ROADMAP A1。
- `examples/derived.yaml` 加 A / B 两行丢包数的引用；ROADMAP 删优先级第 1 条与 A2 的对应待办，修 A3 里门限重量的耗时。

### C6：门限表加逼近，每个门限带 95 % 区间（2026-11-15）—— 引擎与指纹不变；门限、解码器上限与示例输出动
- `tools/measure_thresholds.py`：夹住 PER 1e-2 的两点续跑到 60 个错包或 3000 包（`--refine-errors` / `--refine-max-packets`，默认开），每个门限的 95 % 自助区间（`snr_at_per_ci`）写进 `per_thresholds.yaml` 的 `ci_db`；`--cache DIR` 按曲线落盘，被停的一次接着跑。全量 4 核约 2.3 小时（第一次在 2 小时后台上限处停在 70 / 79 条，从缓存跑完剩下 9 条）。
- `spec.per_threshold_ci_db(standard, bandwidth_hz, mcs)`（新）。**schema**：`per_thresholds.yaml` 多一个顶层键 `ci_db`，`cite` 写明逼近与区间。
- 数：78 个门限新减旧平均 +0.09 dB、标准差 0.22，旧表平均偏乐观 0.1 dB；区间中位宽 0.12 dB；11be MCS 1–9 各带宽门限彼此差 ≤ 0.27 dB（之前 ≤ 0.6，那是测量散布）。20 MHz 的 1024-QAM 碰到理想链自身的底板：MCS10 高 0.7–1.1 dB，MCS11 在 31.5–33.5 dB 之间 PER 停在 1–2.6 %，门限 33.50、区间 30.97–33.75（旧表 32.0）。
- 示例 05 / 06 的解码器上限复核也续跑到 60 错包，并打印实测与门限两边的区间（之前 1 dB 网格、不续跑，网格随预测移动时读数自己动 0.05–0.4 dB）。
- **被推翻的判断**：① “320 MHz 上 A 的解码器上限比 B 高一档（MCS6 对 MCS5），A 贵 2.1 倍”：A 的底板对 MCS6 的线只多 0.002 dB，门限移 0.01 dB 就落到 MCS5；现在两边同是 MCS5，A 贵 2.4 倍，而那一档在门限区间之内，两档都可能。② “关掉芯片的 DPD 解码器上限掉一档”：同一个 0.002 dB，现在两边都是 MCS5，DPD 换来的是 0.47 dB 所需 SNR。
- 动的数：拓扑 A 的 80 / 320 MHz 各行（含 × 4 数字升频、PA 旁路）解码器上限 MCS6 → MCS5，pJ/bit 2143 → 2411、765 → 862、764 → 860、旁路 424 → 477；零中频各行上限、速率、pJ/bit 不动；示例 02 一格（11be 320 × 16 校准后 MCS6 → 5）；示例 05 K = 16 的 MCS4 从 never 变成可达（预测 30.61、实测 31.65）；示例 08 灵敏度 0.1–0.2 dB；示例 10 拓扑 A 的上限一列 N ≤ 16 时 MCS6 → 5。合规口径一格不动。
- 测试：有门限就有区间、门限在区间内、宽度上限（中位 < 0.2 dB、最宽 < 1.2 dB，声明在 `ON_OWN_FLOOR` 的底板格另守“仍然宽”）；两种变异（区间不含门限、底板格变窄）都红，还原都绿。
- ROADMAP：优先级第 1 条（C6）与 C6 的第一条待办删掉；C6 加三条发现（20 MHz 1024-QAM 的底板、解码器上限踩在门限区间里的格、逼近只重读两次夹点）。

### C8 + C10：同台表只计底板里有的 DPD（2026-11-15）—— MCS 上限、底板与指纹不变（指纹不含功率列），pJ/bit 动
- 用户定：回退保持 7.5 dB，同台表不再计 60 GHz PA 的 DPD 功耗（底板取的是未预失真的 PA；预设回退上 wifitrx 的 DPD 步在 K ≤ 8 拿回 0–0.7 dB，换训练数据后中位 0）。
- `mmw60.power`：DPD 只在底板里有预失真器时计。零中频各行不计，写进 `omitted`（`power.NO_MMW_DPD`）；拓扑 A 计芯片自己的 DPD（新块 `chip_dpd`），芯片 PA 旁路或 `ifext.with_dpd=False` 时不计。**行为变化**：`PowerReport.blocks` 不再有 `dpd` 块，示例 04 / 同台表 markdown 的那一列改成 `c.dpd` / “chip DPD (A)”。
- 数：零中频各行少 355 pJ/bit（11ac 20 MHz；K = 32 少 474，11be 80 MHz 少 257–1026）；合规口径 11be 80 × 8 592 居首、11ac 20 × 32 794 第二、11be 80 × 4 926 第三，A 旁路 943 第四。**被推翻的判断**：“A 旁路芯片 PA 后比 B 省、全表第二”；320 MHz 上 A 对 B 现在贵 1.85 / 2.1 倍（合规 / 解码器口径，之前 1.35 / 1.6）；20 MHz 基准两个口径都是 K = 32 省。
- ROADMAP：优先级里的 C8 + C10 一条与 C8 / C10 里对应的待办删掉；ROADMAP A1 的芯片 PA 旁路一条改数。
- 测试：零中频不计、A 计芯片 DPD 且关 DPD / 旁路时不计、节点缩放跟着 `chip_dpd` 走；两个变异（去掉 `with_dpd` / 旁路条件、去掉“不计”一栏）都红。
- 顺带修了 main 上的旧问题：示例 09 的期望输出（缺 A × be_upclocked 一行，`liu2025.pa_obo_db` 的标签）、同台表灵敏度表的行数、`derived.yaml` 的取数模式。

### C12 与 A × be_upclocked 的 CFO 余量：示例 13、ideal+CFO 组、关 MLO 的丢包率（2026-11-15）—— 引擎、预设与指纹不变
- 示例 13（新）：用原文自己的 ideal 曲线把它 MCS4 的平台反推成损伤份额（8× −17.93、16× −18.20 dB），对本库字面工作点无噪声时的 −17.74 / −17.94 dB。平台不需要更狠的 PA：原文 ideal 的 16-QAM 要 19.7 / 19.0 dB，本库 flat ideal 16.00 dB，同样的失真压在前者上就封顶。另在本库链路上核对这个噪声样映射（MCS4 回退 8 dB 偏悲观 1.0 dB）。**被推翻的判断**：#36 与示例 12 那一轮的“PA 的有效工作点比字面读法狠”。
- 示例 00 加第六组 ideal+CFO（相噪 / PA 关，CFO 与估计器留着，即原文 ideal 的定义）：K = 4 三个 MCS 都 PER = 1，同原文；K = 8 / 16 对本库 ideal 只差 −0.20 … +0.09 dB，所以原文 ideal 的 16-QAM 门槛高 2.1–2.9 dB 与 CFO 无关（ROADMAP C12 只剩这一项）。`tools/external_check.py` 加一张 ideal+CFO 对原文 ideal 的表，K = 4 也比。期望输出：原有各行逐字不变，加 9 条曲线与一列。
- 示例 11 §2b（新）：A × be_upclocked 关 MLO 时 CFO 的丢包率，每格 400 包，越界与交接错分开计。11ac 20M × 4 在 3 dB 丢 0.5 / 1.0 %、0 dB 丢 11.5 / 6.8 %（flat / CR 替身），K = 8 不越界。**被推翻的判断**：“K ≥ 4 时芯片 L-STF 自己接得住”，AGENTS 铁律 3 与四篇专题文档改成 K ≥ 8。ROADMAP 加 A2“B 的 K = 4 CFO 丢包”。
- `run_curves(cache_dir=…)` 与示例 00 的 `--cache DIR`：每条曲线跑完落盘，键 = 规格 + 包源码摘要，长跑被停后接着跑，输出同一次跑完（曲线只由自己的配置定种子）。默认不开。
- ROADMAP 顶部加“当前优先级”一节（2026-11-15 排）。顺带修 main 上的旧问题：AGENTS 的 vendored 表数、`derived.yaml` 丢的一句引用、示例 00 加列后的取数模式；`derived.yaml` 加 ideal+CFO 一条。

### spec_sources#26：重新 pin 到 7aae876，`liu2025.*` 按刊出版、新表 `tg3c.*`（2026-11-15）—— 引擎、预设、示例输出与指纹不变
- 重新 pin spec_sources @ `7aae87681dcbacb8c0a369d7d2d922d21d56b5da`（它的 PR #27，答复本库发起的 spec_sources#26）。原来 8 个文件里只有 `data/liu2025.yaml` 变了，其余 7 个只换出处头里的 SHA；另 vendor 新表 `data/ieee802153c.yaml`（`tg3c.*`，Liu 的 [15] 与它的 PA 文件，4 条 spec），本库文档里点名的键可以由守卫核对。
- `liu2025.*`：18 条值不变、survey 改 spec；3 条按刊出版改值（Table I 的 16× 列 5 MHz、带宽到 2560 MHz；接收机那句 “…for CFO and used phase tracking only on the receiving end”）；新收 4 条。只有 `liu2025.per_target` 仍是 survey。本库代码读的 12 个键值不变。共享表 75 → 83 条（survey 39 → 18，spec 30 → 59，derived 6）。
- **被推翻的判断**：本节下面一条写的“0396 的 Ghorbani 拟合与 TGad EM 参数量级相近”（以及 `cairn/spec-sources.md` 里“像是同一颗 PA”）。spec_sources 复算：两组数在各自模型里位置不同，两颗 PA 的曲线也不同，0396 对 Liu 的 PA 没有约束。改在 `cairn/spec-sources.md`、`cairn/external-validation.md` §4 第 2 条、ROADMAP C4、示例 12 的说明文字（追加更正，不覆盖）。
- 本地表：`assumed.array_training` 改引 `liu2025.mlo_bf_training_statement`；`assumed.pn_apply_sides`、`assumed.pa_obo_reference` 补 [15] 的出处（`tg3c.pn_model`、`tg3c.pa_modified_rapp_shape`）。测试：vendored 表 6 → 7、“未核实”示例键换成仍是 survey 的 `liu2025.per_target`。

### Liu 2025 的 MCS4 平台：示例 12（信道 K 因子扫描）、读 [15]、spec_sources#26（2026-11-15）—— 引擎、预设与指纹不变
- spec_sources#26：请它按刊出版重读 `liu2025.*`（Table I 的 16× 列、接收机那句、Table II 可升 spec 的各行），并收 IEEE 802.15-06-0477 / 0396 的相噪与 PA 模型条目。本库发起，验收后由本库关。
- 读了 Liu 的 [15] IEEE 802.15-06-0477-01-003c 与它的 PA 文件 15-06-0396-01-003c（公开）：修正 Rapp 没给数；回退是相对 Psat 的输出回退，与本库一致；相噪建议 PSD(0) −87 dBc/Hz，−93 是示例之一；0396 的 Ghorbani 拟合与 TGad EM 参数量级相近。记在 `cairn/spec-sources.md`、ROADMAP C4。
- 示例 12（新）：K = 8、MCS 0 / 1 / 4，Table II 的损伤全开，CR 信道的 LOS K 因子 flat / 10 / 6 / 3 / 0 dB / 纯 Rayleigh，原文列从 `liu2025_fig4.yaml` 算；再在两条衰落信道上逐项关 PA / 相噪。
- 结论：没有哪个 K 因子同时给出“MCS0 / 1 陡、MCS4 停平台”——Rayleigh 的 MCS4 平台 0.106 与原文 0.105 对上，但 MCS0 / 1 从 0.5 到 0.05 要 7 dB 以上（原文约 1 dB）。衰落信道上的平台主要是 PA 的（理想 PA 时能到 1e-2）。**被推翻的判断**：同一天写的“原文 MCS4 的出入更像是信道 / 接收机”，改为 PA 的有效工作点在前（ROADMAP C12）。

### Liu 2025 刊出版：对外校验改对刊出版 Fig. 3（2026-11-15）—— 引擎、示例输出与指纹不变
- 用户提供了刊出版 PDF（IEEE Commun. Mag. 63(3) 69–75，doi 10.1109/MCOM.002.2400059；授权下载件，不进仓库）。**被推翻的判断**：本库按 arXiv v1 读、当作“有损伤”的 9 条曲线，在刊出版 Fig. 3 里是虚线的 ideal 组；实线的有损伤组另画（MCS0 约 4.6 dB、MCS1 约 7.9–8.1 dB，MCS4 到 31 dB 仍停在 PER 0.05–0.1）。
- `liu2025_fig4.yaml` 改成两组（`set: impaired | ideal`，MCS4 有损伤记 `floor_per`）；`tools/external_check.py` 本库四组对原文有损伤组、本库 ideal 对原文 ideal（K = 8 / 16；原文的 ideal 带着 CFO）；原文到不了 1e-2 的曲线只有本库也到不了才算一致。
- 结论：MCS0 / 1 上 flat 组最近（+0.5 … +0.7 dB），字面 +1.7 … +2.1，改进接收机 −1.3 … −2.5；MCS4 本库每组都到 1e-2、原文到不了——新的最大出入（ROADMAP C12）。更正前的“原文 PA 温和得多”“原文 = 近 AWGN + 字面 OBO”两条推翻（`cairn/external-validation.md` §4）。
- 刊出版与 arXiv 的其他差别记在 `cairn/spec-sources.md`（Table I 的 16× 列改 11ac 基准、接收机那句、PN / PA 模型引 802.15-06-0477、MLO 触发扇区扫描的原话）；spec_sources 的 `liu2025.*` 未改（要不要开 issue 等用户定）。
- 测试：读图两组的覆盖与平台、判决三态 + 平台 + ideal 的 K = 4 不比。示例 00 全量重跑，期望输出逐字不变。

### 拓扑 A × be_upclocked：只改数字基带的升频（2026-11-15）—— 已有的行与指纹不变
- 用户定：拓扑 A 只改数字基带也可以升频。芯片的 DAC / ADC、模拟、6 GHz 射频与它的 14 步校准都是原生信道的那一套，数字跑基准 PHY、时钟 ×K；K × 基准带宽必须是芯片的信道（20 … 320 MHz，取 `ieee80211be.n_sd` 的键）。`assumed.ifext_upclock`。
- 配置：`if_extender_60ghz(..., k=K)`；`Mmw60Config` 拒绝拓扑 A 的 `be` 配 K > 1 与越出芯片信道的 `be_upclocked`；`LinkSim` 去掉“拓扑 A 只能 K = 1”那一条。**行为变化**：拓扑 A 配 `be_upclocked` 现在能跑（之前一律拒绝）。
- 同台表：A × be_upclocked 从 n/a 变成已建，11ac 20 MHz × 4 / 8 / 16 与 11be 80 MHz × 4 四行；超出芯片信道的 K 是 n/a 行（`compare.NOT_A_CHIP_CHANNEL`），ay 的 n/a 说明改写。
- 示例 11（新）：同一 320 MHz 模拟信道上换基准 PHY 的表（附同带宽的拓扑 B）、关 MLO 的 CFO 表、同一颗芯片同一份校准的核对。
- 结论：上限不动（PA 限，MCS3），底板最多好 0.9 dB；11be 80 MHz × 4 与原生 11be 320 一样快（576 / 1297 Mb/s）、1708 对 1712 pJ/bit；K ≥ 4 时芯片自己的 L-STF 接住 2.42 MHz，MLO 预补偿变成可选（原生不开 MLO 整包坏）。
- 测试：`test_ifext.py` 三项（铁律 1 的信道约束、铁律 2 / 4 的同一颗芯片与校准、铁律 3 的 L-STF 捕获与 0 ppm 逐位相同），`test_laws.py` / `test_compare.py` 的矩阵与拒绝条件随之改写；示例 04 的已有行逐字不变。

### 里程碑 2：阵列层（2026-11-14）—— 预设一个单元，指纹不变
- vendor array_tx @ `5815c5a7ea43143fd58502d4894ac840b5b5fb86`（包名 `arraytx`）整包 135 个 `.py`，原样（它的 `data/`、`webui/` 资源不搬）；`vendor_check --strict` 249 个全 verbatim；清单、vendor 测试、策略说明与 CI 的 vendor-drift 作业（公开仓库，不用 token）带上新 pin。
- `frontend/array60.py`：`Array60`——arraytx 的几何与阵列因子，加上本库补的移相器量化（以第一个单元为参考、四舍五入）、逐单元静态误差、训练码本、EIRP 与接收阵列 SNR 增益；每个单元是共享前端的，两条拓扑同一个。一个单元（预设）即原单元件链路。
- `arraylink.py`：EIRP 上限下的逐单元工作点（PA 随之回退、更线性）、该点的底板与解码器上限、各 MCS 的最大路径损耗（拓扑自己的灵敏度）、MLO 触发的扇区扫描训练所需 SNR（非中心卡方闭式，测试对照逐音蛮力）、TX / RX 扫的预算与扫描时长。
- 配置：`ArrayConfig` 取代占位（`tx_nx/tx_ny/rx_nx/rx_ny`、间距、单元因子、移相器位数、导向、误差、码本）；`config.array_frontend()` 读新的 `assumed.array_*` 五条。两个 `configs/*.yaml` 的 `array:` 块随之改写。
- 示例 10（新）、`cairn/array-layer.md`（新）；`tests/test_array60.py` 7 项。
- 距离：路径损耗换算成视距距离时计入氧吸收 `assumed.oxygen_absorption`（15 dB/km 的估算，没有原文，ROADMAP B）；示例 10 §3b 有 0 / 10 / 20 dB/km 的灵敏度行。路径损耗本身不含它。
- 结论：N = 64 时 EIRP 上限把每单元压到 3.9 dBm（回退 10.7 dB），PA 单独 EVM −21.1 → −27.8 dB，三个方案的解码器上限各升一到两档；训练的瓶颈是对端单个单元接收的 TX 扫，N ≥ 16 时到不了 MCS0 的边（11be 80 MHz 基准差 2.7 / 8.9 dB，N = 16 / 64），上限 MCS 的范围内都够；2.56 GHz × N = 64 的移相器斜视平均 0.98 dB、最差音 3.36 dB。
- **验收**：指纹逐位不变；已有示例逐字不变。

### C7 推翻：校准里 DPD 成不成看训练数据，不看采集长度（2026-11-14）—— 预设与指纹不变
- `calcheck`：`scoring_config` / `upclocked_scoring_config` / `plain_config` 与 `run_cal_at` / `run_cal_on` 加 `waveform_seed`（训练与评分波形的随机数据，默认 0 = wifitrx 的默认，逐位不变）；`CalRun` 多 `dpd_kept`、`dpd_before_db`、`dpd_after_db`。
- 示例 03 灵敏度节加一张表：K = 1 / 32 × 8 / 32 个符号，各 24 组训练数据，DPD 写入几次、PA 输出的增益（平均 / 中位 / 最大）。写入比例 5/24、6/24、2/24、6/24，平均 0.41 / 0.43 / 0.12 / 0.26 dB，中位 0。
- ROADMAP：C7 “采集 8 个符号不够”删掉（只是 seed 0 的读数），统计并进 C8；C9 “预设还在用 WiFi 7 的梯子”按用户决定移到 E。`engineering-pitfalls.md`、`topology-b.md`、`assumed.cal_capture_symbols` 的说明加更正。
- **验收**：指纹逐位不变；示例 03 只在灵敏度节多出新表。

### 拓扑 A 消费共享接收前端：芯片前的 60 GHz LNA / 混频（2026-11-14，ROADMAP C9）—— 预设不变
- `ifext.MmwRxStage` 多一级 60 GHz LNA（`lna_gain_db` / `lna_nf_db` / `lna_iip3_dbm`）：共享前端的 `rx_front` 是 60 GHz 前端（`sourced`）时，取它的最高增益档当一级固定增益，芯片自己的梯子在后面做 AGC（`assumed.ifext_rx_front60`）。预设的 WiFi 7 梯子就是芯片自己那颗，不重复放，所以预设的数不动。
- `LinkSim`：拓扑 A 的 AGC 看 LNA 之后的电平；灵敏度（`rx_input_dbm_for_snr`）与镜像带噪声用 Friis 级联 NF；时域里 LNA 加输入参考的 kT·(F1 − 1/G1)，与芯片其后的 kT·F2 合起来正好是 Friis。LNA 的 IIP3 用 wifitrx 接收链同一个无记忆三阶项。60 GHz 观测回环从混频器进，不过 LNA。
- 示例 08 §5 改写：拓扑 A 换上查到的前端，灵敏度 −92.52 → −89.92 dBm（差 2.60 dB），与拓扑 B 同一换法相同；此前拓扑 A 差 0.00 dB。
- 铁律 2 的缺口（`architecture-invariants.md`）关掉；新测试 `test_law2_topology_a_consumes_the_shared_receive_front_end`：灵敏度随 NF 同拓扑 B、SNR 轴上 EVM 两种前端一致（去掉 LNA 噪声 → 红）、灵敏度用级联 NF（换回芯片 NF → 红）、观测回环不过 LNA。
- **验收**：指纹逐位不变；示例 04 / 06 逐字不变，示例 08 只有 §5 变。

### 拓扑 A：芯片 PA 旁路一档（2026-11-14，ROADMAP A1）—— 预设不变，同台表多一行
- `ifext.chip_pa_bypass`：IF 从芯片的混频器输出取，芯片 PA 断电（`assumed.ifext_chip_pa_bypass`；预设 False）。wifitrx 的交付序列在这条链上真跑（铁律 4）：校准耦合器跟着移到 PA 前，衰减减去实测的 PA 大信号增益（25.6 dB）；DPD 步不跑；tx_power 步只建表。只对 `chip: wifitrx` 有效，与 `chip_pout_dbm` 互斥。
- 功率列：旁路时去掉芯片 PA 一块，在“没计”里说明。`chip_facts` 多了 `pa_bypass` / `pa_bypass_gain_db`，旁路时 `pa_dc_w` 为 0。
- 示例 04 加一行：11be 320 MHz 的拓扑 A，芯片 PA 旁路。底板 / 上限不动；合规口径 1712 → 1200 pJ/bit（比拓扑 B 80 MHz × 4 的 1268 省，全表第二），解码器口径 765 → 538（B 487）。已有各行的数不变；灵敏度节因多一行，Walden 区间、频综 ×2 的排名、PA 回退与解码器裕量的行数跟着变。
- 示例 06 加 §5b：80 MHz 预设上旁路前后的校准读数、级间（−28.50 → −2.65 dB，仍是衰减）、上限与 pJ/bit（2143 → 1236，芯片 PA 原占 907）。
- **发现**：wifitrx 序列的 IIP2 耦合器衰减有 30 dB 的绝对下限，耦合器在 PA 前时顶住，`rx_iip2` 判失败（74.5 → 42.9 dBm）；测试守着这一条，ROADMAP A1 记着。
- **验收**：指纹逐位不变；新测试变异两处（功率列不去芯片 PA、建链不关 PA）都红，还原都绿。

### 拓扑 A 的固定 LO：pllsim 剖面放在 LO 频率上，加 ×9 一档（2026-11-14，ROADMAP A1）—— 预设的数不变
- **修正**：`model: profile` 的 LO 剖面原来对两条拓扑都放在载频上；拓扑 A 的固定 LO 在 f_c − f_IF = 54.0 GHz，配 pllsim 剖面时用的是 60.48 GHz 的 ×10 文件，IPN 高 0.95 dB。现在按 `Mmw60Config.lo_hz`（零中频是载频，拓扑 A 是 f_c − f_IF）放：`Frontend60.from_config`、`LinkSim`、拓扑 A 的 60 GHz 级、同台表与网格的解析相噪项都读这个频率。
- `Lo60.at(freq)`：同一个 LO 设计在另一频率上。1 极 1 零与 WiFi 7 剖面给在 LO 输出端、不带频率，返回共享实例本身（铁律 2 的同一对象不变）；pllsim 剖面按 `profile_at_carrier` 重放（整数倍；经过 ×N 块的文件只在自己的 f0 上用）。所以拓扑 B 建的共享前端交给拓扑 A 时，剖面落在 54.0 GHz 上。
- `LO_SCHEMES` 加 `fixed_lo_x9`（PLL 6.0 GHz）；pll_simulator@d67043e 的 ×9 剖面 `pllsim_wu19_x9_54p0g_floor150.yaml` 入库，本地表新增 `survey.clock_profile_wu19_x9`（本地 survey 3 → 4，合并表 137 → 138 条）。剖面经过的 ×N 与 `lo.scheme` 的倍频数不同时报错。
- 示例 06 §4 加一行：pllsim wu19 6.0 GHz ×9 到 54.0 GHz 的固定 LO。
- ROADMAP 清理：A1 的 pllsim 条目做完删掉；C4 删去已由 spec_sources 0.3.0 读到的 11-09/0296r16；C5 两条是结论不是待办，删掉（正文在 `cairn/topology-b.md` §被推翻的判断 2 / 3）；C10 末条（示例 09 汇编中位行重算）移到 E（用户定不做）。
- 示例 06 §4 的 pllsim 行：L(1 MHz) −99.4 dBc/Hz、IPN −34.0 dBc、相噪 ICI −28.1 dB（同 L(1 MHz) 的 1 极 1 零 −29.1，形状差 1 dB），上限 MCS6、324 Mb/s，与 −100 一行相同。
- **验收**：指纹逐位不变（预设与 `configs/*.yaml` 都是 1 极 1 零剖面）；新测试的三处调用点（60 GHz 级、同台表解析项、网格解析项）各变异一次都红、还原都绿；示例 06 只多两行，02 / 04 / 08 逐字相同。

### spec_sources 0.4.0：Asada Table I 读了 7 行原文，重新 pin（2026-11-14，mmw60_trx#27）—— 数不变，示例输出不变
- 重新 pin spec_sources @ `8e5f2e26bc2084d324aaaabea49fab18174ecaf8`（0.4.0，它的 PR #21）。8 个文件里只有 `__init__.py`（版本号）和 `data/pa60.yaml`（新增 7 条 spec，`pa60.eumc2011_table1` 只改 note）变了，其余 6 个只换出处头里的 SHA。
- 合并后的表 130 → 137 条，多的就是 7 条 `pa60.*`（Table I 的 [1] [2] [6] [9] [11] [13] [15] 行，读了原文）；其余条目的值与单位不变。
- 文档：`comparison-table.md` §8 补充“14 颗里只有一颗（9.0 dB）接近 11ad Rapp”的那颗是偏置不当（原作者自述），另有一行是 48 / 52 GHz 的数；`spec-sources.md` 改成 7 行已读原文、6 行仍二手；ROADMAP C10 把“汇编表是二手的”改成剩 6 行，并新记一条：示例 09 的“汇编中位形状”灵敏度行把这两行也算进了中位，要不要重算待定。
- **验收**：指纹逐位不变；`vendor_check --strict` 114 个全 verbatim；示例 02 / 04 / 08 / 09 逐字相同。

### spec_sources 0.3.0：TGad 评估方法学读成原文、别名退役，重新 pin（2026-11-13，mmw60_trx#25）—— 数不变，示例 09 一个标签变
- 重新 pin spec_sources @ `9a443ba73655591665df003bd9a863769cf81bdf`（0.3.0，它的 PR #8）。8 个文件里变了 6 个：`__init__.py` 版本号，`ieee80211.yaml`（9 条 `tgad_em.*` 由 survey 改成 spec、新增 4 条），另 4 张表删掉 `aliases:`；`reader.py`、`regulatory.yaml` 没变。
- 合并后的表 126 → 130 条，值与单位一个不变，9 条标签 survey → spec，未核实条目 51 → 42。示例 09 第 15 行打印的 `tgad_em.pa_rapp_p` 标签从 `[survey, unverified]` 变成 `[spec]`。
- 本地表 `assumed.pn_apply_sides`、`assumed.pa_obo_reference` 的说明指向新的原文条目（`tgad_em.pn_sides`、`tgad_em.pa_backoff_definition` / `pa_backoff_recommended_db`）：本库的取法与 TGad 原文一致；仍是 assumed，因为 Liu 本人没说。只改文字。
- 测试：0.2.0 的别名测试改成“17 个旧名现在是 KeyError；垫片的别名路径用一个人造别名守着（警告指向调用方、本套件里是错误）”。新增一条守卫：本地表 cite / note 里点名的键必须是现存的键（往说明里注入一个旧名时红、还原后绿；它读到 25 处引用）。
- ROADMAP C10 加一条：TGad 原文推荐的 OFDM 回退 8 dB 是配它自己那颗 PA 的，同一条工作点规则在那颗 PA 上要 10.0 dB。
- **验收**：指纹逐位不变；`vendor_check --strict` 114 个全 verbatim；示例 02 / 04 / 08 逐字相同，09 只差那一个标签。

### spec_sources 0.2.0：17 个键改名，重新 pin（2026-11-13，mmw60_trx#23）—— 数不变，示例 08 / 09 打印的 4 个键名变
- 重新 pin spec_sources @ `e573d4d99dcf0584b7245c4869aaaa8a84ada24c`（0.2.0，它的 PR #5）。8 个文件里 7 个变了：`__init__.py` 带上版本号，`reader.py` 去掉版本号，5 张表改键名并加 `aliases:`；`regulatory.yaml` 没变。
- 17 个前缀是来源标签的键换成新名（如 `survey.n_sd_11ac` → `ieee80211ac.n_sd`、`derived.pa60_rapp_p_asada_eumc2011` → `pa60.asada_eumc2011_rapp_p`，全表在 spec_sources CHANGELOG 0.2.0）。本库 42 处调用（13 个文件）、本地表 4 处文字（3 条 cite / note 与 `assumed.pa60_surveyed_pick` 值里的键名引用）跟着改；`examples/expected/` 里示例 08 三行、09 一行打印的键名变成新名。
- `mmw60.spec`：旧名经共享表的 `aliases:` 照样读到条目（`.key` 是新名），并发 `DeprecatedKeyWarning`（指向调用方），与 spec_sources 自己的读取器一致。pytest 的 `filterwarnings` 把这个警告变成错误：本库不留旧名，0.3.0 退役别名时无事可做。
- 删掉 `test_entries_a_downstream_library_reads_keep_their_keys_fields_and_values`：fmcw_radar 已迁完、不再 vendor 本库的表（spec_sources 在 #21 确认），这几条的消费者由 spec_sources 登记。换成一条别名测试：17 个旧名都读得到新条目、警告指向调用方、在本套件里是错误。
- **验收**：指纹逐位不变；`all_entries()` 仍 126 条，按改名表对应后 value / unit / source / quote / section 全同，cite / note 只在 spec_sources 登记的 3 条与本地 3 条文字里由旧名换成新名，本地 `assumed.pa60_surveyed_pick` 的值里一个键名引用换成新名；`vendor_check --strict` 114 个全 verbatim。

### 规范 / 文献数字表迁到共享库 spec_sources（2026-11-13，mmw60_trx#21）—— 只搬家，指纹不变
- vendor spec_sources @ `d7b4d1eb510617d69784622c593c8ed31ab32b8b`（它的 PR #1）：`__init__.py`、`reader.py` 与 6 张表（`liu2025`、`ieee80211`、`regulatory`、`frontend60`、`pa60`、`energy`），放在 `src/mmw60/vendor/spec_sources/`，每个文件两行出处头，原样不改。
- 本地 `data/spec/survey.yaml` 删掉迁走的 63 条（spec 10、survey 48、derived 5），剩 62 条（assumed 56、derived 3、survey 3）；表头改写。合并后的表 126 条 = 62 本地 + 64 共享（共享表新增 `isolation.tx_rx_tue2018_no_ebg_min_db`）。
- `mmw60.spec` 改成薄垫片：公开名字一个不少，`SpecNumber` / `SOURCES` 用共享库的（字段、顺序、默认值、校验逐字相同），`all_entries()` 合并两张表、同一个键出现两次报错，新增 `ref()`。Fig. 4、LDPC、PER 门限三组不动。
- 工具：`tools/vendor_check.py` 也核 `*.yaml`，清单的 pins 从文件头读（不再写死）；`tools/example_drift.py::spec_values` 连共享表一起读。`pyproject.toml` 的 package-data 加共享表；CI 的 vendor-drift 加 spec_sources 的 checkout（公开库，不要 token）。
- 测试：`test_spec_sources.py` 的两条 grep 守卫换成“每张表、四个标签都数，`audit_tags` 干净”（往本地表注释里注入一个标签字串时红、还原后绿），加一条“本地表只剩该剩的”；`test_vendor_check.py` 认两个 pin，加一条“共享表被当代码一样逐字核对”（拷贝的表是 verbatim，改一个数是 DRIFT）。
- **验收**：数值指纹逐位不变；迁移前后 `all_entries()` 的 125 个旧键 8 个字段的 `repr` 逐条相同，只多 1 条；`vendor_check --strict` 114 个文件全 verbatim（wifitrx 106 + spec_sources 8）；示例输出不动。
- 发现：迁移前本地表 `grep -c "source: spec"` 得 11、实际 10 条（D4 一段注释被多数一次），旧守卫只数 survey 与 assumed，没发现；现在每个标签都数。

### PA 工作点按 EVM 限值定；示例 03 / 08 在工作点上校准（2026-11-13）—— **numbers-move**（示例 02–09）
- 拓扑 A / B 预设的 PA 回退从 Liu 的 8 dB 改成**从 Psat 7.5 dB**（平均输出 6.6 → 7.1 dBm，P1dB 之下 2.9 dB）。规则是新的 `assumed.pa60_operating_rule`：PA 单独在 OFDM 样的高斯包络上 EVM 刚好到 −21 dB（802.11ad 16-QAM 的发射 EVM 限值）的回退。读法取自新读的 `pa60.wu_isscc2015`（spec）：60 GHz 收发机按“TX EVM 碰到 −21 dB 时的平均输出”给 Pout。数是 `derived.pa60_obo_at_evm_limit_db`（算出 7.457）。ROADMAP C10 的回退口径问题关掉。
- 新增 `frontend.grid.obo_for_isolated_evm(pa, evm_limit_db, …)`：PA 单独到某个 EVM 的最小回退（单调求根）。`config.tgad_em_pa(cfg)` 现在连回退一起放回旧的（11ad 形状 + Liu 的 8 dB）。Liu 的预设不变，**指纹逐位不变**。
- 示例 03 / 08 的校准改在预设工作点上跑（`run_cal_at(obo_db=fe.obo_db)`），不再跑在 wifitrx 的默认驱动上（ROADMAP C8 最后一条关掉）。示例 03 每列打印落点，并留一行默认驱动的对照。`derived.irr_after_cal_measured_db` 重导（57.3 / 55.9 / 53.4 / 51.9 / 48.1 / 40.2 dB）。
- 示例 09：两颗 PA 各自的回退分开打印；§2 加“工作点规则”一节（每种形状的规则回退、去掉 AM/PM、种子散布、Wu 那篇的额定点）；§4 的回退里加上预设的 7.5 dB。
- 测试：`tests/test_pa60.py` +3（规则复算、求根函数的单调与不可达、示例 03 每列落在预设回退上——变异成 6.92 dB 时红、还原后绿），预设与 `tgad_em_pa` 的断言改成新回退。`test_pamemory` 的 K = 32 慢测试改钉在示例 07 扫描的 8 dB 点上（7.5 dB 上匹配间隔比随信号缩放差 1.2 dB，原断言 < 1.0 不成立；那是 DPD 的崖口）；预设回退要在扫描网格上的断言改成成员测试。`test_thresholds` 的 c4 断言改成不等式。
- **动了什么**（详见 `cairn/LOG.md`）：PA 项 −22.1 → −21.1 dB。网格（示例 02）0.32 GHz 的四格 MCS3 → MCS2。同台表合规上限 11be 80 MHz × 4 MCS3 → MCS2，解码器上限 K = 1 @6 GHz 11be 80 MHz MCS6 → MCS5，2.56 GHz 行校准后的两列各降一档，其余行上限不动。7.5 dB 在 wifitrx DPD 的崖口：K = 8 上 DPD 拿回 0.0 dB（8 dB 时 2.0 dB）。示例 03 的 K = 8 回环 / 仅发 −21.0 / −20.4 → −22.1 / −21.4 dB。

### 拓扑 A / B 的预设换成测量的 60 GHz PA（2026-11-12）—— **numbers-move**（示例 02–09）
- `zero_if_60ghz`（以及建在它上面的 `if_extender_60ghz`、`wifi7_chain_k1`）的 PA 换成 `assumed.pa60_surveyed_pick`：Psat 14.6 dBm、增益 23.2 dB、峰值 PAE 16.3 %、Rapp 平滑度 1.286（P1dB 在 Psat 下 4.6 dB）。回退不变（Liu 的从 Psat 8 dB，平均输出 6.6 dBm）；AM/PM 仍是 11ad 的。`liu2025_table2`（示例 00 / 01、数值指纹的两份配置）不换，**指纹逐位不变**。
- 新增 `config.tgad_em_pa(cfg)`：把换之前的 PA（11ad 形状、假设的 15 dBm / 20 dB / 20 %）放回去，作灵敏度行；示例 09 改成“11ad EM 对预设”。
- `derived.irr_after_cal_measured_db` 按新的示例 03 重新导出（56.3 / 56.8 / 52.9 / 50.9 / 47.6 / 38.5 dB）。
- 示例 07 里描述预设 PA 的那句改成按前端实际的 P1dB 打印；`pamemory` 的模块说明同步。
- 测试里写死旧 PA 数字的几处改成读规范条目或新值（`test_compare`、`test_frontend`、`test_thresholds`、`test_pa60`），守的东西不变。`test_pamemory` 里 K = 32 那条慢测试原来在 wifitrx 的默认驱动上比两种记忆规律（落在不同回退上），改成在预设回退上比，与示例 07 一致；读数就是示例 07 回退 8 dB 那一行（−25.3 / −22.8 / −25.2 dB）。
- **动了什么**（详见 `cairn/LOG.md`）：同台表 ≤ 320 MHz 的行从 PA 限 MCS2 变成 PA 限 MCS3，640 MHz 的行改由 IQ 镜像限；解码器上限 K = 4 MCS4 → 5、拓扑 A（320 MHz）MCS4 → 6，K ≥ 8 不动。示例 03 / 08 的校准读数变差，原因是它们跑在 wifitrx 的默认驱动上，换 PA 后那个驱动离压缩近了 3.8 dB（ROADMAP C8）。

### 60 GHz PA 对照原文：`config.surveyed_pa`、示例 09（2026-11-12）
- 读了三篇 60 GHz CMOS PA 的原文（东工大 65 nm，作者实验室站点）。规范条目 +6：`pa60.asada_eumc2011`、`pa60.wu_asscc2012`、`pa60.ning_elex2011`、`pa60.eumc2011_table1`（spec，带引文）、`derived.pa60_rapp_p_asada_eumc2011`、`assumed.pa60_surveyed_pick`；`rx60.comm_asada2011` 补了发射侧三个数。未核实条目数不变（51）。
- **配置 schema 增加字段** `frontend.pa.rapp_p`（Rapp 平滑度，None = 11ad 的 0.81）。`Frontend60` 与 behavioural 路径都读它。`config.surveyed_pa(cfg)`：Psat / 增益 / 峰值 PAE 取一颗测量的 PA，平滑度由它的 Psat − P1dB 算出；回退与参考点不动。
- 示例 09（新）：测量的 PA 与预设并排；两种形状的 PA 单独 EVM 对回退（从 Psat / 从 P1dB 算）；功耗列的效率规律对照；wifitrx 的 DPD 步在两种 PA 上拿回多少；同台表 11be 80 MHz 行换 PA 后的解码器上限、速率、pJ/bit、限制项。
- **发现**：预设的 Psat 在测量范围里，偏的是形状（P1dB 在 Psat 下 9.5 dB，测量中位 3.3 dB）。换成测量的形状，K ≤ 4 与拓扑 A 升一到两档 MCS，K ≥ 8 不动。**推翻**上一条 C9 里“Asada 的发射机比本库假设的 PA 小很多”：那是收发机的发射输出，不是 PA。
- `tests/test_pa60.py`：+9。预设不动，指纹不变，示例 00–08 的输出不变。

### 规范表有了下游：记下被 fmcw_radar 消费的条目，并加一条守卫（2026-11-12）
- fmcw_radar（0.2.8）vendor 了 `spec.py` 与 `data/spec/survey.yaml`，按条目读 `rx60.radar_iwr6843`、`rx60.radar_iwr6843_fig7_2`、`isolation.tx_rx_tue2018`，加载时核对数值相等。`cairn/spec-sources.md` 新增“被下游消费的条目”一节。
- `tests/test_spec_sources.py`：+1，守着这三条的键、字段、数值与 `spec.py` 的公开名字。**以后动它们要在这里写明并同步改这条测试。**
- 只有文档与一条测试；代码、数字、指纹都不动。

### 接收压缩点分成两个面；删掉被撤回的天线条目 —— D4 的更正（2026-11-12）
- 起因：fmcw_radar 在 mmw60_trx#14 上读了原文后更正（AN600 里没有天线增益；TI 手册把接收压缩点分成带内 / 带外两个量），并请本库把压缩点给成两个字段。
- **公开签名变化**（上一条刚加的面，还没有下游消费）：`RxFront60.p1db_in_dbm` 改名 `p1db_inband_dbm`；新增 `RxFront60.p1db_oob_dbm`（基带高通之前的输入压缩点，None = 未指定）、`RxFront60.p1db_inband_by_gain()`；`describe()` / `faces()` 的键 `rx_p1db_in_dbm` 改成 `rx_p1db_inband_dbm`，新增 `rx_p1db_oob_dbm`。**配置 schema 增加字段** `frontend.rx_front.p1db_oob_dbm`（链路不消费）。
- `Frontend60.leakage_budget()`：`margin_to_p1db_db` 拆成 `margin_to_p1db_inband_db`（全双工的读法）与 `margin_to_p1db_oob_db`（雷达的读法；前端没给带外压缩点时是 None，不拿带内的数顶替）。
- 规范条目：新增 `rx60.radar_iwr6843_fig7_2`（spec，读图：NF 与带内 P1dB 随增益）；删除 `survey.antenna60_bgt60_an600_dbi`（提供方撤回）；`isolation.tx_rx_tue2018` 的备注里转述对方读正文的结果。未核实条目 52 → 51。
- 示例 08：§3 改成两个压缩点各自的余量，通信前端的带外一列写“未指定”；§4 去掉三行。
- **结论更正**：上一条里“雷达芯片的压缩点比通信前端高 17.6 dB，是两类前端的差别”不成立，那是带内对带外。同一种量法（带内）下只差 5.6 dB。
- `tests/test_frontend_faces.py`：+3（两个压缩点互不顶替、带内压缩点随档位、被撤回的条目不在表里）。预设不动，指纹不变，示例 00–07 的输出不变。

### 前端的三个面：接收前端、收发隔离、发 / 收天线增益 —— ROADMAP D4（2026-11-12）
- 起因：fmcw_radar 的消费清单（mmw60_trx#14）。三样都加在共享的 `Frontend60` 上，不为雷达改接口形状；倍频器底噪不进（雷达读剖面文件）。
- `config.RxFrontConfig`（`frontend.rx_front`：`wifi7_ladder` | `anchored`，`nf_db` / `iip3_dbm` / `gain_db`）、`FrontendConfig.antenna_gain_rx_dbi`（None = 与发射同一副天线）、`FrontendConfig.tx_rx_isolation_db`（None = 未指定）、`config.surveyed_frontend(cfg)`（把三个面换成查到的一档）。**配置 schema 增加了字段**，默认值就是原来的行为。
- `frontend/rxfront.py`（新）：`RxFront60`。`wifi7_ladder` 是 wifitrx 的 `DEFAULT_LNA_STATES` 原样（`sourced = False`）；`anchored` 把这张梯子整体平移，使最高增益档读到给定的 NF / IIP3 / 增益，换档电平按 wifitrx 自己的平衡点规则移动。面：`gain_db`、`nf_db`、`iip3_dbm`、`p1db_in_dbm`、`state_for(p_in)`。
- `Frontend60`：`rx_front`、`antenna_gain_tx_dbi`、`antenna_gain_rx_resolved_dbi`、`shared_antenna`、`tx_rx_isolation_db`、`tx_leak_at_rx_dbm()`、`leakage_budget()`、`faces()`。`describe()` 的形状不变。预设下接收链不传梯子（仍是 wifitrx 自己的默认），数字逐位不变。
- 规范条目 +11。**本库第一批 `source: spec` 条目（4 条，读过原文、带引文）**：`rx60.comm_asada2011`（A-SSCC 2011 论文）、`rx60.radar_iwr6843`（TI 数据手册 §7.9）、`isolation.tx_rx_tue2018`（IEEE TAP 2018 的摘要）、`dmg.rx_max_input_dbm`（ITU-R M.2003 2012 年版 §2.4.6）。另有 4 条 survey 只读到搜索摘要（未核实，只作灵敏度档），3 条 assumed（梯子形状、IIP3 到 P1dB 的 9.6 dB、基准档取哪几个数）。
- 基准档：接收增益 27 dB、NF 6.1 dB、IIP3 −20 dBm、发 / 收天线各 2 dBi（同一颗通信收发机，按“通信文献为主”），隔离 20 dB。雷达芯片只作对照。
- 示例 08（新）：三个面预设对查到的一档；接收 NF 五档的灵敏度 / SNR 轴上的链路 EVM / 校准读数；泄漏预算（隔离 20 / 25 / 40 dB）；天线增益对 EIRP 限值与可承受的路径损耗；拓扑 A 不消费接收面。每个数字后面标着条目名与 `[spec]` / `[survey, unverified]` / `[assumed]`。
- `tests/test_frontend_faces.py`：+17（预设不动、梯子平移、换档电平对着 wifitrx 的 `rebalance_thresholds` 核、P1dB 与链路里的三次项一致、NF 对灵敏度与 EVM、泄漏预算、两个天线字段、基准档只由规范条目组成、读过原文的条目带引文、配置校验）。
- 指纹不变，示例 00–07 的输出不变。

### PA 记忆的代价按回退读：示例 07 改以回退扫描为主表（2026-11-11）
- `pamemory`：`run_many`（同一行只跑一次，可多进程，数字与进程数无关）、`row_key` / `study_keys` / `cost_keys` / `sweep_keys` / `sweep_points`、`backoff_for_evm`（EVM 达到目标所需的最小回退，格点间线性插值）、`backoff_penalty`（两种记忆规律在同一 EVM 上各要退多少、差多少）。`study` / `cost_rows` 多一个 `jobs` 参数。
- 示例 07：新增“DPD 后 TX EVM 随回退”的扫描（K = 8、32）与“达到 −25 / −27 dB 要退多少”的表；记忆快慢的灵敏度改成按回退代价报；预设回退上的全表保留，但注明它在崖上。`--jobs` 默认最多 4 个进程。
- 规范条目：`assumed.pa_memory_obo_sensitivity_db` 换成 `assumed.pa_memory_obo_sweep_db`（细格点）、`assumed.pa_memory_obo_sweep_coarse_db`、`assumed.pa_memory_target_evm_db`。
- **结论更正（第三版）**：记忆按秒固定（12.5 ns）的代价是多退 0.5–2.3 dB（K = 8：1.6 / 2.3 dB；K = 32：0.5 / 0.6 dB），不是上一条写的“EVM 差 4.1 / 5.8 / 0.6 dB、隔 8–16 个样本最糟”。预设的 8 dB 回退在 DPD 的崖上，单点上的 EVM 差读到的是两条崖的间距。
- `tests/test_pamemory.py`：+3（插值、进程数无关、崖与回退代价的慢测试），去掉一条按旧结论写的慢测试。只动 `pamemory`、示例 07 与文档；其余示例输出与指纹不变。

### 重新 pin wifitrx@7b8d08e（0.7.40）：DPD 步留观测最好的一轮，`ScaledPA` 稳态定标（2026-11-11）
- `src/mmw60/vendor/wifitrx/` 重新同步到 `7b8d08eb9f11e426f9c99e079ebcbe06c2c64a02`（106 个文件 verbatim，3 个正文有变化：`cal/dpd_cal.py`、`pa/scaled.py`、`__init__.py`）。两处都是本库在 wifi_trx_cal#5 验收时报告、对方修掉的（B40、B41）。里程碑 0 指纹逐位不变。
- `pamemory.memory_pa`：去掉“在逐样本的 PA 上取定标再换模型”的绕法。
- `ifext.IfExtender.train_dpd_mmw`：不再循环 `n_iter` = 1 … N；调一次 `calibrate_dpd`（它自己留最好的一轮），再把它留下的与芯片上原有的预失真器在同一输出功率下比。**`dpd_mmw` 的键变了**：`observed_by_pass_db`、`kept_pass`、`evm_fitted_db` 取代 `evm_by_iterations_db`。
- **numbers-move**（示例 03、04、06、07；00 / 01 / 02 / 05 不变）：凡是旧版“开了 DPD 反而更差”的格都回到不差于不开的水平。示例 03 的 640 MHz 列最终 EVM −19.3 → −22.8 dB；示例 06 整套序列搬到 60 GHz 观测上的 DPD −14.1 → −21.7 dB；示例 04 只有拓扑 A 三行小动，MCS 不变。
- **结论更正（示例 07）**：上一条写的“记忆按秒固定时预设回退点上 DPD 基本失效，匹配间隔只在回退 ≥ 10.5 dB 的 K = 32 上赢”有一半是旧版 DPD 步写入发散的第 2 轮造成的。现在：K = 4 / 8 / 32 的代价 4.1 / 5.8 / 0.6 dB（原 7.3 / 6.0 / 3.2）；K = 32 上匹配间隔在预设回退上就追得上（−25.2 对 −25.8 dB）。代价由 PA 的抽头隔多少个样本决定，8–16 个样本最糟。

### 重新 pin wifitrx@da37888（DPD 抽头间隔透传）；PA 的电记忆研究 —— ROADMAP D3（2026-11-11）
- `src/mmw60/vendor/wifitrx/` 重新同步到 `da37888ab16f6a5f34d1d0f3d329a4b857b5f37b`（0.7.38；106 个文件 verbatim，9 个正文有变化：PA 模型更新到 PA_DPD@02ca433，`calibrate_dpd` / `run_full_cal` / `dpd_tracking` 可传抽头间隔）。pin 四处一起改。里程碑 0 指纹逐位不变，已有示例的输出不变。
- `src/mmw60/pamemory.py`（新）：带电记忆的参考 PA 进拓扑 B 的链路。`memory_pa`（按前端的增益 / Psat 定标；`fir_fs` 给定时抽头按秒固定，不给时随信号缩放）、`run_row` / `study` / `cost_rows`（wifitrx 的校准序列在该 PA 上真跑，DPD 关 / 各抽头间隔）、`candidate_spacings`、`best_spacing`。
- `calcheck.run_cal_at`：`pa=`（换发射 PA）、`dpd_tap_spacing=`（透传到 wifitrx 的 DPD 步，`CalRun.dpd_tap_spacing` 记的是该步自己写下的值）、`obo_db=`（把最终 EVM 检查放到指定的输出回退上：先修 VGA，落点不对就带修正重跑整套序列，`CalRun.passes` / `pout_dbm`）。默认参数下行为不变。
- 示例 07（新）：K = 4 / 8 / 32（11be 80 MHz 基准）× 两种记忆规律 × DPD 关 / 四个抽头间隔，全部在预设回退 8 dB 上；回退灵敏度（10.5 / 13 dB）；记忆快慢的灵敏度（抽头 12.5 / 3.125 / 0.78 ns）。
- 规范条目 +5，全是 assumed：`pa_memory_model`、`pa_memory_fir_fs_hz`（80 MS/s）及其灵敏度档、回退档、DPD 抽头间隔候选。预设与同台表不变（PA 仍是无记忆的 Rapp）。
- 数字：记忆按秒固定（12.5 ns）时，回退 8 dB 上 DPD 后 TX EVM 最好 −18.6 / −21.5 / −22.7 dB（K = 4 / 8 / 32），随信号缩放 −25.9 / −27.5 / −25.9 dB；匹配的抽头间隔只在回退 ≥ 10.5 dB 的 K = 32 上赢。
- `tests/test_pamemory.py` 新增（4 项快 + 2 项慢）。

### 重新 pin 两个上游：wifitrx@96078aa 的评分波形、pll_simulator@d67043e 的 ×10 剖面 —— ROADMAP D1 / D2（2026-11-11）
- `src/mmw60/vendor/wifitrx/` 重新同步到 `96078aa9438c590a24d13959472263ec5f9ab623`（0.7.37；106 个文件 verbatim，7 个文件的正文有变化），pin 在 `tools/vendor_check.py`、`tools/vendor_manifest.json`、`tests/test_vendor_check.py`、CI 四处一起改。里程碑 0 指纹逐位不变。
- `calcheck.upclocked_scoring_config`：没有标准导频表的带宽（640 MHz、2.56 GHz）用基准波形 × K 评分（基准的音与导频原样，音距 × K；靠 wifitrx 新的 `TonePlan(..., pilots=)`）。示例 03 原先 skipped 的两列跑出最终 EVM；
  `CalRun.final_views` 带出 wifitrx 最后一步的回环 / 仅发 / 仅收三个视图；采集长度成为显式参数（`n_symbols`，`assumed.cal_capture_symbols` = 8）并有 32 符号的灵敏度行。
- `impairments/phase_noise.py`：`load_clock_profile` 读出 `multiply_by` / `f_in_hz` / `floor_dbchz` / `spur_rejection_db`；`profile_at_carrier` 只接受整数的 f_c / f0（`profile_ratio`），带倍频器的文件只在自己的 f0 上用，非整数比与分频报错。**行为变化**：原先任意比值都按 20·log10 平移。
- 四个剖面文件入库（`data/clock_profiles/pllsim_wu19_x10_60p48g_floor{160,150,140,130}.yaml`，pll_simulator@d67043e 的 CLI 在本地生成）；规范条目 +4（`survey.clock_profile_wu19_x10`、`assumed.lo_multiplier_floor_dbchz`、`assumed.lo_multiplier_spur_rejection_db`、`assumed.cal_capture_symbols`），`assumed.lo_multiplier_law` 改写。
- **numbers-move**（示例 03、04）：示例 03 的 640 MHz / 2.56 GHz 两列整套换了激励，最终 EVM −19.3 / −26.0 dB，两列其余各步的数也动了（K = 1 / 4 / 8 / 16 四列不动）；示例 04 §5 的 pllsim 行从非整数的 ×9.672 换成 ×10 剖面（IPN −33.2 → −33.0 dBc，相噪 ICI 动 0.2–0.3 dB，MCS 上限不动），多三行底噪灵敏度；`derived.irr_after_cal_measured_db` 的 640 MHz / 2.56 GHz 两档改为 46.5 / 37.9 dB（同台表没有一格因此改变）。
- `tests/test_calcheck.py` 新增（5 项，含“640 MHz 的最终 EVM 是评分出来的，不是 skipped”，已做变异验证）；`tests/test_compare.py` +1（整数倍守卫）。

### 拓扑 A 的 DPD 结论更正：间接学习的迭代次数（2026-11-11）
- `IfExtender.train_dpd_mmw`：60 GHz 观测回环上的 DPD 不再只跑 wifitrx `calibrate_dpd` 的默认 2 次迭代，而是 1 … N 次各训一次，每个候选放回同一输出功率、在同一观测通路上读 EVM，
  连同芯片上原有的预失真器留最好的；`IfExtConfig.dpd_max_iterations`（`assumed.ifext_dpd_max_iterations` = 2）。候选之间的比较改在同一条件下做（第一版的基线带着固定 LO 的相噪，候选不带）。
- **更正（numbers-move，示例 06 §3）**：A1 写的“预设 8 dB 回退上观测回环值 0 dB、ILA 发散”是迭代 2 次造成的。迭代 1 次：回退 6 / 8 / 10 / 12 / 14 / 16 dB 处观测回环值 0 / +1.3 / +6.2 / +9.5 / +9.7 / +8.8 dB。
- 上游往来记入 ROADMAP D 节：pll_simulator#71 已落地并关闭（`d67043e`），PA_DPD#4 已落地并验收通过（`02ca433`，issue 留到链条走完），wifi_trx_cal#4 的正文需求已落地（`96078aa`）。本库的重新 pin 都还没做。
- `tests/test_ifext.py`：守护测试改为“留最好的一次迭代，且不比芯片上的差”。

### 拓扑 A：IF 延伸 —— ROADMAP A1（2026-11-11）
- `src/mmw60/ifext.py`：`IfExtenderTx` / `IfExtenderRx`（wifitrx `TxChain` / `RxChain` 的子类，60 GHz 级显式加在父类调用之后 / 之前，级关掉时逐位等于父类）；
  间级电平、IF 带通（Chebyshev-I 低通等效）、固定 LO 混频、共享 `Frontend60` 的 60 GHz PA；频率规划 `if_plan`；芯片按 wifitrx 自己的配方随机化并跑完 `run_full_cal`（铁律 4）；DPD 可在 60 GHz 观测回环上重训，比不过已有的不写入。
- `impairments/cfo.py::MloCfo`（铁律 3 的 A 接法）：sub-7 链路的 CFO 估计 × f_c / f_sub7 预补偿，残差 = 估计误差 × 频率比，估计器真跑；ppm = 0 时整项关掉。
- 配置：`topology: if_extender` 可运行（`if_extender_60ghz` 预设），`LoConfig.if_hz`、`IfExtConfig`、`frontend.model: if_extender_chain`；9 个 assumed 条目（IF、LO 方案、滤波器、镜像抑制、芯片 seed / 过采样、MLO 的 sub-7 链路、同源晶振）。**schema 变化**：`Mmw60Config` 多一个 `ifext` 块，`LinkSim` 对拓扑 A 不再抛 `NotImplementedError`。
- 同台表：拓扑 A 的行接入（`compare.PENDING` 里去掉那格），解析底板多“芯片残差”“芯片 LO”两项，功耗多“芯片 PA 当驱动级”一块、每端两个频综；示例 04 加拓扑 A 在 320 MHz 上的一行。
- 示例 06：频率规划、逐步校准（芯片耦合器 / 60 GHz 观测回环）、有无观测回环的 DPD、MCS 上限随 LO 相噪（对 `EvmBudget`）、级联回退、CFO、假设的灵敏度、PER 复核。
- **更正（numbers-move，示例 04 的 EvmBudget 列）**：`compare._pn_terms` 把 wifitrx 单边带口径的 IPN 当相位方差，少了 2 倍；A3 记下的“EvmBudget 乐观 3–4 dB”里 3.0 dB 是这个错。改正后每行 EvmBudget − 底板 = 0.0 dB。
- 数字：拓扑 A 11be 80 MHz 链路 EVM −18.2 dB、解码器上限 MCS4；同样 320 MHz、865 Mb/s 上 A 1127 对 B 628 pJ/bit；60 GHz 观测回环的 DPD 在回退 12 / 14 / 16 dB 值 +5.8 / +8.2 / +7.1 dB，在预设的 8 dB 上值 0；LO 扫描 EvmBudget 与时域差 ≤ 0.23 dB。
- `tests/test_ifext.py` +11；`test_laws.py` / `test_compare.py` / `test_examples.py` 跟着“拓扑 A 已建”更新。里程碑 0 指纹不变。

### 接收机精度 —— ROADMAP C1–C3（2026-11-11）
- C1 `rx/tracking.py::smoothed_cpe`：导频公共相位跨符号 MMSE 合并（窗内留一平均 + 按导频残差自己量出的收缩系数，残余 CFO 斜坡先去后加）；`RxConfig.cpe_window_symbols`，1 = wifitrx 逐符号估计（逐位相同）。
- C2 `rx/tracking.py::auto_smooth_span`：信道估计平滑跨度逐包从估计自己的音间自相关选（指数时延谱模型定 1 音还是 3 音，再宽看实测偏差）；`RxConfig.ce_smooth_auto / ce_smooth_max_tones`。
- C3 `per_sweep(refine_errors=…)` 把夹住目标 PER 的两点续跑到固定错包数，`snr_at_per_ci` 给 bootstrap 95 % 区间；`tools/external_check.py` 的判决三态（within / OUTSIDE / 分不出）。
- 预设：`zero_if_60ghz` 用改进的一档（`config.improved_rx`），`liu2025_table2` 保留里程碑 0 的接收机（对外校验与指纹钉在它上面，指纹 68 值逐位不变）。两个新 assumed 条目（窗 17 符号、跨度上限 9 音）。
- `per_thresholds.yaml` 用改进接收机重量（numbers-move）：11ac 20 MHz 降 1.0–2.8 dB，11be 降 0.1–2.1 dB；`decoder_floor_db`：未校准的解码器上限从解析底板与时域 EVM 中较差的一个起算。
- 数字：示例 00 改进接收机比里程碑 0 的好 2.7–3.7 dB；同台表最好的一行从 11be 80 MHz × 4（865 Mb/s、628 pJ/bit）变成 × 8（1729 Mb/s、467 pJ/bit）；2.56 GHz MCS0 的 PER 1e-2 点 5.16 → 0.60 dB。示例 00 / 02 / 04 / 05 的期望输出随之更新。
- `tests/test_tracking.py` +10、`test_thresholds.py` +1；非慢测试 133 → 144。ROADMAP 删 C1–C3，加 C6（过程中发现的三条）。

### 上游需求转交（2026-11-10）
- ROADMAP D1–D3 已作为 issue 交给 wifi_trx_cal#4、pll_simulator#71、PA_DPD#4，D 节加链接；D3 关于 `ReferencePA` 记忆的措辞按源码更正（固定抽头、无 `fs` 参数）。只改文档。

### 解码器上限列 —— ROADMAP A3 剩余项（2026-11-10）
- `tools/measure_thresholds.py` → `data/spec/per_thresholds.yaml`（source derived）：本库接收机在理想零中频链上 4096 B 包 PER 1e-2 的门限，11ac 20 MHz MCS 0–8 与 11be 20–320 MHz MCS 0–13 共 79 条曲线（约 16 分钟 / 4 核）。为什么：A2 证明“底板比 TX EVM 要求低 3 dB”的合规口径比解码器容忍度保守约 2 档，要换口径就得有每个 MCS 的门限；wifitrx `snr_req_db` 未审核且悲观 1–3.5 dB。
- `frontend/grid.py::decoder_cap`：EVM 底板当噪声，−floor ≥ T + 3 dB（`assumed.decoder_cap_margin_db`）判可达，给出所需 SNR 与底板的代价；示例 02 加 dec / dec-cal 两列，示例 04 加 §4b（上限、所需 SNR、该上限处的速率与 pJ/bit）与灵敏度里的“解码器上限动了几行”和余量 1 / 6 dB 两端；合规口径的列与结论列原样保留。
- 数字：11be 80 MHz × 4 解码器上限 MCS4（合规 MCS2），865 Mb/s、628 pJ/bit（合规口径 432 / 1241）；× 16 MCS2、1729 Mb/s；2.56 GHz 未校准能带 MCS0。示例 05 逐格复核：线性区预测与实测差 ≤ 0.06 dB（13.89 / 13.92、9.63 / 9.69、8.29 / 8.32），底板高于 −8 dB 的格所需 SNR 低估约 3 dB。
- 功率列的 LDPC 解码块改按该行上限 MCS 的码率计（原按 MCS0 的 R = 1/2）：11be 两行 pJ/bit 动 −7 / −8（numbers-move：2401 → 2393、1248 → 1241）；示例 02 / 04 / 05 的 expected 重新 accept。指纹逐位不变。
- `tests/test_thresholds.py` +4（文件标签与单调性、复量一个门限、上限算术、示例 05 的发现作守护）；`test_compare.py` 加解码器上限断言。

### 11be 编码 PER —— ROADMAP A2（2026-11-07）
- `phy/ldpc.py`：802.11 的 12 个 QC-LDPC 码（648 / 1296 / 1944 × 1/2 … 5/6），原型矩阵进 `data/spec/ldpc_80211.yaml`（source survey：simgunz/802.11n-ldpc 与 tavildar/LDPC 两份独立转录逐项相同，双对角结构逐张校验）；系统编码器（H_p 的 GF(2) 逆）；归一化 min-sum 解码器 numpy / numba 两内核逐位相同（`MMW60_NO_JIT=1`）。
- `phy/eht.py`：EHT MCS 0–13 × 20–320 MHz（N_SD 234 … 3920，MCS 9 / 11 在 996 音 RU 上的分数 N_DBPS 按规范保留）、LDPC PPDU 编码流程（码长 / 码字数 / 缩短 / 删余 / 重复 / 加符号）、音映射器（D_TM 9 / 12 / 20）、段解析器（160 / 320 MHz）、到 4096-QAM 的可分离 max-log LLR（≤ 256 阶保持里程碑 0 的算术）。为什么：11be 行以前只有 EVM，同台表和 PER 曲线都要它；ROADMAP 把它排在 ay 之前。
- `Mmw60Config.coded` 覆盖 11be 全部带宽；`RxConfig.ldpc_max_iterations / ldpc_minsum_scale`（assumed 条目）；`RxConfig.dc_removal`（在突发前的静默段上量 DC 再减掉——wifitrx rx_dc_offset 校准的量法；零中频预设开、默认关以保指纹）——**新发现**：−25 dBc 的 RX 自混频 DC 在 CFO 校正前把 L-STF 自相关估计偏置约 1 个子载波（SNR ≤ 10 dB），11be 80 MHz × 8 的 impaired 包全错；去 DC 后 2 dB 处就能解（`tests/test_frontend.py::test_dc_removal_keeps_the_stf_estimator_honest_at_low_snr`）。
- 功率列：11be 行有了 LDPC 解码块（每边每迭代 2 次加等效、按最大迭代数计）；示例 02 / 04 的 11be 格因数据域从随机 16-QAM 变成编码 MCS0 而数字微动（numbers-move，expected 重新 accept）。
- 示例 05：11be 80 MHz × 4 / 8、MCS 0 / 4 / 7、ideal / impaired / no-PA 的 PER–SNR，并与示例 04 的解析 MCS 上限对判——**上限口径被推翻**：TX-EVM 合规口径比解码器容忍度保守约 2 档，“底板当噪声”1/(1/SNR + 10^(floor/10)) 的预测与实测 PER 门限对上（MCS4 预测 13.9 / 15.2 vs 实测 13.88 / 15.05）；`tests/test_ldpc.py` +11 项，非慢测试 107 → 129。
- 数字：`cairn/LOG.md` 2026-11-07（A2）；`cairn/comparison-table.md` §2 的 11be 行更新。

### 同台表与预算报表 —— ROADMAP A3（2026-11-07）
- `mmw60.compare`：`scheme_matrix` 点名全部 8 个（拓扑 × 波形）格子（建好的有数字，没建的写里程碑 / n/a）；每行数字学、CFO 捕获、解析底板、时域 EVM、wifitrx `EvmBudget` 对账、MCS 上限（未校准 / 示例 03 实测 IRR）、速率与 b/s/Hz、EIRP 余量、功率分块；`sensitivity` 在每个系数的区间端点重跑并列出动了什么。为什么：铁律 2 要的是"每种方案在同一个实例上同台"，表必须把没建的方案也点名。
- `mmw60.power`（Halo 示例 41 口径）：PA 直流、两只频综、I/Q 转换器（Walden）、DPD（dsp_ip × Horowitz）、基准尺寸 FFT、Viterbi，读比值不读总量；系数全部进 `survey.yaml`（survey / assumed）。
- `PhaseNoiseConfig.model: pole_zero | wifitrx_wifi7 | profile | off`：WiFi 7 频综的 vendored 剖面，以及 pllsim 时钟剖面文件（Halo 的 wu19 原样复制到 `data/clock_profiles/`）按 20·log10 N 搬到载频（D2 的占位）；`FrontendConfig.pa_pae_max`；预设 `wifi7_chain_k1`（同一前端在 1× 的 WiFi 7 链）；`guispec` 19 个 Knob。
- 铁律 2 的完整测试 `test_law2_every_scheme_on_the_shared_frontend_reads_the_k1_evm_when_ideal`（理想实例共用、每种已建方案 < 0.1 dB；A / ay skip 并写明里程碑）；`tests/test_compare.py` +12 个函数（矩阵格参数化后非慢测试 84 → 107 项，6 项按里程碑 skip）；`tools/budget_report.py`（d2d 写法）；示例 04 + expected + 3 条 derived 引用。里程碑 0 / 1-B 指纹逐位不变。
- 数字与被推翻的判断：`cairn/comparison-table.md`、`cairn/LOG.md` 2026-11-07。

### 方案枚举与 ROADMAP 结构（2026-11-07）
- `Mmw60Config.waveform: be | be_upclocked | ay_ofdm | ay_sc`（ay 两项在里程碑 3 之前抛 NotImplementedError，与拓扑 A 在里程碑 1 之前同法）；铁律 1–4 的措辞改为"每种方案（拓扑 × 波形）"；守护测试 `test_law1_waveform_enum_is_complete_and_ay_refuses`；指纹逐位不变。
- CI 修复：示例 02 / 03 接受 `--jobs`（`pytest -q` 的 slow 冒烟测试传它）；`tools/fingerprint_walk.py` 适配本库 `compare` 返回列表（原先按 d2d 的二元组取 `[1]`，PR 的 fingerprint 作业因此 IndexError）。
- ROADMAP：新增"里程碑 3：802.11ay"（ay 是拓扑 B 硬件配第三、四种波形，不是第三条拓扑）；D 节改为"报回上游（等用户转）"，三条需求写成可直接贴进对方 ROADMAP 的格式，另收 fmcw_radar 的消费清单；array_tx 的 pin 可落实（e897c159）。

## 里程碑 1-B —— 拓扑 B：60 GHz 零中频前端、基准 × K 网格、校准逐项验（2026-11-07，0.1.0）

- **`frontend/`：两拓扑共用的 `Frontend60`**（铁律 2 的对象）：Rapp PA 在 dBm 域的 `ScaledRappPA`（wifitrx `ScaledPA` 对单调 Rapp 找不到饱和点）、
  `Lo60`（1 极 1 零剖面 + TX 泄漏 dBc + RX 自混频 DC dBc）、`ConverterLaw`（ENOB 随采样率 −0.5 bit/octave）、`IqMismatch`（wifitrx 绝对单位）、
  `EirpLimit`（FCC 15.255）、`zero_if_plan`、`dpd_cost`（dsp_ip dpd_poly P=4 综合数 + Horowitz 运算能耗）。
- **拓扑 B = wifitrx `TxChain`/`RxChain` 跑在 fs_eff**（`frontend.model: zero_if_chain`）：转换器位数按 ENOB(fs_eff)、LPF 角频按 K 倍带宽、
  IQ 失配 ps 绝对值、PA 工作点由模拟 VGA 调到 Psat − OBO（数字驱动固定 −16.5 dBFS 不削顶）、接收输入电平由 SNR 经 LNA 状态 NF 反算、
  包络互相关定时（复波形互相关在 2.94 MHz CFO 下失效）。为什么：这正是"WiFi 7 芯片的零中频架构时钟 ×K"，而且校准序列可以原样真跑。
  里程碑 0 的 behavioural 路径逐位不变（指纹相同）。
- **EVM-only 基准**：11ac 40/80/160、11be 20–320 MHz 走 wifitrx 随机 QAM + 导频，接收机对 `TxRef` 评分；编码 PER 仍只在 11ac 20 MHz。
- **示例 02 网格**：9 个基准 × K ∈ {4,8,16,32}，每格解析底板（相噪 ICI、IQ 镜像、转换器、PA、GI 外 ISI）、校准后 IQ 列、去 PA 列、
  MCS 上限、能/不能 + 原因、时域 EVM（全开 + 逐项隔离）、顶 MCS 的速率与 DPD pJ/bit、转换器 −1 bit/octave 灵敏度。
- **示例 03 校准表**：wifitrx 序列（poweron）在 K = 1/4/8/16/32 与 11be 80 MHz × 32 上逐步 ok/degraded/failed/skipped + 机理（`calcheck.MECHANISM`）。
- 规范表 +15 条（FCC 频带、11ay 信道、dsp_ip 数、Horowitz、N_SD 表、转换器 / PA / 泄漏 / IQ / 余量假设）；测试 +17（`tests/test_frontend.py`）。
- 数字与被推翻的判断：`cairn/LOG.md` 2026-11-07、`cairn/topology-b.md`。

## 里程碑 0 —— 对外校验：Liu 2025 Table II / Fig. 4（2026-11-06，0.0.1）

- **脚手架 + vendor**：`src/mmw60/vendor/wifitrx/` 是 `wifi_trx_cal@cc06b9ac8dafb5cbb261a59280e81ae0cfbf787c` 的 `src/wifitrx` 整包（106 文件，全 verbatim），
  每文件两行头；`tools/vendor_check.py`（polar_tx 的改编：只剥本库的两行头、查 `__init__.py`）+ `vendor_manifest.json`；CI `vendor-drift` 按完整 SHA checkout，
  private 仓库需 `SIBLING_READ_TOKEN`。Project Cairn 文件集（AGENTS / CLAUDE / .cairn / ROADMAP / CHANGELOG / cairn/LOG + 五篇专题）。
- **upclocking 层**（`upclock.py`）：基准数字学 + `fs_eff = fs_base × K`，K = 1 是未改动的 wifitrx 链（铁律 2 的锚）。为什么不改 SCS：wifitrx 的导频表精确匹配 SCS。
- **VHT 数据域编解码**（`phy/`）：扰码、BCC 133/171 + 删余、20 MHz 交织、Gray 映射 + max-log LLR、软判决 Viterbi（numpy 向量化 + numba 内核逐位相同，`MMW60_NO_JIT=1`）。
  为什么：wifitrx 是 EVM 级模型，没有 BPSK、没有信道编码，测不了 PER。
- **损伤**：1 极 1 零相噪 `PoleZeroPhase`（wifitrx `NoiseSource` 子类，用它的 `synth_from_psd`）、`CfoModel`（(ppm_tx + ppm_rx)·f_c，0 ppm 逐位为零）、
  `pa/rapp.py` 11ad EM 的 modified Rapp（OBO 参考点 psat / p1db 两档）、`channel.py`（flat / 指数 PDP + LOS K / 显式 tap 表）、每子载波 Es/N0 的加噪口径。
- **接收机**（`rx/`）：wifitrx 自由函数的组合 + 本库的 L-STF 粗 CFO 估计（±625 kHz × K）与整数子载波模糊解算（示例 01）；`cfo_estimation: off | ltf | stf_ltf | extended`；
  诊断用 `genie_csi`。
- **配置 / 规范表**：frozen `Mmw60Config`（两条拓扑都在枚举里，A 在里程碑 1 之前抛 NotImplementedError）、YAML 往返、`guispec.py` 18 个表单字段；
  `data/spec/survey.yaml` 48 条（33 survey / 10 assumed / 5 derived）+ `liu2025_fig4.yaml` 读图值。
- **示例与工具**：示例 00（Table II 三组曲线：字面 / 无损伤 / flat 信道 + 灵敏度行（含 OBO 自 P1dB、Rayleigh、PN rx-only、理想 PA、不平滑） + "CFO 估计全关"诊断行）、示例 01（扩展捕获范围）、
  `tools/external_check.py`（对 Fig. 4 逐条差值）、`fingerprint.py` / `fingerprint_walk.py`、`run_examples.py`、`example_drift.py`（d2d_link 原样）。
- **测试**：68 项（66 项 `pytest -m "not slow"` + 2 项示例冒烟 slow），铁律 1 / 3 / 5 / 6 / 7 各有守护测试，2 / 4 有锚；解码器压在 BCC 并集界上的解析 / 仿真交叉核对。
- **验收结果与被推翻的判断**：见 `cairn/LOG.md` 2026-11-06 与 `cairn/external-validation.md`。
