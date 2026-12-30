"use strict";

const english = {
  "反重力需要验证 Google 账号。请在 Mac 终端运行 agy，输入 /usage，按提示完成验证后重新发送。":
    "Antigravity requires Google account verification. Run agy in Terminal on your Mac, enter /usage, follow the verification prompt, then resend.",
  停止: "Stop",
  "{0} 个任务": "{0} tasks",
  单独点名可向正在执行的成员补充消息:
    "Mention one active member to send a follow-up.",
  置顶: "Pin",
  取消置顶: "Unpin",
  重命名: "Rename",
  分享: "Share",
  复制标题: "Copy title",
  复制会话链接: "Copy chat link",
  "复制会话 ID": "Copy chat ID",
  复制工作目录: "Copy working directory",
  标记为未读: "Mark as unread",
  标记为已读: "Mark as read",
  移至项目: "Move to project",
  "仅调整分类，工作目录不变":
    "Organize only. Working directory stays the same.",
  移至分区: "Move to section",
  新建分区: "New section",
  移出分区: "Remove from section",
  分叉: "Fork",
  在新分支中继续: "Continue in a new branch",
  从最近消息新建群聊: "Start group from recent messages",
  在新窗口中打开: "Open in new window",
  归档: "Archive",
  取消归档: "Unarchive",
  删除: "Delete",
  "从侧栏删除会话？": "Remove chat from sidebar?",
  "只从当前浏览器的伐木累侧栏移除，保留原会话和聊天记录。":
    "Only removes this chat from Family’s sidebar in this browser. The original session and history are kept.",
  会话操作: "Chat actions",
  已归档: "Archived",
  未读: "Unread",
  保存: "Save",
  "无法复制，请检查剪贴板权限。":
    "Could not copy. Check clipboard permissions.",

  已向反重力发送补充消息: "Follow-up sent to Antigravity",
  "反重力未接受补充消息，请检查原会话后重试。":
    "Antigravity rejected a follow-up. Check the original chat before retrying.",
  "原会话正在执行其他任务，本次未发送。":
    "Another task is running in this chat. Message not sent.",
  切换侧栏: "Toggle sidebar",
  "今天和谁聊？": "Who would you like to chat with?",
  立即发送: "Send now",
  "正在处理 · 可直接补充消息": "Working · Send a follow-up anytime",
  "桌面端运行中 · 发送后由桌面端排队":
    "Desktop busy · Messages will queue on desktop",
  "已运行 {0} 条命令": "Ran {0} commands",
  "正在运行 · {0} 条命令": "Running · {0} commands",
  "{0} 条失败": "{0} failed",
  "等待 @{0} 完成当前任务": "Waiting for @{0} to finish",
  "停止 @{0} 的任务": "Stop task for @{0}",
  查看任务: "View task",
  排队中: "Queued",
  发送方式: "Delivery",
  "立即发送给 @{0}": "Send now to @{0}",
  排队发送: "Queue",
  "当前任务暂时无法接收补充消息，请查看任务状态。":
    "This task cannot accept a message right now. Check its status.",
  "请只点名正在执行的成员。": "Mention only the active member.",
  "尚未收到客户端确认，请先查看消息记录，避免重复发送。":
    "The client has not confirmed delivery. Check the chat before retrying.",
  "当前排队任务较多，请稍后再发。": "Too many pending tasks. Try again later.",
  "用时 {0}": "Elapsed {0}",
  进度: "Update",
  等待命令完成: "Waiting for command",
  "附件不可用。": "Attachment unavailable.",
  运行记录: "Activity",
  "{0} 步": "{0} steps",
  仅你可见: "Only you",
  已运行: "Ran",
  已修改: "Edited",
  已读取: "Read",
  已搜索: "Searched",
  已调用: "Used",
  执行失败: "Failed",
  已中止: "Stopped",
  未报告结果: "No result reported",
  "Codex 桌面端运行时": "When Codex desktop is busy",
  "直接插话，不排队（默认）": "Steer the original chat, never queue (default)",
  "优先插话，无法插话时排队": "Steer if possible, otherwise queue",
  "当前无法直接插话，草稿保留。请用 ChatGPT-Family.command 启动桌面端，或在设置中允许排队。":
    "Can't steer this task. Draft kept. Launch the desktop app with ChatGPT-Family.command or allow queuing in Settings.",
  "无法连接桌面端当前任务，消息未发送。请用共享启动器打开 ChatGPT，或在设置中允许排队。":
    "Could not reach the desktop task. Not sent. Use the shared launcher or allow queuing in Settings.",
  "原会话恢复失败，消息未发送。请确认桌面端已释放该会话后重试。":
    "Could not resume. Nothing was sent. Release the original chat on desktop and retry.",
  "保留草稿，稍后手动发送": "Keep draft and send manually later",
  "直接插话需要桌面端与伐木累共用 Codex 服务。无法插话时默认保留草稿。":
    "Steering requires a shared Codex server. By default, unavailable steering keeps your draft.",
  "桌面端运行中 · 请在任务结束后手动发送":
    "Desktop busy · Send manually when it finishes",
  "原会话暂不可用，草稿已保留。":
    "Original chat unavailable. Your draft is preserved.",
  "将发送到新分支 · 回复单独保存": "New branch · Replies saved separately",
  "Codex 成员会话正由其他客户端占用。请在该客户端关闭此会话后重试，原记录仍保留。":
    "Another client is using this Codex member’s session. Close that session there and retry. Its history is preserved.",
  " 等待原会话": " · Waiting for original session",
  "桌面端独占原会话 · 尚未发送，释放后自动继续":
    "Desktop holds this session · Not sent yet. Will continue after release.",
  "原会话正在执行其他任务 · 结束后自动继续":
    "Original chat busy · Will continue when the task finishes.",
  "等待原会话超时，未发送消息。请在桌面端释放该会话后重试。":
    "Timed out waiting for the original session. Nothing sent. Release the session on desktop and retry.",
  "暂时找不到原会话，已保留会话关联。请检查客户端后重试。":
    "Original session unavailable. The link is preserved. Check the client and retry.",
  任务空闲超时: "Task inactivity timeout",
  "5 分钟": "5 minutes",
  "10 分钟": "10 minutes",
  "20 分钟": "20 minutes",
  "30 分钟（默认）": "30 minutes (default)",
  "1 小时": "1 hour",
  "2 小时": "2 hours",
  不自动停止: "Never stop automatically",
  "从下次发送起生效。收到进度会重新计时，等待网页审核时暂停计时。长时间无输出时可选“不自动停止”。":
    "Applies to new requests. Progress resets the timer and pending web approvals pause it. For long tasks without output, choose Never stop automatically.",
  "已用 {0}": "Elapsed {0}",
  "调用工具 {0} 次": "Tool calls · {0}",
  "无新进度 {0}": "Idle {0}",
  "空闲上限 {0} 分钟": "Idle limit {0} min",
  已暂停空闲计时: "Idle timer paused",
  正在恢复会话: "Resuming session",
  正在连接客户端: "Connecting to client",
  正在执行命令: "Running command",
  正在修改文件: "Editing files",
  正在读取文件: "Reading files",
  正在搜索: "Searching",
  正在调用工具: "Using a tool",
  正在处理: "Working",
  正在继续任务: "Continuing task",
  已拒绝操作: "Action declined",
  "请选择有效的空闲超时。": "Select a valid inactivity timeout.",
  "客户端登录已失效，请重新登录。": "Sign in to the client again.",
  "客户端拒绝了操作，请检查权限设置。":
    "The client denied this action. Check permissions.",
  "模型额度不足或请求过于频繁，请检查额度。":
    "Quota or rate limit reached. Check usage.",
  "客户端与模型服务的网络连接异常，请稍后再试。":
    "Network error connecting to the model. Try again later.",
  "客户端未完成本次请求，请查看客户端日志。":
    "The client did not complete this request. Check its logs.",
  "反重力提前结束了本次任务。": "Antigravity ended the task early.",
  "反重力桌面长时间无更新，已停止等待。请在桌面端确认任务状态。":
    "Stopped waiting for Antigravity updates. Check the task in the desktop app.",
  "原会话已不存在。请再次发送，将从群记录开始新会话。":
    "The original session is missing. Resend to start a new session from group history.",
  "客户端连接提前关闭，未收到完整回复。":
    "The client connection closed before the reply finished.",
  "长时间未收到任务进度，已超时停止。可调整空闲超时后发送「继续」。":
    "Task stopped after a period of inactivity. Adjust the timeout and send “continue”.",
  "本次操作未获批准。": "The action was not approved.",
  切换深浅色: "Toggle theme",
  查看剩余额度: "View remaining quota",
  新建群聊: "New group",
  新建对话: "New chat",
  按工具筛选: "Filter by tool",
  全部: "All",
  反重力: "Antigravity",
  群聊: "Group",
  项目: "Project",
  按项目筛选: "Filter by project",
  全部项目: "All projects",
  未关联项目: "No project",
  默认工作区: "Default workspace",
  搜索会话或项目: "Search chats or projects",
  搜索会话: "Search chats",
  会话列表: "Chats",
  "正在连接…": "Connecting…",
  返回会话列表: "Back to chats",
  新对话: "New chat",
  滚动到最新消息: "Scroll to latest message",
  最新消息: "Latest message",
  工具: "Tool",
  "Antigravity（反重力）": "Antigravity",
  "Codex 发送方式": "Codex delivery",
  原会话: "Original",
  新分支: "Branch",
  在此项目新建: "New in project",
  群设置与上下文: "Group settings & context",
  聊天记录: "Chat history",
  点名发言: "Mention a member",
  仅对本次操作生效: "This action only",
  拒绝: "Deny",
  允许一次: "Allow once",
  允许本轮: "Allow for turn",
  仅在该成员本轮发言期间生效: "This agent’s turn only",
  待发送的图片: "Image attachments",
  添加图片: "Add images",
  "添加图片（最多 4 张）": "Add up to 4 images",
  "给 Codex 发消息": "Message Codex",
  消息: "Message",
  发送: "Send",
  剩余额度: "Remaining quota",
  刷新: "Refresh",
  关闭额度面板: "Close quota panel",
  "按客户端账号统计，同一账号下的群成员共享额度。":
    "Members using the same account share its quota.",
  群名: "Group name",
  "例如，产品方案讨论": "e.g. Product planning",
  工作目录: "Working directory",
  "~/Documents/Github/项目名": "~/Documents/Github/project",
  共享上下文: "Shared context",
  "写下项目背景、目标或已定结论。每位成员发言前都会读到。":
    "Add background, goals or decisions. Each member reads this before replying.",
  群成员: "Members",
  "＋ 添加成员": "+ Add member",
  "同一工具可以添加多次，给每位成员取不同的昵称。新成员能看到群里最近的消息。":
    "You can add the same tool more than once. Use a unique name for each member. New members can see recent group messages.",
  取消: "Cancel",
  创建群聊: "Create group",
  昵称: "Name",
  移除成员: "Remove member",
  模型: "Model",
  "自定义模型 ID": "Custom model ID",
  "输入模型 ID": "Enter model ID",
  速度: "Speed",
  默认: "Default",
  标准: "Standard",
  快速: "Fast",
  推理: "Effort",
  推理强度: "Reasoning effort",
  审核权限: "Approvals",
  角色说明: "Role",
  "角色说明（可选）": "Role (optional)",
  查看图片: "View image",
  关闭大图: "Close image",
  图片预览: "Image preview",
  下载原图: "Download original",
  关闭预览: "Close preview",
  放大: "Zoom in",
  缩小: "Zoom out",
  适应窗口: "Fit",
  查看大图: "View full image",
  "无法预览这张图片。": "Unable to preview this image.",
  "加载图片…": "Loading image…",
  "图片加载失败，点此重试": "Image unavailable. Click to retry.",
  图片: "Image",
  移除图片: "Remove image",
  "请选择 25 MB 以内的照片或截图。": "Choose an image up to 25 MB.",
  "这张图片无法读取，请换用 JPG、PNG 或 WebP。":
    "Cannot read this image. Try JPG, PNG or WebP.",
  "群聊暂只支持文字消息。": "Groups currently support text only.",
  "每次最多发送 4 张图片。": "Attach up to four images per message.",
  关闭: "Off",
  极低: "Minimal",
  低: "Low",
  中: "Medium",
  高: "High",
  很高: "Extra high",
  最大: "Max",
  极高: "Ultra",
  持续: "Persistent",
  "桌面默认（网关）": "Desktop default (gateway)",
  工具默认: "Tool default",
  "自定义模型 ID…": "Custom model ID…",
  "CLI 默认": "CLI default",
  "快速模式可能消耗更多额度。": "Fast mode may use more quota.",
  "通过本机 agy CLI 发言。": "Uses the local agy CLI.",
  "网关离线，请选择一个 CLI 模型。": "Gateway offline. Choose a CLI model.",
  "正在获取模型…": "Loading models…",
  "列表不可用，可手填模型 ID": "List unavailable. Enter a model ID.",
  "查询中…": "Checking…",
  剩余: " remaining",
  "{0} 上报": "Reported {0}",
  "{0} 重置": "Resets {0}",
  "暂时无法查询，请稍后刷新。": "Unavailable. Try refreshing later.",
  "填写 Mac 上已有的工作目录": "Enter an existing folder on your Mac",
  群设置: "Group settings",
  保存修改: "Save changes",
  "指定其他工作目录…": "Choose another folder…",
  策划: "Planner",
  "提出具体方案，说明理由和取舍。":
    "Propose a concrete plan and explain the tradeoffs.",
  评审: "Reviewer",
  "检查方案的可行性，指出遗漏并提出改进建议。":
    "Check feasibility, flag gaps and suggest improvements.",
  刚刚: "Just now",
  "{0} 分钟前": "{0}m ago",
  "{0} 小时前": "{0}h ago",
  等待确认: "Awaiting approval",
  "已完成 · 待查看": "Completed · Unread",
  正在运行: "Running",
  历史会话: "History",
  待确认: "Pending",
  运行中: "Running",
  已完成: "Done",
  "群聊 · {0} 位": "Group · {0}",
  " · 仅查看": " · View only",
  没有匹配的会话: "No matching chats",
  "此范围暂无会话，点上方新建对话": "No chats here. Start one above.",
  已排队: "Queued",
  "正在发送…": "Sending…",
  "输入消息，开始一段新对话。": "Send a message to start a chat.",
  "发消息让大家依次讨论，或点击下方昵称点名。":
    "Message everyone or select a name below to mention a member.",
  "暂无可展示的文字消息。": "No text messages yet.",
  "正在读取会话…": "Loading chat…",
  请在桌面端处理: "Continue in the desktop app",
  此会话仅可查看: "View-only chat",
  "给 {0} 发消息": "Message {0}",
  "请打开 Antigravity 桌面端。": "Open Antigravity on your desktop.",
  "仅有本地记录，可在此项目新建对话。":
    "Local history only. Start a new chat in this project.",
  "沿用反重力桌面端权限，项目作为工作目录提示。":
    "Uses Antigravity desktop permissions and the project as a working directory hint.",
  "Codex 完全访问权限 · Shift + Enter 换行":
    "Codex · Full access · Shift + Enter for a new line",
  "Codex 未启用完全访问权限，消息未发送。请检查客户端权限。":
    "Codex did not enable full access. Check client permissions. Your message was not sent.",
  " 只读对话 · Shift + Enter 换行":
    " · Read only · Shift + Enter for a new line",
  会话不可用: "Chat unavailable",
  正在重新连接: "Reconnecting",
  " 正在回复…": " is replying…",
  桌面端运行中: "Running on desktop",
  项目不可用: "Project unavailable",
  "请恢复原项目目录后继续讨论。":
    "Restore the original project folder to continue.",
  "发给全群，或 @成员": "Message everyone or @mention a member",
  "未点名时全员依次回复 · 最多 {0} 轮":
    "Without a mention, everyone replies in turn · Up to {0} rounds",
  "讨论进度 {0} · 可随时停止": "Round {0} · Stop anytime",
  邀请智能体: "Invite agent",
  搭档: "Partner",
  带入记录: "Include history",
  "最近 20 条文字": "Last 20 text messages",
  "最近 120 条文字": "Last 120 text messages",
  不带入记录: "No history",
  "原会话保留。所选文字将复制到新群，群成员发言时可见。不包含图片，也不会同步后续消息。":
    "The original chat stays intact. Copied text is shared when agents reply. Images and future messages stay in the original chat.",
  最多讨论轮数: "Round limit",
  "每轮每人最多发言一次。成员互相 @ 可继续下一轮，无人接话就提前结束。":
    "Each agent speaks once per round at most. Mentions can start another round. Discussion ends when no one else is invited.",
  "讨论轮数须为 1 到 10 之间的整数。":
    "Choose a whole number between 1 and 10.",
  "请选择有效的原会话和共享范围。": "Choose a valid chat and history range.",
  "请保留原会话的智能体。": "Keep the original agent in the group.",
  "请保留原会话的项目。": "Keep the project from the original chat.",
  "暂时无法获取原会话记录。": "Original chat history is unavailable.",
  "群聊 · {0} 位智能体": "Group · {0} agents",
  等待你的审核: "Awaiting your approval",
  本机已连接: "Connected",
  连接中: "Connecting",
  "正在加载 · 点此重试": "Loading · Tap to retry",
  "会话显示失败，请刷新": "Display error. Reload the page.",
  "连接超时，正在重试": "Timed out. Retrying…",
  "网络中断，正在重试": "Offline. Retrying…",
  "访问被拒绝 (403)": "Access denied (403)",
  "正在连接伐木累…": "Connecting to 伐木累…",
  "正在提交…": "Submitting…",
  "正在生成回复…": "Generating a reply…",
  "桌面端正在处理这条会话，完成后可继续发送。":
    "Wait for the desktop app to finish before sending.",
  "排队消息已撤回。": "Queued message withdrawn.",
  "已停止本次回复。": "Reply stopped.",
  "等待确认或补充输入，请在 Mac 的 Antigravity 桌面端处理。网页不会自动批准。":
    "Antigravity needs your approval or input on the Mac. Requests are not automatically approved.",
  "沿用 Codex 桌面权限 · 需要审批时请在 Mac 上处理":
    "Uses Codex desktop permissions · Approve requests on the Mac",
  等待桌面端接收: "Waiting for desktop",
  "Codex · 桌面端运行中": "Codex · Running on desktop",
  "Codex · 原会话同步": "Codex · Original chat synced",
  "排队中 · 接收前可撤回，已接收的消息请在桌面端处理":
    "Queued · Withdraw before delivery or manage delivered messages on desktop",
  "正在发往原会话…": "Sending to the original chat…",
  "正在处理图片…": "Processing images…",
  "桌面端正在处理 · 新消息将排队": "Desktop busy · New messages will queue",
  与桌面端共用原会话: "Sharing the original desktop chat",
  "桌面端占用中 · 发送前可选择在分支中继续":
    "Desktop busy · You can continue in a branch",
  "已选 {0} / 4 张图片": "{0} of 4 images selected",
  停止生成: "Stop generating",
  撤回排队消息: "Withdraw queued message",
  在分支中继续: "Continue in branch",
  发送至原会话: "Send to original chat",
  "图片过大，请减少数量。": "Images too large. Attach fewer images.",
  "登录已失效，请重新登录。": "Session expired. Sign in again.",
  "服务暂时不可用，请检查网络连接。":
    "Service unavailable. Check your connection.",
  "请求未完成。": "Request incomplete.",
  "该会话暂不可用，请从列表重新选择。":
    "Chat unavailable. Select another chat.",
  找不到会话: "Chat not found",
  "已发送，暂未读到新会话。请刷新列表后查看。":
    "Sent. Refresh the list to find the new chat.",
  "撤回仍在排队的这条消息？已经开始的桌面任务不会中断。":
    "Withdraw this queued message? Tasks already running on desktop will continue.",
  "请分析所附图片。": "Please analyze the attached images.",
  "Codex 桌面端正在占用这条会话。要从当前上下文创建分支并发送吗？分支会单独显示，后续消息不会写入原会话。":
    "Codex desktop is using this chat. Send in a separate branch with the current context? Later messages stay in the branch.",
  "将发送到 Antigravity 桌面端，沿用它的工具与文件权限。继续发送吗？":
    "Send to Antigravity desktop with its tool and file permissions?",
  "连接中断，请先检查聊天记录，避免重复发送。":
    "Connection lost. Check the chat before sending again.",
  "发送失败，请检查连接。": "Send failed. Check your connection.",
  复制: "Copy",
  已复制: "Copied",
  请手动复制: "Copy manually",
  代码: "Code",
  设置: "Settings",
  关闭设置: "Close settings",
  界面语言: "Language",
  外观: "Appearance",
  浅色: "Light",
  深色: "Dark",
  我的消息: "My message",
  智能体的回复: "Agent reply",
  聊天背景: "Chat background",
  我的气泡: "My bubble",
  默认回复: "Default reply",
  智能体: "Agents",
  名称: "Name",
  回复气泡: "Reply bubble",
  当前群成员: "This group",
  "自动保存到本浏览器，浅色和深色分别配色。":
    "Saved in this browser. Light and dark themes have separate colors.",
  恢复当前主题配色: "Reset theme colors",
  完成: "Done",
  只读对话: "Read only",
  "只读对话，不启用命令工具。": "Read-only chat without command tools.",
  请求批准: "Ask for approval",
  "工作区内可直接操作，越界操作按 Codex 规则在这里询问。":
    "Codex can work inside the workspace. It asks here when its rules require approval.",
  帮我批准: "Approve for me",
  "使用 Codex 自动审核，可能增加额度消耗。":
    "Codex reviews requests automatically. This may use more quota.",
  "自定义 (config.toml)": "Custom (config.toml)",
  "使用本机 Codex 配置中的权限和审核方式。":
    "Use permissions and approval settings from your local Codex configuration.",
  完全访问权限: "Full access",
  "无需审批，可使用网络、执行命令并修改电脑上的任意文件。":
    "Can use the network, run commands and change any file on this computer without approval.",
  沿用客户端: "Client settings",
  "桌面默认走网关，审批在桌面处理。选择 CLI 模型后按客户端设置在这里审批。":
    "The desktop gateway handles approvals on the Mac. Choose a CLI model to review requests here.",
  "默认 · Default": "Default",
  "接受编辑 · Accept edits": "Accept edits",
  "自动 · Auto": "Auto",
  "计划 · Plan": "Plan",
  "不询问 · Don't ask": "Don't ask",
  "按反重力的权限设置审核编辑和命令。":
    "Review edits and commands using Antigravity permissions.",
  "自动批准工作区内文件编辑。":
    "Allow file edits in the workspace automatically.",
  "允许编辑和安全命令，不可逆操作会请求批准。":
    "Allow edits and safe commands. Ask before irreversible actions.",
  "使用反重力的计划模式。": "Plan the task before executing it.",
  "只读对话，不开放工具。": "Read-only chat with tools disabled.",
  "按 Claude Code 规则询问文件修改和命令。":
    "Ask about edits and commands using Claude Code rules.",
  "自动接受工作区文件编辑。": "Allow workspace edits automatically.",
  "先探索项目并制定计划。": "Explore the project and plan first.",
  "由 Claude Code 自动判断操作风险。":
    "Let Claude Code assess risks automatically.",
  "拒绝需要审批的操作。": "Deny operations that require approval.",
  执行命令: "Run command",
  修改文件: "Change files",
  扩展权限: "Additional permissions",
  使用工具: "Use tool",
  "未找到 Claude Code CLI。": "Claude Code CLI not found.",
  "暂无额度数据。可在 Claude Code 中输入 /usage 查看。":
    "No quota data yet. Use /usage in Claude Code.",
  "未找到本机客户端。": "Local client not found.",
  "查询失败，请检查客户端登录状态和网络。":
    "Check your sign-in and network connection.",
  "客户端未返回剩余额度。": "The client did not report remaining quota.",
  "共享上下文最多 4,000 字。":
    "Shared context can contain up to 4,000 characters.",
  "请填写工作目录。": "Enter a working directory.",
  "请填写 Mac 用户目录或 /Volumes 下已有的项目文件夹。":
    "Enter an existing project folder under your Mac home directory or /Volumes.",
  "请选择项目并填写群名（最多 48 字）。":
    "Choose a project and enter a group name of up to 48 characters.",
  "请选择 2 至 6 位智能体。": "Choose 2–6 agents.",
  "成员格式有误。": "Invalid member.",
  "请选择工具，角色说明最多 240 字。":
    "Select a tool and use up to 240 characters for the role.",
  "请选择有效的审核权限。": "Choose a valid approval mode.",
  "请选择有效的速度和推理强度。": "Choose a valid speed and reasoning effort.",
  "反重力的推理强度由模型版本决定。":
    "Antigravity uses model variants for reasoning effort.",
  "请填写有效的模型 ID（最多 160 个字符）。":
    "Enter a valid model ID of up to 160 characters.",
  "昵称限 1 至 20 个文字、数字、下划线或短横线。":
    "Use 1–20 letters, numbers, underscores or hyphens for the name.",
  "请使用不同的昵称，不能使用 all、所有人、我或用户。":
    "Use unique names and avoid reserved mentions such as @all.",
  "找不到群聊或项目已变更。": "Group not found or project changed.",
  "未找到点名的成员，请点击群成员昵称。":
    "Unknown mention. Select a member by name.",
  "请等待当前讨论结束。": "Wait for the current discussion to finish.",
  "请在本轮讨论结束后编辑群聊。": "Edit the group after this round finishes.",
  "审核请求已结束。": "This approval request has ended.",
  "未收到文字回复。": "No text reply received.",
  "客户端未应用所选审核权限，未发送消息。请检查群设置与客户端权限。":
    "The client could not apply this approval mode. Message not sent. Check group and client settings.",
  "未能完成请求，请检查客户端登录、模型、权限设置和网络。":
    "Request failed. Check sign-in, model, permissions and network.",
  "请检查输入，最多 12,000 字。":
    "Check the message. The limit is 12,000 characters.",
  "请刷新本页后重试。": "Refresh the page and try again.",
  "暂时无法读取本机会话。": "Local chats are temporarily unavailable.",
  "请先打开 Antigravity 桌面端。": "Open Antigravity on your Mac first.",
  "Claude Code 的本机代理离线，请先启动 CC Switch。":
    "Claude Code proxy offline. Start CC Switch.",
  "Claude Code 的本机代理离线，请先启动 CC Switch 再发送。":
    "Claude Code proxy offline. Start CC Switch before sending.",
  "找不到群聊或关联项目。": "Group or linked project not found.",
  "本机找不到该会话。": "Chat not found on this Mac.",
  "这条会话仍在回复，请稍后再发。": "A reply is in progress. Try later.",
  "请等待当前会话完成。": "Wait for this chat to finish.",
  "请在 Mac 上重新登录 Codex。": "Sign in to Codex again on your Mac.",
  "请到 Antigravity 桌面端确认任务状态。":
    "Check task status in Antigravity on your Mac.",
  "请先在 Antigravity 桌面端处理待确认事项。":
    "Resolve pending requests in Antigravity on your Mac first.",
  "Antigravity 连接失败，请检查桌面端后刷新。":
    "Cannot connect to Antigravity. Check the desktop app and refresh.",
  "回复超过 10 分钟，请检查会话记录。":
    "The reply timed out after 10 minutes. Check the chat history.",
  "模型服务暂时不可用，请检查 Mac 网络和 Codex 额度。":
    "Model unavailable. Check your Mac’s connection and Codex quota.",
  "Codex 会话连接状态已变化，请刷新后选择原会话或分支。":
    "Codex connection changed. Refresh and choose the original chat or a branch.",
  "Codex 未接受消息，请检查客户端版本与登录状态。":
    "Codex did not accept the message. Check the client version and sign-in.",
  "暂时无法确认桌面端是否接收，请先查看原会话和消息队列，避免重复发送。":
    "Delivery is uncertain. Check the chat and queue before sending again.",
  "无法读写群聊记录，请检查本机存储。":
    "Cannot access group history. Check local storage.",
  "群聊意外中断，请检查已收到的回复。":
    "Group chat interrupted. Check the replies received so far.",
  "Codex 找不到原会话，请刷新列表。":
    "Codex could not find the original chat. Refresh the list.",
  "仅支持从本机总控台访问。": "Use the local app to access this page.",
  "会话 ID 不一致，已停止。": "Stopped due to a chat ID mismatch.",
  "图片或消息超过大小限制。": "Image or message exceeds the size limit.",
  "Claude 会话未能恢复。": "Could not resume the Claude chat.",
  "Claude Code 无法回复，请检查登录、模型和额度。":
    "Claude Code could not reply. Check sign-in, model and quota.",
  "请选择有效工具。": "Choose an available tool.",
  "共用原会话需确认沿用 Codex 桌面权限。":
    "Confirm Codex desktop permissions to share the original chat.",
  "需确认沿用 Antigravity 桌面权限。":
    "Confirm Antigravity desktop permissions.",
  "未能获取模型列表，请检查本机客户端。":
    "Models unavailable. Check your local client.",
  "图片格式或大小不支持，请重新选择，最多 4 张。":
    "Choose up to four images of a supported size and format.",
  "只能停止本网页发起的当前任务。":
    "Only the current task started here can be stopped.",
  "只能撤回尚未被桌面端接收的消息。":
    "Only messages awaiting desktop delivery can be withdrawn.",
  "原会话当前只能查看，请新建对话。":
    "The original chat is view only. Start a new chat.",
  "已有会话不能更换工具或项目。请新建会话。":
    "Start a new chat to change the tool or project.",
  "请选择有效项目和工具。": "Choose a valid project and tool.",
  "这张图片暂时不可用。": "Image temporarily unavailable.",
  "请刷新页面。": "Refresh this page.",
  "图片参数无效。": "Invalid image parameters.",
  客户端未提供命令详情: "The client provided no command details.",
  客户端未提供文件变更详情: "The client provided no file change details.",
  "请求已中断，请稍后重试。": "Request interrupted. Try again later.",
};

