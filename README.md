# 社区朗读工作室返听服务

导播载入当日定稿并开轮。讲员按固定讲点实采，停讲时可以继续练读。听众依实采顺序领取正式片段。散场后，复盘员按册号核对实际交付及原样出处。

## 运行

在项目根目录使用 Python 3.11。完整原回归由平台物化的入口运行。

```sh
python3 -B check_project.py
```

下面的演示用临时库启动两套真实环回服务，经 HTTP 导入讲单并办理采样、停复讲、领取和收场。

```sh
python3 -B -m unittest tests.test_workshop.WorkshopTests.test_workshop
```

现场使用时，在两个终端各启动一个服务。数据库文件可放在自选的已有运行目录中。每个数据库由一个服务实例持有。

```sh
python3 -B -m booth.http --db booth.sqlite --port 8765
python3 -B -m listening.http --db listening.sqlite --port 8766 --booth-port 8765
```

服务绑定 `127.0.0.1`，供同一可信工作站使用。话筒侧端口含本机原样和封轮操作，只供工作室内部访问。返听服务读取公开出处、范围事实与封轮结果。初始化保留原有业务数据。重开话筒服务时，先前中断的样批以已经实际提交的帧收尾。

## 现场流程

1. 用 `examples/sheet.json` 导入定稿 S，开轮 R。领用 A 后开放下一点 B。
2. 在 A 采入 `请`、`翻页`。停讲后采入 `试`、`一句`，再复讲并在 A 采入第二次 `请`、`翻页`。
3. 话筒侧出件涵盖 [0,6)。偏移按帧计，半开区间 [0,2) 和 [4,6) 可交，[2,4) 为已证明的练读间隔。
4. 返听可先实收后件。前序正式任次未结时只返回等待。前件补达后以两个领取号各领一次，两件节目位置相同，任次和交付号各自独立。
5. 导播收场，复盘员按册号读回两个原执。`examples/workshop.json` 记录整组输入与手算结果。

## JSON HTTP 契约

各路径使用 `POST` 和 JSON 对象。表中的字段均为必填，空输入用 `{}`。业务等待为 HTTP 200 的可继续结果。错误响应含 `error` 和 `message`。标识为非空 UTF-8 文本，范围端点和交付号为整数，`bool` 不能用作整数。

| 话筒路径 | 输入字段 | 结果 |
| --- | --- | --- |
| `/load` | `sheet_id`, `cues`，每点含 `cue_id`, `text` | 固定稿和从零编号的有序讲点。同稿同参返回原稿，异参冲突 |
| `/open` | `round_id`, `sheet_id` | 轮次、稿号、开放位置、版本及封轮归属。未知稿号不建轮 |
| `/round` | `round_id` | 当前轮次状态 |
| `/cue` | `round_id`, `cue_id` | `cue_id`, `position`, `text`。尚未开放时冲突，已领点可原样查回 |
| `/sample` | `round_id`, `cue_id`, `samples` | 样批号 `take_id`、实际范围、讲点及完成状态。整批输入先校验，再逐帧实采，实际切界可以落在同批内 |
| `/take` | `round_id`, `take_id` | 已存样批范围和状态 |
| `/raw` | `round_id`, `start`, `stop` | 工作室本机的原帧列表，各含 `offset`, `take_id`, `text` |
| `/cut` | `round_id`, `control_id`, `action` | 实际切点 `offset`、执行序 `sequence` 和动作。动作取 `stop`、`resume`，非法同向操作冲突 |
| `/cut-result` | `round_id`, `control_id` | 原控制结果 |
| `/boundaries` | `round_id` | 按实切执行序排列的边界 |
| `/offer` | `round_id`, `start`, `stop` | `status`、`fragments`、`gaps`、`pending`。已定任次与窗口相交即返回原完整片段。未采区间及未定尾的区间待核，已证练读没有正文 |
| `/source` | `round_id`, `occurrence_id` | 已正式出件的出处和摘要 |
| `/inventory` | `round_id` | 一致版本、最后开放讲点、实采上界、采样是否进行中及有序范围事实 |
| `/seal` | `round_id`, `revision`, `close_id` | 收场服务核算后使用，返回 `sealed`、`stale` 或 `busy` |

| 返听路径 | 输入字段 | 结果 |
| --- | --- | --- |
| `/receive` | `round_id`, `fragment` | `received`、`waiting` 或 `delivered`。来源不符冲突，同任次原样重投合并 |
| `/claim` | `round_id`, `claim_id` | `delivered` 和原 `receipt`，或 `waiting`、`idle`。等待和空闲无成功首执 |
| `/reclaim` | `round_id`, `delivery_id` | 已有交付的原执 |
| `/deliveries` | `round_id` | 本地已经交付的原执，按交付号升序 |
| `/close` | `round_id`, `close_id` | `pending` 和待结原因，或 `closed` 和 `book_id` |
| `/close-attempt` | `round_id`, `close_id` | 最近一次落库的待结结果或成功结果 |
| `/book` | `book_id` | 固定场册，含最后开放讲点、实采上界、封轮版本及按原序签存的 `entries` |

`fragment` 含 `source` 和 `samples`。出处给出 `round_id`, `occurrence_id`, `take_id`, `cue_id`, `position`, `start`, `stop`, `sha256`。摘要逐帧计入八字节无符号大端字节长度和 UTF-8 原字节。交付号从每轮 1 开始，原执含领取号和完整原件。文本不修剪，空白帧有其自己的采样位置。输入错误返回 400，缺失的稿、轮、样批、控制结果、出件、原执或场册返回 404，业务冲突返回 409，话筒服务失答返回 503。失败或待结后使用原操作号查看或续办。复领成功原执及场册读回只需要返听库。
