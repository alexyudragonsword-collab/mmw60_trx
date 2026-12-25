---
type: project_topic
status: active
summary: "规范 / 文献数字的来源制度：四种标签、两张表（vendored spec_sources + 本库）、Liu 2025 两个 arXiv 版本的差异、11ad EM 参数的出处（2026-11-13 起读过原文）、本库自己定的假设清单。"
tags: [mmw60, spec, provenance, liu2025]
contains: [reference, decision, open_question]
created: "2026-11-06"
updated: "2026-11-16"
related: [external-validation.md, upclocking.md]
authoring_mode: ai_generated
---

# 数字从哪里来

## 制度（铁律 5）

一条一个数，`source` 四选一：`spec`（原文，必须带 quote + section）、`survey`（文献 / 搜索命中，一律"未核实"）、`assumed`（原文没说，本库定）、`derived`（公式推出）。
代码只经 `mmw60.spec.value(key)` 取，`liu2025_table2()` 预设就是这样建的。

**两张表（2026-11-13 起，mmw60_trx#21）**：关于外部世界的数——规范条文、论文与数据手册的数字、只由它们推出的 derived——在共享库 spec_sources 里，按完整 SHA（`d7b4d1e`）vendor 在 `src/mmw60/vendor/spec_sources/`（读取器加 6 张表：`liu2025`、`ieee80211`、`regulatory`、`frontend60`、`pa60`、`energy`；2026-11-15 起 7 张，加 `ieee802153c`，pin `7aae876`，spec_sources#26；2026-11-16 起 pin `3123b65`，spec_sources#29；同日再 pin `76ee72a`，spec_sources#33；2026-11-17 pin `a9af261`，0.6.0，mmw60_trx#63）。本库自己的取舍与产出留在 `src/mmw60/data/spec/survey.yaml`：assumed 56、derived 3、survey 3（2026-11-14 加 `survey.clock_profile_wu19_x9` 后 survey 4，共 63 条；2026-12-12 数过一遍：assumed 83、derived 4（这天加 `derived.ay_sc_cfo_residual_hz`，mmw60_trx#97，示例 16 的三行读数）、survey 4，共 91 条，合并表 262 条；2026-12-22 加 `derived.decoder_cap_per_check`（示例 17 的九行 PER 复核，同台表的旁标读它）：derived 5，共 92 条，合并表 263 条；同日后一轮加 `derived.ay_decoder_cap_per_check`（示例 18 B 部分，802.11ay 两行的 PER 复核）：derived 6，共 93 条，合并表 264 条）。
`mmw60.spec` 是一层薄垫片：`all_entries()` 把两张表合起来，同一个键出现两次直接报错；公开名字一个没少，另加 `ref()`。迁移前后 125 个旧键逐条相同（8 个字段的 `repr`），只多了共享库新增的 `isolation.tx_rx_tue2018_no_ebg_min_db`；数值指纹逐位不变。
外部的数要改，回 spec_sources 提，不改副本（`tools/vendor_check.py --strict` 连 YAML 一起逐字核对）。每张表、四个标签都按 `grep -c "source: <标签>"` 核对（`tests/test_spec_sources.py`），所以表头与注释里不写“标签词 + 冒号”。迁移前本地表的 spec 计数是 11 而条目只有 10：D4 一段注释里的那句话被多数了一次，当时的守卫只数 survey 与 assumed，没发现。

下面各节按主题列条目；读过原文、文献、规管、11ad 的那些现在都在共享表里，键名没变。

**Golay 序列与 BRPIFS 的更正，连同三周攒下的新增条目（2026-12-11，spec_sources#50、#54、#57、#59、#65、#66 与 fmcw_radar#46）**：重新 pin 到 `0189ee4`（上一个 pin `65ff5e4` 落后 19 个提交）。vendor 的 9 个文件里 3 个内容变了：`data/ieee80211.yaml` 58 → 68 条、`data/frontend60.yaml` 7 → 28 条、`data/regulatory.yaml` 4 → 16 条；合并表 218 → 261（spec 116 → 156，derived 15 → 17，未核实 4 → 5，assumed 仍 83）。**已有条目里两条改了值**（都是上游对照标准后的更正）：① `dmg.golay_sequences` 的 128 / 64 长序列与它们的 D、W——#48 时取自 2010 年的草案 0433r2，标准定稿是另一组（128 长 D = [1 8 2 4 16 32 64]、W = [−1 −1 −1 −1 +1 −1 −1]）；Ga128、Gb128 各 128 个码片里 64 个不同（本库量的：Ga128 前 17 个码片相同，第 18 个起有不同；上游的说明写“前 16 个相同”，差一个，回报时一并提）。32 长的一对移到新键 `dmg.golay_sequences_32`，没有定稿可对，标未核实（所以未核实多一条）。② `dmg.phy_timing` 的 `brpifs_s` 20 → 44 µs；本库只读这条的 `sbifs_s` 与 `control_preamble_s`，没动。另有 `fcc15255.eirp_avg_dbm` 只改了 note。 pin 写在六处，重新 pin 时都要动：9 个文件的出处头、`tools/vendor_manifest.json`、`ci.yml` 里 vendor-drift 的检出 ref、`vendor/__init__.py` 的说明、`tests/test_vendor_check.py` 的 `SPEC_SOURCES_PIN`、随包基线（规范摘要变了就重建）——这一轮漏了第五处，CI 红了两条才看见（推之前要跑 `tests/test_vendor_check.py`）。
**对本库的影响**：读 `dmg.golay_sequences` 的只有 `ay.edmg.golay_pair_128` / `l_cef`（2026-11-25 起，mmw60_trx#89）。标准 L-CEF 的 1152 个码片里 576 个变了（SC 与 OFDM 两种排法都是）；也就是说 **2026-11-25 到这次之间 `edmg.l_cef` 给出的不是标准的场，是草案的**。链路仿真不发 legacy 部分、不调用它，所以指纹 122 个值逐位相同，随包基线四份重建后只动 provenance 与耗时。那时的自洽检查（列出的 = 递推生成的、互补、±128 码片零相关区）在草案的序列上同样全过——自洽说明不了取的是哪一版；现在 `tests/test_ay_preamble.py` 另钉住 D、W 的值，并核对草案那一组（测试里用它的 D、W 现算，与旧表逐位相同）与现在的 Ga128 只有前 17 个码片相同、两条各 64 个不同（把旧表放回去：4 条红）。上游 CHANGELOG 在 #57 那行写“mmw60_trx 的 Golay 是它自己的构造，不读这条”，那是 #89 之前的情况，要回报对方更正（已回报：spec_sources#77，2026-12-11，连同“前 16 个”那处出入与重新 pin 的回报；回报前直接比了两版表里列出的序列——`ga128` 第一个不同在 0 起的下标 17，`gb128` 在 4，两条 64 长的都在 2，各有一半位置不同）。**验收（2026-12-12）**：#96 合并为 `cf2cf0a`，回报在 #77；对方在 PR #78（`33cb803`）更正了 CHANGELOG 的两处（#57 那行追加更正、“前 16”改“前 17”），在 PR #79（`38c7006`）把 `consumers.yaml` 的本库一栏改为 pin `0189ee4`、at `cf2cf0a`、issue `mmw60_trx#96`、9 个文件，6 行“需重新 pin”都标了已验收。本库对着 `38c7006` 核过一致；`0189ee4..38c7006` 没有动 `src/spec_sources/`，pin 不落后。#77 随 #79 合并自动关了（不是本库关的；核对的评论补在后面）。数据文件里那句 note 对方留到下次改 `ieee80211.yaml` 时改。新增条目里本库以后用得上的：`dmg.trn_field` / `edmg.trn_field`（TRN 场的组成）、`edmg.golay_sequences_long`（256 / 512 长）、`rx60.rx_moody2023_rapp_p` / `rx60.amp_spasaro2024_rapp_p`（60 GHz 接收机压缩曲线拟合的 Rapp p）；这次都没有接。

