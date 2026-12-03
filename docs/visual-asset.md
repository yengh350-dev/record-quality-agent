# 病历质控视觉说明

首页展示合成病例 RX-001 的真实规则结果。跨文书图版直接读取两份文书的证据锚点，提示冲突位置，点击进入原文复核。桌面和移动端都保留这个入口。

封面所用病历夹和医疗器材图由 OpenAI ImageGen 生成。对外效果图将运行中的浏览器界面置入临床背景，图中病例和字段都取自本项目的模拟案例。所有人员均未出镜。

# 图像生成提示词

## 封面图

> Design a deeply art-directed premium clinical product still life for topic 12 病案镜, actual inpatient medical record quality auditing. Wide landscape 16:10, critical visual information in the CENTRAL SQUARE so a cropped dashboard tile retains the compelling subject. A precision-cut open medical records folio in ink navy textured cloth holds EXACTLY TWO flat diagnostic documentation forms side by side, both with beautifully organized fine parallel hospital chart rows and credible tiny non-legible column descriptors, with a translucent champagne-amber alignment straightedge going horizontally THROUGH THE CENTER across corresponding clinical chart lines. A single sophisticated dusty lilac index strip marks a location, a small vermilion or coral outlined circle marks two subtly differing rows, and one small real dark navy stethoscope with a brushed steel chestpiece is tucked into the lower corner as secondary context. Two independent records, immediate sense of careful discrepancy finding. Editorial from a top international healthcare technology studio, geometric strong composition on neutral creamy ceramic, luxuriously tactile materials, precise directional daylight and tasteful sharp but soft-edged shadows, composed tight with content filling frame, medical attention to detail. Distinct accent palette warm ivory #f5f2ed, midnight ink blue #162747, periwinkle violet #7a73ba, soft cobalt #aec2f4, champagne amber #e9ac62, restrained burnt coral #cc665c. Color contrasts sophisticated, slightly cinematic but realistically photographed. Medical forms flat and crisp, no piles of paper, no monitor or scanner, no fancy science fiction machine, no human being, hands or faces, no logos, no large printed words, no cover typography, no generic gradient, no green or teal colors and no mint even in shadows, neutral cream whitebalance. Important: no broad empty area anywhere, the central region contains the chart forms and amber alignment tool, visually complete in its own right. Professional visual for a Chinese hospital presentation, genuine design, high resolution.

## 产品效果图背景

> Create a premium physical set background for a Chinese clinical software product studio render. Landscape 16:10. It must work as an image in its own right and as an OUTER frame for an application screenshot (screenshot will be added afterwards). Attractive content across the scene, no empty void in center: central field is densely resolved but visually quiet with crisp close spaced pressed rule lines in subtle lavender-gray and thin ivory vertical lines, desaturated design resembling a single medical chart grid on warm paper. In margins are tactile overlapping clinic stationery edges and a slightly cropped small brushed silver and ink-blue stethoscope chestpiece, half an indigo clinical folio edge and tiny amber delineators. Modern hospital visual identity, calm luxury, considered sharp geometric layout, soft sunlight and intelligent use of texture; viewed top-down with a small subtle oblique perspective. Pale warm ivory #f4f1ec, very light neutral cool slate, lavender-gray, muted porcelain blue, accents of matte navy and champagne amber. Very deliberate grayscale-light balance, no green, no teal, no wall or empty tabletop or blank center, no human subjects or body parts, no gradient, no text, logos, stickers, no optical instrument, no screens, no website or demo frame. No sheet stack in the middle. Professional texture and clinical form lines continue all the way across the scene, useful as a composed launch board surrounding a clinical interface.
# 冲突推演场景图

新版冲突推演使用内置 ImageGen 生成的现代医院文书工作站照片式插图。图中屏幕为模糊的虚构文书，不含病例数据。页面将图片裁在标题侧边并让边缘退入背景。手机用较短构图，证据图、字段锁定和方案表使用应用实际数据。

最终提示词的主要约束为自然漫射日光、现代医院文书工作位、银色双栏屏幕与少量蓝紫和琥珀标记、真实材质、正中偏斜机位、无头像、无人员和可读数据。文件使用 WebP 压缩。 [场景素材](../static/assets/planner-evidence.webp)

## 规则判定矩阵场景图

本版用内置 ImageGen 生成自然光下的现代文书工作桌，用于总览和判定入口。最终提示词以白色桌面、蓝灰支架上的横屏平板、正面偏斜的镜头、两份带淡紫和杏色标记的夹页为主体。屏幕文字虚构且虚焦。工作台根据屏幕大小裁切并将边缘融入背景。 [新版照片式素材](../static/assets/applicability-evidence.webp)

## 规则发布验收场景图

ImageGen 的构图提示以当代医院文书桌、并排校对的两份白色模拟文书和自然窗光为主，辅以淡紫挡板和杏色页签。镜头保持近距离斜视，保留纸面和室内的材质，避免人物与可读数据。工作台使用压缩 WebP，文字、验收结论和差异证据由应用排版。 [发布验收照片式素材](../static/assets/release-gate-evidence.webp)

## 整改任务台场景图

ImageGen 的构图提示围绕现代临床文书台。自然窗光、杏白签收夹、淡紫档案架和少量珊瑚色批注组成右侧视觉，桌面保留真实材质。表单为图像模型生成的虚构道具，任务、证据和处理状态由界面从工作库读取。 [整改任务场景](../static/assets/task-desk.webp)

## 数据接入场景图

用 ImageGen 生成自然光下的现代文书扫描工作位。浅灰扫描仪、对齐槽和靛蓝收件盘提示批量接入的使用场景。画面只使用虚构表单道具，页面右侧保留进纸路径和纸面。 [接入工作位](../static/assets/intake-desk.webp)

## 复测对照场景图

用 ImageGen 生成自然窗光下的双份文书校对桌。编号 01、02 的虚构表单和金属对齐尺提示两侧对照。工作台另以四态矩阵、状态符号和实测计数呈现核查。 [双批对照场景](../static/assets/intake-compare-desk.webp)

新版首页把检索字段放在调阅病案夹上，右侧保留可点击的实时索引。进入病例后用登记栏、文书字段和证据代替场景图。 [交互首页](navigation-home.png) · [归档复查单](recheck-form.png)
