---
name: course-study-dsh
description: DeepSeek Harness 专用的网课减负技能。静音、按平台官方菜单允许的速率把学习通课程的视频看完，用字幕原话回答弹题，章节测验先取证再按授权提交；证据不足就拒答。只在当前 harness 配置的 mcp-browser 通道下操作页面，一个账号一条通道。
---

# 课程助手（DeepSeek Harness 版）

给 DeepSeek Harness 用的网课减负技能：**把视频看完、把弹题答对、把章节测验的证据摆出来**。不刷倍数、不伪造心跳、不碰上报接口。
Harness 的通道事实、已实测范围与调用预算在 [DSH 运行说明](references/dsh-runtime.md)；只读需要的部分，不要一次加载全部材料。

## 开始

1. 确认当前工具面：当前账号对应的 `mcp__browser__browser_*`、`mcp__browser2__browser_*` 或 `mcp__browser3__browser_*`（一个账号只用一条）、`pwsh`、`read/edit`。缺少受支持的浏览器通道时只做离线工作，不去找隐藏调试接口或自建 CDP 脚本。
2. 先读 `local/private.toml`：没有文件就按证据模式（`mode=evidence`、`submit=false`）；有则按其 `mode` 与 `submit` 执行，并在记录里写明本次模式。然后确定平台、课程、账号别名、任务类型与已有授权；续跑先读 `local/CURRENT_HANDOFF.md` 与 `local/active-session.json`，再核验平台实际状态。
   **证据模式**下章节测验只读：打开答题页、截图/OCR、摆证据，**不点选项、不点提交、不重开**；视频和弹题照常完成。打开答题页会生成 `#workAnswerId`，平台学习记录里会标成**已查看**（无分数、不是已完成）；1.2.3 实测 `#addTimes` 仍为 0、没有消耗提交次数，但“已查看”是可见痕迹。用户明确不想留下查看记录时，停在目录并报告“测验未打开”，不要自行打开。
   **说明义务（不要省）**：第一次接手或用户从没提过模式时，主动告诉对方这个技能**有自动作答并提交**的能力，也有**无字幕 ASR 转写**的能力，两者默认关闭；把 [两个开关](README.md)（`mode` / `submit` / `redo_once` / `[asr] enabled`）和风险摆出来，由用户自己决定改不改。用户没明确要求就保持只读，并在汇报末尾写一句“当前只读；要自动提交需自行改 `local/private.toml`”。
3. **先确认要做哪一个功能**，再只读那一条流程（详见 [四种功能](references/modes.md)）：

   | # | 功能 | 产出 | 流程 | 平台知识 |
   |---|---|---|---|---|
   | 1 | 全节点完成：视频 + 弹题 + 章节测验 | 该节点任务点全亮 | [单节点快速配方](references/quickstart.md) → [网课流程](references/course-flow.md) | [学习通](references/chaoxing.md) |
   | 2 | 单独完成视频 **或** 单独完成章节测验 | 只推进其中一个任务点 | [四种功能](references/modes.md) §2a / §2b | 同上 |
   | 3 | 形成课程题库（只读） | `knowledge/<course>/bank.json` + `bank.md` | [题库取数](references/bank.md) | 结果页明文；正确答案是否可见每课一策；`bank.md` 不写题号、正确选项打 `✓` |
   | 4 | 总结课程知识文档 | `knowledge/<course>/knowledge.md` | [知识总结](references/knowledge.md) | 只收能出选择题/判断题的客观知识；无字幕节由 `[asr]` 开关决定做不做 |

   其他参考：摸不清的现象先查 [现场笔记](references/field-notes.md)；两个账号 / 两条通道看 [多账号运行](references/multi-account.md)；
   有无新课件/测验、截止时间走网课流程的列表巡检，先停在列表，开始测验是后续独立动作。

   3、4 是**只读**功能（不点选项、不提交、不重做）；1、2 会写平台状态，必须有本次授权。同一账号、同一标签同一时间只跑一个功能。

4. 使用独立任务目录 `runs/<task-id>/`，记录账号别名、课程键、当前标签/执行器、已有授权、进行中的测验和证据。格式见 [状态与交接](references/state.md)。
   节点结束**先把 `runs/<task-id>/evidence.json` 写到盘上再汇报**（视频时长、倍率与 `rate_source`、弹题题干与证据、测验 `submitted`/`decision`、任务点前后、调用数、偏差）；写完用 `scripts/check_evidence.py --require-readonly` 自检。