**0.2.0 的键改名（2026-11-13，mmw60_trx#23）**：重新 pin 到 spec_sources `e573d4d`（0.2.0）。它给 17 个前缀是来源标签的键改了名（`survey.` / `derived.` 前缀：标签会变，键名不该跟着标签），值、单位、标签都没变；旧名留在各数据文件的 `aliases:` 里，至少到 0.3.0。本库 42 处调用、本地表 4 处文字、示例 08 / 09 打印的 4 行跟着改成新名；`mmw60.spec` 读旧名照样拿到条目（`.key` 是新名），同时发 `DeprecatedKeyWarning`，而 pytest 的 `filterwarnings` 把它变成错误，所以本库不留旧名。对照表在 spec_sources 的 CHANGELOG 0.2.0 一节。本地表自己的 3 条 survey、3 条 derived 不在改名之列（ROADMAP C11）。

**DMG / EDMG 单信道 PHY（2026-11-16，spec_sources#29 → #30）**：重新 pin 到 `3123b65`。vendor 的 9 个文件里只有 `data/ieee80211.yaml` 变了（vendor_check 逐字核对），其余只改出处头的 SHA。新键（都在 `ieee80211`）：`edmg.ofdm_params`、`edmg.ofdm_pilot_tones_ncb1`（导频下标随信道变，表里带各信道的中心频率与 DC 偏移）、`edmg.ofdm_pilot_values_ncb1`、`edmg.ofdm_mcs`（MCS 1–20，含 EVM）、`edmg.sc_params`、`edmg.sc_mcs`（MCS 1–21，含 EVM）、`edmg.sc_mcs_variants`、`dmg.phy_params`、`dmg.sc_mcs`、`dmg.ofdm_mcs`、`dmg.tx_evm_db`（MCS 0–24 与扩展档）、`dmg.rx_sensitivity_dbm`（MCS 0–31）；两条 derived：`edmg.ofdm_rate_mbps`、`edmg.sc_rate_mbps`。`dmg.sensitivity_assumptions` 与 `ieee80211ay.channel_centres_ghz` 由 survey 改为 spec，值不变。共享表 83 → 97 条（spec 59 → 73、survey 18 → 16、derived 6 → 8）；`spec.unverified()` 22 → 20。
出处：IEEE 802.11-2024 的许可禁止输入 AI 系统，spec_sources 改读公开的 TGad 提案文本 11-10/0433r2、R&S 白皮书 1MA220_3e（转引 802.11-2016 第 20 章）与 TGay 的六份贡献（11-17/0597r1、0628r1、0909r0、11-15/1358r9、11-18/0713r3、1152r0，动议号读自 11-17/0186r37），再由用户对照标准逐组核对一致。**EDMG 的接收灵敏度没有出处**（TGay CID 1620 只补了 EVM），要用就在本地写 assumed。DMG 的 EVM 是 2016 年标准的值（2010 年提案的旧值在条目 note 里）。本库代码读的现有键值一个没变，指纹逐位相同；示例 08 只有 `dmg.sensitivity_assumptions` 那一行的标签从 `[survey, unverified]` 变成 `[spec]`。

**EDMG OFDM 的训练场、DMG CEF 的拼法、hFilt、Golay 序列（2026-11-18，spec_sources#48 → #49）**：重新 pin 到 `65ff5e4`。vendor 的 9 个文件里只有 `data/ieee80211.yaml` 变了：新增 6 条（`edmg.ofdm_ppdu_ncb1`、`edmg.ofdm_cef_ncb1`、`edmg.ofdm_stf_ncb1`、`dmg.ofdm_preamble_hfilt`、`dmg.cef_golay_layout`、`dmg.golay_sequences`），已有条目一条没改；合并表 208 → 214、未核实仍 4，换 pin 本身指纹逐位不变（`vendor_check --strict` 117 个文件全 verbatim）。本库问的是“OFDM 包的前导怎么发”，原打算按 DMG 的混合速率前导（1.76 GHz 单载波再重采样到 2.64 GHz）建；对方的答复改了做法：**EDMG OFDM 包的数据信道用 EDMG-CEF 估**（2.64 GHz 的 OFDM 域，单流 2 个符号，各 512 + 长 GI 192 点，P = [+1, −1]），1.76 GHz 的 L-CEF 只管 L-Header 与 EDMG-Header-A。这一句公开文件里没有原文，是用户对照 IEEE 802.11-2024 确认的（该标准的许可禁止输入 AI，spec_sources 只读公开文件）。本库据此把 OFDM 的训练场换成规范的 EDMG-STF / EDMG-CEF（`ay/training.py`，`cairn/ay.md` §9e），`assumed.ay_preamble` 改写成只剩 SC 的序列与“legacy 部分不发、CFO 在 EDMG-STF 上估”两条；hFilt、L-CEF 的拼法与 Ga / Gb 的表这一轮没有用到（SC 的数要求逐位不变）。公开材料里仍没有的：DMG STF 的组成（只有长度）。pin 合并后回报对方更新 `consumers.yaml`，本库核对后关 #48。

