# LF24 物理灯眼布局与自然语言定位

本文件只定义**物理面板位置和口头描述如何换算为 `Block + CH`**，不改变 MCP 的通道映射代码。设备对外通道仍是 `CH1..CH4`；底层磁搅 CJ 的 `CH0..CH3` 换算规则不变。

## 1. 从操作者正面看

- 面板共有 **2 排 Block，每排 3 个 Block**，共 **6 个 Block、24 个眼位**。
- 靠里/靠后的一排是**第一排（Block 排）**，左到右依次 **Block1、Block2、Block3**。
- 靠外/靠前的一排是**第二排（Block 排）**，左到右依次 **Block4、Block5、Block6**。
- 每个 Block 的四个眼是 2×2：

```text
Block 1              Block 2              Block 3
CH1    CH2           CH1    CH2           CH1    CH2
CH3    CH4           CH3    CH4           CH3    CH4

Block 4              Block 5              Block 6
CH1    CH2           CH1    CH2           CH1    CH2
CH3    CH4           CH3    CH4           CH3    CH4
```

上图的 Block 1–3 在靠后/靠里的第一排，Block 4–6 在靠前/靠外的第二排；左上是 CH1，右上是 CH2，左下是 CH3，右下是 CH4。这个“左上/右上”是面对机器正面看的方向。

> 重要：每个 Block 只有 CH1–CH4，没有 CH5。一个眼位（灯眼/孔位/反应位）同时对应同一位置的光和磁搅，即同一个 `Block + CH`。

## 2. 物理“眼排”与“Block 排”不是同一概念

因为每个 Block 是 2×2，所以从正面看，24 个眼实际形成 **4 个横向眼排 ×6 列**。用户说“第几排第几个眼”时，默认按**眼排**数；说“第几排的 Block/区块/板子”时，按**Block 排**数。缺少上下文的“第 N 排”先问清是眼排还是 Block 排，不要擅自选一种。

| 物理眼排（从后到前） | 第1列 | 第2列 | 第3列 | 第4列 | 第5列 | 第6列 |
|---|---|---|---|---|---|---|
| 第1眼排（最靠后） | Block1 CH1 | Block1 CH2 | Block2 CH1 | Block2 CH2 | **Block3 CH1** | Block3 CH2 |
| 第2眼排 | Block1 CH3 | Block1 CH4 | Block2 CH3 | Block2 CH4 | Block3 CH3 | Block3 CH4 |
| 第3眼排 | Block4 CH1 | Block4 CH2 | Block5 CH1 | Block5 CH2 | Block6 CH1 | Block6 CH2 |
| 第4眼排（最靠前） | Block4 CH3 | Block4 CH4 | Block5 CH3 | Block5 CH4 | Block6 CH3 | Block6 CH4 |

### 最容易搞错的两个例子

- **“第一排第五个眼”**＝第1眼排、左起第5列＝**Block3 / CH1**。

  它**不是** Block2 / CH1；Block2 / CH1 是同排左起第3个。截图里“Block1–3 为第一排、每块 CH1–CH4 从左到右，第五个是 Block2 CH1”的算法把每个 Block 的2×2误当成了横排4个，不能沿用。
- **“第二排第三个眼”**＝第2眼排、左起第3列＝**Block2 / CH3**。

  这里“第二排”是眼排，不是第二个 Block 排。若用户说“第二排的中间 Block”，那才是 Block5。
- 不存在“第一排第七个眼”这种指位置本身；第1眼排只有6个眼。应告诉用户第一排只有6个，并给他选择，例如“你是指第二排第1个眼（Block1 CH3）吗？”，不要直接自动进位。

## 3. 口头定位的推荐解析规则

### 3.1 单眼

先把“第几排、第几个、左/右、上/下、Block几”换成下面的标准坐标，再在写入前回显：

> “按正面看，第1眼排左起第5个眼 = Block3 / CH1。确认设置这个通道吗？”

示例：

| 用户说法 | 换算结果 |
|---|---|
| “最后一排最右边那个眼” | Block6 / CH4 |
| “靠后那排左起第5个眼” | Block3 / CH1 |
| “Block2 的左上角” | Block2 / CH1 |
| “Block5 右下角那个” | Block5 / CH4 |
| “第二排左起第2个眼” | Block1 / CH4（第2眼排第2列） |
| “左侧最靠后那个眼” | Block1 / CH1 |
| “整块面板左上角那个眼” | Block1 / CH1 |
| “整块面板右下角那个眼” | Block6 / CH4 |
| “靠后那排最右边那个眼” | Block3 / CH2（第1眼排第6列） |
| “Block排靠后的中间那块” | Block2（整块，见下节） |
| “靠前那排最右边的Block” | Block6 |

注意区分：

- 不带 Block 限定的“左上角/右下角”，默认是**整块面板**的角；`Block2 左上角`才是 Block 内角。
- “最左边”要先知道用户说的是某一眼排的最左眼，还是某一 Block 排的最左 Block；看句子里的“眼/孔”或“Block/区块”来区分，仍不清就问。

### 3.2 整个 Block / 整排 / 整机

“整个 Block”默认指该 Block 的 **CH1、CH2、CH3、CH4 全部四个通道**，不是某一个眼。必须先确认用户要改的是磁搅、灯光还是两者，再选工具。**`set_channel` 只作用于一个 `Block + 一个 CH`，不能用来做整块设置。**

