---
type: project_topic
status: active
summary: "图形界面：形态（结果浏览 + 后台重算）、四层分工、计算层 guiutil（study / part / 签名 / 新鲜度 / 报告 / run_job）、依赖表怎么由追踪守住、结果仓库与随包基线、宿主与队列、页面的规矩、做页面查出来的接口问题"
tags: [mmw60, gui, guiutil, guispec, guistore, webhost, webui, freshness]
contains: [decision, lesson, pitfall]
created: "2026-11-19"
updated: "2026-11-19"
related: [comparison-table.md, topology-a.md, topology-b.md, array-layer.md, ay.md, architecture-invariants.md]
authoring_mode: ai_generated
---

# 图形界面

做法照 polar_tx（`cairn/gui-redesign.md`）与 array_tx（`cairn/gui.md`）：一份网页界面，桌面应用窗口、浏览器、Android WebView 三个宿主共用；
分层是 **描述（`guispec`）/ 计算（`guiutil`）/ 存（`guistore`）/ 分发与队列（`webhost`、`appbridge`）/ 画（`webui/www`）**。页面只画不算。

## 1. 形态：结果浏览，不是实时工作台（用户 2026-11-18 定）

本库和那两个库不一样的地方：单次运行慢（校准一遍几分钟，示例 10 约半小时），主要产出是表而不是图。
（更正，2026-11-19：“校准一遍几分钟”说的是示例 03 整个脚本，809 s；六列校准这个任务本身实测 42 s。形态的理由仍成立——阵列 560–1650 s、SC 对 OFDM 224–563 s、同台表 106 s——但校准不是慢的那一个。任务自己的耗时在 `guiutil.JOBS`。）所以首页是**算好的**同台表，
点进去看细节，重算走后台队列；改了参数不清空旧数，只标过期。

效果图阶段（2026-11-18 / 19，PR #81，没有界面代码）：两个子代理按同一份简报各出一份，用户选了方案 A 的风格，并入方案 B 的九处做法，
加一屏系统框图。三个私有页面的链接在 `LOG.md` 2026-11-18 / 19 两条里。定下来的界面要素：

- 同台表：一次突出一个指标（速率 / 距离 / pJ/bit），行首用形状标口径（链上实测 / 芯片残差实测 + 解析和 / 解析和 + IRR 查表），
  每行直接显示时域交叉核对，筛选（全部 / 拓扑 A / 拓扑 B / 802.11ay / 6 GHz 参考）；
- 过期标到列和格，过期条同时列“仍有效”的；运行台有“结果 × 旋钮”的点阵和依赖链；
- 行细节：EVM 分项、校准 12 步（两种判定都显示）、12 × 6 状态矩阵、功耗分块、可复现卡；
- 阵列页、SC 对 OFDM 页（先结论与前提，后支撑数据）；
- 系统框图：两条拓扑同图，共用的 60 GHz 前端只画一次；“× K 时钟域”画成范围——拓扑 B 罩到 DAC / ADC，拓扑 A 只罩芯片的数字基带；
  选中一行，贡献 EVM 分项的块点亮；
- 手机宽度：宽表变排名卡，底部导航。

## 2. 计算层 `src/mmw60/guiutil.py`（2026-11-19）

只返回能直接 `json.dumps` 的字典；不画、不排队、不落盘。命令行 `tools/gui_report.py` 读的是同一批函数。

### 2a. study：表单就是一组“与预设不同的共享旋钮”

`guispec` 的 22 个旋钮分两类（`ROW_KNOBS` / `SHARED_KNOBS`）：

- **行旋钮 4 个**（拓扑、波形、K、MCS）：同台表本身就跨着它们，它们只用来选哪一行，从不让结果过期；
- **共享旋钮 18 个**（载频、晶振、包长、本振 5 个、PA 3 个、信道 2 个、接收机 4 个）：一组取值就是一个 study，对同台表的**每一行**同时生效
  （`schemes(study)` = `compare.default_matrix` 的每个预设再套 `guispec.set_path`），共用的那个 `Frontend60` 也由它建（`frontend(study)`，铁律 2）。
  `study({})` 就是预设，也就是已验收的结果。等于预设的取值会被丢掉（7.5 dB 的回退不是一次改动）。
- 载频经矩阵的参数进去（行的名字里带载频）；6 GHz 的 K = 1 参考行不跟着改。
- **缺口**：表单里没有基准 PHY（标准、基准带宽）的旋钮，所以 22 个旋钮指不全 21 行；页面按行的名字选行。要不要给 `guispec` 加这两个旋钮，留给页面那一轮（ROADMAP）。

出处标签（铁律 5）：`KNOB_SOURCE` 记每个共享旋钮预设值背后的规范表条目，测试核对两者相等；`knob_tag` 在取值被 study 改掉之后返回 `assumed`，并留着原来的标签（`was`）。

### 2b. part：结果按“读哪些旋钮”拆开，依赖表由追踪守着

一份结果不是一个整体。`PARTS` 里每个 part 声明它读的共享旋钮（`reads`）和它建在哪些 part 之上（`upstream`）：

| part | 读（共享旋钮） | 上游 | 谁算 |
|---|---|---|---|
| `calibration.be` | 载频、本振 5 个、PA 3 个（就是建 `Frontend60` 读的那些） | — | `calibration_be` |
| `table.analytic` | 除包长、平滑跨度自动选、固定跨度、CPE 窗口之外的全部 | `calibration.be`、`thresholds.be` | `table` / `table_analytic` |
| `table.td` | 全部 | `thresholds.be`（2026-12-10 起：实跑底板上的解码器上限，字段组 `table.td+thresholds.be`） | `table` |
| `table.lo` | 除本振 5 个之外的全部（每个模型各建自己的前端，表单的本振旋钮到不了它） | — | `table` |
| `table.ay` | 除包长、两个平滑旋钮之外的全部 | `thresholds.ay`（ay 两行自己的解码器上限；这一格此前漏写成“—”，2026-12-10 对着 `PARTS` 改正） | `table` |
| `array` | 除两个平滑旋钮、两个信道旋钮之外的全部 | `thresholds.be`、`thresholds.ay` | `array` |
| `ay` | 除包长之外的全部（多径一节读信道） | `thresholds.be`、`thresholds.ay` | `ay` |
| `thresholds.be` | 接收机 4 个、包长 | — | 不在这里重算（`tools/measure_thresholds.py`，几小时） |
| `thresholds.ay` | 包长、信道 2 个 | — | 同上（`tools/measure_ay_thresholds.py`） |