**rho = 2 的码字（2026-11-17，spec_sources#43 → #46）**：重新 pin 到 `25b2c5e`。只有 `data/ieee80211.yaml` 的 `dmg.data_encoding` 一条变了：说明照 0433r2 21.6.3.2.2 的原文重写，新增 `sc_rho2_codeword`、`sc_rho2_pn` 两个字段，原有字段的值不变；合并表仍 208、未核实仍 4，指纹不变。**更正**：#33 时那条说明写成“把校验后半段换成数据 ⊕ PN”，是 spec_sources 读错了原文；本库照字面读觉得不合理，没有照着建，在 #43 里请对方贴原句，对方核对后更正——换的是补的 168 个零，码字为 (数据, 数据 ⊕ PN, 校验 336)，PN 是扰码 LFSR 从全 1 起、每码字重置。本库据此建了 SC MCS 1 的编码载荷（`ay.coding.RepetitionCode`），门限实测 −1.23 dB。对方的 `consumers.yaml` 已把本库登记为 pin `563cff4`、at `636208a`（spec_sources PR #45），这次的 pin 合并后再回报（已回报：本库 PR #70 合并为 `d27046b`；spec_sources PR #47（`3275349`）把登记改为 pin `25b2c5e`、at `d27046b`，本库核对一致，#43 由本库关闭）。

**控制 PHY 码字、DMG / EDMG 前导码片、EDMG OFDM 调制映射（2026-11-17，spec_sources#43 → #44）**：重新 pin 到 `563cff4`。vendor 的 9 个文件里只有 `data/ieee80211.yaml` 内容变了，其余只改出处头；合并表 203 → 208（新键 `dmg.control_phy_encoding`、`dmg.sc_ppdu_chips`、`edmg.sc_siso_preamble`、`edmg.control_mode_encoding`、`edmg.ofdm_modulation_mapping`），`unverified()` 仍 4。**#33 的三条被更正**（#33 时取的是 2010 年的 0433r2 与 2015 年的 TGay SFD，后来的 17/1806r3、19/0043r3 改过）：`dmg.control_phy` 的 STF 5120 → 6400 码片；`dmg.phy_timing` 的控制前导 3.564 → 4.291 µs、数据前导 1.745 → 1.891 µs；`edmg.short_ssw` 的位宽（Packet Type 2 → 1、RF Chain ID 2 → 3 等）。本库只有扇区扫描读控制前导：`arraylink.ssw_frame_s` 改按码字切分精确算，12.58 → 14.909 µs（前导更正与切分各占一部分）；数据前导与 short SSW 的位宽本库没有读。指纹不变。公开文件里没有的：发 Short SSW 的 PPDU 与 MCS、16 / 64-QAM 的符号内交织置换、EDMG OFDM 的填充规则。

**0.6.0（2026-11-17，mmw60_trx#63）**：重新 pin 到 `a9af261`。vendor 的 9 个文件里 4 个内容变了（`__init__.py`、`energy`、`frontend60`、`pa60`），5 个只改出处头。值变了的只有 `deepscale.node_scale_45_to_7nm` 0.175 → 0.1746（spec_sources 读了 DeepScaleTool 的 `.xlsm`：45 nm 0.63、7 nm 0.11 的查表复算，改标 derived；新条目 `deepscale.energy_by_node`），本库只在同台表 7 nm 那一节读它，数字功耗 −0.23 %。`horowitz2014.*`、`rx60.comm_iscas2015`、`antenna60.okada2013_dbi` 由 survey 改 spec（值不变），`pa60` 多 6 条 Asada 表各行的原文。vendor 进来的 +7 条（`deepscale.energy_by_node` 与 6 条 `pa60.*`），加上同一个提交（`1a70205`）里本库新加的 2 条 assumed，合并表 193 → 202 条；`unverified()` 9 → 4：vendor 的表里已没有 survey，剩的 4 条都是本库自己的 `survey.*`（pllsim 剖面文件名与 dsp_ip 的综合估计，不是文献）。spec_sources 在 PR #42（main `30a4db1`）验收、改了 `consumers.yaml`（pin `a9af261`、at `bd0b125`、issue `mmw60_trx#63`、9 个文件），2026-11-17 关闭 #63。spec_sources 要本库定的两件：ISCAS 2015 的 NF 是超外差接收机的双边带值——示例 08 照原文列一行，另加 +3 dB 的单边带一行（新 assumed `rx_nf_dsb_to_ssb_db`）；Asada 表 [5] 的峰值 PAE 原文里没有——示例 09 的统计剔掉这一格（新 assumed `pa60_table1_pae_excluded`，中位 8.5 → 8.8 %），原表的读数照样打印作对照。

**LDPC、扩展 SC 档、控制 PHY 与扇区扫描（2026-11-16，spec_sources#33 → #35 / #36，连同 0.5.0 与第 7 批）**：重新 pin 到 `76ee72a`。vendor 的 9 个文件里 5 个内容变了（`__init__.py`、`energy`、`ieee80211`、`liu2025`、`regulatory`），4 个只改出处头。新键（都在 `ieee80211`）：`dmg.ldpc_matrices`（码长 672、z = 42，码率 1/2、5/8、3/4、13/16，−1 是零块）、`dmg.ldpc_r7_8_punctured`、`dmg.sc_mcs_extended`（MCS 9.1、12.1–12.6）、`dmg.data_encoding`（扰码 x⁷ + x⁴ + 1、SC / OFDM 的码字数与填充）、`dmg.control_phy` 与 derived `dmg.control_phy_rate_bps`（27.5 Mb/s）、`dmg.phy_timing`、`dmg.ssw_frame`、`edmg.ldpc_672_r7_8`、`edmg.ldpc_1344_lifting`、`edmg.sc_encoding`、`edmg.short_ssw`。没给的：EDMG 的灵敏度（公开材料里没有，`assumed.ay_sensitivity` 留着）、EDMG OFDM 的填充、BRP / TRN。本库代码读的键里值变了的只有 `adc_survey.walden_fom_fj`（70 → 70.815，由 Murmann 表 6 行复算的中位数，改标 derived）与区间（[38.4, 120.2] → [38.36, 120.19]）：转换器功耗 ×1.0116，示例 02 / 04 / 06 / 09 / 10 / 11 的 pJ/bit 跟着涨 0.1–1 %（转换器占比越大涨得越多），MCS 上限、底板、排名一个不动（示例 04 §6 重跑核对）；指纹不含功耗列，逐位相同。其余是 survey 改 spec（`fcc15255.*`、`liu2025.per_target`、802.11 的 4 条），`spec.unverified()` 20 → 9。两处测试原把 Walden 写死成 70 fJ、拿 `liu2025.per_target` 当未核实的例子，已改。新键在 mmw60_trx#61 接上（`cairn/ay.md` §9c / §9d）。spec_sources 在 PR #37（main `b16245a`）更新了 `consumers.yaml`（pin `76ee72a`、at `53a9a16`、9 个文件），本库核对合并表 193 条、未核实 9 条后关闭 #33（2026-11-16）。它们记下而没给的两处——控制 PHY 把头部与数据切成码字的规则、EDMG PPDU 的前导长度——在本库 ROADMAP，按需另开 issue。

