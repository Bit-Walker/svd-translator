# SVD Translator

STM32 的 SVD 文件动辄上万行寄存器描述，全是英文，机翻看着难受。

所以写了一套skill，先把 SVD 按外设拆开，每个外设交给一个 Agent
独立翻译，最后拼回去。


## 环境

- Python 3.8+（仅标准库）

## 结构

```
├── SKILL.md
├── README.md
├── LICENSE
└── scripts/
    ├── extract_svd.py
    ├── apply_translations.py
    └── validate_translations.py
```