**这张表不是读代码读出来的，是量出来的**：`tests/config_trace.py` 在配置的各个 dataclass 上挂 `__getattribute__`，记下一次计算实际读了哪些字段；
`tests/test_guiutil.py::test_parts_declare_*` 对每个 part 跑一遍，要求“追踪到的 ⊆ 声明的”。危险的方向只有一个——代码读了、声明里没有，过期的数就会被当成新鲜的——这个方向由测试挡住；
声明多了只是多重算一次。反方向另有一条（`test_a_knob_a_part_does_not_read_leaves_its_numbers_alone`）：没声明的旋钮拨一下，数字逐位不变。

追踪推翻的一处（效果图阶段我按读代码写的依赖表）：**同台表的解析列读信道**（GI 之外的 ISI 一项用 rms 时延），也读 CFO 估计方式和晶振；当时写的是“不读信道”。

追踪的三个坑：

- `dataclasses.replace`、`to_dict()`、`describe()` 会把整个对象的字段读一遍，追踪就成了“全读”。所以预设要在追踪块**外面**建好；`compare.row_dict` 里原来的 `dc.asdict(row)` 连带走了 `scheme.cfg`，为此改成先换掉 scheme 再转（数字不变）。
- 条件读：`rx.ce_smooth_tones` 只在自动选关掉时才读。预设下追踪不到，所以声明取保守的一侧（时域列读全部），不照追踪结果抄。
  2026-11-21 起有系统的抓法：`test_parts_declare_what_is_read_behind_every_switch` 把表单上每个 choice / bool 旋钮逐档拨一下（12 种拨法）再追踪——前端与零中频三行的解析列每档不到 1 s（快测），一行的时域列与拓扑 A 一行要几秒（`slow`，12 档全过）。没有新的漏声明；
  但第一遍就撞出一个表单的错：相噪模型的选项里有 `profile`，它要一个剖面文件，表单没有这个旋钮，选了它任何任务都以 `needs profile_path` 失败。选项已从表单去掉（剖面模型在同台表的本振一节并排）。扫不到的：ay 两行、阵列、SC 对 OFDM（每档几十秒到几分钟）。
- 整张同台表当一个任务追踪时“几乎全读”，因为拓扑 A 的行建链就要跑芯片校准；按 part 分开追踪才有信息量。

### 2c. 签名、信封、新鲜度

- `signature(part, study)` = study 里该 part 读的那几个旋钮的取值的哈希。两个 study 签名相同，这个 part 的数就相同（在同一个代码版本上；版本记在出处里）。
- `envelope(part, study, payload)` / `job_result(job, study, report)`：一次计算的结果连同它读了什么（签名、上游的签名）和在哪算的（`provenance()`：版本、提交、vendored 库的版本与 pin、规范表文件的摘要、引擎声明）。
- `freshness(study, envelopes)`：逐 part 给 `fresh / stale`，带“是哪个旋钮动了它”（`changed`）和“哪个上游过期”（`upstream`）。没有信封的 part 按已验收的预设结果判：study 没动它读的旋钮就是新鲜的；
  两份解码门限永远这样判（这一层不重算它们，只给出重量的命令）。信封里记着上游的签名：校准重做之后，建在旧校准上的同台表仍是过期的。
- `field_states`：把过期落到同台表的字段组上（`BE_FIELDS`）。解析列自己的旋钮没动、只是门限过期时，过期的只有解码器上限那几列；校准过期时只有“校准后”那几列。

例（`python tools/gui_report.py freshness --set rx.cpe_window_symbols=33`）：时域列、ay 两行、be 门限过期；解析列里只有解码器上限那一组过期；校准不动。

### 2d. 报告

- `table_report(study, time_domain=, labels=, irr_table=)`：就是 `compare.build`，行保持 `compare` 自己的字段名（“界面画的是同一批字典”），另加口径类别 `footing`、配置哈希、种子、交叉核对。
  数字给全精度，`display` 给每个字段在已验收输出里的小数位——页面从全精度值舍入一次，就是示例印的那个数（效果图阶段的教训：先舍到两位再舍到一位，会和原输出差 0.1）。
  `irr_table` 接一份校准结果的 IRR；不给就用已验收的 `derived.irr_after_cal_measured_db`（它属于预设，study 离开预设时 `freshness` 会说）。
- `calibration_report(study, plan=)`：按示例 03 的做法真跑 wifitrx 的序列（铁律 4）。**两种判定分开**：`status_wifitrx` 是 wifitrx 自己的；`status_summary` 是示例 03 汇总表的——
  `calcheck.compare_runs` 把比第一列差 3 dB 以上的 ok 也记成 degraded，那是本库的规则。`irr_after_cal_db` 取 tx_iq / rx_iq 两步的较小值（`calcheck.irr_after_cal`），K = 1 / 4 两列算出来 53.6 / 53.8 dB，就是已验收的表。
  2026-12-23（wifitrx 0.7.54）起每列带 `dpd_train_symbols`（DPD 步实际训练了多少个符号，`CalRun.dpd_train_symbols`；不带 DPD 时是 null），报告顶层带 `dpd_min_train_samples`（wifitrx 的 `DPD_MIN_TRAIN_SAMPLES`，6528 个奈奎斯特样点）：
  DPD 步不再在采集上训练，捕获长度一栏说不了它用了多少。页面在“各列的运行条件与最终读数”里多一列，下面一句注里的下限从报告里取（页面不写结果数字）。
- `row_detail(table, label, calibration)`：一行的数、在它自己的链上跑过的校准列（零中频 be 行才可能有）、IRR 查的是哪一列、可复现卡。
- `array_report(study)`：就是 `arrayreport.build`（示例 10 的每一个数；2026-11-19 起示例只负责印），跑在 study 的前端和方案上；另给每个方案对应同台表的哪一行（`table_row_of`）
  和 EIRP 上限从多少个单元起作用（`eirp_limit`：预设回退下 36，按真实阵列增益搜出来的，和示例一样）。阵列链路是视距、平坦信道，表单的信道旋钮不进来（`array_inputs`），多径只经存着的 ay 门限。
  `single_antenna_ranges(array)` 把 N = 1 的行并到同台表的行上——同台表的“距离”一列只有阵列报告带的那几行有。
- `ay_report(study)`：就是 `ay.report.build`（示例 15 的每一个数）。`sc_vs_ofdm_headline(array)`：**谁赢、赢多少由阵列报告的 ay 行算出来，不抄文档**——
  同调制同码率（16-QAM 3/4）与各取解码器上限两组的速率 × 距离，以及 SC 对 OFDM 的乘积优势；用已验收的 N = 64 行算出来是 8 % 与 9 %，就是 `cairn/ay.md` 开头的两个数。前提和被推翻的预期是文字，留给页面。