**0.3.0（2026-11-13，mmw60_trx#25）**：重新 pin 到 spec_sources `9a443ba`。TGad 评估方法学的 9 条由 survey 改成 spec 并新增 4 条（见“原文没给、从别处拿的”一节的更正），0.2.0 的 17 个别名退役——旧名现在是 KeyError，本库在 #23 已改净。数值一个不变，指纹逐位不变。垫片的别名路径留着给下一次改名用，测试用一个人造别名守它；另加一条守卫：本地表说明文字里点名的键必须是现存的键。

## Liu 2025 的版本

| 版本 | 日期 | 有什么 |
|---|---|---|
| arXiv 2309.16813 **v1** | 2023-09-28 | Table I / II、**Fig. 4 PER 曲线**（只有"有损伤"一组）、§V-A 设定 |
| arXiv **v2** | 2024-07-08 | 同样的正文，加了"without considering these non-idealities"的描述，但**图被删了**，正文 "Fig." 引用悬空 |
| IEEE Commun. Mag. **63**(3) 69–75，2025-03，doi 10.1109/MCOM.002.2400059 | — | 刊出版，2026-11-15 由用户提供 PDF（华为授权的下载件，不进本仓库）。**Fig. 3 PER 曲线有两组**：实线有损伤、虚线 "ideal"；Table I 的 16× 一列改成 802.11ac 基准；接收机那句话改了；PN 与 PA 模型都引 [15] |

本库的读图值（`liu2025_fig4.yaml`）原来来自 v1 第 5 页 300 dpi 渲染，精度约 ±0.3 dB，当作“有损伤”一组。
**更正（2026-11-15）**：刊出版的 Fig. 3 里，v1 那 9 条曲线逐点是虚线的 ideal 组；实线的有损伤组是另画的（MCS0 约 4.6 dB、MCS1 约 7.9–8.1 dB，MCS4 到 31 dB 仍停在 PER 0.05–0.1）。读图文件改成两组，有损伤组从刊出版第 6 页 400 dpi 渲染读。上一句“v2 正文说的无损伤曲线在任何可得版本里都没有”不成立：刊出版里有，而且就是 v1 那一组。
刊出版与 v1 / v2 的其他差别（spec_sources 的 `liu2025.*` 仍按 arXiv 记，还没改；要不要给它开 issue 等用户定）：
- Table I：16× 一列是 “16x 802.11ac”，子载波间隔 5 MHz、IDFT 周期 200 ns、带宽 320 / 640 / 1280 / 2560 MHz、点数 64–512（arXiv 是 11be 基准 1.25 MHz、800 ns、到 5120 MHz）。动 `liu2025.table1_scs_hz`、`liu2025.table1_bandwidth_hz`。
- 接收机：“we refrained from using estimation and compensation algorithms for CFO and used phase tracking only on the receiving end”（arXiv 是 “for CFO and PN”）；Discussion 补了 “the CFO can be estimated and compensated, but this is an algorithmic issue”。动 `liu2025.receiver_cfo_statement`。CFO 那处矛盾照旧：同一段仍用 L-STF 自相关的捕获范围推出 K > 4.7。
- Table II 多了 “Total oscillator inaccuracy 40 ppm”“PN PSD0 −93 dBc/Hz”“PA backoff 8 dB” 等行：这些 survey 条目可以凭表格原文升成 spec。
- 相噪模型与 modified Rapp 都引 [15] C.-S. Choi et al., “RF Impairment Models for 60GHz-Band SYS/PHY Simulation”, IEEE 802.15-06-0477-01-003c, 2006-11（802.15.3c 的文件），不是本库 Rapp 参数所取的 TGad 评估方法学 11-09/0296。
- §“Integrated mmWave”：“sector sweep is performed in the 60 GHz band, but the sequences can be triggered or scheduled from a sub-7 GHz band, and feedback can be provided in sub-7 GHz band as well”——阵列层 MLO 触发训练（`assumed.array_training`）的出处。

更正（2026-11-15，spec_sources#26）：上面“`liu2025.*` 仍按 arXiv 记”已不成立。spec_sources 在 `7aae876` 按刊出版重读，本库重新 pin：18 条值不变、survey 改 spec；`liu2025.table1_scs_hz`（16× = 5 MHz）、`liu2025.table1_bandwidth_hz`（16× 到 2560 MHz）、`liu2025.receiver_cfo_statement`（“…for CFO and used phase tracking only on the receiving end”）3 条改值并改 spec；新收 `liu2025.table1_idft_period_s`、`liu2025.table1_idft_size`、`liu2025.cfo_algorithm_statement`（Discussion 那句）、`liu2025.mlo_bf_training_statement`（上一条的原话）。仍是 survey 的只剩 `liu2025.per_target`：刊出版正文没有 “specified PER (10^-2)” 那句。本库代码读的 12 个键值都没变（指纹逐位相同）。

## 原文给了的（2026-11-15 起除 PER 目标外都是 spec）

MCS 0/1/4、VHT、11ad CR 信道、1T1R、73.44 GHz（11ay channel 8）、4096 B、20 + 20 ppm → ±2.94 MHz、相噪 1 极 1 零（1 MHz / 100 MHz / −93 dBc/Hz）、modified Rapp OBO 8 dB、STF/LTF 捕获 ±625 / ±156.25 kHz、门槛 5.88 MHz 与 4.7、PER 目标 1e-2、"refrained from using estimation and compensation algorithms for CFO and PN"。
更正（2026-11-15，spec_sources `7aae876`）：这些条目按刊出版对过原文，除 PER 目标 1e-2（`liu2025.per_target`，刊出版没有那句）外都改成 spec；接收机那句按刊出版是 “…for CFO and used phase tracking only on the receiving end”。

## 读过原文的（spec，带 quote 与 section；2026-11-12 起）

本库第一批 `source: spec` 条目，都在 ROADMAP D4 这一轮（原文经放行站点后直接下载，没有绕任何访问校验）：

