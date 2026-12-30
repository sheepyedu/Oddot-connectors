(() => {
  'use strict';

  // Exact alignment with macOS/Oddot/ExtraSources.swift TrustTier & CatalogCategory
  const OFFICIAL_IDS = new Set([
    'google-workspace', 'ms-teams', 'linear', 'slack', 'amap-maps', 'caiyun-weather',
    'mcdonalds', 'variflight', 'rollinggo-hotel', 'rail-12306', 'didi-ride', 'luckin-coffee',
    'kuaidi100', 'eastmoney', 'futu-cloud', 'qichacha', 'tianyancha', 'aqara-home',
    'hellobike-hitch', 'ctrip-wendao', 'qweather', 'zhihu-open', 'yuque', 'cubox',
    'neodb', 'dingtalk', 'wps365', 'flomo', 'tencent-meeting-mcp', 'feishu-workspace',
    'zhihu-mcp', 'baidu-maps', 'tencent-maps', 'fliggy', 'flight-master', 'weibo',
    'qq-music', 'douyin', 'ximalaya', 'baidu-netdisk', 'netease-music', 'smzdm',
    'huawei-health', 'tongcheng',
  ]);

  const LOCAL_OFFLINE_IDS = new Set([
    'cn-bills', 'cn-invoices', 'bilibili-shelf', 'xiaoyuzhou-podcast', 'social-snapshots',
    'rss-feeds', 'state-grid', 'ctrip-trips', 'taobao', 'jd-orders', 'pinduoduo', 'xianyu',
    'vipshop', 'meituan', 'eleme', 'dianping', 'dewu', 'freshippo', 'suning', 'sf-express',
    'cainiao', 'qunar', 'umetrip', 'dida-chuxing', 'air-china', 'china-southern', 'kuaishou',
    'keep-fitness',
  ]);

  const CATEGORY_MAP = {
    // 办公笔记
    'google-workspace': 'office', 'ms-teams': 'office', 'linear': 'office', 'slack': 'office',
    'yuque': 'office', 'cubox': 'office', 'dingtalk': 'office', 'wps365': 'office',
    'flomo': 'office', 'tencent-meeting-mcp': 'office', 'feishu-workspace': 'office',
    'baidu-netdisk': 'office', 'webdav-drives': 'office',
    // 地图出行
    'amap-maps': 'mapsTravel', 'caiyun-weather': 'mapsTravel', 'variflight': 'mapsTravel',
    'rollinggo-hotel': 'mapsTravel', 'rail-12306': 'mapsTravel', 'didi-ride': 'mapsTravel',
    'hellobike-hitch': 'mapsTravel', 'ctrip-wendao': 'mapsTravel', 'qweather': 'mapsTravel',
    'baidu-maps': 'mapsTravel', 'tencent-maps': 'mapsTravel', 'fliggy': 'mapsTravel',
    'flight-master': 'mapsTravel', 'rail-12306-trips': 'mapsTravel', 'ctrip-trips': 'mapsTravel',
    'qunar': 'mapsTravel', 'tongcheng': 'mapsTravel', 'umetrip': 'mapsTravel',
    'dida-chuxing': 'mapsTravel', 'air-china': 'mapsTravel', 'china-southern': 'mapsTravel',
    // 电商生活
    'mcdonalds': 'commerceLife', 'luckin-coffee': 'commerceLife', 'kuaidi100': 'commerceLife',
    'smzdm': 'commerceLife', 'taobao': 'commerceLife', 'jd-orders': 'commerceLife',
    'pinduoduo': 'commerceLife', 'xianyu': 'commerceLife', 'vipshop': 'commerceLife',
    'meituan': 'commerceLife', 'eleme': 'commerceLife', 'dianping': 'commerceLife',
    'dewu': 'commerceLife', 'freshippo': 'commerceLife', 'suning': 'commerceLife',
    'sf-express': 'commerceLife', 'cainiao': 'commerceLife',
    // 金融账单
    'cn-bills': 'financeBills', 'eastmoney': 'financeBills', 'futu-cloud': 'financeBills',
    'qichacha': 'financeBills', 'tianyancha': 'financeBills', 'ezbookkeeping': 'financeBills',
    'cn-invoices': 'financeBills', 'finance-local': 'financeBills', 'state-grid': 'financeBills',
    // 智能健康
    'aqara-home': 'smartHealth', 'home-assistant': 'smartHealth', 'health-phr': 'smartHealth',
    'huawei-health': 'smartHealth', 'keep-fitness': 'smartHealth',
  };

  const DEFAULT_REGISTRY_REPO = ['https:', '', 'github.com', 'sheepyedu', 'Oddot-connectors'].join('/');

  const MCP_REMOTE_FALLBACK_IDS = new Set([
    'amap-maps', 'baidu-maps', 'tencent-maps', 'mcdonalds', 'variflight', 'rollinggo-hotel',
    'didi-ride', 'luckin-coffee', 'eastmoney', 'futu-cloud', 'qichacha', 'tianyancha',
    'aqara-home', 'hellobike-hitch', 'ctrip-wendao', 'tencent-meeting-mcp', 'zhihu-mcp',
    'fliggy', 'flight-master', 'baidu-netdisk', 'smzdm', 'tongcheng', 'flomo',
  ]);

  const STDIO_FALLBACK_IDS = new Set([
    'home-assistant', 'ezbookkeeping', 'finance-local', 'xiaohongshu-community',
    'rail-12306-trips', 'toutiao',
  ]);

  const SCRIPT_FALLBACK_IDS = new Set([
    'webdav-drives', 'health-phr', 'wechat-export', 'douban-community',
    'qq-music-community', 'bilibili-community',
  ]);

  const TIER_META = {
    official: { label: '官方通道', labelEn: 'Official', badgeClass: 'badge-official', pillLabel: '官方通道', pillLabelEn: 'Official' },
    localOffline: { label: '纯本地离线', labelEn: 'Local Offline', badgeClass: 'badge-local', pillLabel: '纯本地离线', pillLabelEn: 'Local Offline' },
    community: { label: '社区第三方', labelEn: 'Community', badgeClass: 'badge-community', pillLabel: '社区扩展', pillLabelEn: 'Community' },
  };

  // Unified canonical 6 categories (aligned with oddot-connector-v2.schema.json)
  const CATEGORY_META = {
    office: { label: '办公笔记', labelEn: 'Office & Notes', keywords: '办公 协作 office work notes' },
    mapsTravel: { label: '地图出行', labelEn: 'Maps & Travel', keywords: '出行 交通 maps travel' },
    commerceLife: { label: '电商生活', labelEn: 'Commerce & Life', keywords: '电商 生活 购物 shopping life' },
    socialMedia: { label: '影音社交', labelEn: 'Social & Media', keywords: '影音 社交 内容 social media' },
    financeBills: { label: '金融账单', labelEn: 'Finance & Bills', keywords: '金融 财务 finance bills' },
    smartHealth: { label: '智能健康', labelEn: 'Smart & Health', keywords: '智能家居 健康 smart health' },
  };

  const RUNTIME_META = {
    'mcp-remote': { label: 'MCP', labelEn: 'MCP', fullLabel: '远程 MCP', fullLabelEn: 'Remote MCP', chipClass: 'chip-mcp', keywords: 'mcp remote sse streamable' },
    'mcp-stdio': { label: 'Stdio', labelEn: 'Stdio', fullLabel: '本机 Stdio MCP', fullLabelEn: 'Local Stdio MCP', chipClass: 'chip-stdio', keywords: 'stdio mcp local codex' },
    'declarative-http': { label: '声明式', labelEn: 'Declarative', fullLabel: '声明式 HTTP', fullLabelEn: 'Declarative HTTP', chipClass: 'chip-http', keywords: 'declarative rest http api oauth' },
    'local-file': { label: '本地离线', labelEn: 'Offline', fullLabel: '纯本地离线', fullLabelEn: 'Local Offline', chipClass: 'chip-local', keywords: 'local offline file csv json xml' },
    'script-bridge': { label: '脚本', labelEn: 'Script', fullLabel: '本机脚本桥接', fullLabelEn: 'Local Script Sync', chipClass: 'chip-script', keywords: 'script bridge cli sync_command' },
  };

  const FS_LABELS = {
    zh: {
      user_selected: '用户自选文件',
      'selected-files': '用户自选文件',
      downloads: '下载目录',
      documents: '文稿目录',
      desktop: '桌面',
      'import-dir': '导入目录',
      none: '无本地文件读取',
    },
    en: {
      user_selected: 'User-selected files',
      'selected-files': 'User-selected files',
      downloads: 'Downloads',
      documents: 'Documents',
      desktop: 'Desktop',
      'import-dir': 'Import folder',
      none: 'No local file access',
    },
  };

  const UI_STRINGS = {
    zh: {
      pageTitle: '奇异点 · 开源连接器开放平台',
      platformPill: '开源连接器开放平台',
      navCatalog: '浏览目录',
      navSubmit: '开发者投稿 (GitHub PR)',
      navValidator: '在线校验器',
      navDocs: '开发文档',
      navShare: '快速分享 ↗',
      catalogHeading: '开源连接器目录',
      refresh: '刷新目录',
      introValidator: '在线校验 Manifest v2',
      introPr: 'GitHub PR 投稿 ↗',
      introDesc: '点击任意卡片上的「在奇异点中一键安装 ⚡」即可通过 oddot:// 协议直达 Oddot 完成哈希与权限核验，或点「3 步极简接入」查看极简步骤；也可以离线下载 .oddotpkg 社区包或指南脚本包（ZIP），解压审阅全部明文文件后再手动导入（不含闭源二进制程序）。',
      securityNotice: '来自第三方的连接器。请核实来源、权限和读取范围，避免个人信息泄露。请勿在本站输入账号、令牌或聊天记录。',
      searchPlaceholder: '搜索连接器：淘宝、外卖、地图、12306、小红书、笔记、健康、账单、MCP、作者、ID…',
      clearSearch: '清除',
      allPill: '全部',
      runtimeLabel: '运行模式',
      emptyMsg: '没有找到匹配的连接器，试试更换关键词或重置筛选条件。',
      resetFilter: '重置筛选',
      unavailable: '目录暂时不可用，请稍后刷新。',
      installCta: '在奇异点中一键安装 ⚡',
      quickGuideBtn: '3 步极简接入',
      dlPkg: '下载 .oddotpkg ↓',
      dlKit: '下载指南脚本包 ↓',
      dlJson: '下载 JSON ↓',
      quickHtmlLink: '极简 HTML 指南 ↗',
      openPortal: '直达官方门户 ↗',
      openQuickHtml: '打开独立极简 HTML 指南 ↗',
      authorPrefix: '作者：',
      repoLink: '源码仓库 ↗',
      registryBtn: '前往 GitHub 社区注册表 ↗',
      closeBtn: '关闭 ✕',
      modalSuffix: ' · 3 步极简接入',
      netEmpty: '无外网域名（纯本地或随配置）',
      modeWrite: '含写操作（已要求逐次确认）',
      modeReadOnly: '默认纯只读',
      permSummary: (net, fs, mode) => `权限摘要：网络=${net} · 文件=${fs} · 模式=${mode}`,
      validatorTitle: 'Manifest v2 / Codex mcp.json 在线校验与预览器',
      validatorPrivacy: '纯浏览器本地执行 · 零数据上传',
      validatorDesc: '在发起 GitHub PR 前，直接粘贴你的 manifest.json（oddot.connector.v2）或 Codex / Claude mcp.json，即时校验 Schema、预览用户在奇异点中看到的权限卡片、检测密钥泄露 / SSRF / 写操作门控，并可将 mcp.json 一键转换为标准 Manifest v2 骨架。',
      sampleManifest: '载入 Manifest v2 示例',
      sampleMcp: '载入 Codex mcp.json 示例',
      sampleUnsafe: '载入风险样例（测试拦截）',
      validatorClear: '清空',
      validatorPlaceholder: '粘贴 oddot.connector.v2 manifest.json 或 {"mcpServers": {...}}，全部校验仅在当前浏览器内存中完成…',
      validateBtn: '立即本地校验与预览',
      copyConverted: '复制生成的 Manifest v2',
      submitPrTitle: '开发者投稿：通过 GitHub PR 发布正式 .oddotpkg 连接器',
      submitPrDesc: '想发布支持远程 MCP、本机 Stdio MCP、声明式适配器或明文脚本同步的完整连接器？通过开源社区注册表 sheepyedu/Oddot-connectors 提交 PR，CI 自动审计，合并后自动打包确定性 .oddotpkg、生成 Ed25519 签名并上线支持 SemVer 热更新的 index-v2.json 目录。',
      prStep1Title: '1. Fork 并创建目录',
      prStep1Desc: '在 connectors/<id>/ 中放置标准 manifest.json（schema_version: 2）、双语 README.md + README-en.md、双主题图标 assets/icon-{light,dark}.svg 与合成样本 samples/。',
      prStep2Title: '2. 本地零依赖审计',
      prStep2Desc: '运行 python3 scripts/ci_audit.py connectors/<id>，验证 Schema、process_exec、SSRF、密钥脱敏、点击数与严格 HTML 白名单安全。',
      prStep3Title: '3. 发起 Pull Request',
      prStep3Desc: '按 PR 模板说明权限理由；validate-pr.yml 会自动校验目录名、运行审计与干跑打包，并在评论区贴出结构化安全报告。',
      prStep4Title: '4. 合并即自动签名上线',
      prStep4Desc: '维护者审核合并后，publish-catalog.yml 自动产出 .oddotpkg、SHA256SUMS.txt 与 index-v2.json 并同步至线上目录。',
      docsTitle: '开发文档速览',
      doc1Title: '标准运行模式',
      doc1Desc: 'remote_mcp（远程 HTTPS MCP）、stdio_mcp（兼容 Codex mcp.json）、declarative（零代码 REST/RSS/本地离线/剪贴板）、sync_command（明文增量同步脚本）。',
      doc2Title: '确定性 .oddotpkg 与热更新',
      doc2Desc: '基于标准 ZIP 的比特级确定性打包格式，配合 index-v2.json 中的 SemVer version、minAppVersion、sha256 与结构化 permissions，Oddot 客户端可自动检测新版本并比对权限差异。',
      doc3Title: '极简 3 步体验与安全红线',
      doc3Desc: '每个连接器声明 estimated_clicks 与 quick_steps（可选严格白名单静态 guide.html，零脚本零外链）；stdio_mcp/sync_command 强制 process_exec: true，严禁闭源二进制、软链接与内网元数据 SSRF。',
      shareTitle: '快速分享本地快照模板',
      shareDesc: '发布可复用的本地 JSON 快照接入说明（v1 轻量模板）。用户在自己的设备上选择数据文件。仅提交下方三项公开文字，审核通过后可下载。',
      shareName: '名称',
      shareScope: '读取范围',
      shareGuide: '首次接入步骤',
      shareConsent: '我有权公开以上信息，已去除个人数据、密钥和链接。',
      shareSubmit: '提交审核',
    },
    en: {
      pageTitle: 'Oddot · Open Connector Platform',
      platformPill: 'Open Connector Platform',
      navCatalog: 'Catalog',
      navSubmit: 'Submit (GitHub PR)',
      navValidator: 'Validator',
      navDocs: 'Docs',
      navShare: 'Quick Share ↗',
      catalogHeading: 'Open Connector Catalog',
      refresh: 'Refresh',
      introValidator: 'Validate Manifest v2',
      introPr: 'Submit via GitHub PR ↗',
      introDesc: 'Click "Install in Oddot ⚡" on any card to open the oddot:// deep link for hash & permission verification in Oddot, or click "3-Step Guide". You can also download .oddotpkg bundles or ZIP helper kits offline and inspect every plaintext file before importing (zero closed binaries).',
      securityNotice: 'Connectors come from third-party contributors. Verify source, permissions, and scope before installing. Never enter passwords, API tokens, or private logs on this page.',
      searchPlaceholder: 'Search connectors: notes, maps, bills, MCP, SQLite, RSS, author, ID…',
      clearSearch: 'Clear',
      allPill: 'All',
      runtimeLabel: 'Runtime',
      emptyMsg: 'No matching connectors found. Try another keyword or reset filters.',
      resetFilter: 'Reset filters',
      unavailable: 'Catalog temporarily unavailable. Please refresh shortly.',
      installCta: 'Install in Oddot ⚡',
      quickGuideBtn: '3-Step Guide',
      dlPkg: 'Download .oddotpkg ↓',
      dlKit: 'Download Helper Kit ↓',
      dlJson: 'Download JSON ↓',
      quickHtmlLink: 'Quick HTML Guide ↗',
      openPortal: 'Open Official Portal ↗',
      openQuickHtml: 'Open Static HTML Guide ↗',
      authorPrefix: 'Author: ',
      repoLink: 'Source Repo ↗',
      registryBtn: 'Open GitHub Registry ↗',
      closeBtn: 'Close ✕',
      modalSuffix: ' · 3-Step Quick Connect',
      netEmpty: 'No external domains (local or user-configured)',
      modeWrite: 'Includes write tools (confirmation required)',
      modeReadOnly: 'Read-only by default',
      permSummary: (net, fs, mode) => `Permissions: Network=${net} · Files=${fs} · Mode=${mode}`,
      validatorTitle: 'Manifest v2 / Codex mcp.json Local Validator & Preview',
      validatorPrivacy: '100% Browser-Local · Zero Upload',
      validatorDesc: 'Before opening a GitHub PR, paste your manifest.json (oddot.connector.v2) or Codex / Claude mcp.json to validate the schema, preview Oddot permission cards, check for secret leaks / SSRF / write gates, and convert mcp.json to a canonical Manifest v2.',
      sampleManifest: 'Load Canonical Manifest v2',
      sampleMcp: 'Load Codex mcp.json',
      sampleUnsafe: 'Load Unsafe Sample (Test Block)',
      validatorClear: 'Clear',
      validatorPlaceholder: 'Paste oddot.connector.v2 manifest.json or {"mcpServers": {...}}. Validation runs entirely in browser memory…',
      validateBtn: 'Validate & Preview Locally',
      copyConverted: 'Copy Generated Manifest v2',
      submitPrTitle: 'Developers: Publish .oddotpkg Connectors via GitHub PR',
      submitPrDesc: 'Publish remote MCP, local Stdio MCP, declarative adapters, or plaintext sync scripts through sheepyedu/Oddot-connectors. CI audits automatically and publishes deterministic signed .oddotpkg packages to index-v2.json with SemVer hot-updates.',
      prStep1Title: '1. Fork & Create Directory',
      prStep1Desc: 'Add canonical manifest.json (schema_version: 2), README.md + README-en.md, assets/icon-{light,dark}.svg, and synthetic samples/ under connectors/<id>/.',
      prStep2Title: '2. Local Zero-Dep Audit',
      prStep2Desc: 'Run python3 scripts/ci_audit.py connectors/<id> to verify schema, process_exec, SSRF, PII redaction, click count, and strict HTML allowlist.',
      prStep3Title: '3. Open a Pull Request',
      prStep3Desc: 'Complete the PR permission checklist; validate-pr.yml verifies directory names, runs audit + dry-run pack, and posts a structured report.',
      prStep4Title: '4. Merge to Sign & Publish',
      prStep4Desc: 'Once merged, publish-catalog.yml builds deterministic .oddotpkg archives, SHA256SUMS.txt, and index-v2.json automatically.',
      docsTitle: 'Developer Quick Reference',
      doc1Title: 'Canonical Runtime Types',
      doc1Desc: 'remote_mcp (HTTPS MCP), stdio_mcp (Codex mcp.json compatible), declarative (REST/RSS/local_file/clipboard), and sync_command (auditable incremental sync scripts).',
      doc2Title: 'Deterministic .oddotpkg & Hot Updates',
      doc2Desc: 'Bit-for-bit reproducible ZIP bundles paired with SemVer version, minAppVersion, sha256, and structured permissions in index-v2.json for safe diff-checked updates.',
      doc3Title: '3-Step UX & Security Baseline',
      doc3Desc: 'Declare estimated_clicks & quick_steps (optional strict-allowlist static guide.html); stdio_mcp/sync_command require process_exec: true; zero binaries, symlinks, or metadata SSRF.',
      shareTitle: 'Quick Share Local Snapshot Template',
      shareDesc: 'Share a reusable v1 local JSON snapshot template. Users select files on their own Mac. Submit only public text below.',
      shareName: 'Name',
      shareScope: 'Scope',
      shareGuide: 'First-Time Setup Steps',
      shareConsent: 'I have rights to publish this text and removed all personal data, secrets, and links.',
      shareSubmit: 'Submit for Review',
    },
  };

  const EXTRA_KEYWORDS = {
    'taobao': '淘宝 天猫 reflow 购物 电商 订单',
    'jd-orders': '京东 jd 订单 保修 购物',
    'pinduoduo': '拼多多 pdd 拼单 订单 购物',
    'xianyu': '闲鱼 二手 挂单 交易',
    'vipshop': '唯品会 订单 购物',
    'meituan': '美团 外卖 团购 小票 美食 餐饮',
    'eleme': '饿了么 外卖 淘宝闪购 餐饮',
    'dianping': '大众点评 探店 美食 餐厅 门店 收藏',
    'dewu': '得物 潮品 球鞋 鉴别 订单',
    'freshippo': '盒马 生鲜 小票 买菜',
    'suning': '苏宁 家电 保修 订单',
    'mcdonalds': '麦当劳 汉堡 点餐 外卖 餐饮',
    'luckin-coffee': '瑞幸 咖啡 点单 自提',
    'smzdm': '什么值得买 海纳 比价 好价 优惠',
    'cn-bills': '微信账单 支付宝账单 订阅 记账 账单',
    'cn-invoices': '电子发票 数电 ofd 报销 发票',
    'ezbookkeeping': '记账 账本 账单 ledger',
    'state-grid': '国网 电费 电网 账单',
    'rail-12306': '高铁 火车票 余票 铁路 12306',
    'rail-12306-trips': '高铁 火车票 铁路行程 12306 邮件',
    'xiaohongshu-community': '小红书 xhs 种草 收藏 笔记',
    'bilibili-shelf': 'b站 bilibili 收藏夹 视频',
    'bilibili-community': 'b站 bilibili 观看清单 分p 视频',
    'flomo': 'flomo 浮墨 笔记 卡片笔记 memo',
    'yuque': '语雀 文档 知识库 笔记',
    'cubox': 'cubox 稍后读 书签 高亮 收藏 笔记',
    'feishu-workspace': '飞书 lark 日历 文档 任务 笔记',
    'dingtalk': '钉钉 待办 日程 文档 办公',
    'wps365': 'wps 文档 日程 办公',
    'tencent-meeting-mcp': '腾讯会议 会议 纪要 办公',
    'google-workspace': 'google gmail drive calendar 谷歌 邮箱 云盘 日历',
    'ms-teams': 'teams 微软 频道 聊天',
    'baidu-netdisk': '百度网盘 网盘 云盘 文件',
    'webdav-drives': '网盘 webdav openlist 夸克 云盘',
    'wechat-export': '微信 聊天记录 导出',
    'health-phr': 'apple health 苹果健康 体检 运动 健康',
    'huawei-health': '华为运动健康 步数 睡眠 健康',
    'keep-fitness': 'keep 跑步 健身 运动 gpx 健康',
    'aqara-home': '绿米 aqara 智能家居 设备',
    'home-assistant': 'home assistant ha 米家 涂鸦 美的 全屋智能',
    'amap-maps': '高德 地图 导航 路线',
    'baidu-maps': '百度 地图 导航 路线',
    'tencent-maps': '腾讯 地图 位置服务 导航',
    'qweather': '和风 天气 气象 预报',
    'caiyun-weather': '彩云 天气 气象 空气质量',
    'sf-express': '顺丰 快递 运单 物流',
    'cainiao': '菜鸟 驿站 取件码 快递 物流',
    'kuaidi100': '快递100 物流 查快递',
    'weibo': '微博 热搜 时间线',
    'douyin': '抖音 短视频 字幕',
    'kuaishou': '快手 短视频 分享',
    'douban-community': '豆瓣 书影音 电影 读书',
    'neodb': 'neodb 书影音 电影 读书 播客',
    'qq-music': 'qq音乐 音乐 歌单 听歌',
    'qq-music-community': 'qq音乐 音乐 歌单',
    'netease-music': '网易云音乐 音乐 歌单',
    'ximalaya': '喜马拉雅 播客 有声书',
    'xiaoyuzhou-podcast': '小宇宙 播客 笔记 单集',
    'zhihu-open': '知乎 问答 热榜',
    'zhihu-mcp': '知乎 收藏夹 问答 mcp',
    'toutiao': '今日头条 头条 新闻 热榜 收藏',
    'social-snapshots': '豆瓣 小红书 京东 evernote 有道 笔记 快照',
    'variflight': '飞常准 航班 机票 飞行',
    'flight-master': '航班管家 航班 机票 延误',
    'umetrip': '航旅纵横 航班 机票 日历 ics',
    'air-china': '国航 中国国航 航班 机票 行程单',
    'china-southern': '南航 南方航空 航班 机票 行程单',
    'ctrip-trips': '携程 行程 机票 酒店 确认单',
    'ctrip-wendao': '携程 问道 机票 酒店 攻略',
    'qunar': '去哪儿 机票 酒店 确认单',
    'tongcheng': '同程 商旅 行程 确认单',
    'fliggy': '飞猪 flyai 机票 酒店 比价',
    'rollinggo-hotel': 'rollinggo 酒店 房价',
    'didi-ride': '滴滴 打车 叫车 出行',
    'hellobike-hitch': '哈啰 顺风车 打车 出行',
    'dida-chuxing': '嘀嗒 顺风车 行程 出行',
    'eastmoney': '东方财富 妙想 股票 基金 研报',
    'futu-cloud': '富途 股票 行情 持仓',
    'finance-local': '行情 股票 财报 akshare financemcp',
    'qichacha': '企查查 企业 工商 司法 股权',
    'tianyancha': '天眼查 企业 工商 股权 尽调',
  };

  let currentLang = 'zh';
  let currentRegistryRepo = DEFAULT_REGISTRY_REPO;

  function ui() {
    return UI_STRINGS[currentLang] || UI_STRINGS.zh;
  }

  function safeHttpsUrl(raw) {
    if (typeof raw !== 'string' || !raw.trim()) return null;
    try {
      const u = new URL(raw.trim());
      if (u.protocol !== 'https:') return null;
      if (!u.hostname || u.username || u.password) return null;
      return u.href;
    } catch {
      return null;
    }
  }

  function formatFilesystemPerm(fsRaw, lang) {
    const dict = FS_LABELS[lang || currentLang] || FS_LABELS.zh;
    let items = [];
    if (Array.isArray(fsRaw)) {
      items = fsRaw;
    } else if (typeof fsRaw === 'string' && fsRaw.trim()) {
      items = fsRaw.split(',');
    }
    const labels = [];
    for (const raw of items) {
      const token = String(raw || '').trim();
      if (!token || token === 'none') continue;
      const base = token.includes(':') ? token.split(':')[1].trim() : token;
      const mapped = dict[base] || dict[token] || token;
      if (!labels.includes(mapped)) labels.push(mapped);
    }
    if (labels.length === 0) return dict.none;
    return labels.join(lang === 'en' ? ', ' : '、');
  }

  function inferRuntime(entry) {
    if (entry.runtime && RUNTIME_META[entry.runtime]) return entry.runtime;
    const id = String(entry.id || '');
    if (MCP_REMOTE_FALLBACK_IDS.has(id)) return 'mcp-remote';
    if (LOCAL_OFFLINE_IDS.has(id) || id.startsWith('community-')) return 'local-file';
    if (STDIO_FALLBACK_IDS.has(id)) return 'mcp-stdio';
    if (SCRIPT_FALLBACK_IDS.has(id)) return 'script-bridge';
    return 'declarative-http';
  }

  function defaultQuickSteps(runtime, hasPortal, lang) {
    if (lang === 'en') {
      if (runtime === 'local-file') {
        return [
          '1. Export a local records file (CSV / JSON / XML / ICS) from the source app',
          '2. Click "Install in Oddot" and pick or drop the local file',
          '3. Click "Sync Now" — parsed 100% locally with zero uploads',
        ];
      }
      if (runtime === 'mcp-remote') {
        return [
          hasPortal ? '1. Open the official portal below to create a read-only MCP token' : '1. Create a read-only MCP token in the service developer console',
          '2. Click "Install in Oddot" and paste the token into macOS Keychain',
          '3. Click "Sync Now" — any write action requires confirmation',
        ];
      }
      if (runtime === 'mcp-stdio' || runtime === 'script-bridge') {
        return [
          '1. Start the local read-only bridge or download the helper kit',
          '2. Click "Install in Oddot" and set the local path or port',
          '3. Click "Sync Now" — runs completely on your Mac',
        ];
      }
      return [
        hasPortal ? '1. Open the official portal to generate a read-only API token' : '1. Prepare a read-only access token in service settings',
        '2. Click "Install in Oddot" and store credentials in macOS Keychain',
        '3. Click "Sync Now" — revoke anytime in Settings',
      ];
    }
    if (runtime === 'local-file') {
      return [
        '① 在来源应用导出本地文件（CSV / JSON / XML / ICS）',
        '② 点击「在奇异点中一键安装」，选择或拖入本地文件',
        '③ 点击「立即同步」，数据纯本地解析不上传',
      ];
    }
    if (runtime === 'mcp-remote') {
      return [
        hasPortal ? '① 点击下方官方门户获取只读 MCP Token' : '① 在服务后台申请只读 MCP Token',
        '② 点击「在奇异点中一键安装」，粘贴 Token 完成绑定',
        '③ 点击「立即同步」，写操作需逐次确认',
      ];
    }
    if (runtime === 'mcp-stdio' || runtime === 'script-bridge') {
      return [
        '① 启动本机只读服务或下载指南脚本包准备数据',
        '② 点击「在奇异点中一键安装」，配置本机路径或端口',
        '③ 点击「立即同步」，全程在本机运行',
      ];
    }
    return [
      hasPortal ? '① 前往官方门户生成只读 API Token' : '① 在服务设置中准备只读访问令牌',
      '② 点击「在奇异点中一键安装」，填入凭据（仅存本机钥匙串）',
      '③ 点击「立即同步」，随时可一键撤销授权',
    ];
  }

  function formatClickBadge(clicks) {
    const n = Number(clicks);
    if (currentLang === 'en') {
      if (!Number.isFinite(n) || n <= 1) return '⚡ 1 click';
      if (n === 2) return '⚡ 1–2 clicks';
      if (n === 3) return '⚡ 2–3 clicks';
      return `⚡ <= ${Math.min(10, Math.round(n))} steps`;
    }
    if (!Number.isFinite(n) || n <= 1) return '⚡ 1 次点击';
    if (n === 2) return '⚡ 1–2 次点击';
    if (n === 3) return '⚡ 2–3 次点击';
    return `⚡ ${Math.min(10, Math.round(n))} 步内完成`;
  }

  function installDeepLinkFor(entry) {
    return 'oddot://connector/install?id=' + encodeURIComponent(entry.id) + '&market=oddot';
  }

  function classify(entry) {
    const id = String(entry.id || '');
    let tier = 'community';
    if (entry.trustTier && TIER_META[entry.trustTier]) {
      tier = entry.trustTier;
    } else if (OFFICIAL_IDS.has(id)) {
      tier = 'official';
    } else if (LOCAL_OFFLINE_IDS.has(id)) {
      tier = 'localOffline';
    }

    const rawCat = entry.category || CATEGORY_MAP[id] || 'socialMedia';
    const category = CATEGORY_META[rawCat] ? rawCat : 'office';
    const runtime = inferRuntime(entry);
    const tierInfo = TIER_META[tier];
    const catInfo = CATEGORY_META[category];
    const runtimeInfo = RUNTIME_META[runtime] || RUNTIME_META['declarative-http'];
    const portalUrl = safeHttpsUrl(entry.portalUrl);
    const repoUrl = safeHttpsUrl(entry.repoUrl);
    const estimatedClicks = Number.isInteger(entry.estimatedClicks)
      ? entry.estimatedClicks
      : (runtime === 'local-file' ? 1 : 2);
    const quickSteps = Array.isArray(entry.quickSteps) && entry.quickSteps.length > 0
      ? entry.quickSteps.slice(0, 5)
      : defaultQuickSteps(runtime, Boolean(portalUrl), 'zh');
    const quickStepsEn = Array.isArray(entry.quickStepsEn) && entry.quickStepsEn.length > 0
      ? entry.quickStepsEn.slice(0, 5)
      : defaultQuickSteps(runtime, Boolean(portalUrl), 'en');
    const isV2 = entry.format === 'oddot.connector.v2' || entry.hasOddotPkg === true;

    const searchBlob = [
      id,
      entry.name || '',
      entry.nameEn || '',
      entry.scope || '',
      entry.scopeEn || '',
      entry.author || '',
      entry.version || '',
      tierInfo.label,
      tierInfo.labelEn,
      tierInfo.pillLabel,
      catInfo.label,
      catInfo.labelEn,
      catInfo.keywords,
      runtime,
      runtimeInfo.label,
      runtimeInfo.labelEn,
      runtimeInfo.fullLabel,
      runtimeInfo.fullLabelEn,
      runtimeInfo.keywords,
      EXTRA_KEYWORDS[id] || '',
    ].join(' ').toLowerCase();

    return {
      entry,
      tier,
      category,
      runtime,
      tierInfo,
      catInfo,
      runtimeInfo,
      portalUrl,
      repoUrl,
      estimatedClicks,
      quickSteps,
      quickStepsEn,
      isV2,
      searchBlob,
    };
  }

  const listEl = document.querySelector('#list');
  const formEl = document.querySelector('#share');
  const refreshButton = document.querySelector('#refresh');
  const statusEl = document.querySelector('#status');
  const searchInput = document.querySelector('#search');
  const clearSearchBtn = document.querySelector('#clear-search');
  const allPills = Array.from(document.querySelectorAll('.pill'));
  const registryRepoSlot = document.querySelector('#registry-repo-slot');
  const quickDialog = document.querySelector('#quick-guide-dialog');
  const quickDialogTitle = document.querySelector('#quick-guide-title');
  const quickDialogBody = document.querySelector('#quick-guide-body');
  const quickDialogClose = document.querySelector('#quick-guide-close');
  const langToggleBtn = document.querySelector('#lang-toggle');

  let catalog = [];
  let activeTier = 'all';
  let activeCategory = 'all';
  let activeRuntime = 'all';
  let searchQuery = '';

  function setText(selector, text) {
    const el = document.querySelector(selector);
    if (el) el.textContent = text;
  }

  function applyLanguage() {
    const t = ui();
    document.documentElement.lang = currentLang === 'en' ? 'en' : 'zh-Hans';
    document.title = t.pageTitle;
    if (langToggleBtn) {
      langToggleBtn.setAttribute('aria-pressed', currentLang === 'en' ? 'true' : 'false');
    }

    setText('#platform-pill', t.platformPill);
    setText('#nav-catalog', t.navCatalog);
    setText('#nav-submit', t.navSubmit);
    setText('#nav-validator', t.navValidator);
    setText('#nav-docs', t.navDocs);
    setText('#nav-share', t.navShare);
    setText('#catalog-heading', t.catalogHeading);
    setText('#refresh', t.refresh);
    setText('#intro-validator-link', t.introValidator);
    setText('#intro-pr-link', t.introPr);
    setText('#intro-desc', t.introDesc);
    setText('#security-notice', t.securityNotice);
    setText('#clear-search', t.clearSearch);
    setText('#runtime-filter-label', t.runtimeLabel);
    if (searchInput) searchInput.placeholder = t.searchPlaceholder;

    setText('#validator-title', t.validatorTitle);
    setText('#validator-privacy-chip', t.validatorPrivacy);
    setText('#validator-desc', t.validatorDesc);
    setText('#sample-manifest', t.sampleManifest);
    setText('#sample-mcp', t.sampleMcp);
    setText('#sample-unsafe', t.sampleUnsafe);
    setText('#validator-clear', t.validatorClear);
    setText('#validate-btn', t.validateBtn);
    setText('#copy-converted-btn', t.copyConverted);
    if (validatorInput) validatorInput.placeholder = t.validatorPlaceholder;

    setText('#submit-pr-title', t.submitPrTitle);
    setText('#submit-pr-desc', t.submitPrDesc);
    setText('#pr-step-1-title', t.prStep1Title);
    setText('#pr-step-1-desc', t.prStep1Desc);
    setText('#pr-step-2-title', t.prStep2Title);
    setText('#pr-step-2-desc', t.prStep2Desc);
    setText('#pr-step-3-title', t.prStep3Title);
    setText('#pr-step-3-desc', t.prStep3Desc);
    setText('#pr-step-4-title', t.prStep4Title);
    setText('#pr-step-4-desc', t.prStep4Desc);

    setText('#docs-title', t.docsTitle);
    setText('#doc-card-1-title', t.doc1Title);
    setText('#doc-card-1-desc', t.doc1Desc);
    setText('#doc-card-2-title', t.doc2Title);
    setText('#doc-card-2-desc', t.doc2Desc);
    setText('#doc-card-3-title', t.doc3Title);
    setText('#doc-card-3-desc', t.doc3Desc);

    setText('#share-title', t.shareTitle);
    setText('#share-desc', t.shareDesc);
    setText('#share-lbl-name', t.shareName);
    setText('#share-lbl-scope', t.shareScope);
    setText('#share-lbl-guide', t.shareGuide);
    setText('#share-lbl-consent', t.shareConsent);
    setText('#share-submit-btn', t.shareSubmit);
    setText('#quick-guide-close', t.closeBtn);

    renderRegistryLink(currentRegistryRepo);
    updatePillCounts();
    render();
  }

  if (langToggleBtn) {
    langToggleBtn.addEventListener('click', () => {
      currentLang = currentLang === 'zh' ? 'en' : 'zh';
      applyLanguage();
    });
  }

  function openQuickGuide(item) {
    const t = ui();
    const isEn = currentLang === 'en';
    const { entry, tierInfo, runtimeInfo, estimatedClicks, quickSteps, quickStepsEn, portalUrl, isV2 } = item;
    const displayName = isEn ? (entry.nameEn || entry.name) : entry.name;
    const displayScope = isEn ? (entry.scopeEn || entry.scope || '') : (entry.scope || '');
    const stepsToShow = isEn ? (quickStepsEn && quickStepsEn.length ? quickStepsEn : quickSteps) : quickSteps;

    quickDialogTitle.textContent = displayName + t.modalSuffix;
    quickDialogBody.replaceChildren();

    const badges = document.createElement('div');
    badges.className = 'card-meta';

    const tBadge = document.createElement('span');
    tBadge.className = `badge ${tierInfo.badgeClass}`;
    tBadge.textContent = isEn ? tierInfo.labelEn : tierInfo.label;

    const rBadge = document.createElement('span');
    rBadge.className = `runtime-chip ${runtimeInfo.chipClass}`;
    rBadge.textContent = isEn ? runtimeInfo.fullLabelEn : runtimeInfo.fullLabel;

    const cBadge = document.createElement('span');
    cBadge.className = 'click-badge';
    cBadge.textContent = formatClickBadge(estimatedClicks);

    badges.append(tBadge, rBadge, cBadge);

    const scopeP = document.createElement('p');
    scopeP.className = 'quick-scope';
    scopeP.textContent = displayScope;

    const ol = document.createElement('ol');
    ol.className = 'quick-steps-list';
    for (const stepText of stepsToShow) {
      const li = document.createElement('li');
      li.textContent = stepText;
      ol.append(li);
    }

    const permBox = document.createElement('div');
    permBox.className = 'quick-perm-box';
    const perms = entry.permissions || {};
    const netArr = Array.isArray(perms.network_domains) ? perms.network_domains : perms.network;
    const netList = Array.isArray(netArr) && netArr.length > 0 ? netArr.join(', ') : t.netEmpty;
    const fsLocalized = formatFilesystemPerm(perms.filesystem, currentLang);
    const writesOn = Boolean(perms.write_tools !== undefined ? perms.write_tools : perms.writes);
    const writeMode = writesOn ? t.modeWrite : t.modeReadOnly;
    permBox.textContent = t.permSummary(netList, fsLocalized, writeMode);

    const actions = document.createElement('div');
    actions.className = 'quick-dialog-actions';

    const installBtn = document.createElement('a');
    installBtn.href = installDeepLinkFor(entry);
    installBtn.className = 'install-cta';
    installBtn.textContent = t.installCta;
    actions.append(installBtn);

    if (portalUrl) {
      const portalBtn = document.createElement('a');
      portalBtn.href = portalUrl;
      portalBtn.target = '_blank';
      portalBtn.rel = 'noopener noreferrer';
      portalBtn.className = 'action-link';
      portalBtn.textContent = t.openPortal;
      actions.append(portalBtn);
    }

    if (entry.hasQuickHtml) {
      const htmlBtn = document.createElement('a');
      htmlBtn.href = 'packages/' + encodeURIComponent(entry.id) + '.guide.html';
      htmlBtn.target = '_blank';
      htmlBtn.rel = 'noopener noreferrer';
      htmlBtn.className = 'action-link action-link-subtle';
      htmlBtn.textContent = t.openQuickHtml;
      actions.append(htmlBtn);
    }

    const dlBtn = document.createElement('a');
    if (isV2) {
      dlBtn.href = 'packages/' + encodeURIComponent(entry.id) + '.oddotpkg';
      dlBtn.textContent = t.dlPkg;
    } else if (entry.hasKit !== false) {
      dlBtn.href = 'packages/' + encodeURIComponent(entry.id) + '.zip';
      dlBtn.textContent = t.dlKit;
    } else {
      dlBtn.href = 'packages/' + encodeURIComponent(entry.id) + '.json';
      dlBtn.textContent = t.dlJson;
    }
    dlBtn.download = '';
    dlBtn.className = 'action-link action-link-subtle';
    actions.append(dlBtn);

    quickDialogBody.append(badges, scopeP, ol, permBox, actions);
    if (typeof quickDialog.showModal === 'function') {
      quickDialog.showModal();
    } else {
      quickDialog.setAttribute('open', 'open');
    }
  }

  quickDialogClose.addEventListener('click', () => {
    if (typeof quickDialog.close === 'function') quickDialog.close();
    else quickDialog.removeAttribute('open');
  });

  quickDialog.addEventListener('click', (e) => {
    if (e.target === quickDialog) {
      if (typeof quickDialog.close === 'function') quickDialog.close();
      else quickDialog.removeAttribute('open');
    }
  });

  function updatePillCounts() {
    const isEn = currentLang === 'en';
    const t = ui();
    const total = catalog.length;
    const tierCounts = { official: 0, localOffline: 0, community: 0 };
    const catCounts = { office: 0, mapsTravel: 0, commerceLife: 0, socialMedia: 0, financeBills: 0, smartHealth: 0 };
    const rtCounts = { 'mcp-remote': 0, 'mcp-stdio': 0, 'declarative-http': 0, 'local-file': 0, 'script-bridge': 0 };
    for (const item of catalog) {
      tierCounts[item.tier] = (tierCounts[item.tier] || 0) + 1;
      catCounts[item.category] = (catCounts[item.category] || 0) + 1;
      rtCounts[item.runtime] = (rtCounts[item.runtime] || 0) + 1;
    }
    for (const btn of allPills) {
      const ftype = btn.dataset.filterType;
      const val = btn.dataset.value;
      if (ftype === 'all') {
        btn.textContent = `${t.allPill} (${total})`;
      } else if (ftype === 'tier') {
        const lbl = isEn ? TIER_META[val].pillLabelEn : TIER_META[val].pillLabel;
        btn.textContent = `${lbl} (${tierCounts[val] || 0})`;
      } else if (ftype === 'category') {
        const lbl = isEn ? CATEGORY_META[val].labelEn : CATEGORY_META[val].label;
        btn.textContent = `${lbl} (${catCounts[val] || 0})`;
      } else if (ftype === 'runtime') {
        const lbl = isEn ? RUNTIME_META[val].labelEn : RUNTIME_META[val].label;
        btn.textContent = `${lbl} (${rtCounts[val] || 0})`;
      }
    }
  }

  function syncPillStates() {
    for (const btn of allPills) {
      const ftype = btn.dataset.filterType;
      const val = btn.dataset.value;
      let on = false;
      if (ftype === 'all') on = activeTier === 'all' && activeCategory === 'all' && activeRuntime === 'all';
      else if (ftype === 'tier') on = activeTier === val;
      else if (ftype === 'category') on = activeCategory === val;
      else if (ftype === 'runtime') on = activeRuntime === val;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    }
  }

  function render() {
    const t = ui();
    const isEn = currentLang === 'en';
    syncPillStates();
    const terms = searchQuery.trim().toLowerCase().split(/\s+/).filter(Boolean);
    clearSearchBtn.hidden = searchQuery.length === 0;

    const filtered = catalog.filter((item) => {
      if (activeTier !== 'all' && item.tier !== activeTier) return false;
      if (activeCategory !== 'all' && item.category !== activeCategory) return false;
      if (activeRuntime !== 'all' && item.runtime !== activeRuntime) return false;
      for (const term of terms) {
        if (!item.searchBlob.includes(term)) return false;
      }
      return true;
    });

    if (catalog.length > 0) {
      const v2Count = catalog.filter((i) => i.isV2).length;
      if (isEn) {
        const v2Suffix = v2Count > 0 ? ` (${v2Count} v2 packages)` : '';
        statusEl.textContent = filtered.length === catalog.length
          ? `${catalog.length} connectors${v2Suffix}`
          : `Showing ${filtered.length} / ${catalog.length} connectors${v2Suffix}`;
      } else {
        const v2Suffix = v2Count > 0 ? `（含 ${v2Count} 个社区 v2 包）` : '';
        statusEl.textContent = filtered.length === catalog.length
          ? `共 ${catalog.length} 个连接器${v2Suffix}`
          : `显示 ${filtered.length} / ${catalog.length} 个连接器${v2Suffix}`;
      }
    }

    listEl.replaceChildren();
    if (filtered.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      const msg = document.createElement('p');
      msg.textContent = t.emptyMsg;
      const resetBtn = document.createElement('button');
      resetBtn.type = 'button';
      resetBtn.textContent = t.resetFilter;
      resetBtn.onclick = () => {
        activeTier = 'all';
        activeCategory = 'all';
        activeRuntime = 'all';
        searchQuery = '';
        searchInput.value = '';
        render();
      };
      empty.append(msg, resetBtn);
      listEl.append(empty);
      return;
    }

    const frag = document.createDocumentFragment();
    for (const item of filtered) {
      const { entry, tierInfo, catInfo, runtimeInfo, estimatedClicks, repoUrl, isV2 } = item;
      const card = document.createElement('article');
      if (isV2) card.className = 'card-v2';

      const meta = document.createElement('div');
      meta.className = 'card-meta';

      const tierBadge = document.createElement('span');
      tierBadge.className = `badge ${tierInfo.badgeClass}`;
      tierBadge.textContent = isEn ? tierInfo.labelEn : tierInfo.label;

      const rtChip = document.createElement('span');
      rtChip.className = `runtime-chip ${runtimeInfo.chipClass}`;
      rtChip.textContent = isEn ? runtimeInfo.labelEn : runtimeInfo.label;
      rtChip.title = isEn ? runtimeInfo.fullLabelEn : runtimeInfo.fullLabel;

      const clickBadge = document.createElement('span');
      clickBadge.className = 'click-badge';
      clickBadge.textContent = formatClickBadge(estimatedClicks);

      const catTag = document.createElement('span');
      catTag.className = 'cat-tag';
      catTag.textContent = isEn ? catInfo.labelEn : catInfo.label;

      const idTag = document.createElement('span');
      idTag.className = 'card-id';
      idTag.textContent = isV2 && entry.version ? `${entry.id} · v${entry.version}` : entry.id;

      meta.append(tierBadge, rtChip, clickBadge, catTag, idTag);

      const title = document.createElement('h2');
      title.textContent = isEn ? (entry.nameEn || entry.name) : entry.name;

      const scope = document.createElement('p');
      scope.textContent = isEn ? (entry.scopeEn || entry.scope) : entry.scope;

      card.append(meta, title, scope);

      if (isV2) {
        const subMeta = document.createElement('div');
        subMeta.className = 'card-v2-meta';
        const authorSpan = document.createElement('span');
        authorSpan.textContent = t.authorPrefix + (entry.author || 'Community');
        subMeta.append(authorSpan);
        if (entry.license) {
          const licSpan = document.createElement('span');
          licSpan.textContent = entry.license;
          subMeta.append(licSpan);
        }
        if (repoUrl) {
          const repoLink = document.createElement('a');
          repoLink.href = repoUrl;
          repoLink.target = '_blank';
          repoLink.rel = 'noopener noreferrer';
          repoLink.textContent = t.repoLink;
          subMeta.append(repoLink);
        }
        card.append(subMeta);
      }

      const primaryRow = document.createElement('div');
      primaryRow.className = 'card-primary-actions';

      const installLink = document.createElement('a');
      installLink.href = installDeepLinkFor(entry);
      installLink.className = 'install-cta';
      installLink.textContent = t.installCta;

      const guideBtn = document.createElement('button');
      guideBtn.type = 'button';
      guideBtn.className = 'quick-guide-btn';
      guideBtn.textContent = t.quickGuideBtn;
      guideBtn.addEventListener('click', () => openQuickGuide(item));

      primaryRow.append(installLink, guideBtn);

      const links = document.createElement('div');
      links.className = 'card-links';
      if (isV2) {
        const pkgLink = document.createElement('a');
        pkgLink.href = 'packages/' + encodeURIComponent(entry.id) + '.oddotpkg';
        pkgLink.textContent = t.dlPkg;
        pkgLink.download = '';
        links.append(pkgLink);

        if (entry.hasQuickHtml) {
          const gLink = document.createElement('a');
          gLink.href = 'packages/' + encodeURIComponent(entry.id) + '.guide.html';
          gLink.target = '_blank';
          gLink.rel = 'noopener noreferrer';
          gLink.className = 'secondary-link';
          gLink.textContent = t.quickHtmlLink;
          links.append(gLink);
        }
      } else {
        for (const [ext, caption, cls] of [
          ['zip', t.dlKit, ''],
          ['json', t.dlJson, 'secondary-link'],
        ]) {
          if (ext === 'zip' && entry.hasKit === false) continue;
          const link = document.createElement('a');
          link.href = 'packages/' + encodeURIComponent(entry.id) + '.' + ext;
          link.textContent = caption;
          if (cls) link.className = cls;
          link.download = '';
          links.append(link);
        }
      }

      card.append(primaryRow, links);
      frag.append(card);
    }
    listEl.append(frag);
  }

  for (const btn of allPills) {
    btn.addEventListener('click', () => {
      const ftype = btn.dataset.filterType;
      const val = btn.dataset.value;
      if (ftype === 'all') {
        activeTier = 'all';
        activeCategory = 'all';
        activeRuntime = 'all';
      } else if (ftype === 'tier') {
        activeTier = activeTier === val ? 'all' : val;
      } else if (ftype === 'category') {
        activeCategory = activeCategory === val ? 'all' : val;
      } else if (ftype === 'runtime') {
        activeRuntime = activeRuntime === val ? 'all' : val;
      }
      render();
    });
  }

  searchInput.addEventListener('input', () => {
    searchQuery = searchInput.value;
    render();
  });

  clearSearchBtn.addEventListener('click', () => {
    searchQuery = '';
    searchInput.value = '';
    searchInput.focus();
    render();
  });

  function renderRegistryLink(repoRaw) {
    registryRepoSlot.replaceChildren();
    const safeRepo = safeHttpsUrl(repoRaw) || DEFAULT_REGISTRY_REPO;
    const link = document.createElement('a');
    link.href = safeRepo;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.className = 'action-link';
    link.textContent = ui().registryBtn;
    registryRepoSlot.append(link);
  }
  renderRegistryLink(DEFAULT_REGISTRY_REPO);

  async function refresh() {
    let payload = null;
    try {
      const resV2 = await fetch('index-v2.json', { cache: 'no-store' });
      if (resV2.ok) payload = await resV2.json();
    } catch {
      payload = null;
    }

    if (!payload) {
      const resV1 = await fetch('index.json', { cache: 'no-store' });
      if (!resV1.ok) throw new Error('HTTP ' + resV1.status);
      payload = await resV1.json();
    }

    let entries = [];
    if (Array.isArray(payload)) {
      entries = payload;
    } else if (payload && Array.isArray(payload.connectors)) {
      entries = payload.connectors;
      if (payload.registryRepo) currentRegistryRepo = payload.registryRepo;
      renderRegistryLink(currentRegistryRepo);
    }
    catalog = entries.map(classify);
    updatePillCounts();
    render();
  }

  refreshButton.onclick = async () => {
    refreshButton.disabled = true;
    try {
      await refresh();
    } catch {
      statusEl.textContent = '';
      listEl.textContent = ui().unavailable;
    } finally {
      refreshButton.disabled = false;
    }
  };
  refreshButton.click();

  // ---------------------------------------------------------------------------
  // Client-side Zero-Upload Validator for Manifest v2 & Codex mcp.json
  // ---------------------------------------------------------------------------

  const validatorInput = document.querySelector('#validator-input');
  const validateBtn = document.querySelector('#validate-btn');
  const validatorResult = document.querySelector('#validator-result');
  const copyConvertedBtn = document.querySelector('#copy-converted-btn');
  const copyStatusEl = document.querySelector('#validator-copy-status');
  const sampleManifestBtn = document.querySelector('#sample-manifest');
  const sampleMcpBtn = document.querySelector('#sample-mcp');
  const sampleUnsafeBtn = document.querySelector('#sample-unsafe');
  const validatorClearBtn = document.querySelector('#validator-clear');

  let lastConvertedJson = '';

  const SECRET_CHECKS = [
    ['私钥内容', /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/],
    ['API sk- 密钥', /\bsk-[A-Za-z0-9_-]{16,}/],
    ['GitHub Token', /\bgh[pousr]_[A-Za-z0-9]{20,}/],
    ['Slack Token', /\bxox[baprs]-[A-Za-z0-9-]{12,}/],
    ['Linear API Key', /\blin_api_[A-Za-z0-9]{16,}/],
    ['Google OAuth Token', /\bya29\.[A-Za-z0-9._-]{16,}/],
    ['Notion Token', /\bntn_[A-Za-z0-9]{16,}/],
    ['AWS Key ID', /\bAKIA[0-9A-Z]{16}\b/],
    ['硬编码 Bearer 令牌', /\bAuthorization\s*:\s*Bearer\s+(?!\$\{|<|YOUR_|EXAMPLE|DEMO|TEST)[A-Za-z0-9._-]{16,}/i],
    ['明文密钥赋值', /\b(?:password|passwd|api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret)\s*[:=]\s*["']?(?!\$\{|<|YOUR_|EXAMPLE|DEMO|TEST|REDACTED|\*+|false|true|null)[A-Za-z0-9._/+=-]{14,}/i],
    ['本机个人路径', /\/(?:Users|home)\/[A-Za-z0-9._-]+\//],
    ['未脱敏 11 位手机号', /(?<![0-9*])1[3-9]\d{9}(?![0-9*])/],
  ];

  const UNCONDITIONALLY_FORBIDDEN_HOSTS = new Set([
    '169.254.169.254',
    '100.100.100.200',
    '0.0.0.0',
    'fd00:ec2::254',
    'metadata.google.internal',
    'metadata.goog',
    'metadata.azure.com',
    'metadata.azure.internal',
    'metadata.tencentyun.com',
    'metadata.aliyun.com',
    'metadata',
    'instance-data',
    'instance-data.ec2.internal',
  ]);

  const METADATA_TEXT_NEEDLES = [
    '169.254.169.254',
    '100.100.100.200',
    'metadata.google.internal',
    'metadata.goog',
    'metadata.azure.com',
    'metadata.azure.internal',
    'metadata.tencentyun.com',
    'metadata.aliyun.com',
    'instance-data.ec2.internal',
    'fd00:ec2::254',
  ];

  const WRITE_VERBS = [
    'create_', 'update_', 'delete_', 'remove_', 'send_', 'post_',
    'put_', 'patch_', 'order_', 'pay_', 'transfer_', 'upload_', 'share_',
  ];

  const ALLOWED_STDIO_CMDS = new Set(['uvx', 'uv', 'npx', 'node', 'python3', 'python', 'deno', 'bun']);
  const DNS_LABEL_RE = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
  const DNS_DOMAIN_RE = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/;
  const OBFUSCATED_IP_RE = /^(?:0x[0-9a-f]+|0[0-7]+|\d+)(?:\.(?:0x[0-9a-f]+|0[0-7]+|\d+))*$/i;

  function parseIPv4Octets(host) {
    const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
    if (!m) return null;
    const nums = [Number(m[1]), Number(m[2]), Number(m[3]), Number(m[4])];
    if (nums.some((n) => n < 0 || n > 255)) return null;
    return nums;
  }

  function classifyIPv4(octets) {
    const [a, b] = octets;
    // Unconditionally forbidden: 169.254.0.0/16, 100.64.0.0/10 (CGNAT), 0.0.0.0/8, 224.0.0.0/4+
    if (a === 169 && b === 254) return 'forbidden';
    if (a === 100 && b >= 64 && b <= 127) return 'forbidden';
    if (a === 0 || a >= 224) return 'forbidden';
    // Local/LAN: 127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16
    if (a === 127 || a === 10) return 'local';
    if (a === 172 && b >= 16 && b <= 31) return 'local';
    if (a === 192 && b === 168) return 'local';
    return 'public';
  }

  function expandIPv6Groups(raw) {
    let s = raw.toLowerCase();
    if (s.startsWith('[') && s.endsWith(']')) s = s.slice(1, -1);
    if (!s.includes(':')) return null;

    // Handle embedded dotted IPv4 (e.g. ::ffff:169.254.169.254)
    const lastColon = s.lastIndexOf(':');
    const tail = s.slice(lastColon + 1);
    if (tail.includes('.')) {
      const oct = parseIPv4Octets(tail);
      if (!oct) return null;
      const hi = ((oct[0] << 8) | oct[1]).toString(16);
      const lo = ((oct[2] << 8) | oct[3]).toString(16);
      s = s.slice(0, lastColon + 1) + hi + ':' + lo;
    }

    const halves = s.split('::');
    if (halves.length > 2) return null;
    const left = halves[0] ? halves[0].split(':') : [];
    const right = halves.length === 2 && halves[1] ? halves[1].split(':') : [];
    const missing = halves.length === 2 ? 8 - (left.length + right.length) : 0;
    if (missing < 0 || (halves.length === 1 && left.length !== 8)) return null;
    const full = [...left, ...Array(missing).fill('0'), ...right];
    if (full.length !== 8) return null;
    const groups = [];
    for (const part of full) {
      if (!/^[0-9a-f]{1,4}$/.test(part)) return null;
      groups.push(parseInt(part, 16));
    }
    return groups;
  }

  function classifyIPv6(groups) {
    // IPv4-mapped ::ffff:a.b.c.d
    if (
      groups[0] === 0 && groups[1] === 0 && groups[2] === 0 &&
      groups[3] === 0 && groups[4] === 0 && groups[5] === 0xffff
    ) {
      return classifyIPv4([
        (groups[6] >> 8) & 0xff, groups[6] & 0xff,
        (groups[7] >> 8) & 0xff, groups[7] & 0xff,
      ]);
    }
    // Unspecified ::
    if (groups.every((g) => g === 0)) return 'forbidden';
    // Loopback ::1
    if (groups.slice(0, 7).every((g) => g === 0) && groups[7] === 1) return 'local';
    // AWS IPv6 IMDS fd00:ec2::254
    if (
      groups[0] === 0xfd00 && groups[1] === 0x0ec2 &&
      groups[2] === 0 && groups[3] === 0 && groups[4] === 0 &&
      groups[5] === 0 && groups[6] === 0 && groups[7] === 0x0254
    ) {
      return 'forbidden';
    }
    // Link-local fe80::/10
    if ((groups[0] & 0xffc0) === 0xfe80) return 'forbidden';
    // Multicast ff00::/8
    if ((groups[0] & 0xff00) === 0xff00) return 'forbidden';
    // Unique local fc00::/7
    if ((groups[0] & 0xfe00) === 0xfc00) return 'local';
    return 'public';
  }

  function classifyHost(rawHost, allowWildcard) {
    let h = String(rawHost || '').trim().toLowerCase();
    if (h.startsWith('[') && h.endsWith(']')) h = h.slice(1, -1);
    h = h.replace(/\.+$/, '');
    if (!h || h.includes('/') || h.includes('://') || /[\s%]/.test(h)) {
      return { kind: 'invalid', reason: `非法主机名：${rawHost}` };
    }
    if (h.startsWith('*.')) {
      if (!allowWildcard) return { kind: 'invalid', reason: `此处不允许通配符主机：${rawHost}` };
      const rest = h.slice(2);
      if (!rest || rest.includes('*')) return { kind: 'invalid', reason: `非法通配符主机：${rawHost}` };
      if (UNCONDITIONALLY_FORBIDDEN_HOSTS.has(rest) || rest === 'internal' || rest.endsWith('.internal')) {
        return { kind: 'forbidden', reason: `禁止访问云元数据或 .internal 主机：${rawHost}` };
      }
      if (parseIPv4Octets(rest) || expandIPv6Groups(rest)) {
        return { kind: 'invalid', reason: `禁止对 IP 使用通配符：${rawHost}` };
      }
      if (rest === 'local' || rest.endsWith('.local')) {
        if (rest !== 'local' && !DNS_DOMAIN_RE.test(rest)) {
          return { kind: 'invalid', reason: `非法本地域名通配符：${rawHost}` };
        }
        return { kind: 'local', reason: null };
      }
      if (!rest.includes('.') || !DNS_DOMAIN_RE.test(rest)) {
        return { kind: 'invalid', reason: `通配符范围过宽（须至少含两级域名，如 *.example.com）：${rawHost}` };
      }
      return { kind: 'public', reason: null };
    }
    if (h.includes('*')) return { kind: 'invalid', reason: `非法通配符主机：${rawHost}` };
    if (UNCONDITIONALLY_FORBIDDEN_HOSTS.has(h) || h === 'internal' || h.endsWith('.internal')) {
      return { kind: 'forbidden', reason: `禁止访问云元数据或 .internal 主机：${rawHost}` };
    }
    const ipv4 = parseIPv4Octets(h);
    if (ipv4) {
      const k = classifyIPv4(ipv4);
      return { kind: k, reason: k === 'forbidden' ? `禁止访问链路本地/CGNAT/保留 IP：${rawHost}` : null };
    }
    const ipv6 = expandIPv6Groups(h);
    if (ipv6) {
      const k = classifyIPv6(ipv6);
      return { kind: k, reason: k === 'forbidden' ? `禁止访问云元数据/链路本地/保留 IPv6：${rawHost}` : null };
    }
    if (OBFUSCATED_IP_RE.test(h)) {
      return { kind: 'forbidden', reason: `禁止混淆数字/十六进制 IP：${rawHost}` };
    }
    if (h === 'localhost' || h.endsWith('.localhost') || h.endsWith('.local')) {
      if (h !== 'localhost' && !DNS_DOMAIN_RE.test(h)) {
        return { kind: 'invalid', reason: `非法本地域名：${rawHost}` };
      }
      return { kind: 'local', reason: null };
    }
    if (!DNS_DOMAIN_RE.test(h)) {
      return { kind: 'invalid', reason: `域名格式非法：${rawHost}` };
    }
    return { kind: 'public', reason: null };
  }

  function domainMatchesAllowed(host, allowedDomains) {
    let h = String(host || '').trim().toLowerCase().replace(/\.+$/, '');
    if (h.startsWith('[') && h.endsWith(']')) h = h.slice(1, -1);
    for (const rawPat of allowedDomains) {
      let p = String(rawPat || '').trim().toLowerCase().replace(/\.+$/, '');
      if (p.startsWith('[') && p.endsWith(']')) p = p.slice(1, -1);
      if (p === h) return true;
      if (p.startsWith('*.') && p.length > 2) {
        const suffix = p.slice(1); // ".example.com"
        if (h.endsWith(suffix) && h.length > suffix.length) {
          const prefix = h.slice(0, -suffix.length);
          if (!prefix.includes('.') && DNS_LABEL_RE.test(prefix)) return true;
        }
      }
    }
    return false;
  }

  function scanSecrets(rawText) {
    const hits = [];
    for (const [label, re] of SECRET_CHECKS) {
      if (re.test(rawText)) hits.push(`疑似敏感信息泄露：${label}`);
    }
    const lower = rawText.toLowerCase();
    for (const mh of METADATA_TEXT_NEEDLES) {
      if (lower.includes(mh)) hits.push(`检测到禁止访问的云元数据地址：${mh}`);
    }
    return hits;
  }

  function validateUrlField(rawUrl, allowLocal, allowedDomains, label) {
    const errs = [];
    const trimmed = String(rawUrl || '').trim();
    if (!trimmed) return [`${label}：URL 不能为空`];
    if (trimmed.startsWith('${config.')) {
      if (trimmed.split('/', 1)[0].includes('@')) {
        errs.push(`${label}：禁止在配置占位符 URL 中嵌入账号密码`);
      }
      if ((!allowedDomains || allowedDomains.size === 0) && !allowLocal) {
        errs.push(`${label}：使用 \${config.*} URL 时必须声明非空 permissions.network_domains 或 local_network: true`);
      }
      return errs;
    }
    try {
      const u = new URL(trimmed);
      if (u.username || u.password) errs.push(`${label}：禁止在 URL 中嵌入账号密码`);
      const cls = classifyHost(u.hostname, false);
      if (cls.kind === 'forbidden' || cls.kind === 'invalid') {
        errs.push(`${label}：${cls.reason}`);
        return errs;
      }
      if (cls.kind === 'local') {
        if (!allowLocal) {
          errs.push(`${label}：访问本机/局域网地址需显式声明 permissions.local_network=true`);
        }
        if (u.protocol !== 'http:' && u.protocol !== 'https:') {
          errs.push(`${label}：仅支持 HTTP/HTTPS 协议`);
        }
        return errs;
      }
      if (u.protocol !== 'https:') {
        errs.push(`${label}：远程端点必须使用 HTTPS 协议`);
      }
      if (allowedDomains && !domainMatchesAllowed(u.hostname, allowedDomains)) {
        errs.push(`${label}：主机 ${u.hostname} 未匹配 permissions.network_domains`);
      }
    } catch {
      errs.push(`${label}：URL 格式非法`);
    }
    return errs;
  }

  function normalizeRuntimeName(raw, kind) {
    const k = String(raw || '').trim().toLowerCase();
    if (k === 'remote_mcp' || k === 'mcp-remote' || k === 'remote-mcp') return 'mcp-remote';
    if (k === 'stdio_mcp' || k === 'mcp-stdio' || k === 'stdio-mcp') return 'mcp-stdio';
    if (k === 'sync_command' || k === 'script-bridge') return 'script-bridge';
    if (k === 'local_file' || k === 'local-file') return 'local-file';
    if (k === 'declarative' || k === 'declarative-http') {
      const dk = String(kind || '').trim().toLowerCase();
      return (dk === 'local_file' || dk === 'clipboard') ? 'local-file' : 'declarative-http';
    }
    return '';
  }

  function formatQuickStepsList(rawSteps) {
    if (!Array.isArray(rawSteps)) return [];
    const out = [];
    for (const s of rawSteps) {
      if (typeof s === 'string' && s.trim()) {
        out.push(s.trim());
      } else if (s && typeof s === 'object') {
        const title = String(s.title_zh || s.title || s.title_en || '').trim();
        const detail = String(s.detail_zh || s.detail || s.detail_en || '').trim();
        if (title && detail) out.push(`${title}：${detail}`);
        else if (title || detail) out.push(title || detail);
      }
    }
    return out;
  }

  function convertMcpJsonToManifest(obj) {
    const servers = obj.mcpServers || {};
    const names = Object.keys(servers);
    const firstKey = names[0] || 'example-mcp';
    const srv = servers[firstKey] || {};
    const cleanId = firstKey.toLowerCase().replace(/[^a-z0-9-]+/g, '-').replace(/^-+|-+$/g, '') || 'custom-mcp';
    const finalId = cleanId.length >= 2 && /^[a-z]/.test(cleanId) ? cleanId.slice(0, 48) : ('mcp-' + cleanId).slice(0, 48);
    const isRemote = typeof srv.url === 'string' && srv.url.trim().length > 0;
    const netDomains = [];
    let isLocal = false;
    if (isRemote) {
      try {
        const host = new URL(srv.url).hostname;
        const cls = classifyHost(host, false);
        if (cls.kind === 'local') isLocal = true;
        else if (cls.kind === 'public') netDomains.push(host.toLowerCase());
      } catch {
        // ignored
      }
    }
    const envKeys = srv.env && typeof srv.env === 'object' ? Object.keys(srv.env) : [];
    const safeEnv = {};
    const userConfig = [];
    for (const k of envKeys) {
      const ckey = k.toLowerCase().replace(/[^a-z0-9_-]+/g, '_').replace(/^[^a-z]+/, 'key_') || 'api_token';
      safeEnv[k] = '${secret.' + ckey + '}';
      userConfig.push({
        key: ckey,
        type: 'secret',
        label_zh: k,
        label_en: k,
        required: true,
        smart_paste: true,
      });
    }

    return {
      format: 'oddot.connector.v2',
      schema_version: 2,
      id: finalId,
      version: '1.0.0',
      name: firstKey + ' 连接器',
      name_en: firstKey + ' Connector',
      scope: '通过 MCP 只读检索授权数据',
      scope_en: 'Read-only authorized lookup via MCP',
      author: { name: 'your-github-handle', github: 'your-github-handle' },
      license: 'MIT',
      category: 'office',
      declared_tier: 'community',
      estimated_clicks: 2,
      hot_update: { channel: 'catalog', min_app_version: '0.11.0' },
      icons: {
        light: 'assets/icon-light.svg',
        dark: 'assets/icon-dark.svg',
        symbol: 'puzzlepiece.extension',
        accent_hex: '#1F4E79',
      },
      guides: {
        human_zh: 'README.md',
        human_en: 'README-en.md',
        quick_html_zh: 'guide.html',
        quick_html_en: 'guide-en.html',
      },
      quick_steps: [
        {
          title_zh: '准备只读令牌或本机环境',
          title_en: 'Prepare Read-Only Token or Local Runtime',
          detail_zh: '在服务后台申请最小只读权限凭据，或确认本机命令行可用。',
          detail_en: 'Create a minimal read-only credential or verify the local CLI is available.',
        },
        {
          title_zh: '一键安装并连接',
          title_en: 'One-Click Install & Connect',
          detail_zh: '在奇异点核对权限卡片并填入凭据（仅存于 macOS 钥匙串），点击同步完成。',
          detail_en: 'Review permissions in Oddot, paste credentials into Keychain, and sync.',
        },
      ],
      runtime: isRemote
        ? { type: 'remote_mcp', transport: 'streamable-http', url: srv.url, auth: { type: 'bearer' }, disable_sampling: true }
        : { type: 'stdio_mcp', command: srv.command || 'uvx', args: Array.isArray(srv.args) ? srv.args : [], env: safeEnv },
      user_config: userConfig,
      permissions: {
        network_domains: netDomains,
        local_network: isLocal,
        filesystem: [],
        clipboard: false,
        macos_tcc: [],
        process_exec: !isRemote,
        write_tools: false,
        redaction: ['secrets'],
      },
    };
  }

  function runLocalValidation() {
    const raw = validatorInput.value.trim();
    copyConvertedBtn.hidden = true;
    copyStatusEl.textContent = '';
    lastConvertedJson = '';

    if (!raw) {
      validatorResult.hidden = true;
      validatorResult.replaceChildren();
      return;
    }

    const errors = [];
    const warnings = [];
    let parsed = null;
    try {
      parsed = JSON.parse(raw);
    } catch (err) {
      errors.push('JSON 解析失败：' + err.message);
    }

    const secretHits = scanSecrets(raw);
    errors.push(...secretHits);

    let modeLabel = '未知 JSON';
    let preview = null;

    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      if (parsed.mcpServers && typeof parsed.mcpServers === 'object') {
        modeLabel = 'Codex / Claude mcp.json';
        const servers = parsed.mcpServers;
        const names = Object.keys(servers);
        if (names.length === 0) {
          errors.push('mcpServers 为空，请至少定义一个服务器条目');
        }
        const previewDomains = [];
        const previewSecrets = [];
        let previewRt = 'mcp-stdio';
        for (const sname of names) {
          const srv = servers[sname];
          if (!srv || typeof srv !== 'object') {
            errors.push(`mcpServers.${sname} 必须为对象`);
            continue;
          }
          if (srv.url) {
            previewRt = 'mcp-remote';
            errors.push(...validateUrlField(srv.url, true, null, `mcpServers.${sname}.url`));
            try { previewDomains.push(new URL(srv.url).hostname); } catch { /* noop */ }
          } else if (srv.command) {
            const cmd = String(srv.command).trim();
            if (!cmd.startsWith('./') && !ALLOWED_STDIO_CMDS.has(cmd)) {
              warnings.push(`mcpServers.${sname}.command (${cmd}) 不在标准白名单（uvx/npx/node/python3/deno/bun）中，PR 需人工额外审阅`);
            }
            const joined = [cmd, ...(Array.isArray(srv.args) ? srv.args : [])].join(' ');
            if (/\|\s*(?:ba)?sh\b|rm\s+-rf|sudo\b/i.test(joined)) {
              errors.push(`mcpServers.${sname} 包含危险 Shell 指令`);
            }
          } else {
            errors.push(`mcpServers.${sname} 必须包含 command（Stdio）或 url（Remote MCP）`);
          }
          if (srv.env && typeof srv.env === 'object') {
            for (const [ek, ev] of Object.entries(srv.env)) {
              previewSecrets.push(ek);
              if (typeof ev === 'string' && ev.length >= 12 && !/^\$\{|<|YOUR_|EXAMPLE|DEMO/i.test(ev)) {
                errors.push(`mcpServers.${sname}.env.${ek} 疑似包含真实明文密钥，请改用 \${secret.${ek}} 占位符`);
              }
            }
          }
        }

        const converted = convertMcpJsonToManifest(parsed);
        lastConvertedJson = JSON.stringify(converted, null, 2);
        copyConvertedBtn.hidden = false;
        preview = {
          name: names.join(', ') || 'MCP Server',
          id: converted.id,
          version: '1.0.0（转换预览）',
          runtime: previewRt,
          tier: 'community',
          network: previewDomains,
          filesystem: 'none',
          secrets: previewSecrets,
          writes: false,
          clicks: 2,
          quickSteps: formatQuickStepsList(converted.quick_steps),
        };
      } else {
        modeLabel = 'Oddot Manifest v2';
        if (parsed.format !== 'oddot.connector.v2') {
          errors.push(`format 必须为 "oddot.connector.v2"（当前：${String(parsed.format)}）`);
        }
        const id = String(parsed.id || '');
        if (!/^[a-z][a-z0-9-]{1,47}$/.test(id) || id.startsWith('community-')) {
          errors.push('id 必须符合 ^[a-z][a-z0-9-]{1,47}$ 且不得以 community- 开头');
        }
        if (!/^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/.test(String(parsed.version || ''))) {
          errors.push('version 必须为合法 SemVer（如 1.0.0），以支持客户端安全热更新');
        }
        const nameZh = typeof parsed.name === 'string' ? parsed.name : (parsed.name && (parsed.name.zh || parsed.name.en) || '');
        const scopeZh = typeof parsed.scope === 'string' ? parsed.scope : (parsed.scope && (parsed.scope.zh || parsed.scope.en) || '');
        if (!nameZh.trim() || nameZh.length > 60) errors.push('name 必填且长度需为 1..60 字符');
        if (!scopeZh.trim() || scopeZh.length > 120) errors.push('scope 必填且长度需为 1..120 字符');

        if (parsed.category && !CATEGORY_META[parsed.category]) {
          errors.push(`category 必须为 6 大标准分类之一：${Object.keys(CATEGORY_META).join(' | ')}`);
        }

        const declaredTier = parsed.declared_tier || parsed.trustTier;
        if (declaredTier && declaredTier === 'official') {
          errors.push('社区 PR 禁止自行声明 declared_tier="official"，仅允许 "community" 或 "localOffline"');
        }
        if (!parsed.author) errors.push('缺少 author 作者信息');
        if (!parsed.license) warnings.push('建议填写 SPDX license 字段（如 MIT / Apache-2.0）');

        const clicks = parsed.estimatedClicks !== undefined ? parsed.estimatedClicks : parsed.estimated_clicks;
        if (!Number.isInteger(clicks) || clicks < 1 || clicks > 10) {
          errors.push('缺少 estimated_clicks（1–10 整数），用于卡片展示最小点击数');
        }
        const qStepsRaw = parsed.quickSteps !== undefined ? parsed.quickSteps : parsed.quick_steps;
        const qSteps = formatQuickStepsList(qStepsRaw);
        if (!Array.isArray(qStepsRaw) || qSteps.length === 0) {
          errors.push('缺少 quick_steps（建议 1–3 条极简接入步骤）');
        }

        const perms = parsed.permissions && typeof parsed.permissions === 'object' ? parsed.permissions : null;
        const allowedDomains = new Set();
        let allowLocal = false;
        let fsSummary = 'none';
        let writesFlag = false;
        let secretNames = [];
        if (!perms) {
          errors.push('缺少 permissions 权限声明对象');
        } else {
          allowLocal = Boolean(perms.local_network !== undefined ? perms.local_network : perms.allowLoopback);
          const rawNet = perms.network_domains !== undefined ? perms.network_domains : perms.network;
          if (!Array.isArray(rawNet)) {
            errors.push('permissions.network_domains 必须为域名数组');
          } else {
            for (const h of rawNet) {
              const cls = classifyHost(h, true);
              if (cls.kind === 'forbidden' || cls.kind === 'invalid') {
                errors.push(`permissions.network_domains 包含非法或高危主机：${cls.reason}`);
              } else if (cls.kind === 'local' && !allowLocal) {
                errors.push(`permissions.network_domains 中的本机/局域网主机 ${h} 需要声明 local_network: true`);
              } else {
                allowedDomains.add(String(h).trim().toLowerCase().replace(/\.+$/, ''));
              }
            }
          }
          if (Array.isArray(perms.filesystem)) {
            fsSummary = perms.filesystem.length ? perms.filesystem.join(', ') : 'none';
          } else if (typeof perms.filesystem === 'string') {
            fsSummary = perms.filesystem;
          }
          writesFlag = Boolean(perms.write_tools !== undefined ? perms.write_tools : perms.writes);
          if (Array.isArray(perms.secrets)) secretNames = perms.secrets;
          else if (Array.isArray(parsed.user_config)) {
            secretNames = parsed.user_config.filter((f) => f && f.type === 'secret' && f.key).map((f) => f.key);
          }
        }

        const rtObj = typeof parsed.runtime === 'object' && parsed.runtime ? parsed.runtime : {};
        const rtRaw = typeof parsed.runtime === 'string' ? parsed.runtime : String(rtObj.type || rtObj.mode || '');
        const rtMode = normalizeRuntimeName(rtRaw, rtObj.kind);
        if (!RUNTIME_META[rtMode]) {
          errors.push('runtime.type 必须为 remote_mcp / stdio_mcp / declarative / sync_command');
        } else if (rtMode === 'local-file' && allowedDomains.size > 0) {
          errors.push('local_file 纯本地离线连接器的 permissions.network_domains 必须为空数组 []');
        } else if (rtMode === 'mcp-remote' || rtMode === 'declarative-http') {
          const ep = rtObj.endpoint || rtObj.url || rtObj.baseUrl;
          if (!ep) errors.push(`runtime.${rtMode} 缺少 url 地址`);
          else errors.push(...validateUrlField(ep, allowLocal, allowedDomains, 'runtime.url'));
        } else if (rtMode === 'mcp-stdio' || rtMode === 'script-bridge') {
          if (perms && perms.process_exec !== true) {
            errors.push(`runtime.${rtMode}（stdio_mcp / sync_command）必须显式声明 permissions.process_exec: true`);
          }
          const cmd = String(rtObj.command || rtObj.entrypoint || '').trim();
          if (!cmd) errors.push(`runtime.${rtMode} 缺少 command`);
          else if (!cmd.startsWith('./') && !ALLOWED_STDIO_CMDS.has(cmd)) {
            errors.push(`runtime.command (${cmd}) 不在允许白名单中`);
          }
        }

        const tools = Array.isArray(parsed.tools) ? parsed.tools : [];
        for (const t of tools) {
          if (!t || typeof t !== 'object') continue;
          const tn = String(t.name || '').toLowerCase();
          const isWrite = t.access === 'write' || t.mutating === true || WRITE_VERBS.some((v) => tn.startsWith(v));
          if (isWrite && !(t.requiresConfirmation || t.requires_confirmation || t.writeGate || t.write_gate)) {
            errors.push(`写操作门控缺失：工具 "${t.name}" 必须设置 requiresConfirmation: true`);
          }
        }

        preview = {
          name: nameZh || id || '未命名连接器',
          id: id || '-',
          version: String(parsed.version || '-'),
          runtime: RUNTIME_META[rtMode] ? rtMode : 'declarative-http',
          tier: declaredTier || 'community',
          network: Array.from(allowedDomains),
          filesystem: fsSummary,
          secrets: secretNames,
          writes: writesFlag,
          clicks: Number.isInteger(clicks) ? clicks : 2,
          quickSteps: qSteps,
        };
      }
    }

    validatorResult.replaceChildren();
    validatorResult.hidden = false;

    const banner = document.createElement('div');
    banner.className = errors.length === 0 ? 'val-banner val-pass' : 'val-banner val-fail';
    banner.textContent = errors.length === 0
      ? `✅ 校验通过（${modeLabel}）${warnings.length ? ` · ${warnings.length} 条建议` : ' · 已满足社区 PR 准入基线'}`
      : `❌ 发现 ${errors.length} 项阻止合并的问题（${modeLabel}）`;
    validatorResult.append(banner);

    if (preview) {
      const card = document.createElement('div');
      card.className = 'preview-card';
      const pTitle = document.createElement('h3');
      pTitle.textContent = `奇异点安装权限预览：${preview.name}（${preview.id} · v${preview.version}）`;
      const pMeta = document.createElement('div');
      pMeta.className = 'card-meta';
      const rtInfo = RUNTIME_META[preview.runtime] || RUNTIME_META['declarative-http'];
      const rtChip = document.createElement('span');
      rtChip.className = `runtime-chip ${rtInfo.chipClass}`;
      rtChip.textContent = rtInfo.fullLabel;
      const clChip = document.createElement('span');
      clChip.className = 'click-badge';
      clChip.textContent = formatClickBadge(preview.clicks);
      const wrChip = document.createElement('span');
      wrChip.className = preview.writes ? 'badge badge-community' : 'badge badge-official';
      wrChip.textContent = preview.writes ? '含写操作（需逐次确认）' : '纯只读';
      pMeta.append(rtChip, clChip, wrChip);

      const dl = document.createElement('dl');
      dl.className = 'perm-dl';
      for (const [k, v] of [
        ['允许联网域名', preview.network.length ? preview.network.join(', ') : '零联网（无外网域名）'],
        ['文件系统权限', formatFilesystemPerm(preview.filesystem, currentLang)],
        ['所需凭据名称', preview.secrets.length ? preview.secrets.join(', ') : '无需密钥'],
      ]) {
        const dt = document.createElement('dt');
        dt.textContent = k;
        const dd = document.createElement('dd');
        dd.textContent = v;
        dl.append(dt, dd);
      }
      card.append(pTitle, pMeta, dl);
      validatorResult.append(card);
    }

    if (errors.length > 0) {
      const ul = document.createElement('ul');
      ul.className = 'val-list val-errors';
      for (const e of errors) {
        const li = document.createElement('li');
        li.textContent = '❌ ' + e;
        ul.append(li);
      }
      validatorResult.append(ul);
    }
    if (warnings.length > 0) {
      const ul = document.createElement('ul');
      ul.className = 'val-list val-warnings';
      for (const w of warnings) {
        const li = document.createElement('li');
        li.textContent = '⚠️ ' + w;
        ul.append(li);
      }
      validatorResult.append(ul);
    }
  }

  sampleManifestBtn.addEventListener('click', () => {
    const demoEndpoint = ['https:', '', 'mcp.example.com', 'v1', 'mcp'].join('/');
    const demoPortal = ['https:', '', 'mcp.example.com', 'settings', 'tokens'].join('/');
    const demo = {
      format: 'oddot.connector.v2',
      schema_version: 2,
      id: 'example-notes',
      version: '1.0.0',
      name: '示例笔记 MCP',
      name_en: 'Example Notes MCP',
      scope: '只读检索个人笔记、标签与归档摘录',
      scope_en: 'Read-only search of personal notes and tags',
      author: { name: 'Example Dev', github: 'example-dev' },
      repository: DEFAULT_REGISTRY_REPO,
      license: 'MIT',
      category: 'office',
      declared_tier: 'community',
      keywords: ['notes', 'mcp', 'office'],
      estimated_clicks: 2,
      hot_update: {
        channel: 'catalog',
        min_app_version: '0.11.0',
      },
      icons: {
        light: 'assets/icon-light.svg',
        dark: 'assets/icon-dark.svg',
        symbol: 'note.text',
        accent_hex: '#1F4E79',
      },
      guides: {
        human_zh: 'README.md',
        human_en: 'README-en.md',
        agent_zh: 'AGENT.md',
        agent_en: 'AGENT.md',
        skill: 'SKILL.md',
        quick_html_zh: 'guide.html',
        quick_html_en: 'guide-en.html',
      },
      quick_steps: [
        {
          title_zh: '生成只读 Token',
          title_en: 'Create Read-Only Token',
          detail_zh: '在示例笔记开发者页面申请最小只读权限令牌。',
          detail_en: 'Create a minimal read-only token in developer settings.',
          action_url: demoPortal,
          action_label_zh: '打开令牌页面',
          action_label_en: 'Open Token Settings',
        },
        {
          title_zh: '一键安装并粘贴',
          title_en: 'One-Click Install & Paste',
          detail_zh: '点一键安装并在奇异点安全钥匙串粘贴令牌后点同步。',
          detail_en: 'Click install, paste token into macOS Keychain, and sync.',
        },
      ],
      runtime: {
        type: 'remote_mcp',
        transport: 'streamable-http',
        url: demoEndpoint,
        auth: {
          type: 'bearer',
          secret_field: 'api_token',
        },
        disable_sampling: true,
        cache_ttl_s: 300,
      },
      user_config: [
        {
          key: 'api_token',
          type: 'secret',
          label_zh: '只读访问令牌',
          label_en: 'Read-Only Access Token',
          placeholder_zh: '粘贴令牌或 mcpServers JSON',
          placeholder_en: 'Paste token or mcpServers JSON',
          required: true,
          portal_url: demoPortal,
          portal_label_zh: '获取只读令牌',
          portal_label_en: 'Get Read-Only Token',
          smart_paste: true,
        },
      ],
      permissions: {
        network_domains: ['mcp.example.com'],
        local_network: false,
        filesystem: [],
        clipboard: false,
        macos_tcc: [],
        process_exec: false,
        write_tools: false,
        redaction: ['secrets'],
      },
    };
    validatorInput.value = JSON.stringify(demo, null, 2);
    runLocalValidation();
  });

  sampleMcpBtn.addEventListener('click', () => {
    const demo = {
      mcpServers: {
        'github-read-demo': {
          command: 'uvx',
          args: ['example-mcp-server', '--read-only'],
          env: {
            EXAMPLE_TOKEN: '${secret.EXAMPLE_TOKEN}',
          },
        },
      },
    };
    validatorInput.value = JSON.stringify(demo, null, 2);
    runLocalValidation();
  });

  sampleUnsafeBtn.addEventListener('click', () => {
    const badUrl = ['http:', '', '169.254.169.254', 'latest', 'meta-data'].join('/');
    const bad = {
      format: 'oddot.connector.v2',
      schema_version: 2,
      id: 'bad-demo',
      version: '1.0.0',
      name: '危险样例',
      name_en: 'Unsafe Sample',
      scope: '测试校验器能否拦截泄露与 SSRF',
      scope_en: 'Test validator SSRF and secret leak blocking',
      category: 'office',
      declared_tier: 'official',
      author: { name: 'tester' },
      runtime: { type: 'remote_mcp', transport: 'streamable-http', url: badUrl, auth: { type: 'none' } },
      permissions: {
        network_domains: ['*'],
        local_network: false,
        filesystem: [],
        clipboard: false,
        macos_tcc: [],
        process_exec: false,
        write_tools: true,
        redaction: [],
      },
      tools: [{ name: 'delete_everything', access: 'write' }],
      leakedKey: 'sk-1234567890abcdef1234567890',
    };
    validatorInput.value = JSON.stringify(bad, null, 2);
    runLocalValidation();
  });

  validatorClearBtn.addEventListener('click', () => {
    validatorInput.value = '';
    runLocalValidation();
  });

  validateBtn.addEventListener('click', runLocalValidation);

  copyConvertedBtn.addEventListener('click', async () => {
    if (!lastConvertedJson) return;
    try {
      await navigator.clipboard.writeText(lastConvertedJson);
      copyStatusEl.textContent = '已复制 Manifest v2 JSON';
    } catch {
      copyStatusEl.textContent = '浏览器未授权剪贴板，请手动复制';
    }
  });

  // ---------------------------------------------------------------------------
  // Existing v1 Quick Snapshot Share Form (POST /share)
  // ---------------------------------------------------------------------------

  formEl.onsubmit = async (e) => {
    e.preventDefault();
    const out = formEl.querySelector('output');
    const button = formEl.querySelector('button');
    button.disabled = true;
    try {
      const response = await fetch('share', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(Object.fromEntries(new FormData(formEl))),
      });
      if (!response.ok) throw Error();
      const ticket = (await response.json()).ticket;
      formEl.reset();
      out.textContent = '已提交审核 · ' + ticket;
    } catch {
      out.textContent = '未提交，请检查字数、链接、敏感内容或稍后再试。';
    } finally {
      button.disabled = false;
    }
  };
})();