- `system_report(study)`：系统框图的事实。结构和文字在 `src/mmw60/data/gui/system.yaml`（跟着 vendored wifitrx 的 `TxChain` / `RxChain` 顺序和 `ifext` / `frontend` / `arraylink`），
  **那个文件里不写数**：每个参数只写它从哪来（`spec:` 规范表条目，`v:` 由 study 的前端 / 配置读出的量，`text:` 文字），由 `guiutil` 解析；测试守着“不写数”。
  拓扑 A 升频的四行、越界的一行、同一个带宽的三种做法都从矩阵里筛出来，不是手写的名单。
- `form(study)`、`sources()`、`freshness_matrix()`：表单、规范表条目、part × 旋钮的点阵。
- 2026-11-20 补的（页面那一轮报回“没有载荷”的几块，都先在这一层出数据）：
  - `sensitivity_report`：哪些猜测改变排名——就是 `compare.sensitivity`（示例 04 §6），每个旋钮端给合规上限 / 解码器上限动了的行、pJ/bit 的倍数范围、排名变没变，连同示例印的那句口径说明（`decoder_basis`：这一节的解码器上限只从解析底板出发）。
    旋钮端带着它是什么：`unit`、`mode`（绝对值 / 相对预设 / 倍数）、中文名、真正的规范表键（`source_keys`）。两张名单分开给：`moves_a_cap`（预设上三个：PA 回退、校准后的 IRR、解码器上限的余量）与 `changes_ranking`；第一版合成一张 `decides`，结果把每个旋钮都列了进去，等于没说。同台表任务默认带上，约 20 s。
  - 行多了 `terms_share`（各分项占底板功率的比例；各分项的功率和等于底板，测试核到 1e-9 dB，所以比例有定义）、`power_dec_cal`（校准后的解码器上限上的功耗分块），以及**两个**“能不能用”：`usable`（未校准的链）与 `usable_cal`（校准后的链）。
    只给一个是错的（第一版就是）：2.56 GHz 那一行未校准时 IQ 镜像压住每一档、`usable` 为假，校准后却是最快的一行——按一个标记排，它会被排到最后、同时挂着“最快”的标签。页面按当前显示的那一列选用。
  - `sc_vs_ofdm_items(table, array, ay)`：`cairn/ay.md` 开头那张逐项表（速率 / 距离 / pJ/bit 共 15 行）由三份报告算出来，每行带它出自哪个 part、SC 相对 OFDM 的百分比、谁在前；**不设“打平”的门限**，百分比自己说明差多少。`report` 路由随 ay 报告一起给。
  - `lo_models_report`（2026-11-20 第二轮）：三种本振模型并排——就是示例 04 §5 的那份数，示例现在从 `compare.lo_comparison` 印（完整重跑 56 s，与已验收输出逐行一致）。六个模型（单极单零、wifitrx 的 WiFi 7 合成器、pllsim ×10 剖面的四档倍频器底噪）× K = 1 / 8 / 32 共 18 行：积分相噪、相噪 ICI、解析底板、时域 EVM、合规上限。
    **每个模型各建一个自己的前端**换进同一条基准链，所以表单里的本振旋钮到不了这一节；报告自己说（`form_lo_knobs_ignored`、`edited_lo_knobs`），页面照着写在注里。它归 `table.td`（要跑时域），完整的同台表任务带上，解析预览不带。
  - **ay 两行自己带解码器上限**（同一轮）：`compare.evaluate_ay` 多出 `dec_mcs` / `dec_mcs_cal`、两个速率、`power_dec` / `power_dec_cal`、`dec_margin_db`，判法就是阵列层 N = 1 的那一段（门限对底板）。两条代码路径、一条规则，由测试对齐：同台表行校准后的上限、速率、pJ/bit 等于阵列报告 N = 1 预设回退那一行（`test_the_ay_rows_decoder_cap_is_the_array_layers_at_one_element`）。
    `table.ay` 因此多了上游 `thresholds.ay`，这几个字段单独成组 `table.ay+thresholds.ay`。页面不再从阵列结果的 N = 1 行借这几格（距离仍从那里取）。
  - `assemble_table(by_part)`：同台表由最多三份结果拼成——解析列一份、时域列与本振一节一份、ay 两行一份（§3 按 part 选）。三份是同一份时原样返回；不是时报告多一个 `assembled`，其中 `decoder_caps_from_analytic_floor` 说的是一件会读错的事：
    只算解析列的结果里，解码器上限只从解析底板出发，完整的结果取“解析底板与时域 EVM 里差的那个”，所以预览里某一行可能比完整结果高一档。页面在那一列和横幅上都写了。
  - `analytic_agreement(report, reference)`：两份同台表的解析列差多少（`BE_FIELDS["table.analytic"]` 的每个数，按 `max(|a|, |b|, 1)` 归一后的最大差；不是数的必须相等）。手机自检用它（§7）。时域列与解码器上限故意不比，理由同上。
- 2026-11-21 补的（“界面零碎”一轮，`SCHEMA` 1 → 2）：
  - **本振一节自成一个 part（`table.lo`）**。它原来归 `table.td`，于是改了表单的本振旋钮它跟着标过期，而它自己的注说这些旋钮到不了它。现在它声明不读本振 5 个旋钮；
    `lo_models.models[]` 每个模型一条（`label {zh, en}`、`floor_dbchz`、`ipn_dbc`、`sources`、`is_preset_model`），积分相噪不再每个 K 重复；`edited_lo_knobs` 去掉了（页面拿表单自己改过的本振旋钮与 `form_lo_knobs_ignored` 取交）。
    同台表因此由**最多四份**结果拼成，`report.sections`（`TABLE_SECTIONS`）说每一节取自哪个 part。
  - **预览那句提醒落到行上**：`dec_cap_may_be_lower`（真 / 假 / 空）与 `assembled.rows_whose_decoder_cap_may_be_lower`。判据是**上一份完整结果自己的“时域 EVM − 解析底板”为正**（`td_delta_db > 0`，CFO 没接住或没有时域读数的行给空）。
    **被推翻的第一版判据**：拿存着的时域 EVM 去比预览的新解析底板——那是两个 study 的数相比，底板一动几乎每行都亮（回退 7.5 → 9.5 dB：19 行亮 18 行；按现在的判据亮 6 行）。它是“多半会再出现”的预测，不是算出来的。
  - **固定的句子成对**（`mmw60.guitext`）：行的 `verdict` / `reason`、校准的机理、口径、矩阵里“为什么没有这一行”、任务耗时的注、判定规则、EIRP 的式子、敏感度的出处注、结果“与代码不同步”的原因，各配另一种语言（`*_en` / `*_zh`）。
    引擎带着数字拼出来的句子（功耗分块的 `note`、校准一步的 `detail`）不配，报告用 `as_written` 说它们是哪种语言，页面原样显示并标出来。`tests/test_guitext.py` 守着每张表与它配的原文同键。
    这条守卫顺手抓到一个错数：同台表任务的 `seconds` 写着 126，两处注和 LOG 都是 106（改了）。
  - **敏感度旋钮端按出处的单位给**：`value_display {text, unit}`（Walden FoM 3.836e-14 J → 38.36 fJ/conv.-step，PAE 0.1 → 10 %）；引擎自己的值照旧在 `value`。
  - **ay 行在框图上点亮哪些块**：`ay_block_terms(ay_report)`——SC 对 OFDM 报告“只开一项”那一节的每个损伤属于哪几个模块（`system.yaml` 的 `ay_impairment_to_block`：6 个有模块，4 个写明为什么没有），按读数从差到好，带理想链的读数作参照和 `above_reference_db`。
    报告里出现表里没有的损伤会报错（新加的损伤必须给模块或给理由）。这些是隔离法的读数，**不能相加成底板**，`note` 两种语言都写了。`system` 路由带上它、它取自哪份 ay 结果、新鲜度。
  - `commit()` 先读构建时写进包里的 `data/build_commit.txt`（`release.yml` 的 package 作业写，并在干净环境里核对装好的包报的就是那个提交），没有才问 git；检出里没有这个文件（`.gitignore`）。