- `rx60.comm_asada2011`：Asada et al., A-SSCC 2011，作者实验室站点上的论文 PDF。§V 与 Table III：接收变频增益 27 dB（高增益）/ 17 dB（低增益），“The entire noise figure is less than 6.1 dB, and the measured IIP3 is −20 dBm”，封装内天线 2 dBi。同一张表还有发射 P1dB 5.4 dBm、Psat 6.5 dBm、相噪 −94.2 dBc/Hz @ 1 MHz（60.48 GHz）。没说 IIP3 是哪一档增益下量的。
- `rx60.radar_iwr6843`：TI SWRS219F（2025-04 修订）§7.9 RF Specification：NF 12 dB、带外 P1dB −12 dBm（脚注：10 kHz 连续波）、最大增益 48 dB、范围 18 dB、发射 12 dBm，全部是典型值。带内 P1dB 在 Figure 7-2 里，是图。
- `rx60.radar_iwr6843_fig7_2`：同一份手册第 32 页的图 7-2（把页面渲染出来读图）：增益 30 / 36 / 40 / 44 / 48 dB 上 NF 15.6 / 12.2 / 11.0 / 10.5 / 10.3 dB，带内 P1dB −24 / −30 / −34 / −38 / −42 dBm。fmcw_radar 先读出，本库对着图核过。带内与带外（−12 dBm）是两个量。
- `isolation.tx_rx_tue2018`：Adela et al., IEEE TAP vol. 66, 2018，TU/e 研究门户上的**摘要**（正文没有读）：57–64 GHz 收发隔离 40 dB，比不加 EBG 好 15–20 dB。正文由 fmcw_radar 读过，本库转述在条目备注里：不加 EBG 的整机 21–27 dB 是仿真，天线级 21–28 dB 是实测。
- `dmg.rx_max_input_dbm`：ITU-R M.2003 (03/2012) Annex 1 §2.4.6：“at least −33 dBm”。**现行版 M.2003-2 (01/2018) 同一节改成了接收天线处 10 µW/cm²**；60.48 GHz 下折合 −37.1 dBm（0 dBi）/ −31.1 dBm（6 dBi）。

60 GHz PA（示例 09，2026-11-12）：三篇东工大 65 nm 60 GHz CMOS PA 的论文 PDF，作者实验室站点直接下载：
- `pa60.asada_eumc2011`（基准档）：增益 23.2 dB、P1dB 10.0 dBm、Psat 14.6 dBm、峰值 PAE 16.3 %、P1dB 处 7.9 %、135 mW @ 1.2 V。会议名按文件路径是 EuMC 2011，PDF 本身没印。
- `pa60.wu_asscc2012`：末级 1.0 V 时 Psat 13.2 / P1dB 10.2 dBm / PAE 15.0 %，0.7 V 时 10.1 / 5.8 / 8.1 %。
- `pa60.ning_elex2011`：IEICE ELEX 2011，增益 9.8 dB、P1dB 9.4、Psat 11.7 dBm、PAE 14.3 % / P1dB 处 12.0 %。
- `pa60.eumc2011_table1`：Asada 那篇的 Table I，14 颗 60 GHz CMOS PA 的汇编。是那篇转引的，各行原文本库没读，只用来看分布。
  更正（2026-11-14，mmw60_trx#27）：spec_sources 0.4.0 逐篇读了其中 7 行的原文，新增 7 条 spec（`pa60.chan_isscc2009`、`pa60.lai_isscc2010`、`pa60.law_isscc2010`、`pa60.kuo_mwcl2009`、`pa60.jin_esscirc2007`、`pa60.tanomura_isscc2008`、`pa60.martineau_isscc2010`），这 7 行的 P1dB、Psat、峰值 PAE 与原文相同，表的值不动。读原文得出三点：[1] 的 9.0 dB 原作者归因于偏置不当；[11] 是 48 / 52 GHz 的数；[13] 那行的增益是 0.7 V 的值、其余三格是 1.0 V 的。剩下 6 行（[5] [7] [8] [10] [12] [14]）仍是二手。表重新 pin 到 `8e5f2e2`（0.4.0）后合并表 137 条。
  更正（2026-11-17，mmw60_trx#63）：spec_sources 0.6.0 读了其余 6 行（`pa60.suzuki_isscc2008`、`pa60.kurita_rfic2009`、`pa60.bohsali_rfic2009`、`pa60.dawn_ims2009`、`pa60.pinel_isscc2008`、`pa60.chowdhury_isscc2008`），13 篇引文都读过了。P1dB、Psat 全对；峰值 PAE 只有 [5] 一格原文里没有（Suzuki 没给效率），示例 09 的统计剔掉它（`assumed.pa60_table1_pae_excluded`，中位 8.5 → 8.8 %）。
- `rx60.comm_asada2011` 补了发射侧（变频增益 16 dB、P1dB 5.4、Psat 6.5 dBm）：那是收发机的发射输出，没有单独 PA 级。
- `pa60.asada_eumc2011_rapp_p` = 1.286：使 Rapp 的 Psat − P1dB 等于 4.6 dB 的平滑度，`tests/test_pa60.py` 复算。`assumed.pa60_surveyed_pick` 说基准档取哪一篇。
- 没出处的：AM/PM（三篇都不给，仍用 11ad 的）。`assumed.pa60_psat_dbm` / `assumed.pa60_pae_max` 的备注里加了与测量值的对照。
- 2026-11-12 起拓扑 A / B 的预设（`zero_if_60ghz`，以及建在它上面的 `if_extender_60ghz` / `wifi7_chain_k1`）取 `assumed.pa60_surveyed_pick`：Psat 14.6 dBm、增益 23.2 dB、峰值 PAE 16.3 %、p = 1.286。回退那时仍从 Psat 8 dB（Pout 6.6 dBm），2026-11-13 起按下一段的规则取 7.5 dB（Pout 7.1 dBm）。
  `assumed.pa60_psat_dbm` / `assumed.pa60_gain_db` / `assumed.pa60_pae_max` 现在只由 `config.tgad_em_pa` 读（旧的 11ad EM PA，连同 Liu 的 8 dB 回退，作灵敏度行）。Liu 的预设 `liu2025_table2` 不变，仍是 11ad EM 的 Rapp、8 dB。
  （之前预设用的就是这三条 assumed 加 `tgad_em.pa_rapp_p` 的 0.81。）

PA 的工作点（2026-11-13，ROADMAP C10）：
- `pa60.wu_isscc2015`（spec）：Wu 等 ISSCC 2015 paper 19.5 的报告幻灯片（作者实验室站点的 PDF，两页渲染出来读图）。65 nm 60 GHz 收发机，单载波 16-QAM 7 Gb/s；发射机平均输出 9.3 dBm 时 TX EVM 碰到幻灯片上标的 “IEEE802.11ad MCS12(16QAM) specification” −21 dB 线；对比表的 Pout 一栏就写 “@TX EVM = −21dB”。单独 PA 的 P1dB 约 7.0 dBm 是读图。−21 dB 是幻灯片上的规范线，802.11ad 条文本身没读。
- `assumed.pa60_operating_rule`：预设的回退 = PA 单独在 OFDM 样的高斯包络上 EVM 刚好 −21 dB 的回退（`frontend.grid.obo_for_isolated_evm`）。只看 PA 单独，是为了同台表各行共用一个前端实例（铁律 2）；读法取自上一条，数不是。
- `derived.pa60_obo_at_evm_limit_db` = 7.5 dB（算出 7.457，种子 1–5 为 7.46–7.59）：`tests/test_pa60.py` 复算。灵敏度在示例 09 §2：去掉 AM/PM 7.06，汇编表中位形状 6.74，11ad 形状 9.97 dB。
- 想读而没去绕的：MDPI 上一篇 22 nm 60 GHz PA（可能给 OFDM 工作点）对脚本访问返回 403，没有去绕。

