# 依赖回执台

使用 Python 3.10 或更新版本，自带标准库即可运行。以下命令在当前目录记录合成示例。

    python3 package_desk.py register voice 2.0 soundlab abababababababababababababababababababababababababababababababab
    python3 package_desk.py report abababababababababababababababababababababababababababababababab collector received
    python3 package_desk.py show voice 2.0

运行 `python3 package_desk.py --help` 查看本地数据文件选项。命令把查询或更新结果输出为 JSON。

# 冷启动上电见证核验与模拟台架放行

在回执台之上新增了声明式核验器（纯标准库，Python 3.10+，**不执行任何被登记的组件代码**），
把题目中的甲/乙互锁、工具照会破环、交付闸门、单插座预约、故障重启二选一合同与
新停电轮次三附件释放全部跑通。

```bash
python3 seed_receipts.py                 # 用 package_desk API 幂等播种 packages.json（11 个合成版本 + 甲/乙两份 PREV-RUN-009 旧报告）
python3 run_all.py                       # 跑全部场景，22 项内置检查，写出 inventory.json 与 artifacts/
python3 -m unittest discover -s tests -v # 14 个不变量测试
python3 -m coldboot.cli trace --round CB-20261203-01 --component JIA
python3 -m coldboot.cli rack --rack SIM-RACK-01
```

关键结论（详见 `artifacts/run_report.md`、`artifacts/result.json`、`artifacts/audit_trace.json`）：

- 仅凭箱面“已自检”标注与台账两份“前次运行正常”报告，冷启动**不成立**：旧报告属上一轮，
  且甲（唯一前件=乙核验）与乙（备选①=甲照会）构成证据互锁环 `['JIA','YI','JIA']`。
- 把校验工具 `VT-SITE-01` 当场签发、有效期 09:02–09:32 的引导许可 `PERMIT-CB1-7F3A`
  补入本轮现场证据后，验件人签出可行次序 **乙（凭工具照会）→ 甲（凭 `AT-YI-...` 照会）**，
  签名哈希可复核。
- 交付班组凭该次序通过班组/台架许可证、签名次序、空插座、上一客户保护中托盘四关，
  在 `SIM-RACK-01/SOCK-2` 模拟真实释放 `TRAY-CB1-NEW` 并记录当轮上电；
  同一递次序在 `SIM-RACK-02`（唯一插座被保护旧托盘占用）只生成预约 `RES-ORDER-CB1-RES`，不上电、不释放。
- 故障重启两种长期保管方案均独立兑现合同：方案 A 固定校验垫 `PAD-FIXED-01`+上架前复验，
  同批附件无需移动工具即恢复，容量按约定由 2 家固定试单降为 1 家（顺延 `FIXED-ORDER-A2`）；
  方案 B 空座保留给已收款第二托盘，临时工具 `VT-TEMP-02` 10:47 真正到场后才解除
  `NEW-TRIAL-B1/B2` 等待并释放。
- 最终新停电轮次 `OUT-20261203-03` 切换三个附件，导出
  **OUT-A（独立安全垫 `PAD-EV-OUT3-01`）→ OUT-B（OUT-A 照会）→ OUT-C（工具许可 `PERMIT-OUT3-9K2`）**，
  在 `SIM-RACK-01/SOCK-3` 真实释放 `TRAY-OUT3-NEW`，SOCK-1 上一客户保护托盘未受影响。

代码结构：`coldboot/model.py`（证据/条件/见证/签名/台架模型）、`planner.py`（不动点次序推导、
环诊断、交叉校验）、`delivery.py`（闸门与模拟释放）、`capacity` 演练在 `scenario.py`、
`audit.py`（回查）、`catalog.py`（合成世界事实源）、`desk.py`（回执台适配）、`report.py`（产物）。