### 2e. 一个任务产出什么：`run_job`（2026-11-19 页面那一轮）

`run_job(job, study, quick=, progress=, calibration=)` 是“一个任务算什么”的唯一定义，命令行（`tools/gui_report.py`）和宿主的队列都只调它，返回 `job_result`。
进度统一成 `progress(done, total, text)`：同台表按行、校准按步（一列的步数是 wifitrx 的，第一列跑完才知道 total）、阵列与 SC 对 OFDM 按节。

**一份结果建在哪份上游上，要照实记**（这一轮改的；上一轮写错了）：`job_result(..., built_on={上游 part: 那份上游结果的 study})`，没写的上游就是预设的那份已验收结果
（门限永远是；没给校准结果的同台表查的是已验收的 IRR 表）。上一轮 `envelope` 把上游一律记成“本 study 的签名”——改了回退、没重做校准就算的同台表，
等校准重做之后会被判成新鲜，而它的 IRR 其实还是预设那份。现在它记的是预设的签名，校准重做之后仍然过期，直到在新校准上重算（`tests/test_guistore.py::test_a_result_records_*`）。
`run_job` 只在给它的校准结果与本 study 的校准签名相同、且不是试算规模时才用它，并写进 `built_on`。

### 2f. 示例 10、15 改成“先出数据、再印”（2026-11-19）

两个示例原来边算边印。`src/mmw60/arrayreport.py::build` 与 `src/mmw60/ay/report.py::build` 现在返回示例印的每一个数（全精度、可 JSON），示例只做格式化；
`build` 收前端和配置作参数（默认值就是示例原来建的），所以界面能把 study 套上去再跑。两份都由子代理在独立工作树里改，验收是输出逐字节不变：
快跑前后对比只差计时那一行；完整重跑与 `examples/expected` 一致（示例 10 560 s、示例 15 443 s；并入本分支后示例 10 又独立重跑一遍，567 s，一致）。指纹逐位相同。

过程中看到、没有动的（动了要改已验收的文本）：**示例 15 §3 的标题写“payload π/2-64-QAM for SC”，实际 SC 的预设是 MCS16，π/2-16-QAM**（`ay.report.PRESET_MCS`；
同一个 PA 单独读数 −28.4 dB 在示例 10 §3d 里标的就是“16-QAM payload”）。数没有错，标题错了；记在 ROADMAP 里程碑 3。

## 3. 结果放哪：`src/mmw60/guistore.py`（2026-11-19）

`guiutil` 不落盘，宿主只排队，`guistore.Store` 保管算出来的 `job_result`。两处：

- **随包的基线**（`src/mmw60/data/gui/baseline/<job>.json`，四份：`table` / `calibration_be` / `array` / `ay`）：四个任务在预设上按完整规模跑出来的结果，
  所以页面一打开就有同台表，不用现算。它是**代码生成的数据**（`python tools/gui_baseline.py build`，或 `import DIR` 收 `gui_report.py --json` 写的文件），不手改。
- **用户的结果**（`<home>/results/<job>-<key>.json`；`home` = `MMW60_HOME`，否则用户缓存目录下的 `mmw60/`）：队列为别的 study 算出来的。键是任务、study、`built_on` 和是否试算的哈希——同一个任务对同一个 study 再跑一遍就是替换自己。
  `home=None` 的仓库只放内存（测试、只读安装）。

**页面画哪一份**只有一条规则，**按 part 选**（`Store.pick_part(part, study)`；2026-11-20 第二轮起）：在含这个 part 的结果里，**与当前代码同步的优先**（规范表摘要、vendored pin、格式版本都没变；2026-11-21 加在最前，换了规范表或 pin 之后用户目录里的旧结果让位给同步的那份，没有同步的才继续显示旧的并标出原因），其次自己读的旋钮仍与 study 一致的，其次新鲜的，其次 part 多的（完整运行先于只算一部分的），其次新的先于旧的。
`pick(report)` 就是该报告领头那个 part 的选择（`REPORT_PART`）；同台表有四个 part（2026-11-21 起，多了 `table.lo`），各选各的（`table_parts`），再由 `guiutil.assemble_table` 拼起来。
所以表单往前走了，页面继续显示最近算的那份（由 `freshness` 标过期），不会空掉；回到预设，基线又是新鲜的。试算规模（`quick`）的结果存着但永远不被选中。

更正（2026-11-20）：第一版按“报告”选一整份（“一致的 part 最多的那份”）。它让只算解析列的结果把完整结果整份顶掉——时域列和 ay 两行从页面上消失（§5 记过），宿主因此一度只排完整任务。按 part 选之后，解析预览只顶掉解析列，别的列留在最近那份完整结果上、标过期。

**基线不许和代码漂开**，两层守卫（`tests/test_guistore.py`）：

- `gui_baseline.check`：缺文件、规范表摘要变了、vendored pin 变了、不是预设、是试算——都红。修法是重建，时机就是示例的期望输出重新验收的那一刻。
- 与已验收输出逐项对：阵列与 SC 对 OFDM 两份直接**把示例 10 / 15 的打印函数在基线报告上重放一遍，要求与 `examples/expected` 逐行相同**（这两个示例本来就只负责印 `build` 返回的东西，
  所以这一条守住了两页上的每一个数）；同台表逐行对示例 04 的底板、时域 EVM、两个上限、速率、pJ/bit；校准逐列逐步对示例 03 的 wifitrx 判定和读数（6 × 12 格）；2026-12-23 起也对每列的 `capture:` 一行（采集的符号数、DPD 步训练的符号数，预设上是 8 对 82 / 21 / 11 / 8 / 82 / 8）。
  2026-11-21 加：示例 04 §3 / §4 的每行分项与功耗分块（149 个分项、151 个功耗格）按报告的 `display` 小数位舍入后就是示例印的字——`DISPLAY` 与示例的格式串是两处，这条把它们拴在一起（四种变异各红一次）。没对的还有 §4b 解码器那几列、`terms_share_pct`、`pj_ratio`。

