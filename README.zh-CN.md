# ![AkiyamaQuant-spxw · SPX 日内期权策略研究](docs/assets/cover.zh-CN.png)

[English](README.md) · [Notebook 演示](notebooks/quote_replay.ipynb) · [中文研究报告](docs/research.zh-CN.pdf) · [TradingView 指标](tradingview/AkiyamaQuant-SPXW.pine) · [项目架构](#项目架构) · [☕ 请我喝杯咖啡](#请我喝杯咖啡)

**一分钟回踩，能否抓住日内大行情？** AkiyamaQuant 用五分钟趋势确定方向，在回踩时锁定**当日到期的 SPXW 期权（0DTE）**，选择[最接近平值（ATM）的行权价](docs/signals.md)。价格重新加速后，回测检查卖一挂单量能否满足两张合约的需求。

## 历史模拟

![累计净损益 114,634 美元，年化损益夏普 1.46，日终最大回撤 20,464 美元，盈利因子 3.02](docs/equity.png)

共成交 **118 笔**，平均盈利是平均亏损的 **26.6 倍**。最好的五个交易日贡献了净利润的 91.6%。两个年度均参与过规则筛选。回测不设账户余额限制，每笔扣除 4 美元往返费用。[查看指标口径 →](docs/methods.md)

## 跟着一笔交易看执行

看涨期权的卖一报价为 9.40，只有一张可买。一秒后，卖一变成 10.00，数量增加到五张。这会怎样影响两张合约的入场价与止损线？

[打开带运行结果的 Notebook →](notebooks/quote_replay.ipynb) &nbsp; · &nbsp; [查看合成报价](examples/demo/seconds.csv)

在仓库根目录使用 Python 3.11 或 3.12 运行下列命令。第一条命令只需要标准库。

```sh
python -m orp.summary
python -m pip install -r requirements.txt
python -m orp.replay examples/demo
python -m unittest discover -s tests
```

**合成示例**的预期输出包含 `"trades": 1` 和 `"net_usd": 1996`。如需动手实验，在 Jupyter 内核所在的环境执行 `python -m pip install -r notebooks/requirements.txt`，打开 Notebook 并选择 **Run All**，再修改第 03 节中的 `available`。示例无需订阅行情。

## 项目架构

![SPX 和 VIX 进入信号扫描器，期权报价和结算值用于回放，年度统计单独复算。](docs/assets/architecture.zh-CN.png)

| 研究问题 | 源码入口 | 技术资料 |
|---|---|---|
| 哪些回踩满足入场条件？ | [信号扫描](orp/entry.py) · [指标计算](orp/core.py) | [模型与阈值](docs/signals.md) |
| 成交价怎样影响止损线？ | [期权回放](orp/replay.py) | [执行规则](docs/replay.md) |
| 缺失 VIX 行情会改变判断吗？ | [区间验证](orp/bounds.py) | [核验方法](docs/bounds.md) |
| 两个年度如何合并统计？ | [绩效复算](orp/summary.py) | [年度数据](results/annual.json) |

[Pine v6 指标](tradingview/AkiyamaQuant-SPXW.pine)仅提示入场，尚未在 TradingView 编译和核对实时提醒。完整历史回放需要自行准备获授权的行情。仓库附带年度汇总及合成示例，无下单功能。

## 请我喝杯咖啡

如果你也说过「再跑最后一次回测就睡」，然后又跑了十次，咱们应该挺聊得来。😄

要是 AkiyamaQuant 帮你少踩了个坑，给项目点颗 ⭐ 就是对我很大的鼓励。在 [Notebook](notebooks/quote_replay.ipynb) 里跑出了意想不到的结果？来 [Issues](https://github.com/JinghaoStarCao/AkiyamaQuant-spxw/issues) 跟我聊聊吧，我特别想知道你试了什么。

想请我喝杯咖啡的话，先谢谢你啦！下次再跑「最后一次回测」，我就端起咖啡，隔着屏幕跟你碰个杯。☕

**USDT · 仅限以太坊主网（ERC-20）**

<img src="docs/assets/usdt-erc20.png" width="180" height="180" alt="以太坊主网（ERC-20）USDT 收款二维码">

```text
0x5c24e19b9ad84dd4fccbf67f80bd3a73cad8aa2b
```

---

[MPL-2.0](LICENSE) · 基于 VincentWangCD 的 [SPX Opening Range Probe](https://github.com/VincentWangCD1/spx-opening-range-probe) 开发。