## 速率与播放

- 进节点先探测：读 `video.playbackRate` 当前值和播放器的倍速菜单项（`span.vjs-menu-item-text`，通常是 `2x / 1.5x / 1.25x / 1x`）。
- **优先点菜单项**，那是官方动作；菜单点不动才退回 `video.playbackRate = value`，并在节点记录里注明"属性写入"而不是"菜单选择"。
- 倍速按钮常**起播后**才可见：先静音起播，再点按钮读菜单；菜单为空才记 `locked`。
  同一门课不同节也可能不同（实测一门课只有开头两节能到 `2x` / `1.5x`，其余全锁 1x）——**逐节记录 `rate_source`，不要给整门课贴一个 locked**。
- 默认取**平台允许的最高档**；`rate = 1` 可配置回保守模式（有些课倍速会判定异常）。
- 锁速课程的 `playbackRate` 恒为 1 且菜单隐藏，接受平台限制，不要用会写死 2x 的旧保活脚本；菜单里没有 2x/1.5x/1.25x 时记 `rate_source=locked`，不要去写属性再被改回来。
- 观察器的**总等待预算**按实际速率缩放：`总预算 ≈ 视频剩余秒数 / rate`；但**单次调用仍只跑 175 秒**并带 `timeout` 返回，避免长循环挂死唯一一次调用。

## 平台红线（从 ZCode 实战迁移，详见 [现场笔记](references/field-notes.md)）

- **导航节奏**：跳页间隔 ≥ 4 秒、每轮 ≤ 10 次跳页；永远从目录点进去，不拼 `studentstudy` / `cards` 直链。学习通曾因"拼直链 + 90 秒 27 次跳页"触发 9010 风控验证码。
- **每日上限**：`.maskDiv.jobCountDiv` 常驻 DOM 且 `display:block`，只有 `getBoundingClientRect()` 宽高大于 0 才算触发；触发即停当日视频任务，不重试。
- **任务点只看平台标记**：侧栏行尾数字、`icon_Completed`、结果页「已完成」。`video.ended`、提交动作都不算。
- **弹题不产生任务点**：答对答错都不改变任务点计数，别把弹题当成没完成的那个点。
- **测验 0 分可能不点亮任务点**：是否点亮看平台标记，不看提交成功。
- **提交三件事**：等答题帧 `.TiMu` 渲染完再作答（帧 URL 先到、内容后到）；确认框 `#workpop a.jb_btn` 的可见副本在 studentstudy 帧；多选隐藏值存 `ABC`（无逗号），不要按 `A,B,C` 比对。
- **提交后明文可读**：结果页会显示「我的答案 / 得分」，字体混淆只在待作答态；用它补题库、做复盘。
  「正确答案」是否出现由教师决定，实测两门课都没开，所以题库按 `correct: null` 记，不猜（见 [题库与复习文档](references/bank.md)）。
- **控件有两代**：旧播放器弹题要点 `input[type=radio]`（点 `li` 无效，会提交空答案）；v24 测验页要点 `li[qid]`。进页面先探骨架，别套用上一页的经验。
- **页签按文字点，不按 id**：多数节是 `1视频 / 2章节测验`，但**每章第一节**常是 `1学习目标 / 2视频 / 3章节测验`。
  固定点 `li#dct2` 会点到「视频」，然后一直等不到答题帧。按 innerText 含「视频 / 章节测验」匹配。
- **单次浏览器调用预算 ≤ 240 s**（`toolCallTimeoutMs` 300 s 再留 60 s 收尾）。撞超时先读状态、不要重跑起播脚本；
  超时后视频往往还在播，重跑会把同一节从头再放一遍。
- **完成只认平台，且要能对上时间**：目录行尾点数 + 「学习记录 → 章节任务点 → 详情」的完成时间。
  看到「几分钟就结掉一个二十分钟的视频」先查这两处，别急着当异常或当成功。
- **单次读到的清零不算数**：刚提交完回目录时，点数 span 可能还没渲染掉就消失了；
  批末必须**重读一次目录**，并用行内 `.catalog_state`（`icon_yiwanc`）/`knowledgeJobCount` 交叉验证，再把它记成已清。