## 4. 宿主与队列：`src/mmw60/webhost.py`、`src/mmw60/appbridge.py`（2026-11-19）

照 array_tx：`Api.get / post / call(route, req) -> (code, payload)` 与传输无关，HTTP 处理器和手机桥都只是传输；`JobQueue` 两种后端——
`process`（桌面：每个任务一个 spawn 出来的子进程，取消 = terminate）与 `thread`（手机上 Chaquopy 没有多进程；取消在两个进度步之间生效，正在跑的一步要跑完）。
启动：`mmw60-gui`（或 `python -m mmw60.webhost`），标准库的 HTTP 服务挂在 127.0.0.1，桌面开 Chromium 系浏览器的 `--app` 窗口，关窗即停。

路由（POST 要带 `X-MMW60: 1`，别的来源的页面加不上这个头）：`version`、`sources`、`parts`、`jobs`、`jobs/<id>`、`results`、`selfcheck`（GET）；
`state {study?}`、`report {report, study}`、`row {label, study}`、`system {study}`、`run {job, study}`、`jobs/<id>/cancel`、`results/<id>/delete`（POST）。

- **study 归页面拿着**，每个请求带上；宿主只记住最后一次收到的（重新加载的页面能找回表单）。`state` 一次给全：表单、每个 part 的新鲜度、字段组的状态、每种报告显示的是哪份结果。
- **`report` 从不计算**：只把选中的那份报告连同它的出处和新鲜度交出去；没有就给 `null` 和能算它的任务名。同台表交的是拼好的那份，另带 `part_results`（三个 part 各取自哪份结果；`row` 路由同样带）。同台表的“距离”一列由阵列结果的 N = 1 行现取（`single_antenna_ranges`），
  SC 对 OFDM 页的“谁赢”由阵列结果的 ay 行现算（`sc_vs_ofdm_headline`）——两处都带上它们取自哪份结果，那份过期了页面要能标出来。
- **`run`**：四个完整任务加只算解析列的同台表（`RUNNABLE`；2026-11-20 第二轮起预览回到队列里：按 part 选之后它不再顶掉别的列，约 24 s，完整的同台表约 90 s；2026-12-05 每个零中频 be 行实跑校准之前约 55 s）。同台表任务**出队时**才去找为本 study 算过的校准结果（没有就查已验收的 IRR 表），所以紧跟在校准后面排的同台表建在那份校准上；结果的 `built_on` 照实记（§2e）。任务读“完成”之前结果已经进了仓库。
- **新鲜度按仓库里真有的判**：宿主以 `freshness(..., accepted=False)` 问，任务能算的 part 没有存着的结果就是 `missing`（不是“按已验收的预设算新鲜”）；上游缺失本身不让下游过期，下游自己记的 `built_on` 说了算。
- 一个坑（测试抓到的）：任务的状态先变成“完成”、结束时间后填，页面会读到“完成但没有结束时间”。现在两者在同一把锁里一起写。
- 同一类的第二个坑（2026-11-25，PR #90 的 CI 上 Firefox 两次红出来的）：`run` 的回答是在队列的锁**外面**拷任务状态的，任务够快时回答里已经是 `running` 甚至 `done`；页面把回答里的状态记作“上次看到的”，于是一个回答时就已完成的任务永远读不出“刚结束”，结果不刷新。本地把那一步拷贝拖慢 1 s 能稳定复现（页面测试同一处超时）。两头都改了：状态在锁里拷（回答恒为 `queued`，`test_the_answer_to_run_says_queued_however_fast_the_job_is`，旧代码下红）；页面把刚提交的任务一律记作 `queued`（单独这一行也能让旧宿主下的测试通过）。等任务结果的页面测试超时时现在会把宿主的任务、仓库、页面手里的状态一起印出来，不再只有一个选择器。
  **这条竞态没有被证实是 CI 上 Firefox 失败的原因**：把旧提交的失败作业原样重跑一次是绿的（旧代码 3 次里红 2 次，新代码 2 次都绿）——偶发，样本说明不了问题；而这条竞态要回答线程在放锁后停 0.9 s 以上，CI 上不该有。它是查的过程中找到的另一个真缺陷。Firefox 那两次的原因仍然未知，下一次红时看测试印出来的现场。
  **2026-12-11 更正：原因找到了，是页面丢点击，不是轮询。** PR #95 上 Firefox 又红两次，第二次带着现场：`host jobs []`，页面 `submitting: []`、`lastJobs: {}`、没有提示条——任务根本没提交，`runJob` 没被调用。页面的重画（`render` 整屏 `innerHTML`）是跟着请求的回答来的，时间不由点击决定；它落在鼠标按下与抬起之间时，被按住的按钮已不在文档里，浏览器把 `click` 发给公共祖先，委托的处理函数找不到 `[data-act]`，什么也不做、什么也不说。本地 Chromium 上确定复现（按下 → `render()` → 抬起：到宿主的任务 0 个；不重画 1 个），所以不是 Firefox 专有，只是它按下到抬起的间隔长、撞得上。修法（`core.js` 的 `HELD` / `held` / `letGo`，`app.js` 的事件）：主键 / 手指 / 笔按下期间，`render`、`drawQueue`、`renderForm` 三个重画先搁着，抬起并且 `click` 送达之后补画；`click` 自己先放行，所以点击要的重画照旧立刻画；页面没看到的抬起（窗口外松手）由“鼠标移动而没有键按着”与窗口失焦兜底，不会把页面冻住。`test_a_redraw_that_lands_while_a_button_is_pressed_does_not_lose_the_click` 把重画安排在按下与抬起之间（九种变异各红）。写这条测试时自己又撞上同一个竞态一次：在按下之前给按钮做记号，屏幕迟到的那次重画把记号带走了——记号要在按下之后做。2026-11-25 的两次与 2026-12-11 的第一次没有现场，形态相同，按同一原因记，没有证实。
- **自检是队列里的一个任务**（2026-11-21；`mmw60.selfcheck.run`，手机桥与命令行调的是同一个函数）：`run {job: "selfcheck"}` 排进去，结论留在宿主里（有用户目录时写 `selfcheck.json`），`selfcheck` 路由给出最近一次的结论、是否在跑、容差。
  它不产生报告、不进结果仓库；自己起一个只放内存的 `Api` 去读四份随包报告，所以不受用户目录里结果的影响。结论里带 `speed`：本机重算解析列用了多少秒、引用的桌面数字是多少、两者之比。