## 被下游消费的条目（历史；2026-11-13 起已不由本库守）

（2026-11-13：下面这三条已随迁移进了 spec_sources 的 `data/frontend60.yaml`，键名与值不变；共享库在它的 `consumers.yaml` 登记谁读哪条。
更正（同日，mmw60_trx#23）：据 spec_sources 在 #21 的验收评论，fmcw_radar 已迁完（fmcw_radar#13，`79d040a`），不再 vendor 本库的表；本库的守卫测试 `test_entries_a_downstream_library_reads_keep_their_keys_fields_and_values` 已删，这几条的消费者由 spec_sources 的 `consumers.yaml` 登记、它的测试守。本库没有读 fmcw_radar 的仓库。下面留作当时的记录。）

fmcw_radar 从 0.2.8 起（它的 main@`7685bb3`，fmcw_radar#11）vendor 本库的两个文件：`src/mmw60/spec.py` 与 `src/mmw60/data/spec/survey.yaml`，pin 在本库 `ef0f00c`，逐字节校验。它没有 vendor `Frontend60`（依赖整条 wifitrx 收发链，对只读几个数的雷达太重），所以读的是来源表，不是对象。以上是对方在 mmw60_trx#14 上的说明（评论 6823377875），本库没有读对方的仓库。

| 它读的量 | 本库的条目与字段 | 值 |
|---|---|---|
| 发射功率 | `rx60.radar_iwr6843` 的 `tx_power_dbm` | 12 dBm |
| NF | `rx60.radar_iwr6843` 的 `nf_db` | 12 dB |
| 带外压缩点 | `rx60.radar_iwr6843` 的 `p1db_in_oob_dbm` | −12 dBm |
| 带内压缩点 | `rx60.radar_iwr6843_fig7_2` 里增益 40 dB 那一点 | −34 dBm |
| 收发隔离 | `isolation.tx_rx_tue2018` 的 `with_ebg_db − improvement_max_db` | 20 dB |

对方加载时核对这五个数与它自己的表相等：本库改数、改键名或改字段结构，它下次重新 pin 时直接加载失败。所以动这三条或 `spec.py` 的公开名字之前，要在 CHANGELOG 里写明，并同步改 `tests/test_spec_sources.py::test_entries_a_downstream_library_reads_keep_their_keys_fields_and_values`（这条测试就是为了让改动不被悄悄带过去）。

`Frontend60` 上的三个面（`rx_front`、`tx_rx_isolation_db`、两个天线增益）目前没有下游在读，消费者是本库自己的示例 08 与链路预算。对方没有读天线增益与接收增益档，理由是天线增益是设计选择：本库读到的封装内 2 dBi 与它读到的板上 8 元阵约 12 dBi 都不是 MIMO 的单个阵元。

### jcas60 读本库的什么（2026-11-24 起，mmw60_trx#89；它 pin 在 `cfb401a`）

不由本库的测试守（它整份 vendor、逐字节核对，重新 pin 时自己会看到变化）；记在这里是为了改这几处之前知道有人在读：

- `src/mmw60/data/spec/survey.yaml` 整份（用 spec_sources 的 `load_table` 按键读）：`assumed.ay_sc_pulse`（滚降 0.25）、`assumed.converter_enob_ref` / `converter_bits_per_octave` / `converter_backoff_db`（10 bit / 0.5 bit 每倍频程 / 12 dB）。
- `examples/expected/04_comparison_table.txt` 整份：读 `ay_sc EDMG channel 2` 一行校准后的速率（MCS14，4620 Mb/s）。**这一行的格式要变时在 CHANGELOG 里提一句**（它的请求）。
- `src/mmw60/ay/golay.py`（逐字 vendor）；`src/mmw60/ay/preamble.py` 是为它建的（`cairn/ay.md` §9g），合并后它重新 pin 再拷。
- 它没有 vendor `Frontend60`：“同一套前端”在它那里指同一组数字，不是同一个对象（fmcw_radar 0.2.8 的同一个决定）。

## 原文没给、从别处拿的（survey，未核实）