function tr(source, value) {
  const text =
    document.documentElement.lang === "en" && Object.hasOwn(english, source)
      ? english[source]
      : source;
  return value === undefined ? text : text.replace("{0}", () => value);
}

// Only bind the original page and its template, never messages or user input.
const staticLabels = [];
for (const root of [
  document,
  document.getElementById("memberTemplate").content,
]) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const label = node.data.trim().replace(/\s+/g, " ");
    if (Object.hasOwn(english, label))
      staticLabels.push(() => (node.data = tr(label)));
  }
  for (const node of root.querySelectorAll(
    "[aria-label],[title],[alt],[placeholder]",
  )) {
    for (const attr of ["aria-label", "title", "alt", "placeholder"]) {
      const label = node.getAttribute(attr);
      if (Object.hasOwn(english, label))
        staticLabels.push(() => node.setAttribute(attr, tr(label)));
    }
  }
}
function localizePage(language) {
  document.documentElement.lang = language;
  for (const apply of staticLabels) apply();
}
localizePage(localStorage.getItem("chat-language") || "zh-CN");

function projectLabel(name) {
  return ["默认工作区", "未关联项目", "项目不可用"].includes(name)
    ? tr(name)
    : name;
}
function quotaLabel(label) {
  return document.documentElement.lang === "en"
    ? label
        .replace(/每周$/, "Weekly")
        .replace(/5 小时$/, "5 hours")
        .replace(/ 分钟$/, " minutes")
        .replace(/使用额度$/, "Usage")
    : label;
}
