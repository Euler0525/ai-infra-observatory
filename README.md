# AI Infra 观测站

基于 **GitHub Pages + GitHub Actions** 的 AI 基础设施订阅网站，不需要自建服务器。每天北京时间 09:00 采集研究和工程动态，构建网站，并在邮件配置完成后通过 Brevo 发送日报。GitHub 的定时任务可能排队延迟。

- 追踪 13 个会议：MLSys、NeurIPS、ICML、ICLR、SOSP、OSDI、NSDI、EuroSys、ATC、ASPLOS、ISCA、MICRO、HPCA。
- 追踪 arXiv `cs.DC/cs.LG/cs.AR/cs.PF`、NVIDIA、Meta、Google Research、PyTorch、Hugging Face、vLLM、SGLang 与核心开源发布。
- 永久置顶独立维护的里程碑，不会被自动采集覆盖。
- 支持搜索、来源筛选、主题订阅、收藏及 RSS。站内主题偏好和收藏保存在当前浏览器，不跨设备同步。
- Brevo 负责邮箱登记、双重确认、订阅名单和退订；邮箱不会进入仓库或 Pages 文件。

## 访问与部署

仓库：<https://github.com/Euler0525/ai-infra-observatory>

GitHub Pages 原始入口：<https://euler0525.github.io/ai-infra-observatory/>。如果账号配置了用户级自定义域名，GitHub 会使用继承的域名；以仓库 **Settings → Pages** 显示的地址为准。

Pages 的构建来源设为 **GitHub Actions**。工作流 `.github/workflows/daily.yml` 会在 `master` 分支代码更新、每日定时和手动触发时运行。数据由同一工作流提交并部署，不依赖机器人提交再次触发工作流。

每日保留 **09:00** 主触发，并在 **09:17、09:47（北京时间）** 补偿检查。只有当天 09:00 后的数据采集成功，且对应的定时工作流已完整成功（包含 Pages 部署，以及启用后的邮件发送），补偿轮次才会跳过。主触发缺失、部署失败、数据仍旧时会补跑；手动运行与代码推送始终可执行。GitHub 可能延迟或丢弃定时事件，补偿可降低漏更风险，但不是准点运行保证。页面上显示的是实际成功采集时间。

## 开启邮件订阅

网站功能和采集无需邮件密钥。邮件功能需要你自己的 Brevo 账号；配置前网站会明确显示“邮件订阅尚未开放”。

1. 在 [Brevo](https://app.brevo.com/) 创建联系人列表 `AI Infra Daily`，记下列表 ID。
2. 创建订阅表单，使用双重确认，将已确认联系人添加到该列表，启用退订入口。复制表单的 HTTPS 分享链接。不要将尚未确认的联系人加入日报列表。
3. 在 Brevo 验证发件邮箱或域名，并创建 API Key。发件额度和费用以你的 Brevo 方案为准。
4. 在 [仓库 Actions Secrets](https://github.com/Euler0525/ai-infra-observatory/settings/secrets/actions) 配置：

| 类型 | 名称 | 内容 |
|---|---|---|
| Secret | `BREVO_API_KEY` | Brevo API 密钥 |
| Secret | `BREVO_LIST_ID` | 已确认订阅者列表的数字 ID |
| Secret | `BREVO_SENDER_EMAIL` | 已验证的发件邮箱 |
| Variable | `BREVO_FORM_URL` | Brevo 订阅表单的 HTTPS 分享链接 |

5. 在 **Actions → Daily observatory → Run workflow** 运行一次，先保持 `send_email=false`。构建后网站会显示邮箱登记入口。
6. 用自己的邮箱完成表单和确认邮件，再手动运行并勾选 `send_email=true`，验证一封真实日报。首次确认成功后，定时任务会每天发送。

不要把 API Key 写入 `config.json`、代码、聊天或公开 Issue。`BREVO_FORM_URL` 是可公开的表单链接，其余字段保存在 Secrets。本文只要求发送到明确订阅并完成确认的联系人。

同一天的邮件使用固定 campaign 名称，重跑会查 Brevo 的 campaign 状态，已发送或已排队的不再发送。若发送结果不确定，先检查 Brevo 后台；不要删除 campaign 后盲目重跑。邮件采用采集完成时点往前 24 小时的新收录记录，最多 25 条；完整内容留在网站。已收录的历史论文不会伪装成当天发表。

## 内容策略与采集限制

`data/sources.json` 定义所有自动源。会议优先读取官方论文集或 DBLP，遇到访问限制时回退 Crossref 并核对会议容器名称。论文索引可能滞后、缺少全文或精确日期；仅能确认年份的条目明确标注年份。MLSys、NeurIPS、ICML、ICLR 等来源并不保证每天有新论文。失败状态会显示在“会议与来源”，已有内容始终保留。

arXiv、RSS/Atom 与官方博客按主题关键词筛选。首批精选为经原始来源核对的中文编辑摘要；后续自动采集使用来源标题和摘要摘录，保留其原文语言，不虚构翻译、评价、性能数字或会议录用状态。脚本没有付费 LLM 依赖。检索过滤是规则系统，可能有遗漏，读者应以原始论文为准。

`data/milestones.json` 是独立的人工维护文件，含 FlashAttention、PagedAttention、ZeRO、Megatron-LM、Alpa、Orca、TVM 等。自动脚本只更新 `data/feed.json`，不会修改里程碑。要增加里程碑，请填写原始来源、实际会议/预印本归属、年份和简介。

来源信息已纠正：ZeRO 为 SC20；Megatron-LM 原始论文为 2019 arXiv；Triton 原始论文为 MAPL workshop；SOSP 与 OSDI 不再隔年交替；ATC 的 USENIX 归档保留，2026 由 ACM SIGOPS 继续举办。

## 本地运行

需要 Python 3.11+，无 Python 第三方依赖。

```bash
python -m unittest discover -s tests -v
python scripts/collect.py
python scripts/build.py
python -m http.server 8080 --directory dist
```

打开 `http://localhost:8080`。`python scripts/newsletter.py` 只生成 `work/newsletter.html` 预览，不会发送邮件。只有明确传入 `--send` 且三个 Secrets 对应的环境变量齐全时才会请求 Brevo。

## 维护

- 查看 Actions 运行摘要和网页来源状态；失败源保留旧记录，不等于来源没有新消息。
- 定时工作流仅在默认分支运行。GitHub 对长期没有仓库活动的公开仓库可能停用定时工作流；若任务停止，检查 Actions 是否需要重新启用。
- 本站使用 GitHub Pages 的免费静态托管能力；邮件能力属于 Brevo，受其额度限制。
- 站内主题订阅与全站邮件日报是两种独立订阅。当前邮件不按个人浏览器偏好细分，所有已确认订阅者收到同一份全站日报。

参考文档：[GitHub Pages 自定义工作流](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)、[GitHub schedule](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)、[Brevo 创建 campaign](https://developers.brevo.com/reference/create-email-campaign)、[Brevo 发送 campaign](https://developers.brevo.com/reference/send-email-campaign-now)。