- **耗时有两种，分开给**：`parts.jobs[j].seconds` 是在 4 核容器上量的引用值（`seconds_note` 说每个是怎么量的）；`seconds_here` 是这个宿主自己跑这个任务用过的时间（没跑过就是空的），`host_speed` 是最近一次自检的 `speed`。
  宿主不拿这个比去折算别的任务——解析列的快慢说明不了阵列任务在这台机器上的快慢。

手机的应用外壳在 §7（2026-11-20 第二轮建）；它调的全部就是 `appbridge.call(route, args_json) -> json` 和线程队列。

## 5. 页面：`src/mmw60/webui/www/`（2026-11-19）

十个文件、248 kB，没有构建步骤、没有外部资源：`index.html`、`style.css`、`core.js`（`api()`、状态、语言、格式化、出处标签、过期标记）、`charts.js`（内联 SVG）、
`table.js`（同台表）、`detail.js`（行细节、校准）、`pages.js`（阵列、SC 对 OFDM）、`system.js`（框图）、`runs.js`（运行台、出处、表单抽屉）、`app.js`（导航、加载、轮询）。
由一个子代理照效果图合并稿对着真实的接口样例做出来；我定接口、写测试、逐条处理它报回的接口问题。

**页面的规矩**（`tests/test_webui.py` 的四条文本规则 + 六条浏览器测试守着）：

- **只画不算**。格式化（按报告的 `display` 从全精度值舍入一次、单位前缀）、按载荷里有的字段排序筛选，算画；dB 换算、派生指标、载荷没给的排名，不算画——缺了就报回来加进计算层，不在页面里补。
- **页面里不写任何结果数字**：用户看得到的字符串里，除了标准与符号的名字（802.11ay、60 GHz、16-QAM 3/4、MCS0…），不许有数字；带数的句子从载荷拼。效果图里从文档抄来的带数结论（“53.6 dB”“高 8 %”）全部去掉了。
- **过期只标不藏**：数留着，标到列和格；横幅同时列出仍有效的；没有存着的结果就说没有、给出能算它的任务（`missing`，与过期是两回事）。
- **两种校准判定分开显示**；引擎声明一直在页面顶上；出处标签来自载荷，改过的旋钮读 assumed 并留着原来的。
- 一个 `api(route, body)`、两种传输（本机服务 / 手机桥，照 array_tx 的异步回调约定）；页面里出现的每个路由都得是宿主答的（测试用正则抽出来对）。

**做页面这件事本身查出来的**（子代理逐格核对真实载荷时报回，2026-11-19 都修了，各有测试）：

- 同台表表头的接收前端三个数是空的（框图的 LNA 块同样）：`front_end_report` 向 `faces()` 要了它没有的键。上一轮的测试只看了“有这个字段”。现在读 27 dB / 6.1 dB / −20 dBm。
- 表单里载频的“预设值”跟着 study 变（横幅读成“62.64 → 62.64 GHz”）。
- `freshness` 从不说“缺失”：仓库是空的时候每个 part 都读新鲜（按已验收的预设判），而页面根本没有数可画。宿主现在以 `accepted=False` 问。
- 紧跟在校准后面排队的同台表没建在那份校准上（提交时就查了校准）；改成任务出队时才查。
- 只算解析列的同台表存在完整的旁边，会因为“有一个 part 新鲜”被选中，时域列和 ay 两行从页面上消失。宿主改成只排四个完整任务，解析列预览留给命令行。
- 页面自己定了“EVM 分项低于 −200 dB 算没有”，还从指标名的后缀读校准读数的单位。两样都改成随载荷给（`absent_below_db` = 示例 04 印横线的 −150 dB；每格带 `unit`）。

**合并稿里还没搬过来的**（没有载荷支撑）：ay 行在框图上点亮哪些块（`evm_term_to_block` 只有 be 的分项）；阵列页在 EIRP 上限起作用处的合成点。
第一版缺的另外几块——“哪些猜测改变排名”、分项的功率占比、校准后解码器上限上的 pJ/bit、SC 对 OFDM 的逐项表——2026-11-20 在计算层出了数据后补上（§2d）；不能用的行排在能用的行后面、不占名次——按当前那一列判（校准后一列只有接不住 CFO 的那一行；未校准一列再加 2.56 GHz 那一行）。

**2026-11-20 第二轮补上的三处**（子代理画，逐格对样例：本振 18 列、ay 两行的解码器格与行细节共 78 项，真跑一次解析预览后再对 88 项，都是 0 处不符）：

- 本振模型并排一节（敏感度一节下面）：每个模型一块、每个 K 一列，预设用的那个标出来；注里写明表单的本振旋钮到不了这一节，表单改了哪个本振旋钮就点名。随 `table.td` 过期。
- ay 行的解码器上限、速率、pJ/bit 从行自己取；行细节像 be 行一样给两个上限。
- 一张表来自最多三份结果：出处按 part 各一行（三份是同一份时还是一行）；解析预览有自己的按钮（运行台与同台表横幅），时长从载荷读；解码器上限那一列与横幅带“只从解析底板出发”的注。
  运行台的新鲜度块里，part 的状态之外另有一行字段组的状态（`data-field-group`）：改了回退只跑预览之后，字段组 `table.analytic` 新鲜而 part `table.analytic` 仍过期（它靠的校准没重做），两样都得看得见。

**2026-11-21 “零碎”一轮**（子代理画；我核对：17 条浏览器测试、七张截图、样例逐项）：