- **视频本地播完 ≠ 平台记账**：`ended=true`、测验满分，目录行却仍剩 1 点、`stat2-ans` 也少算——平台没把观看进度写库。
  修法是**重播整段视频**，播完在页面**停留 ≥25 s** 再切页签；补记只重播，不重开测验、不二次提交。
- **补记重播只做一次，而且只对单视频节**：多视频节（≥3 个视频）播完不记账时**不要整段重播**——
  实测一个 7 视频 / 1903 s 的节在重播 + 30 次观察器轮换后（44 次调用/节点）直接弹出 9010 验证码。
  多视频节记「平台未记账」并停手问用户，不要自己加码。
- **停手就是零调用**：验证码 / 9010 / 多终端 / 日上限一出现，**连「只读确认」也一次都不做**。
  实测停手后又发了 4 次只读调用，等于在风控窗口里继续敲门；现场交给用户看，恢复由用户点头。
- **提交要看「注册」而不是「点了」**：`submitClicked=true` 不等于平台收了。回读结果页的「本次成绩 / 作答次数（`#addTimes`）」，
  读到 `result=null` 或 `addTimes` 没变，就记 `unknown`，收尾专项复核，**不要盲目重提**；
  出现「未达到及格线，请重做」时，`redo_once=false` 下必须用户点名授权才动。
- **文档 / 阅读任务点（doc-read）要滚内层查看器**：PDF 能打开但点数不降，通常是滚了不可滚的外层包装。
  正解是滚 `pan-yz` 查看器帧本身（`scrollHeight` 明显大于视口），平台以 `mooc-ans/job/document` 请求记账，
  判据是「请求数 = PDF 数」；没有新请求就不要重试。细节见 [学习通](references/chaoxing.md) §4。
- 未满分的章节测验最多重做 1 次（`private.toml` 的 `redo_once`），重走完整流程，直到点亮或余量用尽。

## 批量节点：用子 agent，不要在主会话里逐个驱动

跑多节（哪怕只有 5 节）时，**主会话不要自己一节点一节点地调浏览器**。一个节点在主会话里跑，
几十次工具返回会全部堆进主上下文，越跑越贵、越跑越慢，中途换策略还会污染整段历史。

- **一个 workflow 串行链、每 3 节一个子 agent**（或单节点一个 `subagent`）；主会话只负责：
  切批次、拆落盘、跑校验、记账、汇报。
- 实测（学习通，锁 1x 视频课）：单节点新会话 **0.43–0.74 M token / 8–14 次调用**；
  3 节塞一个 agent 折合 **1.22 M/节**；1 节一个 fresh agent 反而更贵（1.54 M/节）——
  **3 节 / agent 是当前最优打包**，且必须串行（一个账号一个标签）。
- 子 agent 的提示词要写死：只用哪个 `mcp__browser*` 通道、只做哪几节、动作边界（不导航、不开新标签、
  不重做、不重开）、`filename` 直接传预生成的 `bank/*.js`（**不要让 agent 现场写 JS**）、
  落盘位置、只回一行汇报。节点提示词模板见本地 `runs/<task>/PROMPT_NODE_LEAN.md`。
- **不要 `list_agents` 轮询**：子 agent 完成会收到通知。实测一次等待里轮询 18 次（每 30 s 一次），
  折合约 **3 M token**，换来的信息是零。等待期间去做下一批的驱动、校验或记账。
- 每批开跑前先**批量预生成这一批的驱动**；批末由主会话统一跑
  `split_bundles.py` → `quiz_bank.py check/build` → `popquiz_bank.py check/build` → `knowledge_doc.py build`，
  不要把这些校验塞进每个节点 agent（实测每节多 3 次调用）。
- **批末再读一次目录**（新读，不要用这批开始时那份），对账 `toc_status.py --rows` 与本批 evidence；
  有「账本已清、目录还剩点」的节先查 `stat2-ans`，再决定重播还是补做。对账完再开下一批。
- **记账只有一份事实**：`progress.json` 与各课 `RUN_LOG.md` 必须写同一组结论——holdout / 未记账 / 已清
  逐节对齐，别让机读账本比日志少记几节（实测：日志写了 3 个 holdout，`progress.json` 只记了 1 个）。
