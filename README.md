# 茄子的一千种做法

切条蒸熟拌蒜，煎出焦边再收汁，或把一整只茄子烤到塌软。不同的茄子如何选择，换一种切法、锅具或调味，成品会有哪些变化？这本书从植物、历史和菜市场写起，最后回到厨房。

**[下载公开版 PDF](https://raw.githubusercontent.com/bit2008xing/eggplant-book/main/output/pdf/茄子的一千种做法-公开版.pdf)**　·　[在线阅读目录](book/00-全书目录与章节进度.md)　·　[按菜名查找](book/99-附录.md#app-names)　·　[按主要配料查找](book/99-附录.md#app-ingredients)

本版共五部二十三章，收录 **154 道定量配方草案**，其中中国厨房 114 道、世界餐桌 40 道。“一千种”是书名。配方尚待逐道试做，欢迎结合实际用量、锅具和成品反馈。

[![菜摊上的圆茄与长茄，第四章 AI 水彩示意图](book/pic/fig-ch04-001-ai.png)](book/章节插图.md)

*第四章 · 菜市场里的茄子　｜　[查看 23 幅 AI 章节插图](book/章节插图.md)*

## 从哪里读起

| 想了解 | 推荐入口 |
| --- | --- |
| 茄子的身世和传播 | [第一章　茄子从哪里来](<book/第一部 一颗茄子的旅程/01-第一章 茄子从哪里来.md>) |
| 买茄子、存茄子 | [第五章　买好一只茄子](<book/第二部 认识茄子/05-第五章 买好一只茄子.md>) |
| 控油、控水和火候 | [第九章　火候与水分](<book/第三部 把茄子做好的基本功/09-第九章 火候与水分.md>) |
| 试试别处的家常吃法 | [第十四章　西亚与东地中海](<book/第四部 世界餐桌上的茄子/14-第十四章 西亚与东地中海.md>) |
| 从一道蒸茄子开始 | [C01　蒜香蒸茄子](<book/第五部 中国厨房里的茄子/17-第十七章 凉拌与蒸制.md#recipe-c01>) |
| 查设备、计量和出处 | [设备索引](book/99-附录.md#app-equipment) · [用量说明](book/99-附录.md#app-measures) · [参考文献总目](book/99-附录.md#app-references) |

## 文件与许可

- [book](book) 保存 Markdown 书稿和 [pic](book/pic) 中的插图。AI 示意图在图注中标出，不能用作实拍、试做记录或史料。沿用原稿图号，部分编号跳过。
- [output/pdf](output/pdf) 提供可离线阅读的 PDF、编排清单与核对结果。大文件在 GitHub 无法预览时可直接下载。
- 原创书稿、项目方确认可分发的 AI 插图和 [tool](tool) 中的原创工具采用 [MIT 许可](LICENSE)。引用的文献、第三方图片及依赖各自保留原有权利和许可。
- **第三方图片不适用 MIT。** 10 张第三方图片的作者、作品页和原许可见[图片署名表](book/图片署名.md)及图注。复制或改编时请逐张核对条款，保留署名和许可链接，标注所作修改。完整图位及文件校验值见[插图清单](book/插图清单.json)。

## 从 Markdown 生成 PDF

已在 macOS 和 Python 3.12 上测试。只阅读本书无需安装任何依赖。在仓库根目录执行以下命令。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r tool/requirements.txt
python tool/全书审校.py
python tool/生成通读PDF.py
python tool/检查通读PDF.py
```

全书审校仅用 Python 标准库，检查菜谱编号、书目、图位、图注及本地链接。生成脚本默认使用 macOS 上的 STHeiti Light、STHeiti Medium 和 Arial Unicode 字体。若本机没有这些字体，请在脚本开头改为自己有权嵌入文档且覆盖所需字符的 TrueType 字体路径。字体文件不随仓库提供。临时图片和校验文本保存在本机的 `tmp/pdfs/`。

`tool/整理第四章数据.py` 是独立的数据整理工具，运行 `python tool/整理第四章数据.py --help` 查看所需的原始统计数据和参数。常规阅读及导出 PDF 不需要这些资料。

## 勘误和图片反馈

欢迎通过 [Issues](https://github.com/bit2008xing/eggplant-book/issues) 提交章节名、菜谱编号或图号及相关资料。图片权属反馈请附原作品链接和可公开核对的署名依据，避免公开个人证件、地址等隐私信息。