- Rapp 参数：IEEE 802.11-09/0296r16（TGad EM）CMOS PA，g = 4.65、Asat = 0.58、p = 0.81、α = 2560、β = 0.114、q1 = 2.4、q2 = 2.3——来自搜索命中的文档摘录，.doc 原文未读（r09 版是 5 / 0.6 / 0.71）。公式形状按记忆。
- 相噪 PSD 形状 PSD0·(1+(f/f_z)²)/(1+(f/f_p)²)：TGad EM 的写法（它的 PSD0 是 −90，Liu 用 −93）。
- **更正（2026-11-13，mmw60_trx#25）**：上面两条已不再是 survey。spec_sources 0.3.0 读了 r16 原文（并取 r09 对照；公式是 .doc 里嵌入的公式对象，转 PDF 后渲染第 4–5 页读的），9 条 `tgad_em.*`（Rapp 三个参数、AM/PM 四个参数、两个公式形状）改成 spec，带 quote 与 section；数与形状和原来逐个相同，“公式形状按记忆”这一句被原文证实。同时新增 4 条 spec：`tgad_em.pn_params`（PSD0 −90 dBc/Hz、fp 1 MHz、fz 100 MHz、PSD(∞) −130 dBc/Hz）、`tgad_em.pn_sides`（相噪在收发两侧各加一份）、`tgad_em.pa_backoff_definition`（回退 = 10·log10(平均发射功率 / Psat)）、`tgad_em.pa_backoff_recommended_db`（OFDM 8 dB、单载波 0.5 dB，推荐值）。本库 `assumed.pn_apply_sides` 与 `assumed.pa_obo_reference` 的取法和这两条原文一致，说明里已指过去；它们仍是 assumed，因为 Liu 本人没说。合并后的表 130 条，未核实的从 51 降到 42。
- VHT MCS 表（N_SD = 52、N_DBPS 26/52/156）、交织 N_COL = 13、BCC 133/171、扰码 x⁷+x⁴+1：802.11 的通用知识，原文未贴入。
- FCC 15.255 的 40 / 43 dBm：里程碑 1 用。
- 802.11 LDPC 的 12 张原型矩阵（`data/spec/ldpc_80211.yaml`，A2）：规范 Annex F 原文未贴入，取两份独立公开转录（simgunz/802.11n-ldpc、tavildar/LDPC，MIT）逐项比对相同，再按双对角结构逐张校验；EHT 的 N_SD、D_TM、LDPC PPDU 流程阈值（912 / 1464 / 2916、10 % / 1.2 / 30 %）同样 survey。
- 同台表 pJ/bit 列（A3）：Walden FoM 70.815 fJ（38.36–120.19，`derived`：Murmann 表里 6 行 TI-SAR 的中位数与两端；spec_sources@76ee72a 按原文件复算，之前是取整的 70 fJ、survey）与 45 → 7 nm 能量比 0.175 经 Halo 的 `PowerCoefficients` 转引 Murmann / DeepScaleTool；pllsim wu19 时钟剖面是 Halo 随库数据（模型输出，不是实测）。
- PA 记忆研究（示例 07，2026-11-11）：`assumed.pa_memory_model`（wifitrx / PA_DPD 的参考 PA，sub-7 GHz WiFi PA 的模型，不是 60 GHz 器件）、`assumed.pa_memory_fir_fs_hz`（80 MS/s，即 12.5 ns 一个抽头）及其灵敏度档、回退扫描的格点（细 / 粗）、目标 EVM（−25 / −27 dB）、DPD 抽头间隔候选，全部是本库的 assumed；60 GHz PA 的记忆时间常数没有查到出处。
- pllsim ×10 剖面（`survey.clock_profile_wu19_x10`，2026-11-11）：pll_simulator@d67043e 的 CLI 在本地生成（命令在条目的 cite 里），wu19 预设重调到 6.048 GHz 再过对方的 ×10 倍频器模型；同样是模型输出，不是实测。倍频器底噪 −150 dBc/Hz 与谐波抑制 40 dB 是本库的 assumed，没有出处。2026-12-25 在 pll_simulator@2699caa 上重导（×10 四档与 ×9 一份，mmw60_trx#108）：对方的模型在两次导出之间改了三处，带内低 0.13–0.21 dB；这类条目的数跟着对方的模型走，cite 里的 SHA 是哪一次导出，文件里的提交号戳由测试对着。不带倍频器的那一份（`survey.clock_profile_wu19`，Halo_Serdes 随库数据，pllsim 0.9.6）没有重导：它只留给理想 ×N 规律的测试。
- 前端的三个面（示例 08，2026-11-12，ROADMAP D4）里还没读到原文的三条：`rx60.comm_iscas2015`（ISCAS 2015，NF 7.1 dB；64 dB 是含基带的整机增益，不用）、`antenna60.okada2013_dbi`（JSSC 2013，6 dBi）——这两条在 IEEE Xplore，对脚本访问返回空页，没有去绕；`dmg.sensitivity_assumptions`（802.11ad 灵敏度表的前提 NF 10 dB / 实现损耗 5 dB，二手转引；ITU-R M.2003 里没有这两个数）。三条都只作灵敏度档。**更正（2026-11-16，spec_sources#29）**：`dmg.sensitivity_assumptions` 已对原文核过、改为 spec（值不变），没读到的只剩前两条。**更正（2026-11-17，spec_sources 0.6.0，mmw60_trx#63）**：这两条也读了原文、改为 spec，值不变。ISCAS 2015 那颗是超外差接收机（RF 先到约 12 GHz 中频），7.1 dB 是**双边带** NF、三个信道上的最小值；当单边带接收机用约再高 3 dB。本库示例 08 两行都列（新 assumed `rx_nf_dsb_to_ssb_db`）。基准档取的 Asada 2011 是直接变频，与本库零中频的链同一类，不受影响。没有查到任何数据手册直接给收发隔离度。**已删的一条**：`survey.antenna60_bgt60_an600_dbi`（2 / 3.5 / 5 dBi）。这组数是 fmcw_radar 在 mmw60_trx#14 上贴的搜索摘要，对方读了 AN600 原文（Rev. 2.40）后撤回：文件里没有天线增益，只有归一化方向图。教训：转引别人的搜索摘要，等于未核实再套一层。

## 本库自己定的（assumed；每条在示例 00 有灵敏度行或在 LOG 有数字）

基准带宽 20 MHz；SNR = 每有效子载波 Es/N0；相噪 TX/RX 各一份；CR 信道 = 指数 PDP 7 ns rms + LOS/散射 10 dB；OBO 参考 Psat（另给 P1dB）；信道估计平滑 3 音（里程碑 0 的接收机；`zero_if_60ghz` 预设逐包自动选，上限 9 音 `assumed.ce_smooth_max_tones`）；跨符号 CPE 合并窗 17 个符号（`assumed.cpe_window_symbols`，示例 00 有 5 / 33 的灵敏度行）；genie 定时；只建 L-STF / L-LTF / Data；扰码种子 93。

拓扑 A（A1）的一组：IF 6.48 GHz、固定 LO ×3、IF 带通（Chebyshev-I 5 阶 0.5 dB、通带 1.2 GHz）、镜像抑制 30 dB、芯片 seed 5 与 4 倍过采样、MLO 的 sub-7 链路 5.5 GHz / 20 dB、同源晶振；每条在示例 06 §7 有灵敏度行（`cairn/topology-a.md` §9）。

A3 的 pJ/bit 列另有一组只进功率列、不碰 EVM 的 assumed：PA 的 B 类回退规律（峰值 PAE 2026-11-12 起取测量的 16.3 %，经 `assumed.pa60_surveyed_pick`；之前是 `assumed.pa60_pae_max` 的 20 %，现在只由 `config.tgad_em_pa` 读）、60 GHz / sub-7 频综 40 / 20 mW、数字字宽 16 bit、理想 ×N 的 20·log10 搬移；每条在示例 04 §6 的灵敏度表里有两端的数（`cairn/comparison-table.md` §5）。

