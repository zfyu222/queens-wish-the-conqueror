# Queen's Wish: The Conqueror 汉化项目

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
- 图片资源初查位置为 `Game/Queen's Wish Files/Queen's Wish Graphics/` 和 `Game/Queen's Wish Files/Queen's Wish Graphics Core/`，其中的可见文字待逐图筛查。

## 技术栈
| 环节 | 工具 | 版本 |
|------|------|------|
| 提取 | Python、REA + Ghidra | Ghidra 12.1.4 |
| 翻译 |  |  |
| 回填 |  |  |

## 文本提取
- 在项目根目录运行 `python Extraction/extract_text.py`，从游戏脚本、场景数据和原生程序提取 23,823 条记录。脚本 22,049 条，场景 658 条，原生程序 1,116 条。
- 脚本按 CP1252 解析。保留每个可见字段的独立出现位置，跳过空文案、仅用于脚本分支的空标记和脚本名字段。
- Ghidra 在 `0x140013ce0` 和 `0x140011870` 确认 `QWScenData.dat` 的野外和城镇记录尺寸，在 `0x14007d7a0` 和 `0x1400ae4f0` 确认地图标签及告示字段。程序内文本依据 [Ghidra 字符串清单](Extraction/native_display.json) 中的地址逐条回查原始 PE 字节。
- 单列 CSV、资源字节位置及哈希由 [提取报告](Extraction/report.json) 绑定。程序内字符串的运行时覆盖待回填验证。
- `Extraction/prepare_images.py` 从两套图形资源导出 962 个原格式文件，清单保留 SHA-256、尺寸及相对游戏路径。校准样本确认主菜单、标志、世界地图和装备栏含有贴图文字。

## 翻译
- 常规文本已初始化为共用 API 工作流，并在本地生成首轮术语提取任务。游戏占位符含 `[N]`、`[P]`、`[B]`、`[F0]` 至 `[F6]`，以及对白、帮助页和界面排版控制符。
- 逐资源语境由 [提取上下文](Extraction/source_context.json) 提供。项目 [翻译配置](TranslateFiles/config/game-settings.json) 保护上述标记，格式化参数沿用共用程序保护。

## 回填
- `python Repack/stage_text.py --out <新目录>` 按资源位置回填脚本和场景字段，并为程序内文本生成查表数据。正式构建要求共用程序通过全文语义审校、导出并写入校验报告。
- SDL2 原版字库只适合原来的单字节文案。在 [已定位的排版入口](Repack/runtime_layout.json) 接入 Unicode 渲染，沿用游戏的 SDL 贴图绘制、裁剪、颜色和透明度。适配器按 Steam EXE 的 SHA-256 和函数签名校验游戏版本。
- `python Repack/build_adapter.py --out <新目录>` 用 MSVC x64 和 MinHook 构建适配器，已核对 678 个 SDL2 导出名称和序号。22,707 个脚本及场景位置通过隔离回填检查，场景 DAT 的长度保持一致。正式译文、贴图合入和实机部署待完成。

## 已知问题

## 版本记录
- 2026-11-27 - 初始化汉化项目工作区（start-translate skill）


## 本次数据集
仅翻译已视觉确认的图片原文；普通文本翻译状态保持独立。
