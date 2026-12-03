# PyDeadStore

查找 Python 函数中写入后没有机会被读取的局部变量值。命令行会给出文件、行号、函数名和变量名，适合重构后检查遗留代码。

使用 Python 3.10 或更高版本，在仓库根目录运行以下命令。仅依赖标准库。

~~~sh
python deadstore.py examples
python deadstore.py examples --json
python -m unittest -v
~~~

示例中应看到两条 DS001。第 2 行的 discount 在两个分支都会被覆盖，第 10 行的 preview 到函数退出时也没被读取。第 7 行的 total 在循环体和返回语句中都有用途。

传入单个 Python 文件或项目目录即可检查自己的代码。目录模式递归读取 .py 文件，跳过常见虚拟环境及构建目录。退出码 0 表示未发现冗余赋值，1 表示有发现，2 表示输入或分析出错。请同时查看 SKIP 列表了解覆盖范围。

**修改前请检查右侧表达式的副作用。** 例如写入日志的函数即便返回值无人使用，调用本身仍可能需要保留。

[项目报告与实验](REPORT.md) · [示例程序](examples/pricing.py) · [测试用例](test_deadstore.py)