前端三个面的一组（示例 08）：`assumed.rx60_ladder_shape`（原文只给高 / 低两档增益与一个 NF、一个 IIP3，八档梯子是 wifitrx 的整体平移，换档电平按 wifitrx 的平衡点规则）、`assumed.rx60_p1db_from_iip3_db`（9.6 dB）、`assumed.frontend_faces_pick`（基准档各取哪个数：接收机与天线取同一颗通信收发机，隔离取减出来的下端 20 dB）。2026-11-18 起预设带这一档里的接收前端（ROADMAP C9）：`assumed.preset_rx_front` 记取舍——只取 `frontend_faces_pick` 里接收机的三个数（NF、IIP3、高增益档增益），隔离不进预设，6 GHz 的 K = 1 行单独仿真时仍是 wifitrx 的梯子；天线同日稍后也进了预设（`assumed.preset_antenna`：`frontend_faces_pick` 的 2 dBi，收发同一副，阵列上是单元增益，K = 1 行仍 0 dBi）；同日 `assumed.rx_dc_dbc` 的说明补上它是混频器输出处的绝对电平、不随前端增益走，`assumed.ifext_rx_front60` 补上芯片取共享前端自己的链时不串 LNA，`derived.irr_after_cal_measured_db` 随示例 03 重导。（2026-11-18 之前这里写“预设不用这一档；示例 08 每张表都是灵敏度行”。）

阵列层的一组（示例 10，2026-11-14）：`assumed.array_geometry` / `array_phase_bits` / `array_element_errors` / `array_codebook` / `array_training`（`cairn/array-layer.md`），以及 `assumed.oxygen_absorption`——60 GHz 氧吸收取 15 dB/km 的估算值，没有查原文（用户 2026-11-14 定先用估算、不向 spec_sources 开 issue），只进距离、不进路径损耗；示例 10 §3b 有 0 / 10 / 20 dB/km 的灵敏度行。

## 本库自己量的（derived）

- `data/spec/per_thresholds.yaml`：各 MCS 的 ideal PER 门限（`tools/measure_thresholds.py`）。不是规范数，是这份代码的接收机的性质（C1–C3 后是改进的那一档，比里程碑 0 的接收机低 0.1–2.8 dB）；`tests/test_thresholds.py` 复量一个点守着它不与代码漂开。2026-11-15 起（C6）夹住 1e-2 的两点续跑到 60 错包 / 3000 包，每个门限旁记 95 % 自助区间 `ci_db`（`spec.per_threshold_ci_db`；中位宽 0.12 dB），测试守着“有门限就有区间、门限在区间里、宽度上限”。
- `derived.irr_after_cal_measured_db`：示例 03 实测的校准后 IRR，同台表的 IQcal 列读它。2026-11-17 按 wifitrx 0.7.41（wifi_trx_cal#6）上的示例 03 重导：20 / 80 / 160 / 320 / 640 / 2560 MHz 为 57.5 / 55.7 / 52.9 / 52.3 / 47.2 / 39.4 dB（2026-11-13 按校准跑在预设 PA 工作点上重导的 57.3 / 55.9 / 53.4 / 51.9 / 48.1 / 40.2；2026-11-12 默认驱动、测量的 PA：56.3 / 56.8 / 52.9 / 50.9 / 47.6 / 38.5；换 PA 之前 55.3 / 55.2 / 50.4 / 51.1 / 46.5 / 37.9）。

## 要原文才能关掉的问题

1. Liu 2025 的 Rapp 参数与 OBO 定义：刊出版（2026-11-15 读）也没给数，只引 [15] IEEE 802.15-06-0477-01-003c（Choi 等，802.15.3c 的 60 GHz 射频损伤模型）。**[15] 2026-11-15 已读**（公开，`mentor.ieee.org/802.15/dcn/06/15-06-0477-01-003c-rf-impairment-models-60ghz-band-sysphy-simulation.pdf`）：修正 Rapp 只给公式、没给数（slide 13：“Without fixing parameters in proposed model, we cannot match these models to actual 60GHz component measurement results”）；回退是相对 Psat 的输出回退（slide 15 转引 802.11n IM1 “PA Backoff = -10 log10(Average TX Power/Psat)”），与本库字面读法一致；相噪一极一零，建议值 PSD(0) = −87 dBc/Hz、1 MHz / 100 MHz（slide 9），Liu 的 −93 是 slide 10 四档示例之一。它引的 PA 文件 15-06-0396-01-003c（slide 10）给的是 NEC GaAs pHEMT 60 GHz PA 的 Ghorbani 拟合：x1 = 10、x2 = 0.71、x3 = 4.66、x4 = 0，y1 = −5.4×10⁴、y2 = 4、y3 = 2980、y4 = 0.11，与 TGad EM 的 g = 4.65、α = 2560、β = 0.114 量级很近，像是同一颗 PA 的拟合（未核实）。所以 Liu 的 PA 参数仍是未知，但“与本库不是一个量级”的可能性变小。这些数已请 spec_sources 收（spec_sources#26）。
   **更正（2026-11-15，spec_sources#26 复算）**：“同一颗 PA”不成立。4.65 / 4.66、2560 / 2980、0.114 / 0.11 在两个模型里是不同位置的参数，曲线也不同：TGad 那颗 CMOS PA 约 0.58 V 饱和、AM-PM 为正（u = 0.3 V 时 +13.9°），0396 那颗 NEC GaAs pHEMT 约 1.5 V 饱和、AM-PM −17.4°。所以上一句“与本库不是一个量级的可能性变小”也撤回：0396 给不出 Liu 那颗 PA 的任何约束。另：0396 slide 10 印的公式分子少了指数，要按 x1·u^x2 / (1 + x3·u^x2) + x4·u（AM-PM 同理）用，照印出来的算 u = 0.3 V 处 AM-PM 是 −644°。四条已在 `tg3c.*`（`data/ieee802153c.yaml`，本库随 `7aae876` vendor）：`tg3c.pn_model`、`tg3c.pn_psd0_examples_dbchz`、`tg3c.pa_modified_rapp_shape`、`tg3c.pa_ghorbani_nec_gaas`。
2. 11ad CR 信道的 tap 表（Maltsev 11-09/0334；拿到后 `TapTableChannel` 直接接，`cairn/Reference/` 放原文）。
3. ~~IEEE 802.11-09/0296r16 原文：把 `tgad_em.*` 从 survey 改成 spec。~~ 已由 spec_sources 0.3.0 关掉（2026-11-13，mmw60_trx#25）。
4. 前端三个面还剩三条 survey（上面“前端的三个面”一条）：ISCAS 2015 与 Okada 2013 要 IEEE Xplore 的访问权或 PDF；802.11ad 灵敏度表的前提与最大输入电平要标准条文。（2026-11-17 已解：三条都由 spec_sources 读了原文，最后两条随 0.6.0 进来。）另外两处读了原文仍没有答案：Asada 2011 的 IIP3 对应哪一档增益；TU/e 2018 正文里不加隔离结构时的隔离度到底给没给（只读了摘要）；通信接收前端的带外压缩点（基带高通之前）没有任何出处。
5. 60 GHz 氧吸收（ITU-R P.676，海平面、按载频）：现在是 `assumed.oxygen_absorption` 的估算 15 dB/km（ROADMAP B）；有原文后进 spec_sources，本库删掉这条 assumed。