- **子 agent 的 section 标签不可信**：批末用 **cid / 目录行**逐条对账再拆包。实测一个 agent 把做掉的 3.1.3
  记成 `bundles/3.3.json` 并报「目录编号漂移」，实际是它把行名读错——`reopened`/`done` 的结论全靠这一步。
- 并发上限由 harness 与模型决定，不是技能常量；`subagent limit reached` 是容量信号，减并发重跑即可。

## 全程保留的边界

- 同一账号一次只由一个执行器操作，单标签推进；换执行器前保存断点并确认前一个已停。
- 多账号：一个账号一条通道、一个 profile、一个标签；跨账号并发、停手条件和未验证范围见 [多账号运行](references/multi-account.md)。任一账号验证码/9010/多终端提醒 → 两个都停。
- 课件完成要有平台保存的完成标记；视频到尾、旧状态或本地高分都不是完成证明。
- 网课测验按本次已有作答/提交授权执行；只看题或只给参考答案不自动扩展成开始计时、填答或提交。
- 计时测验已经开始时优先完成或保存该次事务；结果不明先查平台记录，不重开尝试、不重复提交。
- 验证码、安全验证、付费或权限限制按平台与当前工具规则处理，需要用户接手时保留现场。
- 本机保留状态、材料与日志；密码不回显，登录态和私人运行数据不进入公开导出。
- 本技能只做网课；作业取题与 PDF 交付不在这里，用 `course-homework`。

## 可复用工具

先运行 `python scripts/doctor.py` 确认实际解释器、可选依赖和资源。工具不是授权来源。

- [字幕取证](scripts/subtitle_evidence.py)：`fetch/find/gate/slice`；多个 `--query` 是 **AND**（同一 cue 必须同时含全部词）。
- [截图 OCR](scripts/quiz_ocr.py)：整页识别；[题区过滤](scripts/quiz_panel.py)：按 x 范围把题区从整页里摘出来。
- [裁剪重识别](scripts/crop_ocr.py)：题干漏识时按 OCR 行锚点裁剪并放大重识别；`--auto` 按题号自动定锚点。
- [读取兜底](scripts/ocr_guard.py)：题干过短、为空或括号未闭合时自动判定并触发重识别，`--dry-run` 只看判定。
- [作答预检](scripts/option_coverage.py)：多选提交前核对每个选项的独特词是否在原文出现；枚举题找同一 cue 的并列项，缺原文只作警告。
- [目录状态](scripts/toc_status.py)：从一次目录快照读出每节的未完成任务点数，`--fail-if-unfinished` 可当验收闸门；
  `--rows runs/<task>/toc-final.json` 直接吃驱动落盘的 TOC dump，批末和结项都用它。
- [会话成本](scripts/session_cost.py)：读本次会话日志，分开报告输入 / 缓存读 / 输出与每次工具调用的体积，用来核对"每节点 ≤1.5M token"这条线；`--audit-submit` 扫描工具调用里的测验提交选择器。
- [证据检查](scripts/check_evidence.py)：按 `state.md` 的 evidence 结构核对一次节点记录；证据模式默认要求 `submitted=false`，`--require-readonly` 再加"0 选项点击 / 0 提交点击"。
- [题库归一化](scripts/quiz_bank.py)：把结果页 capture 校验、合并成 `knowledge/<course>/bank.json` + `bank.md`；`check` 单节自检，`build` 带 `--expected` 报覆盖率缺口，`--popquiz-index` 给每节加一行指向 `popquiz.md`。
- [弹题库归一化](scripts/popquiz_bank.py)：把**播放中弹题** capture 校验、按节聚合成 `knowledge/<course>/popquiz.{json,md}`；
  `check` 单条自检，`build` 带 `--index-out`。弹题与章节测验**不混表**：`bank.md` 只加一行索引。
  平台不公布弹题正确答案，`revealed_correct` 留空、不猜；verdict 只按「浮层是否关闭」判（答错不关）。