- 本振一节随 `table.lo` 过期（改本振旋钮后它仍新鲜、时域列过期），每个模型一块，名字按语言，积分相噪与倍频器底噪在块头上各出现一次。
- 预览标到行：`data-may-be-lower="true"` 的行就是载荷点名的那些（回退 9.5 dB 的真实预览 6 行），横幅写行数。
- 一种语言就是一种语言；引擎拼的句子（功耗分块的注、校准一步的明细）原样显示并带 `※en`（`data-as-written`）。敏感度端值用 `value_display`。
- 选中 ay 行时框图点亮它的模块：每块一个读数徽标、主导项加重，旁边一列按差到好排（`[data-ay-term]`）、理想链作参照、“不能相加”的注、取自哪份 ay 结果；`ay` 过期时整组标过期。读数等于参照（按显示的小数位）的项画淡——这是页面的规则，载荷没有给“可忽略”的标记。
- 运行台：自检卡（结论、运行环境、三项检查、比了多少个数 / 逐位相同 / 最大差对容差、本机耗时对引用耗时与载荷给的比值；页面上真跑一次 777 / 777、26 s 对 24 s）；任务按钮旁写明时长是 4 核桌面量的引用值，本机跑过的时间另列，不折算。
- 任务卡：失败的显示栈的最后一行、其余折叠（`[data-job-error]`）；排队 / 运行中的可取消；用户结果可删，基线没有删除键。字段组的状态标记旁，正在被任务重算的另带 `data-running`（`data-state` 只表示新鲜度，全页一个含义）。
- 400 px：速率 × 距离矩形在 560 px 以下只留标题与图例（数在上面两张卡里）；速率对距离那张图只在“速率越高、距离越短”的地方连线，别处只画点并注明。安全区 `env(safe-area-inset-*)` 加在顶栏、引擎条、页边、抽屉、底部导航与提示条。主题“自动”跟着 `prefers-color-scheme` 实时变；改尺寸不重载。
- **页面的一个真 bug**（新测试撞出来的）：改完旋钮马上排任务，任务跑在**上一份表单**上——`state` 请求还没回来。现在表单的改动按顺序一条条送给宿主，排任务先等它。之前两条新测试偶发失败就是它。
- **我自己两条测试写错了**，子代理指出、我改的测试：① 失败任务那条第三步等字段组 `table.analytic` 变新鲜，可它不读包长，任务没跑就是新鲜的——改成等结果的删除键出现；② 旧的本振测试要求每个 K 列里都有积分相噪，与“每个模型只说一次”矛盾——改成每个模型核一次。

Firefox 与 WebKit 上同一套 17 条测试在 CI 里通过（PR #88，`d561c11`；本容器只有 Chromium）。

**2026-12-22 校准后的链“实跑”读法与 PER 旁标上页面**（原 ROADMAP F “最快 / 最省标的还是查表读法”一条；这一轮我自己画的，没有子代理）：

- 查表读法的各列不动，实跑读法并排在旁边，不替换：EVM 底板格多一行“校准后实跑”（`td_cal_evm_db`，后面是它平均了几包——`td_cal_packets_db` 的长度，页面数的是数组不是算数）；
  上限格多一行“实跑底板”，合规口径读 `max_mcs_cal_td`、解码器口径读 `dec_cap_cal_td_display`；解码器口径下后面跟 PER 旁标（`[data-per-verdict]`：档位、结论、离线多少与区间，四个字段都是载荷的）。
- 结论的字是页面的（`core.js::PER_VERDICT`：holds / on the line / does not hold / no crossing / error floor 各配中英文），载荷给的结论不在这张表里就原样显示——载荷多出一种结论时页面不会把它画成别的。
- “be 行里最快 / 每比特最省”的方块写明它按哪种读法成立、各是哪一档（`[data-best-measured]`）：随包基线上两种读法标同一行（11be 80 MHz × 32，查表 MCS2、实跑 MCS3），方块里两个都写。
- 行细节：四个统计块各多一行实跑读数（底板与 IRR、两个上限与速率、离上一档、两处的 pJ/bit），解码器上限块下是 PER 旁标，没扫过的链写“这条链没有扫过”；功耗分块的工作点从四个变六个（多“合规 / 解码器上限 · 校准后实跑”）。
- 过期：新画的每一处都包在字段自己的组里（`table.td` 或 `table.td+thresholds.be`）。测试改回退后数了一遍：19 行的实跑行、19 行的实跑上限、9 个旁标全部带过期标。
- 测试 `test_the_calibrated_chain_as_run_and_the_per_mark_are_drawn_beside_the_lookup_columns`（浏览器测试 15 条里的一条；文本规则仍是 4 条）。六种变异都红（实跑上限换成查表的、旁标档位换成实跑上限、实跑行不带过期标、方块读查表的赢家、行细节换成查表的解码器上限、功耗工作点去掉一个），还原后绿；每次变异都先确认注入成功。
- 做的时候撞到的：`pages.js` 里已经有一个 `signed`，`core.js` 再声明一个，整页脚本报重复声明、表画不出来——页面的文本规则查不出这种错，只有浏览器测试查得出（它确实第一条就红了）。现在只留 `core.js` 的一份。
- 没做：ay 两行与 11ac 十行没有 PER 旁标的字段（载荷没有；示例 18 的结论落定之后再定要不要进表，见 ROADMAP A3）；本容器只有 Chromium，Firefox / WebKit 等 CI。
- **同日补上（示例 18 跑完）**：11ac 九行的旁标随条目来（be 行的同一组字段，页面不用改，带旁标的 be 行从 9 变 18，K = 1 @60 GHz 那一行没有上限、仍写“这条链没有扫过”）；ay 两行是另一组字段（`dec_mcs_cal_per`、`dec_cal_per_verdict`、`dec_cal_per_margin_db` / `_ci_db`、`dec_cal_per_lost`、`dec_rate_cal_per_mbps`，part `table.ay+thresholds.ay`）：解码器口径、校准后一栏的上限格后面跟旁标，无噪声就丢包的那一行多画“丢了几包 / 发了几包”（`[data-per-lost]`），行详情另有按 PER 那一档的速率（`[data-per-rate]`）；“SC 对 OFDM”多一项 `rate_dec_cap_per`（16 项）。ay 的旁标五种变异都红（ay 行不画、档位换成表的上限、丢包数不画、行详情写没扫过、丢与发对调），还原绿。预设信道上的结果没有进页面（ROADMAP A3）。

**没有验证的**：真机与 Android WebView 上的安全区；`ay_terms: null` 那条分支与自检失败的显示只用假数据看过；复制按钮在非安全来源的 WebView 里可能没有 `navigator.clipboard`，那时它不做事也不报错。
载荷里还薄的（没动）：任务进度的文字、`freshness.basis`、自检的环境键名与失败明细、存着的门限的耗时注只有英文；`results[]` 条目没有 `out_of_step_zh`；`row` 载荷不带 `as_written`（页面回落到 `parts` 的）；pllsim 剖面的四个模型共用一个名字，只靠块头的底噪区分；自检不记进 `seconds_here`。

## 6. 效果图阶段留下的教训

- **数据说明也是会错的**：我写“校准表的 ok / degraded 是 wifitrx 自己的判定”，对逐列清单成立，对汇总表不成立；两份效果图各有一处照着写错。现在两种判定是两个字段。
- **依赖表不能靠读代码**：见 §2b，解析列读信道那一处当时写反了。
- **框图的事实漏了拓扑 A 的升频**（用户指出）：第一遍“时钟 × K”只画在拓扑 B 上。现在 `upclock_scope` 明说两条拓扑各走到哪。
- 页面上的数与数据逐个核对只证明“数在数据里”，不证明“放对了格”；位置要靠抽看。