| 用户要的范围 | 正确工具与参数 |
|---|---|
| 整个 Block N 的磁搅 | `set_stirrer(device_id, block=N, channel="all", rpm=R)`，一次全四通道 |
| 整个 Block N 的灯光 | `set_lights(device_id, slave=N, channel="all", value=B)`，四路都写成 B 并回读 |
| 整个 Block N 的磁搅 + 灯光（两者都要） | 没有单次“整块双系统”工具：统一按“先磁搅后灯光”执行——先 `set_stirrer(block=N, channel="all", rpm=R)` 并确认全部目标，成功后再 `set_lights(slave=N, channel="all", value=B)` 并确认回读。两步结果都要检查；后一步失败不回滚前一步并从返回的 `isError=true` 报告部分完成。产品不要求关灯必须先于搅拌；分步调用也沿用这一顺序即可，关键是不要并发发送互相挤占串口 |
| 只读某个 Block | 磁搅 `get_stirrer(device_id, block=N)`；灯光 `get_lights(device_id, slave=N)`；全机 `get_status(device_id)` |
| 整个 Block排（3 个 Block）的某个子系统 | 当前工具没有“Block 列表”参数；逐 Block 调用 `set_stirrer(..., block=N, channel="all", ...)` 或 `set_lights(..., slave=N, channel="all", ...)`，N 为那一排的 3 个 Block。不要因为想设一排而调用 `apply_all`——那会命中全部 6 块 |
| 全机全部磁搅 + 全部灯光 | `apply_all(device_id, rpm=R, brightness=B)`；它会先全部磁搅确认、再全部灯光确认，顺序不是原子事务 |
| 全机只改一个子系统 | 只改磁搅 `set_stirrer(device_id, block="all", channel="all", rpm=R)`；只改灯光 `set_lights(device_id, slave="all", channel="all", value=B)` |
| 单个眼位同时改磁搅和灯 | `set_channel(device_id, block=N, channel=k, rpm=R, brightness=B)`；只影响该眼，不会动同 Block 其他三个眼 |

“整个第一排”是有歧义的，不能直接执行：可能指**第1眼排的6个眼**，也可能指**第一 Block 排的3个整 Block（12个眼）**。先短问用户：“你说的是第一眼排的6个眼，还是第一区块排的 Block1–3？”再按上表执行。

完整 Block 的示例：

- “把 Block2 整块都设成 1500 转、一半亮度”：磁搅 `set_stirrer(device_id, block=2, channel="all", rpm=1500)`，确认成功后灯光 `set_lights(device_id, slave=2, channel="all", value=128)`；回报哪一个阶段确认、哪一个阶段失败。
- “只把 Block2 整块的磁搅开到 1500 转”：只调用 `set_stirrer(..., block=2, channel="all", rpm=1500)`，不要动灯。
- “把靠前那排 Blocks 4–6 的灯都关掉”：依次对 slave 4、5、6 调用 `set_lights(..., channel="all", value=0)`，分别检查回读；不能改 Blocks 1–3，也不要调用 `apply_all`。

## 4. 简洁自然语言里的数值

- 用户说“1500 转/把磁搅设 1500” → `rpm=1500`。合法值是 `0` 或 `200..3000`；“停转/关磁搅” → `rpm=0`。低于 200 或高于 3000 要说明并让用户改值。
- 目前提供给智能体的数据可能只有**电功率**，因此没有客户 BOM/标定数据时，“一半亮度”可暂按“最大电功率的一半”理解为原始档位约 `round(0.50 × 255) = 128`；一般口语百分比用 `round(percent/100 × 255)`，0%为0，100%为255。写入前回显“按原始档位约128/255（按电功率/驱动档位的一半理解）”，并说明这是**默认假设，不写死**：电功率不是光功率，也不是辐照度；实际关系应以该客户 BOM/标定/实测为准。若客户 BOM 提供了光功率/辐照度或校准，则按该配置说明；不要自行把电功率换算成光功率。
- “全亮/最亮” → `255`；“关灯/灯全灭” → `0`；“三分之一亮度” → `85`；“四分之一亮度” → `64`（四舍五入，0–255的档位近似）。
- “一点点/稍微”等无法量化的词，不要猜具体值；给少量候选档位或请用户给数字。

## 5. 操作前的确认模板

当用户用眼位或整块说法且涉及写入时，先复述到标准和物理两个层面，再等确认：

> “按正面看，第2眼排左起第1个眼是 **Block1 / CH3**（对应位置：Block排第一排最左块、该块左下）。我准备把这个眼的光和磁搅分别设为……；确认吗？”

整块：

> “Block2 的四个眼是 CH1左上、CH2右上、CH3左下、CH4右下。我准备把整块磁搅设1500转（CH1–CH4全部），灯设原始档位128（四个通道都为128）。这是两条分别确认的设置，后一步失败不会回滚前一步；确认吗？”

若用户的简称有歧义、越界或可能指错范围（单眼 vs 整块 vs 整排），只问一个澄清问题并给具体候选；**不要为了显得聪明而自行编造坐标，也不要把用户说的“第五个眼”跨 Block 顺移。** 读取也可以做同样的坐标回显，但读取本身不需要用户确认，除非用户要求先不要动设备。