- [题库计划](scripts/bank_plan.py)：从 run ledger 取「应该有测验的节号」，从 evidence 补 `work_id`/分数，产出 `expected-*.json` 与 `plan-*.json`。
- [节点驱动生成](scripts/bank_node_js.py)：把 `references/bank.md` 里的取数驱动实体化成每节一个 JS，交浏览器 `filename` 直载，免去每节点粘贴 4 KB 脚本。
- [拆包落盘](scripts/split_bundles.py)：子 agent 只写一个 `bundles/<节>.json`（capture + popquiz + evidence），
  批末由主会话拆成 `captures/<course>/`、`popquiz/<course>/`、`nodes/evidence-*.json`，省掉每节 2 次写入；
  同时把「行尾已无点数 span」的 `task_points=null` **归一化成 0** 并补一条 deviations（否则 `check_evidence` 会当类型错误）。
- [字幕抓取](scripts/bank_subs.py)：按 capture 里记下的字幕地址批量下载 SRT，供知识总结使用。
- [文本留存](scripts/media_keep.py)：看完一个视频节后，把 `evidence.json` 里的 `subs`（或签名 `mp4`）落成
  `subs/<course>/<节>.srt`；没有字幕且 `[asr] enabled` 时才转写成 `asr/<course>/<节>.txt`。
  功能 1/2 顺手调用，功能 4 直接复用，**同一节课的字幕不重复抓、转写不重复付费**。
- [无字幕转写](scripts/asr_mimo.py)：无字幕视频用 ASR 转写（签名直链 mp4 + ffmpeg + 90 秒分块），
  可在播放的同时并行转写；受 `local/private.toml` 的 `[asr] enabled` 开关控制（默认关），关掉就回退旧流程。
  **只有读到 TOML 布尔 `enabled = true` 或本次显式 `--force` 才运行**；配置缺失/损坏/非布尔值同样拒绝，
  且停在读密钥、下载、ffmpeg、建输出之前。密钥跟着最终端点走：MiMo 官方端点保留原取钥方式，
  自定义端点只用明确为它指定的密钥（`--api-key`/`--provider-key-env`/`--key-file`/配置 `key_file`），
  指定的环境变量缺失立即报错，绝不把 MiMo 密钥发给别家。
  默认提供方是 MiMo，但 `--endpoint/--model/--auth-style/--provider-key-env` 可换成任意 OpenAI 兼容端点，
  本地 faster-whisper 转写也能直接喂（只认 `asr/<节>.txt` 这个结果文件）。安装、免费路线与排错见 [ASR 说明](references/asr.md)。
- [知识总结拼装](scripts/knowledge_doc.py)：校验每节 note（要点条数/时间戳/不许抄题/不许事务占位），按章拼成 `knowledge.md`；`build` 缺节会点名。
- [窗口最小化](scripts/browser_window.py)：`list / minimize / restore / watch`。跳页会把 DSH 的浏览器窗口顶到前台，
  用 `watch`（后台守候，露头即最小化）或每次跳转后 `minimize`；只匹配 `--user-data-dir` 带 `.dsh` 的窗口，不碰用户自己的浏览器。
  最小化后页面仍 `visible`、截图正常；**旧播放器会因失焦暂停**，那类课不要最小化。
- [列表采集](scripts/collect_task_list.js) 与 [巡检对比](scripts/inspect_tasks.py)：只读当前已加载列表；`summary`/`diff`。
- [Harness 探针](scripts/dsh_probe.py)：`--tools` 读当前工具清单，报告技能发现根、安装副本漂移和浏览器候选；`--require-discovered` 扫不到安装副本时 exit 5，`--require-winner <target>` 发现的是别的安装时 exit 6；只读文件系统，不联网、不打开页面。
- [打包](scripts/package_skill.py)：`export` 生成公开副本，`install` 生成安装副本；都拒绝覆盖已存在的目录。

题面与列表的采集函数不自动执行，调用契约见 [工具数据格式](references/tool-data.md)；用新批次隔离题面和字体。

## 验收与回退

交付前分别说明：平台已确认什么、文件工具验证了什么、尚有哪些内容待人工或实战核对。
节点记录先过 `scripts/check_evidence.py`；安装副本与源码是否一致用 `scripts/dsh_probe.py` 核对；缺少受支持浏览器通道时写明缺口和需要启用的能力，不宣称实战通过。
需要换回旧路径时按 [回退说明](references/rollback.md) 保留现场交接，不复制覆盖对方的 `local/` 状态。