### 坑：两个脚本文件各声明一个同名 `const`，整页不画（contains: 页面空白、SyntaxError、同名声明、脚本顺序；2026-12-22）
页面的脚本是几个普通 `<script>`，共用一个全局作用域。`core.js` 新加了 `signed`，`pages.js` 里早有一个同名的：后装入的那个文件整段不执行（`Identifier 'signed' has already been declared`），里面的函数一个都没有，表格页一片空白。浏览器测试表现为等表格超时，不指向原因；控制台只有那一行。往 `core.js` 加帮手之前先在 `www/` 里搜一遍名字。浏览器测试的 `_open` 收集页面错误，超时的时候先看它。

## 7. 手机外壳：`android/`（2026-11-20 第二轮）

同一个页面的第三个宿主（`android/README.md` 是构建说明）：Chaquopy 把 CPython 3.10 装进 APK，一个不承载功能的 Activity 注入 `window.host`，
页面的 `api()` 经它调 `mmw60.appbridge.call(route, json)`，回调走 `window.onHostReply`；页面文件就是 `src/mmw60/webui` 那一份（Gradle 的 assets 指过去），不申请任何权限。
版本组照姊妹库（Chaquopy 15.0.1 / AGP 8.1.4 / Kotlin 1.9.24 / Gradle 8.2，arm64-v8a + x86_64）。

**与姊妹库不同的两处，都是量出来才知道的**：

- **手机上的 numpy / scipy 比桌面声明的下限旧**。Chaquopy 给 Python 3.10 的是 numpy 1.23.3 / scipy 1.8.1，`pyproject.toml` 声明 ≥ 1.26 / ≥ 1.11，还要 matplotlib。
  先量了可行性：手机桥这条路径只导入 numpy、scipy、yaml（没有 matplotlib；numba 本来就是可选的）。于是库以**源码**进包（Chaquopy 的源目录指 `../../src`），不经过 pip，声明的下限不进 pip 的求解；
  版本写死在 `android/phone-stack.txt`，Gradle 装的就是这几行。**让“低于声明下限运行”站得住的是 CI 的 `test-phone-stack`**：Python 3.10 上只装这份文件，没有 matplotlib / numba，
  跑宿主 / 仓库 / 计算层测试（79 项）、五个任务的试算档、自检。
- **库按路径读数据**（规范表、随包基线），而 Chaquopy 默认直接从 APK 里导入模块、路径不存在：`extractPackages("mmw60")`。

**自检**：`appbridge.self_check()` 经页面用的同一条路由读四份随包报告，再把同台表的解析列在本机重算一遍，与随包基线逐数比（`analytic_agreement`，上限 1e-9）。
`python -m mmw60.appbridge [--jobs]` 在任何机器上都能跑。量到的（777 个数；基线是 Python 3.13 + numpy 2.5 + scipy 1.18 算的）：

| 在哪跑 | 逐位相同 | 最大偏差 | 耗时 |
|---|---|---|---|
| 本机，numpy 2.5 / scipy 1.18 | 777 | 0 | 20 s |
| 本机，Python 3.10 + numpy 1.23.3 + scipy 1.8.1 | 683 | 3.6e-15 | 22 s |
| CI `test-phone-stack`（同上版本） | 687 | 3.6e-15 | 21 s |
| **Android 模拟器（API 34，x86_64），APK 里的 Python 3.10.13** | 570 | 3.6e-15 | 27 s |

**CI 真的把它跑起来**（`.github/workflows/android.yml`，改 `android/`、`appbridge.py`、`pyproject.toml` 时与手动触发；一次约 4 分钟）：构建 APK → `android/tools/check_apk.py` 读包里到底有什么 →
模拟器上两条设备测试：自检的结论、页面经桥画出同台表（等到 `#screen-table [data-label]` 出现；量到 21 行 = 19 + 2）。设备测试的条数按**精确值**核对，设备说的话印在日志末尾。
2026-11-21 起五条，多了三条外壳自己的行为（android 第 13 轮，`6b3c645`，5 条 0 失败）：
**返回键**先退一屏、在第一屏才退出应用（设备说：`"#table" -> "#runs" -> "#table"`，第一次按后应用还开着，第二次按后关了）；**旋转**不重载页面（同一个 WebView，21 → 21 行；Manifest 的 `configChanges` 接住方向与尺寸）；
**系统深色模式**页面看得见（`prefers-color-scheme: dark` 为真；主题从 API 29 起是 `Theme.DeviceDefault.DayNight`，`uiMode` 不在 `configChanges` 里，系统切换时 Activity 重建、重新读主题）。

**被推翻的判断（返回键测试的第一版，2026-11-21）**：测试用 JS 的 `.click()` 换到运行台再按返回，结果**应用直接退出**（第 12 轮，5 条里红这一条）。不是外壳坏了：JS 发起的点击不带用户手势，
Chromium 不把“没有用户手势就离开的历史条目”算数（防止页面劫持返回键），`WebView.canGoBack()` 因此答否。改成往导航元素的坐标注入真实触摸、发真实的 `KEYCODE_BACK`，第 13 轮通过。`tests/test_android.py` 守着测试不许退回 JS 点击。

**被推翻的判断（我自己的第一版）**：为了绕开声明的下限，第一次构建用 `--no-deps` 把 numpy、scipy、mmw60 的 sdist 一起装。**APK 构建成功，包内容检查也过了**；模拟器上两条都红——
`dlopen failed: library "libopenblas.so" not found`：Chaquopy 的 numpy wheel 依赖它自己的 OpenBLAS 运行库包，`--no-deps` 把它丢了。
改成上面的“源码进包 + 带依赖装”；`check_apk.py` 现在从 APK 里读每个 wheel 的 `Requires-Dist`，缺一个就红（用假 APK 两个方向验过）。构建绿不等于能跑，这一次是四分钟内由模拟器说出来的。

**守卫**（`tests/test_android.py`，十条变异各让一条测试变红、还原变绿）：没有权限；环境变量在解释器启动之前设、且 Activity 与设备测试走同一个 `startPython`；
Gradle / 两个工作流的 Python 版本相同；`phone-stack.txt` 是精确版本；设备测试的条数与工作流里核对的数相同、核对步排在会失败的那一步之后且 `if: always()`；
在一个“导入 matplotlib / numba 就报错”的解释器里四份报告照样读得出来。

**没有验证的**：真机（只有 x86_64 模拟器）；arm64 上的数值（另一套 libm / BLAS 内核，自检就是为它准备的，没跑过）；手机上各任务要多久——界面上的预计时长是桌面 4 核量的，
手机上没有 numba、线程后端一次一个任务，只会更慢，慢多少没量；完整规模的任务在手机内存里跑不跑得下；刘海 / 手势条安全区（页面加了 `viewport-fit=cover` 与 `env(safe-area-inset-*)`，模拟器没有刘海）。返回键、横竖屏、深色模式跟随系统 2026-11-21 在模拟器上验过（上文）。arm64 的数值现在有地方点了：页面运行台上的自检入口。

