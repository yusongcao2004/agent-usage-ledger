# Agent usage ledger

[English](README.md) · 简体中文 · [Deutsch](README.de.md)

我用这个工具找出每日总数可能掩盖的错误，比如任务计数器在午夜被重置。它会把每个请求和所属任务的累计计数逐一核对，然后按 UTC 打印每日总数。事件格式和示例数据都是合成的。

## 运行

下面的命令我在 macOS 上用 Python 3.9 和 3.14 测试过。它们只用到标准库。请在仓库根目录运行。

```sh
python3 count_usage.py events.jsonl
```

输入中的五行描述了四个不同的请求。去掉重复项，再把每个请求归到它的 UTC 日期，就得到下面两行。

```csv
date,input,cached,uncached,output,total
2040-04-15,18,6,12,4,22
2040-04-16,12,5,7,5,17
```

我把这两行手算的结果放在 `expected.csv` 里。下面的命令把报告和它们对比。

```sh
python3 count_usage.py --check expected.csv events.jsonl
```

它会打印 `OK: 2 UTC days match expected.csv`。我可以一次传入多个输入文件。文件名以 `.gz` 结尾时会用 gzip 解压。字段和计算方法我写在 [记账规则](accounting.md) 里。

## 复现一个计数错误

```sh
python3 count_usage.py examples/midnight-reset.jsonl
```

这个任务在午夜前用了 8 个输入 token，午夜后用了 2 个。在第二个请求上，它的累计计数器显示为 2。命令以状态 1 退出，并指出第 2 行的那个字段。

```text
error: examples/midnight-reset.jsonl:2: reset-02 cumulative.input: expected 10, got 2
```

错误信息输出到标准错误。只有当每个请求都通过检查后，程序才会输出每日表格。

## 测试和限制

```sh
tests/run.sh
```

离线测试需要 POSIX shell 和 Python。我可以设置 `PYTHON` 来选用别的解释器。

我用它处理能放进内存的完整任务历史。这个检查能发现重置或缺失的序号。如果提供的两个计数在同一个错误上一致，它可能会通过。我只用合成数据测试过。
