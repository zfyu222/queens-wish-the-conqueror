# Queen's Wish: The Conqueror 汉化项目

Windows Steam 版主汉化与可选体验优化的安装说明、下载附件均见 [GitHub Releases](https://github.com/zfyu222/queens-wish-the-conqueror/releases/tag/v1.0)。

## 游戏信息
- 原名为 Queen's Wish: The Conqueror，中文暂译《女王之愿：征服者》。
- 由 Spiderweb Software 开发并发行，Steam 版于 2019 年 9 月 11 日发售，支持 Windows 和 macOS，商店语言表仅列英语。[Steam 商店](https://store.steampowered.com/app/1058130/)
- 本机为 Steam Windows 版，App ID `1058130`，Build ID `20375255`。
- 本地程序 `Queen's Wish.exe` 为原生 x64 PE，随游戏附带 SDL2、SDL2_image 和 SDL2_mixer。引擎名称与版本待确认。

## 游戏简介

这是一款单人奇幻角色扮演游戏。玩家扮演哈文帝国的王室成员，被女王派往帝国失去的殖民地。玩家可以服从女王、夺回领地，也可以走自己的路，通过外交或战斗影响各地势力。游戏包含开放式探索、回合制战斗与堡垒建设。[Steam 商店](https://store.steampowered.com/app/1058130/)

## 汉化目标
- 范围涵盖游戏本体的剧情、对话、任务、界面及图片中的可见文字。
- 目标语言：简体中文
- 图片文字翻译：启用

## 图片文字流程
- 项目在 `localization_project.json` 中记录了用户启用图片文字汉化的选择。
- 常规解包后用 `game-image-extract` 识别并复核图片文字，使用 `game-translate` 分别处理常规文本和图片文本，再用 `game-image-repack` 合入图片译文。
- 图形目录共导出 962 个文件，去重后 GPU PP-OCRv6 medium 扫描 948 张，对 278 张候选和抽查图运行本地 Qwen。对话视觉复核后导出 132 条独立图片原文及 158 处坐标，使用独立的图片翻译子工程。
- 地图切片中的断裂地名沿用完整地图上的译文和排版。已用图像特征和共同区域像素比对注册 96 个地图资源，[注册结果](Extraction/map_variants.json) 记录原贴图哈希、大小和变换。识别清单仍有 84 个未决图像 ID，其中 81 个是由完整地图派生的切片，另 3 个含无法辨认的微小原字。
- 图片译文 132 条完成独立润色与审校。地图与奖章上的沃尔首都统一为「萨布伦」。工作室标志及教程里的数字 7 沿用原图。
- 使用 `Repack/prepare_image_regions.py` 绑定正式译文和位置，再通过 `Tools/image_text/staged_patch.py` 分阶段清字、绘字。29 张原生贴图的 156 处译文字迹均已对照原图复核。游戏格式复原后已检查另外 95 张有字迹变化的地图切片，共暂存 124 张替换图。主副标题按三个原分辨率绘制，教程箭头与纹理保留。 [逐图复核](Repack/image_visual_review.json)

## 技术栈
| 环节 | 工具 | 版本 |
|------|------|------|
| 提取 | Python、REA + Ghidra | Ghidra 12.1.4 |
| 翻译 | `translation_workflow.py`、Codex CLI（按现有配置选路） | 共用自定义工作流 |
| 回填 | MSVC x64、MinHook、GDI、原版 SDL2、分阶段 matched 贴图 | SDL2 2.0.10，MinHook `c3fcafd` |

## 文本提取
- 从游戏脚本、场景数据和原生程序提取 23,823 条记录。脚本 22,049 条，场景 658 条，原生程序 1,116 条。公开工程通过提取脚本的 `--restore-source` 入口，从已发布的资源位置映射重新生成英文原文 CSV。
- 脚本按 CP1252 解析。保留每个可见字段的独立出现位置，跳过空文案、仅用于脚本分支的空标记和脚本名字段。
- Ghidra 在 `0x140013ce0` 和 `0x140011870` 确认 `QWScenData.dat` 的野外和城镇记录尺寸，在 `0x14007d7a0` 和 `0x1400ae4f0` 确认地图标签及告示字段。程序内文本依据 [资源映射](queens-wish-the-conqueror_text.mapping.json) 中的地址逐条回查原始 PE 字节。
- 单列 CSV、资源字节位置及哈希由 [提取报告](Extraction/report.json) 绑定。程序内字符串的运行时覆盖待回填验证。
- `Extraction/prepare_images.py` 从两套图形资源导出 962 个原格式文件，清单保留 SHA-256、尺寸及相对游戏路径。校准样本确认主菜单、标志、世界地图和装备栏含有贴图文字。

## 翻译
- 常规文本共 23,823 条，已完成术语冻结、150 条试译、正文翻译、草稿全量检查、独立润色与独立审校。已导出正式译文，结构与术语校验均通过。游戏占位符含 `[N]`、`[P]`、`[B]`、`[F0]` 至 `[F6]`，以及对白、帮助页和界面排版控制符。[正式校验报告](TranslateFiles/reports/final_validation.json)
- 逐资源语境由 [提取上下文](Extraction/source_context.json) 提供。项目 [翻译配置](TranslateFiles/config/game-settings.json) 保护上述标记，格式化参数沿用共用程序保护。

## 回填
- `python Repack/stage_text.py --out <新目录>` 按资源位置回填脚本和场景字段，并为程序内文本生成查表数据。正式构建要求共用程序通过全文语义审校、导出并写入校验报告。
- SDL2 原版字库只适合原来的单字节文案。在 [已定位的排版入口](Repack/runtime_layout.json) 接入 Unicode 渲染，沿用游戏的 SDL 贴图绘制、裁剪、颜色和透明度。适配器按 Steam EXE 的 SHA-256 和函数签名校验游戏版本。
- `python Repack/build_adapter.py --out <新目录>` 用 MSVC x64 和 MinHook 构建适配器。构建核对了 678 个 SDL2 导出名称和序号。最终载荷应用于 22,001 条脚本文本、651 条场景文本和 1,113 条原生文本，另有 58 条与原文相同。场景 DAT 长度保持一致。
- Ghidra 在 `0x1400ac5b0` 确认图片加载优先级为 JPG、PNG。`Repack/stage_images.py` 恢复原版路径和格式，完整地图的字迹变化通过注册矩阵投至各分辨率切片。已查看 4 页切片预览，临近切片边缘的字形延续原图裁切位置。
- 用 `Repack/assemble_trial.py` 构建文字和贴图的完整测试载荷，再用 `Repack/install_local.py` 同步至本机 Steam 安装目录。隔离安装、重复安装和备份检查已通过。本机已核对实际安装的 497 个文件与 496 份原文件备份的哈希、UTF-8 文本表及 SDL2 2.0.10 转发。EXE、存档及设置未改动。[本机验证记录](Repack/local_test_validation.json)
- 可从 Steam 正常启动。待实机确认主菜单、对话换行、任务与动态占位符、世界地图、教程和存档读取。
- 玩家截图复现了开场字幕和对白的字形下半部分裁切。Ghidra 确认原排版函数使用文本框定位，最终由绘制器按视口裁剪。修复版保留完整的 GDI 字形和多行位图，并回写原引擎的排版高度；五种字号各通过左对齐与居中的离屏对照。已仅替换本机适配器 DLL 并验证备份及安装哈希，开场与对白实机复测待完成。

## 已知问题

- `G1731.png` 的木牌以及 `G288.png`、`G561.png` 嵌入旧界面截图的极小字，有部分在原图放大后仍无法可靠辨认。已读出的文案已保留在图片源 CSV。
- `G500.png` 的像素按钮与 `G561.png` 内训练截图的属性小字受原始字高和行距限制，游戏内可读性待测。

## 对外发布

- 主汉化 1.0 适配 Windows 64 位 Steam Build `20375255`。载荷包含 495 项 xdelta3 VCDIFF 差分、译文表及 SDL2 适配器。安装器从玩家的游戏目录备份并生成转发用的原版 SDL2 文件。安装后仍从 Steam 启动。[下载主汉化](https://github.com/zfyu222/queens-wish-the-conqueror/releases/download/v1.0/Queens_Wish_The_Conqueror_1.0.zip)
- [候选构建](Repack/build_release_stage.py) 接受测试载荷、最新适配器、原版备份和 [发布配置](Dispatch/release_config.json)。构建逐项核对原件哈希并重建差分，确认与测试载荷一致。构建依赖工作区的共用 PowerShell 安装器模板和 xdelta3 3.2.2 Windows x64 工具，附上其 Apache 2.0 许可。
- [安装回放](Repack/verify_release_stage.py) 在带中文路径的临时目录验证损坏载荷、安装、覆盖更新、重复安装、卸载与重装。核对 498 个安装目标及 506 项包内哈希。[回放记录](Repack/release_stage_validation.json)
- [发布封面](Dispatch/Artwork/title.png) 根据 Steam 官方横幅制作，用于发布页。[封面来源](Dispatch/Artwork/source.json)
- 本地归档名为 `女王之愿：征服者_子非鱼汉化1.0.zip`。GitHub 附件使用英文文件名并显示中文标签。

### 体验优化补丁

- 独立包 `女王之愿：征服者_体验优化1.0.zip` 适配 Windows 64 位 Steam Build `20375255` 和本项目主汉化 1.0。解压后打开「体验设置.cmd」，点「应用」即可启用选中的功能并自动保存设置。面板内的「恢复默认」恢复主汉化适配器，同时将移动和字号还原到 100%、关闭两个体验开关。升级或卸载主汉化前，从面板恢复默认。[下载体验优化](https://github.com/zfyu222/queens-wish-the-conqueror/releases/download/v1.0/Queens_Wish_Enhancement_1.0.zip)
- 面板可将探索移动设为 50%～300%、汉化字号设为 100%～300%，并独立切换交互图标和镜头跟随。固定界面按可用空间缩小字号。交互图标使用游戏对可使用对象的筛选，停下后可自由移动镜头。
- 构建在 [适配器脚本](Repack/build_adapter.py) 增加 `--enhancement`，生成附带 678 个 SDL2 导出的可选适配器，用 [独立打包脚本](Repack/package_enhancement.py) 生成 ZIP。移植参考 Avadon 的设置、原生移动与镜头分层设计，Queen’s Wish 的地址和数据结构由 [REA 和 Ghidra 证据](Repack/enhancement_validation.json) 记录。
- 受控验证覆盖原生计数器 detour、五档速度、战斗速度保护、镜头插值及停止后的自由镜头、300% GDI 字号和固定标签适配、交互图标坐标及原选择表恢复。隔离回放从唯一入口打开真实面板，覆盖应用、重复应用、关闭、恢复默认和损坏包拦截。实机画面和操作待复测。

### 工程入口

- 将本工程置于 StaticHanHua 工作区的 `Projects/queens-wish-the-conqueror/` 路径，并将自有的 Windows Steam 原版游戏目录连接为 `Game/`。原版程序 SHA-256 由 [排版定位](Repack/runtime_layout.json) 记录。[共用工作区](https://github.com/zfyu222/StaticHanHua)
- 在项目根目录用 Python 3.12 执行 `python Extraction/extract_text.py --restore-source queens-wish-the-conqueror_text.csv`。然后运行 `python Repack/stage_text.py --out <新目录>`，从原文、[正式文字译文](queens-wish-the-conqueror_text_translated.csv)、[资源映射](queens-wish-the-conqueror_text.mapping.json) 与 [译文校验报告](TranslateFiles/reports/final_validation.json) 构建文本载荷。构建脚本引用工作区的 `Tools/localization/`。
- [图片译文](queens-wish-the-conqueror_images_text_translated.csv) 与 [图片映射](queens-wish-the-conqueror_images_text.mapping.json) 对应。`Repack/prepare_image_regions.py --out <新目录>` 准备图像合入，再由工作区 `Tools/image_text/staged_patch.py` 生成逐图预览和渲染清单。核对 [图像复核记录](Repack/image_visual_review.json) 后，运行 `python Repack/assemble_trial.py --verified-images <已验收渲染目录> --out <新目录>`。
- [SDL2 适配器源码](Repack/native/adapter.cpp) 使用 MSVC x64、`Tools/native/MinHook` 固定提交 `c3fcafdc10146beb5919319d0683e44e3c30d537` 及工作区 Avadon: The Black Fortress 项目的 `Repack/native/localization_core.hpp`。重编时运行 `python Repack/build_adapter.py --out <新目录>`。
- 完整重建贴图需要重新生成并复核中间渲染目录。发布端的 [归档入口](Repack/finalize_release.py) 还依赖本地翻译工作流数据库和发布授权报告。已分发的附件可以用各自的 SHA-256 清单离线核对。

## 版本记录
- 2026-11-27 - 初始化汉化项目工作区（start-translate skill）
- 2026-11-28 - 完成文本及图片回填，安装到 Steam Build `20375255` 供本机测试。
- 2026-11-29 - 修复运行时中文字形下缘裁切，更新本机适配器。
- 2026-11-29 - 补齐快捷键、角色查看属性、角色创建和对白确认项的界面漏译，增大运行时字号。快捷键与属性值随原游戏数据输出，用户输入的角色名原样保留。使用实际游戏 EXE 和翻译表验证了 29 项快捷操作及 16 条截图样例，另通过 10 组放大字体离屏绘制比对。已核对本机新版及上一版 DLL 的备份哈希，实机复测待完成。
- 2026-11-29 - 补齐角色技能页的 17 项属性标签、支援加成和动态能量消耗。依据 Ghidra 定位提示框的测量与绘制调用，为多行悬浮提示添加深棕底板。MSVC 构建通过，678 项 SDL2 导出一致，本机 DLL 与转发库哈希核对通过。底板和角色界面待实机复测。
- 2026-11-29 - 构建并安装独立体验优化 1.0，提供探索移动倍率、汉化字号、交互图标及镜头跟随。安装和卸载通过隔离回放。
- 2026-11-29 - 合并体验优化入口，在同一面板完成应用和恢复默认。
- 2026-11-29 - 首次对外发布主汉化 1.0 和独立体验优化 1.0。
